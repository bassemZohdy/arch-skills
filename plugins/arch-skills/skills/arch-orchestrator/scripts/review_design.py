"""Evaluate one submission against the rules in force: assessments, decisions by people, and the gate.

Usage:
  python scripts/review_design.py baseline FOLDER
  python scripts/review_design.py worksheet --snapshot S --output A
  python scripts/review_design.py evaluate --snapshot S --submission FOLDER --assessment A [--dispositions D] --output R
  python scripts/review_design.py verify REPORT

Exit codes: 0 pass (and success of the other commands), 1 refused or unreadable, 2 usage error, 3 fail,
4 needs_review. A refusal writes no file. The design is in the source repository:
docs/design-review-executor-design.md.
The script judges no rule. It checks that evidence exists in the submitted files, that every result belongs to
this submission and this rule wording, and it computes the outcome and the gate the same way every time. For a
rule that is not applicable it also lists the evidence of its authorized "false" answers that the files do not
contain. That list only informs the reader and never changes an outcome or the gate.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import os
import stat
import sys
from collections import Counter
from pathlib import Path

from dap.persistence import content_hash
from dap.snapshot import resolve_locator
from review_catalog import CatalogError, load_json
from review_documents import (
    RefusalError, content_id, document_problems, emit, id_problems, output_is_free, parse_timestamp, reason, render,
    report_refusal, write_new_file,
)
from review_profile import SEVERITIES, ResolutionError, verify as verify_snapshot

NOT_APPLICABLE = "not_applicable"
UNKNOWN = "unknown"
MOUNT_POINT_TAG = getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", None)  # Windows junctions only; never on POSIX
EXIT_CODES = {"pass": 0, "fail": 3, "needs_review": 4}


class ReviewError(RefusalError):
    """Raised when a document, a submission or a result cannot be used. Attributes: problems."""


def _refuse(problems):
    """Raise ReviewError when any problem has been found."""
    if problems:
        raise ReviewError(problems)


def baseline_hash(files):
    """Return the hash that names a submission: its files, each with its path and the SHA-256 of its bytes.

    Args:
        files: A mapping from a relative POSIX path to the file's bytes.

    Returns:
        The content hash of the sorted list of {"path", "sha256"} rows.

    Raises:
        ReviewError: When files is not a non-empty mapping of text to bytes.
    """
    _refuse(_file_map_problems(files))
    rows = [{"path": path, "sha256": hashlib.sha256(files[path]).hexdigest()} for path in sorted(files)]
    try:
        return content_hash(rows)
    except (TypeError, ValueError, RecursionError) as exc:
        raise ReviewError([f"the submission cannot be hashed: {exc}"]) from exc


def _file_map_problems(files):
    """Return problems with a mapping of submitted files: a non-empty dict of text to bytes, valid as UTF-8."""
    if not isinstance(files, dict):
        return ["submitted files must be a mapping from path to bytes"]
    if not files:
        return ["the submission is empty: it holds no files"]
    problems = []
    for path, data in files.items():
        if not isinstance(path, str):
            problems.append(f"submitted file name is not text: {path!r}")
        elif not _encodable(path):
            problems.append(f"submitted file name cannot be encoded as UTF-8: {path!r}")
        elif not isinstance(data, bytes):
            problems.append(f"submitted file {path} is not bytes")
    return problems


def _encodable(text):
    """Return True when text can be encoded as UTF-8 (no lone surrogates)."""
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def read_submission(folder):
    """Read every file below a submission folder. Every link is refused, wherever it points.

    Args:
        folder: The submission folder.

    Returns:
        A dict from relative POSIX path to the file's bytes, in sorted path order.

    Raises:
        ReviewError: When the folder is missing or holds a link or an unreadable entry.
    """
    root = Path(folder)
    if not root.is_dir():
        raise ReviewError([f"submission folder does not exist: {folder}"])
    files, problems, pending = {}, [], [root]
    while pending:
        pending.extend(_visit(root, pending.pop(), files, problems))
    _refuse(sorted(problems))
    return dict(sorted(files.items()))


def _visit(root, directory, files, problems):
    """Read the entries of one folder; return the sub-folders that still have to be read."""
    try:
        entries = sorted(os.scandir(directory), key=lambda entry: entry.name)
    except OSError as exc:
        problems.append(f"cannot list {_relative(root, directory)}: {reason(exc)}")
        return []
    folders = []
    for entry in entries:
        path = Path(entry.path)
        rel = _relative(root, path)
        try:
            kind = _classify(entry)
        except OSError as exc:
            problems.append(f"cannot read {rel}: {reason(exc)}")
            continue
        if kind == "folder":
            folders.append(path)
        elif kind == "file":
            _read_file(path, rel, files, problems)
        elif kind == "link":
            problems.append(f"{rel} is a link; a submission must hold plain files and folders")
        else:
            problems.append(f"{rel} is not a regular file or folder")
    return folders


def _classify(entry):
    """Return "link", "folder", "file" or "other" for one directory entry, without following any link.

    A Windows junction is a mount point; its reparse tag comes with the entry, so no extra system call is made.
    """
    if entry.is_symlink() or _is_junction(entry):
        return "link"
    if entry.is_dir(follow_symlinks=False):
        return "folder"
    if entry.is_file(follow_symlinks=False):
        return "file"
    return "other"


def _is_junction(entry):
    """Return True when a directory entry is a Windows junction (a mount point), and False on every other platform."""
    if MOUNT_POINT_TAG is None:
        return False
    return getattr(entry.stat(follow_symlinks=False), "st_reparse_tag", 0) == MOUNT_POINT_TAG


def _read_file(path, rel, files, problems):
    """Read one plain file into the files, or record why it cannot be read."""
    try:
        files[rel] = path.read_bytes()
    except OSError as exc:
        problems.append(f"cannot read {rel}: {reason(exc)}")


def _relative(root, path):
    """Return a path relative to the submission folder as a POSIX string."""
    return Path(path).relative_to(root).as_posix()


def _snapshot_problems(snapshot):
    """Return the problems that stop a snapshot from being used: it must verify."""
    try:
        verify_snapshot(snapshot)
    except ResolutionError as exc:
        return list(exc.problems)
    except RecursionError:
        return ["snapshot: is nested too deeply to verify"]
    return []


def _timestamp_problems(document, field, label):
    """Return a problem when a timestamp does not name a real instant with a timezone."""
    if parse_timestamp(document.get(field)) is None:
        return [f"{label}: {field} is not a real date-time with a timezone"]
    return []


def _assessment_problems(assessment):
    """Return the problems of an assessment document: schema, real timestamp and entry-level basics."""
    problems = document_problems("assessment", assessment, "assessment")
    if problems:
        return problems
    return _timestamp_problems(assessment, "assessed_at", "assessment")


def _disposition_problems(dispositions):
    """Return the problems of a dispositions document: schema, timestamps and repeated ids."""
    problems = document_problems("dispositions", dispositions, "dispositions")
    if problems:
        return problems
    for entry in dispositions["dispositions"]:
        problems += _timestamp_problems(entry, "reviewed_at", f"dispositions: {entry['id']}")
    counts = Counter(entry["id"] for entry in dispositions["dispositions"])
    problems += [f"dispositions: {entry_id} appears {count} times"
                 for entry_id, count in sorted(counts.items()) if count > 1]
    return problems


def _definition_problems(snapshot):
    """Return problems where a verified snapshot's embedded catalog objects lack what the executor reads."""
    problems = []
    for entry in snapshot["rules"]:
        definition = entry["definition"]
        if not _is_text(definition.get("statement")):
            problems.append(f"{entry['ref']}: the snapshot's rule has no text statement")
        if not _is_text(definition.get("criterion_id")):
            problems.append(f"{entry['ref']}: the snapshot's rule has no text criterion_id")
        if not _text_list(definition.get("source_refs")):
            problems.append(f"{entry['ref']}: the snapshot's rule has no list of text source_refs")
    for entry in snapshot["decision_areas"]:
        definition = entry["definition"]
        if not _is_text(definition.get("title")):
            problems.append(f"{entry['ref']}: the snapshot's decision area has no text title")
        options = definition.get("options")
        if not isinstance(options, list) or not all(isinstance(o, dict) and _is_text(o.get("id")) for o in options):
            problems.append(f"{entry['ref']}: the snapshot's decision area has no list of options with a text id")
    return problems


