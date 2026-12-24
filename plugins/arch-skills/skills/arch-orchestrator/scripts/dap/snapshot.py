"""Explicit byte snapshots; evaluation never rereads mutable inputs mid-calculation."""
from __future__ import annotations

import bisect
import hashlib
import json
import re
from pathlib import Path

from .contracts import ContractError, FILES, FRAMEWORK
from .persistence import content_hash

BEGIN = "<!-- DAP EVALUATION BEGIN -->"
END = "<!-- DAP EVALUATION END -->"
REQUIRED = set(FILES.values()) | {"architecture.md", "process/config.json", "process/state.json",
    "process/reviews.json", "process/assessment.json", "process/history.jsonl"}
MIN_QUOTE = 12  # shortest verbatim quote accepted as a non-heading text locator


WORD_CHAR = re.compile(r"\w")
QUOTE = re.compile(r"[\"']")


def _id_starts(body):
    """Offsets of each `id=` that a tag may cite: a word boundary before it and a non-empty quoted value."""
    starts = []
    for match in re.finditer(r"id=", body):
        i = match.start()
        if i < 1 or WORD_CHAR.match(body, i - 1) or i + 4 >= len(body):
            continue
        if body[i + 3] in "\"'" and body[i + 4] not in "\"'":
            starts.append(i)
    return starts


def _id_values(body):
    """Id values captured the way the original tag pattern captured them, in one linear pass.

    Within the stretch from a `<` to the next `>`, the greedy pattern keeps only the last valid
    `id=` that starts at least two characters after that `<`. The value runs to the next quote
    character, even across a `>`, and scanning resumes after it. One regex cannot do this
    without rescanning to the next `>` for every `<`, which is quadratic on hostile text.
    """
    starts = _id_starts(body)
    closers = [match.start() for match in re.finditer(">", body)]
    values = []
    pos = 0
    while True:
        opener = body.find("<", pos)
        if opener < 0:
            return values
        after = bisect.bisect_right(closers, opener)
        closer = closers[after] if after < len(closers) else len(body)
        last = bisect.bisect_left(starts, closer) - 1
        if last < 0 or starts[last] < opener + 2:
            pos = closer
            continue
        start = starts[last] + 4
        quote = QUOTE.search(body, start)
        end = quote.start() if quote else len(body)
        values.append(body[start:end])
        pos = end


def _heading_title(line):
    """Title captured from an ATX heading line, or None, as the original heading pattern gave it.

    The original pattern tries every title length and rescans the closing run each time, which is
    quadratic on a long run of spaces. Here the closing run is found from the end of the line instead.
    """
    text = line.lstrip(" ")
    if len(line) - len(text) > 3:
        return None
    level = len(text) - len(text.lstrip("#"))
    if not 1 <= level <= 6 or len(text) == level or not text[level].isspace():
        return None
    spaced = text[level:]
    title = spaced.lstrip()
    if not title:
        # The pattern needs one character of title, so only a run of two or more spaces matches.
        return "" if len(spaced) >= 2 else None
    core = title.rstrip()
    closing = len(core) - len(core.rstrip("#"))
    before = core[:len(core) - closing]
    if 0 < closing < len(core) and before[-1].isspace():
        return before.rstrip()
    return core


def anchors(body):
    """Markdown ATX headings and explicit id attributes that a locator fragment may cite.

    Linear in the length of body, so hostile text cannot stall the validator.
    """
    values = set(_id_values(body))
    for line in body.splitlines():
        title = _heading_title(line)
        if title is not None:
            values.add(" ".join(title.split()))
    return values


def normalized(path, data):
    if path == "architecture.md":
        text = data.decode("utf-8")
        if text.count(BEGIN) != text.count(END) or text.count(BEGIN) > 1:
            raise ContractError("invalid generated appendix markers")
        if BEGIN in text:
            if text.index(END) < text.index(BEGIN):
                raise ContractError("reversed appendix markers")
            text = re.sub(re.escape(BEGIN) + r"[\s\S]*?" + re.escape(END), "", text)
        return text.rstrip().encode("utf-8") + b"\n"
    return data


def local_path(root, name):
    if not isinstance(name, str) or not name or "\\" in name or Path(name).is_absolute() or ".." in Path(name).parts:
        raise ContractError(f"unsafe relative artifact path: {name}")
    if Path(name).as_posix() != name or name == '.':
        raise ContractError(f'noncanonical artifact path: {name}')
    path = (root / name).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ContractError(f"artifact escapes root: {name}")
    resolved = path.relative_to(root.resolve())
    if not resolved.parts or resolved.parts[0] == 'evaluations' or resolved.name.endswith('.lock'):
        raise ContractError(f"generated/lock artifact cannot be assessed: {name}")
    return path


