"""Shared contracts, checks and console and file output for the evaluation resolver and the design-review executor.

Both command-line tools read JSON documents against the contracts in review-catalog/, stamp a content id on
the documents they write, refuse with every problem they find, and print text that cannot forge output lines.
This module holds those pieces once. It reads no clock and no network.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

from jsonschema import Draft202012Validator

from dap.persistence import canonical_json, content_hash
from review_catalog import CatalogError, emit, load_json, printable, validation_lines  # noqa: F401 (re-exported)

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_DIR = ROOT / "review-catalog"
SCHEMA_FILES = {
    "profile": "evaluation-profile.schema.json",
    "exceptions": "evaluation-exceptions.schema.json",
    "request": "evaluation-request.schema.json",
    "snapshot": "evaluation-snapshot.schema.json",
    "assessment": "evaluation-assessment.schema.json",
    "dispositions": "evaluation-dispositions.schema.json",
    "report": "evaluation-report.schema.json",
}
TIMESTAMP = re.compile(
    r"([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})(?:\.([0-9]{1,6}))?(Z|[+-][0-9]{2}:[0-9]{2})"
)


class RefusalError(ValueError):
    """Raised when inputs are refused. The base of every refusal of the evaluation tools.

    Attributes:
        problems: Every problem found, in a deterministic order, as readable sentences.
    """

    def __init__(self, problems):
        self.problems = list(problems)
        super().__init__("\n".join(self.problems))


def parse_timestamp(value):
    """Return the instant a timestamp names, or None when it is not a real date-time with a timezone.

    Args:
        value: A string such as "2026-06-01T12:00:00Z" or "2026-06-01T14:00:00+02:00".

    Returns:
        A timezone-aware datetime, or None for any other value.
    """
    match = TIMESTAMP.fullmatch(value) if isinstance(value, str) else None
    if match is None:
        return None
    year, month, day, hour, minute, second, fraction, offset = match.groups()
    zone = timezone.utc if offset == "Z" else _offset(offset)
    if zone is None:
        return None
    try:
        return datetime(int(year), int(month), int(day), int(hour), int(minute), int(second),
                        int((fraction or "").ljust(6, "0")), tzinfo=zone)
    except ValueError:
        return None


def _offset(text):
    """Return the timezone for an offset such as +02:00, or None when its hours or minutes are out of range."""
    hours, minutes = int(text[1:3]), int(text[4:6])
    if hours > 23 or minutes > 59:
        return None
    sign = -1 if text[0] == "-" else 1
    return timezone(sign * timedelta(hours=hours, minutes=minutes))


@lru_cache(maxsize=None)
def validator(kind):
    """Return the cached JSON Schema validator for one contract, named by its key in SCHEMA_FILES."""
    return Draft202012Validator(load_json(SCHEMA_DIR / SCHEMA_FILES[kind]))


def document_problems(kind, document, label):
    """Return encoding and schema problems for one document, ordered by location.

    Args:
        kind: The contract's key in SCHEMA_FILES.
        document: The parsed document.
        label: The name the problems are reported under, such as "assessment".

    Returns:
        A list of "label: problem" sentences; empty when the document is valid.
    """
    try:
        canonical_json(document)
    except (TypeError, ValueError, RecursionError) as exc:
        return [f"{label}: is not valid UTF-8 JSON text ({exc})"]
    return [f"{label}: {line}" for line in validation_lines(validator(kind), document)]


def content_id(document, id_field):
    """Return the content hash of a document without its own id field.

    Args:
        document: A parsed document that carries id_field.
        id_field: The name of the id key, such as "snapshot_id".

    Returns:
        The SHA-256 content hash of every other key.
    """
    return content_hash({key: value for key, value in document.items() if key != id_field})


def id_problems(document, id_field, label):
    """Return a problem when the id field does not match the content, else an empty list."""
    if content_id(document, id_field) == document[id_field]:
        return []
    return [f"{id_field} does not match the {label} content"]


def text_or_json(value):
    """Return text as it is, and any other value as compact JSON, so that a value of another type still reads.

    Args:
        value: A parsed JSON value.

    Returns:
        The text, or the canonical JSON of the value without its final line feed.
    """
    if isinstance(value, str):
        return value
    return canonical_json(value).decode("utf-8").rstrip("\n")


def exception_label(exception):
    """Return an exception's id with its end date, or a note when the record gives no end date.

    Args:
        exception: An exception record; it has an id, and expires_at is optional.

    Returns:
        "EXC-001 until <expires_at>", or "EXC-001, no end date recorded" when expires_at is absent or null.
    """
    identifier = text_or_json(exception["id"])
    if exception.get("expires_at") is None:
        return f"{identifier}, no end date recorded"
    return f"{identifier} until {text_or_json(exception['expires_at'])}"


def report_refusal(exc, header):
    """Print a refusal: its header line, then one escaped '- problem' line per problem, to standard error."""
    emit(sys.stderr, header)
    for problem in exc.problems:
        emit(sys.stderr, f"- {problem}")


def render(document):
    """Return the document as indented, sorted, LF-terminated UTF-8 JSON bytes."""
    text = json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n"
    return text.encode("utf-8")


def write_new_file(path, data):
    """Create a file that must not exist, and remove it again if writing fails.

    Every failure to create or write the file (OSError, or ValueError for a name with a NUL byte) is
    reported as a CatalogError, so the command line exits cleanly.
    """
    try:
        handle = open(path, "xb")
    except FileExistsError as exc:
        raise CatalogError(f"refusing to overwrite existing file: {path}") from exc
    except (OSError, ValueError) as exc:
        raise CatalogError(f"cannot create {path}: {reason(exc)}") from exc
    try:
        with handle:
            handle.write(data)
    except (OSError, ValueError) as exc:
        remove_quietly(path)
        raise CatalogError(f"cannot write {path}: {reason(exc)}") from exc


def reason(exc):
    """Return the short operating-system reason of an error, or its text."""
    return getattr(exc, "strerror", None) or str(exc)


def remove_quietly(path):
    """Remove a partly written file; a failure to remove it must not hide the original error."""
    try:
        path.unlink(missing_ok=True)
    except (OSError, ValueError):
        pass


def output_is_free(output):
    """Refuse an output whose folder is missing or whose name already exists; return the Path."""
    try:
        folder_exists = output.parent.is_dir()
        name_taken = folder_exists and output.exists()
    except (OSError, ValueError) as exc:
        raise CatalogError(f"cannot use output {output}: {reason(exc)}") from exc
    if not folder_exists:
        raise CatalogError(f"output folder does not exist: {output.parent}")
    if name_taken:
        raise CatalogError(f"refusing to overwrite existing file: {output}")
    return output
