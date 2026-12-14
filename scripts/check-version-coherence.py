"""Check coupled source pins before building images or downloading packages."""
import importlib.util
import json
from pathlib import Path
import re
import tomllib

ROOT = Path(__file__).resolve().parents[1]
COMPOSE_DOCKERFILES = ('deploy/compose/Dockerfile', 'deploy/docker/Dockerfile')
PIN = re.compile(r'^([A-Za-z0-9_.-]+)(?:\[[^]]+\])?==([^\s;]+)$')
LOCK_ENTRY = re.compile(r'^([A-Za-z0-9_.-]+)==([^\s]+)', re.MULTILINE)
HASH = re.compile(r'--hash=sha256:[0-9a-f]{64}(?![0-9a-f])')


def canonical(name):
    return re.sub(r'[-_.]+', '-', name).lower()


def check(root=ROOT):
    root = Path(root)
    spec = importlib.util.spec_from_file_location('image_identities', root / 'scripts/chain/image-identities.py')
    images = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(images)
    image_lock = json.loads((root / 'scripts/chain/image-inputs.json').read_text())
    images.check_declarations(image_lock, root)
    locks = root / 'deploy/compose/locks'
    versions = json.loads((locks / 'versions.json').read_text())
    base = image_lock['images']['python']['reference']
    if versions['base_image'] != base:
        raise ValueError('Compose base image differs from integration lock')
    for name in COMPOSE_DOCKERFILES:
        declarations = [line.split() for line in (root / name).read_text().splitlines()
                        if line.startswith('FROM ')]
        aliases = set()
        if not declarations or declarations[0][1] != base:
            raise ValueError(f'{name}: base image differs from lock')
        for declaration in declarations:
            if declaration[1] != base and declaration[1] not in aliases:
                raise ValueError(f'{name}: base image differs from lock')
            if len(declaration) == 4 and declaration[2].upper() == 'AS':
                aliases.add(declaration[3])
    profiles = {name: {canonical(k): v for k, v in values.items()}
                for name, values in versions['profiles'].items()}
    project = tomllib.loads((root / 'pyproject.toml').read_text())['project']
    if profiles['web']['atraxis'] != project['version']:
        raise ValueError('Compose web version differs from project version')
    requirements = project['dependencies'] + project['optional-dependencies']['rules'] + project['optional-dependencies']['auth']
    for requirement in requirements:
        match = PIN.fullmatch(requirement)
        if match is None or profiles['web'].get(canonical(match[1])) != match[2]:
            raise ValueError(f'Compose web dependency differs from project: {requirement}')
    for profile in ('web', 'engine'):
        content = (locks / f'{profile}.txt').read_text()
        entries = list(LOCK_ENTRY.finditer(content))
        seen = set()
        for i, entry in enumerate(entries):
            name, version = canonical(entry[1]), entry[2]
            block = content[entry.end():entries[i + 1].start() if i + 1 < len(entries) else len(content)]
            if name in seen or profiles[profile].get(name) != version or not HASH.search(block):
                raise ValueError(f'{profile}: mismatched, duplicate or unhashed dependency {name}')
            seen.add(name)
        built = {'pip', 'atropos-client', 'atraxis' if profile == 'web' else 'atraxis-atropos'}
        if seen != set(profiles[profile]) - built:
            raise ValueError(f'{profile}: incomplete dependency lock')


if __name__ == '__main__':
    check()
    print('Version coherence verified: project, Compose, dependency and image locks')
