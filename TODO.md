# Follow-up work

Only unfinished work is listed here. Current implementation status, available commands
and repository capabilities are documented in [docs/project-status.md](docs/project-status.md).

## Architecture evaluation platform reuse (proposed)

The reusable knowledge belongs in this repository; the future web application
owns tenants, users, uploaded architectures, profile administration, runtime
persistence and reports. The design is captured in
[ADR-0001](docs/adr/0001-reusable-architecture-knowledge.md) and
[architecture review model](docs/architecture-review-model.md).
Open tasks are not implemented, and nothing here is approved governance policy.

- [x] **Catalog schema and migration:** done 2026-12-23. The standalone, versioned
  [review catalog schema](review-catalog/README.md) (sources, criteria, rules, decision
  areas with neutral options), an illustrative example and `scripts/review_catalog.py`
  validate it. It stays outside `framework/`, so the directory listing is unchanged; the DAP `criteria-catalog.json` (rubric 1.0.0) is
  untouched and no migration was needed. Profiles, gates and
  result contracts remain the later tasks below.
- [x] **Reusable architecture knowledge:** done 2026-12-23. The proposed
  [core catalog](review-catalog/catalogs/core.catalog.json) (initially 24 sources, 8 criteria, 17 rules,
  5 exclusive decision areas, 5 pattern/anti-pattern relationships) and the
  [taxonomy](review-catalog/taxonomy.md) of classifications, authorities and dimensions.
  Schema 1.1.0 adds source relationships. Provenance is checked offline: every `https`
  source is already cited by a skill (so the source audit watches it) and every other one is a
  repository `urn:arch-skills:` note. It is partial by design: it holds no organization-specific
  obligations, policies or decisions. It stays outside
  `framework/` and is not an approved standard.
- [x] **Extend the core catalog:** done 2026-12-23, version 0.2.0. Criteria and rules for the six
  dimensions that had none (`consistency`, `resilience`, `performance_scalability`,
  `technology_suitability`, `cost`, `risks`) bring the core catalog to 37 sources, 14 criteria
  and 42 rules, with every dimension covered (a test keeps it so). Each new rule was checked
  against the wording of the file its sources point to. 21 of the 25 new rules cite only the
  repository's own notes, so no external standard stands behind them.
