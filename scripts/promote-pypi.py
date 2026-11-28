"""Promote exact qualified GitHub release assets without replacing registry files."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
import tomllib
import urllib.error
import urllib.request
from urllib.parse import urlsplit

STABLE_VERSION = re.compile(r'(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)')
HEX_DIGEST = re.compile(r'[0-9a-f]{64}')
HEX_COMMIT = re.compile(r'[0-9a-f]{40}')
PROVENANCE = 'release-provenance.json'
CHECKSUMS = 'SHA256SUMS'
LIMIT = 10 * 1024 * 1024
REPOSITORY = 'decryptus/atraxis'
GATES = {'G1': 'closed', 'G2': 'closed', 'G3': 'closed'}


def fetch(url):
    with urllib.request.urlopen(url, timeout=30) as response:
        data = response.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError('registry_response_too_large')
    return data


def release_identity(root):
    metadata = tomllib.loads((root / 'pyproject.toml').read_text())['project']
    version = metadata['version']
    if metadata['name'] != 'atraxis' or not STABLE_VERSION.fullmatch(version):
        raise ValueError('stable_version_required')
    return version


def verify_release(root):
    version = release_identity(root)
    source = root / 'release-assets'
    release = json.loads((root / 'release-metadata.json').read_bytes())
    ref = json.loads((root / 'release-ref.json').read_bytes())
    tag = 'v' + version
    if (release.get('tag_name') != tag or release.get('draft') is not False
            or release.get('prerelease') is not False
            or release.get('html_url') != f'https://github.com/{REPOSITORY}/releases/tag/{tag}'
            or ref.get('ref') != 'refs/tags/' + tag
            or ref.get('object', {}).get('type') != 'commit'
            or not HEX_COMMIT.fullmatch(str(ref['object'].get('sha')))):
        raise ValueError('published_stable_release_required')
    names = {f'atraxis-{version}-py3-none-any.whl', f'atraxis-{version}.tar.gz'}
    expected = names | {PROVENANCE, CHECKSUMS}
    assets = release.get('assets', [])
    if (len(assets) != len(expected) or {a['name'] for a in assets} != expected
            or {p.name for p in source.iterdir()} != expected):
        raise ValueError('unexpected_release_files')
    digests = {}
    for asset in assets:
        name = asset['name']
        digest = asset.get('digest', '')
        path = source / name
        if (not digest.startswith('sha256:') or not HEX_DIGEST.fullmatch(digest[7:])
                or asset.get('state') != 'uploaded' or path.is_symlink() or not path.is_file()
                or not 0 < path.stat().st_size <= LIMIT
                or path.stat().st_size != asset.get('size')
                or hashlib.sha256(path.read_bytes()).hexdigest() != digest[7:]):
            raise ValueError('release_digest_mismatch')
        digests[name] = digest[7:]
    lines = (source / CHECKSUMS).read_text().splitlines()
    expected_lines = {f'{digests[name]}  {name}' for name in expected - {CHECKSUMS}}
    if len(lines) != len(expected_lines) or set(lines) != expected_lines:
        raise ValueError('release_checksums_mismatch')
    report = json.loads((source / PROVENANCE).read_bytes())
    qualification = json.loads((root / f'docs/releases/{version}-qualification.json').read_bytes())
    if (report.get('version') != version or report.get('distribution') != 'atraxis'
            or report.get('release_commit') != ref['object']['sha']
            or report.get('prerelease') is not False
            or report.get('operational_gates_closed') is not True
            or report.get('operational_qualification') != qualification
            or qualification.get('version') != version or qualification.get('gates') != GATES):
        raise ValueError('qualified_release_required')
    manifest = report.get('package_manifest', {})
    files = manifest.get('files', {})
    if (manifest.get('version') != version or manifest.get('distribution') != 'atraxis'
            or set(files) != {'dist/' + name for name in names}
            or any(files['dist/' + name].get('sha256') != digests[name]
                   or files['dist/' + name].get('size') != (source / name).stat().st_size for name in names)):
        raise ValueError('package_manifest_mismatch')
    return version, {name: digests[name] for name in names}


def existing_files(version, files):
    try:
        release = json.loads(fetch('https://pypi.org/pypi/atraxis/' + version + '/json'))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return set()
        raise
    if release['info']['name'].lower() != 'atraxis' or release['info']['version'] != version:
        raise ValueError('unexpected_registry_release')
    present = set()
    for entry in release['urls']:
        name = entry['filename']
        url = urlsplit(entry['url'])
        if (name not in files or name in present or entry['yanked']
                or entry['digests']['sha256'] != files[name] or url.scheme != 'https'
                or url.hostname != 'files.pythonhosted.org' or url.username or url.password
                or hashlib.sha256(fetch(entry['url'])).hexdigest() != files[name]):
            raise ValueError('registry_file_mismatch')
        present.add(name)
    return present


def promote(root, mode):
    version, files = verify_release(root)
    present = existing_files(version, files)
    if mode == '--verify':
        if present != set(files):
            raise ValueError('pypi_release_incomplete')
    elif mode == '--stage':
        upload = root / 'pypi-upload'
        upload.mkdir()
        for name in sorted(set(files) - present):
            shutil.copyfile(root / 'release-assets' / name, upload / name)
    else:
        raise ValueError('invalid_promotion_mode')


if __name__ == '__main__':
    if len(sys.argv) != 2 or sys.argv[1] not in ('--stage', '--verify'):
        raise SystemExit('Use --stage or --verify')
    promote(Path.cwd(), sys.argv[1])
