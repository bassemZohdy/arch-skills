#!/usr/bin/env python3
"""Generate the installable plugins from the built default packages.

Two editions are generated:

- arch-skills, in plugins/arch-skills: the full plugin (three skills, bundled Python helpers),
  the bundle every agent platform installs.
- solution-architecture-skills, in directory/claude/solution-architecture-skills: a script-free
  edition for the Claude plugin directory, which accepts only text, JSON, YAML and image files
  from unverified organizations. It omits arch-evaluate, whose core is the deterministic scripts,
  and carries the listing links and icon that directory reads.

The plugins ship the built default packages, not the source skills: shared framework
files and specialist modules are added by scripts/build_packages.py.
Use --check in CI to fail when a committed plugin differs from a fresh build.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_packages  # noqa: E402

ROOT = build_packages.ROOT
PLUGINS = ROOT / "plugins"
DIRECTORY = ROOT / "directory" / "claude"  # the Claude plugin directory edition (the listing at claude.ai)
PLUGIN_VERSION = "0.5.2"  # bump on every change to a generated plugin; Codex caches installs by it
# The directory edition has its own version. The Claude plugin directory refuses any text change to a
# live plugin automatically (a version bump alone counts), so bump this only when that edition's content
# really changes, and expect an appeal. Rebuilding the full plugin must not move it.
DIRECTORY_VERSION = "0.3.0"
REPO = "https://github.com/bassemZohdy/arch-skills"
EDITIONS = {
    "arch-skills": {
        "skills": None,  # all default entry points
        "strip_scripts": False,
        "slim": False,
        "links": True,
        "readme": "assets/plugin-readme.md",
        "description": ("Software architecture skills: end-to-end architecture design orchestration, "
                        "process evaluation, and design review with 30+ bundled specialist modules "
                        "(patterns, quality attributes, security, data, integration, decisions, diagrams)."),
    },
    "solution-architecture-skills": {
        "skills": ("arch-orchestrator", "arch-review"),
        "strip_scripts": True,
        "slim": True,  # one shared specialist library, instructions only (the directory caps a plugin's text at 500 KiB)
        "links": False,  # no web addresses in the text; the Claude manifest alone gets the listing link fields
        "version": DIRECTORY_VERSION,
        "directory": True,  # written to directory/claude/<name> with the listing links and icon
        "readme": "assets/plugin-readme-directory.md",
        "description": ("Interview stakeholders, create or update a solution architecture, and review design "
                        "quality with 30+ bundled specialist modules (patterns, quality attributes, security, "
                        "data, integration, decisions, diagrams). Instructions only; no scripts."),
    },
}
NOTICE = """
## Script-free edition

This edition ships without the Python helper scripts (`scripts/dap*.py`, `validate_math.py`)
because the plugin directory accepts only text, JSON, YAML and image files. Never run,
simulate or claim a deterministic check. Where an instruction names a helper script, do the
check by hand, label the result provisional, and tell the user that the full `arch-skills`
plugin from the arch-skills repository bundles the scripts.

Diagram templates (`*-templates/*.mmd`, `.puml`, `.drawio`) ship with an added `.txt` suffix for
the same reason. Drop the `.txt` suffix when you save a template into the user's project.

