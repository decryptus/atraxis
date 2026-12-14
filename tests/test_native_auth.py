"""Real loopback HTTP, private SQLite and scoped inventory; no external destinations."""
import base64
from contextlib import redirect_stdout, redirect_stderr
from dataclasses import replace
import http.client
import io
import json
import os
from pathlib import Path
import socket
import tempfile
import threading
import unittest
from unittest.mock import patch

import yaml
from httpdis.authentication import AuthenticationDenied, AuthenticationRequest

from atraxis.auth_commands import initialize
from atraxis.authentication import ACCOUNT_SCOPES, INVENTORY_SCOPE, AtraxisAuthProvider, open_service
from atraxis.cli import main
from atraxis.config import ConfigurationError, load_config
from atraxis.server import _Handler, build_context
from atraxis.account_store import AccountStore
from atraxis.accounts import Directory
from test_inventory_access import FixtureService, directory_fixture, profile_fixture

PASSWORD = 'synthetic-password-for-auth-tests'


class NativeWebTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.db = self.root / 'auth.db'
        initialize(self.db, 'alice', PASSWORD)
        self.service = open_service(self.db)
        self.addCleanup(self.service.store.close)
        self.service.provision('bob', PASSWORD, ACCOUNT_SCOPES)
        self.directory = AccountStore(self.root / 'directory.json')
        self.directory.apply(Directory(directory_fixture()), None)
        (self.root / 'access.yml').write_text(yaml.safe_dump(profile_fixture()))
        (self.root / 'access.yml').chmod(0o600)
        digest = '$2b$04$cC3Z6K0TXYbvpauV8vwo/Org9jBIMyWb4D4ujTCjLKzizgQLJ7QBG'
        (self.root / 'users').write_text('alice:' + digest + '\n')
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            self.port = sock.getsockname()[1]
        self.origin = 'http://127.0.0.1:' + str(self.port)
        self.path = self.root / 'config.yml'
        self.document = {'general': dict(auth_basic_file='users', auth_database='auth.db',
            auth_origin=self.origin, listen_port=self.port, inventory_access_file='access.yml')}
        self.path.write_text(yaml.safe_dump(self.document))
        self.context = build_context(load_config(self.path), FixtureService())
        started = threading.Event()
        self.context.named_commands['GET /healthz'].at_start = lambda options: started.set()
        self.thread = threading.Thread(target=lambda: self.context.run(http_req_handler=_Handler), daemon=True)
        self.thread.start()
        self.addCleanup(self.stop)
        self.assertTrue(started.wait(5))

    def stop(self):
        self.context.stop()
        self.thread.join(7)
        self.context.auth_store.close()
        self.assertFalse(self.thread.is_alive())

    def request(self, path, body=None, headers=None, method=None):
        fields = dict(headers or {})
        raw = None
        if body is not None:
            raw = json.dumps(body)
            fields.setdefault('Content-Type', 'application/json')
            fields.setdefault('Origin', self.origin)
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        try:
            connection.request(method or ('POST' if body is not None else 'GET'), path, raw, fields)
            response = connection.getresponse()
            return response.status, {key.title(): value for key, value in response.getheaders()}, response.read().decode()
        finally:
            connection.close()

    def login(self, username='alice'):
        code, headers, body = self.request('/auth/login', {'username': username, 'password': PASSWORD})
        self.assertEqual(code, 200, body)
        self.assertIn('HttpOnly', headers['Set-Cookie'])
        self.assertIn('SameSite=Strict', headers['Set-Cookie'])
        self.assertNotIn(PASSWORD, body)
        return {'Cookie': headers['Set-Cookie'].split(';')[0], 'X-CSRF-Token': json.loads(body)['csrf']}

    def test_login_preserves_live_inventory_grants(self):
        headers = self.login()
        code, _, body = self.request('/ui?organization=default', headers=headers)
        self.assertEqual(code, 200, body)
        self.assertIn('/auth', body)
        self.assertNotIn('hidden-source', body)
        self.assertEqual(self.request('/v1/status?organization=hidden', headers=headers)[0], 403)
        snapshot = self.directory.snapshot()
        snapshot['directory']['users'][0]['enabled'] = False
        self.directory.apply(Directory(snapshot['directory']), snapshot['revision'])
        self.assertEqual(self.request('/v1/status?organization=default', headers=headers)[0], 403)

    def test_api_tokens_scoped_to_inventory_and_revocable(self):
        headers = self.login()
        code, _, body = self.request('/auth/tokens', {}, headers)
        self.assertEqual(code, 201, body)
        token = json.loads(body)
        auth = {'Authorization': 'Bearer ' + token['token']}
        self.assertEqual(self.request('/v1/status?organization=default', headers=auth)[0], 200)
        self.assertEqual(self.request('/v1/status?organization=hidden', headers=auth)[0], 403)
        self.assertEqual(self.request('/ui', headers=auth)[0], 401)
        self.assertEqual(self.request('/auth/session', headers=auth)[0], 401)
        code, _, body = self.request('/auth/session', headers=headers)
        self.assertEqual(code, 200)
        self.assertNotIn(token['token'], body)
        self.assertEqual(len(json.loads(body)['tokens']), 1)
        self.assertEqual(self.request('/auth/revoke', {'credential_id': token['credential_id']}, self.login('bob'))[0], 401)
        self.assertEqual(self.request('/auth/revoke', {'credential_id': token['credential_id']}, headers)[0], 200)
        self.assertEqual(self.request('/v1/status?organization=default', headers=auth)[0], 401)

    def test_session_mutations_require_csrf_origin_and_json(self):
        headers = self.login()
        for extra in ({'X-CSRF-Token': ''}, {'Origin': 'https://other.example.test'},
                      {'Sec-Fetch-Site': 'cross-site'}, {'Host': 'other.example.test'},
                      {'Content-Type': 'text/plain'}):
            with self.subTest(extra=extra):
                self.assertEqual(self.request('/auth/tokens', {}, dict(headers, **extra))[0], 401)
        self.assertEqual(self.request('/auth/tokens', {'scopes': ['admin']}, headers)[0], 401)
        self.assertEqual(self.request('/auth/logout', {}, headers)[0], 200)
        self.assertEqual(self.request('/auth/session', headers=headers)[0], 401)

    def test_manual_setup_defaults_to_sibling_native_database(self):
        from atraxis.setup import candidate
        output = self.root / 'new.yml'
        _path, document = candidate(output=output, auth_origin=self.origin)
        self.assertEqual(document['general']['auth_database'], str(self.db))
        self.assertNotIn('auth_basic_file', document['general'])

    def test_basic_migration_warning_is_aggregate_and_only_at_startup(self):
        path = self.root / 'users'
        alice = path.read_text()
        path.write_text(alice + alice.replace('alice:', 'legacy:'))
        config = load_config(self.path)
        with self.assertLogs('atraxis.server', level='WARNING') as mixed:
            context = build_context(config, FixtureService())
        context.auth_store.close()
        self.assertEqual(len(mixed.output), 1)
        self.assertIn('1 Basic account', mixed.output[0])
        self.assertNotIn('legacy', mixed.output[0])
        with self.assertLogs('atraxis.server', level='WARNING') as basic:
            build_context(replace(config, auth_database=None, auth_origin=None), FixtureService())
        self.assertEqual(len(basic.output), 1)
        self.assertIn('2 Basic account', basic.output[0])
        path.write_text(alice)
        with self.assertNoLogs('atraxis.server', level='WARNING'):
            build_context(config, FixtureService()).auth_store.close()
            build_context(replace(config, auth_basic_file=None), FixtureService()).auth_store.close()

    def test_no_fallback_or_mixed_credentials(self):
        headers = self.login()
        basic = 'Basic ' + base64.b64encode(b'alice:synthetic-password').decode()
        for value in (basic, 'Bearer invalid'):
            self.assertEqual(self.request('/healthz', headers=dict(headers, Authorization=value))[0], 401)
        self.assertEqual(self.request('/healthz', headers={'Authorization': basic})[0], 200)
        self.assertEqual(self.request('/healthz', headers={'Authorization': 'Bearer invalid'})[0], 401)
        self.assertEqual(self.request('/ui')[0:1], (303,))
        self.assertEqual(self.request('/v1/status')[0], 401)
        self.assertEqual(self.request('/auth/login', {'username': 'alice', 'password': PASSWORD}, {'Origin': 'https://bad.example.test'})[0], 401)

    def test_revocation_password_reset_restart_and_expiry(self):
        headers = self.login()
        token = self.service.issue_token('alice', (INVENTORY_SCOPE,), 30)
        reopened = open_service(self.db)
        try:
            self.assertEqual(reopened.authenticate_token(token.secret).principal, 'alice')
        finally:
            reopened.store.close()
        with patch.object(self.context.auth_provider.service, 'clock', return_value=token.expires_at + 1):
            self.assertEqual(self.request('/healthz', headers={'Authorization': 'Bearer ' + token.secret})[0], 401)
        self.service.provision('alice', PASSWORD + '-new', ACCOUNT_SCOPES)
        self.assertEqual(self.request('/auth/session', headers=headers)[0], 401)

    def test_disabled_native_account_and_database_failure_fail_closed(self):
        headers = self.login()
        self.service.disable('alice')
        self.assertEqual(self.request('/auth/session', headers=headers)[0], 401)
        self.assertEqual(self.request('/auth/login', {'username': 'alice', 'password': PASSWORD})[0], 401)
        self.db.chmod(0o644)
        self.assertEqual(self.request('/auth/session', headers=headers)[0], 503)

    def test_form_transport_is_narrow_and_still_requires_business_csrf(self):
        headers = self.login()
        provider = self.context.auth_provider
        values = tuple((k.lower(), v) for k, v in dict(headers, Host=self.origin.removeprefix('http://'),
            Origin=self.origin, **{'Content-Type': 'application/x-www-form-urlencoded'}).items())
        request = AuthenticationRequest('POST', '/ui/rules/edit', values, '127.0.0.1')
        self.assertEqual(provider.authenticate(request).principal, 'alice')
        with self.assertRaises(AuthenticationDenied):
            provider.authenticate(request._replace(path='/auth/tokens'))

    def test_host_headers_cookie_security_and_cross_site_reads(self):
        headers = self.login()
        self.assertEqual(self.request('/ui', headers=dict(headers, **{'Sec-Fetch-Site': 'cross-site'}))[0], 303)
        self.assertEqual(self.request('/auth/session', headers=dict(headers, Cookie=headers['Cookie'] + '; ' + headers['Cookie']))[0], 401)
        secure = AtraxisAuthProvider(self.service, 'https://inventory.example.test')
        grant = self.service.login('alice', PASSWORD, '127.0.0.1')
        cookie = secure.browser.cookie(grant.secret, 3600)
        self.assertTrue(cookie.startswith('__Host-atraxis-session='))
        self.assertIn('; Secure', cookie)
        self.assertNotIn('Domain=', cookie)


class AuthenticationSetupTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def call(self, args):
        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            result = main(args)
        self.assertNotIn(PASSWORD, output.getvalue())
        return result, output.getvalue()

    def test_explicit_init_and_config_migration_preserve_original(self):
        password_file = self.root / 'password'
        password_file.write_text(PASSWORD + '\n')
        password_file.chmod(0o600)
        database = self.root / 'auth.db'
        args = ['auth', 'init', '--database', str(database), '--username', 'reader', '--password-file', str(password_file)]
        self.assertEqual(self.call(args)[0], 0)
        self.assertEqual(self.call(args)[0], 1)
        (self.root / 'users').write_text('reader:synthetic-hash\n')
        config = self.root / 'config.yml'
        config.write_text('general:\n  auth_basic_file: users\n')
        original = config.read_bytes()
        candidate = self.root / 'candidate.yml'
        configure = ['auth', 'configure', '--config', str(config), '--database', str(database),
                     '--origin', 'https://inventory.example.test', '--output', str(candidate)]
        self.assertEqual(self.call(configure)[0], 0)
        self.assertFalse(candidate.exists())
        self.assertEqual(self.call(configure + ['--write'])[0], 0)
        self.assertEqual(config.read_bytes(), original)
        self.assertIsNotNone(load_config(candidate).auth_basic_file)
        self.assertEqual(self.call(configure + ['--write'])[0], 1)

    def test_missing_insecure_and_inconsistent_auth_config_rejected(self):
        database = self.root / 'auth.db'
        initialize(database, 'reader', PASSWORD)
        path = self.root / 'config.yml'
        general = dict(auth_database='auth.db', auth_origin='https://inventory.example.test')
        for changes in (dict(auth_database='missing'), dict(auth_origin='https://inventory.example.test/'),
                        dict(auth_origin='http://external.example.test')):
            path.write_text(yaml.safe_dump({'general': dict(general, **changes)}))
            with self.assertRaises(ConfigurationError):
                load_config(path)
        path.write_text(yaml.safe_dump({'general': general}))
        self.assertIsNone(load_config(path).auth_basic_file)
        database.chmod(0o644)
        with self.assertRaises(ConfigurationError):
            load_config(path)

    def test_private_cli_token_file_and_disable(self):
        database = self.root / 'auth.db'
        initialize(database, 'reader', PASSWORD)
        output = self.root / 'api.token'
        args = ['auth', 'issue-token', '--database', str(database), '--username', 'reader', '--output', str(output)]
        result, text = self.call(args)
        self.assertEqual(result, 0, text)
        token = output.read_text().strip()
        self.assertNotIn(token, text)
        self.assertEqual(output.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.call(args)[0], 1)
        service = open_service(database)
        try:
            self.assertEqual(service.authenticate_token(token).principal, 'reader')
            self.assertEqual(self.call(['auth', 'disable-user', '--database', str(database), '--username', 'reader'])[0], 0)
            with self.assertRaises(AuthenticationDenied):
                service.authenticate_token(token)
        finally:
            service.store.close()