- [ ] **Review the core catalog's rule wording:** have an architecture domain owner review all 42
  rules (applicability, evidence and wording, and especially the 21 that rest only on repository
  notes) before any catalog is proposed as an organization standard. Nobody has reviewed them. The
  [trial](docs/audits/2026-12-25-review-tools-trial.md#findings-and-changes) names four wordings to start with:
  RULE-012, RULE-018, RULE-022 and RULE-029.
- [x] **Profile resolver:** done 2026-12-24, following the approved
  [design](docs/evaluation-profile-resolver-design.md). `scripts/review_profile.py` combines an
  organization profile, an optional scoped profile, exceptions and applicability facts into a
  verifiable snapshot, or refuses. Tests run every combination of organization and scoped settings:
  none loses or weakens a mandatory selection. It evaluates no rules and computes no gates.
- [x] **Design-review executor:** built 2026-12-24
  ([design](docs/design-review-executor-design.md)). `scripts/review_design.py` takes the resolver's
  snapshot, the submitted files, an assessor's result per rule and decisions by people. It checks that
  the evidence exists and reports each rule's outcome and a `pass`, `fail` or `needs_review` gate,
  separately from DAP readiness. It judges no rule itself.
- [x] **Approve the executor's decisions:** done 2026-12-25. The repository owner approved all seven
  [decisions](docs/design-review-executor-design.md#approved-decisions) as they were proposed.
- [x] **Create and update reuse:** done 2026-12-25. One [workflow page](review-catalog/workflow.md) serves authors,
  reviewers and updates. Tests follow the order desk fixture from its requirements through a first review
  and a change to a second one: catalog, profiles and rule wording have the same hashes throughout, the
  accepted decision record is superseded and not rewritten, the links find the affected rules, and no rule
  is copied into a skill.
- [x] **Fitness function mapping:** done 2026-12-25.
  [12 checks](review-catalog/README.md#checks-for-automatable-rules) cover the 9 automatable rules of the core
  catalog, each marked as a document, static source or runtime check. The file is a plan without results:
  only the output file of a check that ran can be cited as evidence. The other 33 rules stay with a person.
- [x] **Consumer API contracts:** done 2026-12-25 as a proposal. The
  [consumer contract](docs/review-consumer-contract.md) specifies how an application calls the tools, one
  record per run with the status `requested`, `completed`, `refused` or `unavailable`, and which identity
  fields the application has to set itself. No application uses it yet.
- [x] **Test fixtures:** done 2026-12-25. [Two synthetic architectures](tests/review-fixtures/README.md), a
  modular monolith and a microservices system, with a shared organization profile, their own scopes,
  conditional applicability, conflicts, an exception, missing evidence and a rejected result. The
  expected outcomes are written by hand, and each topology passes under its own profile and fails under
  the other one's.
- [x] **Packaging and validation:** done 2026-12-25 in plugin 0.4.0. The full plugin bundles the review tools, and
  `arch-review`, `arch-orchestrator`, `arch-fitness` and `arch-governance` point to them. The committed script-free edition for
  the plugin directory did not change by a byte. Results of the offline suite and of a trial with real agents are in
  [the trial record](docs/audits/2026-12-25-review-tools-trial.md).
- [x] **Second pass on the workflow page:** done 2026-12-25 in plugin 0.4.1. The page settles what the last round of the
  trial still found unclear and has a short example of an update with a proposed decision record. One more review and one
  more update are in [their own record](docs/audits/2026-12-25-review-workflow-second-pass.md), with six small points
  that were left. Plugin 0.4.2 settles five of them, and 0.5.0 adds a command that prints a snapshot in short form.
- [ ] **Live verification:** test skills with independent real host sessions,
  record evidence and quality baselines, and separate results from synthetic tests. A first
  [trial](docs/audits/2026-12-25-review-tools-trial.md) of the review tools and a
  [short repeat](docs/audits/2026-12-25-review-workflow-second-pass.md) exist, both from before plugin 0.4.2. They are
  observations, not a quality baseline.

## New specialist adoption evidence

- [ ] Validate `arch-reverse` on multiple real language/codebase types with
  reviewed evidence traceability, missed boundaries and false-positive analysis.
  A first [trial](docs/audits/2026-12-25-arch-reverse-trial.md) covers one Python, one JavaScript and one Java
  codebase. Still open: a service with deployment files, a review by somebody who knows the system, and the decision
  on the wording proposals of the trial.
- [ ] Validate `arch-interview` on actual solution and governance interviews;
  measure contradiction handling, source provenance and approval separation.
- [ ] Reassess host activation and routing of the new specialists, especially
  against `arch-doc`, `arch-migration`, `arch-orchestrator` and
  `arch-governance` to detect duplication or inappropriate skill activation.
  A first [trial](docs/audits/2026-12-25-skill-choice-trial.md) found no mix-up among the 36 descriptions. With the
  default set, two of three models often chose no skill for a single task, such as recovering an architecture from code.
  The requests in a user's own words that it proposed are now in `tests/test-default-activation.yaml`.
  A second [trial](docs/audits/2026-12-26-skill-choice-program-trial.md) in a real program found no wrong choice either.
  With the default set, 10 of 36 plain requests reached the right skill, and 24 of 36 with the proposed description of
  `arch-orchestrator`.
  Plugin 0.5.1 uses that description; the directory edition keeps the earlier one until its next planned update.
  Plugin 0.5.2 does the same for `arch-review`, after a [trial](docs/audits/2026-12-26-arch-review-description-trial.md):
  plain review requests reached it in 19 of 42 runs, up from 8, and never with the small model.
  Still open: the decision on the other wording proposals of the trials, and other host programs.

## Live model and host integration

- Configure the endpoint/model and run the 16-call smoke workflow; record the first
  real baseline. Synthetic adapters and mocked HTTP are not live skill-quality evidence.
- Execute the seven DAP lifecycle scenarios through an external host adapter,
  including fixture setup, artifact verification, preserved history and baseline
  immutability.
- Run the two reference-loading cases and default/expert activation manifests
  through external adapters that supply actual resource and activation evidence.
  Keep host-specific trace collection and configuration outside the repository.

## Quality calibration and release evidence

- Calibrate keyword assertions on real outputs; move priority cases to typed
  decisions, artifact checks or reviewed semantic rubrics. Start with the
  prompt-echo cases the lint above will flag.
- Compare repeated baseline/candidate runs with identical pinned model and host
  settings before introducing a live-quality release threshold. Two or three samples
  are smoke tests, not a reliability estimate.

## Consuming-project adoption

- Run the host-neutral scenarios on each intended host and record actual model,
  adapter, routing and artifact versions.
- For real schema-1 projects, plan an explicit migration with owners; capture missing
  evidence and renew affected assessments instead of transferring approvals.
- Adopt project-specific review identities, thresholds, cadence and retention. The
  configuration example deliberately contains unapproved placeholders.

## External verification

- Enable the model step of the source freshness audit: set the repository variable
  `SOURCE_AUDIT_MODEL` to a GitHub Models model ID, run the workflow manually with
  `create_issues` off, review `report.json`, then let scheduled runs file issues.
  The model path is covered by offline tests only and has not run against a live endpoint.
  Status 2026-12-23: a manual run with the model off (`create_issues` off) covered 82 claims in 62
  sources with 0 findings; only the model step is still open.
- Done 2026-12-23: five of the six blocked URLs verified by direct fetch and the dated
  "no dedicated section" notes re-verified against the source catalog; evidence in
  [the manual recheck](docs/audits/2026-12-23-manual-source-recheck.md). The private Google Doc
  stays unverifiable without access (HTTP 401).

## Diagram rendering coverage

- Done 2026-12-23: the manually triggered Mermaid renderer workflow rendered all 33 sources to SVG
  with 0 errors (run 51238052074, `diagram-render-results` artifact, kept 14 days). It needed a
  puppeteer `--no-sandbox` setting because the Ubuntu runners block Chrome's sandbox. The CLI pin now
  lives in `tools/diagram-renderer/package.json`, so Dependabot tracks it.
- Renewed 2026-12-27 after the update to Mermaid CLI 12.2.0: all 33 sources rendered with 0 errors
  (run 52010552401).
- Add equivalent pinned PlantUML and Draw.io renderer jobs only if those formats
  become required release evidence; the current static inventory covers all
  Mermaid sources.

## Publishing and distribution

Done 2026-11-07: manifests live in this repository (decision recorded in AGENTS.md); the
plugin is generated by `scripts/build_plugin.py` from the built default packages and checked
in `run-tests.sh`; Claude (`claude plugin validate`) and Codex (codex-cli 0.167.0) installs
verified; single-skill `npx skills add` verified from the built plugin folder.

- Done 2026-12-22: GitHub repository description and topics set (#12).
- Done 2026-11-25 to 2026-12-22: the script-free edition `solution-architecture-skills` is live in the
  Anthropic plugin directory (listing at claude.ai/directory/manage). The directory refuses any
  text change to a live plugin, a version bump included, so `DIRECTORY_VERSION` in
  `scripts/build_plugin.py` moves only when that edition's content really changes. (#13)
- Submit the full `arch-skills` plugin (Python helpers, `arch-evaluate`) once the organisation is
  Verified: that needs a domain the owner controls (DNS TXT record) and a human review.
  Add a square PNG icon (512 to 2048 px) before the first submission. According to `claude plugin validate`,
  the directory takes the listing icon only from that one.
- Done 2026-12-23: the GitHub-URL form of `npx skills add` works from a clean folder:
  `npx skills add https://github.com/bassemZohdy/arch-skills/tree/main/plugins/arch-skills --skill arch-review`
  found 3 skills and installed `arch-review` (217 files) into `.claude/skills`. (#11)
