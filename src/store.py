"""Firestore documents and transactions. No process-local persistence fallback."""

import hashlib
import time
from google.cloud import firestore
from fastapi import HTTPException
from .config import FIREBASE_PROJECT_ID
from .isolation import NAMESPACE, collection_name, validate_namespace


class Store:
    def __init__(self, *, namespace=NAMESPACE):
        self.namespace = validate_namespace(namespace)
        self.db = firestore.Client(project=FIREBASE_PROJECT_ID)

    def ref(self, kind, key):
        if not key or "/" in key or len(key) > 200:
            raise HTTPException(404, "Not found")
        return self.db.collection(collection_name(kind, self.namespace)).document(key)

    def shared_counter_ref(self, kind, key):
        if kind not in {"limits", "upload_limits"}:
            raise ValueError("Only admission counters may be shared")
        return self.db.collection(collection_name(kind, "")).document(key)

    def get(self, kind, key, uid=None):
        data = self.ref(kind, key).get().to_dict()
        if not data or (uid is not None and data.get("uid") != uid):
            raise HTTPException(404, "Not found")
        return data

    def put(self, kind, key, data):
        self.ref(kind, key).set(data)

    def mutate(self, kind, key, fn):
        ref = self.ref(kind, key)

        @firestore.transactional
        def run(tx):
            old = ref.get(transaction=tx).to_dict()
            new = fn(old)
            tx.set(ref, new)
            return new

        return run(self.db.transaction())

    def upload_allowance(self, key, fn):
        ref = self.shared_counter_ref("upload_limits", key)

        @firestore.transactional
        def run(tx):
            old = ref.get(transaction=tx).to_dict()
            tx.set(ref, fn(old))

        return run(self.db.transaction())

    def create_job(self, uid, key, request):
        jid = hashlib.sha256((uid + ":" + key).encode()).hexdigest()[:40]
        ref = self.ref("jobs", jid)
        user = self.ref("limits", hashlib.sha256(uid.encode()).hexdigest())

        shared = self.shared_counter_ref("limits", hashlib.sha256(uid.encode()).hexdigest())

        @firestore.transactional
        def run(tx):
            old = ref.get(transaction=tx).to_dict()
            shared_limits = (shared.get(transaction=tx).to_dict() or {}) if self.namespace else None
            limits = user.get(transaction=tx).to_dict() or {}
            if old:
                if old["request"] != request:
                    raise HTTPException(
                        409, "This request key was already used for different inputs"
                    )
                return old
            now = time.time()
            day = int(now // 86400)
            if limits.get("active_until", 0) > now:
                raise HTTPException(
                    429,
                    "One look is already processing. Reopen it or wait ten minutes.",
                )
            admission = shared_limits if self.namespace else limits
            count = admission.get("count", 0) if admission.get("day") == day else 0
            if count >= 20:
                raise HTTPException(
                    429,
                    "Daily limit reached: 20 new looks. Saved looks and swaps are still available.",
                )
            job = dict(
                id=jid,
                uid=uid,
                request=request,
                stage="queued",
                created_at=now,
                updated_at=now,
                lease_until=0,
            )
            tx.set(ref, job)
            if self.namespace:
                # Preserve production lease fields; charge only the shared daily counter.
                tx.set(shared, dict(shared_limits, day=day, count=count + 1))
            tx.set(
                user, dict(day=day, count=count + 1, active_until=now + 600, job_id=jid)
            )
            return job

        return run(self.db.transaction())

    def release(self, job):
        key = hashlib.sha256(job["uid"].encode()).hexdigest()

        def free(v):
            v = v or {}
            if v.get("job_id") == job["id"]:
                v["active_until"] = 0
            return v

        self.mutate("limits", key, free)

    def looks(self, uid):
        from google.cloud.firestore_v1.base_query import FieldFilter

        docs = (
            self.db.collection(collection_name("looks", self.namespace))
            .where(filter=FieldFilter("uid", "==", uid))
            .limit(100)
            .stream()
        )
        return sorted(
            [d.to_dict() for d in docs], key=lambda d: d["updated_at"], reverse=True
        )
