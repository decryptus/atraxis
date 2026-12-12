"""Qualify a new inventory deployment on a disposable CI host with real managers."""
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
import http.client
import json
import os
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
from atraxis.installation.engine import Engine, serialize
from atraxis.installation.filesystem import Root, DIRECTORY_FLAGS
from atraxis.installation.validation import Authority
from test_installation import LOGIN, https_fixture, material, monit, plan


def check_ingress(port, ca):
    context = ssl.create_default_context(cadata=ca.decode())

    def request(index, authenticated=False):
        # Forged forwarding headers must not provide a fresh client budget.
        headers = {'X-Forwarded-For': f'192.0.2.{index + 1}'}
        if authenticated:
            value = (LOGIN['username'] + ':' + LOGIN['password']).encode()
            headers['Authorization'] = 'Basic ' + base64.b64encode(value).decode()
        connection = http.client.HTTPSConnection('127.0.0.1', port, context=context, timeout=10)
        try:
            connection.request('GET', '/healthz', headers=headers)
            response = connection.getresponse()
            response.read()
            return response.status
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=16) as pool:
        statuses = list(pool.map(request, range(80)))
    assert set(statuses) <= {401, 429}, statuses
    assert 429 in statuses, 'per-client ingress budget did not reject the burst'
    time.sleep(3)  # Drain nginx's bounded burst before checking normal access.
    assert request(0, authenticated=True) == 200
    print('Compose ingress: burst refused despite forged forwarding headers; normal access recovered.')


def main(mode):
    if os.environ.get('GITHUB_ACTIONS') != 'true' or os.geteuid() == 0:
        raise SystemExit('This acceptance requires a disposable non-root GitHub runner.')
    host = '127.0.0.1'
    if mode == 'compose':
        host = subprocess.check_output(['docker', 'network', 'inspect', 'bridge', '--format',
                                        '{{(index .IPAM.Config 0).Gateway}}'], text=True).strip()
    with tempfile.TemporaryDirectory(dir=Path.home()) as temp, https_fixture(payload=monit, name=host, bind=host) as (url, ca, seen):
        name = 'guided-' + uuid4().hex[:12]
        directory = Path(temp) / name
        doc = dict(plan(url), name=name)
        if mode == 'compose':
            doc['access_mode'] = 'basic'
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            doc['listen_port'] = sock.getsockname()[1]
        root = Root(os.open(temp, DIRECTORY_FLAGS))
        cert, key, server_ca = material()
        unit = f'atraxis-{name}.service'
        try:
            engine = Engine(Authority((url,), (host + '/32',)), root, deployment_modes=(mode,))
            result = engine.prepare(serialize(doc), login=LOGIN, source_credentials={'monit': LOGIN},
                                    certificate=cert, private_key=key, source_cas={'monit': ca}, deployment=mode)
            assert result['status'] == 'ready' and len(seen) >= 2
            assert not (directory / 'login.json').exists()
            if mode == 'compose':
                lock = json.loads((ROOT / 'deploy/compose/images.json').read_text())['images']['web']
                container = subprocess.check_output(
                    ['docker', 'compose', '-f', str(directory / 'compose.yaml'), 'ps', '-q', 'web'],
                    text=True).strip()
                reference, image_id = subprocess.check_output(
                    ['docker', 'inspect', '--format', '{{.Config.Image}} {{.Image}}', container],
                    text=True).split()
                assert reference == lock['name'] + '@' + lock['digest'], reference
                assert image_id in {lock['id'], lock['digest']}, image_id
                check_ingress(doc['listen_port'], server_ca)
            from atraxis.installation.lifecycle import review, apply
            before = {p.name: p.read_bytes() for p in directory.iterdir()}
            maintenance = review(engine, root, 'recover', name, LOGIN)
            resumed = apply(engine, root, 'recover', name, LOGIN, maintenance['review_sha256'])
            assert resumed['status'] == 'ready'
            assert {p.name: p.read_bytes() for p in directory.iterdir()} == before
            print(f'{mode}: fresh deployment and explicit recovery preserved every bundle byte; verified HTTPS passed.')
        finally:
            root.close()
            if mode == 'systemd' and (directory / unit).exists():
                subprocess.run(['systemctl', '--user', 'disable', '--now', unit], check=False)
            if mode == 'compose' and (directory / 'compose.yaml').exists():
                subprocess.run(['docker', 'compose', '-f', str(directory / 'compose.yaml'), 'down'], check=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['systemd', 'compose'])
    main(parser.parse_args().mode)
