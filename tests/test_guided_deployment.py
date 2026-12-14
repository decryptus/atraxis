"""Deployable configuration and a real native TLS inventory on a disposable port."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from atraxis.installation import deployment
from atraxis.installation.engine import Engine, serialize
from atraxis.installation.filesystem import DIRECTORY_FLAGS, Root
from atraxis.installation.validation import InstallError, parse
from test_installation import LOGIN, material, https_fixture, monit, plan, policy


class DeploymentTests(unittest.TestCase):
    def test_compose_scopes_mounts_and_contains_no_plaintext_login(self):
        data = parse(dict(plan(), access_mode='basic'))
        with patch('os.geteuid', return_value=10001):
            files = deployment.render('compose', data, LOGIN, Path('/srv/atraxis/pilot'))
        self.assertNotIn(LOGIN['password'].encode(), b''.join(files.values()))
        self.assertIn(b'$6$rounds=200000$', files['users.htpasswd'])
        compose = json.loads(files['compose.yaml'])
        self.assertEqual(set(compose['services']), {'web', 'tls'})
        web, tls = (compose['services'][k] for k in ('web', 'tls'))
        self.assertNotIn('ports', web)
        self.assertEqual(tls['ports'], ['127.0.0.1:18443:8443'])
        config = json.loads(files['atraxis.yml'])
        self.assertTrue(config['general']['behind_tls_proxy'])
        self.assertEqual(config['general']['trusted_proxy_networks'], ['127.0.0.1/32'])
        self.assertIn(b'proxy_set_header X-Forwarded-For $remote_addr;', files['nginx.conf'])
        web_sources = {v['source'] for v in web['volumes']}
        self.assertNotIn('./server.key', web_sources)
        self.assertEqual(web_sources, {'./atraxis.yml','./users.htpasswd',
                                     './source-monit.json','./source-monit.ca.pem'})
        self.assertTrue(all(v['read_only'] and not v['bind']['create_host_path']
                            for v in tls['volumes'] + web['volumes']))

    def test_pinned_compose_requires_explicit_basic_before_writes(self):
        engine = Engine(policy(), deployment_modes=('compose',))
        with self.assertRaisesRegex(InstallError, 'deployment_denied'):
            engine.prepare(serialize(plan()), login=LOGIN, source_credentials={}, certificate=b'',
                           private_key=b'', source_cas={}, deployment='compose')

    def test_mode_must_be_host_authorized_before_effects(self):
        with self.assertRaisesRegex(InstallError, 'deployment_denied'):
            Engine(policy()).prepare(serialize(plan()), login=LOGIN, source_credentials={},
                                     certificate=b'', private_key=b'', source_cas={}, deployment='systemd')

    def test_partial_manager_failure_has_no_retry(self):
        data = parse(plan())
        with patch.object(deployment, '_run', side_effect=InstallError('manager_unavailable')) as run:
            with self.assertRaisesRegex(InstallError, 'startup_uncertain'):
                deployment.start('systemd', data, Path('/srv/pilot'))
        self.assertEqual(run.call_count, 1)

    def test_native_service_real_tls_and_sources(self):
        with tempfile.TemporaryDirectory() as folder, https_fixture(payload=monit) as (url, ca, seen):
            root = Root(os.open(folder, DIRECTORY_FLAGS))
            self.addCleanup(root.close)
            doc = plan(url)
            with socket.socket() as sock:
                sock.bind(('127.0.0.1', 0))
                doc['listen_port'] = sock.getsockname()[1]
            cert, key, _ = material()
            def launch(mode, parsed, directory):
                self.assertEqual(mode, 'systemd')
                self.assertFalse((directory / 'users.htpasswd').exists())
                config = json.loads((directory / 'atraxis.yml').read_bytes())['general']
                self.assertNotIn('auth_basic_file', config)
                self.assertEqual(Path(config['auth_database']).stat().st_mode & 0o777, 0o600)
                self.assertFalse((directory / 'login.json').exists())
                # Use the source checkout in tests, even in an uninstalled repository.
                env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1]))
                command = [sys.executable, '-m', 'atraxis', 'serve', '--config', 'atraxis.yml',
                           '--tls-cert', 'server.crt', '--tls-key', 'server.key']
                daemon = subprocess.Popen(command, cwd=directory, env=env,
                                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                def stop():
                    daemon.terminate()
                    daemon.wait(timeout=15)
                self.addCleanup(stop)
            # CI exercises actual systemd and Docker. This test isolates the service payload.
            with patch.object(deployment, 'preflight'), patch.object(deployment, 'start', side_effect=launch):
                result = Engine(policy(url), root, deployment_modes=('systemd',)).prepare(
                    serialize(doc), login=LOGIN, source_credentials={'monit': LOGIN}, certificate=cert,
                    private_key=key, source_cas={'monit': ca}, deployment='systemd')
            self.assertTrue(result['services_started'])
            from atraxis.installation import lifecycle
            from atraxis.authentication import INVENTORY_SCOPE, open_service
            engine = Engine(policy(url), root, deployment_modes=('systemd',))
            database = deployment.auth_database(Path(folder) / doc['name'], doc['name'])
            service = open_service(database)
            try:
                grant = service.issue_token(LOGIN['username'], (INVENTORY_SCOPE,), 120)
                self.assertEqual(lifecycle.review(engine, root, 'recover', doc['name'], LOGIN)['status'],
                                 'unverified')
                with self.assertRaisesRegex(InstallError, 'authentication_failed'):
                    lifecycle.review(engine, root, 'recover', doc['name'], dict(LOGIN, password='wrong-long-password'))
                self.assertEqual(service.authenticate_token(grant.secret).principal, LOGIN['username'])
            finally:
                service.store.close()
            self.assertGreaterEqual(len(seen), 2)

    def test_engine_connection_is_explicit_and_mounts_only_private_client_files(self):
        from types import SimpleNamespace
        from atraxis.installation.connection import CONNECTION_FILES
        doc = dict(plan(), atropos=True, access_mode='basic')
        with self.assertRaisesRegex(InstallError, 'deployment_denied'):
            Engine(policy()).preview(serialize(doc))
        files = deployment.render('compose', parse(doc), LOGIN, Path('/srv/atraxis/pilot'),
                                  connection=SimpleNamespace(editing=False))
        config = json.loads(files['atraxis.yml'])
        self.assertEqual(config['general']['rules_web_file'], 'web-rules.yml')
        self.assertNotIn('rules_web_origin', config['general'])
        compose = json.loads(files['compose.yaml'])
        mounts = {v['source'] for v in compose['services']['web']['volumes']}
        self.assertTrue({'./' + name for name in CONNECTION_FILES} <= mounts)
        self.assertEqual(set(compose['services']), {'web', 'tls'})
        for document in (dict(plan(), atropos='yes'), dict(plan(), atropos=1)):
            with self.assertRaises(InstallError):
                parse(document)
