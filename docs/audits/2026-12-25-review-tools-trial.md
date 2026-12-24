# Review tools trial — 2026-12-25

Scope: can an assistant that has only a built package and a user's folder finish a review under an evaluation
profile, or a design update, with the packaged instructions and tools? The trial covers `arch-review` and
`arch-orchestrator` from the generated plugin 0.4.0, before any release.

## Method

- Packages: copied from a fresh build of `plugins/arch-skills` into folders outside the repository.
- Input: the two synthetic architectures of [`tests/review-fixtures/`](../../tests/review-fixtures/README.md), written
  out as a user's folder. The fixtures' assessments, the decisions by people on the new review and the expected
  outcomes were left out.
- Each run was a fresh assistant. It got the paths of the two folders and a short request in a user's words. It knew
  that it was trying out a skill and had to report unclear instructions. It was not told that expected outcomes exist,
  but the files themselves say that they are a synthetic test fixture.
- The assistants were told to stay inside the two folders. No sandbox enforced it.
- Models: one large and one small model of the same provider. Each row of the results is one run.
- Other influences: the assistants also had the general instructions of the host and of the person who ran the trial.
  The host lets an assistant ask a second, stronger model for advice. Four of the six runs did so between their first and
  their last evaluation, and the two large runs also before the first one. The results show both evaluations.
- Comparison: a script read the files that each run left behind. It checked that the input files were unchanged, that
  the report passes `review_design.py verify`, and compared each outcome with the fixture's hand-written expectations.

## Results

Round 1 used the first package, round 2 the package after the first corrections, and round 3 the package of this commit,
after all corrections below. Rounds 2 and 3 also used the corrected fixtures. The two evaluation columns count the
outcomes that were as expected.

| Round | Run | Model | Minutes | First evaluation | Last evaluation | Advice in between |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Review of the microservices design | large | 19 | 13 of 13 | 13 of 13 | yes |
| 1 | Review of the microservices design | small | 2.5 | 12 of 13 | the same | no |
| 1 | Update of the modular monolith | large | 26 | 11 of 12 | 12 of 12 | yes |
| 2 | Review of the microservices design | small | 2.2 | 12 of 13 | the same | no |
| 3 | Review of the microservices design | small | 3.8 | 12 of 13 | 13 of 13 | yes |
| 3 | Update of the modular monolith | small | 5.5 | 11 of 12 | 12 of 12 | yes |

Before or without advice, each run of the small model had exactly one outcome that differed. The last evaluation of each
of the four runs that took advice was as expected.

In every run the input files stayed unchanged, the report verified, and no approval, applicability answer or
confirmation by a person was invented. Every gate was `fail`, as expected, and also had the reason `not_approved`,
because the profiles are illustrative.

**Reviews.** All four found the planted defects: the service that only one view knows, the retries without a common limit,
the missing restore exercise, the threat model that is not in the submission, and the decision to serve from two sites that
has no record. The last one is the hardest. The fixture's own assessment passes over it, and its reviewer rejects that
result. All four also said that the exception has expired by now. These results differed from the expected ones:

- Round 1, small model: the missing decision record was a `fail` instead of `unknown`. Only the organization can say
  whether the decision is significant, and the instructions now say what to do then.
- Round 2: data ownership was `unknown`, because the submission does not describe one of the services. The instructions now
  say when an area is `unknown`.
- Round 3: the first evaluation overlooked the missing decision record and recorded `pass`. The run corrected this after
  advice. Without the correction the rule would still have been open, because the profile asks for a person's
  confirmation there.

**Updates.** The fixture expects `pass` for the second review, because in it people accept the new decision, test the
change and answer the open question. In the trial nobody did. So a run is right when it stops there and says what is
missing. The expected outcomes for this state were written down after round 1 and before round 3: a new threat without a
test result is a `fail`, the old decision record is still in force and contradicts the changed design (`fail`), and
whether the rule about copies of data applies is a question for the applicability authority (`unknown`).

- Round 1: the contradiction was first `unknown` and, after advice, a `fail`. The old decision record changed in its status
  line although the new one was only proposed.
- Round 3: the run first left out one answer more than necessary, so the tool reported the contradiction as `unknown`. After
  advice it kept that answer. The old decision record stayed unchanged, the new one was only proposed, eight answers were
  carried over, and no process records were added.
- Both runs ended with the design that the fixture also uses: `orders` passes a changed address on to `billing`, in the same
  transaction. Round 3 had first chosen another one and changed it after advice.

## Findings and changes

The instructions meant here are in [`review-catalog/workflow.md`](../../review-catalog/workflow.md) unless stated otherwise.

