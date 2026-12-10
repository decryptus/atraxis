# Authentication integration and validation

Generic account hashing, login admission, SQLite transactions, session/token
expiry, revocation and cookie policy are reused from HTTPdis 0.8.0. Argon2id is
provided by its optional `auth` extra. No shared-library fork or generic local
credential store is introduced. Atraxis owns only route admission, its existing
identity mappings, the account page and explicit host provisioning/configuration.

Basic is an explicit transitional provider branch. It is never attempted after
a failed Bearer or cookie credential. Native authentication preserves the exact
principal exposed as `HTTP_AUTH_USER`, so current business handlers continue to
check organization, inventory and engine permissions. API tokens are limited to
the fixed read routes; they cannot access web authoring or token administration.

HTTPdis's browser policy accepts JSON mutations with a separate CSRF header.
Atraxis also has HTML forms with existing actor/operation-bound one-use tokens.
The adapter admits only the enumerated existing form routes with an exact origin,
host and content type; each route still consumes its own form token and verifies
live permissions before mutation. New form routes must be reviewed explicitly.

Core unittest covers real loopback HTTPdis/SQLite, login, revocation, restart,
expiry, permission changes, credential mixing, TLS-cookie attributes and failure
closure. Installer tests use disposable HTTPS and verify exact outgoing headers,
private bundle material and refusal of fallback/redirects. Textual tests exercise
the actual mode selector. `scripts/check_auth_browser.py` runs real Chromium on
desktop/mobile, including issuance, revocation, logout and enlarged text, in the
existing PR browser workflow. These are synthetic acceptance, not live-source,
recovery-host or endurance qualification.

The version remains the development branch's existing version. Previously
published archives, qualification records and independent Atropos pins must not
be changed or reused. A later candidate needs a new version, exact archive-bound
qualification and the normal release gates. Public registry metadata, deployed
sites and demos remain on their published releases until that delivery.
