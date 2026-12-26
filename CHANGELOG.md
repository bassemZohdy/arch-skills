# Changelog

Notable changes to this repository. Versions are the `version` of the generated plugin manifests. Entries before this file existed (added 2026-12-18) were written from the commit history.

## [Unreleased]

## [0.5.3] - 2026-12-27

### Changed
- `requirements.txt`, here and in the three entry points of the plugin, asks for PyYAML 6.0.5 or later. 6.0.5 repairs merge keys that 6.0.4 broke and limits how it reads base-60 numbers (CVE-2026-142207). It replaces the Dependabot update, which could not rebuild the plugin's copies.
- The diagram renderer, which only checks this repository's diagrams, uses Mermaid CLI 12.2.0.

## [0.5.2] - 2026-12-26

### Changed
- The description of `arch-review` also names plain questions about a design: where it will break or stop scaling, what its weak points are, whether it is safe to build, and what to fix first. In a [trial](docs/audits/2026-12-26-arch-review-description-trial.md), such requests reached the skill in 19 of 42 runs, up from 8. The directory edition keeps the earlier description, so its text is unchanged.

## [0.5.1] - 2026-12-26

### Added
- `tests/test-default-activation.yaml` has eight more scenarios: six requests in a user's own words and two that need no entry point. The first three use the words of the skill descriptions, so they could not show that single tasks often reach no skill. `docs/audits/2026-12-26-skill-choice-program-trial.md` records a first live run.

### Changed
- The description of `arch-orchestrator` names the single tasks that it routes to a specialist: recover an architecture from code or deployment files, write documentation or decision records, draw diagrams, and draft governance rules. In a [trial](docs/audits/2026-12-26-skill-choice-program-trial.md) with the default set, plain requests reached the right skill in 24 of 36 runs, up from 10. The directory edition keeps the earlier description, so its text is unchanged.

## [0.5.0] - 2026-12-25

### Added
- `scripts/review_profile.py show` prints a snapshot in short form: the rules and decision areas in force, how strict they are, the applicability answers, the expected evidence and options, and the exceptions with their end dates. `review-catalog/workflow.md` uses it wherever an author or a reviewer reads the rules.

## [0.4.2] - 2026-12-25

### Changed
- `scripts/review_design.py evaluate` prints the id and the end date of each accepted exception.
- `review-catalog/workflow.md` says that decision areas need `affected` too, that a real request is `active` even while the profile is not approved, and that converted line endings change the hash of a submission.
- `arch-orchestrator` says at the start of its numbered workflow, not before it, when an update follows the workflow page instead.

## [0.4.1] - 2026-12-25

### Changed
- `review-catalog/workflow.md` settles the points that the trial of 0.4.0 left unclear: which earlier applicability answers an update keeps while nobody can be asked, what to do about a requirement or a decision that is not confirmed yet, which clock the times follow, what freezing a folder means, and how to finish a review whose date is old. A short example shows an update with a proposed decision record.
- `arch-review` says where the workflow page is in an installed package.

## [0.4.0] - 2026-12-25

