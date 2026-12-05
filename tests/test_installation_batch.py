"""The YAML frontend cannot widen host capabilities or bypass shared checks."""
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

import yaml

from atraxis.installation import batch
from atraxis.installation.engine import Engine
from atraxis.installation.validation import InstallError
from test_installation import LOGIN, plan, policy


class BatchTests(unittest.TestCase):
    def setUp(self):
        self.engine = Engine(policy(), deployment_modes=('systemd',))
        self.document = dict(version=1, plan=plan(), deployment='prepare', username=LOGIN['username'])
        self.raw = yaml.safe_dump(self.document).encode()
        self.args = (b'certificate', b'key', {'monit': b'ca'})

    def test_review_has_no_effect_and_apply_uses_same_engine(self):
        result = batch.review(self.engine, self.raw, *self.args)
        self.assertEqual(result['status'], 'unverified')
        self.assertFalse(result['services_started'])
        secrets = yaml.safe_dump(dict(login=LOGIN, source_credentials={'monit': dict(LOGIN)})).encode()
        with patch.object(self.engine, 'prepare', return_value={'status': 'prepared'}) as prepare:
            self.assertEqual(batch.apply(self.engine, self.raw, secrets, result['review_sha256'],
                                         *self.args), {'status': 'prepared'})
        self.assertEqual(prepare.call_args.kwargs['login'], LOGIN)
        self.assertIsNone(prepare.call_args.kwargs['deployment'])
        self.assertNotIn(LOGIN['password'], str(result))
        self.assertEqual(result['username'], LOGIN['username'])
        other = yaml.safe_dump(dict(login=dict(LOGIN, username='different'),
                                    source_credentials={'monit': dict(LOGIN)})).encode()
        with patch.object(self.engine, 'prepare') as prepare:
            with self.assertRaisesRegex(InstallError, 'invalid_secret'):
                batch.apply(self.engine, self.raw, other, result['review_sha256'], *self.args)
            prepare.assert_not_called()

    def test_changed_material_or_plan_rejects_review_before_effects(self):
        digest = batch.review(self.engine, self.raw, *self.args)['review_sha256']
        for args in [(b'new', *self.args[1:]), (self.args[0], b'new', self.args[2]),
                     (*self.args[:2], {'monit': b'new'})]:
            with self.subTest(args=args), patch.object(self.engine, 'prepare') as prepare:
                with self.assertRaisesRegex(InstallError, 'review_changed'):
                    batch.apply(self.engine, self.raw, b'', digest, *args)
                prepare.assert_not_called()

    def test_host_authority_and_deployment_selection_are_not_yaml_options(self):
        for changes in [dict(deployment='compose'), dict(authority={}), dict(version=2)]:
            raw = yaml.safe_dump(dict(self.document, **changes)).encode()
            with self.subTest(changes=changes), self.assertRaises(InstallError):
                batch.review(self.engine, raw, *self.args)
        self.document['plan']['listen_address'] = '127.0.0.2'
        with self.assertRaises(InstallError):
            batch.review(self.engine, yaml.safe_dump(self.document).encode(), *self.args)

    def test_duplicate_alias_depth_types_and_oversize_are_refused(self):
        for raw in [self.raw + b'Version: 1\n', self.raw + b'version: 1\n',
                    b'version: &v 1\nplan: *v\ndeployment: prepare\n',
                    b'a: ' + b'[' * 50 + b'0' + b']' * 50,
                    b'x' * 16385, self.raw.replace(b'version: 1', b'version: true'),
                    self.raw.replace(b'version: 1', b'version: .nan')]:
            with self.subTest(raw=raw[:60]), self.assertRaises(InstallError):
                batch.load(raw)

    def test_credential_file_must_be_private_regular_owned_and_not_linked(self):
        with tempfile.TemporaryDirectory() as temporary:
            file = Path(temporary) / 'credentials'
            file.write_bytes(b'private')
            file.chmod(0o644)
            with self.assertRaises(InstallError):
                batch.read_private(file, 100)
            file.chmod(0o600)
            self.assertEqual(batch.read_private(file, 100), b'private')
            link = Path(temporary) / 'link'
            link.symlink_to(file)
            with self.assertRaises(InstallError):
                batch.read_private(link, 100)
