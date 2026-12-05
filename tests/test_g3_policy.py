"""Risk-based G3 qualification fails closed and never relabels a short run."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_stable_from_candidate import build_wheel, RUNTIME
from test_qualification_evidence import CandidateFixture, RUN, TAG, COMMIT, _MODULE as EVIDENCE

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('test_g3_policy_module', ROOT / 'scripts/qualification/g3_policy.py')
POLICY = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(POLICY)


class G3PolicyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.old = self.root / 'atraxis-1.0.11-py3-none-any.whl'
        self.new = self.root / 'atraxis-1.1.0rc1-py3-none-any.whl'
        self.runtime = dict(RUNTIME, **{'atraxis/installation/engine.py': b'old installer'})
        build_wheel(self.old, '1.0.11', files=self.runtime)
        build_wheel(self.new, '1.1.0rc1', files=self.runtime)

    def compare(self, **changes):
        build_wheel(self.new, '1.1.0rc1', **changes)
        return POLICY.compare_payloads(self.new, '1.1.0rc1', self.old, '1.0.11')

    def test_metadata_only_and_installer_only_changes_are_eligible(self):
        allowed, changed = self.compare(files=self.runtime, description=b'new README')
        self.assertTrue(allowed)
        self.assertEqual(changed, [])
        allowed, changed = self.compare(files={**self.runtime, 'atraxis/installation/engine.py': b'new installer'})
        self.assertTrue(allowed)
        self.assertEqual(changed, ['atraxis/installation/engine.py'])

    def test_runtime_dependencies_entry_points_and_unknown_files_require_full(self):
        for changes in (
                dict(files={**self.runtime, 'atraxis/server.py': b'new service'}),
                dict(files=self.runtime, requires=b'Requires-Dist: example==2'),
                dict(files=self.runtime, extra={'extra.pth': b'import code'}),
                dict(files={**self.runtime, 'atraxis/cli.py': b'changed dispatch'}),
                dict(files={**self.runtime, 'atraxis/installation/../../collection.py': b'bad path'}),
                dict(files=self.runtime, extra={'atraxis-1.1.0rc1.dist-info/entry_points.txt': b'new entry'})):
            with self.subTest(changes=changes):
                self.assertFalse(self.compare(**changes)[0])

    def test_removing_service_code_requires_full(self):
        files = dict(self.runtime)
        del files['atraxis/cli.py']
        self.assertFalse(self.compare(files=files)[0])

    def baseline(self):
        records = {gate: dict(status='passed', run={'id': 42}, wheel_sha256='a' * 64,
                              sha256=hashlib.sha256(gate.encode()).hexdigest()) for gate in ('G1', 'G2', 'G3')}
        self.provenance = dict(version='1.0.11', distribution='atraxis', release_commit=COMMIT,
            prerelease=False, operational_gates_closed=True,
            operational_qualification=dict(schema=2, version='1.0.11',
                gates={gate: 'closed' for gate in records}, evidence=records,
                evidence_sha256={gate: r['sha256'] for gate, r in records.items()},
                candidate=dict(wheel_sha256='a' * 64,
                               wheel_payload_sha256=POLICY._STABLE.release_payload_digest(self.old, '1.0.11'))))
        self.new.unlink()
        (self.root / 'atraxis-1.0.11.tar.gz').write_bytes(b'sdist')
        self.save_baseline()

    def save_baseline(self):
        (self.root / 'release-provenance.json').write_text(json.dumps(self.provenance))
        (self.root / 'SHA256SUMS').write_text(''.join(
            f'{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n'
            for p in sorted(self.root.iterdir()) if p.name != 'SHA256SUMS'))

    def test_verified_stable_baseline_binds_exact_archives_and_full_g3(self):
        self.baseline()
        identity = POLICY.verify_baseline(self.root, 'v1.0.11', COMMIT)
        self.assertEqual(identity['wheel_sha256'], POLICY.digest(self.old))
        self.assertEqual(identity['g3_evidence_sha256'], self.provenance['operational_qualification']['evidence']['G3']['sha256'])

    def test_missing_failed_mismatched_and_targeted_baselines_are_refused(self):
        self.baseline()
        original = json.dumps(self.provenance)
        changes = (
            ('gates', 'G2', 'open'),
            ('evidence', 'G3', dict(status='failed')),
            ('evidence', 'G3', dict(status='passed', profile='targeted')),
            ('evidence', 'G1', dict(wheel_sha256='b' * 64)),
            ('candidate', 'wheel_payload_sha256', 'f' * 64))
        for section, key, value in changes:
            self.provenance = json.loads(original)
            q = self.provenance['operational_qualification']
            if section == 'evidence':
                q[section][key].update(value)
            else:
                q[section][key] = value
            self.save_baseline()
            with self.subTest(section=section, key=key, value=value), self.assertRaises(ValueError):
                POLICY.verify_baseline(self.root, 'v1.0.11', COMMIT)

    def test_tampered_baseline_archive_is_refused(self):
        self.baseline()
        self.old.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'baseline_checksum_mismatch'):
            POLICY.verify_baseline(self.root, 'v1.0.11', COMMIT)

    def test_service_input_change_forces_full_even_for_equivalent_wheels(self):
        baseline = dict(tag='v1.0.11', commit=COMMIT)
        with patch.object(POLICY, 'prepare_baseline', return_value=(self.root, baseline)), \
                patch.object(POLICY, 'service_inputs', side_effect=['current', 'old']):
            result = POLICY.decide(self.root, self.new, '1.1.0rc1', 'c' * 40)
        self.assertEqual(result['profile'], 'full')
        self.assertFalse(result['service_inputs_unchanged'])

    def test_equal_service_inputs_allow_only_eligible_payload_changes(self):
        baseline = dict(tag='v1.0.11', commit=COMMIT)
        with patch.object(POLICY, 'prepare_baseline', return_value=(self.root, baseline)), \
                patch.object(POLICY, 'service_inputs', return_value='same'):
            result = POLICY.decide(self.root, self.new, '1.1.0rc1', 'c' * 40)
        self.assertEqual(result['profile'], 'targeted')
        self.assertEqual(result['candidate_wheel_sha256'], POLICY.digest(self.new))

    def test_stable_recomputes_scope_instead_of_trusting_targeted_label(self):
        candidate = dict(version='1.1.0rc1', tag='v1.1.0rc1', source_commit=COMMIT,
                         wheel_sha256=POLICY.digest(self.new))
        decision = dict(profile='targeted', baseline=dict(tag='v1.0.11'))
        record = dict(run={'id': 42})
        evidence = dict(schema=2, gate='G3', profile='targeted', status='passed',
            candidate=dict(wheel_sha256=candidate['wheel_sha256'], release_commit=COMMIT),
            run=record['run'], decision=decision, installed_candidates_sha256='e' * 64,
            checks=dict(short_chain='success', installed_core='success'),
            short_report=dict(minimum_seconds=0, completed_rounds=6, recovery_verified=True))
        with patch.object(POLICY, 'command', return_value=COMMIT), \
                patch.object(POLICY, 'decide', return_value=decision) as recompute:
            POLICY.validate_targeted(self.root, self.new, candidate, record, evidence)
            recompute.assert_called_once_with(self.root, self.new, candidate['version'], COMMIT,
                                              baseline_tag='v1.0.11')
        with patch.object(POLICY, 'command', return_value=COMMIT), \
                patch.object(POLICY, 'decide', return_value=dict(decision, profile='full')):
            with self.assertRaisesRegex(ValueError, 'targeted_g3_scope_mismatch'):
                POLICY.validate_targeted(self.root, self.new, candidate, record, evidence)
        evidence['candidate']['wheel_sha256'] = 'f' * 64
        with self.assertRaisesRegex(ValueError, 'targeted_g3_evidence_required'):
            POLICY.validate_targeted(self.root, self.new, candidate, record, evidence)

    def test_baseline_selection_skips_targeted_releases_without_chaining_them(self):
        def commands(root, *args):
            if args[:3] == ('gh', 'release', 'list'):
                return '[{"tagName":"v1.0.12"},{"tagName":"v1.0.11"}]'
            if args[:2] == ('git', 'rev-parse'):
                return COMMIT
            return ''
        baseline = dict(tag='v1.0.11', commit=COMMIT)
        with patch.object(POLICY, 'command', side_effect=commands), \
                patch.object(POLICY, 'verify_baseline', side_effect=[
                    ValueError('full_endurance_baseline_required'), baseline]) as verify:
            _directory, selected = POLICY.prepare_baseline(self.root)
        self.assertEqual(selected, baseline)
        self.assertEqual([call.args[1] for call in verify.call_args_list], ['v1.0.12', 'v1.0.11'])


class TargetedEvidenceTests(CandidateFixture):
    def setUp(self):
        super().setUp()
        self.artifacts = self.root / 'artifacts'
        self.artifacts.mkdir()
        decision = dict(profile='targeted', candidate_wheel_sha256=self.provenance['wheel_sha256'], candidate_commit=COMMIT)
        (self.artifacts / 'g3-decision.json').write_text(json.dumps(decision))
        (self.artifacts / 'installed-candidates.json').write_text('{}')
        self.report = dict(minimum_seconds=0, completed_rounds=6, recovery_verified=True)
        self.write_report()

    def write_report(self):
        (self.artifacts / 'load.jsonl').write_text(json.dumps(dict(phase='complete', report=self.report)) + '\n')

    def evidence(self, **outcomes):
        env = dict(RUN, G3_SHORT_CHAIN_OUTCOME='success', G3_INSTALLED_CORE_OUTCOME='success', **outcomes)
        with patch.dict(os.environ, env):
            return EVIDENCE.targeted_evidence(self.assets, TAG, self.artifacts, COMMIT)

    def test_short_run_is_explicitly_targeted_and_bound_to_current_candidate(self):
        result = self.evidence()
        self.assertEqual(result['profile'], 'targeted')
        self.assertEqual(result['schema'], 2)
        self.assertEqual(result['status'], 'passed')
        self.assertNotIn('load_seconds', result)
        self.assertEqual(result['candidate']['wheel_sha256'], self.provenance['wheel_sha256'])

    def test_failed_skipped_or_missing_test_steps_cannot_pass(self):
        for key in ('G3_SHORT_CHAIN_OUTCOME', 'G3_INSTALLED_CORE_OUTCOME'):
            for outcome in ('failure', 'skipped', '', 'cancelled'):
                with self.subTest(key=key, outcome=outcome):
                    with patch.dict(os.environ, dict(RUN, G3_SHORT_CHAIN_OUTCOME='success', G3_INSTALLED_CORE_OUTCOME='success') | {key: outcome}):
                        result = EVIDENCE.targeted_evidence(self.assets, TAG, self.artifacts, COMMIT)
                    self.assertEqual(result['status'], 'failed')

    def test_missing_or_unrecovered_short_load_fails(self):
        self.report['recovery_verified'] = False
        self.write_report()
        self.assertEqual(self.evidence()['status'], 'failed')
        (self.artifacts / 'load.jsonl').unlink()
        self.assertEqual(self.evidence()['status'], 'failed')

    def test_short_run_cannot_be_recorded_as_full_endurance(self):
        with patch.dict(os.environ, RUN):
            full = EVIDENCE.endurance_evidence(self.assets, TAG, self.artifacts, COMMIT)
        self.assertEqual(full['status'], 'failed')
        self.assertEqual(full['profile'], 'full')

    def test_other_candidate_decision_is_refused(self):
        (self.artifacts / 'g3-decision.json').write_text(json.dumps(dict(profile='targeted', candidate_commit='f' * 40)))
        with self.assertRaisesRegex(ValueError, 'targeted_decision_mismatch'):
            self.evidence()



if __name__ == '__main__':
    unittest.main()
