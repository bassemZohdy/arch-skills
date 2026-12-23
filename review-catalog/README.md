# Review catalog (proposal)

**Status:** Proposal, not an approved standard. No skill consumes this catalog yet, and the example content is illustrative placeholder data with no real legal applicability or approval.

## Purpose

A versioned, reusable JSON Schema for architecture knowledge that creation, change, review and automated checks could share, as described in [ADR-0001](../docs/adr/0001-reusable-architecture-knowledge.md) and [the review model](../docs/architecture-review-model.md).

## Boundary with the DAP rubric

- `framework/` holds the Deterministic Architecture Process (DAP) contracts: process-completeness rubric 1.0.0 and project schema 2.0.0. They are unchanged by this folder.
- This catalog holds organization-neutral knowledge: reference sources, criteria, evidence-testable rules and decision areas with options. It does not score processes.
- Profiles, enforcement levels (mandatory, advisory, manual), quality gates, result envelopes and skill wiring are out of scope here.

## The five concepts

| Object | ID prefix | Meaning |
| --- | --- | --- |
| `sources` | `REF-` | Reference artifact with provenance, classification, authority and version. States provenance, not enforcement. |
| `criteria` | `CRIT-` | Architectural dimension to assess, linked to sources. |
| `rules` | `RULE-` | Evidence-testable predicate for one criterion, with applicability, accepted evidence and sources. |
| `decision_areas` | `AREA-` | A facet of architecture whose options are neutral. Exclusive areas need at least two options. |
| `decision_areas[].options` | `OPT-` | A neutral choice. Preferences, prohibitions and scores are not allowed on options. |

Missing evidence yields an `unknown` outcome, never a pass. Outcomes are not stored in the catalog.

## Files

- `review-catalog.schema.json`: JSON Schema draft 2020-12, `additionalProperties: false` everywhere.
- `examples/illustrative.catalog.json`: a small illustrative catalog. Topology, interaction model and data ownership are separate decision areas, so event-driven communication does not compete with microservices.

## Validate

```sh
python scripts/review_catalog.py validate review-catalog/examples/illustrative.catalog.json
```

Exit code 0 means valid; 1 means invalid or unreadable. Schema errors are listed first. Reference checks then cover duplicate ids across the catalog, rule `criterion_id` links, and `source_refs` links.

Tests: `python -m unittest discover -s tests -p "test_review_catalog.py"`.

## Why it lives outside `framework/`

`scripts/build_packages.py` bundles `framework/` into the packaged plugins, and the Claude plugin directory refuses text changes to the live plugin. Moving this catalog into `framework/` would change that packaged text, so it stays here until a skill consumes it. That move would need a plugin rebuild and a directory-listing decision.
