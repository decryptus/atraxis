"""Reviewed maintenance of immutable guided bundles; never migrates application data."""
from contextlib import contextmanager
from dataclasses import replace
import fcntl
import hashlib
import hmac
import json
import os
from pathlib import Path
import stat
import sys
from uuid import uuid4

from atraxis.installation import deployment, runtime
from atraxis.installation.engine import seal, serialize
from atraxis.installation.filesystem import DIRECTORY_FLAGS, MAX_BUNDLE_FILES, MAX_BUNDLE_BYTES, MAX_FILE_BYTES
from atraxis.installation.host import _read
from atraxis.installation.validation import InstallError, credentials, decode, identifier, parse, require, credential_filename

OPERATIONS = ('recover', 'upgrade', 'rollback')
METADATA_FIELDS = frozenset(('version', 'mode', 'runtime'))


@contextmanager
def locked(root):
    root._check()
    try:
        fcntl.flock(root.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise InstallError('operation_busy', 'destination') from None
    try:
        yield
    finally:
        fcntl.flock(root.fd, fcntl.LOCK_UN)


def snapshot(root, name):
    identifier(name)
    root._check()
    fd = None
    try:
        fd = os.open(name, DIRECTORY_FLAGS, dir_fd=root.fd)
        info = os.fstat(fd)
        require(info.st_uid == os.geteuid() and stat.S_IMODE(info.st_mode) == 0o700, 'invalid_bundle')
        names = []
        with os.scandir(fd) as entries:
            for entry in entries:
                names.append(entry.name)
                require(len(names) <= MAX_BUNDLE_FILES, 'invalid_bundle')
        require({'complete.json', 'installation.json', 'plan.json'} <= set(names),
                'unsupported_installation')
        files = {name: _read(fd, name, MAX_FILE_BYTES) for name in names}
        require(sum(map(len, files.values())) <= MAX_BUNDLE_BYTES, 'invalid_bundle')
        manifest = decode(files['complete.json'])
        require(type(manifest) is dict and set(manifest) == {'version', 'state', 'sha256'}
                and type(manifest['version']) is int and manifest['version'] == 1
                and manifest['state'] == 'prepared' and type(manifest['sha256']) is dict,
                'unsupported_installation')
        expected = {key: hashlib.sha256(value).hexdigest() for key, value in files.items() if key != 'complete.json'}
        require(manifest['sha256'] == expected, 'invalid_bundle')
        metadata = decode(files['installation.json'])
        require(type(metadata) is dict and set(metadata) in (METADATA_FIELDS, METADATA_FIELDS | {'auth_installation', 'auth_admin'})
                and type(metadata['version']) is int and metadata['version'] == 1
                and metadata['mode'] in deployment.MODES, 'unsupported_installation')
        document = decode(files['plan.json'])
        # Historical sealed installations predate the access_mode field and used Basic.
        require(type(document) is dict, 'invalid_bundle')
        document.setdefault('access_mode', 'basic')
        plan = parse(document)
        if plan.access_mode == 'bearer':
            require(metadata['mode'] == 'systemd', 'unsupported_installation')
            identifier(metadata['auth_installation'])
            identifier(metadata['auth_admin'])
        else:
            require(set(metadata) == METADATA_FIELDS and 'users.htpasswd' in files, 'unsupported_installation')
        require(plan.name == name and metadata['runtime']['mode'] == metadata['mode'], 'invalid_bundle')
        return plan, metadata, files
    except (OSError, KeyError, TypeError):
        raise InstallError('invalid_bundle', 'destination') from None
    finally:
        if fd is not None:
            os.close(fd)


def login_matches(login, data):
    login = credentials(login, login=True)
    try:
        row = data.decode('ascii').rstrip('\n')
        user, hashed = row.split(':')
        require(user == login['username'] and hashed.startswith('$6$rounds=200000$'),
                'authentication_failed', 'credentials')
        if sys.version_info >= (3, 13):
            import legacycrypt as crypt
        else:
            import crypt
        require(hmac.compare_digest(crypt.crypt(login['password'], hashed) or '', hashed),
                'authentication_failed', 'credentials')
    except (ValueError, UnicodeError):
        raise InstallError('authentication_failed', 'credentials') from None


def checked(engine, root, name, login):
    plan, metadata, files = snapshot(root, name)
    engine.preview(files['plan.json'])
    mode = metadata['mode']
    require(mode in engine.deployment_modes, 'deployment_denied', 'destination')
    if plan.access_mode == 'basic':
        login_matches(login, files['users.htpasswd'])
    else:
        from atraxis.authentication import open_service
        credentials(login, login=True)
        require(login['username'] == metadata['auth_admin'], 'authentication_failed', 'credentials')
        directory = deployment.host_directory(root, name)
        service = open_service(deployment.auth_database(directory, metadata['auth_installation']))
        try:
            with service.store.transaction() as tx:
                account = tx.get('accounts', login['username'])
            require(account and account['enabled'] and service.passwords.verify(account['hash'], login['password']),
                    'authentication_failed', 'credentials')
        finally:
            service.store.close()
    runtime.verify(metadata['runtime'])
    directory = deployment.host_directory(root, name)
    # Only the generated reference configuration is supported. Extra databases,
    # account profiles, journals and custom units are refused, never dropped.
    expected = deployment.render(mode, plan, login, directory, connection=engine.connection,
                                 auth_installation=metadata.get('auth_installation'))
    if mode == 'systemd':
        unit = f'atraxis-{name}.service'
        require(type(metadata['runtime'].get('python')) is str, 'unsupported_installation')
        expected[unit] = expected[unit].replace(sys.executable.encode(), metadata['runtime']['python'].encode())
    else:
        compose = json.loads(expected['compose.yaml'])
        compose['services']['web']['image'] = metadata['runtime']['web']
        compose['services']['tls']['image'] = metadata['runtime']['proxy']
        expected['compose.yaml'] = json.dumps(compose, indent=2).encode()
    if plan.access_mode == 'basic':
        expected['users.htpasswd'] = files['users.htpasswd']
    if plan.atropos:
        expected.update(engine.connection.render(login['username']))
    base = {'plan.json', 'complete.json', 'installation.json', 'server.crt', 'server.key'}
    source_files = {name for s in plan.sources for name in (credential_filename(s), f'source-{s.source_id}.ca.pem')}
    require(set(files) == base | source_files | set(expected), 'unsupported_installation')
    require(all(files[key] == value for key, value in expected.items()), 'unsupported_installation')
    secrets = {s.source_id: ({'token': files[credential_filename(s)].decode('ascii').removesuffix('\n')}
              if s.auth_mode == 'bearer' else decode(files[credential_filename(s)])) for s in plan.sources}
    cas = {s.source_id: files[f'source-{s.source_id}.ca.pem'] for s in plan.sources}
    login, secrets, cas = engine.validate_materials(plan, login, secrets, files['server.crt'], files['server.key'], cas)
    return plan, metadata, files, secrets, cas


def review(engine, root, operation, name, login, target=None):
    require(operation in OPERATIONS)
    plan, metadata, files, _secrets, _cas = checked(engine, root, name, login)
    if operation == 'recover':
        require(target is None)
    else:
        identifier(target)
        require(target != name)
    report = dict(status='unverified', operation=operation, installation=name, target=target,
                  deployment=metadata['mode'], plan=plan.document(), runtime=metadata['runtime'],
                  bundle_sha256=hashlib.sha256(files['complete.json']).hexdigest(),
                  engine=engine.connection.review() if plan.atropos else None,
                  interruption=True, automatic_retry=False, data_migration=False)
    if operation == 'upgrade':
        new_runtime = runtime.current(metadata['mode'])
        require(new_runtime != metadata['runtime'], 'runtime_changed')
        if metadata['mode'] == 'systemd':
            require(new_runtime['python'] != metadata['runtime']['python'], 'runtime_changed')
        report['target_runtime'] = new_runtime
        deployment.preflight(metadata['mode'], replace(plan, name=target), deployment.host_directory(root, name).parent)
        try:
            os.stat(target, dir_fd=root.fd, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            raise InstallError('destination_exists', 'destination')
    if operation == 'rollback':
        prior, old_metadata, old_files, _, _ = checked(engine, root, target, login)
        require(replace(plan, name=target) == prior and metadata['mode'] == old_metadata['mode'],
                'unsupported_installation')
        protected = set(files) - {'plan.json', 'complete.json', 'installation.json', 'compose.yaml',
                                 f'atraxis-{name}.service'}
        require(all(old_files.get(k) == files[k] for k in protected), 'unsupported_installation')
        report.update(target_runtime=old_metadata['runtime'],
                      target_sha256=hashlib.sha256(old_files['complete.json']).hexdigest())
    report['review_sha256'] = hashlib.sha256(serialize(report)).hexdigest()
    return report


def manager_stop(mode, plan, directory):
    if mode == 'systemd':
        unit = f'atraxis-{plan.name}.service'
        state = deployment._run([deployment.SYSTEMCTL, '--user', 'show',
            '--property=LoadState', '--value', unit], directory)
        if state.returncode in (0, 4) and state.stdout.strip() == b'not-found':
            return
        require(state.returncode == 0 and state.stdout.strip() == b'loaded', 'operation_uncertain')
        observed = deployment._run([deployment.SYSTEMCTL, '--user', 'show',
            '--property=FragmentPath', '--value', unit], directory)
        require(observed.returncode == 0 and bool(observed.stdout.strip()), 'operation_uncertain')
        try:
            fragment = Path(observed.stdout.decode('utf-8').strip())
            require(fragment.resolve(strict=True) == (directory / unit).resolve(strict=True),
                    'operation_uncertain')
        except (OSError, UnicodeError):
            raise InstallError('operation_uncertain', 'destination') from None
        command = [deployment.SYSTEMCTL, '--user', 'disable', '--now', f'atraxis-{plan.name}.service']
    else:
        command = [deployment.DOCKER, '--host', 'unix:///var/run/docker.sock', 'compose',
                   '--env-file', '/dev/null', '-p', 'atraxis-' + plan.name,
                   '-f', str(directory / 'compose.yaml'), 'stop']
    try:
        result = deployment._run(command, directory, timeout=90)
    except InstallError:
        raise InstallError('operation_uncertain', 'destination') from None
    require(result.returncode == 0, 'operation_uncertain', 'destination')


def record(root, name, document):
    root.create(name, seal({'operation.json': serialize(document)}))


def apply(engine, root, operation, name, login, expected, target=None):
    with locked(root):
        report = review(engine, root, operation, name, login, target)
        require(type(expected) is str and expected == report['review_sha256'], 'review_changed')
        plan, metadata, files, secrets, cas = checked(engine, root, name, login)
        engine.probe(plan, secrets, cas)
        mode = metadata['mode']
        directory = deployment.host_directory(root, name)
        destination, next_plan, next_files = directory, plan, files
        if operation == 'upgrade':
            destination = deployment.host_directory(root, target)
            next_plan = replace(plan, name=target)
            next_files = engine.bundle(next_plan, login, secrets, files['server.crt'], files['server.key'],
                                       cas, mode, destination, auth_installation=metadata.get('auth_installation'))
            # Preserve the exact login hash and credentials, not just equivalent passwords.
            if plan.access_mode == 'basic':
                next_files['users.htpasswd'] = files['users.htpasswd']
            next_files = seal(next_files)
            root.create(target, next_files)
        elif operation == 'rollback':
            next_plan, _, next_files, next_secrets, next_cas = checked(engine, root, target, login)
            engine.probe(next_plan, next_secrets, next_cas)
            destination = deployment.host_directory(root, target)
        operation_id = 'operation-' + uuid4().hex
        record(root, operation_id, dict(version=1, phase='intent', **report))
        try:
            # Recover also performs an explicit stop before restart. A failed
            # stop is uncertain; never start another instance or retry it.
            manager_stop(mode, plan, directory)
            deployment.start(mode, next_plan, destination)
            database = (deployment.auth_database(destination, metadata['auth_installation'])
                        if next_plan.access_mode == 'bearer' else None)
            deployment.verify(next_plan, next_files['server.crt'], login, database=database)
            if next_plan.atropos:
                engine.connection.check()
        except InstallError:
            # The durable intent remains. No compensating mutation or deletion.
            raise InstallError('operation_uncertain', 'destination') from None
        result = dict(status='ready', operation=operation, name=next_plan.name,
                      previous=name, operation_id=operation_id, services_started=True)
        record(root, operation_id + '-done', dict(version=1, phase='verified', **result))
        return result


def main(options):
    import yaml
    from atraxis.installation.batch import PlanLoader, read_private, MAX_CREDENTIAL_BYTES
    from atraxis.installation.host import session
    try:
        data = yaml.load(read_private(options.credentials_file, MAX_CREDENTIAL_BYTES), Loader=PlanLoader)
        require(type(data) is dict and set(data) == {'login'}, 'invalid_secret', 'credentials')
        login = credentials(data['login'], login=True)
        with session() as (engine, _plan, _cert, _key, _cas):
            args = (engine, engine._root, options.operation, options.name, login)
            if options.apply:
                result = apply(*args, expected=options.review_sha256, target=options.target)
            else:
                require(options.review_sha256 is None)
                result = review(*args, target=options.target)
        print(json.dumps(result, sort_keys=True))
        return 0
    except (InstallError, OSError, ImportError, ValueError, TypeError, yaml.YAMLError) as error:
        result = error.report() if isinstance(error, InstallError) else {
            'status': 'failed', 'code': 'unsupported_installation', 'field': 'destination'}
        print(json.dumps(result, sort_keys=True))
        return 2
