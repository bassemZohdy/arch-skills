# Evaluation profile resolver: design

**Status:** Approved by the repository owner on 2026-12-24, with all six recommendations below, and
implemented the same day in `scripts/review_profile.py`. The full plugin bundles it since version 0.4.0.
[Usage](../review-catalog/README.md#evaluation-profiles). It details the
"Profile resolver" task in [TODO.md](../TODO.md) and builds on
[ADR-0001](adr/0001-reusable-architecture-knowledge.md) (proposed) and the
[review model](architecture-review-model.md) (proposal).

## What it does

The [review catalog](../review-catalog/README.md) says what can be checked. It does not say which rules
an organization wants, or how strictly. The resolver answers that for one review:

> organization profile + optional scoped profile + approved exceptions + facts about the submission
> → one frozen **snapshot** that lists every rule and expected option in force.

The guarantee it exists for: **an organization's mandatory selection never disappears silently.** It is
in the snapshot at full strength, or in the snapshot with a named exception, or the resolver refuses
to produce a snapshot.

It does not evaluate rules, read evidence, compute gates, store anything, authenticate approvers or
decide what the law requires. "Evaluation profile" is also unrelated to the `default` and `expert`
*package* profiles of `scripts/build_packages.py`.

## Approved decisions

| # | Decision | Why | Alternative not taken |
| --- | --- | --- | --- |
| 1 | An organization's `mandatory` is binding: a scoped profile can make it stricter, never weaker. | One idea instead of two. Anything that a team may relax is `advisory`. | Add a separate `binding` flag, so "mandatory unless the team opts out" becomes possible. |
| 2 | Split "manual" from strictness: `enforcement` is `mandatory` or `advisory`, and `human_review` is a separate yes/no. | A rule is often mandatory *and* needs a person. With one list of three values, moving from mandatory to manual could hide a weakening. | Keep ADR-0001's three values and define an order for them. |
| 3 | Two layers only: one organization profile and at most one scoped profile. | It is what the task asks for. | Allow a chain (organization, division, team), with a rule for who may tighten what. |
| 4 | A profile can use several catalogs, with qualified ids such as `core-architecture-knowledge/RULE-012`. | The core catalog holds no organization policy, so real obligations live in the organization's own catalog. Plain ids collide: both catalogs in this repository already have a `RULE-001`. | One catalog per profile. Each organization then copies the core catalog and maintains the copy. |
| 5 | An exception never removes a rule or turns a failure into a pass. The rule stays, marked with the exception. | The review still reports the real result and the accepted risk. | None recommended. |
| 6 | Gates and severity wait for the design-review executor task. | Nothing would read them yet. They can be added in schema 1.1.0, as catalog relationships were. | Define thresholds now, before anything can test them. |

The [design-review executor design](design-review-executor-design.md#profile-additions), approved on 2026-12-25,
takes up decision 6. It adds schema 1.1.0 of the profile and the snapshot, with severity, limits on advisory failures
and reviewers. With it, a scoped profile also cannot lower the severity of a mandatory selection, and the resolver
refuses a limit when an advisory selection has no severity. The rest of this page describes schema 1.0.0. A 1.0.0
profile stays valid.

Decisions 1 and 2 changed wording in ADR-0001 and the review model, which listed "mandatory/advisory/manual"
as one setting. `arch-governance` already treats evaluation method and enforcement as separate fields.

## Inputs

Four JSON documents besides the catalogs. They are separate because different people own them.

| Document | Owner | Holds |
| --- | --- | --- |
| Organization profile | Governance administrator | Pinned catalogs, selections, who may approve exceptions and applicability |
| Scoped profile (optional) | Owner of that scope | `scope_id` and changes for one subsystem, data set or workload |
| Exceptions (optional) | Exception authority | Time-limited permissions to deviate |
| Request | Whoever runs the review | `scope_id`, submission identity, `as_of` time, applicability facts |

The consuming application stores real instances and must take exceptions from its own register, not from
the submitter. This repository holds only the schemas, the resolver and illustrative examples.

### Profile

```json
{
  "schema_version": "1.0.0",
  "profile_id": "example-organization",
  "profile_version": "1.0.0",
  "level": "organization",
  "status": "illustrative",
  "title": "Example organization defaults",
  "owner": "Example architecture board",
  "authorities": { "exceptions": ["example-board"], "applicability": ["example-lead-architect"] },
  "catalogs": [
    { "catalog_id": "core-architecture-knowledge", "catalog_version": "0.2.0", "content_hash": "<sha256>" }
  ],
  "rules": [
    { "ref": "core-architecture-knowledge/RULE-012", "enforcement": "mandatory", "human_review": true, "waivable": false },
    { "ref": "core-architecture-knowledge/RULE-022", "enforcement": "mandatory", "human_review": false, "waivable": true },
    { "ref": "core-architecture-knowledge/RULE-009", "enforcement": "advisory", "human_review": false }
  ],
  "decision_areas": [
    { "ref": "core-architecture-knowledge/AREA-001", "expected": "OPT-002", "enforcement": "advisory", "human_review": false }
  ]
}
```

- **Status** is `illustrative`, `draft`, `approved` or `retired`. An `approved` profile carries an `approval`
  block: who, when, evidence, and the hash of the content they approved. A later edit breaks that hash.
- **`waivable`** says whether an exception may be granted. When it is missing, the answer is no, as in the DAP rules.
- **`additional_conditions`** may narrow when a rule applies. A profile cannot remove a catalog condition.
- **`expected`** is one option of an exclusive area, or `not_applicable` with a rationale. Non-exclusive areas
  are refused in version 1, because no catalog has one.
- **A scoped profile** uses `"level": "scoped"`, names its organization profile in `extends`, and has a
  `scope_id`. It may also use `"enforcement": "excluded"`. It cannot list catalogs or authorities.

`extends` names the organization profile by id, not by version. New organization obligations therefore reach
every scope at the next review, and a conflict shows up as a refusal that names the rule.

### Exception

It reuses the field names of the DAP exception record (`owner`, `reason`, `residual_risk`, `controls`,
`approved_by`, `expires_at`, `evidence`) without changing DAP schema 2.0.0. It adds `target`, `scope_id`,
`approved_at`, `target_hash` and, for a decision area, the one `permitted_option`.

`target_hash` is the hash of the rule or area that the authority looked at, copied from a snapshot. If the
wording changes later, the exception stops applying. An unrelated catalog update leaves it alone. The hash
covers the catalog's wording only, not the profile's settings for that rule or area.

### Request and applicability

Catalog conditions are sentences, so a script cannot decide them. The request supplies a determination for
each condition: `true`, `false` or `unknown`, with a rationale, evidence and who decided.

| Determinations for a rule | Result |
| --- | --- |
| Every condition is true | `applicable` |
| At least one is false, decided by someone listed in `authorities.applicability` | `not_applicable` |
| Anything else, including no answer or a `false` without authority | `undetermined` |

- Conditions are joined with *and*, as the review catalog's documentation now says.
- A rule with no conditions uses its applicability summary as the single condition. Two rules in the
  illustrative catalog need this; every core rule has a condition.
- `undetermined` rules stay in the snapshot. The later executor must not let one pass silently.

## How the two profiles combine

| Organization profile says | Scoped profile may | Scoped profile may not |
| --- | --- | --- |
| `mandatory` | Say nothing (it inherits), require human review, or make it non-waivable | Make it advisory, exclude it, drop human review, make it waivable, add conditions, or change the expected option |
| `advisory` | Change or exclude it, with a rationale | Change it without a rationale |
| Nothing | Add it as `advisory` or `mandatory` | Exclude it: there is nothing to exclude, so this is probably a wrong id |

- Silence always means "inherit". It never means "drop".
- Every change to an organization setting is recorded in the snapshot under `overrides`, with the old value,
  the new value and any rationale.
- Catalog rules and areas that neither profile selects are listed under `unselected`.

### Example

A payments team extends the profile above. The option choices are illustrative, not recommendations.

| Scoped setting | Outcome |
| --- | --- |
| `RULE-009` (AsyncAPI) excluded: "no channel crosses a team boundary" | Allowed, recorded as an override |
| `AREA-001` changed from modular monolith to microservices, with a rationale | Allowed, because the organization's choice is advisory |
| `RULE-024` (recovery objectives are exercised) added as mandatory with human review | Allowed |
| `RULE-022` (single retry owner) set to advisory | **Refused.** No snapshot is written. The team needs an exception, which this rule allows. |
| `RULE-012` (decisions are recorded) set to advisory | **Refused**, and no exception can cover it |

## Exceptions

An exception takes effect only when all of these hold: its status is approved, `approved_by` is listed in
`authorities.exceptions`, the target is waivable, the scope matches, `target_hash` matches, and `as_of` is
at or after `approved_at` and before `expires_at`.

- **In effect:** the rule keeps its enforcement and carries the exception. The later executor reports the real
  outcome plus "accepted exception".
- **Not in effect** (expired, unauthorized, changed or unknown target, not waivable): the rule stays in full force, and the
  snapshot lists the exception with the reason under `exceptions_not_applied`.
- **Two exceptions in effect for one target:** refused, because the resolver cannot choose between them.

## The snapshot

- **Self-contained.** It embeds the text of every selected rule, criterion and area and the sources they cite. A
  package contains the core catalog only, so a skill that receives a snapshot could not look up the rules of an
  organization's own catalog.
- **Traceable.** It records the id, version and content hash of every input, plus `as_of`, the scope and the
  submission identity (id, baseline revision, hash).
- **Immutable.** `snapshot_id` is the SHA-256 of its own canonical JSON. The command never overwrites a file, and
  `verify` detects any later change. A new baseline or profile needs a new snapshot.
- **Deterministic.** The resolver reads no clock and no network. The same inputs give the same bytes on any system.
- **Honest about authority.** `authority` is `approved` only when every profile is approved and no input is
  illustrative. Otherwise it is `unapproved`, and a later review cannot present it as a governance decision.
  A profile approved after `as_of` also gives `unapproved`.

Hashes cover parsed content, not file bytes, so line endings and formatting do not matter. They reuse
`canonical_json` and `content_hash` from `scripts/dap/persistence.py`.

## When it refuses

It reports every problem it found, writes nothing and exits with 1 in the cases below. Checks run in stages
(documents, references, combination, applicability, exceptions), and a stage with problems stops the later ones.

- a document breaks its schema, or repeats a JSON key (JSON parsers silently keep the last one, which could hide
  a weakened setting);
- a catalog is missing, invalid, or does not match its pinned version and hash;
- a rule, area, option or condition in a profile or request does not exist, or is selected or answered twice in
  one document (an exception for a rule that no longer exists is only listed as not applied, so that an old
  register entry cannot block every review);
- the request answers a condition of a rule that is not in force;
- a scoped profile weakens an organization's mandatory selection, excludes something the organization never selected,
  or extends a different organization profile;
- `scope_id` differs between the scoped profile and the request;
- a profile is `retired`, or is marked approved but its approval hash does not match;
- a timestamp has no timezone.

## Limits

- Names in `approved_by` and the hashes are claims and tamper checks, not identity or signatures. The consuming
  application authenticates people.
- The resolver sees only what it is given. It cannot know that the caller left out a scoped profile, passed an old
  organization profile or backdated `as_of`. The snapshot records all three, so the application can check.
- An organization can still drop its own rule in a new profile version. `unselected` and a comparison of two
  snapshots show it; version 1 has no compare command.
- It does not notice that two catalogs contain the same rule in different words.
- Snapshots built on the core catalog inherit its limits: no domain owner has reviewed its 42 rules.

## What was built

| File | Purpose |
| --- | --- |
| `review-catalog/evaluation-profile.schema.json`, `evaluation-exceptions.schema.json`, `evaluation-request.schema.json`, `evaluation-snapshot.schema.json` | The four contracts. The profile and the snapshot are now at version 1.1.0, the other two at 1.0.0 |
| `scripts/review_profile.py` | A pure `resolve()` function and a thin command line: `resolve`, `verify`, `hash`, and since plugin 0.5.0 `show`, which prints a snapshot in short form |
| `scripts/review_catalog.py` | Its shared JSON loader also refuses repeated keys |
| `review-catalog/examples/` | One illustrative set of inputs and the exact snapshot it must produce |
| `tests/test_review_profile.py` | The checks below |

It stays outside `framework/`, so the directory listing, DAP schema 2.0.0 and rubric 1.0.0 do not change.

### Checks that decide whether it works

1. **Nothing mandatory is lost.** A test runs every combination of organization and scoped settings. Each one is
   either refused or at least as strict as the organization's mandatory setting.
2. **Same inputs, same snapshot,** including after reordering keys and changing line endings.
3. **Tampering is caught** for any changed field in a snapshot.
4. **Each exception condition** is tested alone, including the exact moment of expiry. A failed condition always
   leaves the rule in full force.
5. **Applicability** never turns a missing or unauthorized answer into `not_applicable`.
6. **Every refusal** in the list above has a test, and none leaves a file behind.
7. **Two catalogs with the same plain ids** resolve without mixing them up.
8. **Boundaries hold:** no document in `review-catalog/` has status `approved`, the DAP contracts are unchanged, and the
   script-free edition contains none of the new files.
