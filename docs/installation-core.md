# Installation preparation core

This development implementation provides guided installation and reviewed maintenance.
The engine backs the [Textual preparation wizard](setup.md#guided-preparation-in-the-terminal). The explicit host-authorized deployment methods are described in the operator guide. Existing `setup`/Compose behavior is unchanged.
The preparation-only bundle is not a daemon configuration. Deployment produces a separate runnable configuration in the new site directory.

## Scope and dependencies

`atraxis.installation.engine.Engine` separates untrusted installation data from
host-owned authority. The simple and advanced screens and the YAML batch frontend call this
same engine. Preview validates the plan offline and reports `unverified`.
`prepare` validates everything again, probes the sources, then creates a fresh
private input bundle and reports `prepared`, with `services_started: false`, in preparation-only mode. A host-authorized deployment reports `ready` only after its local manager starts the service and authenticated HTTPS readiness succeeds.

Development installation: `python -m pip install ".[installer]"`. The extra pins
Cryptography for certificate inspection; it does not add Textual, an engine,
Docker access, a privileged helper or a new entry point. Callers of the spawned
probe must use Python's normal `if __name__ == '__main__':` entry guard.

Preparation alone creates no running service. Optional deployment creates an HTTP login hash, generates local inventory configuration and invokes a fixed manager command after final review. Atropos provisioning (as distinct from connecting an existing service),
certificate issuance and host Nginx configuration remain outside this stage. Compose uses its own isolated TLS proxy.

## Trust boundaries

The threat model is hostile form/batch data and hostile source responses inside
an otherwise trusted local process and OS account. It is not a sandbox against
root, malicious Python code, an already compromised installer UID, or a malicious
operator who owns the host capabilities. The implementation targets Linux/POSIX.

The host must separately provision:

- A private installation root at `/var/lib/atraxis/installations`, owned by the
  installer effective UID, mode `0700`. All ancestors must be owned by root or
  that UID, without group/other write access, and must be physical directories except for one explicitly declared alias.
- An immutable `Authority`: exact allowed HTTPS origins including ports,
  explicit IP networks and exact allowed IPv4 listener addresses. The form cannot
  supply or extend this policy. Broad default routes are refused. Loopback and
  private source addresses need explicit allowance; link-local, unspecified,
  multicast and ambiguous/mapped addresses are refused.
- Credential and TLS material acquired securely by the embedding application.
  The engine accepts values/bytes, never caller-selected material file paths.
  The terminal entry point imports only fixed, bounded regular files from a trusted directory.

An advanced-mode switch cannot alter any of these capabilities. `Root(fd)` is a
trusted internal directory capability, used with disposable test directories;
it is not a public output-directory option or a field in the installation plan.

## Input contract

`preview(raw)` and `prepare(raw, ...)` take a bounded UTF-8 JSON **byte string**.
Duplicate keys, non-finite values, excessive nesting, unknown fields and implicit
type conversions are rejected. The exact version-1 fields are:

| Field | Meaning and restriction |
| --- | --- |
| `version` | Integer `1`, not a boolean |
| `name` | Fresh child slug: `[a-z][a-z0-9_-]{0,47}` |
| `listen_address` | Canonical IPv4 literal from host authority |
| `listen_port` | Integer 1024–65535; actually reserved during preparation |
| `server_name` | Canonical IP or lowercase ASCII domain; exact certificate SAN match |
| `sources` | 1–16 unique source IDs with exactly `source_id`, `kind`, `origin` |

This stage accepts the direct `monit_docker` and `certlord` adapters. Prometheus
adapter setup remains future wizard scope; existing runtime support is unchanged.
Origins must be canonical HTTPS origins without path, credentials, query,
fragment, whitespace, zone identifier or interpolation syntax. There is no silent
trimming, IDN conversion or malformed-address correction.

The keyword arguments to `prepare` are `login`, `source_credentials`,
`certificate`, `private_key`, and `source_cas`. Credential maps have exactly
`username`/`password`; per-source maps must match the source IDs exactly. Login
passwords have a 16-character minimum; source passwords must be nonempty. Values
are bounded and control characters refused. Quotes, dollar signs and SQL-looking
password text remain JSON data; they are never interpolated into commands or
queries. `login.json` contains prepared input, **not an initialized account**.

TLS inputs must be bounded PEM bytes. The server key is unencrypted PKCS#8,
RSA ≥2048 or EC ≥256 bits. It must match the leaf certificate; dates, exact SAN,
leaf constraints, optional server-auth EKU and supplied issuer signatures are
checked. Wildcards and legacy key encodings are intentionally unsupported in this
first stage. The supplied server chain is not proof of public/browser trust or
revocation status. Such deployment checks still belong to later qualification.
Expensive server-key and CA parsing runs in a disposable worker with a five-second
deadline (`validation_timeout` on expiry), before port reservation, source access
or bundle creation. Byte/count limits are enforced before spawning.
Each source requires explicit PEM trust bytes; ambient client credentials and
environment-selected CA paths are not used.

## Real checks and effect order

1. Reparse the entire plan, recheck host authority, copy and validate credentials
   and TLS inputs. There is no reusable preview approval token.
2. Bind the selected local port without address/port reuse. Keep the reservation
   through source checks and bundle creation. This is a point-in-time check;
   ownership of that port is not guaranteed after preparation returns.
3. Open/check the trusted root. For each source, spawn a disposable bounded
   worker. Credentials pass through process IPC, never command-line arguments.
4. Resolve DNS once, check **every** returned address against the host authority,
   and connect directly to one approved numeric address while keeping the original
   hostname for certificate verification and SNI. Reject mixed allowed/denied DNS
   answers. Never follow a redirect, discover a proxy or retry a failed probe.
5. Issue one authenticated read of the adapter's fixed observation route. Enforce
   verified TLS, HTTP success, JSON content, response size, unique keys and the
   existing adapter's schema/freshness semantics. Empty authoritative inventory
   is valid; `200 OK` with arbitrary JSON or stale data is not. Five seconds bounds
   each worker's DNS, connection, response and decoding; cleanup adds a short
   bounded join. Sources run sequentially, at most 16.
6. Only after all probes pass, create the new bundle. Release the port and close
   owned descriptors on every exit. Preparation has no listening service.

A probe authenticates and reads; the remote service may record that request in
its access/audit log. No source mutation endpoint is called. External response
bodies and exception text are never returned. `InstallError.report()` exposes
only fixed status/field/code values. Embedding frontends must mask secret input,
avoid logging arguments/local variables and render these reports rather than
tracebacks. This API does not promise to erase Python secret objects from RAM.

## Storage and failure semantics

The writer verifies a declared alias with FD-relative readlink, then opens the independently approved physical path. Only an exact absolute target or its direct relative spelling is accepted. A swapped alias is never used for writing. The writer walks the physical root with directory FDs and `O_NOFOLLOW` at every
component, checks ownership/modes, and uses only a validated child slug. An
existing destination is always refused, including directories, files, hard links
and symlinks. It never overwrites or cleans up an existing installation.

The bundle directory is `0700`, files `0600`, with bounded file count and byte
sizes. Fixed files are `plan.json`, `login.json`, `server.crt`, `server.key`, and
`complete.json`; each source adds `source-<id>.json` and `source-<id>.ca.pem`.
All JSON is serialized. Individual files are create-only and fsynced; the
completion manifest is written last, followed by directory fsyncs. It records
SHA-256 digests of all other bundle files.

This is not an atomic directory rename protocol. A failed write may leave a
private incomplete directory. Failure during completion publication is reported
as `publication_uncertain`; the engine never retries, deletes or reuses it.
A future bundle consumer must parse the completion manifest, verify every file
and its protection, and revalidate current policy/material/network state. Mere
marker existence, a digest, or a previous successful preview must never grant
installation authority. Installation generates runnable files from the freshly revalidated inputs within the same operation. It does not import a previously prepared bundle.

## Qualification and next stages

`tests/test_installation.py` covers strict hostile input, secrets as data,
capability refusal, traversal/symlink/hard-link refusal, a symlink swap, concurrent
creation, permission rechecks, partial/uncertain writes, port occupation and
release, certificate/key/name/expiry mismatch, mixed DNS answers and pinned
connections. Disposable HTTPS servers exercise both native adapters, real TLS
and Basic authentication, TLS-validation/request timeout cleanup, redirects, stale/invalid/oversized
responses and full preparation success/failure. No production source is contacted.

Run the declaration guard and normal suite with the same interpreter:

```sh
python scripts/check-test-collection.py --runner unittest tests
python -m unittest discover -s tests -v
python -m sphinx -n -W --keep-going -b html . /tmp/atraxis-docs
```

The CI core suite installs the explicit extra on Python 3.11–3.13. Package CI
also installs it from the built wheel before the source-archive suite. Existing
installed-CLI checks still exercise the default wheel separately.

Guided deployment covers local rootful Compose or a native systemd user service for read-only inventory. Disposable CI jobs verify both managers. Existing-engine connection and the YAML batch entry point reuse this engine. Reviewed upgrade, rollback and recovery are described below. New-engine provisioning remains future work. Keep the
roadmap, operator docs, package/image publication, websites and demos aligned when
those stages become qualified releases. This candidate requires review before
merge and does not publish or deploy anything.

## Independent connection and batch frontend

The host-owned `Connection` uses only `atropos_client.RuleClient.read` with an
expected actor and exact revision. It never imports Atropos, writes rule state,
or infers other rights from a read. Numeric HTTPS endpoints preserve the host
network capability without duplicating or patching the independent transport.
Private client profiles, token, CA and web identity mapping are included in the
create-only manifest; only the web service mounts these files in Compose.
Preparation and post-start verification both read the selected engine revision.
A post-start failure may leave the service running and must be inspected.

The optional boolean `atropos` is accepted in the existing plan version 1;
absence preserves inventory-only behavior. `batch.py` bounds YAML before handing
serialized data to the existing parser. Both interfaces call `Engine.prepare`.
The batch digest binds review to the plan and host materials without exposing
secrets. It grants no authority and cannot bypass the current checks.

Placement: DWho's configuration helpers provide application configuration and
imports; Sonicprobe's YAML helpers do not provide this installer's byte/depth,
no-alias, capability or create-only contract. Reuse Atraxis's existing strict YAML
loader for the thin frontend and the shared engine for product rules. HTTPdis
continues to serve the generated application. No shared-library fork or new
runtime dependency is introduced.

`guided_engine_tests` runs with separately installed Atraxis/Atropos packages,
disposable Redis and verified HTTPS ingress. It verifies exact revision reads,
actor/organization refusal, revoked scope, wrong TLS trust, engine restart,
rendered web access and unchanged audit/activation. The service payload test
substitutes only the local manager invocation; actual Compose/systemd inventory
acceptance remains a distinct CI job. These are synthetic acceptance results,
not operational G1/G2/G3 qualification.

## Guided maintenance boundary

New runnable bundles include `installation.json` with an explicit schema, manager
and runtime identity. `lifecycle.py` reads through directory FDs, rejects links,
checks file count/size/ownership/mode and every manifest digest, and compares the
runnable configuration to the generated reference profile. Unsupported/custom
profiles and extra data are refused, never stripped. The old preparation-only
bundle format cannot be promoted implicitly.

Fresh preparation and maintenance share `Engine.validate_materials`, `probe` and
`bundle`. Maintenance stages a fresh upgrade directory, preserves the exact login
hash, records intent, stops the prior manager and starts/verifies the chosen site.
Rollback selects an unchanged prior bundle; recovery explicitly restarts a complete
bundle. Unknown stop/start outcomes preserve intent and files without compensation
or retry. The lock serializes maintenance; it is not a security boundary against
the trusted installer UID. Per-operation private records are not a replacement
for the independently owned application/engine audit.

Native runtime identity binds Python sources, version and interpreter. Immutable
side-by-side environments are required; this is not a dependency updater, package
signature verifier or operational qualification record. Compose retains exact
image digests. Source/account/engine storage is never migrated by this profile.
The real-manager guided CI now exercises explicit recovery and checks every
original bundle byte. Independent-service acceptance also exercises restart,
upgrade and rollback between two installed native environments with unchanged
remote engine audit/activation. These synthetic checks do not close operational
G1/G2/G3 or qualify arbitrary custom account/storage configurations.
