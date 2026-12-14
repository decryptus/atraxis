"""Maintenance keeps immutable bundles and refuses unrecognized/custom state."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from atraxis.installation import deployment, lifecycle
from atraxis.installation.engine import Engine, seal, serialize
from atraxis.installation.filesystem import DIRECTORY_FLAGS, Root
from atraxis.installation.validation import InstallError, parse
from test_installation import LOGIN, material, plan, policy

OLD_IMAGE = 'decryptus/atraxis:1.0.5@sha256:' + 'a' * 64


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.root = Root(os.open(temporary.name, DIRECTORY_FLAGS))
        self.addCleanup(self.root.close)
        self.engine = Engine(policy(), self.root, deployment_modes=('compose',))
        self.plan = parse(dict(plan(), access_mode='basic'))
        cert, key, ca = material()
        with patch.object(deployment, 'WEB_IMAGE', OLD_IMAGE):
            files = self.engine.bundle(self.plan, LOGIN, {'monit': LOGIN}, cert, key,
                                       {'monit': ca}, 'compose', self.folder / self.plan.name)
        # Reproduce the on-disk plan produced before access_mode existed.
        files['plan.json'] = serialize(plan())
        files = seal(files)
        self.root.create(self.plan.name, files)
        self.original = files

    def review(self, operation, target=None):
        with patch.object(deployment, 'preflight'):
            return lifecycle.review(self.engine, self.root, operation, self.plan.name, LOGIN, target)

    def test_upgrade_then_rollback_preserves_all_original_bytes(self):
        report = self.review('upgrade', 'replacement')
        calls = []
        with patch.object(deployment, 'preflight'), patch.object(self.engine, 'probe') as probe, \
             patch.object(lifecycle, 'manager_stop', side_effect=lambda *a: calls.append(('stop', a[1].name))), \
             patch.object(deployment, 'start', side_effect=lambda *a: calls.append(('start', a[1].name))), \
             patch.object(deployment, 'verify'):
            result = lifecycle.apply(self.engine, self.root, 'upgrade', self.plan.name, LOGIN,
                                     report['review_sha256'], 'replacement')
        self.assertEqual(result['name'], 'replacement')
        self.assertEqual(calls, [('stop', self.plan.name), ('start', 'replacement')])
        self.assertEqual(probe.call_count, 1)
        for name, value in self.original.items():
            self.assertEqual((self.folder / self.plan.name / name).read_bytes(), value)
        self.assertEqual((self.folder / 'replacement' / 'users.htpasswd').read_bytes(), self.original['users.htpasswd'])
        report = lifecycle.review(self.engine, self.root, 'rollback', 'replacement', LOGIN, self.plan.name)
        with patch.object(self.engine, 'probe'), patch.object(lifecycle, 'manager_stop'), \
             patch.object(deployment, 'start'), patch.object(deployment, 'verify'):
            result = lifecycle.apply(self.engine, self.root, 'rollback', 'replacement', LOGIN,
                                     report['review_sha256'], self.plan.name)
        self.assertEqual(result['name'], self.plan.name)
        self.assertEqual(len(list(self.folder.glob('operation-*'))), 4)

    def test_uncertain_stop_does_not_start_retry_or_delete_and_explicit_recovery_works(self):
        report = self.review('recover')
        with patch.object(self.engine, 'probe'), \
             patch.object(lifecycle, 'manager_stop', side_effect=InstallError('operation_uncertain')) as stop, \
             patch.object(deployment, 'start') as start:
            with self.assertRaisesRegex(InstallError, 'operation_uncertain'):
                lifecycle.apply(self.engine, self.root, 'recover', self.plan.name, LOGIN, report['review_sha256'])
        self.assertEqual(stop.call_count, 1)
        start.assert_not_called()
        self.assertEqual(len(list(self.folder.glob('operation-*'))), 1)
        fresh = self.review('recover')
        with patch.object(self.engine, 'probe'), patch.object(lifecycle, 'manager_stop'), \
             patch.object(deployment, 'start') as start, patch.object(deployment, 'verify'):
            result = lifecycle.apply(self.engine, self.root, 'recover', self.plan.name, LOGIN, fresh['review_sha256'])
        self.assertEqual(result['status'], 'ready')
        self.assertEqual(start.call_count, 1)

    def test_changed_review_wrong_login_and_source_failure_precede_stop(self):
        with patch.object(lifecycle, 'manager_stop') as stop:
            with self.assertRaisesRegex(InstallError, 'review_changed'):
                lifecycle.apply(self.engine, self.root, 'recover', self.plan.name, LOGIN, 'wrong')
            with self.assertRaisesRegex(InstallError, 'authentication_failed'):
                lifecycle.review(self.engine, self.root, 'recover', self.plan.name,
                                 dict(LOGIN, password='wrong-password-long-enough'))
            report = self.review('recover')
            with patch.object(self.engine, 'probe', side_effect=InstallError('source_unready')):
                with self.assertRaisesRegex(InstallError, 'source_unready'):
                    lifecycle.apply(self.engine, self.root, 'recover', self.plan.name, LOGIN, report['review_sha256'])
        stop.assert_not_called()
        self.assertEqual(len(list(self.folder.iterdir())), 1)

    def test_modified_missing_or_extra_files_are_preserved_and_refused(self):
        target = self.folder / self.plan.name
        for filename, content in [('users.htpasswd', b'tampered'), ('accounts.db', b'never delete me')]:
            path = target / filename
            prior = path.read_bytes() if path.exists() else None
            path.write_bytes(content)
            path.chmod(0o600)
            with self.assertRaises(InstallError):
                self.review('recover')
            self.assertEqual(path.read_bytes(), content)
            if prior is None:
                path.unlink()
            else:
                path.write_bytes(prior)
        (target / 'complete.json').unlink()
        with self.assertRaisesRegex(InstallError, 'unsupported_installation'):
            self.review('recover')
        self.assertTrue((target / 'users.htpasswd').exists())

    def test_hardlink_symlink_unsupported_format_and_unknown_configuration_are_refused(self):
        target = self.folder / self.plan.name
        original = target / 'server.key'
        original.rename(target / 'key-saved')
        original.symlink_to(target / 'key-saved')
        with self.assertRaises(InstallError):
            self.review('recover')
        original.unlink()
        (target / 'key-saved').rename(original)
        files = dict(self.original)
        metadata = json.loads(files['installation.json'])
        metadata['version'] = 999
        files['installation.json'] = serialize(metadata)
        for name, data in seal(files).items():
            (target / name).write_bytes(data)
        with self.assertRaisesRegex(InstallError, 'unsupported_installation'):
            self.review('recover')
        files = dict(self.original)
        config = json.loads(files['atraxis.yml'])
        config['general']['accounts_file'] = 'accounts.db'
        files['atraxis.yml'] = serialize(config)
        for name, data in seal(files).items():
            (target / name).write_bytes(data)
        with self.assertRaisesRegex(InstallError, 'unsupported_installation'):
            self.review('recover')

    def test_lock_blocks_competing_maintenance(self):
        another = Root(os.open(self.folder, DIRECTORY_FLAGS))
        self.addCleanup(another.close)
        with lifecycle.locked(self.root):
            with self.assertRaisesRegex(InstallError, 'operation_busy'):
                with lifecycle.locked(another):
                    self.fail('competing operation obtained the lock')