def _is_text(value):
    """Return True for a non-empty string that contains a non-space character."""
    return isinstance(value, str) and bool(value.strip())


def _text_list(value):
    """Return True for a list whose items are all text."""
    return isinstance(value, list) and all(_is_text(item) for item in value)


def _stage_one(snapshot, assessment, files, dispositions):
    """Return every problem of the documents themselves (stage 1)."""
    problems = _snapshot_problems(snapshot)
    if not problems:
        problems += _definition_problems(snapshot)
    problems += _assessment_problems(assessment)
    if dispositions is not None:
        problems += _disposition_problems(dispositions)
    problems += _file_map_problems(files)
    return problems


def _selections(snapshot):
    """Return the in-force rules and decision areas of a snapshot by qualified ref."""
    return ({entry["ref"]: entry for entry in snapshot["rules"]},
            {entry["ref"]: entry for entry in snapshot["decision_areas"]})


def _is_applicable(selection, kind):
    """Return False when the snapshot says the selection does not apply to this submission."""
    if kind == "rule":
        return selection["applicability"] != NOT_APPLICABLE
    return selection["expected"] != NOT_APPLICABLE


def _options(selection):
    """Return the option ids of a decision area, as stage 1 has checked them."""
    return {option["id"] for option in selection["definition"]["options"]}


