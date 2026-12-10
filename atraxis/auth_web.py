"""Same-origin account page and explicit session/token operations."""
import json

from httpdis.authentication import AuthenticationDenied
from httpdis.httpdis import HttpResponse

from atraxis.authentication import INVENTORY_SCOPE, WEB_SCOPE, request_from_handler
from atraxis.web import CSS, STYLE_HASH

AUTH_BODY_BYTES = 4096
TOKEN_TTL = 86400
AUTH_HEADERS = {'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
                'X-Frame-Options': 'DENY', 'Referrer-Policy': 'no-referrer'}
PAGE_HEADERS = dict(AUTH_HEADERS, **{'Content-Type': 'text/html; charset=utf-8',
    'Content-Security-Policy': "default-src 'none'; script-src 'self'; connect-src 'self'; "
        "style-src 'sha256-" + STYLE_HASH + "'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"})
PAGE = '''<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Account · Atraxis</title><style>''' + CSS + '''</style>
<header><div class="brand">ATRA<span>XIS</span></div><a href="/ui">Inventory</a></header>
<main><h1>Your account</h1><p id="message" role="status" aria-live="polite"></p>
<form id="login" hidden><div class="search-fields">
<label>Username<input name="username" autocomplete="username" maxlength="128" required></label>
<label>Password<input name="password" type="password" autocomplete="current-password" maxlength="1024" required></label>
</div><button class="button" type="submit">Sign in</button></form>
<section id="account" hidden><p id="identity"></p><p><a class="button" href="/ui">Open inventory</a></p>
<button id="logout" class="button" type="button">Sign out</button>
<h2>Inventory API tokens</h2><p>Tokens can only read your authorized inventory and expire after 24 hours.</p>
<button id="issue" class="button" type="button">Create a token</button>
<p id="secret-note" hidden>Copy this token now. It will not be shown again.</p>
<textarea id="secret" aria-label="New API token" rows="3" readonly hidden></textarea>
<ul id="tokens"></ul></section>
<noscript>JavaScript is required to sign in and manage tokens.</noscript></main>
<script src="/auth/app.js" defer></script></html>'''
SCRIPT = '''"use strict";
const byId = id => document.getElementById(id);
const csrfKey = "atraxis-csrf";
let busy = false;
async function api(path, body) {
  const options = {method: body === undefined ? "GET" : "POST", credentials: "same-origin",
    cache: "no-store", redirect: "error", headers: {Accept: "application/json"}};
  if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.headers["X-CSRF-Token"] = sessionStorage.getItem(csrfKey) || "";
    options.body = JSON.stringify(body);
  }
  const response = await fetch(path, options);
  if (!response.ok) throw new Error("Request failed. Sign in again or check service availability. No automatic retry was made.");
  return response.json();
}
function clearSecret() { byId("secret").value = ""; byId("secret").hidden = true; byId("secret-note").hidden = true; }
function signedOut() {
  sessionStorage.removeItem(csrfKey); clearSecret(); byId("tokens").replaceChildren();
  byId("identity").textContent = ""; byId("account").hidden = true; byId("login").hidden = false;
}
async function refresh() {
  const data = await api("/auth/session");
  byId("identity").textContent = "Signed in as " + data.principal;
  byId("account").hidden = false; byId("login").hidden = true;
  byId("tokens").replaceChildren();
  for (const token of data.tokens) {
    const item = document.createElement("li"), button = document.createElement("button");
    item.textContent = "Expires " + new Date(token.expires * 1000).toLocaleString() + " ";
    button.textContent = "Revoke"; button.type = "button"; button.className = "button";
    button.addEventListener("click", () => action(async () => {
      await api("/auth/revoke", {credential_id: token.id}); clearSecret(); await refresh();
    }));
    item.append(button); byId("tokens").append(item);
  }
}
async function action(work) {
  if (busy) return;
  busy = true; byId("message").textContent = "Working…";
  document.querySelectorAll("button").forEach(button => button.disabled = true);
  try { await work(); byId("message").textContent = "Done."; }
  catch (error) { clearSecret(); byId("account").hidden = true; byId("login").hidden = false; byId("message").textContent = error.message; }
  finally { busy = false; document.querySelectorAll("button").forEach(button => button.disabled = false); }
}
byId("login").addEventListener("submit", event => {
  event.preventDefault();
  action(async () => {
    const form = event.target;
    try {
      const data = await api("/auth/login", {username: form.elements.username.value, password: form.elements.password.value});
      sessionStorage.setItem(csrfKey, data.csrf); clearSecret(); await refresh();
    } finally { form.elements.password.value = ""; }
  });
});
byId("logout").addEventListener("click", () => action(async () => {
  await api("/auth/logout", {}); signedOut();
}));
byId("issue").addEventListener("click", () => action(async () => {
  clearSecret(); const data = await api("/auth/tokens", {}); await refresh();
  byId("secret").value = data.token; byId("secret").hidden = false; byId("secret-note").hidden = false;
}));
window.addEventListener("pagehide", clearSecret);
refresh().catch(() => { signedOut(); byId("message").textContent = "Sign in to continue."; });
'''


