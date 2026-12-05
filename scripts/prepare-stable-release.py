"""Stage exact qualified 1.0 archives after reviewed operational gate closure."""
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import shutil
import tomllib
import zipfile

STABLE_VERSION = re.compile(r'(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)')
CANDIDATE_SUFFIX = re.compile(r'rc[1-9][0-9]*')
HEX_COMMIT = re.compile(r'[0-9a-f]{40}')
HEX_DIGEST = re.compile(r'[0-9a-f]{64}')
GATES = ('G1', 'G2', 'G3')
CANDIDATE_SCHEMA = 2
# Releases up to 1.0.10 keep their recorded schema 1 rules; later releases are
# published from a qualified candidate (schema 2).
LAST_SCHEMA_1_RELEASE = (1, 0, 10)
CANDIDATE_DOWNLOAD = 'candidate-download'
WHEEL_LIMIT = 32 * 1024 * 1024
NORMALIZED_INFO = 'atraxis.dist-info'


def release_payload_members(path, version):
    """Member hashes of the installed payload with version identity removed.

    A final build is equivalent to its qualified candidate when the installed files,
    entry points, dependencies and other metadata headers are identical. Only the
    Version header and the dist-info directory name may differ; the generated
    RECORD, long description and ZIP timestamps are ignored as for earlier releases.
    """
    info = f'atraxis-{version}.dist-info'
    with zipfile.ZipFile(path) as wheel:
        names = wheel.namelist()
        required = {info + '/' + name for name in ('METADATA', 'RECORD', 'WHEEL', 'entry_points.txt')}
        if (len(set(names)) != len(names) or not required.issubset(names)
                or sum(entry.file_size for entry in wheel.infolist()) > WHEEL_LIMIT
                or any(n.endswith('.dist-info/METADATA') and n != info + '/METADATA' for n in names)):
            raise ValueError('invalid_wheel_payload')
        members = {}
        for name in sorted(names):
            if name == info + '/RECORD':
                continue
            data = wheel.read(name)
            if name == info + '/METADATA':
                headers, separator, _description = data.partition(b'\n\n')
                version_line = b'Version: ' + version.encode()
                lines = headers.split(b'\n')
                if not separator or lines.count(version_line) != 1:
                    raise ValueError('invalid_wheel_metadata')
                data = b'\n'.join(line for line in lines if line != version_line)
            if name.startswith(info + '/'):
                name = NORMALIZED_INFO + name[len(info):]
            members[name] = hashlib.sha256(data).hexdigest()
    return members


def release_payload_digest(path, version):
    members = release_payload_members(path, version)
    return hashlib.sha256(json.dumps(members, sort_keys=True).encode()).hexdigest()


def verify_candidate_qualification(root, qualification, version, final_wheel):
    """Check a schema 2 manifest: the final wheel equals the qualified candidate."""
    candidate = qualification.get('candidate')
    if not isinstance(candidate, dict):
        raise ValueError('candidate_identity_required')
    candidate_version = candidate.get('version')
    suffix = candidate_version[len(version):] if isinstance(candidate_version, str) else None
    if (not isinstance(candidate_version, str) or not candidate_version.startswith(version)
            or not (suffix == '' or CANDIDATE_SUFFIX.fullmatch(suffix))
            or not HEX_COMMIT.fullmatch(str(candidate.get('source_commit')))
            or not HEX_DIGEST.fullmatch(str(candidate.get('wheel_sha256')))
            or not HEX_DIGEST.fullmatch(str(candidate.get('wheel_payload_sha256')))):
        raise ValueError('candidate_identity_required')
    if suffix:
        if candidate.get('tag') != 'v' + candidate_version:
            raise ValueError('candidate_identity_required')
    elif candidate.get('tag') is not None or not isinstance(candidate.get('package_artifact'), int):
        # An unpublished candidate is the package artifact of its tested PR run.
        raise ValueError('candidate_identity_required')
    evidence = qualification.get('evidence')
    if not isinstance(evidence, dict) or set(evidence) != set(GATES):
        raise ValueError('candidate_evidence_required')
    for gate in GATES:
        record = evidence[gate]
        if (not isinstance(record, dict) or record.get('status') != 'passed'
                or record.get('wheel_sha256') != candidate['wheel_sha256']
                or not HEX_DIGEST.fullmatch(str(record.get('sha256')))
                or not record.get('run')):
            raise ValueError('candidate_evidence_required')
    g3 = evidence['G3']
    profile = g3.get('profile', 'full' if tuple(map(int, version.split('.'))) <= (1, 0, 11) else None)
    if profile not in ('full', 'targeted'):
        raise ValueError('g3_profile_required')
    if qualification.get('evidence_sha256') != {gate: evidence[gate]['sha256'] for gate in GATES}:
        raise ValueError('candidate_evidence_required')
    wheel = root / CANDIDATE_DOWNLOAD / f'atraxis-{candidate_version}-py3-none-any.whl'
    if (wheel.is_symlink() or not wheel.is_file() or not 0 < wheel.stat().st_size <= WHEEL_LIMIT
            or hashlib.sha256(wheel.read_bytes()).hexdigest() != candidate['wheel_sha256']):
        raise ValueError('candidate_wheel_mismatch')
    if release_payload_digest(wheel, candidate_version) != candidate['wheel_payload_sha256']:
        raise ValueError('candidate_payload_mismatch')
    if release_payload_digest(final_wheel, version) != candidate['wheel_payload_sha256']:
        raise ValueError('final_payload_differs_from_candidate')
    if profile == 'targeted':
        path = root / f'docs/releases/{candidate_version}-g3-evidence.json'
        if (path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= WHEEL_LIMIT
                or hashlib.sha256(path.read_bytes()).hexdigest() != g3['sha256']):
            raise ValueError('targeted_g3_evidence_required')
        spec = importlib.util.spec_from_file_location(
            'stable_g3_policy', Path(__file__).parent / 'qualification/g3_policy.py')
        policy = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(policy)
        policy.validate_targeted(root, wheel, candidate, g3, json.loads(path.read_text()))