def _binding_problems(snapshot, assessment, files):
    """Return the problems where the files or the assessment do not belong to this snapshot (stage 2)."""
    baseline = snapshot["submission"]["baseline_hash"]
    computed = baseline_hash(files)
    problems = []
    if computed != baseline:
        problems.append(f"the submitted files hash to {computed}, but the snapshot's baseline_hash is {baseline}")
    if assessment["baseline_hash"] != baseline:
        problems.append(f"the assessment's baseline_hash {assessment['baseline_hash']} does not match the "
                        f"snapshot's baseline_hash {baseline}")
    rules, areas = _selections(snapshot)
    for group in ("rules", "decision_areas"):
        counts = Counter(entry["ref"] for entry in assessment[group])
        problems += [f"{ref} is assessed twice" for ref, count in sorted(counts.items()) if count > 1]
    for entry in assessment["decision_areas"]:
        area = areas.get(entry["ref"])
        if area is None or entry["target_hash"] != area["target_hash"] or entry["observed"] == UNKNOWN:
            continue
        if entry["observed"] not in _options(area):
            problems.append(f"{entry['ref']}: observed {entry['observed']} is not an option of this decision area")
    return problems


def _current(selection, kind, entry):
    """Return True when a submitted entry is a usable result: it exists, the selection applies and it is current."""
    return (entry is not None and _is_applicable(selection, kind)
            and entry["target_hash"] == selection["target_hash"])


def _entry_hash(baseline, entry):
    """Return the hash that binds a decision to one result: the baseline and the entry exactly as submitted."""
    return content_hash({"baseline_hash": baseline, "entry": entry})


def _dispositions_in_effect(snapshot, assessment, dispositions):
    """Return (in_effect, not_applied): the decisions that take effect, keyed by target, and the rest with reasons."""
    rules, areas = _selections(snapshot)
    results = _results_by_ref(assessment)
    authorized = set(snapshot["authorities"]["reviews"])
    baseline = snapshot["submission"]["baseline_hash"]
    in_effect, not_applied = {}, []
    for record in sorted((dispositions or {"dispositions": []})["dispositions"], key=lambda d: d["id"]):
        target = record["target"]
        selection, kind = (rules.get(target), "rule") if target in rules else (areas.get(target), "area")
        reasons = []
        if selection is None:
            reasons.append("the target is not in force")
        else:
            entry = results.get(target)
            if not _current(selection, kind, entry):
                reasons.append("there is no current result for the target")
            elif record["assessment_hash"] != _entry_hash(baseline, entry):
                reasons.append("the assessment_hash does not match the current result")
        if record["reviewed_by"] not in authorized:
            reasons.append("reviewed_by is not listed in authorities.reviews")
        if reasons:
            not_applied.append({"id": record["id"], "target": target, "reasons": reasons})
        else:
            in_effect.setdefault(target, []).append(record)
    return in_effect, not_applied


