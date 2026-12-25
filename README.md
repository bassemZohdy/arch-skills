# Architecture Skills

Portable architecture skills with a small default interface and optional specialist access.
Canonical instructions, references and templates remain host-neutral.

## Four workflows, three public entry points

| Workflow | Entry point | Boundary |
| --- | --- | --- |
| Interview | arch-orchestrator, interview mode | Stop at the requirement/constraint handoff |
| Create | arch-orchestrator, create mode | Develop a new candidate without inventing approval |
| Update | arch-orchestrator, update mode | Preserve history, assess dependency impacts, re-enter affected stages |
| Evaluate | arch-evaluate for process; arch-review for design | Read-only assessment; keep results separate |

The default distribution exposes only those three skills. It bundles the remaining
capabilities as selectively loaded resources, not additional discoverable SKILL.md
entry points. The expert profile exposes all 36 canonical skills, or just selected
specialists. There is one orchestration engine and one canonical source per skill.
The default public entry points can therefore route diagram-first requests to the
bundled `arch-diagrams` specialist without exposing a fourth public entry point.

## Install as a plugin

The repository is a plugin marketplace for Claude Code and Codex. The plugin is
generated from the built default packages (three public entry points, 30+ bundled
specialists) in `plugins/arch-skills/`, so every skill carries its own shared contracts.

~~~sh
# Claude Code
/plugin marketplace add bassemZohdy/arch-skills
/plugin install arch-skills --marketplace bassemZohdy/arch-skills

# Codex (verified on codex-cli 0.167.0)
codex plugin marketplace add bassemZohdy/arch-skills
codex plugin add arch-skills@arch-skills

# Any skills.sh-compatible agent (installs from the built plugin folder, not the source skills)
npx skills add https://github.com/bassemZohdy/arch-skills/tree/main/plugins/arch-skills --skill arch-review
~~~

Do not run `npx skills add bassemZohdy/arch-skills` against the repository root: it lists
the unbuilt source skills, which lack the bundled framework files. Regenerate the plugin with
`python scripts/build_plugin.py` after changing sources; CI fails when it is stale.

## Build and install

Use Python 3.10+ and the declared dependencies:

~~~sh
python -m pip install -r requirements.txt
python scripts/build_packages.py --profile default --output .cache/packages-default
python scripts/build_packages.py --profile expert --skill arch-api --output .cache/packages-api
~~~

Choose a fresh output directory: the builder never deletes or overwrites an existing
destination. Install complete directories from the built output using the host's
native mechanism. Do not install source skill directories directly: shared runtime
and contracts are bundled during the build.

No host detection, provider metadata, model choice or global installation happens.
A default package contains a lightweight specialist catalogue and resource modules;
load only the relevant ones. No universal host-specific hidden flag is required.
See [packaging and compatibility](docs/harness-compatibility.md).

Example requests:

- Interview me for a customer order platform. The orchestrator supplies the
  preparation step, one-question turns or small related question batches,
  prioritized choices and host-native question controls when the host exposes
  them, while reconciling each batch together.
- Interview stakeholders and stop after confirming requirements.
- Create a solution architecture from this brief.
- Update the architecture for this changed residency requirement.
- Evaluate process readiness and design quality, without changing source artifacts.
- Ask the public orchestrator to create a diagram-first C4 or runtime view; it routes
  the focused work to the bundled arch-diagrams specialist and can pass the source to
  arch-doc when the diagram belongs in a broader document.
- Expert installation: use arch-api for a focused contract review.
- Expert installation: use arch-diagrams when the diagram itself is the primary deliverable.

## Architecture discovery specialists

`arch-reverse` reconstructs existing architecture from authorized code and
technical artifacts; `arch-interview` extracts architecture and draft
governance expectations from stakeholder conversations. Both are bundled
specialists in the three-entry default distribution and independent specialist
entry points in the 36-skill expert distribution. `arch-orchestrator` retains
requirements convergence and lifecycle coordination.

[Architecture review profile model](docs/architecture-review-model.md) is a
proposal. Its [review catalog, profile resolver and design-review executor](review-catalog/README.md)
exist as repository tools. The executor turns an assessor's results into a gate and judges no
rule itself. The full plugin bundles them, and
`arch-review`, `arch-orchestrator`, `arch-fitness` and `arch-governance` use them when an
organization provides a profile.

## DAP contracts and validation

The [Deterministic Architecture Process](docs/deterministic-architecture-process.md)
defines the stages, authority rules and evidence requirements. The runtime supports
framework 1.0.0, corrected record schema 2.0.0 and rubric 1.0.0. Prior schema-1
examples are historical fixtures, not ready baselines or transferable approvals.
See [records](framework/records.md) and [current implementation status](docs/dap-implementation-status.md).
For current counts, operating commands, boundaries and status labels, see [project status](docs/project-status.md).

~~~sh
python scripts/check_links.py
python scripts/behavioral.py validate
python tests/test_skills.py
python -m unittest discover -s tests -p "test_*.py" -v
python tests/test_activation.py
~~~

