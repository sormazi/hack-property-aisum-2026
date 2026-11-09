from support import test_environment

test_environment()
import copy
import hashlib
import unittest
from unittest.mock import patch
from fastapi import HTTPException
from src.store import Store
from src.isolation import collection_name, validate_namespace, object_prefix, check_object_path


class Snapshot:
    def __init__(self, value): self.value = value
    def to_dict(self): return copy.deepcopy(self.value)


class Ref:
    def __init__(self, db, path): self.db, self.path = db, path
    def get(self, **kwargs): return Snapshot(self.db.data.get(self.path))
    def set(self, value): self.db.data[self.path] = copy.deepcopy(value)
    def update(self, value): self.db.data[self.path].update(value)


class Collection:
    def __init__(self, db, name): self.db, self.name = db, name
    def document(self, key): return Ref(self.db, (self.name, key))
    def where(self, **kwargs): return self
    def limit(self, n): return self
    def stream(self): return [Snapshot(v) for (name, key), v in self.db.data.items() if name == self.name]


class DB:
    def __init__(self): self.data = {}
    def collection(self, name): return Collection(self, name)
    def transaction(self): return self
    def set(self, ref, value): ref.set(value)


class IsolationTests(unittest.TestCase):
    def setUp(self):
        self.db = DB()
        self.client = patch('src.store.firestore.Client', return_value=self.db).start()
        patch('src.store.firestore.transactional', side_effect=lambda fn: fn).start()
        self.addCleanup(patch.stopall)
        self.prod = Store(namespace='')
        self.preview = Store(namespace='pr31')

    def test_validation_and_defaults(self):
        self.assertEqual(collection_name('looks', ''), 'outfit_looks')
        self.assertEqual(object_prefix(''), 'references/')
        for bad in ['prod/looks', 'A', ' ', 'a'*33, '../', '0test']:
            with self.assertRaises(ValueError): validate_namespace(bad)

    def test_private_ids_never_fall_back(self):
        for kind in ['looks','jobs','shares','feedback','uploads','limits']:
            self.prod.put(kind, 'same', dict(uid='u', secret='production', updated_at=1))
            with self.assertRaises(HTTPException): self.preview.get(kind, 'same', 'u')
            self.preview.put(kind, 'same', dict(uid='u', secret='preview', updated_at=1))
            self.assertEqual(self.prod.get(kind,'same','u')['secret'],'production')
            with self.assertRaises(HTTPException): self.preview.get(kind,'same','other')
        self.assertEqual([v['secret'] for v in self.preview.looks('u')], ['preview'])

    def test_worker_lease_and_release_stay_local(self):
        self.prod.put('jobs','j',dict(uid='u',stage='queued',lease_until=0))
        with self.assertRaises(HTTPException):
            from src.looks import owned
            self.preview.mutate('jobs','j',lambda old: owned(old,'u'))
        self.assertEqual(self.prod.get('jobs','j')['stage'],'queued')
        key=hashlib.sha256(b'u').hexdigest()
        self.prod.put('limits',key,dict(active_until=100,job_id='j'))
        self.preview.release(dict(uid='u',id='j'))
        self.assertEqual(self.prod.get('limits',key)['active_until'],100)

    def test_shared_spend_counter_but_separate_jobs_and_leases(self):
        key=hashlib.sha256(b'u').hexdigest()
        job=self.preview.create_job('u','request',dict(budget_cents=15000))
        self.assertEqual(self.prod.get('limits',key)['count'],1)
        self.assertNotIn('job_id',self.prod.get('limits',key))
        with self.assertRaises(HTTPException): self.prod.get('jobs',job['id'])
        self.preview.create_job('u','request',dict(budget_cents=15000))
        self.assertEqual(self.prod.get('limits',key)['count'],1)
        # Preview cannot get twenty additional admissions after production usage.
        self.preview.release(job)
        limit=self.prod.get('limits',key);limit['count']=20;self.prod.put('limits',key,limit)
        with self.assertRaises(HTTPException): self.preview.create_job('u','next',{})

    def test_upload_cleanup_rejects_cross_namespace_object(self):
        leaf='a'*64+'.jpg'
        self.assertEqual(check_object_path('references/'+leaf,''),'references/'+leaf)
        for namespace,path in [('pr31','references/'+leaf),('', 'previews/pr31/references/'+leaf),('pr31','previews/pr32/references/'+leaf),('pr31','previews/pr31/references/../'+leaf)]:
            with self.assertRaises(ValueError): check_object_path(path,namespace)
        self.assertEqual(object_prefix('pr31'),'previews/pr31/references/')

    def test_shared_upload_admission_only(self):
        self.preview.upload_allowance('u', lambda old: dict(count=(old or {}).get('count',0)+1))
        self.assertEqual(self.prod.get('upload_limits','u')['count'],1)
        with self.assertRaises(ValueError): self.preview.shared_counter_ref('looks','u')

    def test_cleanup_does_not_touch_production_upload(self):
        from src.uploads import Uploads
        token = 'private-token'
        key = hashlib.sha256(token.encode()).hexdigest()
        self.prod.put('uploads',key,dict(uid='u',object='references/'+'a'*64+'.jpg',expires_at=99))
        with patch('src.uploads.ORIGIN','https://preview.invalid'), patch('src.uploads.storage.Client') as client:
            Uploads(self.preview).erase('https://preview.invalid/api/reference/'+token,'u')
            client.assert_not_called()
        self.assertEqual(self.prod.get('uploads',key)['expires_at'],99)

    def test_cleanup_validates_path_before_any_mutation(self):
        from src.uploads import Uploads
        token='private-token';key=hashlib.sha256(token.encode()).hexdigest()
        self.preview.put('uploads',key,dict(uid='u',object='references/'+'a'*64+'.jpg',expires_at=99))
        with patch('src.uploads.ORIGIN','https://preview.invalid'), patch('src.uploads.storage.Client') as client:
            Uploads(self.preview).erase('https://preview.invalid/api/reference/'+token,'u')
            client.assert_not_called()
        self.assertEqual(self.preview.get('uploads',key)['expires_at'],99)