def _results_by_ref(assessment):
    """Return the submitted entries of an assessment keyed by ref (duplicates are refused earlier)."""
    return {entry["ref"]: entry for group in ("rules", "decision_areas") for entry in assessment[group]}


def _stage_three(in_effect):
    """Refuse a target that two decisions in effect both settle (stage 3)."""
    return [f"two dispositions in effect for {target}: {', '.join(r['id'] for r in records)}"
            for target, records in sorted(in_effect.items()) if len(records) > 1]


def _missing_locators(files, locators):
    """Return, in order, the locators that the submitted files do not contain."""
    missing = []
    for locator in locators:
        try:
            found = bool(resolve_locator(files, locator))
        except (ValueError, RecursionError):
            found = False
        if not found:
            missing.append(locator)
    return missing


def _evidence_not_found(files, entry):
    """Return the locators of a submitted entry that the submitted files do not contain."""
    return _missing_locators(files, entry["evidence"])


def _applicability_evidence_not_found(files, selection):
    """Return the evidence texts of the answers that make a rule not applicable and that the files do not contain.

    Only the "false" answers that the resolver counts are considered: those of an authorized person. The texts keep
    the snapshot's order and each text appears once. This is information for the reader: it changes no outcome,
    basis, human review or gate result.
    """
    if selection["applicability"] != NOT_APPLICABLE:
        return []
    texts = []
    for condition in selection["conditions"]:
        answer = condition["determination"]
        if answer and answer["value"] == "false" and answer["authorized"]:
            texts += answer["evidence"]
    return _missing_locators(files, list(dict.fromkeys(texts)))


def _observed_or_result(kind, entry):
    """Return the recorded answer of an entry: its result for a rule, its observed option for an area."""
    return entry["result"] if kind == "rule" else entry["observed"]


def _outcome(selection, kind, entry, usable, missing, rejected):
    """Return (outcome, basis) by the first matching row of the outcome table."""
    if not _is_applicable(selection, kind):
        return NOT_APPLICABLE, "not_applicable"
    if kind == "rule" and selection["applicability"] == "undetermined":
        return UNKNOWN, "applicability_undetermined"
    if entry is None:
        return UNKNOWN, "not_assessed"
    if not usable:
        return UNKNOWN, "assessment_outdated"
    if _observed_or_result(kind, entry) == UNKNOWN:
        return UNKNOWN, "assessed_unknown"
    if missing:
        return UNKNOWN, "evidence_not_found"
    if rejected:
        return UNKNOWN, "review_rejected"
    if kind == "rule":
        return entry["result"], "assessed"
    return ("pass" if entry["observed"] == selection["expected"] else "fail"), "assessed"


def _accepted(selection, kind, entry, outcome):
    """Return True when an exception in effect accepts a failure: for an area, only the option it permits."""
    exception = selection["exception"]
    if outcome != "fail" or exception is None:
        return False
    if kind == "rule":
        return True
    return entry["observed"] == exception.get("permitted_option")


def _assessment_record(kind, entry):
    """Return the assessment as the report shows it, with optional fields filled in."""
    record = {"rationale": entry["rationale"], "evidence": list(entry["evidence"]),
              "affected": list(entry.get("affected", [])), "recommendation": entry.get("recommendation")}
    if kind == "rule":
        record["result"] = entry["result"]
    else:
        record["observed"] = entry["observed"]
    return record


def _human_review(selection, outcome, disposition):
    """Return the human review block: whether it is required and what the decision in effect says."""
    required = bool(selection["human_review"])
    if outcome == NOT_APPLICABLE:
        return {"required": required, "status": "not_needed", "disposition": None}
    if disposition is not None:
        return {"required": required, "status": disposition["decision"], "disposition": copy.deepcopy(disposition)}
    return {"required": required, "status": "pending" if required else "not_needed", "disposition": None}


