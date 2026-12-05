"""Select a bounded G3 profile from published bytes, never a caller's skip flag."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import tomllib

ROOT = Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location('g3_stable_payload', ROOT / 'scripts/prepare-stable-release.py')
_STABLE = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_STABLE)
STABLE_TAG = re.compile(r'v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)')
HEX_DIGEST = re.compile(r'[0-9a-f]{64}')
HEX_COMMIT = re.compile(r'[0-9a-f]{40}')
INSTALLER_PREFIX = 'atraxis/installation/'
# Image, dependency and qualification recipe changes require a fresh endurance run.
SERVICE_INPUTS = ('Dockerfile', 'scripts/chain', 'scripts/network', 'container_tests',
                  'scripts/qualification', 'scripts/prepare-stable-release.py',
                  '.github/workflows/endurance.yml')
DECISION_FILE = 'g3-decision.json'
BASELINE_DIRECTORY = 'g3-baseline'
ASSET_LIMIT = 32 * 1024 * 1024


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def command(root, *args):
    return subprocess.check_output(args, cwd=root, text=True, timeout=120).strip()


def checked_file(path):
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= ASSET_LIMIT:
        raise ValueError('invalid_baseline_asset')
    return path.read_bytes()


def verify_baseline(directory, tag, commit):
    """Use a published stable with reviewed G1/G2 and an actual full G3 baseline."""
    if not STABLE_TAG.fullmatch(tag) or not HEX_COMMIT.fullmatch(commit):
        raise ValueError('invalid_baseline_reference')
    version = tag[1:]
    wheel_name = f'atraxis-{version}-py3-none-any.whl'
    expected = {wheel_name, f'atraxis-{version}.tar.gz', 'release-provenance.json'}
    checksums = {}
    for line in checked_file(directory / 'SHA256SUMS').decode().splitlines():
        sha, separator, name = line.partition('  ')
        if not separator or not HEX_DIGEST.fullmatch(sha) or name in checksums:
            raise ValueError('invalid_baseline_checksums')
        checksums[name] = sha
    if set(checksums) != expected or {p.name for p in directory.iterdir()} != expected | {'SHA256SUMS'}:
        raise ValueError('invalid_baseline_assets')
    for name, sha in checksums.items():
        if hashlib.sha256(checked_file(directory / name)).hexdigest() != sha:
            raise ValueError('baseline_checksum_mismatch')
    provenance = json.loads(checked_file(directory / 'release-provenance.json'))
    qualification = provenance.get('operational_qualification', {})
    if (provenance.get('version') != version or provenance.get('distribution') != 'atraxis'
            or provenance.get('release_commit') != commit or provenance.get('prerelease') is not False
            or provenance.get('operational_gates_closed') is not True
            or qualification.get('schema') != 2 or qualification.get('version') != version
            or qualification.get('gates') != {'G1': 'closed', 'G2': 'closed', 'G3': 'closed'}):
        raise ValueError('qualified_stable_baseline_required')
    candidate = qualification.get('candidate', {})
    records = qualification.get('evidence', {})
    if set(records) != {'G1', 'G2', 'G3'} or not HEX_DIGEST.fullmatch(str(candidate.get('wheel_sha256'))):
        raise ValueError('qualified_stable_baseline_required')
    for gate, record in records.items():
        if (record.get('status') != 'passed' or not record.get('run')
                or record.get('wheel_sha256') != candidate['wheel_sha256']
                or not HEX_DIGEST.fullmatch(str(record.get('sha256')))
                or qualification.get('evidence_sha256', {}).get(gate) != record['sha256']):
            raise ValueError('qualified_stable_baseline_required')
    # Never chain a reduced campaign into another reduced campaign.
    if records['G3'].get('profile', 'full') != 'full':
        raise ValueError('full_endurance_baseline_required')
    wheel = directory / wheel_name
    if _STABLE.release_payload_digest(wheel, version) != candidate.get('wheel_payload_sha256'):
        raise ValueError('baseline_payload_mismatch')
    return dict(tag=tag, commit=commit, wheel_sha256=digest(wheel),
                provenance_sha256=checksums['release-provenance.json'],
                g3_evidence_sha256=records['G3']['sha256'])


def compare_payloads(candidate_wheel, version, baseline_wheel, baseline_version):
    """Only metadata/version-only and offline installer-only changes are eligible."""
    current = _STABLE.release_payload_members(candidate_wheel, version)
    previous = _STABLE.release_payload_members(baseline_wheel, baseline_version)
    changed = sorted(name for name in current.keys() | previous.keys()
                     if current.get(name) != previous.get(name))
    allowed = all(name.startswith(INSTALLER_PREFIX) and name.endswith('.py')
                  and all(part not in ('', '.', '..') for part in name.split('/')) for name in changed)
    return allowed, changed


def service_inputs(root, commit):
    if not HEX_COMMIT.fullmatch(commit):
        raise ValueError('invalid_source_commit')
    tree = command(root, 'git', 'ls-tree', '-r', commit, '--', *SERVICE_INPUTS)
    if not tree:
        raise ValueError('missing_service_inputs')
    project = tomllib.loads(command(root, 'git', 'show', commit + ':pyproject.toml'))
    project['project'].pop('version')
    encoded = json.dumps(dict(tree=tree, project=project), sort_keys=True).encode()
    return hashlib.sha256(encoded).hexdigest()


def prepare_baseline(root, tag=None):
    if tag is None:
        releases = json.loads(command(root, 'gh', 'release', 'list', '--repo', 'decryptus/atraxis',
            '--exclude-drafts', '--exclude-pre-releases', '--limit', '20', '--json', 'tagName'))
        tags = [r['tagName'] for r in releases if STABLE_TAG.fullmatch(str(r.get('tagName', '')))]
    else:
        tags = [tag]
    for selected in tags:
        if not isinstance(selected, str) or not STABLE_TAG.fullmatch(selected):
            raise ValueError('invalid_baseline_reference')
        directory = root / BASELINE_DIRECTORY / selected
        directory.mkdir(parents=True, exist_ok=True)
        if not any(directory.iterdir()):
            command(root, 'gh', 'release', 'download', selected, '--repo', 'decryptus/atraxis', '--dir', str(directory))
        command(root, 'git', 'fetch', '--no-tags', 'origin', 'refs/tags/' + selected)
        commit = command(root, 'git', 'rev-parse', 'FETCH_HEAD^{commit}')
        try:
            return directory, verify_baseline(directory, selected, commit)
        except ValueError as error:
            if tag is not None or str(error) != 'full_endurance_baseline_required':
                raise
            # Compare directly with the most recent full campaign, not a chain
            # of reduced campaigns. Accumulated changes still enter the diff.
    raise ValueError('full_endurance_baseline_required')


def decide(root, wheel, version, commit, *, baseline_tag=None):
    baseline_dir, baseline = prepare_baseline(root, baseline_tag)
    allowed, changed = compare_payloads(wheel, version,
        baseline_dir / f"atraxis-{baseline['tag'][1:]}-py3-none-any.whl", baseline['tag'][1:])
    inputs = service_inputs(root, commit)
    same_inputs = inputs == service_inputs(root, baseline['commit'])
    profile = 'targeted' if allowed and same_inputs else 'full'
    return dict(schema=1, profile=profile, candidate_wheel_sha256=digest(wheel),
                candidate_commit=commit, baseline=baseline, changed_members=changed,
                service_inputs_sha256=inputs, service_inputs_unchanged=same_inputs,
                reason='installer_or_metadata_only' if profile == 'targeted' else 'service_or_dependency_changed')


def validate_targeted(root, wheel, candidate, record, evidence):
    """Recompute the exception at stable publication; a label cannot waive G3."""
    if (evidence.get('schema') != 2 or evidence.get('gate') != 'G3'
            or evidence.get('profile') != 'targeted' or evidence.get('status') != 'passed'
            or evidence.get('candidate', {}).get('wheel_sha256') != candidate['wheel_sha256']
            or evidence.get('candidate', {}).get('release_commit') != candidate['source_commit']
            or evidence.get('run') != record.get('run')
            or evidence.get('checks') != {'short_chain': 'success', 'installed_core': 'success'}
            or not HEX_DIGEST.fullmatch(str(evidence.get('installed_candidates_sha256')))):
        raise ValueError('targeted_g3_evidence_required')
    report = evidence.get('short_report')
    if (not isinstance(report, dict) or report.get('minimum_seconds') != 0
            or report.get('completed_rounds') != 6 or report.get('recovery_verified') is not True):
        raise ValueError('targeted_g3_evidence_required')
    decision = evidence.get('decision', {})
    baseline_tag = decision.get('baseline', {}).get('tag')
    if not isinstance(baseline_tag, str) or not STABLE_TAG.fullmatch(baseline_tag):
        raise ValueError('targeted_g3_baseline_required')
    if candidate.get('tag') != 'v' + candidate['version']:
        raise ValueError('published_candidate_required')
    command(root, 'git', 'fetch', '--no-tags', 'origin', 'refs/tags/' + candidate['tag'])
    if command(root, 'git', 'rev-parse', 'FETCH_HEAD^{commit}') != candidate['source_commit']:
        raise ValueError('candidate_source_mismatch')
    actual = decide(root, wheel, candidate['version'], candidate['source_commit'], baseline_tag=baseline_tag)
    if actual['profile'] != 'targeted' or decision != actual:
        raise ValueError('targeted_g3_scope_mismatch')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('assets', type=Path)
    parser.add_argument('tag')
    parser.add_argument('artifacts', type=Path)
    args = parser.parse_args()
    from candidate_evidence import verify_candidate
    identity = verify_candidate(args.assets, args.tag, os.environ.get('GITHUB_SHA', ''))
    # An unavailable/unknown baseline never permits a skip; do the full campaign.
    try:
        decision = decide(ROOT, args.assets / identity['wheel'], identity['version'], identity['release_commit'])
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        decision = dict(schema=1, profile='full', reason='baseline_unavailable_or_unverified',
                        candidate_wheel_sha256=identity['wheel_sha256'], candidate_commit=identity['release_commit'])
    args.artifacts.mkdir(exist_ok=True)
    (args.artifacts / DECISION_FILE).write_text(json.dumps(decision, indent=2, sort_keys=True) + '\n')
    with open(os.environ['GITHUB_OUTPUT'], 'a') as output:
        output.write('profile=' + decision['profile'] + '\n')
    print('G3 profile:', decision['profile'], decision['reason'])


if __name__ == '__main__':
    main()
