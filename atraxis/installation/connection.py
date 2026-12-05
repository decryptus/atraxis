"""Host-owned connection to an independent engine; never provisions its state."""
from dataclasses import dataclass
from pathlib import Path
import re
import tempfile
from urllib.parse import urlsplit

import yaml

from atraxis.installation.probe import context
from atraxis.installation.validation import InstallError, MAX_TLS_BYTES, address, origin, require

ACTOR = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}')
REVISION = re.compile(r'[0-9a-f]{32}')
CONNECTION_FIELDS = frozenset(('origin', 'subject', 'organization', 'rule', 'revision', 'editing'))
CONNECTION_FILES = frozenset(('engine-client.yml', 'engine.token', 'engine.ca.pem', 'web-rules.yml'))


def yaml_bytes(document):
    return yaml.safe_dump(document, sort_keys=True, allow_unicode=False).encode('utf-8')


@dataclass(frozen=True, repr=False)
class Connection:
    origin: str
    subject: str
    organization: str
    rule: str
    revision: str
    editing: bool
    token: bytes
    ca: bytes

    @classmethod
    def load(cls, document, token, ca, authority):
        require(type(document) is dict and set(document) == CONNECTION_FIELDS,
                'invalid_authority', 'engine')
        result = cls(**document, token=token, ca=ca)
        result.validate(authority)
        return result

    def validate(self, authority):
        require(origin(self.origin) == self.origin, 'invalid_authority', 'engine')
        # The independent client has no DNS-pinning contract. A numeric HTTPS
        # endpoint keeps the host network capability enforceable without a second transport.
        endpoint = address(urlsplit(self.origin).hostname)
        authority.check_address(str(endpoint))
        require(all(type(v) is str and ACTOR.fullmatch(v)
                    for v in (self.subject, self.organization, self.rule)), 'invalid_authority', 'engine')
        require(type(self.revision) is str and REVISION.fullmatch(self.revision)
                and type(self.editing) is bool, 'invalid_authority', 'engine')
        require(type(self.token) is bytes and 32 <= len(self.token) <= 129
                and type(self.ca) is bytes and 0 < len(self.ca) <= MAX_TLS_BYTES,
                'invalid_authority', 'engine')
        try:
            from atropos_client.connection_config import validate_token
            validate_token(self.token.decode('ascii').rstrip('\n'))
            context(self.ca)
        except ImportError:
            raise InstallError('engine_client_missing', 'engine') from None
        except (ValueError, UnicodeError):
            raise InstallError('invalid_authority', 'engine') from None

    def review(self):
        return dict(origin=self.origin, subject=self.subject, organization=self.organization,
                    rule=self.rule, revision=self.revision, editing=self.editing,
                    permission_check='read_exact_revision', workers_started=0)

    def render(self, username):
        return {
            'engine-client.yml': yaml_bytes(dict(origin=self.origin, token_file='engine.token',
                                                 ca_file='engine.ca.pem', timeout=5)),
            'engine.token': self.token,
            'engine.ca.pem': self.ca,
            'web-rules.yml': yaml_bytes(dict(version=1, identities=[dict(username=username,
                subject=self.subject, organization=self.organization, atropos_client='engine-client.yml')]))}

    def check(self):
        from atropos_client.client import RuleClient, RemoteRuleError
        # The client owns transport, deadlines, TLS, identity and wire protocol.
        # Temporary files are required by its independent public configuration API.
        with tempfile.TemporaryDirectory(prefix='atraxis-engine-check-') as temporary:
            directory = Path(temporary)
            for name, data in self.render('probe').items():
                with (directory / name).open('xb') as stream:
                    import os
                    os.fchmod(stream.fileno(), 0o600)
                    stream.write(data)
            client = None
            try:
                client = RuleClient(directory / 'engine-client.yml',
                    expected_actor=dict(subject=self.subject, organization=self.organization))
                record = client.read(self.rule, self.revision)
                require(type(record) is dict and record.get('revision') == self.revision
                        and type(record.get('document')) is dict
                        and record['document'].get('name') == self.rule,
                        'engine_invalid_response', 'engine')
            except PermissionError:
                raise InstallError('engine_access_denied', 'engine') from None
            except RemoteRuleError as error:
                code = 'engine_revision_unavailable' if str(error) == 'rule_not_found' else 'engine_unavailable'
                raise InstallError(code, 'engine') from None
            except OSError:
                raise InstallError('engine_unavailable', 'engine') from None
            except ValueError as error:
                if isinstance(error, InstallError):
                    raise
                raise InstallError('engine_invalid_response', 'engine') from None
            finally:
                if client is not None:
                    client.close()
