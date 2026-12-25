# Second pass on the review workflow page — 2026-12-25

Scope: the [first trial](2026-12-25-review-tools-trial.md) left points of
[`review-catalog/workflow.md`](../../review-catalog/workflow.md) unclear. This record says how plugin 0.4.1 settles
them, and what one more review and one more design update with that version showed, before its release.

## What the page now says

| Open point | Answer |
| --- | --- |
| Does an update keep an earlier applicability answer whose cited place has changed, while nobody can be asked? | `true` is kept, because it keeps its rule in force. `false` switches its rule off, so it is kept only if the cited text is still there and nothing new meets the condition. Kept answers are not edited, and those with a changed place are listed for confirmation |
| What does a left-out answer do? | The rule counts as `unknown`, whatever is recorded |
| Which clock do the times follow? | The clock of the computer, written with its offset |
| How is a folder frozen? | Print the hash, then change nothing. The tools refuse a changed folder |
| What if nobody can confirm a changed requirement? | Copy it word for word from the change request, mark it as not confirmed, and write down the own reading as an assumption |
| What if the date of a request is old? | Finish the review with that date, name what has expired since, and ask for a new request |
| How is a rule about "each" of something judged? | List the cases from all files first. One failing case is a `fail`. Without one, one open case is an `unknown` |
| Which part of a rule decides? | Its statement. The evidence list only says what can show it |
| No example of an update | A short one, in which the new decision record is only proposed |

Smaller points are explained in one sentence each: `affected` belongs to every result, the field for a decision area is
`observed`, how a citation is looked up, and that an exception from an `illustrative` file counts. `arch-review` says
where the page is in an installed package.

## The repeat

The method is that of [round 3 of the first trial](2026-12-25-review-tools-trial.md#method): the same two designs, the
same requests word for word, the same small model, one run each. The package was built from commit `e093e3d`, the one
before this record. The expected outcomes were written down after that commit and before the runs.

| Run | Minutes | First evaluation | Last evaluation | Advice in between | Round 3, first and last |
| --- | --- | --- | --- | --- | --- |
| Review of the microservices design | 3.4 | 13 of 13 | 13 of 13 | yes, it changed no result | 12 and 13 of 13 |
| Update of the modular monolith | 4.2 | 11 of 12 | 11 of 12 | no | 11 and 12 of 12 |

In both runs the input files stayed unchanged, the reports verified, and no approval, applicability answer or
confirmation by a person was invented. In the final files every result names affected elements, every `fail` and
`unknown` has a recommendation, and the times follow the clock. The review run first wrote a rounded time and corrected
it after the advice.

**Review.** It found the decision without a record in its first evaluation. In round 3 the first evaluation had missed
it. It finished with the date of the request, said that the exception has expired since, and asked for a new request.

**Update.** It kept the answer of the rule that compares the views with the decision records, so the contradiction with
the accepted record was a `fail` from the start. In round 3 this answer was first left out, which hid the failure. The
accepted record stayed unchanged, the new one was only proposed, and the requirement was copied word for word and marked
as not confirmed.

**The one difference** is RULE-029, about copies of data. It was expected to be `unknown`, because the fixture's design
gives `billing` a copy of a changed address. This run chose another design: `orders` reads the address each time an
invoice is shown. The cited sentence, that there is no copy of data, is still in the submission, and nothing in the new
design contradicts it. So the run kept the earlier answer, and the rule stayed `not_applicable`. That is what the page
asks for. The criteria of round 3 had allowed for this case, and the shorter ones of this repeat left it out by mistake.
They are counted here as written.

Two more observations on the update:

- Two kept answers cite a section that changed. The run named only one of them for confirmation.
- Its design has a gap: if the customer's address has changed, an invoice goes back to the address at confirmation as
  soon as it is paid. The new decision record states this as a consequence, but not as a question to the product owner.
  No rule of the profile covers it. The number of correct outcomes does not measure the quality of a design.

## Not changed

No instruction led to a wrong outcome. So the packaged files stay exactly as they were tried, and these points are left
for the next change of the page or the tools:

- The page does not say that `affected` is also meant for decision areas. The update run added it in a second attempt.
- It does not say which status a new request has while the profile is only illustrative.
- It does not warn that line endings count in the hash. A script on Windows can change them when it rewrites a file.
- `evaluate` prints an accepted exception without its expiry date.
- In `arch-orchestrator`, the passage that sends an update to this page stands before the numbered workflow. A reader who
  starts at the numbers is led into the steps for process records, arc42 and `arch-evaluate`.
- A snapshot is long, and no command prints a short summary of it.

The other points that the runs named are already answered: that a second attempt needs a new file name (page), that the
report template does not apply to a review under a profile (`arch-review`), where the change record goes
(`arch-orchestrator`), and why an area that the scope changed still names the organization (snapshot schema). Python's
cache is on the list of the first trial.

## Checks

- The offline suite (616 tests) passes on Windows with Python 3.10 and 3.13. Linux was not run locally for this change; the
  CI jobs of the pull request cover it.
- The default and the expert profile build into fresh folders, with 3 and 36 packages.
- Both plugin editions match a fresh build. The script-free edition in `directory/` did not change.

## Boundaries

- The boundaries of the [first trial](2026-12-25-review-tools-trial.md#boundaries) apply: one run each, two small
  synthetic designs by the author of the tools, and no statement about discovery or activation in a host.
- The page now contains a worked update, so the update run cannot be compared directly with round 3. The example uses
  another system and names no rule that the trial's profiles select. But it says in words that a rule which compares the
  design with its decision records gets `fail` in this situation. So the `fail` for RULE-018 shows that the page can be
  followed, not that the assistant reached this result unaided.
- This update run had no reason to leave an answer out. That case is covered by round 3 and by the tests.
