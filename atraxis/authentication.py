"""Atraxis transport policy over HTTPdis authentication; business grants stay separate."""
from pathlib import Path
import os
import stat

from httpdis.authentication import AuthenticationDenied, AuthenticationRequest, Identity, AUTH_HEADER_NAMES
from httpdis.auth_backend import Argon2Passwords, LocalAuthService
from httpdis.auth_browser import BrowserAuthProvider, SAFE_METHODS, browser_origin
from httpdis.auth_sqlite import SQLiteAuthStore
from httpdis.httpdis import HttpAuthentication

INVENTORY_SCOPE = 'inventory:read'
WEB_SCOPE = 'web:access'
ACCOUNT_SCOPES = (INVENTORY_SCOPE, WEB_SCOPE)
API_READ_PATHS = frozenset(('/healthz', '/readyz', '/v1/status', '/v1/inventory/search'))
# These handlers independently consume a single-use actor/operation-bound form
# token and verify their configured origin before any write. No generic POST bypass.
FORM_PATHS = frozenset(
    ['/ui/rules/' + name for name in ('create', 'import', 'edit', 'test', 'activate',
     'rollback', 'deactivate', 'simulate', 'simulate-confirm', 'dispatch',
     'dispatch-confirm', 'reconcile', 'reconcile-confirm', 'archive', 'unarchive', 'delete')]
    + ['/ui/accounts/' + name for name in ('review', 'commit')]
    + ['/ui/inventory-access/' + name for name in ('review', 'commit')]
    + ['/ui/configuration/' + name for name in ('review', 'commit')])


def database_path(value, config_path, *, existing=True):
    path = Path(value)
    if not path.is_absolute():
        path = Path(config_path).absolute().parent / path
    parent = path.parent.stat()
    if parent.st_uid != os.geteuid() or not stat.S_ISDIR(parent.st_mode) or parent.st_mode & 0o022:
        raise ValueError('invalid_authentication_directory')
    try:
        info = path.lstat()
    except FileNotFoundError:
        if existing:
            raise ValueError('authentication_database_missing') from None
    else:
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or info.st_mode & 0o077 or info.st_nlink != 1):
            raise ValueError('invalid_authentication_database')
    return str(path)


def open_service(filename):
    # Startup must never silently create an empty store after a missing mount.
    filename = database_path(filename, '.', existing=True)
    store = SQLiteAuthStore(filename)
    try:
        return LocalAuthService(store, Argon2Passwords())
    except BaseException:
        store.close()
        raise


def request_from_handler(handler):
    request = AuthenticationRequest(handler.command, handler.path.split('?', 1)[0],
        tuple((key.lower(), value) for key, value in handler.headers.items()
              if key.lower() in AUTH_HEADER_NAMES), handler.client_address[0])
    for name in AUTH_HEADER_NAMES:
        request.header(name)
    return request


class AtraxisAuthProvider:
    challenge = 'Bearer'

    def __init__(self, service, origin, basic_file=None):
        self.service = service
        self.browser = BrowserAuthProvider(service, browser_origin(origin), cookie_prefix='atraxis')
        self.basic = HttpAuthentication(basic_file, realm='Atraxis').parse_file() if basic_file else None
        if self.basic is not None and not self.basic.users:
            raise ValueError('empty_authentication_file')

    def authenticate(self, request):
        for name in AUTH_HEADER_NAMES:
            request.header(name)
        authorization = request.header('authorization')
        session = self.browser.session_secret(request)
        if authorization is not None:
            if session is not None:
                raise AuthenticationDenied()
            if authorization.partition(' ')[0].lower() == 'basic':
                if self.basic is None or not self.basic.valid_authorization(authorization):
                    raise AuthenticationDenied()
                return Identity(self.basic.user, 'basic')
            identity = self.browser.authenticate(request)
            if (request.method not in SAFE_METHODS or request.path not in API_READ_PATHS
                    or INVENTORY_SCOPE not in identity.scopes):
                raise AuthenticationDenied()
            return identity
        if request.method == 'POST' and request.path in FORM_PATHS:
            # Existing HTML forms do not carry the JSON transport's CSRF header.
            # Their own single-use form token is mandatory in the route handler.
            self.browser.require_browser(request)
            if (request.header('origin') != self.browser.origin
                    or request.header('content-type', '').split(';', 1)[0].strip().lower()
                    != 'application/x-www-form-urlencoded'):
                raise AuthenticationDenied()
            identity = self.service.authenticate_session(session)
        else:
            identity = self.browser.authenticate(request)
        if WEB_SCOPE not in identity.scopes:
            raise AuthenticationDenied()
        return identity
