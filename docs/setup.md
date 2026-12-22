# Set up and diagnose Atraxis

For the complete order of installation, access provisioning and maintenance, use
the [operator journey](operator-journey.md).

Use Python 3.11 through 3.15 and install the native `libmagic` dependency, then install
Atraxis as described in the [runtime guide](../docs-runtime.md). `setup` prepares
a starter configuration. `doctor` explains configuration and source-read problems.
Neither command starts a daemon, creates account permissions or submits an
intervention. They run locally as the operator, not through a browser endpoint.

## Prepare the files

Create a directory owned by your service/operator account, with no group or
other write permission. The examples use `/etc/atraxis`; choose a directory you
own if installing without root. For a development installation with the auth extra,
create the first account with `atraxis auth init --database /etc/atraxis/auth.db
--username operator`. Enter the password at the hidden prompt. For an explicit
Basic installation, prepare a private htpasswd file and use `--auth-file`.

For a source, prepare a separate private JSON credentials file containing its
`username` and `password` fields. Use an account allowed to read that component's
observation API. See [source configuration](source-configuration.md) for the
credential and optional CA-bundle formats. Atraxis login credentials and source
credentials are separate.

## Review a starter configuration

The development example below uses sessions and Bearer. With the published Basic
release, replace the auth-origin option with `--auth-file /etc/atraxis/users.htpasswd`.

```sh
atraxis setup \
  --output /etc/atraxis/atraxis.yml \
  --auth-origin https://console.example.net \
  --source-id server-a \
  --source-kind monit_docker \
  --source-origin https://monit.example.net \
  --source-credentials-file /etc/atraxis/monit-credentials.json
```

This validates the candidate and prints a YAML preview without creating the
destination or contacting the source. Add `--source-ca-file /path/to/ca.pem` when
using a private CA. Use `--source-kind certlord` for certificate observations.
Paths supplied to `setup` resolve against your current directory and are written
as absolute references, so saving the configuration elsewhere does not change
which files are used. Credential contents and certificate material are not copied
into the configuration.

Repeat the same command with **`--write`** to create the file with mode `0600`.
The destination must not exist; existing files and symbolic links are never
replaced. A complete file is published only after validation and disk flush.
If an I/O failure is reported, inspect the destination before trying again: a
complete file may already have been published. Do not remove it blindly.

The listener defaults to `127.0.0.1:9810`. A non-loopback listener needs explicit
`--behind-tls-proxy`, at least one `--trusted-proxy-network` (for example `192.0.2.10/32`), and a properly isolated HTTPS reverse proxy; this flag does
not install a proxy or validate its TLS configuration. Plain HTTP source reads
are allowed only for literal loopback addresses with
`--allow-source-loopback-http`, intended for local tests. Remote sources require
HTTPS; redirects are refused.

The four source options must be supplied together. You can omit them all to
prepare an empty starter, but it will never report ready without sources. The
starter supports one initial source; edit the YAML for additional sources and
advanced collection limits, then validate it again.

## Check configuration and connections

Start with the offline diagnostic:

```sh
atraxis doctor --config /etc/atraxis/atraxis.yml
```

It checks listener/authentication settings, source settings and configured
account, inventory and rule profiles independently. Missing/corrupt SQLite or
JSON account stores are reported without initialization or conversion. Other
account adapters are explicitly marked unverified and are not loaded by the
offline diagnostic. With rule profiles enabled, install the matching independent
Atropos client; its configured token/CA files are validated without RPCs or
environment-variable overrides. No remote engine permissions are inferred.

Explicitly opt in to one source observation read per configured source:

```sh
atraxis doctor --config /etc/atraxis/atraxis.yml --probe-sources
```

These are fixed-route GET requests to `/v1/status` for monit-docker,
`/api/certificates/observations` for CertLord and `/api/v1/query` for Prometheus
with the configured metric selection. At most four run concurrently,
using each source's configured timeout/size/resource limits. Invalid local
configuration prevents all network probes. A source failure does not suppress
results for other sources. There are no automatic retries, redirects, rule
mutations, notifications or workflow submissions. Ctrl-C/SIGTERM cancel and reap
the reader processes. The diagnostic does not connect to the Atraxis daemon or
Atropos engine and does not test an HTTPS reverse proxy.

