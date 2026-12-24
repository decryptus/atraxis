# Atraxis engineering requirements

- This source repository is public under GPL-3.0-only by explicit owner authorization. Keep credentials, infrastructure configuration and non-public product intentions private. Publication does not authorize deployment or package releases.
- Keep domain models independent of HTTP, CLI, TUI, source SDKs and credentials. Reuse DWho, HTTPdis and Sonicprobe where their capabilities are needed; do not introduce them into pure parsing merely to add dependencies.
- Preserve autonomous local monit-docker operation. Atraxis owns Centrex; Covenant remains an exporter, Auton executes authorized jobs, Alertmanager delivers notifications.
- Inventory/source adapters remain read-only, without job submission or ambient credentials. Browser rule authoring must use the independent Atropos client with explicit origin, single-use actor-bound forms, current engine permissions and exact revision checks. Never activate or dispatch implicitly when saving/testing a draft.
- Validate source identity, types, freshness and bounded resource counts. Distinguish authoritative empty inventory, unavailable source and historical snapshot. Never replace unknown metrics with zero.
- Product errors and codes must be English and must not contain source secrets, raw response bodies or exception text. Fixed schemas, grammars, enums and limits belong in named module constants.
- Use unittest. Run `python scripts/check-test-collection.py --runner unittest tests` and then `python -m unittest discover -s tests -v`. Report collected, executed and skipped counts. Do not add pytest-only declarations.
- Keep tests synthetic and independent of production systems. Check source isolation, stale data, failure/recovery and no mutation behavior when extending adapters.
- Keep documentation and roadmap honest about implemented behavior, omissions and validation limits. Review before merging; no automatic publication.

## Separate user and contributor documentation

- Maintain two distinct entry points and tables of contents: user documentation
  for installation, configuration, operation, public APIs and troubleshooting;
  contributor documentation for architecture, internals, tests, benchmarks,
  release engineering and development plans.
- Keep README and package descriptions focused on users. Link to the contributor
  guide instead of embedding maintainer procedures. Library API examples belong
  in the user guide when they are needed to integrate the library.
- Keep registry publishing, CI setup, repository secrets and maintainer account
  configuration out of user guides, website manuals and package descriptions.
  Never include credential values or private infrastructure evidence in either guide.
- Put implementation reviews and acceptance records under the contributor
  navigation. Preserve user-facing compatibility limits, migration instructions,
  security requirements and failure semantics in the user documentation.
- Apply this separation to generated documentation and FR/EN website content.
  Update source content and generators together; do not patch only generated HTML.
- Before delivery, inspect both entry points, check links and build documentation
  with warnings treated as errors where supported. Review README/package text and
  the deployed manual for accidental maintainer content. Preserve GPLv3 licensing and existing review, release and deployment approval requirements.


- Rule lifecycle calls must resolve authenticated actor/organization server-side and enforce current scoped permissions. Preserve separate draft and active versions, exact-version test evidence, explicit generation conflicts and audited activation. Keep pure evaluation separate from action execution.

- Keep the rule operator console explicitly local/trusted: derive identity from OS mapping, protect its profile, and never accept actor/grant overrides from rule files. Observation projection must reject absent, stale, ambiguous or wrong-source data; keep native units and never guess restart-window semantics.

- Atraxis must not import the Atropos engine, Redis rule repositories or ZEN, or persist authoritative rules. Use the separately packaged API client. Atropos owns rule lifecycle intelligence and storage. Reject embedded version-1 profiles instead of silently retaining direct storage access.
- Public configuration names describe roles (storage/queue/cache with backend and url), not concrete backend prefixes; document the current format and reject unsupported formats explicitly.

- Preserve explicit decision-to-workflow admission: approved immutable binding, exact active generation, scoped action permission, durable event identity, and authorization before every worker attempt. Manual facts are not trusted telemetry; never silently wire observation to intervention or bypass the guarded worker.

- End-to-end tests must carry one immutable test context through events, decisions, runs, action contexts, results and alerts. Keep their queue/locks separate, require scoped test rights, call registered simulators only, and refuse unsupported/missing test mode. Never drop the marker or fall back to a real intervention/notification. Observation-required bindings must reject manual facts for real admission and enforce source-bound signed evidence and freshness.

- Optional test alert delivery must use an engine-owned approved test receiver, preserve the test context and require its matching acknowledgement. Keep destination changes explicit, never follow redirects or retry uncertain delivery, and never claim receiver acceptance proves downstream delivery.

