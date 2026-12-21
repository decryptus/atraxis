# Browser sessions and API tokens

This feature is implemented in the development source. Published 1.0.11 and
1.1.0rc2 archives do not contain it. Do not select an older image to enable it.

Atraxis can use a private HTTPdis SQLite authentication database with Argon2id
password hashes. Browsers sign in at `/auth`; applications use a Bearer token.
The account principal remains the existing username used by inventory, account
and engine mappings. Authentication does not grant organization membership,
inventory access, rule editing or execution rights.


The development source requires Sonicprobe 0.3.68, including the 0.3.67 SQLite timeout
compatibility fix for Python 3.15. Install the declared dependencies together.
## Install and provision

Install the reviewed source with `python -m pip install '.[auth]'`, or add the
`auth` extra to the corresponding future package version. Run provisioning as
the service's Unix user. Create a private directory owned by that user first;
its parent must not be writable by other users. Keep authentication data apart
from an immutable application environment or guided installation bundle.

```sh
atraxis auth init --database /var/lib/atraxis-auth/auth.db --username operator
```

The command prompts twice without echo. Use at least 16 characters. It creates
a new database exclusively; it never replaces one. For noninteractive setup,
`--password-file` reads a private, owner-held mode-0600 UTF-8 file (an optional
final newline is removed). Never pass a password as a command argument.
Provision each existing username explicitly with `auth add-user`. Existing
htpasswd hashes are not imported, and no existing account or grant is deleted.

For a new configuration, `atraxis setup` accepts `--auth-database` and
`--auth-origin` instead of `--auth-file`. Both may be supplied during transition.
For an existing configuration, prepare a new sibling file:

```sh
atraxis auth configure --config /etc/atraxis/atraxis.yml \
  --database /var/lib/atraxis-auth/auth.db \
  --origin https://inventory.example.test \
  --output /etc/atraxis/atraxis-sessions.yml
```

Review the preview, then repeat with `--write` to create the new file without
overwriting anything or restarting a service. Relative paths keep their meaning
because both configurations must be in the same directory. Sources, identity
mappings and permissions are preserved. The effective settings are:

```yaml
general:
  auth_database: /var/lib/atraxis-auth/auth.db
  auth_origin: https://inventory.example.test
  auth_basic_file: users.htpasswd  # Explicit temporary Basic access, if needed.
```

The origin must be the exact public HTTPS origin, with no path or trailing slash.
HTTP is accepted only on literal loopback addresses for local tests. All configured
web write origins must match. Existing TLS and trusted-proxy restrictions remain.
The proxy must preserve the public Host and forward cookies and Authorization.
It must not add another Basic challenge to the session/login routes.

Run `doctor`, switch the service to the reviewed configuration explicitly, and
test both logins and the current grants before removing Basic. A second
`auth configure` with `--disable-basic` prepares that removal as a separate file.
To roll back the configuration, select the preserved original; keep the new
database for investigation or a later retry. There is no automatic fallback.

New guided native installations provision the installation login for browser sessions and
Bearer API access. The wizard selects this mode by default. Batch plans accept
`plan.access_mode: bearer` (default) or `plan.access_mode: basic`. This setting
controls incoming Atraxis access. Each upstream source has its own credentials.
The pinned guided Compose image supports only explicit Basic. Existing deployments
retain their configured authentication when recovered or upgraded.

Keep the private SQLite file `.auth-<installation>.sqlite` in the installation
root. Recovery, upgrade and rollback reuse that database, including token revocations.
Stop the service before making a cold backup. At startup, a single warning gives
the number of Basic usernames without an enabled native account, if any. Once
all accounts are provisioned, verify clients have switched before disabling Basic.

## Browser access

Open `/ui` to reach the login screen, or `/auth` directly. The account page lets
you return to the inventory, sign out, create an inventory token or revoke one
of your own tokens. New tokens are displayed once. Keep them out of screenshots,
logs, shared files and URLs. Browser storage contains only the separate CSRF
value, never the session credential or API token.

Sessions use HttpOnly, SameSite=Strict cookies, with Secure and the `__Host-`
prefix on HTTPS. Absolute duration is eight hours and idle duration is thirty
minutes. Sign-out revokes the session on the server. Login rotates an existing
session. Password reset and account disabling revoke all native sessions and
tokens for that account. Basic access, when explicitly retained, has its own
htpasswd lifecycle and must be disabled there too.

JSON account operations require the exact origin and a CSRF header. Existing
HTML editing forms retain their actor/operation-bound, single-use confirmations
and live permission checks. Tokens cannot use these browser editing routes.
Browser cookies and Authorization cannot be combined. Incorrect, expired or
revoked credentials never trigger a Basic or anonymous fallback.

## Read-only API and CLI

Tokens have the `inventory:read` scope and retain the user's current inventory
restrictions. They work with GET/HEAD on `/healthz`, `/readyz`, `/v1/status` and
`/v1/inventory/search`. They cannot administer accounts or perform rule actions.
Web-issued tokens expire after 24 hours. Trusted local provisioning may select a
TTL up to 30 days:

```sh
atraxis auth issue-token --database /var/lib/atraxis-auth/auth.db \
  --username operator --output /var/lib/atraxis-auth/client.token
```

The secret is written once into a new mode-0600 file. Only its revocation ID and
expiry are printed. CLI and Textual inventory clients accept:

```yaml
origin: https://inventory.example.test
auth_mode: bearer
credentials_file: client.token
```

Local administration commands also include `auth revoke-token --credential-id`,
`auth set-password --username` and `auth disable-user --username`, each with
`--database`. These are trusted host operations, not public administration APIs.
Coordinate local account changes; do not run concurrent provisioning commands.

## Monit-Docker installation sources

In the wizard, choose **Bearer · API token** for a Monit-Docker source and enter
a dedicated token with `status:read`. The password field is masked, the username
is hidden, and the review shows the selected mode without the token. Batch plans
accept `auth_mode: bearer` on that source; the private credentials YAML contains
`source_credentials: {source-id: {token: ...}}`. The installer probes the same
mode over verified HTTPS and writes a private `.token` file used by the runtime.
CertLord sources retain Basic. Bearer sources are supported by preparation and
native systemd installation. The guided Compose mode refuses them until its
separately qualified image pin is updated. Failure or redirection is not retried with another
credential type.

## Packaging and operational limits

New source-built web images include the authentication dependency. Runtime
containers need a writable persistent **directory** for the database and SQLite
journal, owned by the service user; mounting only the file is insufficient.
Do not put the database in a read-only configuration mount or a temporary layer.
Existing published/qualified image pins are unchanged, including the guided
Compose image. There is no OAuth login, SSO or MFA enrollment in this feature.
