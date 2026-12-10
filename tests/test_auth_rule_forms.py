"""Session transport retains real rule form confirmations and scoped client calls."""
import http.client
from urllib.parse import urlencode, urlsplit
import unittest

from atraxis.auth_commands import initialize
from atraxis.authentication import ACCOUNT_SCOPES, AtraxisAuthProvider, open_service
import test_web_rule_editor as editor_fixture
from web_editor_fixture import ORIGIN


class SessionRuleFormTests(unittest.TestCase):
    def setUp(self):
        # Reuse the existing independent-client fixture, not its Basic transport.
        self.fixture = editor_fixture.EditorTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        database = self.fixture.root / 'native-auth.db'
        initialize(database, 'alice', 'synthetic-session-rule-password')
        self.service = open_service(database)
        self.addCleanup(self.service.store.close)
        self.service.provision('bob', 'synthetic-session-rule-password', ACCOUNT_SCOPES)
        provider = AtraxisAuthProvider(self.service, ORIGIN)
        self.fixture.context.auth_provider = provider
        self.fixture.context.auth_challenge = 'Bearer'
        self.cookies = {}
        for username in ('alice', 'bob'):
            grant = self.service.login(username, 'synthetic-session-rule-password', '127.0.0.1')
            self.cookies[username] = provider.browser.cookie(grant.secret, 3600).split(';')[0]
        self.fixture.request = self.request

    def request(self, path, *, user='alice', method='GET', body=None, extra=None):
        headers = {'Cookie': self.cookies[user], 'Host': urlsplit(ORIGIN).netloc}
        if body is not None:
            headers.update({'Content-Type': 'application/x-www-form-urlencoded', 'Origin': ORIGIN})
            if isinstance(body, dict):
                body = urlencode(body).encode()
        headers.update(extra or {})
        connection = http.client.HTTPConnection('127.0.0.1', self.fixture.port, timeout=5)
        try:
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read().decode()
        finally:
            connection.close()

    def test_exact_revision_and_single_use_confirmation_survive_sessions(self):
        self.fixture.test_save_preserves_scope_and_expected_revision_redirects_without_activation()

    def test_missing_cross_actor_and_cross_origin_forms_never_write(self):
        self.assertEqual(self.fixture.save('x' * 43)[0], 403)
        self.assertEqual(self.fixture.save(self.fixture.token(), user='bob')[0], 403)
        self.assertEqual(self.fixture.save(self.fixture.token(), extra={'Origin': 'https://other.example.test'})[0], 401)
        self.assertFalse(any(call[0] == 'save_draft' for call in self.fixture.calls))

    def test_permission_revocation_after_review_still_blocks_write(self):
        self.fixture.test_mapping_change_and_revocation_block_old_forms()
