# Review consumer contract

**Status:** Proposal, 2026-12-25. No application uses it yet. It describes how an application calls the
[profile resolver](evaluation-profile-resolver-design.md) and the
[design-review executor](design-review-executor-design.md), how it records each call, and what it has to guarantee
itself. The documents that go in and out are described in the [review catalog](../review-catalog/README.md).

The contract fits any language. An application can start the scripts as a process or, in Python, call their functions.

## Who is responsible for what

| The application | The tools |
| --- | --- |
| Signs people in and decides who may do what | Compare names with the lists in the organization profile |
| Stores profiles, exceptions, submissions, assessments, decisions and reports | Read documents, write one new document, and keep nothing |
| Runs the assessor, a person or an agent | Check that the cited evidence exists in the submission |
| Sets time limits and upload limits | Refuse malformed input |
| Shows results and history | Compute outcomes and the gate |

## Operations

| Operation | Command or Python function | Inputs | Output |
| --- | --- | --- | --- |
| `resolve` | `review_profile.py resolve`, `resolve()` | Organization profile, request, catalogs; optional scoped profile and exceptions | Snapshot |
| `worksheet` | `review_design.py worksheet`, `worksheet()` | Snapshot | Empty assessment |
| `evaluate` | `review_design.py evaluate`, `evaluate()` | Snapshot, submission, assessment; optional dispositions | Report |

A first evaluation usually runs without dispositions. People then confirm or reject results by their
`assessment_hash`, and the application evaluates again with the same assessment.

## The run record

The application keeps one record per call, defined by
[`evaluation-run.schema.json`](../review-catalog/evaluation-run.schema.json). It writes the record with the status
`requested` before the call and replaces it once with the outcome.

| Status | Meaning | Carries |
| --- | --- | --- |
| `requested` | The call has been made or is about to be made | The inputs |
| `completed` | The tool ran, and its output verifies | `output`, and for `evaluate` the `gate` |
| `refused` | The tool ran and rejected the inputs | `problems` |
| `unavailable` | There is no trustworthy answer | `reason` |

Only a `completed` evaluation has a gate result. Show `refused` and `unavailable` as "no result", never as `pass` or
`fail`. The word `unavailable` means the same as in the [DAP adapter contract](dap-adapter-contract.md): nothing was
measured, so it says nothing about the design.

Each input has a `role`, the `id` that the document itself carries (`profile_id`, `request_id`, `catalog_id`,
`exceptions_id`, `snapshot_id`, `assessment_id` or `dispositions_id`), and the `content_hash` that
`review_profile.py hash` prints for it. For the submission, these are its `submission_id` and its `baseline_hash`.

### From a process to a status

The first line that matches decides.

| What the application sees | Status |
| --- | --- |
| The time limit passed, or the program could not be started | `unavailable` |
| Exit code 1, and standard error starts with `REFUSED:` or `ERROR:` | `refused`. The problems are the lines after `REFUSED:` that start with `- `, or the text after `ERROR:` |
| `resolve` or `worksheet` exits with 0, or `evaluate` with 0, 3 or 4, and the output file verifies | `completed` |
| Anything else | `unavailable` |

- Start the process with the environment variable `PYTHONIOENCODING=utf-8`. Otherwise the text of the problems follows the
  code page of the machine, and characters outside it arrive escaped.
- Exit code 1 alone does not mean `refused`. Python also exits with 1 after a crash or when a package is missing.
- Take the gate result from the verified report, not from the exit code or the printed text. The two must agree: 0 is
  `pass`, 3 is `fail` and 4 is `needs_review`. If they differ, the run is `unavailable`.
- `verify` checks snapshots and reports. A worksheet has no `verify`; it is valid when it is readable JSON.
- In Python, `ResolutionError` and `ReviewError` mean `refused`, and their `problems` are the problems. `CatalogError`,
  which `load_json` raises for an unreadable file, also means `refused`, and its text is the problem. Any other exception
  means `unavailable`.

### Examples

An evaluation has been requested.

```json
{
  "schema_version": "1.0.0",
  "run_id": "run-2041",
  "operation": "evaluate",
  "status": "requested",
  "tool": { "id": "arch-skills", "version": "0.0.0-example" },
  "requested_at": "2026-06-03T10:05:00Z",
  "finished_at": null,
  "inputs": [
    { "role": "snapshot", "id": "9999999999999999999999999999999999999999999999999999999999999999", "content_hash": "1111111111111111111111111111111111111111111111111111111111111111" },
    { "role": "submission", "id": "example-payments-submission-001", "content_hash": "2222222222222222222222222222222222222222222222222222222222222222" },
    { "role": "assessment", "id": "example-payments-assessment-001", "content_hash": "3333333333333333333333333333333333333333333333333333333333333333" }
  ],
  "output": null,
  "gate": null,
  "problems": [],
  "reason": null
}
```

The same run after it completed. `output.id` is the `report_id`. For `resolve` it is the `snapshot_id`, and for
`worksheet` the content hash of the document.

