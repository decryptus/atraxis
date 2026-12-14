"""Bearer installation material and read-only clients against disposable TLS sources."""
from dataclasses import replace
import json
import os
from pathlib import Path
import tempfile
import unittest

import yaml

from atraxis.installation import deployment, probe
from atraxis.installation.engine import Engine, serialize
from atraxis.installation.filesystem import Root, DIRECTORY_FLAGS
from atraxis.installation.validation import InstallError, parse, source_credentials
from atraxis.client_config import load_client_config
from atraxis.config import ConfigurationError
from atraxis.transport import HTTPTransport
from test_installation import LOGIN, https_fixture, material, monit, plan, policy
from test_client import inventory

TOKEN = 'synthetic-token-for-installation'


class BearerInstallationTests(unittest.TestCase):
    def test_https_probe_bundle_and_runtime_agree_on_token_format(self):
        with tempfile.TemporaryDirectory() as folder, https_fixture(payload=monit, require_auth=False) as (origin, ca, seen):
            document = plan(origin)
            document['sources'][0]['auth_mode'] = 'bearer'
            parsed = parse(document)
            probe.check(parsed.sources[0], {'token': TOKEN}, ca, policy(origin))
            self.assertEqual(seen, [('/v1/status', 'Bearer ' + TOKEN)])
            root = Root(os.open(folder, DIRECTORY_FLAGS))
            try:
                cert, key, _ = material()
                engine = Engine(policy(origin), root)
                files = engine.bundle(parsed, LOGIN, {'monit': {'token': TOKEN}}, cert, key,
                                      {'monit': ca}, None, None)
                root.create(parsed.name, files)
                token = Path(folder) / parsed.name / 'source-monit.token'
                self.assertEqual(token.read_text(), TOKEN + '\n')
                self.assertEqual(token.stat().st_mode & 0o777, 0o600)
                rendered = deployment.render('systemd', parsed, LOGIN, Path(folder) / parsed.name)
                source = json.loads(rendered['atraxis.yml'])['sources'][0]
                self.assertEqual(source['auth_mode'], 'bearer')
                self.assertEqual(source['credentials_file'], token.name)
                self.assertNotIn(TOKEN, str(engine.preview(serialize(document))))
                with self.assertRaisesRegex(InstallError, 'deployment_denied'):
                    deployment.render('compose', parsed, LOGIN, Path(folder) / parsed.name)
            finally:
                root.close()

    def test_invalid_secret_and_unsupported_source_never_become_basic(self):
        document = plan()
        document['sources'][0]['auth_mode'] = 'bearer'
        source = parse(document).sources[0]
        for secret in (LOGIN, {'token': 'bad\nheader'}, {'token': ''}, {'token': TOKEN, 'username': 'alice'}):
            with self.assertRaises(InstallError):
                source_credentials(source, secret)
        document['sources'][0]['kind'] = 'certlord'
        with self.assertRaises(InstallError):
            parse(document)

    def test_bearer_failure_and_redirect_are_not_retried(self):
        for status, error in ((401, 'authentication_failed'), (302, 'redirect_refused')):
            with https_fixture(status=status, payload=monit, require_auth=False) as (origin, ca, seen):
                source = replace(parse(plan(origin)).sources[0], auth_mode='bearer')
                with self.assertRaisesRegex(InstallError, error):
                    probe.check(source, {'token': TOKEN}, ca, policy(origin))
                self.assertEqual(len(seen), 1)

    def test_cli_client_sends_bearer_on_fixed_inventory_route(self):
        with tempfile.TemporaryDirectory() as folder, https_fixture(payload=lambda: inventory(), require_auth=False) as (origin, ca, seen):
            root = Path(folder)
            (root / 'api.token').write_text(TOKEN + '\n')
            (root / 'ca.pem').write_bytes(ca)
            config = root / 'client.yml'
            document = dict(origin=origin, auth_mode='bearer', credentials_file='api.token', ca_file='ca.pem')
            config.write_text(yaml.safe_dump(document))
            result = HTTPTransport().fetch(load_client_config(config))
            self.assertEqual(result.outcome, 'success')
            self.assertEqual(seen, [('/v1/status', 'Bearer ' + TOKEN)])
            document['auth_mode'] = 'none'
            config.write_text(yaml.safe_dump(document))
            with self.assertRaises(ConfigurationError):
                load_client_config(config)
