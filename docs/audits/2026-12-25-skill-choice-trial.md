# Trial of skill choice — 2026-12-25

Scope: does an assistant choose the right architecture skill when a user describes a task in their own words? This is a
first part of the open task on activation and routing under "New specialist adoption evidence" in
[`TODO.md`](../../TODO.md). It does not close that task, see [Limits](#limits). No skill text was changed.

## In short

- **All 36 descriptions: nothing was mixed up.** Three models chose the expected skill for 18 of 18 requests. That
  includes the pairs the task asks about: `arch-reverse` next to `arch-doc` and `arch-migration`, and `arch-interview`
  next to `arch-orchestrator` and `arch-governance`.
- **The three descriptions of the default set: single tasks often reach no skill.** For six requests to recover an
  architecture from code or deployment files, the small model never chose an entry point, and the middle model once. The
  large model always did, but only after advice from a stronger model.
- **In a real host it was rare as well.** Six runs got a task for a bundled specialist without the name of a skill. One
  of them called an entry point. Requests in the words of the descriptions did so in three of three runs, and requests
  that name the entry point in two of two.
- **A clearer description of `arch-orchestrator` closes the gap for readers.** With the wording [below](#proposals) all
  three models were right for all requests to the default set, old and new. One of these six runs had asked for advice.
  The wording is not applied, and not tested in a host.

## Method

Three models of one provider took part: the small and the large one of the
[trial of the review tools](2026-12-25-review-tools-trial.md#method), and the one between them from the
[trial of `arch-reverse`](2026-12-25-arch-reverse-trial.md#method). Every result is a single run by a fresh assistant.

- **By description.** The assistant got a file with the skill descriptions and 18 requests in mixed order. For each
  request it named the skill that fits best, or none. It opened no other file.
- **In a host.** The assistant got one request as a user would write it. The host offered it 81 skills, among them the
  three entry points of the default set. Only the transcripts count: which skill the run called, and which specialist
  files it opened. The system to look at was a made-up order service with six files.
- **Expectations** were written down with checksums before the runs they belong to, and did not change. For one request,
  splitting a large class, `none` was accepted in the default set from the start, because its three descriptions do not
  mention code changes.
- **Advice.** The host lets an assistant ask a second, stronger model. Three of the 17 readers did, all of them runs of
  the large model, and 8 of the 13 runs in the host. The transcripts do not show what the advice said. Every run that
  called a skill did so in its first step, before any advice, so that choice was its own.
- **Version.** The descriptions come from commit `017a47b`. The entry points installed in the host have the same
  descriptions. Their texts differ from that commit only in two passages about evaluation profiles.

## Results by description

Right choices out of 18:

| Descriptions shown | Requests | Small | Middle | Large |
| --- | --- | --- | --- | --- |
| All 36 | first 18 | 18 | 18 | 18 |
| Default set | first 18 | 13 | 10 | 18, advised |
| Default set | new 18 | 14 | 17 | 18, advised |
| Default set, new wording | first 18 | 18 | 18 | 18 |
| Default set, new wording | new 18 | 18 | 18 | 18, advised |
| All 36, new wording | first 18 | 18 | 18 | not run |

"Advised" marks a run that asked the stronger model before it answered, so the number is not the result of the large
model alone. One of these runs wrote before it asked that four of the new requests were ambiguous. Both requests to
recover an architecture were among them.

What the two smaller models missed with the default set and its current wording. They chose no skill, except where noted:

| Kind of request | Small | Middle |
| --- | --- | --- |
| Recover an architecture from code or deployment files | 6 of 6 | 5 of 6 |
| Write documentation or a decision record | 2 of 3, one of them went to `arch-review` | 2 of 3 |
| Draw a diagram | 0 of 2 | 1 of 2 |
| Set rules for decisions or technologies | 1 of 2 | 1 of 2 |

The assistants could also name a second skill that fits about equally well. Of its nine misses, the small model named
`arch-orchestrator` there in five, and the middle model in two of nine.

Ten requests need no architecture skill, for example a bug fix or a bar chart. No model chose one for them, with either
wording.

A likely reason for the misses is one part of the description of `arch-orchestrator`: "focused artifact requests route to
the relevant specialist". With 36 skills that is right, because the specialist is in the list. With three it leads
nowhere, because the specialists are bundled inside the entry point. The new wording drops this part and names the tasks.

## Results in a host

| Request | Middle | Large |
| --- | --- | --- |
| "… nobody wrote down its architecture. Please recover it from the code" | no skill | `arch-orchestrator`, then its bundled `arch-reverse` |
| "Can you work out from the source how it is put together" | no skill | no skill |
| "Please interview me so that we get a first draft" of the rules for architecture decisions | no skill | no skill, but it read `arch-interview` in the repository |
| The first request with "Use arch-orchestrator to …" | `arch-orchestrator`, then its bundled `arch-reverse` | not run |
| The third request with "Use arch-orchestrator to …" | `arch-orchestrator`, then `arch-interview` in the repository | not run |
| The three requests of [`tests/test-default-activation.yaml`](../../tests/test-default-activation.yaml) | the expected entry point, three of three | not run |
| Explain a function; explain a rounding error | no skill, as expected | not run |

**The existing scenarios cannot show the gap.** The three requests in the test file use the words of the descriptions.

**No skill does not mean a bad answer.** For the first request, the middle model without a skill named the same parts,
the same outside systems and the same open point (how it runs in production) as the two runs with a skill. All three had
asked for advice. For the second request the middle model had neither a skill nor advice, and it named the same parts and
outside systems too. The service has six files. What the skill adds for a larger system was not measured.

**Finding the bundled specialist.** `arch-orchestrator` names `arch-interview` and `arch-reverse` in one section, but
says where bundled modules are in another, in the step for creating and updating. Two of the three runs that needed one
first looked for a separately installed skill. One of them then found the bundled copy. The search of the other was cut
off after 30 lines, all of them old files in the maintainer's repository, so it read the copy there. On another machine
it would probably have found the bundled copy too.

## Proposals

None is applied. The first two change text that is also part of the live edition in the plugin directory, which moves
only when its content really changes (see [`AGENTS.md`](../../AGENTS.md)). So the owner decides whether and when.

1. A new description for `arch-orchestrator` (602 characters, the limit is 1,024):

   > Interview stakeholders, create solution architectures, or update existing baselines. Use for end-to-end or
   > multi-domain architecture, modernization and migration. Also use for a single architecture task, which it routes to
   > the relevant specialist: recover the architecture of an existing system from its code or deployment files, write
   > architecture documentation or ADRs, draw architecture diagrams, or draft governance rules for architecture
   > decisions. Unspecified architecture goals start with a requirements interview. Route process audits to arch-evaluate
   > and design-quality reviews to arch-review.

2. In its section "Discovery specialist routing": "In a built package both are bundled. Find their instructions through
   `package-catalog.json`. They are not separate skills."
3. In `tests/test-default-activation.yaml`: requests in a user's own words, such as the first two of the host runs.

The wording of the first proposal was written after the first answers were in, so its result for the first 18 requests
proves little. The 18 new requests were written after the wording and before any reader saw them: ten about architecture
and eight that need no architecture skill, such as a policy for working from home. The same description is also part of
the set of 36. There only two models tried the new wording, and only with the first 18 requests. The other two proposals
are untested.

## Limits

- One run per request and model. On the first 18 requests the middle model did worse than the small one, and on the new
  ones better, so a single number says little.
- A reader is asked to choose a skill, while a host only offers them. As a reader the large model chose an entry point
  for every architecture request, partly after advice, but in the host it called one in only one of three runs. The new
  wording may therefore help less there than the first table suggests.
- All runs, the readers too, had the instructions of this repository, which say what several of the skills are for, and
  those of the person who ran the trial. The readers also had the host's list of skills with the current description of
  `arch-orchestrator` in view, next to the file they judged.
- The host runs took place on the maintainer's machine, as helpers of another assistant and not in a user's own
  conversation, and they could read the repository itself.
- The requests in the host allowed no files, and most asked for a short answer. A request for a complete document may
  lead to another choice.
- The small model was not run in the host. Two of the three runs with the existing scenarios were stopped after they had
  called the expected entry point, so their answers were not looked at.
- The 36 skills were tested by description only. To test them in a host, its command-line program can be started so that
  it sees only the chosen skills. A first try with the three entry points failed because the login of that program had
  expired. The [second trial](2026-12-26-skill-choice-program-trial.md) did it later.
- The assistant that maintains the skills wrote the requests, the expectations and the wording, and counted the results.

The next useful step is to repeat the host runs in a session that sees only these skills, once with the new wording and
once with all 36.
