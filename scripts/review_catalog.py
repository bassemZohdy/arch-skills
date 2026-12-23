"""Validate a proposed architecture review catalog against its JSON Schema and reference rules.

Usage: python scripts/review_catalog.py validate <catalog.json>

Exit 0 when valid, 1 when invalid or unreadable. Schema errors are reported first;
reference-integrity checks run only once the structure is valid.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "review-catalog" / "review-catalog.schema.json"
MAX_REPORTED_ERRORS = 20


class CatalogError(ValueError):
    """Raised when a catalog is unreadable, violates the schema, or has broken references."""


def load_json(path):
    """Read a UTF-8 JSON file, raising CatalogError with the path on failure."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise CatalogError(f"cannot read {path}: {exc.strerror or exc}") from exc
    except json.JSONDecodeError as exc:
        raise CatalogError(f"invalid JSON in {path}: {exc}") from exc


def load_schema():
    """Return the review catalog JSON Schema."""
    return load_json(SCHEMA_PATH)


def schema_problems(data):
    """Return human-readable schema violations, ordered by location."""
    validator = Draft202012Validator(load_schema())
    errors = sorted(validator.iter_errors(data), key=lambda e: [str(p) for p in e.absolute_path])
    return [f"{_location(e.absolute_path)}: {e.message}" for e in errors]


def _location(path):
    return "/".join(str(p) for p in path) or "<root>"


def integrity_problems(data):
    """Return reference-integrity violations that JSON Schema cannot express."""
    problems = []
    problems.extend(_duplicate_id_problems(data))
    criteria_ids = {c["id"] for c in data["criteria"]}
    source_ids = {s["id"] for s in data["sources"]}
    for rule in data["rules"]:
        if rule["criterion_id"] not in criteria_ids:
            problems.append(f"rule {rule['id']}: criterion_id {rule['criterion_id']} does not resolve to a criterion")
    for owner in data["criteria"] + data["rules"]:
        for ref in owner["source_refs"]:
            if ref not in source_ids:
                problems.append(f"{owner['id']}: source_refs entry {ref} does not resolve to a source")
    return problems


def _all_ids(data):
    """Yield (id, location) for every identified object in the catalog."""
    for group in ("sources", "criteria", "rules", "decision_areas"):
        for index, item in enumerate(data[group]):
            yield item["id"], f"{group}[{index}]"
            if group == "decision_areas":
                for opt_index, option in enumerate(item["options"]):
                    yield option["id"], f"{group}[{index}].options[{opt_index}]"


def _duplicate_id_problems(data):
    counts = Counter(item_id for item_id, _ in _all_ids(data))
    return [
        f"duplicate id {item_id} appears {count} times"
        for item_id, count in sorted(counts.items()) if count > 1
    ]


def validate_catalog(data):
    """Raise CatalogError listing every schema error, or else every integrity error.

    Args:
        data: The parsed catalog (a dict as produced by json.loads).

    Raises:
        CatalogError: When the catalog violates the schema or reference integrity rules.
    """
    problems = schema_problems(data)
    if not problems:
        problems = integrity_problems(data)
    if problems:
        raise CatalogError("\n".join(problems[:MAX_REPORTED_ERRORS]))


def validate_file(path):
    """Load and validate a catalog file, returning its catalog_id and catalog_version."""
    data = load_json(path)
    validate_catalog(data)
    return data["catalog_id"], data["catalog_version"]


def main(argv=None):
    """Run the command-line interface and return the process exit code."""
    parser = argparse.ArgumentParser(description="Validate a review catalog.")
    commands = parser.add_subparsers(dest="command", required=True)
    validate = commands.add_parser("validate", help="validate a catalog JSON file")
    validate.add_argument("path", help="path to the catalog JSON file")
    args = parser.parse_args(argv)
    try:
        catalog_id, version = validate_file(args.path)
    except CatalogError as exc:
        print(f"INVALID: {args.path}", file=sys.stderr)
        print(str(exc), file=sys.stderr)
        return 1
    print(f"VALID: {catalog_id} {version} ({args.path})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