def resolve_locator(data, locator):
    """Resolve local, frozen evidence; remote citations need a captured source record.

    ``data`` maps each artifact name to its bytes. A fragment is a JSON pointer
    (``requirements.json#/0/id``), an exact Markdown heading or id attribute
    (``architecture.md#3. Context and Scope``) or, for other text, a verbatim quote of
    at least MIN_QUOTE characters. A short word that merely occurs somewhere in the
    file does not resolve. Unreadable or too deeply nested JSON does not resolve.
    """
    if not isinstance(locator, str):
        return False
    name, _, fragment = locator.partition("#")
    if name not in data or name.startswith("@"):
        return False
    body = normalized(name, data[name]).decode("utf-8", errors="replace")
    if not body.strip():
        return False
    if not fragment:
        return True
    if fragment.startswith("/"):
        try:
            item = json.loads(body)
            for part in fragment[1:].split("/"):
                if re.search(r'~(?![01])', part):
                    return False
                part = part.replace("~1", "/").replace("~0", "~")
                if isinstance(item, list):
                    if not re.fullmatch(r'0|[1-9][0-9]*', part):
                        return False
                    item = item[int(part)]
                else:
                    item = item[part]
            return item is not None and item != ""
        except (ValueError, KeyError, TypeError, IndexError, RecursionError):
            return False
    if name.endswith(".json"):
        return False  # JSON evidence must cite a pointer, not a substring
    quote = " ".join(fragment.split())
    if quote in anchors(body):
        return True
    return len(quote) >= MIN_QUOTE and quote in " ".join(body.split())


class Snapshot:
    def __init__(self, root, config_path=None):
        self.root = Path(root).resolve()
        self.external_config = Path(config_path).resolve() if config_path else None
        control = local_path(self.root, "process/manifest.json")
        manifest_bytes = control.read_bytes()
        try:
            specification = json.loads(manifest_bytes)
            names = specification["files"]
        except (ValueError, KeyError, TypeError) as exc:
            raise ContractError("manifest must contain an explicit files array") from exc
        if not isinstance(names, list) or any(not isinstance(x, str) for x in names) or len(set(names)) != len(names):
            raise ContractError("manifest files must be unique strings")
        if not REQUIRED.issubset(names):
            raise ContractError(f"manifest missing required files: {sorted(REQUIRED - set(names))}")
        self.data = {name: local_path(self.root, name).read_bytes() for name in names}
        self.data["process/manifest.json"] = manifest_bytes
        self.data["@rubric"] = (FRAMEWORK / "criteria-catalog.json").read_bytes()
        self.data["@schema"] = (FRAMEWORK / "project-schema.json").read_bytes()
        if self.external_config:
            self.data["@config"] = self.external_config.read_bytes()
        self.manifest = self._manifest()
        self._subject_hash = None

    def _manifest(self):
        files = [{"path": name, "sha256": hashlib.sha256(normalized(name, data)).hexdigest(), "bytes": len(normalized(name, data))}
                 for name, data in sorted(self.data.items())]
        result = {"normalization": "raw bytes; architecture excludes one DAP appendix and normalizes trailing whitespace",
                  "files": files, "sha256": content_hash(files)}
        if self.external_config:
            result["external_config"] = str(self.external_config)
        return result

    def json(self, name):
        try:
            return json.loads(self.data[name], parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
        except (KeyError, ValueError) as exc:
            raise ContractError(f"invalid/missing assessed JSON {name}: {exc}") from exc

    def evidence(self, locator):
        """Resolve a locator against this snapshot's frozen bytes; see resolve_locator."""
        return resolve_locator(self.data, locator)

    def subject_hash(self):
        # Approval/checkpoint/assessment records bind this subject without a self-reference.
        # The snapshot is immutable after construction, so the hash is computed once.
        if self._subject_hash is None:
            excluded = {"process/reviews.json", "process/assessment.json", "process/state.json",
                        "process/history.jsonl", "process/exceptions.json", "process/manifest.json"}
            self._subject_hash = content_hash([x for x in self.manifest["files"] if x["path"] not in excluded])
        return self._subject_hash

    def unchanged(self):
        try:
            return Snapshot(self.root, self.external_config).manifest["sha256"] == self.manifest["sha256"]
        except (OSError, ValueError):
            return False


def report_is_stale(root, report):
    try:
        config = report["input_manifest"].get("external_config")
        return Snapshot(root, config).manifest["sha256"] != report["input_manifest"]["sha256"]
    except (KeyError, OSError, ValueError):
        return True
