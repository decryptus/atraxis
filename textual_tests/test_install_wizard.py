"""Drive the real screens and preparation engine with a disposable HTTPS source."""
import os
from pathlib import Path
import socket
import sys
import tempfile
import unittest

from textual.widgets import Input, Select, Static
from atraxis.installation.engine import Engine
from atraxis.installation.filesystem import DIRECTORY_FLAGS, Root
from atraxis.installation.validation import parse
from atraxis.installation.wizard import InstallWizard

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tests'))
from test_installation import LOGIN, https_fixture, material, monit, plan, policy


class WizardTests(unittest.IsolatedAsyncioTestCase):
    async def test_bearer_selection_masks_token_and_prepares_exact_material(self):
        token = 'synthetic-wizard-token'
        with tempfile.TemporaryDirectory() as directory, https_fixture(payload=monit, require_auth=False) as (url, ca, seen):
            root = Root(os.open(directory, DIRECTORY_FLAGS))
            self.addCleanup(root.close)
            document = plan(url)
            with socket.socket() as sock:
                sock.bind(('127.0.0.1', 0))
                document['listen_port'] = sock.getsockname()[1]
            cert, key, _ = material()
            app = InstallWizard(Engine(policy(url), root), parse(document), cert, key, {'monit': ca})
            async with app.run_test(size=(100, 34)) as pilot:
                await pilot.click('#next')
                for field, value in [('login', LOGIN['username']), ('password', LOGIN['password'])]:
                    app.query_one('#' + field, Input).value = value
                app.query_one('#auth-0', Select).value = 'bearer'
                await pilot.pause()
                self.assertFalse(app.query_one('#user-0').display)
                self.assertTrue(app.query_one('#secret-0', Input).password)
                app.query_one('#secret-0', Input).value = token
                await pilot.click('#next')
                self.assertEqual(app.step, 2)
                review = str(app.query_one('#review', Static).content)
                self.assertIn('bearer', review)
                self.assertNotIn(token, review)
                await pilot.pause(0.4)
                await pilot.click('#next')
                await pilot.pause()
                self.assertTrue(app.prepared, app.query_one('#error', Static).content)
                self.assertEqual(seen, [('/v1/status', 'Bearer ' + token)])
                self.assertEqual((Path(directory) / document['name'] / 'source-monit.token').read_text(), token + '\n')

    async def test_keyboard_validation_review_back_and_confirm_real_preparation(self):
        with tempfile.TemporaryDirectory() as directory, https_fixture(payload=monit) as (url, ca, seen):
            root = Root(os.open(directory, DIRECTORY_FLAGS))
            self.addCleanup(root.close)
            document = plan(url)
            with socket.socket() as sock:
                sock.bind(('127.0.0.1', 0))
                document['listen_port'] = sock.getsockname()[1]
            cert, key, _ = material()
            app = InstallWizard(Engine(policy(url), root), parse(document), cert, key, {'monit': ca})
            async with app.run_test(size=(100, 32)) as pilot:
                await pilot.click('#advanced')
                field = app.query_one('#port', Input)
                current = field.value
                field.value = '65536'
                app.query_one('#next').focus()
                await pilot.press('enter')
                self.assertEqual(app.step, 0)
                self.assertIn('invalid port', str(app.query_one('#error', Static).content))
                field.value = current
                await pilot.pause(0.4)
                await pilot.press('enter')
                self.assertEqual(app.step, 1)
                for field, value in [('login', LOGIN['username']), ('password', LOGIN['password']),
                                     ('user-0', LOGIN['username']), ('secret-0', LOGIN['password'])]:
                    app.query_one('#' + field, Input).value = value
                # Let the step-1 layout settle before clicking, as for the other transitions.
                await pilot.pause(0.4)
                await pilot.click('#next')
                self.assertEqual(app.step, 2, app.query_one('#error', Static).content)
                self.assertNotIn(LOGIN['password'], str(app.query_one('#review', Static).content))
                await pilot.click('#back')
                self.assertEqual(app.query_one('#secret-0', Input).value, LOGIN['password'])
                await pilot.pause(0.4)
                await pilot.click('#next')
                self.assertEqual(app.step, 2)
                self.assertEqual(seen, [])
                self.assertEqual(list(Path(directory).iterdir()), [])
                await pilot.pause(0.4)
                await pilot.click('#next')
                await pilot.pause()
                self.assertTrue(app.prepared, (app.step, app.busy, app.query_one("#error", Static).content))
                self.assertTrue((Path(directory) / document['name'] / 'complete.json').is_file())
                self.assertEqual(len(seen), 1)
