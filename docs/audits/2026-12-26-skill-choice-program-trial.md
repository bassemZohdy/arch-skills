# Trial of skill choice in a real program — 2026-12-26

Scope: which architecture skill does a real assistant program use when it sees only these skills? This continues the
[first trial of skill choice](2026-12-25-skill-choice-trial.md), which could not test this. It belongs to the open task on
activation and routing in [`TODO.md`](../../TODO.md). No skill text was changed.

## In short

- **No wrong skill in 534 runs.** Every miss was an assistant that used no skill. Requests that need no skill never got
  one.
- **Default set: plain requests mostly reach no skill.** With the current descriptions, 10 of 36 runs did. Requests in the
  words of the descriptions did in 18 of 18.
- **The proposed description of `arch-orchestrator` helps.** With it, 24 of 36 runs with a plain request reached the
  right skill: all 12 of the large model, 7 of the middle one and 5 of the small one.
- **All 36 skills: it depends on the model.** The large model used the right specialist for 15 of 16 requests, the middle
  one for 11 and the small one for 2.

## Method

- **Program.** The command-line program of one assistant, version 2.1.346, with one fresh run per request. It offered the
  architecture skills and its own built-in ones, and the tools to call a skill and to find and read files. The transcripts
  confirm the number of offered skills and the model for every run.
- **Models.** The small, the middle and the large one of the [first trial](2026-12-25-skill-choice-trial.md#method).
- **Skill sets.** Built from commit `2f5871a`: the default set, the default set with the
  [proposed description](2026-12-25-skill-choice-trial.md#proposals), and all 36 skills.
- **Requests.** For the default set the 11 scenarios of
  [`tests/test-default-activation.yaml`](../../tests/test-default-activation.yaml), twice per model. For the 36 skills the
  first 18 requests of the first trial, once per model. The working folder held the made-up order service of that trial
  and one page of design notes.
- **Counting.** The first call of an architecture skill counts, and the run stops there. A run that ends without one
  counts as "no skill". Requests and expected answers had a checksum before the first run. A second script counted again
  from the raw transcripts, with the same result for every run.
- **Two series.** The first series turned out to include the personal instructions of the person who ran it. The second
  series left them out, and two models confirmed that they were gone. The results below come from the second series. The
  first has 294 runs and the second 240. Both include runs with a higher limit for the descriptions, see
  [below](#what-does-not-explain-the-misses). Three earlier trial runs used other model versions and are not counted.

## Results

Runs that reached the expected skill:

| Default set | Requests | Small | Middle | Large |
| --- | --- | --- | --- | --- |
| Current descriptions | in the words of the descriptions | 6 of 6 | 6 of 6 | 6 of 6 |
| Current descriptions | plain words | 2 of 12 | 3 of 12 | 5 of 12 |
| Proposed description | in the words of the descriptions | 6 of 6 | 6 of 6 | 6 of 6 |
| Proposed description | plain words | 5 of 12 | 7 of 12 | 12 of 12 |

The six plain requests, over all three models:

| Request | Expected | Current | Proposed |
| --- | --- | --- | --- |
| Recover an architecture that nobody wrote down | `arch-orchestrator` | 2 of 6 | 5 of 6 |
| Work out how an inherited program is put together | `arch-orchestrator` | 0 of 6 | 2 of 6 |
| Interview about the rules for decisions | `arch-orchestrator` | 0 of 6 | 6 of 6 |
| Write a decision record | `arch-orchestrator` | 0 of 6 | 3 of 6 |
| Say where a design breaks with ten times the users | `arch-review` | 2 of 6 | 2 of 6 |
| Check a baseline before the handover | `arch-evaluate` | 6 of 6 | 6 of 6 |

With all 36 skills, 16 requests need a specialist:

| | Small | Middle | Large |
| --- | --- | --- | --- |
| Right specialist | 2 of 16 | 11 of 16 | 15 of 16 |
| No skill | 14 of 16 | 5 of 16 | 1 of 16 |

No model used a skill for the request to split a large class (`arch-refactoring`). The small model used one only for the
plainest request to recover an architecture and for the interview of a committee.

**When the choice happens.** In 112 of the 125 runs of the second series that called a skill, the call was the first step.

## What does not explain the misses

- **Personal instructions.** With them, plain requests reached the right skill in 9 of 36 runs with the current and 24 of
  36 with the proposed description. Without them it was 10 and 24.
- **Room for the descriptions.** The program limits the text it shows about skills, and drops descriptions beyond that.
  The 36 descriptions have 10,258 characters. With a much higher limit the results were nearly the same: 2, 10 and 15 of
  16. Asked directly, all three models could see all 36 descriptions with the normal limit.

## What this means for the proposals

- The first proposal, the new description of `arch-orchestrator`, now has support from a real program. The same text is
  part of the live edition in the plugin directory, so the owner still decides whether and when.
- The second proposal, how to find the bundled specialists, was not tested, because the runs stopped at the first skill.
- The third proposal, requests in plain words, is done and was used here.
- New: `arch-review` misses a plain question about the limits of a design. Naming that case in its description, for
  example "where a design will fail or stop scaling", may help. This wording is not tested.

## Limits

- One program and one version. Another one may offer skills differently.
- Two runs per request for the default set and one for the 36 skills. A difference of one or two runs says little.
- Three of the six plain requests are older than the proposed description: the two about recovering an architecture and
  the interview. Its author knew them. For the other three, the proposed description gained only on the decision record.
- The assistants could not write files. That may make a skill that produces documents less attractive.
- Only the choice was tested, not the answers. An assistant without a skill can still answer well.
- One of the 534 runs failed because of the network and is not counted. It belongs to the first series.
- The assistant that maintains the skills wrote the requests, the expectations and the proposed description, and counted
  the results.
