# Review catalog (proposal)

**Status:** Proposal, not an approved standard. The full plugin bundles the tools since version 0.4.0, and `arch-review`, `arch-orchestrator`, `arch-fitness` and `arch-governance` use them when an organization provides a profile (see [Packaging](#packaging)). The example content is illustrative placeholder data with no real legal applicability or approval. The [core catalog](catalogs/core.catalog.json) is a small curated starting set: it is not exhaustive and not normative.

## Purpose

A versioned, reusable JSON Schema for architecture knowledge that creation, change, review and automated checks could share, as described in [ADR-0001](../docs/adr/0001-reusable-architecture-knowledge.md) and [the review model](../docs/architecture-review-model.md).

## Boundary with the DAP rubric

- `framework/` holds the Deterministic Architecture Process (DAP) contracts: process-completeness rubric 1.0.0 and project schema 2.0.0. They are unchanged by this folder.
- This catalog holds organization-neutral knowledge: reference sources, criteria, evidence-testable rules and decision areas with options. It does not score processes.
- The catalog never says how strictly a rule applies. [Evaluation profiles](#evaluation-profiles) do that in separate documents, and [design reviews](#design-reviews) apply them to one submission.

## The five concepts

| Object | ID prefix | Meaning |
| --- | --- | --- |
| `sources` | `REF-` | Reference artifact with provenance, classification, authority and version. States provenance, not enforcement. |
| `criteria` | `CRIT-` | Architectural dimension to assess, linked to sources. |
| `rules` | `RULE-` | Evidence-testable predicate for one criterion, with applicability, accepted evidence and sources. |
| `decision_areas` | `AREA-` | A facet of architecture whose options are neutral. Exclusive areas need at least two options. |
| `decision_areas[].options` | `OPT-` | A neutral choice. Preferences, prohibitions and scores are not allowed on options. |

Missing evidence yields an `unknown` outcome, never a pass. Outcomes are not stored in the catalog.

A rule applies only when **all** its `applicability.conditions` are true. When the list is empty, the applicability `summary` is the single condition.

Schema 1.1.0 adds optional `relationships` between sources (`remedied_by` from an anti-pattern to the pattern that remedies it, and `related_to`). A 1.0.0 catalog stays valid and cannot carry relationships. Edge identity is the `from`, `type` and `to` triple, so relationships have no ids. See the [taxonomy](taxonomy.md) for what every classification, authority, dimension and relationship type means.

## Files

- `review-catalog.schema.json`: JSON Schema draft 2020-12, `additionalProperties: false` everywhere.
- `workflow.md`: how to create, review and update an architecture under a review profile, step by step.
- `taxonomy.md`: definitions of the schema's enumerated values. A test fails when the schema and this page disagree.
- `examples/illustrative.catalog.json`: a small illustrative catalog. Topology, interaction model and data ownership are separate decision areas, so event-driven communication does not compete with microservices.
- `catalogs/core.catalog.json`: the curated starting set, status `proposed`.
- `rule-checks.schema.json` and `checks/core.checks.json`: what an [automated check](#checks-for-automatable-rules) can look at for each automatable rule of the core catalog, status `proposed`.
- `evaluation-profile.schema.json`, `evaluation-snapshot.schema.json` (version 1.1.0), `evaluation-exceptions.schema.json`, `evaluation-request.schema.json` (version 1.0.0): the contracts of the profile resolver.
- `evaluation-assessment.schema.json`, `evaluation-dispositions.schema.json`, `evaluation-report.schema.json`: the contracts of the design-review executor, version 1.0.0.
- `evaluation-run.schema.json`: the record an application keeps for each call, version 1.0.0. See the [consumer contract](../docs/review-consumer-contract.md).
- `examples/organization.profile.json`, `examples/payments.*.json` and `examples/payments-submission/`: one illustrative review from the profiles to the report, with the exact snapshot and report it must produce.

## The core catalog

It holds 37 sources, 14 criteria, 42 rules, 5 decision areas (topology, interaction model, data ownership, deployment model, availability topology) and 5 relationships. It is built only from sources that the arch-skills skills already cite, plus the repository's own reference notes. It is a starting point to review and extend, not a complete list of architectural options, standards or obligations.

- **Every dimension has at least one criterion and one rule, but coverage is thin.** A test keeps it that way for this catalog. It says nothing about depth: each dimension has between one and five rules, and each rule paraphrases what one skill already says. `validate` still prints the coverage line on every run.
- **Half the rules rest only on repository notes.** 17 of the 37 sources are the repository's own notes (authority `project`), and 21 of the 42 rules cite nothing else. No external standard stands behind those rules. They are skill guidance in predicate form, and the rule wording needs an architecture domain owner's review before anyone relies on it.
- **No organization-specific knowledge.** It holds no external obligations, compliance controls, organization policies, scoped decisions or waivers. Those depend on one organization, so a profile in the consuming application supplies them.
- **Rules are predicates, not requirements.** Each rule paraphrases guidance that a skill already gives. Its `applicability` says when it can apply, and a profile decides whether it is mandatory or advisory and whether a person must review it. A source states provenance, not enforcement.
- **Decision areas stay neutral.** The options carry no preference, so choosing one is a profile decision. Data ownership and topology are separate areas.

### Provenance

For a catalog whose status is `proposed` or `approved`, tests check every source locator offline:

- An `https://` locator must be a URL that a skill already cites, so the existing [source audit](../scripts/source_audit.py) keeps watching it.
- Any other locator must be `urn:arch-skills:<repo path>[#heading]`, naming a file in this repository and, when given, one of its headings. These mark the repository's own notes, with authority `project`.
- `urn:example:` placeholders are rejected.
- Every source must be used by a criterion, a rule or a relationship.

`provenance.retrieved` is the date this session fetched the page and found the expected title or terms. It is not a re-audit of any claim. The two ISO pages block automated fetching, so they carry no `retrieved` date. No source carries a `license`, because none was verified.

## Checks for automatable rules

9 of the 42 rules are marked `automatable`. `checks/core.checks.json` maps each of them to one or more checks. It says what the check looks at, when it passes, which of the rule's evidence its output can supply, and what it cannot tell.

| Kind | The check looks at |
| --- | --- |
| `document` | Architecture descriptions, policies and records |
| `static_source` | Contracts, configuration and code in a repository |
| `runtime` | A running system, or the output of a run in a named environment |

- **The file is a plan.** It holds no results, so a planned check can never look like an executed one. It ships no runner. A project implements the checks with its own tools, as `arch-fitness` describes.
- **A check that ran leaves an output file.** The file names the check, the rule, the result, the tool, the revision, the environment and the time. Put it in the submission, and the assessor can cite it as evidence, for example `checks/openapi-edition.json#/result`. A check that did not run has no file, so there is nothing to cite. The [review fixtures](../tests/review-fixtures/README.md) contain three such files.
- **The assessor still records the result of the rule.** Most checks cover only part of a rule's evidence, and `limits` says what a check cannot tell.
- **The other 33 rules need a person's judgment.** The validator refuses a check for a rule that is not `automatable`.

```sh
python scripts/review_catalog.py validate-checks review-catalog/checks/core.checks.json --catalog review-catalog/catalogs/core.catalog.json
```

Each check carries the `target_hash` of its rule. When the wording of a rule changes, validation fails until someone has reread its checks and updated the hash.

## Validate

```sh
python scripts/review_catalog.py validate review-catalog/catalogs/core.catalog.json
python scripts/review_catalog.py validate review-catalog/examples/illustrative.catalog.json
```

Exit code 0 means valid; 1 means invalid or unreadable. Schema errors are listed first. Reference checks then cover duplicate ids across the catalog, rule `criterion_id` links, `source_refs` links, relationship endpoints and direction, and placeholder locators in a non-illustrative catalog. A successful run prints a second line with the dimensions the criteria cover.

Tests: `python -m unittest discover -s tests -p "test_review_catalog.py"`. They run every `*.catalog.json` under `review-catalog/`, and none may have status `approved`.

## Adding to the core catalog

1. Cite the source from the skill that relies on it first, so the source audit sees it, or use a `urn:arch-skills:` locator for a repository note.
2. Fetch the page, confirm what it says, and only then set `provenance.retrieved`.
3. Write each rule as a predicate that evidence can settle, using the skill's own claim and no stronger.
4. Keep every dimension covered: each dimension needs a criterion that at least one rule references. A test fails otherwise, which also catches a dimension added to the schema later.
5. Bump `catalog_version`, run the validator and the tests.
6. If you changed a rule that is `automatable`, or added one, update its [checks](#checks-for-automatable-rules). A test fails until you do.
7. Refresh the payments example, which pins this catalog by version and hash (see [below](#refreshing-the-example)). A test fails until you do.
8. Rebuild the plugin, which contains this catalog (see [Packaging](#packaging)).

## Evaluation profiles

`scripts/review_profile.py` answers one question for one review: which rules and expected options are in force, and how strictly. It combines an organization profile, an optional scoped profile, exceptions and facts about the submission into one frozen snapshot. The [design](../docs/evaluation-profile-resolver-design.md) explains every rule. It does not evaluate rules or gates; the [next step](#design-reviews) does.

```sh
python scripts/review_profile.py resolve \
  --organization review-catalog/examples/organization.profile.json \
  --scoped review-catalog/examples/payments.profile.json \
  --exceptions review-catalog/examples/payments.exceptions.json \
  --request review-catalog/examples/payments.request.json \
  --catalog review-catalog/catalogs/core.catalog.json \
  --output payments.snapshot.json
python scripts/review_profile.py verify payments.snapshot.json
python scripts/review_profile.py show payments.snapshot.json
```

- `--scoped` and `--exceptions` are optional. Repeat `--catalog` for each catalog the organization pins.
- Exit code 0 means done, 1 means refused or unreadable, 2 means wrong usage. A refusal lists its reasons and writes no file, and an existing file is never overwritten.
- `hash FILE` prints the content hash for pinning a catalog. `hash --approval FILE` prints the hash that a profile's `approval` block must carry.
- `show` prints a snapshot in short form, after the same check as `verify`: the version, status and hash of each input, each rule with its statement, the expected evidence, how strict it is, the applicability answers with the places they cite and its exception, each decision area with its expected option, what the scope changed, and which exceptions do not count. It leaves out criteria, sources and the hashes of the rules, and it judges nothing.
- `verify` detects a changed snapshot. It is a tamper check, not a signature: someone who edits a snapshot can also recompute its id. Keep the `snapshot_id` somewhere they cannot change.
- Real profiles, exceptions and requests belong in the consuming application. This folder holds only illustrative ones, and a test refuses the status `approved` here.
- Profile schema 1.1.0 adds `severity`, limits on advisory failures and the people who may confirm results. The [executor design](../docs/design-review-executor-design.md#profile-additions) explains them.

Tests: `python -m unittest discover -s tests -p "test_review_profile.py"`.

## Design reviews

`scripts/review_design.py` answers the next question: does this submission meet the rules in the snapshot, and can it be accepted? The rules are sentences, so the script does not judge them. An assessor (a person, or an agent using `arch-review`) records a result with evidence for each rule. The script checks that the evidence exists in the submitted files and computes the outcome of each rule and the gate. The [design](../docs/design-review-executor-design.md) explains the approved decisions behind the outcomes and the gate.

1. Get the hash of the submission folder and put it in the request as `baseline_hash`. The folder should hold only the submission, because every file counts. Then resolve the snapshot as shown above.

   ```sh
   python scripts/review_design.py baseline review-catalog/examples/payments-submission
   ```

2. Create an assessment to fill in. It has one entry for each rule and decision area that needs a result. The executor refuses it while its empty fields are not filled in.

   ```sh
   python scripts/review_design.py worksheet --snapshot payments.snapshot.json --output payments.assessment.json
   ```

3. Evaluate it. This example uses the filled-in documents of this folder.

   ```sh
   python scripts/review_design.py evaluate \
     --snapshot review-catalog/examples/payments.snapshot.json \
     --submission review-catalog/examples/payments-submission \
     --assessment review-catalog/examples/payments.assessment.json \
     --dispositions review-catalog/examples/payments.dispositions.json \
     --output payments.report.json
   ```

4. Where a rule needs human review, a person listed in the profile's `authorities.reviews` confirms or rejects the result, quoting its `assessment_hash` from the report. Evaluate again with these dispositions. The same assessment stays valid.

- The exit code follows the gate: 0 `pass`, 3 `fail`, 4 `needs_review`. A refusal is 1 and a usage error is 2. A refusal writes no file.
- `--dispositions` is optional. Take them from the application's own records, not from the assessor: the script cannot check who wrote them.
- Evidence locators have the [DAP format](../framework/records.md#artifact-layout): `file.md#Heading`, `file.json#/pointer`, a quote of at least 12 characters, or a whole file.
- `evaluate` prints the time at which approvals and exceptions count (`AS OF`), and each accepted exception with its id and end date. The script does not read the clock, so compare that date with today's. It also names each rule that an answer switches off although the evidence of that answer is not in the submission. The answer may be out of date, or its evidence lies elsewhere. This changes no outcome.
- `verify REPORT` detects a changed report. Like `verify` for snapshots, it is a tamper check and not a signature.

The example ends in `needs_review`. One rule is confirmed by a person, one fails under an accepted exception, and one stays `unknown` because nobody answered whether it applies.

Tests: `python -m unittest discover -s tests -p "test_review_design.py"`.

### Refreshing the example

After a change to the core catalog:

1. Put the new version, and the output of `hash` on the catalog, in `examples/organization.profile.json`.
2. If `RULE-022` changed, resolve once without `--exceptions`, copy that rule's `target_hash` from the result into `examples/payments.exceptions.json`, and reread the exception. In real use, a changed rule means the exception needs a new approval.
   If a condition of `RULE-012` or `RULE-022` changed, copy its new text into `examples/payments.request.json`.
3. Delete `examples/payments.snapshot.json` and run the `resolve` command above with that file as `--output`.
4. If one of the example's rules or areas changed, copy its `target_hash` from the new snapshot into `examples/payments.assessment.json` and reread that result.
5. Delete `examples/payments.report.json` and run the `evaluate` command above with that file as `--output`. If step 4 changed the entry of a rule that has a disposition, copy its new `assessment_hash` from the report into `examples/payments.dispositions.json`, delete the report and run the command again.

After a change to a file in `examples/payments-submission/`, start by putting the output of `baseline` in `examples/payments.request.json` and `examples/payments.assessment.json`, then continue with step 3. Every `assessment_hash` changes too, so update all dispositions as in step 5.

## Packaging

`scripts/build_packages.py` copies the review scripts, the schemas, the core catalog, the check plan and `workflow.md` into each package whose text names them. This page, the taxonomy and the examples are not copied.

This folder stays outside `framework/`, because the script-free edition for the Claude plugin directory bundles `framework/`, and the text of that live listing must not change. The generator removes the tools and every skill passage between `<!-- needs-scripts:start -->` and `<!-- needs-scripts:end -->` from that edition.

After a change to a packaged file, raise `PLUGIN_VERSION` and run `python scripts/build_plugin.py`.