Run the same offline checks together with `./run-tests.ps1` on Windows or
`bash run-tests.sh` on Linux/macOS. Both stop on the first failure and work from
any current directory. GitHub Actions runs these checks and builds both package
profiles on Windows and Linux with Python 3.10 and 3.13 for pushes and pull
requests to `main`.

For a clearly synthetic positive example in a fresh directory:

~~~sh
python tests/dap_fixture.py --output .cache/dap-example
python scripts/dap_validate.py .cache/dap-example
~~~

Generate all seven current workflow fixtures with
`python tests/dap_fixture.py --suite --output .cache/dap-scenarios` in a fresh
directory. They are synthetic inputs for deterministic or optional behavioral
tests, not live-model execution evidence. See the
[adapter contract](docs/dap-adapter-contract.md) and
[real-project migration guide](framework/schema-2-migration.md).

Validator exit codes: 0 ready, 1 blocked/unassessable, 2 CLI error. Semantic
assessments and human identities are supplied evidence, not automatically proven
facts. Live-model scenarios remain optional and are not implied by passing tests.

## Documentation map

| Need | Start here |
| --- | --- |
| Current capabilities, counts and release status | [Project status](docs/project-status.md) |
| DAP stages, records and authority rules | [DAP specification](docs/deterministic-architecture-process.md) and [records](framework/records.md) |
| Package profiles and specialist loading | [Harness compatibility](docs/harness-compatibility.md) |
| Validation levels and host-neutral scenarios | [Skill testing](docs/skill-testing.md) and [test automation](docs/test-automation.md) |
| Per-skill scenario inventory and evidence limits | [Coverage analysis](docs/coverage-analysis.md) |
| Skill ownership and routing boundaries | [Skill boundaries](docs/skill-boundaries.md) |
| Architecture practice routing | [Practice reference](docs/best-practices-master.md) |
| Only unfinished repository work | [TODO](TODO.md) |

## Automated behavioral testing

The scenario runner validates 347 scenarios across all 36 skills without a model.
For live response tests, build the expert packages and configure a compatible
model endpoint; see [test automation](docs/test-automation.md) for commands,
adapter integration, repeat counts, evidence and limits.

GitHub Actions includes a manually triggered, 16-call model smoke suite, a
weekly external-link audit and a weekly
[cited-source freshness audit](docs/test-automation.md#source-freshness-audit)
that files deduplicated issues for broken or outdated sources. Model tests
require endpoint/model variables and an API-key secret when the provider
requires one. They do not run on pull requests.
Offline checks remain the required CI gate; missing model access never counts as
a successful behavioral run.

Diagram sources have a deterministic offline inventory (`python
scripts/check_diagrams.py --output .cache/diagram-static`). A separate manual
workflow installs a pinned Mermaid CLI/browser and uploads rendered SVGs and a
JSON report; static source validation is not rendered-output evidence.

## Skill connections and maintenance

Each skill includes a domain-specific handoff: required context, evidence to
return, and neighboring concerns to reconcile. Related skills are optional
collaborators, not a mandatory chain or authorization to expand the task.

Offline checks validate local Markdown targets/anchors, skill names and resource
reachability, plus decision arithmetic and isolated package execution. For an
explicit online link audit, run `python scripts/check_links.py --external
--output .cache/link-audit.json` on one line. HTTP 404/410 are reported as broken;
403/429, timeouts, non-200 success responses and redirects to another host remain
unverified. A reachable URL does not prove its claims.
See the latest [skill freshness follow-up](docs/audits/2026-11-06-skill-refresh.md) and the
[full skill freshness and validation review](docs/audits/2026-09-24-skill-refresh.md)
for skill-by-skill findings, executed checks and remaining coverage boundaries.

## Repository layout

| Path | Purpose |
| --- | --- |
| skills/ | 36 canonical skill definitions and domain assets |
| framework/ | Versioned schemas, rubric, shared contribution and record contracts |
| scripts/ | Portable packaging, evaluation, graph, checkpoint and publication helpers |
| tests/ | Offline structure, contract, lifecycle and isolated-package tests |
| docs/ | Process specification, audits, boundaries and usage guidance |
| examples/ | Clearly labelled historical schema-1 regression inputs |

The dated [DAP audit](docs/audits/2026-09-20-dap-skill-audit.md) and
[remediation review](docs/audits/2026-09-20-remediation-review.md) preserve
earlier findings. [TODO](TODO.md) distinguishes remaining adoption work.

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE).

## Community

See [CONTRIBUTING](CONTRIBUTING.md) for local checks and package guidance,
[SUPPORT](SUPPORT.md) for questions, [SECURITY](SECURITY.md) for private
vulnerability reports and [CODE_OF_CONDUCT](CODE_OF_CONDUCT.md) for community
expectations.

## Privacy

The skills collect nothing and make no network requests of their own. See the [privacy policy](PRIVACY.md).