def _entry_report(selection, kind, entry, context):
    """Return one rule or decision-area entry of the report, with its outcome, basis and human review."""
    ref = selection["ref"]
    definition = selection["definition"]
    usable = _current(selection, kind, entry)
    missing = _evidence_not_found(context["files"], entry) if usable else []
    records = context["in_effect"].get(ref)
    disposition = records[0] if records else None
    rejected = disposition is not None and disposition["decision"] == "rejected"
    outcome, basis = _outcome(selection, kind, entry, usable, missing, rejected)
    record = {
        "ref": ref,
        "enforcement": selection["enforcement"],
        "severity": selection["severity"],
        "outcome": outcome,
        "basis": basis,
        "accepted": _accepted(selection, kind, entry, outcome),
        "assessment": _assessment_record(kind, entry) if usable else None,
        "assessment_hash": _entry_hash(context["baseline"], entry) if usable else None,
        "evidence_not_found": missing,
        "exception": copy.deepcopy(selection["exception"]),
        "human_review": _human_review(selection, outcome, disposition),
    }
    if kind == "rule":
        record.update(_rule_fields(selection, definition))
        record["applicability_evidence_not_found"] = _applicability_evidence_not_found(context["files"], selection)
    else:
        record.update({"title": definition["title"], "target_hash": selection["target_hash"],
                       "expected": selection["expected"]})
    return record


def _rule_fields(selection, definition):
    """Return the fields only a rule has: its wording, its criterion, its sources and its applicability."""
    cid = selection["ref"].split("/")[0]
    return {
        "statement": definition["statement"],
        "criterion_ref": f"{cid}/{definition['criterion_id']}",
        "source_refs": sorted(f"{cid}/{source}" for source in definition["source_refs"]),
        "target_hash": selection["target_hash"],
        "applicability": selection["applicability"],
    }


def _assessments_not_used(rules, areas, assessment):
    """Return the submitted entries that are not used, each with the reasons (outdated, not in force, not needed)."""
    unused = []
    for group, selections, kind in (("rules", rules, "rule"), ("decision_areas", areas, "area")):
        for entry in assessment[group]:
            selection = selections.get(entry["ref"])
            reasons = []
            if selection is None:
                reasons.append("the rule or area is not in force")
            elif not _is_applicable(selection, kind):
                reasons.append("the selection is not applicable")
            elif entry["target_hash"] != selection["target_hash"]:
                reasons.append("the result is outdated: the wording of the rule or area changed")
            if reasons:
                unused.append({"ref": entry["ref"], "reasons": reasons})
    return sorted(unused, key=lambda item: item["ref"])


def _gate_reason(code, effect, refs, severity=None):
    """Return one reason of the gate; refs are given in sorted order by the caller."""
    return {"code": code, "effect": effect, "refs": list(refs), "severity": severity}


