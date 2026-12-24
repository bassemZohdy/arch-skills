# Review catalog (proposal)

**Status:** Proposal, not an approved standard. No skill consumes this catalog or the [evaluation profiles](#evaluation-profiles) yet. The example content is illustrative placeholder data with no real legal applicability or approval. The [core catalog](catalogs/core.catalog.json) is a small curated starting set: it is not exhaustive and not normative.

## Purpose

A versioned, reusable JSON Schema for architecture knowledge that creation, change, review and automated checks could share, as described in [ADR-0001](../docs/adr/0001-reusable-architecture-knowledge.md) and [the review model](../docs/architecture-review-model.md).

## Boundary with the DAP rubric

- `framework/` holds the Deterministic Architecture Process (DAP) contracts: process-completeness rubric 1.0.0 and project schema 2.0.0. They are unchanged by this folder.
- This catalog holds organization-neutral knowledge: reference sources, criteria, evidence-testable rules and decision areas with options. It does not score processes.
- The catalog never says how strictly a rule applies. [Evaluation profiles](#evaluation-profiles) do that in separate documents. Quality gates, rule evaluation, result envelopes and skill wiring do not exist yet.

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
- `taxonomy.md`: definitions of the schema's enumerated values. A test fails when the schema and this page disagree.
- `examples/illustrative.catalog.json`: a small illustrative catalog. Topology, interaction model and data ownership are separate decision areas, so event-driven communication does not compete with microservices.
- `catalogs/core.catalog.json`: the curated starting set, status `proposed`.
- `evaluation-profile.schema.json`, `evaluation-exceptions.schema.json`, `evaluation-request.schema.json`, `evaluation-snapshot.schema.json`: the contracts of the profile resolver, version 1.0.0.
- `examples/organization.profile.json` and `examples/payments.*.json`: illustrative resolver inputs and the exact snapshot they produce.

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
6. Refresh the payments example, which pins this catalog by version and hash (see [below](#refreshing-the-example)). A test fails until you do.

## Evaluation profiles

`scripts/review_profile.py` answers one question for one review: which rules and expected options are in force, and how strictly. It combines an organization profile, an optional scoped profile, exceptions and facts about the submission into one frozen snapshot. The [design](../docs/evaluation-profile-resolver-design.md) explains every rule. It does not evaluate rules or gates.

```sh
python scripts/review_profile.py resolve \
  --organization review-catalog/examples/organization.profile.json \
  --scoped review-catalog/examples/payments.profile.json \
  --exceptions review-catalog/examples/payments.exceptions.json \
  --request review-catalog/examples/payments.request.json \
  --catalog review-catalog/catalogs/core.catalog.json \
  --output payments.snapshot.json
python scripts/review_profile.py verify payments.snapshot.json
```

- `--scoped` and `--exceptions` are optional. Repeat `--catalog` for each catalog the organization pins.
- Exit code 0 means done, 1 means refused or unreadable, 2 means wrong usage. A refusal lists its reasons and writes no file, and an existing file is never overwritten.
- `hash FILE` prints the content hash for pinning a catalog. `hash --approval FILE` prints the hash that a profile's `approval` block must carry.
- `verify` detects a changed snapshot. It is a tamper check, not a signature: someone who edits a snapshot can also recompute its id. Keep the `snapshot_id` somewhere they cannot change.
- Real profiles, exceptions and requests belong in the consuming application. This folder holds only illustrative ones, and a test refuses the status `approved` here.

Tests: `python -m unittest discover -s tests -p "test_review_profile.py"`.

### Refreshing the example

After a change to the core catalog:

1. Put the new version, and the output of `hash` on the catalog, in `examples/organization.profile.json`.
2. If `RULE-022` changed, resolve once without `--exceptions`, copy that rule's `target_hash` from the result into `examples/payments.exceptions.json`, and reread the exception. In real use, a changed rule means the exception needs a new approval.
   If a condition of `RULE-012` or `RULE-022` changed, copy its new text into `examples/payments.request.json`.
3. Delete `examples/payments.snapshot.json` and run the `resolve` command above with that file as `--output`.

## Why it lives outside `framework/`

`scripts/build_packages.py` bundles `framework/` into the packaged plugins, and the Claude plugin directory refuses text changes to the live plugin. Moving this catalog into `framework/` would change that packaged text, so it stays here until a skill consumes it. That move would need a plugin rebuild and a directory-listing decision.