Specialist modules ship their instructions only. The specialist library is stored once, in the
`arch-orchestrator` skill, and `package-catalog.json` gives the path of each instruction file.
Where an instruction names one of its own reference or asset files and that file is missing,
work from the instruction text, label the result provisional, and say that the full
`arch-skills` plugin bundles the reference files.
"""


LISTING_LINKS = {  # read once by the Claude plugin directory when a listing is created
    "homepage": REPO,
    "repository": REPO,
    "documentationUrl": REPO + "#readme",
    "supportUrl": REPO + "/issues",
    "privacyPolicyUrl": REPO + "/blob/main/PRIVACY.md",
}


def out_dir(name: str) -> Path:
    return (DIRECTORY if EDITIONS[name].get("directory") else PLUGINS) / name


def manifest(name, description, codex, links=True, listing=False, version=PLUGIN_VERSION):
    data = {
        "name": name,
        "version": version,
        "description": description,
        "author": {"name": "Bassem Zohdy"},
        "license": "MIT",
        "keywords": ["architecture", "design-review", "adr", "agent-skills"],
    }
    if links:
        order = ("name", "version", "description", "author", "homepage", "repository", "license", "keywords")
        data = {k: v for k, v in {**data, "homepage": REPO, "repository": REPO}.items()}
        data = {k: data[k] for k in order}
    if listing:
        data.update(LISTING_LINKS)
    if codex:
        data["skills"] = "./skills/"
    return json.dumps(data, indent=2) + "\n"


PASSAGE_START = "<!-- needs-scripts:start -->"
PASSAGE_END = "<!-- needs-scripts:end -->"
TEMPLATE_SUFFIXES = (".mmd", ".puml", ".drawio")
TEMPLATE_REFERENCE = re.compile(rb"(-templates/[\w.-]+?\.(?:mmd|puml|drawio))(?!\.txt)")


def remove_passages(path: Path) -> None:
    """Remove each needs-scripts passage with its two marker lines and the blank line after it.

    Raises:
        ValueError: When a start has no end, an end has no start, or a passage is nested. The message names the file.
    """
    lines = path.read_bytes().decode("utf-8").splitlines(keepends=True)
    kept, open_at, after_end = [], None, False
    for number, line in enumerate(lines, 1):
        marker = line.strip()
        if marker == PASSAGE_START:
            if open_at is not None:
                raise ValueError(f"{path}: nested {PASSAGE_START} at line {number}")
            open_at, after_end = number, False
        elif marker == PASSAGE_END:
            if open_at is None:
                raise ValueError(f"{path}: {PASSAGE_END} at line {number} has no start")
            open_at, after_end = None, True
        elif open_at is None and after_end and not marker:
            after_end = False  # the blank line that followed the passage
        elif open_at is None:
            after_end = False
            kept.append(line)
    if open_at is not None:
        raise ValueError(f"{path}: {PASSAGE_START} at line {open_at} has no end")
    updated = "".join(kept).encode("utf-8")
    if updated != path.read_bytes():
        path.write_bytes(updated)


def strip_scripts(package: Path) -> None:
    """Remove executable helpers and the review catalog, annotate SKILL.md and rewrite the package manifest to match."""
    for path in sorted(package.rglob("*.md")):
        remove_passages(path)  # before the notice is appended, so the text returns to its pre-passage form
    catalog = package / build_packages.REVIEW_CATALOG
    if catalog.exists():
        shutil.rmtree(catalog)
    for path in sorted(package.rglob("*"), reverse=True):
        if path.is_file() and (path.suffix == ".py" or path.name == "requirements.txt"):
            path.unlink()
        elif path.is_dir() and not any(path.iterdir()):
            path.rmdir()
    # The directory accepts only Markdown, text, JSON, YAML and images, so diagram templates become .txt.
    for path in sorted(package.rglob("*")):
        if path.is_file() and path.suffix in TEMPLATE_SUFFIXES:
            path.rename(path.with_name(path.name + ".txt"))
    for path in sorted(package.rglob("*")):
        if path.is_file() and path.suffix in (".md", ".yaml", ".yml") or path.is_file() and path.suffix == ".json" and path.name != "package-manifest.json":
            text = path.read_bytes()
            updated = TEMPLATE_REFERENCE.sub(rb"\1.txt", text)
            if updated != text:
                path.write_bytes(updated)
    entry = package / "SKILL.md"
    entry.write_bytes(entry.read_bytes().rstrip(b"\n") + b"\n" + NOTICE.encode("utf-8"))
    rewrite_package_manifest(package)


def rewrite_package_manifest(package: Path) -> None:
    manifest_path = package / "package-manifest.json"
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    data["files"] = {p.relative_to(package).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                     for p in sorted(package.rglob("*"), key=lambda q: q.relative_to(package).as_posix())
                     if p.is_file() and p != manifest_path}
    manifest_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")


LIBRARY_HOLDER = "arch-orchestrator"


# The directory's text check reads package-manager names and shell commands as install steps, so the
# directory edition words these tool-specific examples generically. The full edition keeps them.
DIRECTORY_REWORDS = {
    "arch-devops": (("Maven, npm, Docker", "Maven, Node package tooling, container builds"),),
    "arch-event": (
        ("Pin the versions the toolchain supports.", "Record which versions your tools support."),
        ("**Additive changes** — Add new fields", "**Additive changes** — New optional fields"),
    ),
    "arch-fitness": (
        ("npm audit --audit-level=high", "run the dependency audit at high severity"),
        ("Snyk, Trivy, npm audit", "Snyk, Trivy, a package auditor"),
        ('run: ./gradlew test --tests "*ArchitectureTest*"', "run: execute the architecture test suite"),
        ("run: ./gradlew dependencyCheck", "run: execute the dependency rule check"),
        ("run: ./gradlew benchmark", "run: execute the benchmark suite"),
    ),
}


# Entry-point descriptions. The Claude plugin directory refuses text changes to a live plugin, so the
# live edition keeps the earlier wording of this changed part (the pair maps source text to live text).
# When that edition is next updated on purpose, delete this mapping, reword_entries and their tests.
ENTRY_REWORDS = {
    "arch-orchestrator": (
        ("Also use for a single architecture task, which it routes to the relevant specialist: recover the "
         "architecture of an existing system from its code or deployment files, write architecture documentation "
         "or ADRs, draw architecture diagrams, or draft governance rules for architecture decisions. Unspecified "
         "architecture goals start with a requirements interview.",
         "Unspecified architecture goals start with a requirements interview; focused artifact requests route to "
         "the relevant specialist, including arch-diagrams for diagram-first work."),
    ),
    "arch-review": (
        (" Also use when someone asks in plain words how good the design of a system is: where it will break or "
         "stop scaling, what its weak points are, whether it is safe to build, or what to fix first.",
         ""),
    ),
}


def replace_once(text: str, pairs, label: str) -> str:
    """Replace each (expected, replacement) pair in text; every expected text must occur exactly once.

    Args:
        text: The document to reword.
        pairs: Sequence of (expected, replacement) strings, applied in order.
        label: The skill or specialist name, used in the error message.

    Returns:
        The reworded text.

    Raises:
        ValueError: When an expected text is missing or occurs more than once, so no other text ships silently.
    """
    for expected, replacement in pairs:
        found = text.count(expected)
        if found != 1:
            raise ValueError(f"{label}: expected text found {found} times, not once: {expected[:60]!r}")
        text = text.replace(expected, replacement)
    return text


def reword_for_directory(library: Path) -> None:
    for name, pairs in DIRECTORY_REWORDS.items():
        path = library / name / "instructions.md"
        path.write_text(replace_once(path.read_text(encoding="utf-8"), pairs, name), encoding="utf-8", newline="\n")


def reword_entries(skills_dir: Path) -> None:
    """Reword the entry-point SKILL.md files of the live edition as ENTRY_REWORDS gives them."""
    for name, pairs in ENTRY_REWORDS.items():
        path = skills_dir / name / "SKILL.md"
        path.write_text(replace_once(path.read_text(encoding="utf-8"), pairs, name), encoding="utf-8", newline="\n")


def slim_specialists(skills_dir: Path) -> None:
    """Keep one specialist library (instructions only) in LIBRARY_HOLDER; the other skills point at it."""
    holder = skills_dir / LIBRARY_HOLDER
    for module in sorted((holder / "references/specialists").iterdir()):
        for item in sorted(module.iterdir()):
            if item.name == "instructions.md":
                continue
            shutil.rmtree(item) if item.is_dir() else item.unlink()
    reword_for_directory(holder / "references/specialists")
    catalog = json.loads((holder / "package-catalog.json").read_text(encoding="utf-8"))
    for entry in catalog.values():
        entry.pop("resource_root", None)
    # A specialist that ships as a skill of its own is not copied into the library a second time.
    for name in sorted(catalog):
        if name != LIBRARY_HOLDER and (skills_dir / name).is_dir():
            shutil.rmtree(holder / "references/specialists" / name)
            catalog[name] = {"instructions": f"../{name}/SKILL.md"}
    (holder / "package-catalog.json").write_text(json.dumps(catalog, indent=2) + "\n", encoding="utf-8", newline="\n")
    reword_entries(skills_dir)  # before the manifests are rewritten, so their hashes match the live text
    for skill in sorted(p for p in skills_dir.iterdir() if p.is_dir() and p.name != LIBRARY_HOLDER):
        shutil.rmtree(skill / "references/specialists")
        # The framework contract lives once, in LIBRARY_HOLDER; other skills point at it.
        shutil.rmtree(skill / "framework")
        entry = skill / "SKILL.md"
        text = entry.read_text(encoding="utf-8")
        text = text.replace("read `framework/contribution-contract.md` from that package root",
                            f"read `../{LIBRARY_HOLDER}/framework/contribution-contract.md`")
        entry.write_text(text, encoding="utf-8", newline="\n")
        listed = json.loads((skill / "package-catalog.json").read_text(encoding="utf-8"))
        shared = {name: {"instructions": (f"../{name}/SKILL.md" if (skills_dir / name).is_dir()
                                          else f"../{LIBRARY_HOLDER}/references/specialists/{name}/instructions.md")}
                  for name in listed}
        (skill / "package-catalog.json").write_text(json.dumps(shared, indent=2) + "\n", encoding="utf-8", newline="\n")
    for skill in sorted(p for p in skills_dir.iterdir() if p.is_dir()):
        rewrite_package_manifest(skill)


def generate(destination: Path, name: str = "arch-skills") -> None:
    edition = EDITIONS[name]
    with tempfile.TemporaryDirectory() as tmp:
        packages = Path(tmp) / "packages"
        names = build_packages.build(packages, "default")
        assert names, "no packages built"
        keep = edition["skills"] or tuple(names)
        (destination / "skills").mkdir(parents=True)
        for skill in keep:
            shutil.copytree(packages / skill, destination / "skills" / skill)
            if edition["strip_scripts"]:
                strip_scripts(destination / "skills" / skill)
        if edition["slim"]:
            slim_specialists(destination / "skills")
    for folder, codex in ((".claude-plugin", False), (".codex-plugin", True)):
        target = destination / folder
        target.mkdir(parents=True)
        listing = bool(edition.get("directory")) and not codex
        (target / "plugin.json").write_text(manifest(name, edition["description"], codex, edition["links"], listing, edition.get("version", PLUGIN_VERSION)), encoding="utf-8", newline="\n")
    if edition.get("directory"):
        # The directory reads the listing icon from .claude-plugin/icon.png once, when the listing is created.
        shutil.copyfile(ROOT / "assets/plugin-icon.png", destination / ".claude-plugin" / "icon.png")
    # The plugin directory requires a README inside the plugin folder.
    shutil.copyfile(ROOT / edition["readme"], destination / "README.md")


def digest(root: Path) -> dict:
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()  # ignore checkout line endings
            for p in sorted(root.rglob("*")) if p.is_file()}


def check(name: str) -> bool:
    plugin_dir = out_dir(name)
    with tempfile.TemporaryDirectory() as tmp:
        fresh = Path(tmp) / name
        generate(fresh, name)
        want, have = digest(fresh), digest(plugin_dir) if plugin_dir.exists() else {}
        changed = sorted(set(want) ^ set(have) | {k for k in want.keys() & have.keys() if want[k] != have[k]})
        detail = []
        for rel in changed[:3]:
            fresh_lines = (fresh / rel).read_text(encoding="utf-8", errors="replace").splitlines() if (fresh / rel).is_file() else []
            kept_lines = (plugin_dir / rel).read_text(encoding="utf-8", errors="replace").splitlines() if (plugin_dir / rel).is_file() else []
            detail += [f"{rel}: {tag} {line}" for tag, lines, other in (("fresh", fresh_lines, kept_lines), ("committed", kept_lines, fresh_lines))
                       for line in lines if line not in other][:4]
    if want != have:
        print(f"{plugin_dir.relative_to(ROOT).as_posix()} is out of date ({len(changed)} files differ, e.g. {changed[:3]}); run python scripts/build_plugin.py")
        print("\n".join(detail))
        return False
    print(f"{plugin_dir.relative_to(ROOT).as_posix()} matches a fresh build")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if a committed plugin differs from a fresh build")
    args = parser.parse_args()
    if args.check:
        results = [check(name) for name in EDITIONS]
        return 0 if all(results) else 1
    for name in EDITIONS:
        plugin_dir = out_dir(name)
        with tempfile.TemporaryDirectory() as tmp:
            fresh = Path(tmp) / name
            try:
                generate(fresh, name)  # a refused build leaves the committed plugin untouched
            except ValueError as exc:
                print(f"plugin build refused: {exc}", file=sys.stderr)
                return 2
            if plugin_dir.exists():
                shutil.rmtree(plugin_dir)  # generated output only; never touches sources
            plugin_dir.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(fresh, plugin_dir)
        print(f"wrote {plugin_dir.relative_to(ROOT)} (version {EDITIONS[name].get('version', PLUGIN_VERSION)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
