"""Validate a proposed architecture review catalog against its JSON Schema and reference rules.

Usage: python scripts/review_catalog.py validate <catalog.json>
       python scripts/review_catalog.py validate-checks <checks.json> --catalog <catalog.json>

Exit 0 when valid, 1 when invalid or unreadable. Schema errors are reported first;
reference-integrity checks run only once the structure is valid. On success a second
line reports which schema dimensions the criteria cover; uncovered dimensions are
informational and never fail validation.

validate-checks validates a rule checks file against a catalog. It validates the catalog
first. Its output is escaped with printable(), because it prints text from the files.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from jsonschema import Draft202012Validator

from dap.persistence import content_hash

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "review-catalog" / "review-catalog.schema.json"
CHECKS_SCHEMA_PATH = ROOT / "review-catalog" / "rule-checks.schema.json"
MAX_REPORTED_ERRORS = 20
PLACEHOLDER_PREFIX = "urn:example:"
PLACEHOLDER_ALLOWED_STATUS = "illustrative"
RELATED_CLASSES = ("pattern", "anti_pattern")


class CatalogError(ValueError):
    """Raised when a catalog is unreadable, violates the schema, or has broken references."""


def load_json(path):
    """Read a strict UTF-8 JSON file, raising CatalogError with the path on failure.

    Repeated object keys (at any depth) and the non-standard constants NaN, Infinity and
    -Infinity are refused, because a permissive parser would silently keep one of two
    conflicting values.

    Args:
        path: The file to read.

    Returns:
        The parsed document.

    Raises:
        CatalogError: When the file cannot be read, is not UTF-8, or is not strict JSON.
    """
    try:
        raw = Path(path).read_bytes()
    except (OSError, ValueError) as exc:  # ValueError: a path with an embedded NUL byte
        raise CatalogError(f"cannot read {path}: {getattr(exc, 'strerror', None) or exc}") from exc
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise CatalogError(f"{path} is not valid UTF-8 (byte {exc.start})") from exc
    try:
        return json.loads(text, object_pairs_hook=_reject_repeated_keys, parse_constant=_reject_constant)
    except ValueError as exc:  # json.JSONDecodeError and the repeated-key and constant hooks
        raise CatalogError(f"invalid JSON in {path}: {exc}") from exc
    except RecursionError as exc:
        raise CatalogError(f"invalid JSON in {path}: nesting is too deep") from exc


def _reject_repeated_keys(pairs):
    """Build one JSON object, refusing a key that appears twice in the same object."""
    document = {}
    for key, value in pairs:
        if key in document:
            raise ValueError(f"repeated key '{key}'")
        document[key] = value
    return document


def _reject_constant(name):
    """Refuse NaN, Infinity and -Infinity, which are not standard JSON."""
    raise ValueError(f"non-standard constant {name} is not allowed")


def load_schema():
    """Return the review catalog JSON Schema."""
    return load_json(SCHEMA_PATH)


def dimensions():
    """Return the criterion dimension values, in the order the schema declares them."""
    return load_schema()["$defs"]["criterion"]["properties"]["dimension"]["enum"]


def schema_problems(data):
    """Return human-readable schema violations, ordered by location."""
    return validation_lines(Draft202012Validator(load_schema()), data)


def validation_lines(validator, document):
    """Return every schema error of a document as a 'location: message' line, ordered by location.

    Shared by the catalog and the evaluation profile contracts so that both report errors identically.

    Args:
        validator: A jsonschema validator for the document's contract.
        document: The parsed document to check.

    Returns:
        A list of lines such as "rules/0/ref: does not match ..." (or "<root>: ..."), in location order.
    """
    errors = sorted(validator.iter_errors(document), key=lambda e: [str(p) for p in e.absolute_path])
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
    problems.extend(_relationship_problems(data))
    problems.extend(_placeholder_problems(data))
    return problems


def _relationship_problems(data):
    """Check relationships (1.1.0): endpoints, classifications, self-edges and duplicates."""
    classes = {s["id"]: s["classification"] for s in data["sources"]}
    problems = []
    edges = Counter()
    for index, rel in enumerate(data.get("relationships", [])):
        where = f"relationships[{index}] {rel['from']} {rel['type']} {rel['to']}"
        unresolved = [ref for ref in (rel["from"], rel["to"]) if ref not in classes]
        for ref in unresolved:
            problems.append(f"{where}: endpoint {ref} does not resolve to a source")
        if rel["from"] == rel["to"]:
            problems.append(f"{where}: a self-relationship is not allowed")
        if not unresolved:
            problems.extend(_classification_problems(rel, classes, where))
        edges[_edge_key(rel)] += 1
    for key, count in sorted(edges.items()):
        if count > 1:
            problems.append(f"duplicate relationship {_edge_label(key)} appears {count} times")
    return problems


def _classification_problems(rel, classes, where):
    """Return problems with the endpoint classifications of one resolved relationship."""
    if rel["type"] == "remedied_by":
        found_from, found_to = classes[rel["from"]], classes[rel["to"]]
        if found_from != "anti_pattern" or found_to != "pattern":
            return [f"{where}: remedied_by needs an anti_pattern as from and a pattern as to "
                    f"(found {found_from} and {found_to})"]
        return []
    return [
        f"{where}: related_to endpoint {ref} must be a pattern or anti_pattern (found {classes[ref]})"
        for ref in (rel["from"], rel["to"]) if classes[ref] not in RELATED_CLASSES
    ]


def _edge_key(rel):
    """Return the identity of a relationship: ordered for remedied_by, unordered for related_to."""
    if rel["type"] == "related_to":
        return (rel["type"],) + tuple(sorted((rel["from"], rel["to"])))
    return (rel["type"], rel["from"], rel["to"])


def _edge_label(key):
    """Return a readable form of an edge key, such as 'REF-001 related_to REF-002'."""
    if key[0] == "related_to":
        return f"{key[1]} related_to {key[2]}"
    return f"{key[1]} {key[0]} {key[2]}"


def _placeholder_problems(data):
    """Return one problem per source that uses a placeholder locator outside illustrative catalogs."""
    if data["status"] == PLACEHOLDER_ALLOWED_STATUS:
        return []
    return [
        f"source {source['id']} uses placeholder locator {source['provenance']['locator']}; "
        f"{PLACEHOLDER_PREFIX} is allowed only when status is {PLACEHOLDER_ALLOWED_STATUS}"
        for source in data["sources"]
        if source["provenance"]["locator"].startswith(PLACEHOLDER_PREFIX)
    ]


def coverage(data):
    """Report which schema dimensions the criteria use.

    Args:
        data: The parsed catalog (a dict as produced by json.loads).

    Returns:
        A dict with "total" (number of schema dimensions), "covered" (dimensions used by at
        least one criterion) and "uncovered" (the others), both lists in schema order.
    """
    declared = dimensions()
    used = {criterion["dimension"] for criterion in data["criteria"]}
    return {
        "total": len(declared),
        "covered": [d for d in declared if d in used],
        "uncovered": [d for d in declared if d not in used],
    }


def coverage_line(data):
    """Return the informational coverage line printed after a successful validation."""
    result = coverage(data)
    uncovered = ", ".join(result["uncovered"]) or "none"
    return f"dimensions covered: {len(result['covered'])}/{result['total']}; not covered: {uncovered}"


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


def printable(text):
    """Return text with every non-printable character (newlines, control codes, lone surrogates) escaped.

    Ordinary text, including non-ASCII letters and punctuation, is kept. Text from input files is shown
    this way so that it cannot start a fake output line or send terminal escape sequences.
    """
    return "".join(char if char.isprintable() else char.encode("unicode_escape").decode("ascii")
                   for char in text)


def load_checks_schema():
    """Return the rule checks JSON Schema."""
    return load_json(CHECKS_SCHEMA_PATH)


def checks_schema_problems(checks):
    """Return human-readable schema violations of a rule checks file, ordered by location."""
    return validation_lines(Draft202012Validator(load_checks_schema()), checks)


def check_problems(checks, catalog):
    """Return every problem of a rule checks file against a catalog, or [] when there is none.

    Schema errors come first and alone. Otherwise the problems come in a stable order: duplicate check
    ids, then each check in file order (rule, automatable, target_hash, covers), then each automatable
    rule that has no check, in catalog order.

    Args:
        checks: The parsed rule checks file, as produced by load_json.
        catalog: The parsed review catalog that the checks refer to; it must already be valid.

    Returns:
        A list of human-readable problem lines.
    """
    problems = checks_schema_problems(checks)
    if problems:
        return problems
    rules = {rule["id"]: rule for rule in catalog["rules"]}
    problems = _duplicate_check_problems(checks)
    for check in checks["checks"]:
        problems.extend(_check_problems(check, catalog, rules))
    problems.extend(_unchecked_rule_problems(checks, catalog))
    return problems


def _duplicate_check_problems(checks):
    """Return one problem per check id that appears more than once."""
    counts = Counter(check["id"] for check in checks["checks"])
    return [
        f"duplicate check id {check_id} appears {count} times"
        for check_id, count in sorted(counts.items()) if count > 1
    ]


def _check_problems(check, catalog, rules):
    """Return the problems of one check, judged against the rule it names."""
    check_id = check["id"]
    catalog_id, _, rule_id = check["rule"].partition("/")
    if catalog_id != catalog["catalog_id"]:
        return [f"{check_id}: rule {check['rule']} belongs to another catalog, not {catalog['catalog_id']}"]
    rule = rules.get(rule_id)
    if rule is None:
        return [f"{check_id}: rule {check['rule']} does not exist in the catalog"]
    if not rule["automatable"]:
        return [f"{check_id}: rule {check['rule']} is not automatable: it needs a person's judgment, "
                f"a check cannot replace it"]
    problems = []
    if check["target_hash"] != content_hash(rule):
        problems.append(f"{check_id}: target_hash does not match rule {check['rule']}; "
                        f"the rule changed, reread this check")
    evidence = set(rule["evidence"])
    problems.extend(
        f"{check_id}: covers text '{text}' is not an evidence item of rule {rule_id}"
        for text in check["covers"] if text not in evidence
    )
    return problems


def _unchecked_rule_problems(checks, catalog):
    """Return one problem per automatable rule of the catalog that no check names."""
    named = {check["rule"] for check in checks["checks"]}
    return [
        f"{rule['id']} is automatable but has no check"
        for rule in catalog["rules"]
        if rule["automatable"] and f"{catalog['catalog_id']}/{rule['id']}" not in named
    ]


def automation_coverage(checks, catalog):
    """Count the automatable rules that have a check, and list the evidence no check covers.

    Args:
        checks: A valid rule checks file.
        catalog: The valid review catalog the checks refer to.

    Returns:
        A dict with "automatable" (automatable rules), "with_check" (those named by a check),
        "for_person" (rules that need a person's judgment) and "left" (a list of
        (rule id, evidence text) pairs for evidence that no check covers, in catalog order).
    """
    covered = {}
    for check in checks["checks"]:
        covered.setdefault(check["rule"], set()).update(check["covers"])
    automatable = [rule for rule in catalog["rules"] if rule["automatable"]]
    named = {check["rule"] for check in checks["checks"]}
    left = [
        (rule["id"], text)
        for rule in automatable
        for text in rule["evidence"]
        if text not in covered.get(f"{catalog['catalog_id']}/{rule['id']}", set())
    ]
    return {
        "automatable": len(automatable),
        "with_check": sum(1 for rule in automatable if f"{catalog['catalog_id']}/{rule['id']}" in named),
        "for_person": len(catalog["rules"]) - len(automatable),
        "left": left,
    }


def emit(stream, text):
    """Write one line to a stream: escape non-printable text, and replace what the console cannot encode."""
    encoding = getattr(stream, "encoding", None) or "utf-8"
    line = printable(text).encode(encoding, "backslashreplace").decode(encoding)
    stream.write(line + "\n")


def _emit_lines(stream, lines):
    """Write each line to a stream with emit()."""
    for line in lines:
        emit(stream, line)


def validate_checks_command(checks_path, catalog_path):
    """Validate a rule checks file against a catalog, printing the result, and return the exit code.

    Args:
        checks_path: The rule checks file to validate.
        catalog_path: The review catalog the checks refer to.

    Returns:
        0 when the catalog and the checks are valid, 1 otherwise.
    """
    try:
        catalog = load_json(catalog_path)
        validate_catalog(catalog)
    except CatalogError as exc:
        _emit_lines(sys.stderr, [f"INVALID: {catalog_path}", *str(exc).splitlines()])
        return 1
    try:
        checks = load_json(checks_path)
    except CatalogError as exc:
        _emit_lines(sys.stderr, [f"INVALID: {checks_path}", str(exc)])
        return 1
    problems = check_problems(checks, catalog)
    if problems:
        _emit_lines(sys.stderr, [f"INVALID: {checks_path}", *problems[:MAX_REPORTED_ERRORS]])
        return 1
    coverage_summary = automation_coverage(checks, catalog)
    _emit_lines(sys.stdout, [
        f"VALID: {checks['checks_id']} {checks['checks_version']} ({checks_path})",
        f"automatable rules with a check: {coverage_summary['with_check']}/{coverage_summary['automatable']}; "
        f"rules for a person: {coverage_summary['for_person']}",
        *(f"left to a person: {rule_id}: {text}" for rule_id, text in coverage_summary["left"]),
    ])
    return 0


def main(argv=None):
    """Run the command-line interface and return the process exit code."""
    parser = argparse.ArgumentParser(description="Validate a review catalog.")
    commands = parser.add_subparsers(dest="command", required=True)
    validate = commands.add_parser("validate", help="validate a catalog JSON file")
    validate.add_argument("path", help="path to the catalog JSON file")
    check_cmd = commands.add_parser("validate-checks", help="validate a rule checks file against a catalog")
    check_cmd.add_argument("checks", help="path to the rule checks JSON file")
    check_cmd.add_argument("--catalog", required=True, help="path to the catalog the checks refer to")
    args = parser.parse_args(argv)
    if args.command == "validate-checks":
        return validate_checks_command(args.checks, args.catalog)
    try:
        data = load_json(args.path)
        validate_catalog(data)
    except CatalogError as exc:
        print(f"INVALID: {args.path}", file=sys.stderr)
        print(str(exc), file=sys.stderr)
        return 1
    print(f"VALID: {data['catalog_id']} {data['catalog_version']} ({args.path})")
    print(coverage_line(data))
    return 0


if __name__ == "__main__":
    sys.exit(main())
