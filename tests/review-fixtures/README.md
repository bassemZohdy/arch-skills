# Review fixtures

Two synthetic architectures with complete review inputs, for testing the [profile resolver and the design-review
executor](../../review-catalog/README.md). They describe no real company, person or system, and nothing in them is
approved: every status is `illustrative`.

| Fixture | Architecture | What it shows |
| --- | --- | --- |
| `modular-monolith/` | An order desk run by one team | Everything mandatory is met. Two rules do not apply. One advisory rule fails within the organization's limit |
| `microservices/` | Parcel tracking run by three teams | Two mandatory failures, missing evidence, a result that a reviewer rejects, and a failure under an exception |

- `organization.json` is the profile that both fixtures share. Each fixture's scope sets its own expected topology.
- `submission/` holds the files under review.
- `review.json` holds the scoped profile, the request, exceptions, an assessment, decisions by people and the expected
  outcomes. The expected outcomes were written by hand from the rule texts. Do not replace them with tool output.
- The files hold no hashes. `tests/review_fixture.py` adds them when it loads a fixture, so a change to the core catalog
  or to a submission needs no refresh here.

The order desk also has a history, for testing that authors, reviewers and later changes use the same rules:

- `create/review.json` is the request at the start of the design, when only `requirements.md` exists.
- `update/` is a change after the first review: `submission/` holds only the new and changed files, and `review.json` the
  change, its trace links and the complete second assessment. Its request takes over the answers of the first one, except
  for those that it gives itself. The change makes one rule applicable that did not apply before, and the trace links do
  not lead to that rule.

Tests set the profiles to `approved` in memory where they need a gate result of `pass`.
