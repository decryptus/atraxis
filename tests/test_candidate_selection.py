"""Release selection distinguishes source metadata from an authorized version change."""
import importlib.util
from pathlib import Path
import unittest

SPEC = importlib.util.spec_from_file_location('candidate_selection',
    Path(__file__).resolve().parents[1] / 'scripts/select-candidate-version.py')
selection = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(selection)


class CandidateSelectionTests(unittest.TestCase):
    def test_metadata_edit_does_not_select_an_existing_candidate(self):
        self.assertFalse(selection.selected('1.1.0rc2', 'push', '1.1.0rc2'))
        self.assertFalse(selection.selected('1.1.0', 'push', '1.0.11'))

    def test_changed_candidate_and_explicit_dispatch_still_require_release_gates(self):
        self.assertTrue(selection.selected('1.1.0rc3', 'push', '1.1.0rc2'))
        self.assertTrue(selection.selected('1.1.0rc3', 'push'))
        self.assertTrue(selection.selected('1.1.0rc2', 'workflow_dispatch'))

    def test_invalid_release_events_and_versions_are_refused(self):
        with self.assertRaises(ValueError):
            selection.selected('1.1.0rc2', 'pull_request')
        for version in ('1.1.0', '1.1.0rc0', '1.1.0rc2\n'):
            with self.assertRaises(ValueError):
                selection.selected(version, 'workflow_dispatch')
