"""Select an explicit candidate version change; metadata edits never republish."""
import os
from pathlib import Path
import re
import subprocess
import tomllib

CANDIDATE = re.compile(r'(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)rc[1-9][0-9]*')
COMMIT = re.compile(r'[0-9a-f]{40}')


def selected(version, event, previous=None):
    candidate = CANDIDATE.fullmatch(version) is not None
    if event not in ('push', 'workflow_dispatch'):
        raise ValueError('unsupported_release_event')
    if event == 'workflow_dispatch' and not candidate:
        raise ValueError('release_candidate_version_required')
    return candidate and (event == 'workflow_dispatch' or version != previous)


def main():
    version = tomllib.loads(Path('pyproject.toml').read_text())['project']['version']
    event = os.environ['GITHUB_EVENT_NAME']
    previous = None
    if event == 'push':
        before = os.environ['BEFORE_SHA']
        if not COMMIT.fullmatch(before):
            raise ValueError('invalid_previous_commit')
        if before != '0' * 40:
            raw = subprocess.check_output(['git', 'show', before + ':pyproject.toml'], text=True, timeout=10)
            previous = tomllib.loads(raw)['project']['version']
    candidate = selected(version, event, previous)
    with open(os.environ['GITHUB_OUTPUT'], 'a') as output:
        output.write(f'version={version}\ncandidate={"true" if candidate else "false"}\n')
    print('Candidate version selected' if candidate else 'No candidate version change:', version)


if __name__ == '__main__':
    main()
