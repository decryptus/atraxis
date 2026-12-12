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
            doc = dict(plan(url), atropos=True, access_mode='basic')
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

    def test_explicit_recovery_after_restart_preserves_rule_state_and_private_bundle(self):
        from atraxis.installation import lifecycle
        with tempfile.TemporaryDirectory() as folder, https_fixture(payload=monit) as (url, ca, seen):
            root = Root(os.open(folder, DIRECTORY_FLAGS))
            self.addCleanup(root.close)
            doc = dict(plan(url), atropos=True, access_mode='basic')
            with socket.socket() as sock:
                sock.bind(('127.0.0.1', 0))
                doc['listen_port'] = sock.getsockname()[1]
            cert, key, _ = material()
            processes = []
            def launch(mode, parsed, directory):
                processes.append(subprocess.Popen([sys.executable, '-m', 'atraxis', 'serve', '--config',
                    str(directory / 'atraxis.yml'), '--tls-cert', str(directory / 'server.crt'),
                    '--tls-key', str(directory / 'server.key')], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
            def stop(*args):
                for process in processes:
                    if process.poll() is None:
                        process.terminate()
                        process.wait(timeout=15)
            self.addCleanup(stop)
            engine = Engine(policy(url), root, deployment_modes=('systemd',), connection=self.connection)
            original_check = Connection.check
            attempts = []
            def uncertain_after_start(connection):
                attempts.append(True)
                if len(attempts) == 2:
                    raise InstallError('engine_unavailable', 'engine')
                return original_check(connection)
            with patch.object(deployment, 'preflight'), patch.object(deployment, 'start', side_effect=launch), \
                 patch.object(Connection, 'check', uncertain_after_start):
                with self.assertRaisesRegex(InstallError, 'startup_uncertain'):
                    engine.prepare(serialize(doc), login=LOGIN, source_credentials={'monit': LOGIN},
                        certificate=cert, private_key=key, source_cas={'monit': ca}, deployment='systemd')
            self.assertEqual(len(attempts), 2)
            directory = Path(folder) / doc['name']
            before = {p.name: p.read_bytes() for p in directory.iterdir()}
            audit = self.clients['alice'].audit('cpu')
            stop()
            self.stop('engine')
            self.start_engine()
            report = lifecycle.review(engine, root, 'recover', doc['name'], LOGIN)
            with patch.object(lifecycle, 'manager_stop', side_effect=stop), \
                 patch.object(deployment, 'start', side_effect=launch):
                result = lifecycle.apply(engine, root, 'recover', doc['name'], LOGIN, report['review_sha256'])
            self.assertEqual(result['status'], 'ready')
            self.assertEqual({p.name: p.read_bytes() for p in directory.iterdir()}, before)
            self.assertEqual(self.clients['alice'].audit('cpu'), audit)
            self.assertIsNone(self.clients['alice'].active('cpu')['revision'])

    def test_native_upgrade_and_rollback_between_installed_environments(self):
        from atraxis.installation import lifecycle
        from atraxis.installation.validation import parse
        prior_python = os.environ.get('ATRAXIS_PRIOR_PYTHON')
        if not prior_python or not Path(prior_python).is_file() or prior_python == sys.executable:
            raise RuntimeError('ATRAXIS_PRIOR_PYTHON must name a second separately installed Atraxis environment')
        with tempfile.TemporaryDirectory() as folder, https_fixture(payload=monit) as (url, ca, seen):
            root = Root(os.open(folder, DIRECTORY_FLAGS))
            self.addCleanup(root.close)
            doc = dict(plan(url), atropos=True, access_mode='basic')
            with socket.socket() as sock:
                sock.bind(('127.0.0.1', 0))
                doc['listen_port'] = sock.getsockname()[1]
            cert, key, _ = material()
            # Bootstrap a prior generated bundle in the old installed environment.
            # Only synthetic credentials cross anonymous stdin; no argv secrets.
            code = '''import json, os, sys
from pathlib import Path
from atraxis.installation.engine import Engine
from atraxis.installation.connection import Connection
from atraxis.installation.filesystem import Root, DIRECTORY_FLAGS
from atraxis.installation.validation import Authority, parse
v = json.load(sys.stdin)
r = Root(os.open(v['folder'], DIRECTORY_FLAGS))
c = v['connection']; c['token'] = c['token'].encode(); c['ca'] = c['ca'].encode()
e = Engine(Authority((v['url'],), ('127.0.0.0/8',)), r, deployment_modes=('systemd',), connection=Connection(**c))
p = parse(v['plan'])
f = e.bundle(p, v['login'], {'monit': v['login']}, v['cert'].encode(), v['key'].encode(),
             {'monit': v['ca'].encode()}, 'systemd', Path(v['folder']) / p.name)
r.create(p.name, f)
r.close()
'''
            connection = self.connection.review()
            connection.pop('permission_check')
            connection.pop('workers_started')
            connection.update(token=self.connection.token.decode(), ca=self.connection.ca.decode())
            payload = dict(folder=folder, plan=doc, login=LOGIN, url=url, cert=cert.decode(),
                           key=key.decode(), ca=ca.decode(), connection=connection)
            bootstrap = subprocess.run([prior_python, '-I', '-c', code], input=json.dumps(payload).encode(),
                                       capture_output=True, timeout=30)
            self.assertEqual(bootstrap.returncode, 0, 'Prior installed bundle bootstrap failed')
            processes = []
            def launch(mode, parsed, directory):
                identity = json.loads((directory / 'installation.json').read_bytes())['runtime']
                processes.append(subprocess.Popen([identity['python'], '-I', '-m', 'atraxis', 'serve',
                    '--config', str(directory / 'atraxis.yml'), '--tls-cert', str(directory / 'server.crt'),
                    '--tls-key', str(directory / 'server.key')], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
            def stop(*args):
                for process in processes:
                    if process.poll() is None:
                        process.terminate()
                        process.wait(timeout=15)
            self.addCleanup(stop)
            old = Path(folder) / doc['name']
            original = {p.name: p.read_bytes() for p in old.iterdir()}
            launch('systemd', parse(doc), old)
            deployment.verify(parse(doc), cert, LOGIN)
            engine = Engine(policy(url), root, deployment_modes=('systemd',), connection=self.connection)
            audit = self.clients['alice'].audit('cpu')
            with patch.object(deployment, 'preflight'), \
                 patch.object(lifecycle, 'manager_stop', side_effect=stop), \
                 patch.object(deployment, 'start', side_effect=launch):
                report = lifecycle.review(engine, root, 'upgrade', doc['name'], LOGIN, 'replacement')
                result = lifecycle.apply(engine, root, 'upgrade', doc['name'], LOGIN,
                                         report['review_sha256'], 'replacement')
                self.assertEqual(result['name'], 'replacement')
                report = lifecycle.review(engine, root, 'rollback', 'replacement', LOGIN, doc['name'])
                result = lifecycle.apply(engine, root, 'rollback', 'replacement', LOGIN,
                                         report['review_sha256'], doc['name'])
                self.assertEqual(result['name'], doc['name'])
            self.assertEqual({p.name: p.read_bytes() for p in old.iterdir()}, original)
            self.assertEqual(self.clients['alice'].audit('cpu'), audit)
            self.assertIsNone(self.clients['alice'].active('cpu')['revision'])

    def test_textual_review_and_start_connects_the_real_engine(self):
        import asyncio
        from atraxis.installation.validation import parse
        from atraxis.installation.wizard import InstallWizard
        from textual.widgets import Checkbox, Input, Select, Static
        with tempfile.TemporaryDirectory() as folder, https_fixture(payload=monit) as (url, ca, seen):
            root = Root(os.open(folder, DIRECTORY_FLAGS))
            self.addCleanup(root.close)
            doc = plan(url)
            with socket.socket() as sock:
                sock.bind(('127.0.0.1', 0))
                doc['listen_port'] = sock.getsockname()[1]
            cert, key, _ = material()
            engine = Engine(policy(url), root, deployment_modes=('systemd',), connection=self.connection)
            def launch(mode, parsed, directory):
                daemon = subprocess.Popen([sys.executable, '-m', 'atraxis', 'serve', '--config',
                    str(directory / 'atraxis.yml'), '--tls-cert', str(directory / 'server.crt'),
                    '--tls-key', str(directory / 'server.key')], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                self.addCleanup(lambda: (daemon.terminate(), daemon.wait(timeout=15)))
            app = InstallWizard(engine, parse(doc), cert, key, {'monit': ca})
            audit = self.clients['alice'].audit('cpu')
            async def journey():
                async with app.run_test(size=(110, 40)) as pilot:
                    app.query_one('#deployment', Select).value = 'systemd'
                    self.assertFalse(app.query_one('#atropos', Checkbox).value)
                    app.query_one('#atropos', Checkbox).value = True
                    await pilot.click('#next')
                    for field, value in [('login', LOGIN['username']), ('password', LOGIN['password']),
                                         ('user-0', LOGIN['username']), ('secret-0', LOGIN['password'])]:
                        app.query_one('#' + field, Input).value = value
                    await pilot.pause(0.4)
                    await pilot.click('#next')
                    self.assertEqual(app.step, 2)
                    review = str(app.query_one('#review', Static).content)
                    self.assertIn(self.connection.subject, review)
                    self.assertIn(self.connection.revision, review)
                    self.assertNotIn(self.connection.token.decode(), review)
                    self.assertEqual(seen, [])
                    await pilot.pause(0.4)
                    await pilot.click('#next')
                    await pilot.pause()
                    self.assertTrue(app.prepared, str(app.query_one('#error', Static).content))
            with patch.object(deployment, 'preflight'), patch.object(deployment, 'start', side_effect=launch):
                asyncio.run(journey())
            self.assertEqual(self.clients['alice'].audit('cpu'), audit)
            self.assertIsNone(self.clients['alice'].active('cpu')['revision'])
