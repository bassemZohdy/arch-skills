# Project status and operating guide

Reviewed: 2026-11-11. This page is the current repository status reference. Historical
counts and findings remain in the dated audit documents; open adoption work remains
in [TODO.md](../TODO.md).

Latest: [skill freshness follow-up](audits/2026-11-06-skill-refresh.md), building on the
[full skill freshness and validation review](audits/2026-09-24-skill-refresh.md).
The local suite and static diagram inventory pass; live model/host and rendered
diagram evidence remain separate adoption work.

## Delivered repository capabilities

| Area | Current state | Evidence or command |
| --- | --- | --- |
| Skill library | 36 canonical skills; default profile exposes 3 entry points and expert exposes all 36 | `python scripts/build_packages.py --profile default ...` or `--profile expert ...` |
| Architecture discovery | Added `arch-reverse` and `arch-interview` specialist instructions and routing; behavior requires independent model/host checks | [skill boundaries](skill-boundaries.md), [first trial of `arch-reverse`](audits/2026-12-25-arch-reverse-trial.md), [first trial of skill choice](audits/2026-12-25-skill-choice-trial.md), [second trial in a real program](audits/2026-12-26-skill-choice-program-trial.md), [trial of the `arch-review` description](audits/2026-12-26-arch-review-description-trial.md) |
| DAP contracts | Framework 1.0.0, schema 2.0.0, rubric 1.0.0 and evaluator 2.0.2 are implemented and version-checked | [implementation status](dap-implementation-status.md), [records](../framework/records.md) |
| Deterministic validation | Structural, link, contract, lifecycle, publication and package-isolation checks run offline | `bash run-tests.sh` or `./run-tests.ps1` |
| Review catalog schema (proposal) | Standalone schema 1.1.0 for reference sources, criteria, rules, decision areas and source relationships, with an illustrative example, a [taxonomy](../review-catalog/taxonomy.md) and a small curated, partial, non-normative [core catalog](../review-catalog/catalogs/core.catalog.json) (all 14 dimensions covered, thinly; half its rules cite only repository notes and none has had a domain-owner review); not an approved standard; bundled with the full plugin since 0.4.0 | `python scripts/review_catalog.py validate review-catalog/catalogs/core.catalog.json` |
| Evaluation profile resolver (proposal) | Combines an organization profile, an optional scoped profile, exceptions and applicability facts into one frozen, verifiable snapshot, and refuses to weaken an organization's mandatory selection ([design](evaluation-profile-resolver-design.md), [usage](../review-catalog/README.md#evaluation-profiles)). It evaluates no rules or gates. Bundled with the full plugin since 0.4.0 | `python scripts/review_profile.py verify review-catalog/examples/payments.snapshot.json` |
| Design-review executor (proposal) | Takes a snapshot, the submitted files, an assessor's result per rule and decisions by people. It checks that the evidence exists, then reports each rule's outcome and a `pass`, `fail` or `needs_review` gate ([design](design-review-executor-design.md), [usage](../review-catalog/README.md#design-reviews)). It does not judge rules itself, and is separate from DAP readiness. Bundled with the full plugin since 0.4.0; `arch-review` uses it when a profile is provided | `python scripts/review_design.py verify review-catalog/examples/payments.report.json` |
| Review platform support (proposal) | A [workflow page](../review-catalog/workflow.md) for creating, reviewing and updating under a profile, a [check plan](../review-catalog/README.md#checks-for-automatable-rules) for the 9 automatable rules, a [consumer contract](review-consumer-contract.md) with a run record, and [two synthetic architectures](../tests/review-fixtures/README.md) that exercise all of it | `python -m unittest discover -s tests -p 'test_review_*.py'` |
| Review regressions | Packaged CLI lifecycle, evidence-path validation, archive protection, model-budget drift and current documentation inventory/version checks | `python -m unittest discover -s tests -p 'test_*.py'` |
| Public routing | The three public entry points can load `arch-diagrams` as a bundled specialist for diagram-first work | [harness compatibility](harness-compatibility.md), [skill boundaries](skill-boundaries.md) |
| Behavioral scenarios | 347 validated scenarios across 43 manifests (including two new specialist manifests); live model pass rates remain unverified | `python scripts/behavioral.py validate` |
| Scenario inventory | 333 explicit skill cases plus 14 activation cases; definitions are not live pass results | [coverage analysis](coverage-analysis.md) |
| Host-neutral observations | Optional adapter protocol supports resource-read evidence and default/expert activation scenarios; tool integrations remain external | [test automation](test-automation.md), [compatibility](harness-compatibility.md) |
| DAP adapter checks | Result envelopes can be validated for assertion identity and workspace evidence paths | `python scripts/dap_adapter.py validate-execution ...` |
| Diagram source checks | 33 Mermaid files/fenced blocks are inventoried and syntax headers are validated offline; rendering is opt-in | `python scripts/check_diagrams.py --output .cache/diagram-static`; manually trigger [diagram workflow](../.github/workflows/diagrams.yml) |
| Baseline comparison | Every execution identity is checked; package-only comparisons preserve model/adapter/generation settings | `python scripts/compare_behavioral.py baseline/report.json candidate/report.json ...` |
| Call-budget preflight | Preview scenario/repetition counts without model access or filesystem writes | `python scripts/behavioral.py plan --manifest tests/test-arch-evaluate.yaml --limit 0 --max-calls 7` |
| Public links | Latest recheck (2026-11-06): 387 probed; 381 reachable, 0 confirmed broken, 6 unverified (blocked, challenge page or cross-host redirect) | [Latest evidence](audits/2026-11-06-link-recheck.json) |
| CI automation | Four offline matrix jobs run on pushes and pull requests; public-link auditing and the cited-source freshness audit (optional GitHub Models review, findings filed as issues) are weekly; model smoke tests are manual | [.github/workflows](../.github/workflows/) |

A passing offline check establishes repository and fixture invariants. It does not
prove model behavior, semantic truth, human identity, architecture fitness or a
consuming host's activation and tool traces.

## Use the implemented features

1. Install dependencies and build into a fresh directory. The builder does not
   overwrite an existing destination.

   ```sh
   python -m pip install -r requirements.txt
   python scripts/build_packages.py --profile expert --output .cache/expert
   ```

2. Run the required offline gate from the repository root:

   ```sh
   bash run-tests.sh       # Linux/macOS
   ./run-tests.ps1         # Windows
   ```

3. Validate or run behavioral scenarios. A live run requires a configured model
   endpoint; use the adapter protocol in [test automation](test-automation.md).

   ```sh
   python scripts/behavioral.py validate
   python scripts/behavioral.py run \
     --manifest tests/test-regression.yaml \
     --manifest tests/test-arch-evaluate.yaml \
     --packages .cache/expert --output .cache/behavioral-results \
     --limit 0 --max-calls 16
   ```

4. For DAP adapter executions, validate the returned result against its manifest
   and isolated workspace. `unavailable` stays explicit and is not a pass.

5. Compare a candidate report with a compatible baseline before changing a live
   quality threshold. Keep adapter, model, package, manifest, case selection and
   repeat settings pinned.

## Status and planning rules

Use these labels consistently in documentation and issue plans:

- **Implemented** — exercised by deterministic repository checks or a recorded
  fixture; describe the command and the boundary.
- **Opt-in** — available through a manual command or workflow and not a required
  release gate.
- **Adoption work** — requires a real model, host adapter, consuming project,
  organization policy or external authority; keep it in [TODO.md](../TODO.md).
- **Historical** — retained for traceability and never presented as current proof.

When skills or scenarios change, update the affected source, run the full offline
gate, refresh scenario and skill counts, and update this page only with verified
results. Do not mark a host-specific behavior implemented from a synthetic adapter
result, and do not convert an unavailable external-link probe into a broken-link
finding.
