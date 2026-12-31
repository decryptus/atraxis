# Atraxis roadmap

Updated 29 December 2026. Atraxis 1.0 has a bounded reference configuration.
This roadmap distinguishes implemented behavior from later work and broader
qualification. Future priorities may change; no future release date is promised.

## Native sessions and Bearer API — development, not published

The development source adds opt-in HTTPdis SQLite/Argon2id authentication,
HTTPS browser sessions, explicit logout and read-only inventory API tokens.
Basic can remain explicitly configured during transition; native principals
preserve the existing inventory/account/engine mappings. Local provisioning and
configuration preview never overwrite existing files or restart services.
The CLI/Textual inventory clients and Monit-Docker installation sources accept
Bearer tokens. New guided native installations provision a separate writable authentication store for
browser sessions and Bearer API access. The pinned Compose image requires explicit Basic. See the
[user migration guide](docs/authentication.md) and
[contributor validation scope](docs/authentication-development.md).

The web package and web-image lock adopt published Sonicprobe 0.3.68, which keeps
the 0.3.67 SQLite timeout fix for Python 3.15, and HTTPdis 0.8.1, which only
changes its optional OAuth extra (still unused by Atraxis). They also require
DWho 0.3.71 (published 1.0.11 and candidate 1.1.0rc2 pin 0.3.70). The separately
pinned engine keeps Sonicprobe 0.3.66 and HTTPdis 0.7.2.

This is not a new release, a deployment or live qualification. Existing published
archives, image pins and website/demo versions remain unchanged.

## 1.1.0rc2 — HTTPdis dependency candidate published

