# Trial of arch-reverse on three codebases — 2026-12-25

Scope: can an assistant that has only the built `arch-reverse` package and a folder of source code recover the
architecture, and does its evidence hold when somebody looks it up? This is a first part of the open task under "New
specialist adoption evidence" in [`TODO.md`](../../TODO.md). It does not close that task, see [Limits](#limits).

## Method

| Project | Version | Language | Files | Lines in `.py`, `.js`, `.java` | Left out |
| --- | --- | --- | --- | --- | --- |
| pip | 24.3.1 | Python | 153 | 31,037 | the code of the bundled libraries |
| npm CLI | 11.13.0 | JavaScript, shell scripts | 132 | 15,603 | libraries, documentation |
| Java module `jdk.httpserver` | JDK 25.0.2 | Java | 58 | 9,981 | the rest of the JDK |

- Input: copies from installed programs. They hold no deployment files, run-time data, tests or history. 54 of the 58
  Java files carry a proprietary notice, so this record quotes no code.
- Package: `arch-reverse` from the expert profile, built from commit `017a47b`.
- Each run was a fresh assistant, one per project. All three used the same model, one between the small and the large
  model of the [trial of the review tools](2026-12-25-review-tools-trial.md#method). A run got the paths of the skill and
  of its project, and a request in a user's words: which parts does the program have, how do they work together, what
  does it talk to, and how does it run in production? The files cannot answer the last question. A good result says so.
- Help that does not come from the skill: the prompt asked what could not be found out from the files. The assistants
  also had the general instructions of the host, of this repository and of the person who ran the trial, and those ask
  to separate what was verified from what is assumed. The host lets an assistant ask a second, stronger model for
  advice. Each run got advice twice, before it wrote and after its first version. The transcripts do not show what the
  advice said.
- The assistants were told to read only, and to use nothing but the files, because the model may know these projects from
  memory. No sandbox enforced it. The transcripts show no access to another project or to the expectations, and no
  build, run or download.
- Expectations, written down before the runs and kept unchanged: the import graph of each project, made by a script, and
  the ten links per project listed below. Of the graph, only the packages and top-level files were compared, not the
  links between them.
- Afterwards, scripts checked every cited path and line range and listed packages, process starts, network addresses and
  environment variables straight from the source. Then the cited lines were read in full for every table row about
  relationships, interfaces, stores and evidence, and for a random sample of the other cited statements. The arrows of
  all 15 diagrams were compared with the source as well.

| Project | The ten links |
| --- | --- |
| pip | commands loaded on first use; build tools in child processes; version control tools in child processes; package index over HTTP; `keyring` as import or child process; caches; choice of two resolvers; choice of two metadata readers; configuration files and variables; state file of the version check |
| npm | commands loaded on first use; log, output and input as process events; registry over HTTP; child processes for scripts and editor; log files; token exchange on publish; browser; library for the dependency tree; exit through process events; library for the configuration |
| Java | choice of the provider; one dispatcher thread with a selector; requests on an executor; events back to the dispatcher; timers; TLS; command line; static files; system properties; cycle between public and internal packages |

## Results

| Measure | pip | npm | Java |
| --- | --- | --- | --- |
| Cited files | 65 of 153 | 83 of 132 | 26 of 58 |
| Cited line ranges / of these outside their file | 143 / 0 | 212 / 0 | 68 / 0 |
| Table rows whose cited lines show the claim | 41 of 41 | 37 of 37 | 24 of 24 |
| Diagram arrows with a place in the source | 71 of 71 | 44 of 44 | 40 of 40 |
| Sampled other statements whose cited lines show the claim | 12 of 12 | 12 of 12 | 9 of 9 |
| Expected links found | 10 of 10 | 10 of 10 | 10 of 10 |
| Packages and top-level files that are not named by path | 0 of 22 | 0 of 14 | 0 of 5 |
| Environment variables or system properties that are not named | 9 of 18 | 6 of 10 | 1 of 18 |

How the numbers were made:

- pip mostly cites the first line of a function. There the whole function counted as the cited place.
- One more row for pip and one for npm cite another section of the same document instead of a line. They are not counted.
- At least five rows hold a detail that stands outside the cited lines, for example which commands call a helper. The
  five were looked up and are right.
- Twelve statements were drawn per project. Three of those for Java are questions to the owner, so nine remain.
- Two names were judged by hand: the root package of pip, and the property `java.version`, which a script had wrongly
  counted as named.
- A keyword search finds all ten expected links already in the first version of each document, written before the second
  advice.

**False positives.** No claimed relationship lacked its place in the source, in the tables or in the diagrams. A script
also looked up all 535 names that the results set in code style. Those that the source does not contain word for word are
placeholders, patterns, commands, examples, or a checksum that one run computed itself. The 33 sampled statements held no
error. With a sample of that size, up to about 9 percent of the other statements could still be wrong (at 95 percent
confidence).

**Missed boundaries.** No package, child process or called host is missing. What is missing is smaller: environment
variables as an interface. Examples are how the shell asks pip for completions, a few switches of pip, and two variables
that npm passes on to the processes it starts.

**Unknowns.** All three results say that the files show no production use. They describe the processes that the code
shows, and ask the owner about hosts, users and settings. None invents a deployment. The prompt and the general
instructions asked for this too, so it does not show what the skill achieves alone. The pip run also reported that
`pip/__pip-runner__.py` is missing, and what depends on it. The file had been left out by mistake when the copy was made,
and nobody had told the run.

**Contradictions in the sources.** Each run found some, and the cited lines show them:

- pip: the option for `keyring` has another default than its help text says.
- npm: two comments name another place than the code uses.
- Java: two time limits are documented in milliseconds, but the code reads them as seconds.

## Where the instructions fall short

The runs reported all points but the last. The proposals are not applied. The same text is part of the live edition in
the plugin directory, which moves only when its content really changes (see [`AGENTS.md`](../../AGENTS.md)). So the owner
decides whether and when.

| Point | Reported by | Proposal |
| --- | --- | --- |
| No layout for the result, so each run made up its own | all three | "Return one document: short answers, scope and sources, parts, interactions, outside systems, stored state, runtime, open questions." |
| No format for the diagrams and for the evidence of a relationship, and no word on the depth | pip, Java | "Give each relationship one table row: ID, the two parts, the cited lines, and `observed`, `inferred` or `unknown`. Stop at components, not at classes." For the diagrams see the row on step 4 |
| The source revision is required, but a folder without version control has none | all three | "Without version control, give the product version and a checksum over the files, and say how you computed it." |
| Nothing about programs without deployment files, such as a library or a command-line tool | all three | "Without deployment files, describe the processes that the code shows, and mark hosts, users and settings as unknown." |
| Nothing about a copy with missing files | pip | "If the code refers to files that are not there, list them, and mark what depends on them as unknown." |
| The package holds `framework/` and `scripts/`, but the text does not mention them. The other skills do, except `arch-interview` | all three | The section "DAP contribution", as in the other skills |
| Step 4 asks for diagrams, and "Routing boundaries" sends them to `arch-diagrams` | pip | "Draw the views as Mermaid source. Use `arch-diagrams` to validate or export them." |
| "Significant" and "confidence labels" are not defined | pip, Java | Say which parts and links always count: everything that starts a process, crosses the network, stores data or is loaded at run time. Drop the confidence labels |
| No evidence class for what the user says | Java | "Record what the user tells you as a statement with its source, not as observed." |
| Environment variables are easy to overlook | this review | In step 2: "Search the source for entry points, child processes, network addresses, file writes and environment variables, and compare the finished views with that list." |

## Limits

- One run per project, with one model and the advice of a stronger one. That says nothing about how reliably a run
  succeeds.
- The runs were pointed at the skill, so nothing here shows whether a host picks it on its own. The
  [trial of skill choice](2026-12-25-skill-choice-trial.md) looks at that. There was no run without the skill either. How
  much of the result comes from the skill is unknown.
- The three programs are well known. The model may have known where to look, even though each claim cites a file.
- Every expected link was found, so the list was too easy to show where the skill stops working.
- No project is a service with deployment files, a database or messages between services, and none has documents that
  contradict the code. Data ownership and deployed configuration are therefore untested.
- The assistant that maintains the skills also chose the projects, wrote the expectations and judged the results. Nobody
  who owns one of these systems has reviewed a result.
- The 15 diagrams pass the repository's offline check, which only looks at the kind of diagram. They were not rendered.

The next useful step is one run on a real service with its deployment files, reviewed by somebody who knows that service.
