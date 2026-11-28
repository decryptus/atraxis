import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import urllib.error

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/promote-pypi.py'
spec = importlib.util.spec_from_file_location('promote_pypi', SCRIPT)
promote = importlib.util.module_from_spec(spec)
spec.loader.exec_module(promote)


class PromotionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / 'release-assets'
        self.source.mkdir()
        (self.root / 'pyproject.toml').write_text('[project]\nname="atraxis"\nversion="2.3.4"\n')
        q = {'version': '2.3.4', 'gates': promote.GATES}
        path = self.root / 'docs/releases/2.3.4-qualification.json'
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(q))
        self.files = {'atraxis-2.3.4-py3-none-any.whl': b'fixture wheel', 'atraxis-2.3.4.tar.gz': b'fixture source'}
        for name, data in self.files.items():
            (self.source / name).write_bytes(data)
        report = {'version': '2.3.4', 'distribution': 'atraxis', 'release_commit': 'a' * 40,
                  'prerelease': False, 'operational_gates_closed': True, 'operational_qualification': q,
                  'package_manifest': {'version': '2.3.4', 'distribution': 'atraxis',
                      'files': {'dist/' + name: {'sha256': hashlib.sha256(data).hexdigest(), 'size': len(data)}
                                for name, data in self.files.items()}}}
        (self.source / promote.PROVENANCE).write_text(json.dumps(report))
        (self.root / 'release-ref.json').write_text(json.dumps({'ref': 'refs/tags/v2.3.4', 'object': {'type': 'commit', 'sha': 'a' * 40}}))
        self.refresh_metadata()

    def refresh_metadata(self):
        paths = [p for p in self.source.iterdir() if p.name != promote.CHECKSUMS]
        (self.source / promote.CHECKSUMS).write_text(''.join(f'{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n' for p in sorted(paths)))
        self.metadata = {'tag_name': 'v2.3.4', 'draft': False, 'prerelease': False,
                         'html_url': 'https://github.com/decryptus/atraxis/releases/tag/v2.3.4',
                         'assets': [{'name': p.name, 'state': 'uploaded', 'digest': 'sha256:' + hashlib.sha256(p.read_bytes()).hexdigest(), 'size': p.stat().st_size} for p in self.source.iterdir()]}
        self.write_metadata()

    def write_metadata(self):
        (self.root / 'release-metadata.json').write_text(json.dumps(self.metadata))

    def test_exact_release_and_missing_registry_stage_both_files(self):
        version, files = promote.verify_release(self.root)
        self.assertEqual(version, '2.3.4')
        self.assertEqual(set(files), set(self.files))
        with patch.object(promote, 'existing_files', return_value=set()):
            promote.promote(self.root, '--stage')
        self.assertEqual({p.name: p.read_bytes() for p in (self.root / 'pypi-upload').iterdir()}, self.files)

    def test_partial_publication_stages_only_missing_file(self):
        present = {next(iter(self.files))}
        with patch.object(promote, 'existing_files', return_value=present):
            promote.promote(self.root, '--stage')
        self.assertEqual({p.name for p in (self.root / 'pypi-upload').iterdir()}, set(self.files) - present)

    def test_registry_verification_requires_both_files(self):
        with patch.object(promote, 'existing_files', return_value=set()):
            with self.assertRaisesRegex(ValueError, 'pypi_release_incomplete'):
                promote.promote(self.root, '--verify')
        with patch.object(promote, 'existing_files', return_value=set(self.files)):
            promote.promote(self.root, '--verify')

    def test_tampered_archive_is_refused(self):
        (self.source / next(iter(self.files))).write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'release_digest_mismatch'):
            promote.verify_release(self.root)

    def test_unexpected_and_duplicate_assets_are_refused(self):
        self.metadata['assets'].append(self.metadata['assets'][0])
        self.write_metadata()
        with self.assertRaisesRegex(ValueError, 'unexpected_release_files'):
            promote.verify_release(self.root)

    def test_missing_asset_digest_is_refused(self):
        self.metadata['assets'][0].pop('digest')
        self.write_metadata()
        with self.assertRaisesRegex(ValueError, 'release_digest_mismatch'):
            promote.verify_release(self.root)

    def test_draft_and_candidate_releases_are_refused(self):
        for field in ('draft', 'prerelease'):
            with self.subTest(field=field):
                self.metadata[field] = True
                self.write_metadata()
                with self.assertRaisesRegex(ValueError, 'published_stable_release_required'):
                    promote.verify_release(self.root)
                self.metadata[field] = False

    def test_mismatched_source_and_qualification_are_refused(self):
        path = self.source / promote.PROVENANCE
        original = json.loads(path.read_text())
        for field, value in [('release_commit', 'b' * 40), ('operational_gates_closed', False), ('operational_qualification', {})]:
            with self.subTest(field=field):
                path.write_text(json.dumps(dict(original, **{field: value})))
                self.refresh_metadata()
                with self.assertRaisesRegex(ValueError, 'qualified_release_required'):
                    promote.verify_release(self.root)

    def test_manifest_must_bind_exact_archives(self):
        path = self.source / promote.PROVENANCE
        report = json.loads(path.read_text())
        report['package_manifest']['files']['dist/' + next(iter(self.files))]['sha256'] = 'b' * 64
        path.write_text(json.dumps(report))
        self.refresh_metadata()
        with self.assertRaisesRegex(ValueError, 'package_manifest_mismatch'):
            promote.verify_release(self.root)

    def test_symlink_is_refused(self):
        name = next(iter(self.files)); path = self.source / name
        path.rename(self.root / name); path.symlink_to(self.root / name)
        with self.assertRaisesRegex(ValueError, 'release_digest_mismatch'):
            promote.verify_release(self.root)

    def test_registry_bytes_and_identity_are_verified(self):
        version, files = promote.verify_release(self.root)
        entries = [{'filename': name, 'url': 'https://files.pythonhosted.org/' + name, 'yanked': False,
                    'digests': {'sha256': digest}} for name, digest in files.items()]
        report = {'info': {'name': 'atraxis', 'version': version}, 'urls': entries}
        def fetch(url):
            return json.dumps(report).encode() if url.endswith('/json') else self.files[url.rsplit('/', 1)[1]]
        with patch.object(promote, 'fetch', side_effect=fetch):
            self.assertEqual(promote.existing_files(version, files), set(files))
            for field, value in [('url', 'https://attacker.invalid/file'), ('yanked', True), ('digests', {'sha256': '0' * 64})]:
                original = entries[0][field]; entries[0][field] = value
                with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'registry_file_mismatch'):
                    promote.existing_files(version, files)
                entries[0][field] = original
            self.files[entries[0]['filename']] = b'tampered registry download'
            with self.assertRaisesRegex(ValueError, 'registry_file_mismatch'):
                promote.existing_files(version, files)

    def test_only_registry_404_means_absent(self):
        for code in (404, 500):
            with patch.object(promote, 'fetch', side_effect=urllib.error.HTTPError('url', code, 'fixture', {}, None)):
                if code == 404:
                    self.assertEqual(promote.existing_files('2.3.4', {}), set())
                else:
                    with self.assertRaises(urllib.error.HTTPError):
                        promote.existing_files('2.3.4', {})


if __name__ == '__main__':
    unittest.main()
