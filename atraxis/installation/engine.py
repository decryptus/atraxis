"""Host-confined preparation and validation shared by terminal, batch and maintenance."""
import hashlib
import json
import socket

from atraxis.installation.filesystem import open_root
from atraxis.installation.validation import InstallError, credentials, decode, parse, require, source_credentials as validate_source, credential_filename


def serialize(value):
    return (json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True, indent=2) + '\n').encode('utf-8')


class Engine:
    """Authority and root are trusted host capabilities, never form fields.

    Input materials are bytes, not arbitrary paths. An embedding application is
    responsible for securely acquiring them and must not log input objects.
    """
    def __init__(self, authority, root=None, *, deployment_modes=(), connection=None):
        authority.validate()
        self._authority = authority
        self._root = root
        require(type(deployment_modes) is tuple and all(m in ('compose', 'systemd') for m in deployment_modes),
                'invalid_authority')
        self.deployment_modes = deployment_modes
        self.connection = connection
        if connection is not None:
            connection.validate(authority)

    def preview(self, raw):
        plan = parse(decode(raw))
        self._authority.check(plan)
        self.check_connection(plan)
        return {'status': 'unverified', 'plan': plan.document(), 'services_started': False,
                'engine': self.connection.review() if plan.atropos else None}

    def check_connection(self, plan):
        require(not plan.atropos or self.connection is not None, 'deployment_denied', 'engine')
        if plan.atropos:
            self.connection.validate(self._authority)

    def prepare(self, raw, *, login, source_credentials, certificate, private_key, source_cas, deployment=None):
        # Preview is never a ticket to bypass checks. Reparse at the effect boundary.
        plan = parse(decode(raw))
        self._authority.check(plan)
        require(deployment is None or deployment in self.deployment_modes, 'deployment_denied', 'destination')
        require(deployment != 'compose' or all(s.auth_mode == 'basic' for s in plan.sources),
                'deployment_denied', 'sources')
        self.check_connection(plan)
        login, secrets, cas = self.validate_materials(
            plan, login, source_credentials, certificate, private_key, source_cas)
        # Bind without SO_REUSEADDR/PORT and hold until publication; no listener is started.
        reservation = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        root = None
        try:
            try:
                reservation.bind((plan.listen_address, plan.listen_port))
            except OSError:
                raise InstallError('port_unavailable', 'listen_port') from None
            root = self._root if self._root is not None else open_root()
            root._check()
            self.probe(plan, secrets, cas)
            if deployment is not None:
                from atraxis.installation import deployment as manager
                directory = manager.host_directory(root, plan.name)
                manager.preflight(deployment, plan, directory.parent)
            files = self.bundle(plan, login, secrets, certificate, private_key, cas,
                                deployment, directory if deployment else None)
            result = root.create(plan.name, files)
            if deployment is None:
                return result
            from atraxis.config import ConfigurationError, load_config
            try:
                load_config(directory / 'atraxis.yml')
            except ConfigurationError:
                raise InstallError('deployment_failed', 'destination') from None
            reservation.close()
            manager.start(deployment, plan, directory)
            manager.verify(plan, certificate, login)
            if plan.atropos:
                try:
                    self.connection.check()
                except InstallError:
                    raise InstallError('startup_uncertain', 'engine') from None
            return dict(status='ready', name=plan.name, services_started=True, deployment=deployment)
        finally:
            reservation.close()
            if root is not None and self._root is None:
                root.close()

    def validate_materials(self, plan, login, source_credentials, certificate, private_key, source_cas):
        from atraxis.installation import material
        ids = {source.source_id for source in plan.sources}
        require(type(source_credentials) is dict and set(source_credentials) == ids,
                'invalid_secret', 'credentials')
        require(type(source_cas) is dict and set(source_cas) == ids, 'invalid_tls', 'sources')
        secrets = {source.source_id: validate_source(source, source_credentials[source.source_id]) for source in plan.sources}
        cas = dict(source_cas)
        login = credentials(login, login=True)
        material.check(certificate, private_key, plan.server_name, tuple(cas.values()))
        return login, secrets, cas

    def probe(self, plan, secrets, cas):
        from atraxis.installation import probe
        self._authority.check(plan)
        self.check_connection(plan)
        for source in plan.sources:
            probe.check(source, secrets[source.source_id], cas[source.source_id], self._authority)
        if plan.atropos:
            self.connection.check()

    def bundle(self, plan, login, secrets, certificate, private_key, cas, mode, directory):
        files = {'plan.json': serialize(plan.document()), 'server.crt': certificate, 'server.key': private_key}
        for source in plan.sources:
            secret = secrets[source.source_id]
            files[credential_filename(source)] = ((secret['token'] + '\n').encode('ascii')
                if source.auth_mode == 'bearer' else serialize(secret))
            files['source-' + source.source_id + '.ca.pem'] = cas[source.source_id]
        if plan.atropos:
            files.update(self.connection.render(login['username']))
        if mode is None:
            files['login.json'] = serialize(login)
        else:
            from atraxis.installation import deployment, runtime
            files.update(deployment.render(mode, plan, login, directory, connection=self.connection))
            files['installation.json'] = serialize(dict(version=1, mode=mode, runtime=runtime.current(mode)))
        return seal(files)


def seal(files):
    files = {k: v for k, v in files.items() if k != 'complete.json'}
    files['complete.json'] = serialize(dict(version=1, state='prepared',
        sha256={name: hashlib.sha256(data).hexdigest() for name, data in files.items()}))
    return files