### Added
- Plugin 0.4.0 bundles the review tools below: the scripts, schemas, core catalog, check plan and workflow page. `arch-review`, `arch-orchestrator`, `arch-fitness` and `arch-governance` use them when an organization provides an evaluation profile. The script-free directory edition leaves out the tools and these passages, and its text is unchanged.
- Proposed `review-catalog/` schema 1.0.0 for reusable architecture knowledge (reference sources, criteria, rules, decision areas with neutral options), an illustrative example, and `scripts/review_catalog.py` to validate it. Not an approved standard.
- Review catalog schema 1.1.0 (backward compatible): optional `relationships` between sources (`remedied_by`, `related_to`), with integrity checks for endpoints and direction, a rejection of placeholder locators outside illustrative catalogs, and a dimension-coverage line on `validate`.
- `review-catalog/catalogs/core.catalog.json`, a small curated, partial and non-normative starting set (37 sources, 14 criteria, 42 rules, 5 decision areas, 5 relationships; version 0.2.0), and `review-catalog/taxonomy.md` defining the schema's classifications, authorities and dimensions. Every one of the 14 review dimensions now has a criterion and a rule, and a test keeps it so; 21 of the 42 rules cite only the repository's own notes, and no domain owner has reviewed the rule wording. Tests check provenance offline against the skills' cited URLs and repository notes.
- `scripts/review_profile.py`, the evaluation profile resolver, with four schemas (profile, exceptions, request, snapshot; version 1.0.0) and an illustrative payments example in `review-catalog/`. It combines an organization profile, an optional scoped profile, exceptions and applicability facts into one frozen snapshot, and refuses when a scope would weaken an organization's mandatory selection. It does not evaluate rules or gates. See `docs/evaluation-profile-resolver-design.md`.
- `scripts/review_design.py`, the design-review executor, with three schemas (assessment, dispositions, report; version 1.0.0) and the payments example continued to a report. An assessor records a result with evidence for each rule; the executor checks that the evidence exists in the submitted files, applies exceptions and decisions by people, and computes a `pass`, `fail` or `needs_review` gate. It judges no rule itself. It names each rule that an answer switches off although the evidence of that answer is not in the submission. See `docs/design-review-executor-design.md`.
- Evaluation profile schema 1.1.0 (backward compatible) and snapshot schema 1.1.0: severity for rules and decision areas, the organization's limits on advisory failures, and the people who may confirm results.
- `tests/review-fixtures/`: two synthetic architectures, a modular monolith and a microservices system, with complete review inputs and hand-written expected outcomes.
- `review-catalog/checks/core.checks.json` with its schema: what an automated check can look at for each of the 9 automatable rules of the core catalog, and what it leaves to a person. It holds no results. `scripts/review_catalog.py validate-checks` checks it against the catalog.
- `docs/review-consumer-contract.md` and `review-catalog/evaluation-run.schema.json`: how an application calls the review tools, records each run (including `unavailable`), and which identity fields it has to set itself. Proposal; no application uses it yet.
- `review-catalog/workflow.md`: how authors, reviewers and updates use the same resolved rules, with tests that follow one fixture from its requirements through two reviews.

### Changed
- `scripts/review_catalog.py` refuses JSON files that repeat a key, contain `NaN` or `Infinity`, or are not UTF-8. Python's JSON parser silently keeps the last of two repeated keys.
- ADR-0001 and the architecture review model describe enforcement (mandatory or advisory) and human review as two settings instead of one.

### Fixed
- The DAP validator resolves evidence locators in linear time. Before, a file with about 40 KB of `<` characters or of spaces in a heading line kept it busy for more than ten seconds, and a larger one stalled it. It also reports deeply nested JSON evidence as not resolved instead of stopping with an error. Results for all other input are the same, so the evaluator version does not change. The directory edition contains no scripts and is unchanged.

## [0.3.0] - 2026-12-15

### Changed
- The Claude plugin directory edition moved from `plugins/solution-architecture-skills` to `directory/claude/solution-architecture-skills`, written by `scripts/build_plugin.py` with the listing links and the icon. `plugins/arch-skills` stays the full plugin for every other platform.
- The directory edition is instructions only: one shared specialist library and one framework copy, no duplicate `arch-review` specialist and no install lines in its README (about 430 kB). For that directory's word-based text check, its package-manager and build-tool examples are worded generically, two `arch-event` phrases are reworded and its manifest names no web address.

### Added
- `PRIVACY.md`, linked from the directory edition.

## [0.2.1] - 2026-12-12

### Changed
- The generated plugins ship no icon image.

## [0.2.0] - 2026-11-26

### Added
- `arch-reverse` and `arch-interview` specialists, and the architecture review model proposal.

## [0.1.3] - 2026-11-25

### Changed
- Diagram templates ship as `.txt` in the directory edition.

## [0.1.2] - 2026-11-24

### Added
- A script-free plugin edition for plugin directories.

### Fixed
- Plugin editions are generated from an LF checkout with stable, posix-sorted manifest entries, so builds match on Windows and Linux.

## [0.1.1] - 2026-11-24

### Added
- The generated Claude Code plugin and its marketplace entry, with a README and icon.

## [0.1.0] - 2026-11-07

### Added
- Claude Code and Codex plugin marketplace manifests.

## Before 0.1.0 (2026-09-19 to 2026-11-06)

- The deterministic architecture process baseline and the portable DAP schema-2 release, with host-neutral skills.
- The diagram-first architecture skill, conversational interviews in the orchestrator, and `arch-evaluate` calibrated with scorer-grounded scenarios.
- Automated behavioral scenarios, external link audits, DAP completeness and regression checks, and a source freshness audit.