| What the runs showed | Change |
| --- | --- |
| The review section named neither the commands for the hash and the snapshot nor the place of the core catalog | Both added |
| The rules for citing evidence were incomplete: a JSON file needs a pointer, a quote must match the file, and an id such as `REQ-006` is too short | A table shows how to cite each kind of place |
| An old review date hid that an exception had expired in the meantime. Both reviews of round 1 noticed it, but no instruction asked for the comparison and the tool's output did not show the date | New step: compare the date with today's. `evaluate` prints the date at which approvals and exceptions count |
| For a significant choice without a decision record, one model recorded `fail` and the other `unknown` | New rule: if nobody answered the applicability question for a case, record `unknown` and ask |
| It was unclear which result fits when a required test has not been done | `fail` if the submission says so itself, `unknown` if it says nothing about it |
| An answer from the earlier review, "no copies of data", quoted a sentence that the changed design no longer contains. Reused without a check, it would have kept a rule switched off, and neither the tools nor the instructions pointed to it | `evaluate` names each rule that is switched off by an answer whose evidence is not in the submission. The update section says which answers to ask again |
| Trace links do not lead to rules that did not apply before, or to earlier results that name no affected elements | The update section says so. Every result names its affected elements |
| It was unclear whether answers, tests and exercises of the earlier revision still count | Explained |
| In an update, the new decision record was only proposed, so the old one still contradicted the design. It was unclear what to do with the old record | New order: ask for the decision first, then freeze the submission. If nobody can decide, the old record stays unchanged and the review is repeated later |
| One review recorded the area of data ownership as `unknown`, because the submission does not describe one of the services | Explained: `unknown` only if the submission describes no option or more than one |
| The general steps of `arch-orchestrator` ask for process records, and the submission of the update had none | Its passage on profiles in `skills/arch-orchestrator/SKILL.md` says what an update does then |
| It was unclear what keeps a review unapproved, what `illustrative` and `active` mean, who writes the file with the reviewer's decisions, and what a confirmed `unknown` means | All explained |
| Two fields of an assessment are missing in the empty form, and its head was not explained | Explained |
| It was unclear whether a review under a profile replaces the general steps and the report template | Stated in `skills/arch-review/SKILL.md` |
| Descriptions in two scripts and one schema pointed to pages that a package does not contain | Reworded |
| The microservices fixture contained contradictions that nobody had planned | Corrected |
| The update fixture took over the answer "no copies of data", although the change creates one | Corrected. Tests cover a rule that starts to apply through a change |

Not changed:

- **Rule wording.** The condition of RULE-012 is about one decision, but the request answers it once for the whole rule.
  RULE-018 asks that the views agree with the decision records, but its evidence list also accepts a contradiction that
  has an owner. Both updates stumbled over this. RULE-022 does not say whether the delivery of an event crosses a service
  boundary. The summary of RULE-029 speaks of copies made for performance, its condition of any copy. These points go to
  the domain-owner review in `TODO.md`.
- **What round 3 found unclear.** Its package is the one of this commit, so the wording stays as it was tried. Still open
  in the workflow page: whether to keep an earlier answer when its cited place has changed but the condition plainly still
  holds, which clock the review time follows, how to freeze a folder, and what to do about a changed requirement that
  nobody can confirm. The runs also missed a short example of an update. This is a task in `TODO.md`.
- **Requirements.** The packages ask for PyYAML, which none of their scripts imports.
- **Python's cache.** Running the tools writes `__pycache__` folders into the installed skill, as the older tools do.
- **Build markers.** The comments that mark the passages for the full edition stay visible in its files. They have no
  effect there.

## Checks of the packaged tools

All results are for the packaged content of this commit.

- The offline suite (610 tests) passes on Windows with Python 3.10 and 3.13 and on Linux with Python 3.14. Windows skips
  three tests that need symbolic links or very deep folders. Linux skips none.
- The structure check finds no error in the 36 skills, and the link check no broken local link.
- One test runs the same review with the packaged and with the source scripts from an unrelated folder. The reports are
  equal byte for byte.
- Both plugin editions match a fresh build. The script-free edition in `directory/` did not change.
- Nine deliberate faults in the generator were all caught, among them a missing tool, a passage left in the script-free
  edition and a marker without its end.
- The plugin validator of Claude Code 2.1.346 accepts the full plugin, the marketplace file and the script-free edition,
  with the same output as before the change.
- The full plugin grows from 2.6 to 3.3 MB, because each of its three packages carries its own copy of the tools.

## Boundaries

- This is an observation, not a reliability estimate and not the quality baseline that "Live verification" in
  `TODO.md` asks for. Each case ran once per row.
- The corrections answer what earlier rounds showed on the same two designs. A later round on these designs shows that the
  new instructions can be followed, not that they work for other designs.
- The assistants got the path of `SKILL.md`. The trial says nothing about discovery, installation or activation in a host.
- The designs are small and synthetic, and were written by the author of the tools.
- The profiles are illustrative, so no run could end in `pass`. Only the automated tests cover the way from
  `needs_review` to `pass` through confirmations by people.
