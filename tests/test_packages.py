"""Validate release contents from isolated locations, not source-root assumptions."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from dap_fixture import ROOT, make_project
from test_skills import validate_skill, discover_skills, is_shared, resource_paths
from build_packages import build, PUBLIC, review_tool_sources
from build_plugin import generate, remove_passages, reword_entries, strip_scripts
from review_fixture import load as load_review, outcomes
from unittest.mock import patch

# The review tools a package carries: the scripts, the schemas, the core catalog, its checks and the workflow.
REVIEW_TOOLS = frozenset(
    [f"scripts/review_{name}.py" for name in ("catalog", "design", "documents", "profile")]
    + [f"review-catalog/{path.name}" for path in (ROOT / "review-catalog").glob("*.schema.json")]
    + ["review-catalog/workflow.md", "review-catalog/catalogs/core.catalog.json", "review-catalog/checks/core.checks.json"])
REVIEW_EXPERTS = ("arch-review", "arch-orchestrator", "arch-fitness", "arch-governance")
START, END = "<!-- needs-scripts:start -->", "<!-- needs-scripts:end -->"


def review_tools_in(package):
    """Return the relative paths of every review tool that a package holds, and nothing else of the review catalog."""
    found = set()
    for path in package.rglob("*"):
        relative = path.relative_to(package).as_posix()
        if path.is_file() and (relative.startswith("review-catalog/") or re.fullmatch(r"scripts/review_\w+\.py", relative)):
            found.add(relative)
    return found


def review_pointers(package):
    """Return (document, pointer) pairs for every review pointer in the Markdown of a package."""
    pairs = []
    for document in package.rglob("*.md"):
        for path in resource_paths(document.read_text(encoding="utf-8")):
            if path.startswith(("review-catalog/", "scripts/review_")):
                pairs.append((document.relative_to(package).as_posix(), path))
    return pairs


class PackageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="architecture-packages-")
        cls.root = Path(cls.temp.name)
        cls.output = cls.root / "default"
        build(cls.output)
        cls.project = make_project(cls.root / "project")

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_default_has_exactly_three_discoverable_skills(self):
        entries = list(self.output.rglob("SKILL.md"))
        self.assertEqual({p.parent.name for p in entries}, set(PUBLIC))
        self.assertEqual(len(entries), 3)

    def test_bundled_modules_and_all_local_resources_resolve(self):
        for name in PUBLIC:
            package = self.output / name
            catalog = json.loads((package / "package-catalog.json").read_text())
            self.assertEqual(len(catalog), len(discover_skills(ROOT / "skills")) - 1)
            self.assertIn("arch-diagrams", catalog)
            self.assertTrue((package / catalog["arch-diagrams"]["instructions"]).is_file())
            for other, entry in catalog.items():
                self.assertTrue((package / entry["instructions"]).is_file(), other)
                self.assertFalse((package / entry["resource_root"] / "SKILL.md").exists())
                module_root = package / entry["resource_root"]
                for document in module_root.rglob("*.md"):
                    for path in resource_paths(document.read_text(encoding="utf-8")):
                        base = package if is_shared(path) else module_root
                        self.assertTrue((base / path).exists() or (document.parent / path).exists(),
                                        f"{name}/{other}/{document.name}: {path}")

    def test_isolated_runtime_from_unrelated_working_directory(self):
        package = self.output / "arch-evaluate"
        run = subprocess.run([sys.executable, str(package / "scripts/dap_validate.py"), str(self.project)],
                             cwd=self.root, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr + run.stdout)
        self.assertTrue(json.loads(run.stdout)["gate"]["ready"])

    def test_bundled_decision_helper_from_unrelated_directory(self):
        helper = self.output / "arch-orchestrator/references/specialists/arch-decision/scripts/validate_math.py"
        run = subprocess.run([sys.executable, str(helper), str(ROOT / "tests/test-dar.md")],
                             cwd=self.root, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

    def test_public_package_lifecycle_preserves_history_and_detects_changed_baseline(self):
        # Real packaged CLI execution on synthetic evidence; no host/model is invoked.
        from dap.snapshot import Snapshot
        project = make_project(self.root / 'lifecycle')
        author = self.output / 'arch-orchestrator'
        evaluator = self.output / 'arch-evaluate'
        def execute(package, script, *args, code=0):
            result = subprocess.run([sys.executable, str(package / 'scripts' / script),
                                     *map(str, args)], cwd=self.root, capture_output=True, text=True)
            self.assertEqual(result.returncode, code, result.stdout + result.stderr)
            return result.stdout
        before = Snapshot(project).manifest
        state = json.loads(execute(author, 'dap_checkpoint.py', project / 'process/state.json',
                                   '--show', '--project', project))
        self.assertEqual(state['revision'], 1)
        self.assertTrue(json.loads(execute(evaluator, 'dap_validate.py', project))['gate']['ready'])
        execute(author, 'dap_rtm.py', project)
        self.assertIn('VER-001', (project / 'evaluations/traceability.md').read_text())
        first = Path(execute(evaluator, 'dap_publish.py', project).strip())
        second = Path(execute(evaluator, 'dap_publish.py', project).strip())
        self.assertNotEqual(first, second)
        archived = {p: p.read_bytes() for p in (first, first.with_suffix('.md'), second, second.with_suffix('.md'))}
        self.assertEqual(Snapshot(project).manifest, before)
        self.assertFalse(json.loads(execute(evaluator, 'dap_manifest.py', project, '--compare', first))['stale'])
        requirements = project / 'requirements.json'
        records = json.loads(requirements.read_text())
        records[0]['statement'] = 'Changed requirement without renewed evidence'
        requirements.write_text(json.dumps(records), encoding='utf-8')
        self.assertTrue(json.loads(execute(evaluator, 'dap_manifest.py', project, '--compare', first))['stale'])
        self.assertFalse(json.loads(execute(evaluator, 'dap_validate.py', project, code=1))['gate']['ready'])
        execute(author, 'dap_checkpoint.py', project / 'process/state.json', '--show', '--project', project, code=2)
        self.assertEqual({p: p.read_bytes() for p in archived}, archived)

    def test_manifest_covers_every_shipped_file(self):
        import hashlib
        for name in PUBLIC:
            package = self.output / name
            manifest = json.loads((package / "package-manifest.json").read_text())
            shipped = {p.relative_to(package).as_posix() for p in package.rglob("*") if p.is_file()
                       and p.name != "package-manifest.json" and "__pycache__" not in p.parts}
            self.assertEqual(set(manifest["files"]), shipped)
            for relative, digest in manifest["files"].items():
                self.assertEqual(hashlib.sha256((package / relative).read_bytes()).hexdigest(), digest)

    def test_expert_profile_and_selected_specialist(self):
        destination = self.root / "expert"
        skill_count = len(discover_skills(ROOT / "skills"))
        self.assertEqual(len(build(destination, "expert")), skill_count)
        self.assertEqual(len(list(destination.rglob("SKILL.md"))), skill_count)
        single = self.root / "single"
        self.assertEqual(build(single, "expert", ["arch-api"]), ["arch-api"])
        self.assertEqual(validate_skill(single / "arch-api"), [])

    def test_existing_destination_is_not_overwritten(self):
        with self.assertRaises(ValueError):
            build(self.output)

    def test_every_package_includes_the_repository_license(self):
        for name in PUBLIC:
            self.assertEqual((self.output / name / 'LICENSE').read_bytes(), (ROOT / 'LICENSE').read_bytes())

    def test_source_nested_output_is_rejected_before_creating_it(self):
        for folder in ('skills', 'framework', 'scripts', 'review-catalog'):
            destination = ROOT / folder / 'review-test-output'
            with self.subTest(folder=folder), self.assertRaisesRegex(ValueError, 'source'):
                build(destination)
            self.assertFalse(destination.exists())

    def test_missing_source_entry_is_rejected_before_output(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'skills/arch-missing').mkdir(parents=True)
            with patch('build_packages.ROOT', root), self.assertRaisesRegex(ValueError, 'SKILL.md'):
                build(root / 'output', 'expert')
            self.assertFalse((root / 'output').exists())
            with patch('build_packages.ROOT', root), self.assertRaisesRegex(ValueError, 'public source'):
                build(root / 'output')
            self.assertFalse((root / 'output').exists())


class StructuralRegressionTests(unittest.TestCase):
    def test_description_length_boundary(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / 'arch-small'
            root.mkdir()
            for length in (1024, 1025):
                (root / 'SKILL.md').write_text('---\nname: arch-small\ndescription: ' + 'x' * length + '\n---\n# Skill\n')
                self.assertEqual(bool(validate_skill(root)), length > 1024)

    def test_short_valid_skill_does_not_require_padding_or_empty_directories(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "arch-small"
            root.mkdir()
            (root / "SKILL.md").write_text("---\nname: arch-small\ndescription: Review a bounded contract.\n---\n# Contract review\nInspect the contract and report evidenced findings.\n")
            self.assertEqual(validate_skill(root), [])
            (root / "SKILL.md").write_text("---\nname: ''\ndescription: ''\n---\n# Invalid\n")
            self.assertTrue(validate_skill(root))

    def test_missing_entry_is_discovered_and_inline_resource_is_checked(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "arch-missing"
            root.mkdir()
            self.assertEqual(discover_skills(Path(directory)), ["arch-missing"])
            self.assertTrue(validate_skill(root))
            (root / "SKILL.md").write_text("---\nname: arch-missing\ndescription: Review a contract.\n---\nRead `references/absent.md`.\n")
            self.assertTrue(any("absent.md" in x for x in validate_skill(root)))


class ReviewToolPackageTests(unittest.TestCase):
    """The review tools ship exactly with the packages that name them, and run from any working directory."""

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="review-packages-")
        cls.root = Path(cls.temp.name)
        cls.default = cls.root / "default"
        build(cls.default)
        cls.experts = cls.root / "experts"
        cls.expert_names = build(cls.experts, "expert", ["arch-api", *REVIEW_EXPERTS])

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_tool_list_matches_the_canonical_sources(self):
        self.assertEqual({p.relative_to(ROOT).as_posix() for p in review_tool_sources()}, REVIEW_TOOLS)

    def test_every_default_package_has_the_tools_and_nothing_else_of_the_catalog(self):
        for name in PUBLIC:
            with self.subTest(package=name):
                self.assertEqual(review_tools_in(self.default / name), REVIEW_TOOLS)

    def test_expert_packages_follow_what_they_name(self):
        for name in REVIEW_EXPERTS:
            with self.subTest(package=name):
                self.assertEqual(review_tools_in(self.experts / name), REVIEW_TOOLS)
        self.assertEqual(review_tools_in(self.experts / "arch-api"), set())
        self.assertFalse((self.experts / "arch-api" / "review-catalog").exists())

    def test_every_review_pointer_of_the_packaged_skills_resolves(self):
        for name in REVIEW_EXPERTS:
            pairs = review_pointers(self.experts / name)
            with self.subTest(package=name):
                self.assertTrue(pairs)
                for document, pointer in pairs:
                    self.assertTrue((self.experts / name / pointer).is_file(), f"{name}/{document}: {pointer}")

    def test_manifest_lists_the_review_tools(self):
        for name in PUBLIC:
            manifest = json.loads((self.default / name / "package-manifest.json").read_text(encoding="utf-8"))
            self.assertTrue(REVIEW_TOOLS <= set(manifest["files"]), name)

    def test_packaged_review_matches_source_from_unrelated_directory(self):
        documents = load_review("modular-monolith")
        folder = self.root / "review"
        folder.mkdir()
        inputs = {"organization": documents["organization"], "scoped": documents["scoped"],
                  "exceptions": documents["exceptions"], "request": documents["request"],
                  "assessment": documents["assessment"], "dispositions": documents["dispositions"]}
        for key, value in inputs.items():
            (folder / f"{key}.json").write_text(json.dumps(value, indent=2), encoding="utf-8")
        (folder / "catalog.json").write_text(json.dumps(documents["catalogs"][0], indent=2), encoding="utf-8")
        for relative, data in documents["files"].items():
            (folder / "submission" / relative).parent.mkdir(parents=True, exist_ok=True)
            (folder / "submission" / relative).write_bytes(data)
        reports = {label: self.review_with(base, folder, label) for label, base in
                   (("source", ROOT), ("packaged", self.default / "arch-review"))}
        self.assertEqual(reports["packaged"][0], reports["source"][0])
        self.assertEqual(reports["packaged"][1], reports["source"][1])
        self.assertIn(reports["source"][0], (0, 3, 4))
        self.assertEqual(outcomes(json.loads(reports["packaged"][1])), documents["expected"]["outcomes"])

    def review_with(self, base, folder, label):
        """Resolve and evaluate the fixture with the scripts of one tree, run from an unrelated directory."""
        scripts, out = base / "scripts", folder / label
        out.mkdir()
        def run(script, *args):
            return subprocess.run([sys.executable, str(scripts / script), *map(str, args)], cwd=self.root,
                                  capture_output=True, text=True)
        resolved = run("review_profile.py", "resolve", "--organization", folder / "organization.json",
                       "--scoped", folder / "scoped.json", "--exceptions", folder / "exceptions.json",
                       "--request", folder / "request.json", "--catalog", folder / "catalog.json",
                       "--output", out / "snapshot.json")
        self.assertEqual(resolved.returncode, 0, resolved.stdout + resolved.stderr)
        evaluated = run("review_design.py", "evaluate", "--snapshot", out / "snapshot.json",
                        "--submission", folder / "submission", "--assessment", folder / "assessment.json",
                        "--dispositions", folder / "dispositions.json", "--output", out / "report.json")
        self.assertIn(evaluated.returncode, (0, 3, 4), evaluated.stdout + evaluated.stderr)
        return evaluated.returncode, (out / "report.json").read_bytes()


class PassageAndStripTests(unittest.TestCase):
    """The script-free edition removes needs-scripts passages exactly and refuses malformed markers."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="passage-")
        self.directory = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def write(self, text, name="SKILL.md"):
        path = self.directory / name
        path.write_bytes(text.encode("utf-8"))
        return path

    def test_removal_restores_the_text_before_the_passage_was_inserted(self):
        before = "Intro.\n\n## Step\n\nBody.\n"
        inserted = "Intro.\n\n" + START + "\nAdded for scripts.\n" + END + "\n\n## Step\n\nBody.\n"
        path = self.write(inserted)
        remove_passages(path)
        self.assertEqual(path.read_bytes().decode("utf-8"), before)

    def test_removal_keeps_line_endings_and_several_passages(self):
        before = "A.\r\n\r\n## B\r\n\r\nC.\r\n"
        inserted = "A.\r\n\r\n" + START + "\r\nOne.\r\n" + END + "\r\n\r\n## B\r\n\r\n" + START + "\r\nTwo.\r\n" + END + "\r\n\r\nC.\r\n"
        path = self.write(inserted)
        remove_passages(path)
        self.assertEqual(path.read_bytes().decode("utf-8"), before)

    def test_malformed_markers_stop_with_the_file_name(self):
        cases = {"start without end": (START + "\nOpen.\n", "has no end"),
                 "end without start": ("Text.\n" + END + "\n", "has no start"),
                 "nested start": (START + "\n" + START + "\nInner.\n" + END + "\n" + END + "\n", "nested")}
        for label, (text, reason) in cases.items():
            with self.subTest(case=label):
                path = self.write(text)
                with self.assertRaisesRegex(ValueError, f"SKILL.md.*{reason}"):
                    remove_passages(path)
                self.assertEqual(path.read_bytes().decode("utf-8"), text)

    def test_strip_scripts_removes_tools_passages_and_helpers_from_a_package(self):
        package = self.directory / "arch-review"
        build(self.directory / "source", "expert", ["arch-review"])
        shutil.copytree(self.directory / "source" / "arch-review", package)
        strip_scripts(package)
        self.assertFalse((package / "review-catalog").exists())
        self.assertFalse(list((package / "scripts").glob("review_*.py")) if (package / "scripts").exists() else [])
        for path in package.rglob("*.md"):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn(START, text, path)
            self.assertNotIn(END, text, path)
            self.assertNotIn("review-catalog/", text, path)
            self.assertNotIn("scripts/review_", text, path)