## Backward compatibility

User decision — 7 October 2026: backward compatibility is not required for
Atraxis or Atropos. API, configuration, rule/workflow and storage formats may
change without legacy aliases, compatibility layers or automatic migrations.
Update the current client, service, examples and tests together. Document the
currently supported format and reject unsupported input explicitly. This policy
does not extend to other projects or authorize deleting stored data.

- Browser activation must be a separate review and explicit single-use confirmation. Pin the exact revision, test report and active generation; let Atropos enforce current scope rights, latest evidence and its audited atomic transition. Never dispatch an intervention from activation or retry an uncertain result.

- Browser rollback and deactivation require separate actor/operation-bound confirmations and exact active generations. Atropos alone validates prior activation, evidence and permissions. Audit browsing is read-only and must preserve engine-filtered window semantics; never infer an empty filtered window is the end or imply deactivation cancels running actions.

- Keep real web/engine acceptance in `engine_tests` explicit: two separately installed service environments, disposable test-owned Redis, real client/API/ZEN, no silent skips or ambient destinations. Synthetic browser CI alone must not be described as integrated engine acceptance; local HTTP/AOF restart evidence does not establish remote TLS, backup/restore or live Auton acceptance.

- 1.0.0 scope (8 October): tenant → organization → groups/subgroups → memberships,
  explicit bounded inheritance/delegation, no implicit cross-organization access.
  Rule archive/unarchive/delete require separate rights; preserve audit and linked
  intervention evidence. Never auto-activate on unarchive. Backup pauses execution
  while bounded persistent admission remains available; revalidate queued work at
  execution. Generic queue/storage contracts; Redis first. Hot backup targets 2.0.0.

- Inventory read-grant administration requires explicit bounded inventory authority,
  independent of account delegations and engine permissions. Keep catalog/authority
  edits local until separately designed. Confirmed writes lock account directory
  before inventory profile, recheck both revisions and authority, and replace grants
  plus audit atomically. Never retry an uncertain write or silently trim history.

- Local inventory grant administration derives its actor from an explicit OS UID
  mapping, never environment identity or an actor argument. Keep web usernames
  separate. Explicit CLI organization reads must reject absent/mismatched response
  contexts; never fall back to global inventory.

- Inventory search must run on the full authorized projection before counts and
  pagination, recheck live rights before releasing results, and never turn a filter
  into a read grant. Keep collection readiness separate from search results.
  Web/CLI/Textual use the same server query; no loaded-page filtering fallback.

- Account search uses the current delegated administration projection, never the
  global user directory. Filter/deduplicate before counting/paging and recheck
  identity plus directory revision before returning. No cached results on denial.

- SQL account adapters must store queryable entities and relationships in relational
  tables; never wrap the entire directory in a singleton payload BLOB. Use AnySQL
  for connections, disable automatic transaction replay, enforce lengths/signs,
  foreign keys and uniqueness in SQL, and test the actual search query plans.
  Fixed-width hex keys use CHAR(n) plus enforced length/alphabet constraints.
  SQLite auto-increment keys retain exact INTEGER PRIMARY KEY syntax with a
  nonnegative/positive CHECK; spelling UNSIGNED alone is not enforcement.

- Prototype formats may evolve. Do not add migration tooling implicitly. Reject
  unsupported databases without deleting or rewriting their contents; preserve
  existing deployments and stored data.

## Development, qualification and release

- Follow [the release process](docs/release-process.md). Merging, building a
  candidate, operational qualification and stable publication are separate steps.
- Merge authorized development PRs under the "Merging authorized work"
  policy below. Do not require operational recovery, endurance or live-source runs
  for a merge, and never treat a merge as authorization to publish or deploy.
- Release candidates use `X.Y.ZrcN` and are published as GitHub prereleases from
  the exact tested CI archives, never rebuilt. Publishing that prerelease requires
  applicable explicit owner authorization; an automatic merge alone does not grant
  it. Candidates are not uploaded to PyPI or Docker Hub.
- Bind every qualification record (G1 live sources, G2 cold recovery on a distinct
  host, G3 full or targeted qualification) to the candidate wheel SHA-256. Never fabricate, hand-edit or
  reuse evidence produced for a different wheel payload.
- G3 uses the risk-based profiles in the release process (owner decision,
  5 December 2026). Only verified installer/metadata-only changes against a
  published full-endurance stable baseline may use targeted qualification.
  Service/dependency/image changes and unknown scope require two hours. Keep
  fresh wheel-bound evidence, stable-side scope verification and G1/G2 unchanged;
  never present a targeted campaign as a measured endurance run.
