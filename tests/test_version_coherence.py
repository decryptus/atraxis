"""Prove partial dependency and image updates fail before expensive CI builds."""
import importlib.util
from pathlib import Path
import shutil
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('version_coherence', ROOT / 'scripts/check-version-coherence.py')
coherence = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(coherence)
FILES = ('pyproject.toml', 'Dockerfile', 'deploy/compose/Dockerfile',
         'deploy/docker/Dockerfile', 'deploy/compose/locks/versions.json',
         'deploy/compose/locks/web.txt', 'deploy/compose/locks/engine.txt',
         'scripts/chain/image-identities.py', 'scripts/chain/image-inputs.json',
         'scripts/chain/engine.Dockerfile', 'scripts/chain/auton.Dockerfile',
         'scripts/network/Dockerfile', 'scripts/chain/atraxis.Dockerfile',
         '.github/workflows/web.yml', '.github/workflows/browser-engine.yml')


class VersionCoherenceTests(unittest.TestCase):
    def test_current_repository_is_coherent(self):
        coherence.check(ROOT)

    def test_partial_updates_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name in FILES:
                dest = root / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, dest)
            coherence.check(root)
            changes = {
                'pyproject.toml': lambda s: s.replace('PyYAML==', 'PyYAML==999.'),
                'Dockerfile': lambda s: s.replace('@sha256:', '@changed:'),
                'deploy/compose/Dockerfile': lambda s: s.replace('@sha256:', '@changed:'),
                'deploy/compose/locks/web.txt': lambda s: s.replace('PyYAML==', 'PyYAML==999.'),
                'deploy/compose/locks/versions.json': lambda s: s.replace('"atraxis": "', '"atraxis": "999.'),
            }
            for name, change in changes.items():
                path = root / name
                original = path.read_text()
                path.write_text(change(original))
                with self.subTest(path=name), self.assertRaises(ValueError):
                    coherence.check(root)
                path.write_text(original)