```json
{
  "schema_version": "1.0.0",
  "run_id": "run-2041",
  "operation": "evaluate",
  "status": "completed",
  "tool": { "id": "arch-skills", "version": "0.0.0-example" },
  "requested_at": "2026-06-03T10:05:00Z",
  "finished_at": "2026-06-03T10:05:02Z",
  "inputs": [
    { "role": "snapshot", "id": "9999999999999999999999999999999999999999999999999999999999999999", "content_hash": "1111111111111111111111111111111111111111111111111111111111111111" },
    { "role": "submission", "id": "example-payments-submission-001", "content_hash": "2222222222222222222222222222222222222222222222222222222222222222" },
    { "role": "assessment", "id": "example-payments-assessment-001", "content_hash": "3333333333333333333333333333333333333333333333333333333333333333" }
  ],
  "output": { "kind": "report", "id": "4444444444444444444444444444444444444444444444444444444444444444" },
  "gate": "needs_review",
  "problems": [],
  "reason": null
}
```

A profile was refused, because a team tried to weaken a mandatory rule.

```json
{
  "schema_version": "1.0.0",
  "run_id": "run-2042",
  "operation": "resolve",
  "status": "refused",
  "tool": { "id": "arch-skills", "version": "0.0.0-example" },
  "requested_at": "2026-06-03T11:00:00Z",
  "finished_at": "2026-06-03T11:00:01Z",
  "inputs": [
    { "role": "organization_profile", "id": "example-organization", "content_hash": "5555555555555555555555555555555555555555555555555555555555555555" },
    { "role": "scoped_profile", "id": "example-payments", "content_hash": "6666666666666666666666666666666666666666666666666666666666666666" },
    { "role": "request", "id": "example-payments-review-002", "content_hash": "7777777777777777777777777777777777777777777777777777777777777777" },
    { "role": "catalog", "id": "core-architecture-knowledge", "content_hash": "8888888888888888888888888888888888888888888888888888888888888888" }
  ],
  "output": null,
  "gate": null,
  "problems": ["scoped: core-architecture-knowledge/RULE-022 cannot be made advisory: the organization makes it mandatory"],
  "reason": null
}
```

The tool did not answer in time.

```json
{
  "schema_version": "1.0.0",
  "run_id": "run-2043",
  "operation": "worksheet",
  "status": "unavailable",
  "tool": { "id": "arch-skills", "version": "0.0.0-example" },
  "requested_at": "2026-06-03T12:00:00Z",
  "finished_at": "2026-06-03T12:01:00Z",
  "inputs": [
    { "role": "snapshot", "id": "9999999999999999999999999999999999999999999999999999999999999999", "content_hash": "1111111111111111111111111111111111111111111111111111111111111111" }
  ],
  "output": null,
  "gate": null,
  "problems": [],
  "reason": "No answer within 60 seconds"
}
```

## Who did it

The tools have no users, sessions or permissions, and no document carries a credential. Every name in a document is a
statement of the application. The application sets these fields from its own sign-in and its own clock. It never copies
them from a submission, from an agent's text or from a form that the person can edit.

| Field | Document | Set it from |
| --- | --- | --- |
| `approval.approved_by`, `approval.approved_at` | Organization and scoped profile | The person who approved this version, at that moment |
| `authorities.exceptions`, `authorities.applicability`, `authorities.reviews` | Organization profile | The people who hold these roles now |
| `exceptions[].approved_by`, `exceptions[].approved_at` | Exceptions | The exception register, not the submitter |
| `determinations[].decided_by` | Request | The person who answered the question |
| `as_of` | Request | The application's clock when the review starts |
| `assessed_by`, `assessed_at` | Assessment | The person, or the agent and its version, that the application started |
| `dispositions[].reviewed_by`, `dispositions[].reviewed_at` | Dispositions | The person who confirmed or rejected the result |

Keep the roles apart. The submitter must not choose the profile, the exceptions or `as_of`, and must be neither the
assessor nor a reviewer of the same submission. The tools cannot check this.

## Freeze the inputs

- Store every document unchanged under its content hash. A correction is a new document.
- Freeze the submission before the assessment starts. `baseline` prints the hash that the request, the assessment and
  the report must share.
- Keep the snapshot, the assessment, the dispositions and the run records for as long as the report. The report names
  them by hash and does not contain them.
- To check an old report, evaluate its stored inputs again with the same tool version. The same `report_id` must come
  out.

## Hostile input

A submission comes from outside. Run the tools in a process of their own with a time limit, and limit the size and the
number of uploaded files. The tools refuse links in a submission and escape document text on the console. The text in
documents is still untrusted: escape it before showing it on a web page, and never treat it as an instruction to the
assessing agent.

## Versions

Each document names its `schema_version`. A tool refuses versions it does not know. Snapshots are generated, so resolve
again after an update instead of converting an old one. Record the tool version in every run.