- Stable publication keeps every existing protection: all required PR workflows on
  the reviewed head, tested tree identity, exact package archives, reviewed gate
  manifest and a final wheel payload-equivalent to the qualified candidate. Never
  overwrite tags, releases or registry versions.
- Do not hard-code the release version in CI checks; read it from `pyproject.toml`.
- Live-system qualification runs through closed commands of `decryptus/deploy`;
  system maintenance belongs to `decryptus/si`. Do not add server administration
  to website repositories or give this repository server credentials.

- infra-console ne sert que lorsque l'administrateur doit intervenir lui-même dans la
  console (décision du 2 décembre 2026) : saisir un secret sans écho, répondre à une invite
  (phrase de passe, confirmation) ou valider une opération importante (sécurité, système,
  action de production irréversible). Dans ces cas seulement, livrer un lot fusionné dans
  decryptus/si (`batches/AAAA-MM-JJ-sujet.yaml`, voir docs/CONSOLE.md) qui appelle des
  scripts relus ; jamais de commandes à copier-coller.
- Tout le reste (mise à jour de code, déploiement, relance d'un service, lecture d'état),
  l'assistant le fait lui-même avec les workflows qu'il peut lancer (`gh workflow run`, entrée
  `author` à son nom) : il fusionne, déploie, vérifie et rend compte, sans demander de fusion
  ni de lot à l'administrateur. Si un composant n'a pas encore de workflow, proposer une seule
  fois le lot qui en crée un, pour ne plus dépendre de la console.
- Un secret n'apparaît jamais dans le chat, un lot, Git ou les logs.

## Complete delivery and release synchronization

- Treat every delivery as a consistency check across the roadmap, PyPI packages,
  Docker Hub images and registry descriptions, repository/user/contributor
  documentation, demos, and existing product websites. Update every affected
  surface; a merged PR alone does not establish a completed delivery.
- Reconcile roadmap items with actual implementation and verified delivery.
  Distinguish planned, implemented, validated and published/deployed work; keep
  remaining limits and next steps explicit. Do not leave completed releases
  listed as pending or mark unverified work complete.
- For a release, publish the validated packages and images through the existing
  release gates, verify their versions/artifacts in the registries, and align
  installation commands, Compose examples, release notes and supported versions.
  Never overwrite an immutable published version to update its contents.
- Update affected documentation in every maintained language, including README,
  guides, examples, screenshots and diagrams. Keep user and contributor material
  separate and regenerate derived assets from the accepted source.
- Update existing demos and websites when affected, including source/image pins,
  visible versions, shared captures and release metadata. Validate the deployed
  result, links and relevant desktop/mobile flows; preserve private/public
  boundaries, credentials, data and the existing approval scope.
- Inspect applicability on every change. A documentation-only change does not
  require an artificial package/image release; a project without a registry,
  demo or website does not require inventing one. Record why a surface is
  unchanged, not applicable, blocked or explicitly deferred.
- Complete the authorized delivery work before reporting success. In the final
  handoff, distinguish merged code from registry publication and deployment,
  report checks performed, and list any required surface still not updated with
  its concrete blocker. Never imply that a planned publication already happened.

## Website synchronization (atraxis.io)

- The public website for Atraxis is atraxis.io, built from the private repository `decryptus/atraxis-site` (pages index.html, fr.html, demo.html, certlord.html, certlord-fr.html and privacy.html) and published with GitHub Pages by its `pages.yml` workflow.
- Versions shown on the site are never written by hand: current versions are marked with `data-version` / `data-version-href` and filled by `shared/render_atraxis.py` from `decryptus/auton-site`, which resolves the latest PyPI release and requires the matching Git tag and Docker Hub image. Its CI fails when a displayed version differs from PyPI.
- After every release published to PyPI and Docker Hub, regenerate atraxis-site with that renderer, review the bilingual prose that describes the release, and deploy it in the same delivery. A release is not complete while atraxis.io shows an older version.

## Coding style and validation

- Keep fixed routes, schemas, enum choices, limits and patterns in named constants. In Python use `UPPER_CASE` for module constants and `_UPPER_CASE` for private ones.
- Centralize each identifier grammar, compile fixed regexes once and validate the entire identifier. Preserve existing selector semantics.
- Write technical error messages in English and expose stable machine-readable error codes. Keep localized user-facing text in the presentation layer.

