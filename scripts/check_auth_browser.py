"""Real Chromium session/token acceptance on disposable HTTPdis + SQLite only."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]

from playwright.sync_api import sync_playwright, expect
from test_native_auth import NativeWebTests, PASSWORD


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--chromium', help='explicit local executable; CI uses its pinned browser image')
    options = parser.parse_args()
    fixture = NativeWebTests()
    try:
        fixture.setUp()
        output = ROOT / 'web-browser-artifacts'
        output.mkdir(exist_ok=True)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(**({'executable_path': options.chromium} if options.chromium else {}))
            try:
                for label, width, height in (('desktop', 1440, 1000), ('mobile', 390, 844)):
                    context = browser.new_context(viewport={'width': width, 'height': height})
                    page = context.new_page()
                    errors = []
                    page.on('pageerror', lambda error: errors.append(str(error)))
                    page.goto(fixture.origin + '/ui')
                    page.get_by_role('button', name='Sign in', exact=True).wait_for()
                    page.screenshot(path=str(output / ('auth-' + label + '-login.png')), full_page=True)
                    page.get_by_label('Username', exact=True).fill('alice')
                    page.get_by_label('Password', exact=True).fill(PASSWORD)
                    page.get_by_role('button', name='Sign in', exact=True).click()
                    page.get_by_text('Signed in as alice', exact=True).wait_for()
                    page.get_by_role('button', name='Create a token', exact=True).click()
                    page.locator('#secret:not([hidden])').wait_for()
                    token = page.locator('#secret').input_value()
                    assert len(token) == 43
                    assert page.evaluate('localStorage.length') == 0
                    assert token not in page.evaluate('JSON.stringify(sessionStorage)')
                    response = playwright.request.new_context()
                    try:
                        headers = {'Authorization': 'Bearer ' + token}
                        assert response.get(fixture.origin + '/v1/status?organization=default', headers=headers).status == 200
                        assert response.get(fixture.origin + '/v1/status?organization=hidden', headers=headers).status == 403
                        page.get_by_role('button', name='Revoke', exact=True).click()
                        expect(page.locator("#tokens li")).to_have_count(0)
                        assert response.get(fixture.origin + '/v1/status?organization=default', headers=headers).status == 401
                    finally:
                        response.dispose()
                    assert page.locator('#secret').input_value() == ''
                    page.evaluate("document.documentElement.style.fontSize = '200%'; document.body.style.fontSize = '24px';")
                    assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
                    page.screenshot(path=str(output / ('auth-' + label + '-account.png')), full_page=True)
                    page.get_by_role('link', name='Open inventory', exact=True).click()
                    page.get_by_role('link', name='Account · Sign out', exact=True).click()
                    page.get_by_role('button', name='Sign out', exact=True).click()
                    page.get_by_role('button', name='Sign in', exact=True).wait_for()
                    assert context.request.get(fixture.origin + '/auth/session').status == 401
                    assert not errors, errors
                    context.close()
            finally:
                browser.close()
    finally:
        fixture.doCleanups()
    print('Browser authentication passed: desktop/mobile, sessions, tokens, scope, revocation, logout and enlarged text.')


if __name__ == '__main__':
    main()
