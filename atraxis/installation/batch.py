"""Bounded YAML frontend; all installation decisions remain in Engine."""
import hashlib
import json
import os
from pathlib import Path
import stat

import yaml

from atraxis.config import _StrictLoader
from atraxis.installation.engine import serialize
from atraxis.installation.validation import InstallError, MAX_PLAN_BYTES, MAX_PLAN_DEPTH, credentials, identifier, require

MAX_CREDENTIAL_BYTES = 262144
BATCH_FIELDS = frozenset(('version', 'plan', 'deployment', 'username'))


class PlanLoader(_StrictLoader):
    depth = 0
    nodes = 0

    def compose_node(self, parent, index):
        self.depth += 1
        self.nodes += 1
        require(self.depth <= MAX_PLAN_DEPTH and self.nodes <= 1024)
        try:
            return super().compose_node(parent, index)
        finally:
            self.depth -= 1


def load(raw):
    require(type(raw) is bytes and 0 < len(raw) <= MAX_PLAN_BYTES)
    try:
        data = yaml.load(raw, Loader=PlanLoader)
        require(type(data) is dict and set(data) == BATCH_FIELDS)
        require(type(data['version']) is int and data['version'] == 1)
        username = identifier(data['username'])
        require(data['deployment'] in ('prepare', 'compose', 'systemd'))
        # JSON encoding rejects YAML-specific values; Engine performs schema checks.
        plan = serialize(data['plan'])
    except (ValueError, TypeError, RecursionError, yaml.YAMLError):
        raise InstallError('invalid_plan') from None
    return plan, None if data['deployment'] == 'prepare' else data['deployment'], username


def read_private(path, limit):
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC), 'rb') as stream:
            info = os.fstat(stream.fileno())
            require(stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid()
                    and stat.S_IMODE(info.st_mode) == 0o600 and info.st_nlink == 1
                    and 0 < info.st_size <= limit, 'invalid_plan')
            data = stream.read(limit + 1)
            require(0 < len(data) <= limit)
            return data
    except OSError:
        raise InstallError('invalid_plan') from None


def review(engine, raw, certificate, key, cas):
    plan, mode, username = load(raw)
    require(mode is None or mode in engine.deployment_modes, 'deployment_denied', 'destination')
    report = engine.preview(plan)
    require(mode != 'compose' or all(s.get('auth_mode', 'basic') == 'basic' for s in report['plan']['sources']),
            'deployment_denied', 'sources')
    require(mode != 'compose' or report['plan']['access_mode'] == 'basic', 'deployment_denied', 'credentials')
    report['username'] = username
    report['deployment'] = mode or 'prepare'
    # Bind approval to the plan and all host-owned input material, without exposing it.
    identity = dict(report=report, certificate=hashlib.sha256(certificate).hexdigest(),
                    private_key=hashlib.sha256(key).hexdigest(),
                    cas={k: hashlib.sha256(v).hexdigest() for k, v in cas.items()})
    if report['engine'] is not None:
        identity['engine_material'] = hashlib.sha256(engine.connection.token + engine.connection.ca).hexdigest()
    report['review_sha256'] = hashlib.sha256(serialize(identity)).hexdigest()
    return report


def apply(engine, raw, secrets, expected, certificate, key, cas):
    report = review(engine, raw, certificate, key, cas)
    require(type(expected) is str and expected == report['review_sha256'], 'review_changed')
    plan, mode, username = load(raw)
    require(type(secrets) is bytes and 0 < len(secrets) <= MAX_CREDENTIAL_BYTES, 'invalid_secret', 'credentials')
    try:
        data = yaml.load(secrets, Loader=PlanLoader)
        require(type(data) is dict and set(data) == {'login', 'source_credentials'}, 'invalid_secret', 'credentials')
        credentials(data['login'], login=True)
        require(data['login']['username'] == username, 'invalid_secret', 'credentials')
    except (ValueError, TypeError, RecursionError, yaml.YAMLError):
        raise InstallError('invalid_secret', 'credentials') from None
    selected = {s['source_id'] for s in report['plan']['sources']}
    return engine.prepare(plan, deployment=mode, certificate=certificate, private_key=key,
                          source_cas={k: v for k, v in cas.items() if k in selected}, **data)


def add_parser(commands):
    parser = commands.add_parser('install', help='review/apply a host-authorized guided installation')
    parser.add_argument('--plan', required=True, help='private version-1 YAML file')
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--review-sha256', help='digest returned by the offline review')
    parser.add_argument('--credentials-file', help='private YAML login and source credentials; never argv values')


def main(options):
    from atraxis.installation.host import session
    try:
        raw = read_private(options.plan, MAX_PLAN_BYTES)
        with session() as (engine, _template, certificate, key, cas):
            if options.apply:
                require(options.credentials_file is not None and options.review_sha256 is not None)
                report = apply(engine, raw, read_private(options.credentials_file, MAX_CREDENTIAL_BYTES),
                               options.review_sha256, certificate, key, cas)
            else:
                require(options.credentials_file is None and options.review_sha256 is None)
                report = review(engine, raw, certificate, key, cas)
        print(json.dumps(report, sort_keys=True))
        return 0
    except (InstallError, OSError, ImportError) as error:
        report = error.report() if isinstance(error, InstallError) else {
            'status': 'failed', 'code': 'host_files_unavailable', 'field': 'destination'}
        print(json.dumps(report, sort_keys=True))
        return 2