## Shared component placement

- Before adding a dependency, implementing a local component or preparing a release, inspect the current capabilities of DWho, HTTPdis and Sonicprobe and reuse applicable functionality.
- For a new generic capability, assess whether it belongs in one of these shared libraries and record the placement decision in the contribution. Keep product-specific business rules in this repository.
- When a shared-library change is needed, validate it in its own repository against its contracts, supported versions and existing consumers. Then update this project's dependency and verify the integration before delivery. Follow each repository's release procedures and existing authorization scope.

## Test discovery and execution

- Verify the actual runner and every discovery root before adding or changing
  tests. A green command does not prove that all test declarations were loaded.
  Do not put standalone pytest functions into a suite run only by unittest.
- Check that every test declaration is actually collected by the declared runner,
  with the same interpreter/environment as the tests, before relying on a green
  run.
- Reject empty suites, import/collection errors, duplicate definitions and
  declarations omitted by the runner. Keep test helpers out of the `test*`
  namespace. Explain intentional skips and separate integration prerequisites;
  never hide failures with `continue-on-error` or `|| true`.
- Run the normal test command after the collection check. Report
  collected/executed/skipped counts and investigate unexpected changes;
  collection alone is not a passing test run.
- Check test paths, naming patterns, selection filters and CI commands together.
  A new test directory or non-Python test harness needs an explicit CI entry.
- Preserve supported interpreter matrices. Changing runners requires an explicit
  decision and collection parity.

## Deliverable and deployment contents

- Every deliverable and deployment ships only what the product needs to install,
  run and meet its legal obligations. This covers source tarballs and sdists,
  wheels, Docker images, Debian packages, GitHub release assets, browser
  extensions, mobile packages (APK/AAB/IPA), Claude skills and plugins, ChatGPT
  apps and instructions, and published websites.
- Never ship repository or maintainer material: `AGENTS.md`, `CLAUDE.md` and
  other agent instructions, roadmaps, contribution guides, reviews and acceptance
  records, CI configuration (`.github/`), tests and fixtures, development
  scripts, Dockerfiles and build tooling, editor/VCS files, local configuration,
  secrets or credentials.
- Keep what is required: runtime code and assets, the default configuration and
  examples the product loads or documents for installation, `LICENSE` and
  required notices, and the README or metadata a registry needs to describe the
  package. Ship user documentation only in deliverables meant to carry it.
- Select contents with explicit allow-lists: a `.dockerignore` starting with `*`,
  a `MANIFEST.in` without broad `graft`, explicit package data, a dedicated build
  directory for sites and plugins, and `export-ignore` in `.gitattributes` for
  GitHub source archives. Never publish a repository root or `COPY . .` into a
  final image.
- Before each release or deployment, list the actual artifact contents (sdist and
  wheel listings, image filesystem, archive listing, deployed URLs) and remove
  any non-essential file before publishing. Report this check in the handoff.

## Configuration file format

- Prefer YAML (`.yaml` / `.yml`) over JSON for project configuration files: it is
  easier to read, supports comments and produces clearer diffs.
- JSON remains acceptable when a tool or ecosystem requires it or does not support
  YAML (for example `package.json`, `tsconfig.json`, `composer.json`). Converting
  existing JSON files is not required.
- When a tool accepts both formats, use YAML for new configuration.
- In YAML, quote ambiguous scalars (`"yes"`, `"no"`, `"on"`, `"off"`, versions such
  as `"1.10"`) to avoid implicit type conversion.

## Brand assets placement

- Keep brand assets under `assets/brand/`: `svg/` for vector sources, `png/`
  for raster exports, `favicon/` for favicons and app icons, and `social/` for
  the GitHub social preview and Open Graph images.
- Name new files without the project prefix and, for raster exports, with the
  pixel width: `logo-horizontal.svg`, `logo-horizontal-1024.png`,
  `logo-horizontal-dark-1024.png`.
- Keep the GitHub social preview at
  `assets/brand/social/social-preview-1280x640.png` (1280×640, under 1 MB),
  derived from the existing logo. Do not redesign the brand.
- Do not move or rename an existing asset without updating every reference
  (README, HTML, packaging, build scripts) in the same change.

## Commit authorship

