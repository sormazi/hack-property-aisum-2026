import importlib.util
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('deploy_ci', Path(__file__).resolve().parents[1] / 'scripts/deploy_ci.py')
deploy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(deploy)


class DeploymentTests(unittest.TestCase):
    def simulate(self, number='', fail=False):
        calls = []
        def command(*args):
            calls.append(args)
            if 'describe' in args:
                return json.dumps({'status': {'url': 'https://app-example-uc.a.run.app'}})
            return ''
        env = dict(GCP_PROJECT='test', GCP_REGION='us-central1', GCP_SERVICE='app',
                   DEPLOY_SHA='a' * 40, PR_NUMBER=number, GITHUB_RUN_ID='123',
                   GITHUB_RUN_ATTEMPT='1')
        with patch.dict(os.environ, env, clear=True), patch.object(deploy, 'run', side_effect=command), patch.object(deploy, 'smoke', side_effect=RuntimeError('failed') if fail else None):
            if fail:
                with self.assertRaises(RuntimeError):
                    deploy.main()
            else:
                deploy.main()
        return calls

    def test_preview_has_no_production_promotion(self):
        calls = self.simulate('17')
        self.assertFalse(any('update-traffic' in c for c in calls))
        c = next(c for c in calls if 'deploy' in c)
        self.assertIn('--no-traffic', c)
        self.assertIn('pr-17', c)
        self.assertIn('OUTFIT_NAMESPACE=outfit_pr_17_,APP_ORIGIN=https://pr-17---app-example-uc.a.run.app', c)
        self.assertNotIn('--env-vars-file', c)

    def test_main_resets_namespace_and_pins_revision(self):
        calls = self.simulate()
        c = next(c for c in calls if 'deploy' in c)
        self.assertIn('OUTFIT_NAMESPACE=outfit_,APP_ORIGIN=https://app-example-uc.a.run.app', c)
        traffic = next(c for c in calls if 'update-traffic' in c)
        self.assertIn('app-aaaaaaaaaa-123-1=100', traffic)
        self.assertNotIn('LATEST=100', traffic)

    def test_failed_smoke_never_promotes(self):
        self.assertFalse(any('update-traffic' in c for c in self.simulate(fail=True)))

    def test_invalid_pr_rejected_before_cloud_calls(self):
        with patch.dict(os.environ, dict(GCP_PROJECT='x', GCP_REGION='x', GCP_SERVICE='app', PR_NUMBER='1;bad'), clear=True), patch.object(deploy, 'run') as command:
            with self.assertRaises(ValueError):
                deploy.main()
            command.assert_not_called()


class StoreNamespaceTests(unittest.TestCase):
    def test_preview_namespace_applies_to_reads_and_writes(self):
        from support import test_environment
        test_environment()
        from src import store
        from unittest.mock import MagicMock
        instance = store.Store.__new__(store.Store)
        instance.db = MagicMock()
        instance.db.collection.return_value.where.return_value.limit.return_value.stream.return_value = []
        with patch.object(store, 'NAMESPACE', 'outfit_pr_17_'):
            instance.ref('jobs', 'test')
            instance.db.collection.assert_called_with('outfit_pr_17_jobs')
            self.assertEqual(instance.looks('uid'), [])
            instance.db.collection.assert_called_with('outfit_pr_17_looks')
