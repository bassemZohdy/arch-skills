"""Load the synthetic review fixtures in tests/review-fixtures with the hashes and versions that the files leave out.

The fixture files hold no hashes on purpose. load() adds the schema versions, the illustrative status of the
assembled documents, the ids of the exceptions and dispositions documents, the catalog pin, and every hash that
binds one document to another: the baseline_hash of the request and the assessment, the target_hash of each
exception and assessment entry, and the assessment_hash of each disposition. stamp() recomputes all of them after
a test has changed a document in memory. approve() is for tests only: it returns an in-memory copy in which both
profiles are approved. Nothing in the repository may claim approval, so no file on disk is ever approved here.

The order desk has three histories that share its profiles, exceptions and core catalog: load() is the first
review, load_create() is the authoring snapshot before any design existed, and load_update() is the second review
after a change. load_update() also returns the change block that describes that change.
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
ORDER_DESK = "modular-monolith"
UPDATE_NAME = "modular-monolith-r8"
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
    review = _review_file(name)
    documents = dict(
        _shared(name, review),
        request=review["request"],
        files=_submission(name) if files is None else files,
        assessment=_assessment(review["assessment"]),
        dispositions=_dispositions(name, review["dispositions"]),
        expected=review["expected"],
    )
    return stamp(documents)


def load_create():
    """Return the documents that resolve the authoring snapshot of the order desk, before any review.

    The organization, the scoped profile, the exceptions and the core catalog are the ones load() uses. The request
    and the files come from create/review.json: only the files that it lists, taken from the submission folder.

    Returns:
        A dict with organization, scoped, request, exceptions, catalogs, files and expected. It has no assessment and
        no dispositions, and its hashes are stamped.
    """
    folder = FIXTURES / ORDER_DESK
    review = load_json(folder / "create" / "review.json")
    submitted = review_design.read_submission(folder / "submission")
    documents = dict(
        _shared(ORDER_DESK, load_json(folder / "review.json")),
        request=review["request"],
        files={path: submitted[path] for path in review["files"]},
        expected=review["expected"],
    )
    return stamp(documents)


def load_update():
    """Return the documents of the second review of the order desk, after the change of update/.

    The files are the base submission with the files of update/submission laid over them, so a file that the change
    does not touch keeps its bytes. The request is the base request with the keys of the update's request replaced,
    except its determinations: those are overlaid on the base determinations (see _overlay_determinations), so the
    answers that the update does not give are taken over unchanged. The assessment, dispositions and expected come
    from update/review.json.

    Returns:
        A dict like load(), with the change block of update/review.json under the key change. Its hashes are stamped.
    """
    folder = FIXTURES / ORDER_DESK
    base = load_json(folder / "review.json")
    update = load_json(folder / "update" / "review.json")
    request = copy.deepcopy(base["request"])
    update_request = copy.deepcopy(update["request"])
    overlay = update_request.pop("determinations", None)
    request.update(update_request)
    if overlay is not None:
        request["determinations"] = _overlay_determinations(request["determinations"], overlay)
    files = {**_submission(ORDER_DESK), **review_design.read_submission(folder / "update" / "submission")}
    documents = dict(
        _shared(ORDER_DESK, base),
        request=request,
        files=dict(sorted(files.items())),
        assessment=_assessment(update["assessment"]),
        dispositions=_dispositions(UPDATE_NAME, update["dispositions"]),
        expected=update["expected"],
        change=update["change"],
    )
    return stamp(documents)


def _overlay_determinations(earlier, update):
    """Return the earlier determinations with the update's answers laid over them.

    An update answer replaces the earlier answer that has the same ref and condition, in the same place of the list.
    The earlier answers that the update does not give are kept as they are. An update answer that matches no earlier
    answer is refused, because in these fixtures that can only be a typing mistake in the condition or the ref.

    Args:
        earlier: The determinations of the first request, as a list of dicts with ref and condition keys.
        update: The determinations of the update's request, in the same form.

    Returns:
        A new list of determinations.

    Raises:
        ValueError: When an update answer has no earlier answer with the same ref and condition.
    """
    merged = copy.deepcopy(earlier)
    for answer in update:
        matches = [index for index, item in enumerate(merged)
                   if item["ref"] == answer["ref"] and item["condition"] == answer["condition"]]
        if not matches:
            raise ValueError(f"update answer for {answer['ref']} with condition {answer['condition']!r} matches no "
                             "earlier answer; check the ref and the condition text")
        merged[matches[0]] = copy.deepcopy(answer)
    return merged


def stamp(documents):
    """Recompute every hash of the documents in place and return them.

    The baseline_hash comes from the files, the catalog pin from the catalog, each target_hash from the catalog
    object it names, and each assessment_hash from the baseline and the assessment entry it decides. A document
    that is not present, such as the assessment of an authoring snapshot, is skipped.

    Args:
        documents: The documents as returned by load(), possibly changed in memory by a test.

    Returns:
        The same dict, updated.
    """
    baseline = review_design.baseline_hash(documents["files"])
    objects = _catalog_objects(documents["catalogs"])
    documents["request"]["submission"]["baseline_hash"] = baseline
    for pin in documents["organization"]["catalogs"]:
        catalog = next(item for item in documents["catalogs"] if item["catalog_id"] == pin["catalog_id"])
        pin["catalog_version"] = catalog["catalog_version"]
        pin["content_hash"] = content_hash(catalog)
    for entry in documents["exceptions"]["exceptions"]:
        entry["target_hash"] = content_hash(objects[entry["target"]])
    entries = {}
    if "assessment" in documents:
        documents["assessment"]["baseline_hash"] = baseline
        for group in ("rules", "decision_areas"):
            for entry in documents["assessment"][group]:
                entry["target_hash"] = content_hash(objects[entry["ref"]])
                entries[entry["ref"]] = entry
    for record in documents.get("dispositions", {}).get("dispositions", []):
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
        if key in approved:
            approved[key]["status"] = ACTIVE
    return approved


def snapshot_of(documents):
    """Resolve the documents into a snapshot, without evaluating a submission.

    Args:
        documents: The documents as returned by any loader, or approve().

    Returns:
        The snapshot dict.

    Raises:
        ResolutionError: When the documents are refused.
    """
    return resolve(documents["organization"], documents["request"], documents["catalogs"],
                   scoped=documents["scoped"], exceptions=documents["exceptions"])


def review(documents):
    """Resolve the documents into a snapshot and evaluate the submission against it.

    Args:
        documents: The documents as returned by load() or approve().

    Returns:
        A tuple (snapshot, report).

    Raises:
        ResolutionError or ReviewError: When the documents are refused.
    """
    snapshot = snapshot_of(documents)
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


def _review_file(name):
    """Return the parsed review.json of a fixture, after checking its name."""
    if name not in NAMES:
        raise ValueError(f"unknown fixture {name!r}; expected one of {NAMES}")
    return load_json(FIXTURES / name / "review.json")


def _submission(name):
    """Return the submission files of a fixture as read from disk."""
    return review_design.read_submission(FIXTURES / name / "submission")


def _shared(name, review):
    """Return the documents that every history of a fixture shares: the profiles, exceptions and core catalog."""
    return {
        "organization": load_json(ORGANIZATION_PATH),
        "scoped": review["scoped"],
        "exceptions": {"schema_version": SCHEMA_VERSION, "exceptions_id": f"{name}-exceptions",
                       "status": ILLUSTRATIVE, "exceptions": review["exceptions"]},
        "catalogs": [load_json(CORE_PATH)],
    }


def _assessment(block):
    """Return an assessment document from the block of a review.json file, with its fixed fields."""
    return dict({"schema_version": SCHEMA_VERSION, "status": ILLUSTRATIVE, "baseline_hash": "",
                 "rules": [], "decision_areas": []},
                **{key: block[key] for key in ASSESSMENT_FIELDS})


def _dispositions(name, records):
    """Return a dispositions document for the given records, with its id derived from the fixture name."""
    return {"schema_version": SCHEMA_VERSION, "dispositions_id": f"{name}-dispositions",
            "status": ILLUSTRATIVE, "dispositions": records}


def _catalog_objects(catalogs):
    """Return every rule and decision area of the catalogs keyed by qualified ref."""
    objects = {}
    for catalog in catalogs:
        for group in ("rules", "decision_areas"):
            for item in catalog[group]:
                objects[f"{catalog['catalog_id']}/{item['id']}"] = item
    return objects