Write every commit as `decryptus <decryptus@users.noreply.github.com>`, as both author and committer (run `git config user.name decryptus` and `git config user.email decryptus@users.noreply.github.com` before committing, including when rebasing). Do not add `Co-Authored-By` lines, session links or any mention of an assistant or tool in commit messages. Do not rewrite history already published on the default branch to fix older commits.

## Mobile and mobile web interfaces (where applicable)

- On native mobile apps and mobile web layouts, prefer compact icon buttons over
  text buttons. Use familiar, consistent icons; retain visible text when an icon
  alone would make the action ambiguous.
- Prefer a hamburger menu for navigation instead of a permanently visible row
  of text menu items. Keep clear labels inside the expanded menu.
- Prefer a small, consistent icon before the text of each hamburger-menu item;
  keep the text label visible and avoid redundant screen-reader announcements
  from decorative icons.
- Give icon buttons and the menu toggle localized accessible names
  (`aria-label` on the web or the platform equivalent). Expose the menu's
  expanded/collapsed state and preserve keyboard and screen-reader navigation.
- Preserve adequate touch targets, contrast and visible focus. Check the
  resulting buttons and menu at phone widths and with enlarged text.

## Merging authorized work

- Owner decision, November 30, 2026: for work the user requested or already
  authorized, review the final diff and merge once the required CI checks pass,
  without asking the user to say "merge" again. The agent performs the code review;
  a separate owner review is not required by these instructions.
- Verify checks against the current PR head. If a change legitimately has no CI
  checks, perform the relevant validation and merge without inventing a CI gate.
  Missing expected checks, pending or failed checks are not a passing result.
- Respect GitHub branch protections, required external reviews, merge queues and
  the repository's merge strategy. Never bypass them, dismiss a blocking review
  or disable checks to obtain a merge.
- Fix routine failures within the authorized scope and rerun affected checks.
  Ask for a decision only for an unresolved blocker, a scope change or a material
  risk that is not already covered by the user's authorization. Respect an
  explicit request to pause or to obtain approval before merging.
- After merging, report the PR/commit and validation result in the conversation;
  do not send an extra approval request for the completed merge.
- This permission covers merging only. Releases (including candidates), store
  submissions, deployments and infrastructure-batch execution remain subject to
  their existing authorization and qualification requirements. Reuse applicable
  authorization already given; do not request it again. An automatic merge is
  not a new authorization for these operations. Before merging, account for
  automatic publication/deployment triggers and obtain any missing authorization.

## English source language and translation gates (where applicable)

- English is the authoritative source language for interface messages, keys,
  message structure and interpolation parameters. Define new messages in the
  English catalog first. French and every other supported language override that
  base; English must never derive its keys or types from a translated catalog.
- Reuse the project's internationalization library. Keep translations in locale
  resources, including errors, progress messages, plurals and accessible names.
  Select the user's language independently of the source language. Preserve
  existing localized URLs, user preferences and untranslated operational data.
- English is the runtime fallback when a translation cannot be loaded. Validate
  the raw locale resources before fallback or merging, so this safety mechanism
  cannot hide missing translations in tests.
- In every existing CI for a localized interface, run a blocking translation
  check against the English source and every supported locale. Reject missing
  or unknown keys, empty/whitespace-only values, invalid message structures,
  missing required plural forms and mismatched interpolation parameters.
  Check referenced interface keys against the source catalog as well.
- Test the actual English fallback and locale override behavior. Prove the gate
  fails by removing a translation in a disposable test fixture. Warnings alone,
  ignored exit codes and checks that silently skip a supported locale are not
  sufficient. Keep the gate in the normal pull-request CI path.
- When adding a locale, register it with the runtime and the same completeness
  checks. Shared brand names and identical legitimate translations are allowed;
  copying English into a missing translation merely to pass CI is not a fix.
- Projects without localized interfaces do not need artificial catalogs or CI
  jobs. Apply this policy when such an interface is introduced.

## Complete version updates in every pull request

- A dependency, base-image or release-version PR must update every coupled source
  declaration, lock, checksum, expected environment and maintained example in the
  same PR. This applies to automated dependency PRs too; bots do not complete the
  maintainer review. Inspect the final diff against these instructions before merge.
- Derive digests and archive checksums from the exact upstream artifacts. Keep
  intentionally independent or previously qualified component pins unchanged and
  explain that boundary in the PR. Never rewrite historical release evidence.
- Run the source-coherence checks before the expensive build and keep them blocking
  in PR CI. An incomplete update must be completed and retested, not merged with
  a promise to synchronize its files later.
