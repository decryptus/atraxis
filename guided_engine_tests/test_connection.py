"""Real independent Atropos/Redis and TLS; no engine imports in Atraxis's environment."""
import base64
from dataclasses import replace
import http.client
import json
import os
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'engine_tests'), str(ROOT / 'tests')]
from test_web_engine import WebEngineFixture
from tls_fixture import Authority as TLSAuthority, TLSIngress
from test_installation import LOGIN, https_fixture, material, monit, plan, policy
from atraxis.installation import deployment
from atraxis.installation.connection import Connection
from atraxis.installation.engine import Engine, serialize
from atraxis.installation.filesystem import Root, DIRECTORY_FLAGS
from atraxis.installation.validation import InstallError


class GuidedEngineTests(WebEngineFixture):
    def setUp(self):
        super().setUp()
        self.ca = TLSAuthority(self.root, 'guided')
        self.tls = TLSIngress('http://127.0.0.1:' + str(self.engine_port), self.ca.leaf('engine'))
        self.addCleanup(self.tls.close)
        self.connection = Connection(self.tls.origin, 'bob', 'demo', 'cpu', self.first['revision'],
                                     False, self.tokens['bob'].encode(), self.ca.path.read_bytes())

    def test_real_client_tls_identity_rights_no_mutation_and_restart(self):
        self.connection.validate(policy())
        before = self.clients['alice'].audit('cpu')
        self.connection.check()
        self.assertEqual(self.clients['alice'].audit('cpu'), before)
        self.assertIsNone(self.clients['alice'].active('cpu')['revision'])
        self.stop('engine')
        self.start_engine()
        self.connection.check()
        self.assertEqual(self.clients['alice'].audit('cpu'), before)
        for connection, code in [
            (replace(self.connection, subject='alice'), 'engine_access_denied'),
            (replace(self.connection, organization='other'), 'engine_access_denied'),
            (replace(self.connection, token=b'x' * 43), 'engine_access_denied'),
            (replace(self.connection, ca=TLSAuthority(self.root, 'wrong').path.read_bytes()), 'engine_unavailable')]:
            with self.subTest(code=code), self.assertRaisesRegex(InstallError, code):
                connection.check()
        self.engine_config['resources'].append(dict(organization='demo', kind='server', id='denied'))
        for grant in self.engine_config['grants']:
            if grant['subject'] == 'bob':
                grant['scopes'] = [['server', 'denied']]
        self.write_engine()
        with self.assertRaisesRegex(InstallError, 'engine_revision_unavailable'):
            self.connection.check()

    def test_guided_deployment_serves_real_rule_over_verified_tls(self):
        with tempfile.TemporaryDirectory() as folder, https_fixture(payload=monit) as (url, ca, seen):
            root = Root(os.open(folder, DIRECTORY_FLAGS))
            self.addCleanup(root.close)
            doc = dict(plan(url), atropos=True)
            with socket.socket() as sock:
                sock.bind(('127.0.0.1', 0))
                doc['listen_port'] = sock.getsockname()[1]
            cert, key, server_ca = material()
            def launch(mode, parsed, directory):
                daemon = subprocess.Popen([sys.executable, '-m', 'atraxis', 'serve', '--config',
                    str(directory / 'atraxis.yml'), '--tls-cert', str(directory / 'server.crt'),
                    '--tls-key', str(directory / 'server.key')], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                self.addCleanup(lambda: (daemon.terminate(), daemon.wait(timeout=15)))
            engine = Engine(policy(url), root, deployment_modes=('systemd',), connection=self.connection)
            before = self.clients['alice'].audit('cpu')
            with patch.object(deployment, 'preflight'), patch.object(deployment, 'start', side_effect=launch):
                result = engine.prepare(serialize(doc), login=LOGIN, source_credentials={'monit': LOGIN},
                    certificate=cert, private_key=key, source_cas={'monit': ca}, deployment='systemd')
            self.assertEqual(result['status'], 'ready')
            conn = http.client.HTTPSConnection('127.0.0.1', doc['listen_port'],
                context=ssl.create_default_context(cadata=server_ca.decode()), timeout=5)
            self.addCleanup(conn.close)
            auth = base64.b64encode((LOGIN['username'] + ':' + LOGIN['password']).encode()).decode()
            conn.request('GET', '/ui/rules?name=cpu&revision=' + self.first['revision'],
                         headers={'Authorization': 'Basic ' + auth})
            response = conn.getresponse()
            self.assertEqual(response.status, 200)
            self.assertIn(self.first['revision'].encode(), response.read())
            self.assertEqual(self.clients['alice'].audit('cpu'), before)
            self.assertIsNone(self.clients['alice'].active('cpu')['revision'])
            self.assertGreaterEqual(len(seen), 2)