ORCHESTRATOR_LIVE_DESCRIPTION = (
    'description: "Interview stakeholders, create solution architectures, or update existing baselines. '
    'Use for end-to-end or multi-domain architecture, modernization and migration. Unspecified architecture '
    'goals start with a requirements interview; focused artifact requests route to the relevant specialist, '
    'including arch-diagrams for diagram-first work. Route process audits to arch-evaluate and design-quality '
    'reviews to arch-review."')
ARCH_REVIEW_LIVE_DESCRIPTION = (
    'description: "Review architecture design fitness across patterns, quality attributes, trade-offs, risks and '
    'technical debt. Use for architecture reviews, design reviews, board assessments, quality-attribute analysis '
    'and specialist review routing, including focused diagram consistency reviews through arch-diagrams. Use '
    'arch-evaluate for Deterministic Architecture Process completeness and artifact evidence."')
# The live directory edition keeps the earlier description of each reworded entry point.
LIVE_DESCRIPTIONS = {"arch-orchestrator": ORCHESTRATOR_LIVE_DESCRIPTION, "arch-review": ARCH_REVIEW_LIVE_DESCRIPTION}


class EntryDescriptionTests(unittest.TestCase):
    """The full plugin carries the source description of arch-orchestrator; the live directory edition keeps the earlier one."""

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="entry-description-")
        cls.root = Path(cls.temp.name)
        cls.full = cls.root / "arch-skills"
        cls.directory = cls.root / "solution-architecture-skills"
        generate(cls.full, "arch-skills")
        generate(cls.directory, "solution-architecture-skills")

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    @staticmethod
    def description_of(skill_file):
        return skill_file.read_text(encoding="utf-8").splitlines()[2]

    def test_full_edition_has_the_source_description(self):
        for name in LIVE_DESCRIPTIONS:
            with self.subTest(skill=name):
                source = self.description_of(ROOT / f"skills/{name}/SKILL.md")
                self.assertEqual(self.description_of(self.full / f"skills/{name}/SKILL.md"), source)

    def test_directory_edition_keeps_the_earlier_description(self):
        for name, live in LIVE_DESCRIPTIONS.items():
            with self.subTest(skill=name):
                self.assertEqual(self.description_of(self.directory / f"skills/{name}/SKILL.md"), live)

    def test_rewording_refuses_a_missing_phrase_and_names_the_skill(self):
        with tempfile.TemporaryDirectory() as temp:
            skills = Path(temp)
            (skills / "arch-orchestrator").mkdir()
            (skills / "arch-orchestrator/SKILL.md").write_text("---\ndescription: \"Other text.\"\n---\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "arch-orchestrator"):
                reword_entries(skills)

    def test_rewording_refuses_a_phrase_that_occurs_twice_and_names_the_skill(self):
        source = self.description_of(ROOT / "skills/arch-orchestrator/SKILL.md")
        with tempfile.TemporaryDirectory() as temp:
            skills = Path(temp)
            (skills / "arch-orchestrator").mkdir()
            (skills / "arch-orchestrator/SKILL.md").write_text(f"---\n{source}\n{source}\n---\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "arch-orchestrator"):
                reword_entries(skills)


class CommittedPluginTests(unittest.TestCase):
    """The committed full plugin carries the review tools in each of its three skills."""

    def test_committed_plugin_ships_the_review_tools_in_all_three_skills(self):
        for name in PUBLIC:
            with self.subTest(skill=name):
                self.assertTrue(REVIEW_TOOLS <= review_tools_in(ROOT / "plugins/arch-skills/skills" / name))


if __name__ == "__main__":
    unittest.main()