def gate(entries, advisory_limits, authority):
    """Compute the gate from the report's rule and decision-area entries.

    Pure: it depends only on its arguments and the severity scale. A failure counts at once, and a selection that
    needs a human review but has no confirmation counts even when it is failing. An advisory selection that is
    unknown, or fails without an accepted exception, counts against every limit at its severity or worse. An
    advisory selection with no severity counts against every limit, so that missing information never adds a pass.

    Args:
        entries: The report's rule and decision-area entries together, each with ref, enforcement, severity,
            outcome, accepted and human_review.
        advisory_limits: The organization's limits by severity: at most this many counted selections.
        authority: "approved" or "unapproved".

    Returns:
        The report's gate object: result, reasons, advisory_limits and accepted_exceptions.
    """
    ordered = sorted(entries, key=lambda entry: entry["ref"])
    reasons = []
    mandatory = [e for e in ordered if e["enforcement"] == "mandatory"]
    failed = [e["ref"] for e in mandatory if e["outcome"] == "fail" and not e["accepted"]]
    if failed:
        reasons.append(_gate_reason("mandatory_failed", "fail", failed))
    unknown = [e["ref"] for e in mandatory if e["outcome"] == UNKNOWN]
    if unknown:
        reasons.append(_gate_reason("mandatory_unknown", "needs_review", unknown))
    unconfirmed = [e["ref"] for e in ordered if e["human_review"]["required"]
                   and e["outcome"] != NOT_APPLICABLE and e["human_review"]["status"] != "confirmed"]
    if unconfirmed:
        reasons.append(_gate_reason("review_not_confirmed", "needs_review", unconfirmed))
    limits_out = []
    for severity in SEVERITIES:
        if severity not in advisory_limits:
            continue
        counted = [e["ref"] for e in ordered if _counts_against(e, severity)]
        limits_out.append({"severity": severity, "max": advisory_limits[severity], "counted": counted})
        if len(counted) > advisory_limits[severity]:
            reasons.append(_gate_reason("advisory_limit_exceeded", "needs_review", counted, severity))
    if not any(e["outcome"] in ("pass", "fail") for e in ordered):
        reasons.append(_gate_reason("nothing_checked", "needs_review", []))
    if authority != "approved":
        reasons.append(_gate_reason("not_approved", "needs_review", []))
    result = "fail" if any(r["effect"] == "fail" for r in reasons) else ("needs_review" if reasons else "pass")
    return {
        "result": result,
        "reasons": reasons,
        "advisory_limits": limits_out,
        "accepted_exceptions": [e["ref"] for e in ordered if e["accepted"]],
    }


def _counts_against(entry, limit_severity):
    """Return True when an advisory entry counts against the limit of one severity (that severity or worse)."""
    if entry["enforcement"] != "advisory":
        return False
    if not (entry["outcome"] == UNKNOWN or (entry["outcome"] == "fail" and not entry["accepted"])):
        return False
    if entry["severity"] is None:
        return True
    return SEVERITIES.index(entry["severity"]) <= SEVERITIES.index(limit_severity)


def _authority(snapshot, assessment, dispositions):
    """Return approved only when the snapshot is approved and neither the assessment nor the decisions are illustrative."""
    illustrative = assessment["status"] == "illustrative" or (
        dispositions is not None and dispositions["status"] == "illustrative")
    return "approved" if snapshot["authority"] == "approved" and not illustrative else "unapproved"


def _inputs(snapshot, assessment, dispositions):
    """Return the inputs block: the snapshot's inputs copied, then the assessment and the decisions identified."""
    inputs = copy.deepcopy(snapshot["inputs"])
    inputs["assessment"] = {
        "id": assessment["assessment_id"], "status": assessment["status"],
        "content_hash": content_hash(assessment), "assessed_by": assessment["assessed_by"],
        "assessed_at": assessment["assessed_at"],
    }
    inputs["dispositions"] = None if dispositions is None else {
        "id": dispositions["dispositions_id"], "status": dispositions["status"],
        "content_hash": content_hash(dispositions),
    }
    return inputs


def _build_report(snapshot, assessment, files, dispositions, in_effect, not_applied):
    """Assemble the report without its id, from documents that have passed stages 1 to 3."""
    rules, areas = _selections(snapshot)
    results = _results_by_ref(assessment)
    context = {"files": files, "baseline": snapshot["submission"]["baseline_hash"], "in_effect": in_effect}
    rule_entries = [_entry_report(rules[ref], "rule", results.get(ref), context) for ref in sorted(rules)]
    area_entries = [_entry_report(areas[ref], "area", results.get(ref), context) for ref in sorted(areas)]
    authority = _authority(snapshot, assessment, dispositions)
    return {
        "schema_version": "1.0.0",
        "report_id": "",
        "snapshot_id": snapshot["snapshot_id"],
        "authority": authority,
        "as_of": snapshot["as_of"],
        "scope_id": snapshot["scope_id"],
        "submission": copy.deepcopy(snapshot["submission"]),
        "inputs": _inputs(snapshot, assessment, dispositions),
        "gate": gate(rule_entries + area_entries, snapshot["gate"]["advisory_limits"], authority),
        "rules": rule_entries,
        "decision_areas": area_entries,
        "assessments_not_used": _assessments_not_used(rules, areas, assessment),
        "dispositions_not_applied": not_applied,
    }