def wheel_payload_digest(path, version, *, installer_baseline=None):
    """Compare installed payload, metadata headers and scripts across qualified builds."""
    info = f'atraxis-{version}.dist-info'
    with zipfile.ZipFile(path) as wheel:
        names = wheel.namelist()
        required = {info + '/' + name for name in ('METADATA', 'RECORD', 'WHEEL', 'entry_points.txt')}
        if (len(set(names)) != len(names) or not required.issubset(names)
                or sum(entry.file_size for entry in wheel.infolist()) > 32 * 1024 * 1024):
            raise ValueError('invalid_wheel_payload')
        members = {}
        for name in sorted(names):
            if name == info + '/RECORD':
                continue  # Generated index of member checksums, including the README metadata.
            data = wheel.read(name)
            if name == info + '/METADATA':
                data, separator, _description = data.partition(b'\n\n')
                if not separator:
                    raise ValueError('invalid_wheel_metadata')
            digest = hashlib.sha256(data).hexdigest()
            if installer_baseline is not None:
                old_info = 'atraxis-1.0.7.dist-info'
                if name == info + '/METADATA':
                    line = b'\nVersion: 1.0.8\n'
                    if data.count(line) != 1:
                        raise ValueError('installer_version_mismatch')
                    digest = hashlib.sha256(data.replace(line, b'\nVersion: 1.0.7\n')).hexdigest()
                if name == 'atraxis/installation/deployment.py':
                    if digest != installer_baseline['qualified_guided_installer_module']:
                        raise ValueError('installer_module_mismatch')
                    digest = installer_baseline['previous_module']
                if name.startswith(info + '/'):
                    name = old_info + name[len(info):]
            members[name] = digest
    return hashlib.sha256(json.dumps(members, sort_keys=True).encode()).hexdigest()


