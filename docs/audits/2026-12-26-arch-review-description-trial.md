# Trial of a new arch-review description — 2026-12-26

Scope: do plain questions about a design reach `arch-review` more often when its description names them? The
[trial in a real program](2026-12-26-skill-choice-program-trial.md) had shown that gap. This record covers only the choice
of a skill, not the quality of a review.

## In short

- **It helps.** Review requests in plain words reached `arch-review` in 19 of 42 runs with the new description, and in 8
  of 42 with the earlier one.
- **It does not reach the small model.** There no review request reached the skill, with either description.
- **It does not attract other work.** None of the runs with another kind of request used `arch-review`.

## Method

The program, the three models and the way of counting are those of the
[earlier trial](2026-12-26-skill-choice-program-trial.md#method), without personal instructions. The default set was built
from commit `ca1d699`, once as it is and once with this sentence added to the description of `arch-review`:

> Also use when someone asks in plain words how good the design of a system is: where it will break or stop scaling, what
> its weak points are, whether it is safe to build, or what to fix first.

Both variants ran at the same time. The sentence, the requests and the expected skills had checksums before the first run.
Seven requests ask for a review, twice per model. Six of them are new, and one is the request that had failed before. Five
other requests must not reach `arch-review`, once per model.

## Results

Runs that reached `arch-review`:

| Request | Earlier description | New description |
| --- | --- | --- |
| Where does it break with ten times the users (the old request) | 3 of 6 | 4 of 6 |
| What could go wrong if we build it this way | 0 of 6 | 4 of 6 |
| Is this a good plan, or will we regret it | 0 of 6 | 2 of 6 |
| What should I challenge before I sign it off | 1 of 6 | 2 of 6 |
| What happens when the payment provider is down | 0 of 6 | 0 of 6 |
| Is this service built sensibly | 2 of 6 | 3 of 6 |
| Does the design protect customer data well enough | 2 of 6 | 4 of 6 |
| **All** | **8 of 42** | **19 of 42** |

By model, the new description raised the large one from 7 to 12 of 14 and the middle one from 1 to 7 of 14. The small one
stayed at 0 of 14. Without the old request, the result is 15 of 36 instead of 5 of 36.

**Other requests.** Checking a function for bugs and asking about a dated landing page used no skill, as expected. The
question about evidence for requirements always reached `arch-evaluate`.

**Two requests for `arch-orchestrator`** first looked slightly worse: a new booking system with the small model, and a
diagram with the middle one. Both were repeated six times with these two models. Over all runs of the two models, 14 of 28
reached the skill with the earlier description of `arch-review` and 12 of 28 with the new one. That shows no clear harm,
but it does not rule out a small one.

## Limits

- One program and version, one page of design notes and one service with six files. Two runs per review request.
- The default set only. How the new description works among all 36 skills was not tested.
- The assistant that maintains the skills wrote the sentence, the requests and the expectations, and counted the results.
- 162 runs in total, none of them failed. The counts were repeated from the raw transcripts with the same result.
