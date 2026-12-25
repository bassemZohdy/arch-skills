# Design-review executor: design

**Status:** Approved by the repository owner on 2026-12-25, with all seven [decisions](#approved-decisions) below. It
was proposed and built in `scripts/review_design.py` on 2026-12-24, so that it could be tried first. The full plugin
bundles it since version 0.4.0, and `arch-review` uses it when a profile is provided.
[Usage](../review-catalog/README.md#design-reviews). It details the "Design-review executor" task in
[TODO.md](../TODO.md) and builds on the approved [profile resolver](evaluation-profile-resolver-design.md),
[ADR-0001](adr/0001-reusable-architecture-knowledge.md) (proposed) and the
[review model](architecture-review-model.md) (proposal).

## What it does

The resolver says which rules are in force for one review. The executor answers the next question: does this
submission meet them, and can it be accepted?

> snapshot + submitted files + an assessment of each rule + decisions by people
> → one frozen **report** with an outcome per rule and a gate result: `pass`, `fail` or `needs_review`.

**The script does not judge rules.** Rules are sentences, so an assessor (a person, or an agent using the
`arch-review` skill) reads the submission and records a result with evidence for each rule. The script does the
part that must not depend on anyone's judgment: it checks that the evidence exists in the submitted files and
that the results belong to this submission and this rule wording, and it computes the gate the same way every time.

The guarantee it exists for: **nothing passes silently.** A `pass` means that every mandatory rule is met, does
not apply by an authorized decision, or fails under an accepted exception, and that every human review the
organization asked for was done.

It computes no score, does not replace the DAP readiness report of `arch-evaluate`, observes no running system
and authenticates nobody.

## Approved decisions

| # | Decision | Why | Alternative not taken |
| --- | --- | --- | --- |
| 1 | `fail` has one meaning: a mandatory rule or option is broken and no exception covers it. Everything else that prevents a pass gives `needs_review`. | The result says what to do. `fail`: change the design or get an exception. `needs_review`: a person must settle something. | Let too many advisory failures also give `fail`. An organization that wants this can make the rule mandatory. |
| 2 | `unknown` never helps. A mandatory unknown gives `needs_review`, and an advisory unknown counts as a failure against a limit. | Otherwise, not assessing a rule would be the easiest way to pass it. | Ignore advisory unknowns. |
| 3 | Severity comes from the organization's profile, not from the assessor. It uses the scale of `arch-review`: `critical`, `high`, `medium`, `low`. | The gate counts by severity, so an assessor could otherwise talk a failure down. | Let each result carry its own severity. |
| 4 | Thresholds are limits on advisory failures, set by the organization: "at most N at this severity or worse". | A mandatory rule needs no threshold, because one failure is enough. | Percentages, weighted scores or a condition language. |
| 5 | A person can confirm a result or reject it, but not replace it. A rejected result becomes `unknown`. | A rejection can turn `fail` into `needs_review`. A `pass` always needs an assessment with evidence. | Let a reviewer overrule a failure directly. |
| 6 | A review under an unapproved profile never gives `pass`. | Someone who reads only the gate result cannot mistake a trial for an acceptance. | Give `pass` and rely on the reader to check the `authority` field. |
| 7 | Results and decisions survive a new snapshot as long as the submission and the rule's wording are the same. | Approving an exception or answering an applicability question should not force a new assessment of everything. | Tie them to one snapshot. |

## Inputs

| Document | Written by | Holds |
| --- | --- | --- |
| Snapshot | The resolver | The rules and expected options in force, exceptions, applicability |
| Submission | The submitter | A folder of files, identified by the `baseline_hash` in the request |
| Assessment | The assessor | Per rule: result, rationale, evidence. Per decision area: the option observed |
| Dispositions (optional) | People listed in `authorities.reviews` | Confirmation or rejection of single results |

### Profile additions

Profile schema 1.1.0 adds three optional settings. A 1.0.0 profile stays valid and cannot carry them.

```json
{
  "schema_version": "1.1.0",
  "authorities": { "exceptions": ["example-board"], "applicability": ["example-lead-architect"], "reviews": ["example-lead-architect"] },
  "gate": { "advisory_limits": { "high": 0, "medium": 3 } },
  "rules": [
    { "ref": "core-architecture-knowledge/RULE-009", "enforcement": "advisory", "human_review": false, "severity": "high" }
  ]
}
```

- **`severity`** can be set on every rule and decision area. A scoped profile cannot lower the severity of
  something the organization makes mandatory. For advisory selections it follows the resolver's existing rule: a
  change needs a rationale and is recorded.
- **`gate.advisory_limits`** belongs to the organization profile only. A scope that wants to be stricter can
  make a rule mandatory. When a limit is set, the resolver refuses an advisory selection without a severity,
  because the limit could not count it.
- **`authorities.reviews`** names who may confirm or reject a result. If nobody is named, a rule that needs
  human review can never be settled.

The snapshot schema moves to 1.1.0 as well. Snapshots are generated, so older ones are resolved again instead of
being supported.

### Submission and evidence

- `baseline_hash` is the content hash of the list of files in the folder, each with its path and the SHA-256 of
  its bytes. Every file counts, so the folder should hold nothing but the submission.
- Evidence uses the DAP [locator format](../framework/records.md#artifact-layout): a file, `file.md#Heading`,
  `file.json#/pointer`, or `file.md#` followed by a quote of at least 12 characters.
- A `pass` or `fail` needs at least one locator, and all of them must be found in the submitted files.

## From result to outcome

The first line that matches decides.

| Situation | Outcome |
| --- | --- |
| The snapshot says `not_applicable`, or the profile expects `not_applicable` for the area | `not_applicable` |
| Applicability is `undetermined` | `unknown`, whatever the assessment says |
| No result, or a result for an older wording of the rule | `unknown` |
| The assessor recorded `unknown` | `unknown` |
| A locator is not found in the submitted files | `unknown` |
| A reviewer rejected the result | `unknown` |
| Otherwise, for a rule | The recorded `pass` or `fail` |
| Otherwise, for a decision area | `pass` when the observed option is the expected one, else `fail` |

An assessor cannot record `not_applicable`. That answer belongs in the request, where only an authorized person
can give it. Each outcome carries the reason for it, so an `unknown` says what is missing.

An exception in effect **accepts** a `fail`: the outcome stays `fail` and is marked as accepted. For a decision
area it accepts only the one option it permits. It does not cover an `unknown`, because the review still has to
report the real result.

## The gate

Each reason below is listed in the report with the rules it concerns, even when a stronger one already decides.

| Reason | When | Effect |
| --- | --- | --- |
| `mandatory_failed` | A mandatory selection fails and no exception accepts it | `fail` |
| `mandatory_unknown` | A mandatory selection is `unknown` | `needs_review` |
| `review_not_confirmed` | A selection that needs human review has no confirmation, unless it is not applicable | `needs_review` |
| `advisory_limit_exceeded` | At the limit's severity or worse, more advisory selections than allowed are `unknown`, or `fail` without an accepted exception | `needs_review` |
| `nothing_checked` | No selection has the outcome `pass` or `fail` | `needs_review` |
| `not_approved` | The snapshot is `unapproved`, or the assessment or the dispositions are illustrative | `needs_review` |

One `fail` reason makes the gate `fail`. Otherwise any reason makes it `needs_review`, and no reason makes it
`pass`. Accepted exceptions are listed next to the result, so a pass that depends on one says so.

Without a limit, an advisory selection never affects the gate, whether it fails or is `unknown`. The report still
shows its outcome.

A failure counts at once, even while its human review is still open. Otherwise a scope could soften a `fail` by
asking for a human review.

## Decisions by people

A disposition confirms or rejects one result. It takes effect only when `reviewed_by` is listed in
`authorities.reviews` and `assessment_hash` matches. That hash, shown in the report, covers the result, its
rationale and evidence, the rule's wording and the submission. When any of them changes, the decision stops
applying, is listed under `dispositions_not_applied` with the reason, and the review is open again.

## What survives a change

| Change | Effect |
| --- | --- |
| A file of the submission | The assessment and the decisions belong to another baseline. The executor refuses the assessment. |
| The wording of a rule or area | Its result is outdated and the outcome is `unknown`. The other results stay. |
| A profile, an exception or an applicability answer | Resolve a new snapshot. Results and decisions stay valid for every rule that is still in force and applies. A decision by someone who is no longer a listed reviewer stops applying. |
| A result | A decision about the old result no longer applies. |

## The report

It has the properties of the snapshot: content-addressed (`report_id`), never overwritten, and identical for
identical inputs, because the executor reads no clock and no network. It records the id and hash of every input, and
its version where it has one. Each rule leads back to its criterion, its sources, the evidence and the design
elements it affects.

Keep the snapshot with it: the snapshot holds the full text of the sources.

## When it refuses

It lists every problem of the first stage that has one, writes nothing and exits with 1:

- a document breaks its schema, repeats a JSON key, or has a timestamp without a timezone;
- the snapshot does not verify;
- the submitted files, or the assessment, do not match the snapshot's `baseline_hash`;
- the submission is empty, holds a symbolic link or junction, or has a file that cannot be read;
- one rule or area is assessed twice, or the observed option does not belong to the area;
- a disposition id appears twice, or two dispositions are in effect for one result.

A result for a rule that is not in force is not an error. It is listed under `assessments_not_used`, so an
assessment can outlive a profile change.

The exit code of `evaluate` follows the gate, so a script cannot mistake a blocked review for success: 0 `pass`,
3 `fail`, 4 `needs_review`; 1 is a refusal and 2 a usage error.

## Limits

- It checks that evidence exists, not that it proves the claim. A wrong result with a real quote gives a wrong
  outcome. Human review is there for the rules where this matters.
- Names and hashes are claims and tamper checks, not identity. The consuming application authenticates people,
  takes dispositions from its own records, and keeps submitter, assessor and reviewer apart. The report names the
  assessor and the reviewers, but the executor cannot tell whether one of them is the submitter.
- The evidence of an applicability answer is free text and may lie outside the submission, so it changes no outcome.
  When an answer switches a rule off and its evidence is not in the submission, the report says so
  (`applicability_evidence_not_found`). An answer from an earlier review may quote a sentence that is gone.
- One changed file invalidates the whole assessment, including results whose evidence did not change.
- Exceptions are judged at the snapshot's `as_of`, not when the executor runs.
- It covers the profile's rules only. Other design findings stay in the report of `arch-review`.
- It reads the submission into memory, so the application should limit upload size.
- It inherits the limits of the core catalog: no domain owner has reviewed its 42 rules.

## What was built

| File | Purpose |
| --- | --- |
| `review-catalog/evaluation-assessment.schema.json`, `evaluation-dispositions.schema.json`, `evaluation-report.schema.json` | The new contracts, version 1.0.0 |
| `evaluation-profile.schema.json`, `evaluation-snapshot.schema.json` | Version 1.1.0 with severity, limits and reviewers |
| `scripts/review_design.py` | A pure `evaluate()` function and a thin command line: `baseline`, `worksheet`, `evaluate`, `verify` |
| `scripts/review_documents.py` | What the resolver and the executor share: schema checks, content hashes, safe file and console output |
| `review-catalog/examples/` | The payments example continued: a small submission, an assessment, a disposition and the exact report |
| `tests/test_review_design.py` | The checks below |

`worksheet` writes an assessment to fill in, with an entry and the right hash for every rule that needs a result.

It stays outside `framework/`, and the script-free edition of the plugin does not contain it
([packaging](../review-catalog/README.md#packaging)). The DAP schema 2.0.0 and rubric 1.0.0 do not change.

### Checks that decide whether it works

1. **The gate matches its table** for every combination of enforcement, severity, human review, exception,
   applicability, result, evidence and decision, compared with a second implementation written from this page.
2. **Being stricter never improves the gate** (`fail`, then `needs_review`, then `pass`). This covers making a
   selection mandatory, asking for human review, raising a severity, and adding or lowering a limit.
3. **Missing things never turn the gate into `pass`.** This covers removing a result, breaking a locator, and
   dropping a confirmation or an exception. Removing a failing result can still turn `fail` into `needs_review`.
4. **Evidence** is found exactly where the DAP validator finds it.
5. **Each row of "What survives a change"** has a test.
6. **Every refusal** has a test, and none leaves a file behind.
7. **Same inputs, same report,** and `verify` catches any changed field.
8. **Boundaries hold:** no document in `review-catalog/` has status `approved`, the DAP contracts are unchanged, and the
   script-free edition contains none of the new files.