def prepare(root: Path) -> None:
    metadata = tomllib.loads((root / 'pyproject.toml').read_text())['project']
    version = metadata['version']
    if metadata['name'] != 'atraxis' or not STABLE_VERSION.fullmatch(version):
        raise ValueError('stable_version_required')
    qualification = json.loads((root / f'docs/releases/{version}-qualification.json').read_text())
    if (qualification.get('version') != version or qualification.get('schema') not in (1, CANDIDATE_SCHEMA)
            or qualification.get('gates') != {'G1': 'closed', 'G2': 'closed', 'G3': 'closed'}
            or not qualification.get('support_matrix')
            or not qualification.get('evidence_sha256')
            or any(not re.fullmatch('[0-9a-f]{64}', value)
                   for value in qualification['evidence_sha256'].values())):
        raise ValueError('reviewed_operational_gates_required')
    if version == '1.0.3' or 'baseline_qualification_sha256' in qualification:
        baseline_version = {'1.0.3': '1.0.2', '1.0.9': '1.0.8', '1.0.10': '1.0.9'}.get(version, '1.0.0')
        baseline_path = root / f'docs/releases/{baseline_version}-qualification.json'
        baseline_bytes = baseline_path.read_bytes()
        baseline = json.loads(baseline_bytes)
        if (hashlib.sha256(baseline_bytes).hexdigest() != qualification.get('baseline_qualification_sha256')
                or baseline['runtime_files_sha256'] != qualification['runtime_files_sha256']):
            raise ValueError('patch_baseline_identity_mismatch')
    paths = sorted((root / 'atraxis').rglob('*.py'))
    if any(p.is_symlink() for p in paths):
        raise ValueError('operational_runtime_identity_mismatch')
    runtime = {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    if not runtime or runtime != qualification.get('runtime_files_sha256'):
        raise ValueError('operational_runtime_identity_mismatch')
    evidence = json.loads((root / 'stable-ci.json').read_text())
    download = root / 'stable-download'
    manifest = json.loads((download / 'package-evidence/manifest.json').read_text())
    for field, expected in [('source_commit', evidence['tested_commit']),
                            ('source_tree', evidence['source_tree']),
                            ('distribution', 'atraxis'), ('version', version)]:
        if manifest.get(field) != expected:
            raise ValueError('package_identity_mismatch')
    expected_names = {f'dist/atraxis-{version}-py3-none-any.whl', f'dist/atraxis-{version}.tar.gz'}
    if set(manifest['files']) != expected_names:
        raise ValueError('unexpected_archives')
    if {f'dist/{p.name}' for p in (download / 'dist').iterdir()} != expected_names:
        raise ValueError('unexpected_archive_files')
    for name, entry in manifest['files'].items():
        file = download / name
        if file.is_symlink() or not file.is_file() or not 0 < file.stat().st_size <= 10 * 1024 * 1024:
            raise ValueError('invalid_archive')
        if file.stat().st_size != entry['size'] or hashlib.sha256(file.read_bytes()).hexdigest() != entry['sha256']:
            raise ValueError('archive_digest_mismatch')
    if (qualification['schema'] != CANDIDATE_SCHEMA
            and tuple(int(part) for part in version.split('.')) > LAST_SCHEMA_1_RELEASE):
        raise ValueError('candidate_schema_required')
    if qualification['schema'] == CANDIDATE_SCHEMA:
        verify_candidate_qualification(root, qualification, version,
                                       download / f'dist/atraxis-{version}-py3-none-any.whl')
    elif version in ('1.0.2', '1.0.4', '1.0.5', '1.0.6', '1.0.7'):
        wheel = download / f'dist/atraxis-{version}-py3-none-any.whl'
        if wheel_payload_digest(wheel, version) != qualification.get('pilot_wheel_payload_sha256'):
            raise ValueError('pilot_wheel_payload_mismatch')
    elif version == '1.0.8':
        baseline_file = root / 'docs/releases/1.0.7-qualification.json'
        reviewed = qualification['evidence_sha256']
        if hashlib.sha256(baseline_file.read_bytes()).hexdigest() != reviewed['service_qualification_1_0_7']:
            raise ValueError('installer_baseline_mismatch')
        baseline = json.loads(baseline_file.read_text())
        module = 'atraxis/installation/deployment.py'
        expected_modules = dict(baseline['runtime_files_sha256'])
        expected_modules[module] = reviewed['qualified_guided_installer_module']
        if runtime != expected_modules:
            raise ValueError('installer_scope_mismatch')
        wheel = download / f'dist/atraxis-{version}-py3-none-any.whl'
        comparison = dict(reviewed, previous_module=baseline['runtime_files_sha256'][module])
        if wheel_payload_digest(wheel, version, installer_baseline=comparison) != baseline['pilot_wheel_payload_sha256']:
            raise ValueError('installer_payload_mismatch')
    assets = root / 'stable-assets'
    assets.mkdir(exist_ok=False)
    for name in sorted(expected_names):
        shutil.copyfile(download / name, assets / Path(name).name)
    evidence.update(version=version, distribution='atraxis', package_manifest=manifest,
                    operational_qualification=qualification, operational_gates_closed=True,
                    prerelease=False, registry_publication=False)
    (assets / 'release-provenance.json').write_text(json.dumps(evidence, indent=2) + '\n')
    lines = [f'{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n' for p in sorted(assets.iterdir())]
    (assets / 'SHA256SUMS').write_text(''.join(lines))
    print('Verified stable archives, source identity and reviewed gates:', version)


if __name__ == '__main__':
    prepare(Path.cwd())