Successful HTTP delivery is insufficient: the payload, source readiness and
observation freshness must also validate. Stale or invalid data never becomes a
healthy empty inventory. The report contains fixed error codes and advice,
without source response bodies, credential contents or raw exceptions.

Add `--json` for structured output. `sources_ready: null` means **not checked**,
not ready. The result is a point-in-time check; the running daemon performs its
own continued collection.

| Exit code | Meaning |
| --- | --- |
| `0` | Requested checks passed; offline checks still do not establish source readiness |
| `1` | Invalid/unreadable local configuration or a required configured component |
| `2` | Operator attention needed: no sources, shared inventory, unverified adapter, or failed/stale source observations |
| `130` / `143` | Interrupted by Ctrl-C / SIGTERM |

## Enable access and start explicitly

The starter preserves existing behavior: **all authenticated users share the
configured inventory**. Before adding users who need scoped access, create the
[SQLite account directory](accounts.md), configure
[inventory access](web-inventory.md#access-and-scope) and rerun `doctor`.
Account administrator rights and Atropos intervention rights remain separate.
For rules, follow the [web rule connection guide](web-rules.md); `setup` does not
create an engine, implicit rule grant or action binding.

Once the diagnostic findings are resolved or explicitly understood:

```sh
atraxis check-config --config /etc/atraxis/atraxis.yml
atraxis serve --config /etc/atraxis/atraxis.yml
```

Visit `/ui` at the configured origin. Test actual login and scoped access with
the intended users. The diagnostic checks that the htpasswd file is readable and
nonempty; it does not verify a password or prove TLS ingress, deployment capacity
or end-to-end intervention readiness.


## Rotate the Atraxis login password

HTTP Basic usernames identify the same mapped accounts before and after a
password change. Account membership, delegated authority and engine permissions
are separate; do not rename/reuse an identity to rotate its password.

The login file is loaded when the Atraxis HTTP service starts. Replacing it
alone does **not** revoke the password already loaded in a running process.

1. Use a planned maintenance window. Stop the Atraxis HTTP service and verify
   the listener is closed; an external proxy must not keep forwarding to an old
   replica. If a credential is compromised, close access before preparing its
   replacement. Do not leave another process serving the previous login file.
2. In a private trusted directory, prepare the complete replacement login file
   using your approved HTTPdis-compatible strong password hashing tooling.
   Preserve all unrelated entries. Never put a password in a command argument,
   URL, configuration YAML, source repository, review ticket or terminal log.
   Publish the protected file by atomic replacement on the same local filesystem;
   preserve the required service ownership and private permissions.
3. Validate the daemon configuration, then start the service using its normal
   approved operator procedure. This is a restart, not hot password reload.
4. Through the intended verified HTTPS ingress, require a 401 for the old
   password and successful authentication for the replacement. Check an
   unaffected account and the intended account's actual scoped access separately.
   If verification fails, keep the listener closed while investigating; never
   silently restore a compromised secret.
5. Close old browser tabs/contexts and open a fresh authenticated context.
   Restart discards process-local review/confirmation tokens. Review any pending
   change again; do not resubmit an old confirmation or an uncertain mutation.

This procedure affects the HTTP login only, including its inventory/administration
surfaces. It does not rotate a source password, engine token, remote gateway
token or Auton credential. For the file-backed Atropos hop, use
[the separate engine-token procedure](rule-remote.md#rotate-a-file-backed-engine-token).

Record the component, account identity, operator, time and verified outcome in
your trusted host/change-management audit. Do not record raw secrets or password
hashes. Atraxis's account/rule audit records business changes; replacement of an
external credential file does not itself append an integrated credential-rotation
event. There is no password-reset API, self-service password screen, automatic
cross-replica invalidation or distributed cutoff of already authorized work.

## Guided preparation in the terminal

In the installer account’s virtual environment, install the published package with
the terminal and TLS dependencies, then launch the wizard.

```sh
python -m pip install 'atraxis[textual,installer]==1.0.11'
atraxis install-wizard
```

Native deployments use the installed 1.0.11 package. Guided Compose and the
[registry Compose starter](docker-compose.md) both deploy the published 1.0.11
image. The guided installer pins its SHA-256 digest. The trusted proxy must overwrite
`X-Forwarded-For` with `$remote_addr`; see the
[ingress limits and image requirements](http-transport.md#basic-attempts-behind-a-trusted-ingress).

### Prepare the host once

The administrator provisions the physical directory
`/var/lib/atraxis/installations` with mode `0700` and ownership matching the
installer account. For a separate data disk, the example below assumes that
`/var/lib/atraxis` is a symlink to `/srv/data/atraxis`, and that the administrator
created `/srv/data/atraxis/installations` with those permissions. For a direct
installation directory, omit the entire `root_link` entry. In both layouts the
physical ancestors must be owned by root or the installer and have no group or
other write access. Once opened, the destination stays fixed for the session.

Provision `/etc/atraxis/installer/` with the same trusted ancestry. Store these
regular files with mode `0600`, owned by root or the installer and readable by
the installer. Links are refused here.

| File | Contents |
| --- | --- |
| `policy.json` | Allowed sources, source networks, listeners and optional storage alias |
| `server.crt`, `server.key` | Server certificate chain and matching unencrypted PKCS#8 key |
| `source-monit.ca.pem` | Trusted source CA for the ID `monit`. Provide one CA file per configured ID. |

Example policy using documentation-only addresses. Replace the source name,
network and TLS material with the values for your site.

```json
{
  "deployments": ["compose", "systemd"],
  "listeners": ["127.0.0.1"],
  "networks": ["192.0.2.40/32"],
  "sources": [
    {"source_id": "monit", "kind": "monit_docker", "origin": "https://monit.example.test"}
  ],
  "root_link": {"alias": "/var/lib/atraxis", "target": "/srv/data/atraxis"}
}
```

### Walk through the screens

1. Select a host-authorized deployment method or keep **Prepare files only**. Enter a new installation name and the hostname on the server certificate.
   Advanced network settings expose the listener address and port. The default
   port is 8443. Tab moves between controls. Space toggles a checkbox.
2. Select the authorized sources to include and enter the installation login and
   per-source credentials. Password fields are masked. Back preserves your entries.
3. Review the deployment method, listener, server name and selected sources.
   **Prepare** stages a private bundle only. **Install and start** writes the
   runnable configuration, starts the selected services and tests the HTTPS API.
4. A ready result requires the expected server certificate, refusal of anonymous
   access and authenticated readiness with current source inventory. Open
   `https://<server-name>:<port>/ui` using the login you supplied.

### Choose a deployment method

Run the wizard as a dedicated non-root installation account. The optional host
policy key `deployments` enables the listed methods. Omitting it leaves only
preparation available. Both methods deploy read-only inventory with one login;
the operator provisions DNS, certificate trust and source permissions in advance.

| Method | Host prerequisites | What starts |
| --- | --- | --- |
| Docker Compose | Linux amd64, a local rootful Docker Engine without user namespace remapping, Docker Compose 2.24+ and existing access to the local socket | Two digest-pinned containers, Atraxis and its HTTPS proxy. The host account UID/GID reads private bind mounts. The web container must be able to reach every source. A host loopback URL resolves inside its own network namespace. |
| Native systemd | Debian/Linux with Python 3.11–3.15, Atraxis installed in the wizard's persistent Python environment, and an active systemd user manager | One enabled user service runs Atraxis directly with TLS. No Docker or Nginx is required. For unattended boot the administrator enables lingering for the dedicated account. |

The wizard writes a salted login hash for both deployment methods. Source
credentials remain private files. Use a fresh installation name. Deployment paths
and the native interpreter path must contain only ASCII letters, digits,
slashes, dots, underscores and hyphens. A conflicting manager project or unit is refused.

For an installation named `site`, inspect a native deployment with
`systemctl --user status atraxis-site.service`. Stop and disable it with
`systemctl --user disable --now atraxis-site.service`. For Compose, run
`docker compose ps` or `docker compose down` in its private installation folder.
A startup/readiness failure can leave files and running services. Inspect the
manager before further action. The wizard never automatically deletes the site.
Use the [existing Compose guide](docker-compose.md) for installations including
Atropos and the rule engine.

![Installation wizard with site name and server access fields](images/installation-access.png)

![Review screen listing the listener and selected source before preparation](images/installation-review.png)

If a check fails, use the field and error code to correct the input or the host
policy. Restart after a policy change. For a failed or uncertain write, inspect
the private destination before retrying. An existing directory is never reused.

### Connect an existing independent Atropos service (development)

This addition is implemented on the development branch; the published 1.0.11
wizard does not include it. Install the tested development package with
`[installer,textual,rules]` for native use. Atropos remains a separately operated
service: this wizard neither installs its engine nor opens its databases.

The host policy may add an `atropos` object:

```json
{
  "origin": "https://192.0.2.20:8443",
  "subject": "operator",
  "organization": "example",
  "rule": "inspection",
  "revision": "0123456789abcdef0123456789abcdef",
  "editing": false
}
```

Place this object under `atropos` alongside the existing `listeners`, `networks`
and `sources`. Supply private `engine.token` and `engine.ca.pem` files in
`/etc/atraxis/installer`, with the same ownership and mode `0600` as the other
host files. The engine address must be an explicit IP covered by host `networks`,
with a certificate containing that IP in its SAN. DNS engine endpoints are
currently refused: the independent client's transport does not expose a pinned
DNS connection. Source hostnames retain the existing DNS-pinning checks.

Provision the token, subject, organization and read rights **in Atropos** first.
Choose an existing rule and its exact revision as the read-permission check.
The wizard offers **Connect the host-approved Atropos engine**, initially off.
The review shows the endpoint, identity, organization, revision and editing mode.
Application reads that exact revision using the independent API client before
writing the installation, then checks again after HTTPS readiness.

With `editing: false`, rule browsing is read-only. With `editing: true`, the
existing browser editing and lifecycle forms are exposed at the exact reviewed
HTTPS origin. Atropos still checks each operation's current rights; the successful
read probe does not establish create, test, activate or intervention permission.
Neither mode creates a grant, saves/tests/activates a rule, starts a worker or
submits an intervention during installation. A pre-existing engine continues its
own independently configured operation; connecting it does not pause it.

### Non-interactive guided installation (development)

`atraxis install` uses the same engine, fixed host policy, TLS materials, source
probes and deployment methods as the terminal. It accepts a private UTF-8 YAML
file (mode `0600`, owned by the installer, regular and not linked):

```yaml
version: 1
username: operator  # must match the separately supplied login
deployment: systemd  # prepare, systemd or compose; must be host-authorized
plan:
  version: 1
  name: site
  access_mode: bearer   # default for new installs; pinned Compose requires explicit basic
  listen_address: 127.0.0.1
  listen_port: 8443
  server_name: console.example.test
  atropos: true       # optional; requires the separate host-owned connection
  sources:
    - source_id: monit
      kind: monit_docker
      origin: https://monit.example.test
```

Review offline with `atraxis install --plan installation.yml`. It prints the
selected components and a `review_sha256`, with `status: unverified`; it makes no
network request and starts no service. Separately prepare a private credentials
YAML file with exactly `login: {username, password}` and
`source_credentials: {<source-id>: {username, password}}`. Never put passwords or
tokens on the command line. Supply values as quoted scalars; aliases and duplicate
keys are refused. The existing minimum login password length is 16 characters.

Apply the reviewed input explicitly:

```sh
atraxis install --plan installation.yml --apply \
  --review-sha256 <digest-from-review> --credentials-file credentials.yml
```

A changed plan or host TLS/engine material invalidates the digest. This is a
local review consistency check, not an authorization token: all host authority,
credentials, certificates, source and engine checks run again when applying.
Plan input is limited to 16 KiB and eight YAML levels; credentials to 256 KiB.
Unknown keys, unsupported versions, aliases, duplicates, implicit schema type
conversions and oversized inputs fail before application. JSON reports use exit
0 for success and 2 for refusal/failure. `prepared` means files only; `ready`
requires service startup and authenticated HTTPS readiness.

| Diagnostic | Action |
| --- | --- |
| `review_changed` | Review the current plan and host materials again. |
| `engine_client_missing` | Install the matching `rules` extra in the installer/native environment. |
| `engine_access_denied` | Check token-to-subject/organization mapping and read permission for the exact revision in Atropos. |
| `engine_unavailable` | Check the independent service, endpoint, certificate SAN/expiry and configured CA; the client deliberately does not expose remote error bodies. |
| `engine_revision_unavailable` | The exact revision is missing or outside the current read scope; verify it in Atropos. |
| `engine_invalid_response` | Check the supported client/service contracts and exact rule revision. |
| `startup_uncertain` | Inspect the manager and private site before any retry; services may already be running. |

TLS, access and source checks are point-in-time results. No error triggers an
automatic retry, rollback, cleanup or permission change.

### Upgrade, roll back and recover a guided installation (development)

`atraxis install-maintain` handles the generated single-login, read-only inventory
profile, optionally connected to an independent Atropos. It supports the new
version-1 `installation.json` metadata and complete checksum manifest. It refuses
older bundles without this metadata, incomplete bundles, modified configuration,
extra databases/account profiles, unknown files, links and unsupported formats.
Refusal preserves the files. Use the existing [operator journey](operator-journey.md)
and [Compose recovery procedure](docker-compose.md) for manually extended sites;
their existing account/engine backup facilities are unchanged.

Keep a private YAML file containing only the current `login` username/password.
Review each operation first, then repeat with `--apply --review-sha256 <digest>`.
A maintenance review verifies protected files, login, TLS and runtime identity;
it reads local manager state where needed but does not stop/start services or
contact sources/Atropos. Application rechecks the review and live sources/engine.

```sh
# Restart a complete bundle after a failed/uncertain startup or explicit stop.
atraxis install-maintain recover --name site --credentials-file maintenance.yml

# Run this from the new installed Atraxis environment, preserving the old one.
atraxis install-maintain upgrade --name site --target site-next \
  --credentials-file maintenance.yml

# Return from site-next to the unchanged, preserved site bundle/runtime.
atraxis install-maintain rollback --name site-next --target site \
  --credentials-file maintenance.yml
```

An upgrade stages a fresh destination before stopping the prior service. The
endpoint, sources, exact login hash, source credentials, TLS and engine mapping
remain unchanged. It starts the new runtime and verifies authenticated HTTPS and
the engine read again. It never changes Atropos grants, rules, active generations,
audit or stored data. The previous directory is retained; no automatic deletion,
conversion or compensating rollback occurs. Rollback requires matching protected
inputs and the original runtime. It does not roll back engine state or permissions.

For **systemd**, install the new package into a separate persistent virtual
environment and invoke maintenance with that environment's `atraxis` command.
Keep both environments and their dependencies intact. The bundle records the
interpreter, package version and Python payload digest; a changed/missing prior
runtime is refused. Upgrading in place would destroy the rollback runtime and is
therefore rejected. The old user unit is disabled and stopped before the new one
is enabled, preventing both from competing for the endpoint after reboot.

For **Compose**, maintenance uses the digest-pinned images selected by the
installed installer. Upgrade requires changed image references; if the installer
still selects the same images it refuses the operation. Existing containers are
stopped without removing volumes or private bundles. The previous image pins
remain available for explicit rollback. This workflow does not accept a custom
image, command, package URL or storage migration in its plan.

For **cold recovery**, stop the site and preserve its entire private installation
directory with its manifest, ownership and permissions through the existing host
backup procedure. Restore it at the same absolute path under the same installer
UID/GID, with its recorded native environment or pinned Compose images. Review
`recover` against current host policy. The independent Atropos must be recovered
through its own supported backup procedure first; Atraxis neither copies its
storage nor claims a local inventory restart restored remote engine data.

Each application takes an exclusive maintenance lock and writes a private,
create-only `operation-<id>` intent directory. A separate `-done` record appears
only after verification. An intent without completion means the result needs
inspection; it never authorizes replay. Inspect the manager, preserved bundles
and current engine/source state, then make a new explicit recovery/rollback
review. `operation_uncertain` may mean a service is stopped or already running.
`runtime_changed`, `unsupported_installation` and `invalid_bundle` require
restoring the supported original inputs or using the manual recovery procedure.
No failure automatically deletes files, retries a write or starts another worker.

## Session authentication setup

For the development source, `setup` also accepts `--auth-database` and
`--auth-origin`. See [sessions and API tokens](authentication.md) for explicit
provisioning, configuration previews, transition and rollback.
