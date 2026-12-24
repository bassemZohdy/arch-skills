"""Load the synthetic review fixtures in tests/review-fixtures with the hashes and versions that the files leave out.

The fixture files hold no hashes on purpose. load() adds the schema versions, the illustrative status of the
assembled documents, the ids of the exceptions and dispositions documents, the catalog pin, and every hash that
binds one document to another: the baseline_hash of the request and the assessment, the target_hash of each
exception and assessment entry, and the assessment_hash of each disposition. stamp() recomputes all of them after
a test has changed a document in memory. approve() is for tests only: it returns an in-memory copy in which both
profiles are approved. Nothing in the repository may claim approval, so no file on disk is ever approved here.
"""
from __future__ import annotations

import copy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import review_design  # noqa: E402
import review_profile  # noqa: E402
from dap.persistence import content_hash  # noqa: E402
from review_catalog import load_json  # noqa: E402
from review_design import evaluate  # noqa: E402
from review_profile import resolve  # noqa: E402

FIXTURES = ROOT / "tests" / "review-fixtures"
ORGANIZATION_PATH = FIXTURES / "organization.json"
CORE_PATH = ROOT / "review-catalog" / "catalogs" / "core.catalog.json"
NAMES = ("modular-monolith", "microservices")
SCHEMA_VERSION = "1.0.0"
ILLUSTRATIVE = "illustrative"
ACTIVE = "active"
APPROVED_AT = "2026-05-01T00:00:00Z"
APPROVED_BY = "fixture-board"
APPROVAL_EVIDENCE = ["Fixture approval, in memory only"]
ASSESSMENT_FIELDS = ("assessment_id", "assessed_by", "assessed_at", "rules", "decision_areas")


def load(name, files=None):
    """Return the documents of one fixture, complete, schema-valid and hash-consistent, as illustrative inputs.

    Args:
        name: "modular-monolith" or "microservices".
        files: Optional mapping from relative path to bytes that replaces the submission files on disk, so that a
            test can review a changed submission with consistent hashes.

    Returns:
        A dict with organization, scoped, request, exceptions, catalogs (the core catalog), files, assessment,
        dispositions and expected. The expected block is the hand-written one from review.json.

    Raises:
        ValueError: When the name is not one of NAMES.
    """
    if name not in NAMES:
        raise ValueError(f"unknown fixture {name!r}; expected one of {NAMES}")
    folder = FIXTURES / name
    review = load_json(folder / "review.json")
    assessment = review["assessment"]
    documents = {
        "organization": load_json(ORGANIZATION_PATH),
        "scoped": review["scoped"],
        "request": review["request"],
        "exceptions": {"schema_version": SCHEMA_VERSION, "exceptions_id": f"{name}-exceptions",
                       "status": ILLUSTRATIVE, "exceptions": review["exceptions"]},
        "catalogs": [load_json(CORE_PATH)],
        "files": review_design.read_submission(folder / "submission") if files is None else files,
        "assessment": dict({"schema_version": SCHEMA_VERSION, "status": ILLUSTRATIVE, "baseline_hash": "",
                            "rules": [], "decision_areas": []},
                           **{key: assessment[key] for key in ASSESSMENT_FIELDS}),
        "dispositions": {"schema_version": SCHEMA_VERSION, "dispositions_id": f"{name}-dispositions",
                         "status": ILLUSTRATIVE, "dispositions": review["dispositions"]},
        "expected": review["expected"],
    }
    return stamp(documents)


def stamp(documents):
    """Recompute every hash of the documents in place and return them.

    The baseline_hash comes from the files, the catalog pin from the catalog, each target_hash from the catalog
    object it names, and each assessment_hash from the baseline and the assessment entry it decides.

    Args:
        documents: The documents as returned by load(), possibly changed in memory by a test.

    Returns:
        The same dict, updated.
    """
    baseline = review_design.baseline_hash(documents["files"])
    objects = _catalog_objects(documents["catalogs"])
    documents["request"]["submission"]["baseline_hash"] = baseline
    documents["assessment"]["baseline_hash"] = baseline
    for pin in documents["organization"]["catalogs"]:
        catalog = next(item for item in documents["catalogs"] if item["catalog_id"] == pin["catalog_id"])
        pin["catalog_version"] = catalog["catalog_version"]
        pin["content_hash"] = content_hash(catalog)
    for entry in documents["exceptions"]["exceptions"]:
        entry["target_hash"] = content_hash(objects[entry["target"]])
    entries = {}
    for group in ("rules", "decision_areas"):
        for entry in documents["assessment"][group]:
            entry["target_hash"] = content_hash(objects[entry["ref"]])
            entries[entry["ref"]] = entry
    for record in documents["dispositions"]["dispositions"]:
        record["assessment_hash"] = content_hash({"baseline_hash": baseline, "entry": entries.get(record["target"])})
    return documents


def approve(documents):
    """Return an in-memory copy in which both profiles are approved and the other documents are active.

    This exists in memory only, for tests that need a gate result of pass or the approved reasons. Apply every
    change to the profiles before calling it, because the approval block carries the profile's content hash.
    The catalog is left as it is: its pin depends on its content.

    Args:
        documents: The documents as returned by load(), possibly changed in memory.

    Returns:
        A deep copy of the documents with the approval applied.
    """
    approved = copy.deepcopy(documents)
    for profile in (approved["organization"], approved["scoped"]):
        profile["status"] = "approved"
        profile["approval"] = {"approved_by": APPROVED_BY, "approved_at": APPROVED_AT,
                               "evidence": list(APPROVAL_EVIDENCE),
                               "content_hash": review_profile.approval_hash(profile)}
    for key in ("request", "exceptions", "assessment", "dispositions"):
        approved[key]["status"] = ACTIVE
    return approved


def review(documents):
    """Resolve the documents into a snapshot and evaluate the submission against it.

    Args:
        documents: The documents as returned by load() or approve().

    Returns:
        A tuple (snapshot, report).

    Raises:
        ResolutionError or ReviewError: When the documents are refused.
    """
    snapshot = resolve(documents["organization"], documents["request"], documents["catalogs"],
                       scoped=documents["scoped"], exceptions=documents["exceptions"])
    report = evaluate(snapshot, documents["assessment"], documents["files"], documents["dispositions"])
    return snapshot, report


def short(ref):
    """Return the short id of a qualified ref: core-architecture-knowledge/RULE-006 gives RULE-006."""
    return ref.split("/", 1)[1]


def outcomes(report):
    """Return the outcome of every rule and decision area of a report, keyed by short id."""
    return {short(entry["ref"]): entry["outcome"] for entry in report["rules"] + report["decision_areas"]}


def entry_of(report, identifier):
    """Return the report entry of one rule or decision area by its short id."""
    return next(entry for entry in report["rules"] + report["decision_areas"] if short(entry["ref"]) == identifier)


def reasons(report):
    """Return the gate reasons of a report as {code: sorted short ids}, one list per code."""
    by_code = {}
    for reason in report["gate"]["reasons"]:
        by_code.setdefault(reason["code"], []).extend(short(ref) for ref in reason["refs"])
    return {code: sorted(refs) for code, refs in by_code.items()}


def accepted(report):
    """Return the short ids of the selections that an exception in effect accepts."""
    return sorted(short(ref) for ref in report["gate"]["accepted_exceptions"])


def _catalog_objects(catalogs):
    """Return every rule and decision area of the catalogs keyed by qualified ref."""
    objects = {}
    for catalog in catalogs:
        for group in ("rules", "decision_areas"):
            for item in catalog[group]:
                objects[f"{catalog['catalog_id']}/{item['id']}"] = item
    return objects
