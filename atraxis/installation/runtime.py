"""Identify the installed runtime used by a guided service, without executing a plan."""
import hashlib
import importlib.metadata
import json
import re
from pathlib import Path
import subprocess
import sys

import atraxis
from atraxis.installation.validation import InstallError, require

IMAGE = re.compile(r'[a-z0-9][a-z0-9./_-]*:[A-Za-z0-9_.-]+@sha256:[0-9a-f]{64}')

# Execute the same fixed code under the prior interpreter to verify rollback.
IDENTITY_CODE = '''import hashlib, importlib.metadata, json
from pathlib import Path
import atraxis
root = Path(atraxis.__file__).resolve().parent
files = sorted(root.rglob('*.py'))
assert 1 <= len(files) <= 1024
h = hashlib.sha256()
for p in files:
    assert p.is_file() and not p.is_symlink() and p.stat().st_size <= 4194304
    h.update(str(p.relative_to(root)).encode() + b'\\0' + p.read_bytes() + b'\\0')
print(json.dumps(dict(version=importlib.metadata.version('atraxis'), sha256=h.hexdigest())))
'''


def current(mode):
    from atraxis.installation import deployment
    if mode == 'compose':
        return dict(mode=mode, web=deployment.WEB_IMAGE, proxy=deployment.PROXY_IMAGE)
    require(mode == 'systemd', 'unsupported_installation')
    # Use the installed package in this interpreter; no caller-selected program.
    root = Path(atraxis.__file__).resolve().parent
    paths = sorted(root.rglob('*.py'))
    require(1 <= len(paths) <= 1024, 'unsupported_installation')
    digest = hashlib.sha256()
    for path in paths:
        require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 4194304,
                'unsupported_installation')
        digest.update(str(path.relative_to(root)).encode() + b'\0' + path.read_bytes() + b'\0')
    return dict(mode=mode, python=sys.executable, version=importlib.metadata.version('atraxis'),
                sha256=digest.hexdigest())


def verify(identity):
    from atraxis.installation.deployment import SAFE_PATH
    require(type(identity) is dict, 'unsupported_installation')
    mode = identity.get('mode')
    if mode == 'compose':
        require(set(identity) == {'mode', 'web', 'proxy'} and all(
            type(identity[k]) is str and IMAGE.fullmatch(identity[k]) for k in ('web', 'proxy')),
            'unsupported_installation')
        return
    require(mode == 'systemd' and set(identity) == {'mode', 'python', 'version', 'sha256'}
            and type(identity['python']) is str and SAFE_PATH.fullmatch(identity['python']),
            'unsupported_installation')
    try:
        result = subprocess.run([identity['python'], '-I', '-c', IDENTITY_CODE],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=15,
            env={'PATH': '/usr/bin:/bin', 'LANG': 'C'}, check=False)
        require(result.returncode == 0 and len(result.stdout) <= 1024, 'runtime_changed')
        actual = json.loads(result.stdout)
        require(actual == {k: identity[k] for k in ('version', 'sha256')}, 'runtime_changed')
    except (OSError, ValueError, subprocess.TimeoutExpired):
        raise InstallError('runtime_changed', 'destination') from None