The Atraxis package and web-image dependency lock now select HTTPdis 0.8.0.
OAuth remains disabled and no new OAuth/MCP endpoint is introduced in Atraxis.
The independently published Atropos 1.0.7 engine keeps its HTTPdis 0.7.2 lock.
The [GitHub prerelease](https://github.com/decryptus/atraxis/releases/tag/v1.1.0rc2)
was published on 7 December 2026 from the exact tested CI archives after all
eleven required PR workflows passed. The automatic two-hour synthetic G3
[run](https://github.com/decryptus/atraxis/actions/runs/47921185295) on the exact
candidate wheel finished successfully the same day. Fresh G1/G2/G3 qualification
remains separate and G3 stays open until that evidence is reviewed; this dependency
change requires full G3. Existing stable packages, images and
qualification evidence are immutable. See [candidate notes](docs/releases/1.1.0rc2.md).

## 1.1.0rc1 — guided installation candidate published

The candidate adds host-approved independent-engine connection, reviewed YAML
installation and bounded upgrade/rollback/recovery of generated bundles. Native
service environments remain separate and preserved; Compose keeps its existing
qualified image pins. Unit, installed-package, Textual and disposable-service
acceptance are development evidence only. The authorized GitHub prerelease was
published on 5 December 2026 from the exact tested CI archives; the synthetic G3
[run](https://github.com/decryptus/atraxis/actions/runs/47496235973) finished
successfully the same day. G1/G2/G3 remain open until evidence for this wheel is reviewed. The independently
qualified 1.0.12 maintenance line is not replaced or republished by this work.
See the [candidate scope and qualification plan](docs/releases/1.1.0rc1.md).

## 1.0.12rc1 — maintenance candidate (GitHub prerelease published)

The [GitHub prerelease](https://github.com/decryptus/atraxis/releases/tag/v1.0.12rc1)
was published on 5 December 2026 from the exact tested CI archives. It includes the PyPI README/project-link corrections and synchronized
Python base/PyYAML inputs. PR CI checks coupled image, dependency and release
versions before builds. Dependabot excludes inputs that need custom lock updates;
maintainers must prepare complete PRs and continue to triage security alerts.
Stable remains 1.0.11. The automatic two-hour synthetic G3
[run](https://github.com/decryptus/atraxis/actions/runs/47492108509) finished
successfully on 5 December 2026; its evidence has not been reviewed. G1/G2/G3
must be closed for the exact new candidate;
no previous evidence is reused and no live upgrade is established here.

## 1.0.11 — native Monit-Docker source authentication (published)

Native `monit_docker` sources support explicit Basic, Bearer and anonymous read-only
collection. Existing sources default to Basic; other adapters and inbound Atraxis
authentication are unchanged. No authentication fallback, redirect or TLS relaxation
is introduced. The implementation passed all eleven PR workflows before merge.
The source distribution is reduced to what is needed to build, install and run Atraxis.
Candidate 1.0.11rc1 passed G1 (four live sources), G2 (isolated cold recovery on
a distinct host) and G3 (two-hour synthetic load and recovery). Original evidence
was reviewed against the exact wheel digest. The final 1.0.11 package preserves
that payload. The [GitHub release](https://github.com/decryptus/atraxis/releases/tag/v1.0.11),
[PyPI package](https://pypi.org/project/atraxis/1.0.11/) and
[Linux amd64 image](https://hub.docker.com/r/decryptus/atraxis/tags?name=1.0.11)
are published; [atraxis.io](https://atraxis.io/) reflects the release in both languages.
At release time the pilot and registry Compose starter retained their earlier pins.
On 22 December 2026 `main` moved the registry Compose starter and guided Compose
installer to the published 1.0.11 web and Atropos 1.0.7 images; this is a source
change, not a new release or a pilot upgrade.
See the [release notes](docs/releases/1.0.11.md).

## 1.0.10 — Sonicprobe maintenance (published)

The web service requires Sonicprobe 0.3.66, which supplies missing `Date` and
`Message-ID` headers for outgoing email. No product runtime Python files or
storage formats change. The [GitHub release](https://github.com/decryptus/atraxis/releases/tag/v1.0.10)
and [PyPI package](https://pypi.org/project/atraxis/1.0.10/) are published. The
guided Compose installer and registry Compose starter still select the qualified
1.0.7 image until a new container publication and digest are verified. No new
endurance or external email delivery evidence is claimed. See the
[1.0.10 release notes](docs/releases/1.0.10.md).

## 1.0.9 — HTTPdis 0.7.1 (published)

The service uses HTTPdis 0.7.1 with a default TCP backlog of 128. Legacy SHA-1 or
DES htpasswd entries must be replaced with supported hashes such as bcrypt before
upgrading a service that uses HTTP Basic authentication. The
[GitHub release](https://github.com/decryptus/atraxis/releases/tag/v1.0.9) and
[PyPI package](https://pypi.org/project/atraxis/1.0.9/) are published; the guided
Compose installer still selects the qualified 1.0.7 image. See the
[1.0.9 release notes](docs/releases/1.0.9.md).

## 1.0.8 — installer and Compose alignment (published)

The Python package and tagged source deliver the 1.0.7 Docker image through both
installation paths. The guided installer verifies the running image against the
registry lock in its real-manager acceptance test. See the
[1.0.8 release notes](docs/releases/1.0.8.md).

## 1.0.7 — Basic ingress follow-up (published)

The failure table evicts its oldest entry at capacity instead of denying unknown
clients. Trusted ingress must overwrite one X-Forwarded-For address; the listener
validates it and isolates failures by client address and account. Direct clients
cannot spoof their limiter key. Regression tests cover table saturation, targeted
account lockout, invalid/duplicate headers and canonical IPv6 addresses.

The exact 1.0.7 wheel passed four-source operational reads and isolated cold
recovery of ten services and two SQLite databases. Two-hour endurance completed
240 rounds with final recovery. G1, G2 and G3 are closed for the bounded profile.
The [GitHub release](https://github.com/decryptus/atraxis/releases/tag/v1.0.7),
[PyPI package](https://pypi.org/project/atraxis/1.0.7/) and Linux amd64 Docker image
are published. PyPI serves the exact reviewed wheel and source archive; a fresh
index installation passed dependency and CLI checks. Registry Compose tests
verified the pinned 1.0.7 image, matching nginx configuration and separate-host
recovery. The [product website](https://atraxis.io/) provides FR/EN installation
and coordinated upgrade instructions.
The published 1.0.7 installer generates guided installs with image 1.0.5.
The pilot was subsequently upgraded to image 1.0.7. All four sources were
current after deployment and account and audit content was verified.
No claim is made that existing 1.0.6 installations contain this follow-up.

## 1.0.6 — ingress and form budgets (published)

The candidate separates Basic failure budgets by account behind configured trusted
proxies. The supplied nginx configurations enforce a per-client request budget;
existing deployments must apply both changes together. Four active forms per
account/controller replace the previous limit of sixteen. Core CI now rejects
compact Python statements (Ruff E701–E703), with the earlier formatting-only
commit recorded for blame tooling.

Unit and disposable Compose acceptance cover account isolation, expiry, form
eviction, ingress bursts and forged forwarding headers. These runtime changes
are not part of 1.0.5 and require a newly qualified package before publication or
deployment; the previous release's operational evidence cannot qualify them.
The exact 1.0.6 package has now passed fresh operational source reads and isolated
cold recovery and verified two-hour endurance (240 rounds). G1, G2 and G3 are
closed for the bounded reference scope. GitHub, Docker Hub and PyPI publication
are verified, including a fresh index installation and pip check. The EN/FR site
has been promoted after registry verification. See the
[1.0.6 qualification notes](docs/releases/1.0.6.md).
The guided installer currently pins the published 1.0.5 image, which still has
the shared Basic peer budget. Updating that pin to a newly qualified image is
required before the guided deployment can deliver the complete correction.
The 1.0.6 registry Compose starter selected its verified web digest and
matching proxy trust configuration. All twelve promotion workflows passed this exact
recipe before publication. Its engine and client pins remain unchanged.

## 1.0.5 readability patch

The readability patch expands compact Python statements throughout the application. Its exact package passed operational cold recovery and two-hour endurance qualification. See the [release notes](docs/releases/1.0.5.md).

## 1.0.4 access controls

Atraxis 1.0.4 limits repeated Basic authentication failures, filters TCP peers for
non-loopback proxy deployments, isolates rule form tokens and renders scoped
inventory navigation directly. Existing non-loopback configurations need
`general.trusted_proxy_networks` before upgrade. See the [runtime guide](docs-runtime.md).
The Python install and core test matrices include 3.13.

## 1.0.3 HTTP read deadlines

The installed-image tests exercise slow headers and bodies with HTTPdis 0.6.39. See the [release notes and qualification scope](docs/releases/1.0.3.md).

## 1.0.2 release

The guided installer passed its Compose and native installation tests. The
1.0.2 runtime passed operational recovery and a two-hour synthetic endurance run. See the [1.0.2 qualification notes](docs/releases/1.0.2.md).
The release is available on [GitHub](https://github.com/decryptus/atraxis/releases/tag/v1.0.2), [PyPI](https://pypi.org/project/atraxis/1.0.2/) and [Docker Hub](https://hub.docker.com/r/decryptus/atraxis/tags?name=1.0.2).

## Available today

- Read-only HTTP collection and an authenticated inventory API and web interface,
  with explicit current, historical and unavailable observations.
- Selected numeric Prometheus samples, including Covenant exports, with explicit
  label projection, sample timestamps, read grants and inventory search. This
  experimental adapter does not supply metric-driven interventions or graphs.
- Complete Monit-Docker and CertLord inventory through optional Covenant observation
  plugins and Prometheus, with native field/freshness correspondence checks.
  Direct API access remains recommended; production capacity and retention costs
  for the indirect routes remain to be qualified.
- Scoped accounts, organizations, memberships, bounded delegation and inventory
  permissions; section searches through the documented web, CLI and Textual flows.
- SQLite account storage, explicit backup/restore, configuration setup and
  diagnostics.
- Local source configuration and inventory grant commands with explicit OS identity,
  separate review/apply, current authority checks and atomic audit. Host-provisioned
  connection catalogs and inventory scopes remain separately managed.
- Rule authoring, scenario tests, explicit activation and rollback, intervention
  inspection and uncertainty reconciliation through the independent Atropos API
  client. Atropos owns the engine and authoritative rule state.
- A single-host Docker Compose installation with persistent storage, verified TLS
  and optional, explicitly selected worker profiles.
- An [operator journey](docs/operator-journey.md) covering separate credentials,
  scoped read access, renewal and recovery using the existing commands.

Collection never authorizes an intervention. Saving or testing a rule does not
activate it. Execution requires an approved binding and current permissions.

## First stable reference

Atraxis 1.0 closes the scope, operational cold-recovery and explicitly authorized
integration gates for the [documented reference configuration](docs/v1.0.md).
The [delivery baseline](docs/v1-delivery.md) and contributor evidence index retain
what was tested and what remains outside this release.
[Atraxis 1.0.0](https://github.com/decryptus/atraxis/releases/tag/v1.0.0) publishes
the exact qualified CI archives with their source and validation provenance.

The operational reference uses a current direct Monit observation, one approved
non-destructive HTTPS diagnostic through Auton, and the existing local Alertmanager
receiver. Actual firing/resolution and duplicate refusal are verified. This does
not enable automatic remediation or qualify email/SMS/chat or human receipt.
The public demonstration remains read-only.

The earlier four-hour synthetic SQLite/Redis campaign is retained at its original
inputs; it is not an integrated-queue or live throughput benchmark. Future scope
and broader operational promises require their own evidence.

## Patch 1.0.1

Patch `1.0.1` selects the stable client and adds the Docker image. It selects the published Atropos client
1.0.0 and aligns Compose/integration inputs with the matching Atropos 1.0.0 tag.
Fresh optional-client installation and the existing integration/recovery checks
must pass on the exact change. The published Atraxis 1.0.0 archives and their
original qualification remain unchanged. Package and image publication remain explicit; no deployment or extended
endurance claim follows automatically from this dependency update.

## Guided installation — implementation candidate

The first stage adds an internal preparation engine and synthetic security tests:
strict plans, host-owned filesystem/network capabilities, real source HTTPS and
adapter checks, certificate/key matching and create-only private bundles. See the
[contributor design and limits](docs/installation-core.md).

The Textual preparation wizard now provides simple/advanced inputs, source selection, credential entry, review and explicit preparation. The host supplies fixed TLS materials and may declare one physical storage alias. The operator guide includes captures of the actual screens. Optional host-authorized deployment now generates and starts either a two-container Compose site or a native systemd user service. Both check authenticated HTTPS readiness.
The development branch, published in the 1.1.0rc1 and 1.1.0rc2 GitHub prereleases, adds optional connection to a host-provisioned independent Atropos service through its API client, with exact-identity/revision read checks and explicit browser editing selection. A bounded YAML entry point uses the same engine and requires review before apply. Guided maintenance now stages fresh upgrades, preserves prior runtimes/bundles for rollback and explicitly recovers complete installations, with checksum, format and current-authority checks. New-engine provisioning and assisted policy provisioning remain future work; operational qualification/publication of this integrated guided profile remains pending. Each stage
must reuse the engine checks instead of adding frontend-only validation.

PyPI/Docker Hub releases, Compose, public websites and demonstrations remain on
their published baseline. They require updates when the integrated installation
flow is qualified and explicitly released; this internal candidate is not enabled
on those surfaces.

## Release engineering

Generic `X.Y.ZrcN` GitHub prereleases, automatic two-hour endurance on the exact
candidate wheel and stable publication from a payload-equivalent final build are
implemented. G1 used a reviewed administrator observation; G2 runs through closed
`decryptus/deploy` commands and the approved GitHub environment. Both preserve
original authority and containers. Evidence review closes gates for the named
candidate only; ordinary merges remain independent of operational qualification.
See the [release process](docs/release-process.md).

## Qualification and limits

Disposable Compose acceptance exercises the operator guide's read-only access
example against an authenticated HTTPS fixture. It verifies source isolation,
wrong-context denial, account revocation, login rotation with recreation, engine
token replacement without service restart and web/engine CA renewal. Subsequent
cold restoration preserves the rotated credentials, account state and audit,
rule history and revoked access. A separate scoped inventory reader and its TLS
source configuration remain active in the cold backup. This does not qualify
automated certificate issuance, site identity provisioning or live host recovery.
See [validation scope](docs/contributing.md#operator-access-acceptance).

A separate-host recovery case transfers the exact application/proxy images,
complete cold volumes and site files between two disposable CI hosts. It verifies
retained audits, revoked access, queued work and execution pause; an explicit
resume after action revocation must cancel the queued synthetic run without an
effect. A synthetic HTTP receipt accepted before a lost response also retains its
uncertain state and target lock across the transfer. Guarded workers do not replay
it; explicit reconciliation checks current rights and the reviewed state, records
an attestation and releases the lock without executing later steps. These synthetic checks qualify SQLite with the storage-backed queue;
see the
[separate-host scope](docs/contributing.md#recovery-on-a-separate-host). The separate
operational recovery described in the [1.0 support matrix](docs/v1.0.md) verifies
the existing pilot state, installed inventory sources and current authority on a
distinct host. Reconciliation against arbitrary surviving external systems remains
outside that bounded operational reference.

The restored inventory profile initially reports its absent source as unavailable.
Reconnecting a disposable HTTPS source must produce fresh source and receipt
timestamps, preserve read scope and unknown values, and grant no engine rights.
Timeouts and refused redirects retain the last snapshot as history; reconnection
restores current data. Revoking the restored reader must immediately deny access.
These checks use synthetic data and do not qualify a live source or its authority.

A controlled synthetic chain completed 14,436.558 seconds of load, 292 cycles and
7,300 test admissions, followed by 653.346 seconds of quiescence and recreation
recovery. The workload used four workers, queue capacity 24 and container limits
of 512 MiB, 2 CPUs and 128 PIDs. Those results describe that bounded workload;
they do not establish general leak absence, maximum throughput or long-term
production stability.

Remote account authority, additional account storage adapters, inventory catalog
editing and global cross-section search remain future work. High availability
and hot backup are outside the initial stable-release scope.

The 1.0 support matrix names the qualified versioned configuration, API and storage
contracts. Unsupported formats are rejected explicitly; stored data is not silently
converted or deleted. Prototype compatibility and arbitrary component combinations
are not promised.