def evaluate(snapshot, assessment, files, dispositions=None):
    """Evaluate a submission against a snapshot and return the report, or refuse with every problem of a stage.

    The inputs are never modified. The function reads no clock, no network and no global state.

    Args:
        snapshot: The parsed evaluation snapshot (schema 1.1.0).
        assessment: The parsed assessment document.
        files: A mapping from relative POSIX path to the submitted file's bytes (see read_submission).
        dispositions: The parsed dispositions document, or None.

    Returns:
        The report as a dict, including its report_id.

    Raises:
        ReviewError: With the problems of the first stage that has any.
    """
    try:
        return _evaluate(snapshot, assessment, files, dispositions)
    except RecursionError:
        raise ReviewError(["the documents are nested too deeply to evaluate"]) from None


def _evaluate(snapshot, assessment, files, dispositions):
    """Run the three stages and build the report."""
    _refuse(_stage_one(snapshot, assessment, files, dispositions))
    _refuse(_binding_problems(snapshot, assessment, files))
    in_effect, not_applied = _dispositions_in_effect(snapshot, assessment, dispositions)
    _refuse(_stage_three(in_effect))
    report = _build_report(snapshot, assessment, files, dispositions, in_effect, not_applied)
    report["report_id"] = content_id(report, "report_id")
    return _checked_report(report)


def _checked_report(report):
    """Return the report if it satisfies its own schema, else raise ReviewError with the schema problems."""
    _refuse(document_problems("report", report, "report"))
    return report


def worksheet(snapshot):
    """Return an assessment to fill in: one entry with the right target_hash for each rule and area that needs a result.

    The empty fields (assessment_id, assessed_by, assessed_at and each rationale) make evaluate refuse it until a
    person fills them in.

    Raises:
        ReviewError: When the snapshot does not verify.
    """
    _refuse(_snapshot_problems(snapshot))
    rules = [{"ref": e["ref"], "target_hash": e["target_hash"], "result": UNKNOWN, "rationale": "", "evidence": []}
             for e in snapshot["rules"] if e["applicability"] != NOT_APPLICABLE]
    areas = [{"ref": e["ref"], "target_hash": e["target_hash"], "observed": UNKNOWN, "rationale": "", "evidence": []}
             for e in snapshot["decision_areas"] if e["expected"] != NOT_APPLICABLE]
    return {
        "schema_version": "1.0.0", "assessment_id": "", "status": "active",
        "baseline_hash": snapshot["submission"]["baseline_hash"], "assessed_by": "", "assessed_at": "",
        "rules": rules, "decision_areas": areas,
    }


def verify(report):
    """Check a report against its schema and its report_id, and return the report_id.

    Raises:
        ReviewError: When the report breaks its schema or its report_id does not match its content.
    """
    _refuse(document_problems("report", report, "report"))
    _refuse(id_problems(report, "report_id", "report"))
    return report["report_id"]


def _command_baseline(args):
    """Print the baseline hash of a submission folder."""
    emit(sys.stdout, baseline_hash(read_submission(args.folder)))
    return 0


def _command_worksheet(args):
    """Write an assessment worksheet for a snapshot to a new file."""
    output = output_is_free(Path(args.output))
    document = worksheet(load_json(args.snapshot))
    write_new_file(output, render(document))
    emit(sys.stdout, f"WROTE {output}")
    return 0


def _command_evaluate(args):
    """Evaluate a submission, write the report to a new file and print the gate. The exit code follows the gate."""
    output = output_is_free(Path(args.output))
    snapshot = load_json(args.snapshot)
    files = read_submission(args.submission)
    assessment = load_json(args.assessment)
    dispositions = load_json(args.dispositions) if args.dispositions else None
    report = evaluate(snapshot, assessment, files, dispositions)
    write_new_file(output, render(report))
    emit(sys.stdout, f"WROTE {output} report_id {report['report_id']}")
    _print_summary(report)
    return EXIT_CODES[report["gate"]["result"]]