def _json(value, code=200, **headers):
    return HttpResponse(code=code, data=json.dumps(value),
        headers=dict(AUTH_HEADERS, **{'Content-Type': 'application/json'}, **headers))


def _body(handler, fields):
    if (handler.headers.get_all('Content-Length') is None
            or len(handler.headers.get_all('Content-Length')) != 1
            or handler.headers.get_all('Transfer-Encoding') or handler.headers.get_all('Content-Encoding')):
        raise AuthenticationDenied()
    raw = handler.get_payload().getvalue()
    if len(raw) > AUTH_BODY_BYTES:
        raise AuthenticationDenied()
    def unique(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise AuthenticationDenied()
            value[key] = item
        return value
    try:
        value = json.loads(raw, object_pairs_hook=unique)
    except (ValueError, UnicodeError):
        raise AuthenticationDenied() from None
    if type(value) is not dict or set(value) != fields:
        raise AuthenticationDenied()
    return value


def register(context, provider):
    browser, service = provider.browser, provider.service

    def handle(handler):
        try:
            request = request_from_handler(handler)
            path = request.path
            browser.require_browser(request, mutation=request.method == 'POST')
            if path == '/auth':
                return HttpResponse(data=PAGE, headers=PAGE_HEADERS)
            if path == '/auth/app.js':
                return HttpResponse(data=SCRIPT, headers=dict(AUTH_HEADERS, **{'Content-Type': 'text/javascript'}))
            if request.header('authorization') is not None:
                raise AuthenticationDenied()  # Account management requires a browser session.
            if path == '/auth/login':
                data = _body(handler, {'username', 'password'})
                grant = browser.login(request, data['username'], data['password'])
                if WEB_SCOPE not in grant.identity.scopes:
                    service.logout(grant.secret)
                    raise AuthenticationDenied()
                return _json({'csrf': grant.csrf}, **{'Set-Cookie': browser.cookie(grant.secret, int(service.session_ttl))})
            identity = browser.authenticate(request)
            if WEB_SCOPE not in identity.scopes:
                raise AuthenticationDenied()
            if path == '/auth/session':
                with service.store.transaction() as tx:
                    rows = [{'id': key, 'expires': value['expires']} for key, value in tx.items('tokens')
                            if value['principal'] == identity.principal and value['expires'] > service.clock()]
                return _json({'principal': identity.principal, 'tokens': rows})
            data = _body(handler, {'credential_id'} if path == '/auth/revoke' else set())
            if path == '/auth/logout':
                browser.logout(request)
                return _json({'status': 'signed_out'}, **{'Set-Cookie': browser.expired_cookie()})
            if path == '/auth/tokens':
                grant = service.issue_token(identity.principal, (INVENTORY_SCOPE,), TOKEN_TTL)
                return _json({'token': grant.secret, 'credential_id': grant.credential_id,
                              'expires': grant.expires_at}, code=201)
            key = data['credential_id']
            if type(key) is not str or len(key) != 64 or any(c not in '0123456789abcdef' for c in key):
                raise AuthenticationDenied()
            with service.store.transaction() as tx:
                record = tx.get('tokens', key)
                if record is None or record['principal'] != identity.principal:
                    raise AuthenticationDenied()
                tx.delete('tokens', key)
            return _json({'status': 'revoked'})
        except AuthenticationDenied:
            return _json({'error': 'authentication_required'}, code=401)
        except Exception:
            return _json({'error': 'authentication_unavailable'}, code=503)

    for path in ('auth', 'auth/app.js', 'auth/session'):
        for method in ('GET', 'HEAD'):
            context.register(handle, op=method, name=path, to_auth=False, to_log=False)
    for path in ('auth/login', 'auth/logout', 'auth/tokens', 'auth/revoke'):
        context.register(handle, op='POST', name=path, to_auth=False, to_log=False,
                         max_body_size=AUTH_BODY_BYTES)
