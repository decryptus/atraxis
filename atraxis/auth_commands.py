"""Explicit, local-owner authentication provisioning; never takes secrets in argv."""
import getpass
import json
import os
from pathlib import Path
import sys

import yaml
from httpdis.auth_backend import Argon2Passwords, LocalAuthService
from httpdis.auth_sqlite import SQLiteAuthStore

from atraxis.authentication import ACCOUNT_SCOPES, INVENTORY_SCOPE, database_path, open_service

MAX_PASSWORD_FILE_BYTES = 1025


def password(options):
    if options.password_file:
        from atraxis.installation.batch import read_private
        value = read_private(options.password_file, MAX_PASSWORD_FILE_BYTES).decode('utf-8').removesuffix('\n')
    else:
        value = getpass.getpass('Password: ')
        if value != getpass.getpass('Confirm password: '):
            raise ValueError('password_mismatch')
    if not 16 <= len(value) or len(value.encode('utf-8')) > 1024 or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValueError('invalid_password')
    return value


def principal(value):
    if (type(value) is not str or not 1 <= len(value) <= 128
            or ':' in value or any(ord(c) < 32 or ord(c) == 127 for c in value)):
        raise ValueError('invalid_principal')
    return value


def initialize(filename, username, secret):
    filename = database_path(filename, '.', existing=False)
    # Reserve exclusively: init never resets an existing database or follows a link.
    fd = os.open(filename, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    os.close(fd)
    store = SQLiteAuthStore(filename)
    try:
        service = LocalAuthService(store, Argon2Passwords())
        service.provision(principal(username), secret, ACCOUNT_SCOPES)
    finally:
        store.close()


def add_parser(commands):
    parser = commands.add_parser('auth', help='local authentication setup, accounts and API tokens')
    actions = parser.add_subparsers(dest='auth_command', required=True)
    for action in ('init', 'add-user', 'set-password', 'disable-user', 'issue-token', 'revoke-token'):
        item = actions.add_parser(action)
        item.add_argument('--database', required=True)
        if action != 'revoke-token':
            item.add_argument('--username', required=True)
        if action in ('init', 'add-user', 'set-password'):
            item.add_argument('--password-file', help='private UTF-8 file; otherwise use a hidden prompt')
        if action == 'issue-token':
            item.add_argument('--output', required=True, help='new private token file; never overwritten')
            item.add_argument('--ttl', type=int, default=86400, help='lifetime in seconds, up to 30 days')
        if action == 'revoke-token':
            item.add_argument('--credential-id', required=True)
    configure = actions.add_parser('configure', help='preview or write a new config with sessions and Bearer')
    configure.add_argument('--config', required=True)
    configure.add_argument('--database', required=True)
    configure.add_argument('--origin', required=True)
    configure.add_argument('--output', required=True)
    configure.add_argument('--disable-basic', action='store_true')
    configure.add_argument('--write', action='store_true')


def configure(options):
    from atraxis.config import load_document, parse_config
    from atraxis.setup import write_config
    old, new = Path(options.config).absolute(), Path(options.output).absolute()
    # Relative source/profile paths keep their exact meaning. Do not relocate secrets.
    if old.parent != new.parent or old == new:
        raise ValueError('configuration_must_be_a_new_sibling')
    document = load_document(old)
    parse_config(document, old)
    database = database_path(options.database, '.', existing=True)
    service = open_service(database)
    try:
        with service.store.transaction() as tx:
            if not any(row['enabled'] and 'web:access' in row['scopes'] for _, row in tx.items('accounts')):
                raise ValueError('authentication_account_missing')
    finally:
        service.store.close()
    document['general'].update(auth_database=database, auth_origin=options.origin)
    if options.disable_basic:
        document['general'].pop('auth_basic_file', None)
    parse_config(document, new)
    if options.write:
        write_config(new, document)
        print('Configuration created. Review and switch the service configuration explicitly; no service was restarted.')
    else:
        print('# Preview only. Existing configuration and services are unchanged.')
        print(yaml.safe_dump(document, sort_keys=False), end='')


def main(options):
    service = None
    try:
        if options.auth_command == 'configure':
            configure(options)
            return 0
        if hasattr(options, 'username'):
            principal(options.username)
        if options.auth_command == 'init':
            initialize(options.database, options.username, password(options))
        else:
            service = open_service(options.database)
            if options.auth_command in ('add-user', 'set-password'):
                secret = password(options)
                with service.store.transaction() as tx:
                    existing = tx.get('accounts', options.username)
                if (existing is None) != (options.auth_command == 'add-user'):
                    raise ValueError('account_state_mismatch')
                service.provision(options.username, secret,
                                  ACCOUNT_SCOPES if existing is None else existing['scopes'])
            elif options.auth_command == 'disable-user':
                service.disable(options.username)
            elif options.auth_command == 'issue-token':
                output = database_path(options.output, '.', existing=False)
                with os.fdopen(os.open(output, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600), 'w') as stream:
                    grant = service.issue_token(options.username, (INVENTORY_SCOPE,), options.ttl)
                    try:
                        stream.write(grant.secret + '\n')
                        stream.flush()
                        os.fsync(stream.fileno())
                    except BaseException:
                        service.revoke_token(grant.credential_id)
                        raise
                print(json.dumps({'credential_id': grant.credential_id, 'expires': grant.expires_at}))
            else:
                key = options.credential_id
                if len(key) != 64 or any(c not in '0123456789abcdef' for c in key):
                    raise ValueError('invalid_credential_id')
                service.revoke_token(key)
        print('Authentication operation completed.')
        return 0
    except Exception:
        print('Authentication operation failed. Check private files, account state and the auth extra. No service was restarted.', file=sys.stderr)
        return 1
    finally:
        if service is not None:
            service.store.close()