def _accepted_text(report):
    """Return each accepted ref in the gate's order with its exception's id and end date, as the document gives it."""
    entries = {entry["ref"]: entry["exception"] for entry in report["rules"] + report["decision_areas"]}
    return ", ".join(_accepted_one(ref, entries[ref]) for ref in report["gate"]["accepted_exceptions"])


def _accepted_one(ref, exception):
    """Return one accepted ref with its exception's id and end date, or a note when the document records no end date."""
    if "expires_at" not in exception:
        return f"{ref} ({exception['id']}, no end date recorded)"
    return f"{ref} ({exception['id']} until {exception['expires_at']})"


def _print_summary(report):
    """Print the gate, the date the report is judged at, each reason, the exceptions and the unsupported evidence."""
    gate_object = report["gate"]
    emit(sys.stdout, f"GATE {gate_object['result']}")
    emit(sys.stdout, f"AS OF {report['as_of']}")
    for item in gate_object["reasons"]:
        severity = f" ({item['severity']})" if item["severity"] else ""
        refs = f": {', '.join(item['refs'])}" if item["refs"] else ""
        emit(sys.stdout, f"- {item['effect']}: {item['code']}{severity}{refs}")
    if gate_object["accepted_exceptions"]:
        emit(sys.stdout, f"ACCEPTED BY EXCEPTION: {_accepted_text(report)}")
    unsupported = [entry["ref"] for entry in report["rules"] if entry["applicability_evidence_not_found"]]
    if unsupported:
        emit(sys.stdout, f"NOT APPLICABLE, BUT ITS EVIDENCE IS NOT IN THE SUBMISSION: {', '.join(unsupported)}")


def _command_verify(args):
    """Verify a report file."""
    report_id = verify(load_json(args.report))
    emit(sys.stdout, f"VERIFIED {args.report} report_id {report_id}")
    return 0


def _parser():
    """Build the command-line parser."""
    parser = argparse.ArgumentParser(description="Evaluate a design submission against a snapshot.")
    commands = parser.add_subparsers(dest="command", required=True)
    baseline_cmd = commands.add_parser("baseline", help="print the baseline hash of a submission folder")
    baseline_cmd.add_argument("folder", help="submission folder")
    baseline_cmd.set_defaults(handler=_command_baseline)
    worksheet_cmd = commands.add_parser("worksheet", help="write an assessment to fill in")
    worksheet_cmd.add_argument("--snapshot", required=True, help="snapshot JSON")
    worksheet_cmd.add_argument("--output", required=True, help="new assessment file; never overwritten")
    worksheet_cmd.set_defaults(handler=_command_worksheet)
    evaluate_cmd = commands.add_parser("evaluate", help="evaluate a submission and write a report")
    evaluate_cmd.add_argument("--snapshot", required=True, help="snapshot JSON")
    evaluate_cmd.add_argument("--submission", required=True, help="submission folder")
    evaluate_cmd.add_argument("--assessment", required=True, help="assessment JSON")
    evaluate_cmd.add_argument("--dispositions", help="dispositions JSON (optional)")
    evaluate_cmd.add_argument("--output", required=True, help="new report file; never overwritten")
    evaluate_cmd.set_defaults(handler=_command_evaluate)
    verify_cmd = commands.add_parser("verify", help="check a report's schema and report_id")
    verify_cmd.add_argument("report", help="report JSON")
    verify_cmd.set_defaults(handler=_command_verify)
    return parser


REFUSAL_HEADERS = {
    "baseline": "REFUSED: no hash computed",
    "worksheet": "REFUSED: no assessment written",
    "evaluate": "REFUSED: no report written",
    "verify": "REFUSED: report does not verify",
}


def main(argv=None):
    """Run the command-line interface and return the process exit code."""
    args = _parser().parse_args(argv)
    try:
        return args.handler(args)
    except ReviewError as exc:
        report_refusal(exc, REFUSAL_HEADERS[args.command])
        return 1
    except CatalogError as exc:
        emit(sys.stderr, f"ERROR: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
