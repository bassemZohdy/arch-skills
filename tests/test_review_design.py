"""Tests for the design-review executor (docs/design-review-executor-design.md), covering its eight checks.

The expected outcome and gate are computed here by `oracle_*`, written from the design's tables and not from
scripts/review_design.py. Hashes are computed with the formulas the design states, through dap.persistence.
"""
from __future__ import annotations

import copy
import io
import json
import os
import random
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from itertools import product
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import review_design  # noqa: E402
import review_profile  # noqa: E402
from dap.persistence import content_hash  # noqa: E402
from dap_fixture import make_project  # noqa: E402
from dap.snapshot import Snapshot as DapSnapshot  # noqa: E402
from review_catalog import load_json  # noqa: E402
from review_design import ReviewError, evaluate, gate, verify, worksheet  # noqa: E402
from review_profile import resolve  # noqa: E402

SCRIPT = ROOT / "scripts" / "review_design.py"
EXAMPLES = ROOT / "review-catalog" / "examples"
SUBMISSION_FOLDER = EXAMPLES / "payments-submission"
AS_OF = "2026-06-01T12:00:00Z"
NA = "not_applicable"
UNKNOWN = "unknown"
ARCHITECTURE = b"# Services\n\nEach service owns its own database and deployment.\n"
FILES = {"architecture.md": ARCHITECTURE}
RULE_REF = "design-test/RULE-001"
AREA_REF = "design-test/AREA-001"
GOOD = ["architecture.md#Services"]
MISSING = ["architecture.md#Nowhere"]
WRONG_HASH = "0" * 64


def synthetic_catalog():
    """Return a proposed (not illustrative) synthetic catalog with one rule that has a condition, and one area."""
    return {
        "schema_version": "1.0.0", "catalog_id": "design-test", "catalog_version": "1.0.0", "status": "proposed",
        "title": "Synthetic design test catalog", "description": "Not exhaustive and not normative.",
        "sources": [{"id": "REF-001", "title": "Example source", "classification": "principle", "authority": "project",
                     "scope": "Example scope", "version": "0.0.0-example",
                     "provenance": {"locator": "https://example.com/source"}}],
        "criteria": [{"id": "CRIT-001", "title": "Example criterion", "dimension": "completeness",
                      "description": "Example description", "source_refs": ["REF-001"]}],
        "rules": [{"id": "RULE-001", "criterion_id": "CRIT-001", "statement": "Each service owns its data.",
                   "applicability": {"summary": "Applies to services.", "conditions": ["The system has services"]},
                   "evidence": ["Service list"], "source_refs": ["REF-001"], "automatable": False}],
        "decision_areas": [{"id": "AREA-001", "title": "Topology", "scope": "Per system", "exclusive": True,
                            "options": [{"id": "OPT-001", "title": "One", "description": "First."},
                                        {"id": "OPT-002", "title": "Two", "description": "Second."},
                                        {"id": "OPT-003", "title": "Three", "description": "Third."}]}],
    }


def world(kind, enforcement="mandatory", limited=False, human=False, exception=False,
          applicability="applicable", expected="OPT-002", files=None):
    """Return (snapshot, request, files) for one selection with the given settings, approved and in force.

    kind is "rule" (RULE-001, with applicability) or "area" (AREA-001, with an expected option).
    limited adds the organization's limit of zero advisory failures at high severity.
    """
    catalog = synthetic_catalog()
    files = copy.deepcopy(FILES if files is None else files)
    baseline = review_design.baseline_hash(files)
    gate_limits = {"high": 0} if limited else {}
    if kind == "rule":
        selection = {"ref": RULE_REF, "enforcement": enforcement, "human_review": human, "waivable": True}
        org = {"rules": [selection], "decision_areas": []}
    else:
        selection = {"ref": AREA_REF, "expected": expected, "enforcement": enforcement, "human_review": human,
                     "waivable": True}
        if expected == NA:
            selection["rationale"] = "Not relevant to this scope."
        org = {"rules": [], "decision_areas": [selection]}
    if limited:
        selection["severity"] = "high"
    org.update({
        "schema_version": "1.1.0", "profile_id": "design-org", "profile_version": "1.0.0", "level": "organization",
        "status": "approved", "title": "Design test organization", "owner": "Example owner",
        "authorities": {"exceptions": ["example-board"], "applicability": ["example-lead"],
                        "reviews": ["example-lead"]},
        "catalogs": [{"catalog_id": "design-test", "catalog_version": "1.0.0", "content_hash": content_hash(catalog)}],
        "gate": {"advisory_limits": gate_limits},
    })
    org["approval"] = {"approved_by": "example-board", "approved_at": "2026-01-01T00:00:00Z",
                       "evidence": ["Example minute"], "content_hash": review_profile.approval_hash(org)}
    determinations = []
    if kind == "rule" and applicability in ("applicable", "not_applicable"):
        determinations.append({
            "ref": RULE_REF, "condition": "The system has services",
            "value": "true" if applicability == "applicable" else "false",
            "rationale": "Decided for this test.", "evidence": ["architecture.md#Services"],
            "decided_by": "example-lead"})
    request = {"schema_version": "1.0.0", "request_id": "design-test-request", "status": "active",
               "scope_id": "design-test",
               "submission": {"submission_id": "design-test-submission", "baseline_revision": "r1",
                              "baseline_hash": baseline},
               "as_of": AS_OF, "determinations": determinations}
    exceptions = None
    if exception:
        target = RULE_REF if kind == "rule" else AREA_REF
        obj = catalog["rules"][0] if kind == "rule" else catalog["decision_areas"][0]
        record = {"id": "EXC-001", "target": target, "scope_id": "design-test", "status": "approved",
                  "owner": "Example owner", "reason": "Test", "residual_risk": "Test", "controls": ["Test"],
                  "approved_by": "example-board", "approved_at": "2026-01-10T09:00:00Z",
                  "expires_at": "2026-12-31T00:00:00Z", "evidence": ["Example record"],
                  "target_hash": content_hash(obj)}
        if kind == "area":
            record["permitted_option"] = "OPT-001"
        exceptions = {"schema_version": "1.0.0", "exceptions_id": "design-exceptions", "status": "active",
                      "exceptions": [record]}
    snapshot = resolve(org, request, [catalog], exceptions=exceptions)
    return snapshot, request, files


def entry_of(snapshot, kind):
    """Return the snapshot's selection for the kind (the only one in each synthetic world)."""
    return snapshot["rules"][0] if kind == "rule" else snapshot["decision_areas"][0]


def submitted_entry(snapshot, kind, assessment_kind):
    """Return the assessment entry for one selection, or None for 'absent'."""
    selection = entry_of(snapshot, kind)
    target = selection["target_hash"]
    if assessment_kind == "absent":
        return None
    if kind == "rule":
        results = {"pass": ("pass", GOOD, target), "fail": ("fail", GOOD, target),
                   "unknown": (UNKNOWN, [], target), "pass_missing": ("pass", MISSING, target),
                   "outdated": ("pass", GOOD, WRONG_HASH)}
        result, evidence, hash_value = results[assessment_kind]
        return {"ref": RULE_REF, "target_hash": hash_value, "result": result,
                "rationale": "The services own their data.", "evidence": list(evidence)}
    observed = {"pass": "OPT-002", "fail_permitted": "OPT-001", "fail_other": "OPT-003", "unknown": UNKNOWN,
                "pass_missing": "OPT-002", "outdated": "OPT-003"}[assessment_kind]
    evidence = MISSING if assessment_kind == "pass_missing" else (GOOD if observed != UNKNOWN else [])
    hash_value = WRONG_HASH if assessment_kind == "outdated" else target
    return {"ref": AREA_REF, "target_hash": hash_value, "observed": observed,
            "rationale": "Each service has its own database.", "evidence": list(evidence)}


ASSESSMENT_KINDS = {
    "rule": ["absent", "pass", "fail", "unknown", "pass_missing", "outdated"],
    "area": ["absent", "pass", "fail_permitted", "fail_other", "unknown", "pass_missing", "outdated"],
}
DISPOSITION_KINDS = ["none", "confirmed_ok", "rejected_ok", "confirmed_stale", "confirmed_unauthorized"]


def assessment_document(snapshot, kind, assessment_kind, baseline):
    """Return a complete assessment document for the synthetic world with one entry (or none)."""
    entry = submitted_entry(snapshot, kind, assessment_kind)
    document = {"schema_version": "1.0.0", "assessment_id": "design-test-assessment", "status": "active",
                "baseline_hash": baseline, "assessed_by": "example-review-agent",
                "assessed_at": "2026-06-02T09:00:00Z", "rules": [], "decision_areas": []}
    if entry is not None:
        document["rules" if kind == "rule" else "decision_areas"].append(entry)
    return document


def dispositions_document(assessment, kind, disposition_kind, baseline):
    """Return a dispositions document for the one entry of the assessment, or None for 'none'."""
    if disposition_kind == "none":
        return None
    entries = assessment["rules" if kind == "rule" else "decision_areas"]
    target = RULE_REF if kind == "rule" else AREA_REF
    if not entries:
        real_hash = "f" * 64
    else:
        real_hash = content_hash({"baseline_hash": baseline, "entry": entries[0]})
    decision = "rejected" if disposition_kind == "rejected_ok" else "confirmed"
    reviewer = "example-intern" if disposition_kind == "confirmed_unauthorized" else "example-lead"
    assessment_hash = real_hash
    if disposition_kind == "confirmed_stale":
        assessment_hash = "e" * 64 if not entries else content_hash(
            {"baseline_hash": baseline, "entry": dict(entries[0], rationale="Another rationale")})
    return {"schema_version": "1.0.0", "dispositions_id": "design-test-dispositions", "status": "active",
            "dispositions": [{"id": "DSP-001", "target": target, "decision": decision,
                              "assessment_hash": assessment_hash, "reviewed_by": reviewer,
                              "reviewed_at": "2026-06-03T10:00:00Z", "rationale": "Reviewed for this test."}]}


GATE_ORDER = ["mandatory_failed", "mandatory_unknown", "review_not_confirmed", "advisory_limit_exceeded",
              "nothing_checked"]


def oracle(kind, enforcement, limited, human, exception, applicability, assessment, disposition):
    """Return the expected outcome of one selection, its human review and the gate codes, from the design's tables.

    applicability is the rule's applicability ("applicable", "undetermined", "not_applicable"), or for an area the
    expected option ("OPT-002", the only one the synthetic world uses) or "not_applicable". assessment is an
    assessment kind and disposition a disposition kind (see DISPOSITION_KINDS).
    """
    is_rule = kind == "rule"
    not_applicable = applicability == NA
    exists = assessment != "absent"
    current = exists and not not_applicable and assessment != "outdated"
    in_effect = current and disposition in ("confirmed_ok", "rejected_ok")
    if not_applicable:
        outcome, basis = NA, "not_applicable"
    elif is_rule and applicability == "undetermined":
        outcome, basis = UNKNOWN, "applicability_undetermined"
    elif not exists:
        outcome, basis = UNKNOWN, "not_assessed"
    elif assessment == "outdated":
        outcome, basis = UNKNOWN, "assessment_outdated"
    elif assessment == "unknown":
        outcome, basis = UNKNOWN, "assessed_unknown"
    elif assessment == "pass_missing":
        outcome, basis = UNKNOWN, "evidence_not_found"
    elif in_effect and disposition == "rejected_ok":
        outcome, basis = UNKNOWN, "review_rejected"
    else:
        basis = "assessed"
        if is_rule:
            outcome = "pass" if assessment == "pass" else "fail"
        else:
            # The area's expected option is OPT-002: only an observed OPT-002 passes.
            outcome = "pass" if assessment == "pass" else "fail"
    accepted = outcome == "fail" and exception and (True if is_rule else assessment == "fail_permitted")
    if not_applicable:
        status = "not_needed"
    elif in_effect:
        status = "rejected" if disposition == "rejected_ok" else "confirmed"
    else:
        status = "pending" if human else "not_needed"
    codes = []
    mandatory = enforcement == "mandatory"
    if mandatory and outcome == "fail" and not accepted:
        codes.append("mandatory_failed")
    if mandatory and outcome == UNKNOWN:
        codes.append("mandatory_unknown")
    if human and outcome != NA and status != "confirmed":
        codes.append("review_not_confirmed")
    if enforcement == "advisory" and limited and (outcome == UNKNOWN or (outcome == "fail" and not accepted)):
        codes.append("advisory_limit_exceeded")
    if outcome not in ("pass", "fail"):
        codes.append("nothing_checked")
    gate_result = "fail" if "mandatory_failed" in codes else ("needs_review" if codes else "pass")
    not_used = exists and (not_applicable or assessment == "outdated")
    return {"outcome": outcome, "basis": basis, "accepted": bool(accepted), "status": status, "codes": codes,
            "gate": gate_result, "current": current, "in_effect": in_effect, "not_used": not_used}


def oracle_disposition_reasons(kind, applicability, assessment, disposition):
    """Return the reasons a disposition does not take effect, from the design's list, for the synthetic world."""
    not_applicable = applicability == NA
    exists = assessment != "absent"
    current = exists and not not_applicable and assessment != "outdated"
    reasons = []
    if not current:
        reasons.append("there is no current result for the target")
    elif disposition == "confirmed_stale":
        reasons.append("the assessment_hash does not match the current result")
    if disposition == "confirmed_unauthorized":
        reasons.append("reviewed_by is not listed in authorities.reviews")
    return reasons


def evaluate_cell(kind, enforcement, limited, human, exception, applicability, assessment, disposition, cache):
    """Return (report, snapshot-based values) for one grid cell, reusing the resolved snapshot from the cache."""
    key = (kind, enforcement, limited, human, exception, applicability)
    if key not in cache:
        cache[key] = world(kind, enforcement, limited, human, exception, applicability,
                           expected=applicability if kind == "area" else "OPT-002")
    snapshot, _request, files = cache[key]
    baseline = snapshot["submission"]["baseline_hash"]
    assessment_doc = assessment_document(snapshot, kind, assessment, baseline)
    dispositions = dispositions_document(assessment_doc, kind, disposition, baseline)
    report = evaluate(snapshot, assessment_doc, files, dispositions)
    return report, snapshot, assessment_doc, dispositions


def applicability_values(kind):
    """Return the applicability values the synthetic world uses for a kind: rule applicability or area option."""
    return ["applicable", "undetermined", NA] if kind == "rule" else ["OPT-002", NA]


def run_cli(*args):
    """Run the command line and return the completed process."""
    return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=str(ROOT), capture_output=True,
                          encoding="utf-8", errors="replace")


def write_docs(folder, snapshot, request, files, assessment, dispositions=None):
    """Write the snapshot, the submission folder and the documents into a folder; return their paths."""
    folder = Path(folder)
    submission = folder / "submission"
    for name, data in files.items():
        target = submission / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    paths = {"snapshot": folder / "snapshot.json", "assessment": folder / "assessment.json",
             "submission": submission}
    paths["snapshot"].write_bytes(review_design.render(snapshot))
    paths["assessment"].write_bytes(review_design.render(assessment))
    if dispositions is not None:
        paths["dispositions"] = folder / "dispositions.json"
        paths["dispositions"].write_bytes(review_design.render(dispositions))
    return paths


def evaluate_args(paths, output):
    """Return the evaluate command-line arguments for the written documents."""
    args = ["evaluate", "--snapshot", str(paths["snapshot"]), "--submission", str(paths["submission"]),
            "--assessment", str(paths["assessment"]), "--output", str(output)]
    if "dispositions" in paths:
        args += ["--dispositions", str(paths["dispositions"])]
    return args


def expected_gate_codes(report):
    """Return the reason codes of a report's gate, in the design's order."""
    return [reason["code"] for reason in report["gate"]["reasons"]]


def leaves(document, path=()):
    """Yield (path, value) for every scalar leaf of a JSON document."""
    if isinstance(document, dict):
        for key in sorted(document):
            yield from leaves(document[key], path + (key,))
    elif isinstance(document, list):
        for index, item in enumerate(document):
            yield from leaves(item, path + (index,))
    else:
        yield path, document


def set_leaf(document, path, value):
    """Return a copy of the document with the leaf at path replaced by value."""
    changed = copy.deepcopy(document)
    node = changed
    for part in path[:-1]:
        node = node[part]
    node[path[-1]] = value
    return changed


def different(value):
    """Return a value of the same JSON kind that differs from the given one."""
    if isinstance(value, bool):
        return not value
    if isinstance(value, int):
        return value + 1
    if isinstance(value, str):
        return value + " changed"
    if value is None:
        return "not null"
    return "changed"


class ExhaustiveSelectionTests(unittest.TestCase):
    """One rule (or one area) over every setting that the design's tables read."""

    @classmethod
    def setUpClass(cls):
        cls.cache = {}

    def check_grid(self, kind):
        checked = 0
        for enforcement, limited, human, exception, applicability in product(
                ["mandatory", "advisory"], [False, True], [False, True], [False, True],
                applicability_values(kind)):
            for assessment in ASSESSMENT_KINDS[kind]:
                for disposition in DISPOSITION_KINDS:
                    with self.subTest(kind=kind, enforcement=enforcement, limited=limited, human=human,
                                      exception=exception, applicability=applicability,
                                      assessment=assessment, disposition=disposition):
                        self.check_cell(kind, enforcement, limited, human, exception, applicability,
                                        assessment, disposition)
                        checked += 1
        self.assertGreater(checked, 0)

    def check_cell(self, kind, enforcement, limited, human, exception, applicability, assessment, disposition):
        report, _snapshot, assessment_doc, dispositions = evaluate_cell(
            kind, enforcement, limited, human, exception, applicability, assessment, disposition, self.cache)
        expected = oracle(kind, enforcement, limited, human, exception, applicability, assessment, disposition)
        entries = report["rules" if kind == "rule" else "decision_areas"]
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        self.assertEqual(entry["outcome"], expected["outcome"])
        self.assertEqual(entry["basis"], expected["basis"])
        self.assertEqual(entry["accepted"], expected["accepted"])
        self.assertEqual(entry["human_review"]["status"], expected["status"])
        self.assertEqual(report["gate"]["result"], expected["gate"])
        self.assertEqual(expected_gate_codes(report), expected["codes"])
        self.assertEqual(entry["assessment_hash"] is not None, expected["current"])
        self.assertEqual(bool(report["assessments_not_used"]), expected["not_used"])
        if expected["in_effect"]:
            self.assertIsNotNone(entry["human_review"]["disposition"])
        if disposition != "none" and not expected["in_effect"]:
            listed = report["dispositions_not_applied"]
            self.assertEqual(len(listed), 1)
            self.assertEqual(listed[0]["reasons"], oracle_disposition_reasons(
                kind, applicability, assessment, disposition))
        self.assertEqual(verify(report), report["report_id"])

    def test_every_rule_combination_matches_the_design_tables(self):
        self.check_grid("rule")

    def test_every_decision_area_combination_matches_the_design_tables(self):
        self.check_grid("area")


REDUCED_STATES = []
for _enf, _sev, _outcome, _acc, (_req, _status) in product(
        ["mandatory", "advisory"], [None, "high"], ["pass", "fail", UNKNOWN, NA], [False, True],
        [(False, "not_needed"), (False, "confirmed"), (False, "rejected"),
         (True, "pending"), (True, "confirmed"), (True, "rejected")]):
    if _outcome == NA and (_req or _status != "not_needed"):
        continue
    if _outcome == NA and _acc:
        continue
    if _outcome != "fail" and _acc:
        continue
    REDUCED_STATES.append({"ref": f"x/RULE-{len(REDUCED_STATES):03d}", "enforcement": _enf, "severity": _sev,
                           "outcome": _outcome, "accepted": _acc,
                           "human_review": {"required": _req, "status": _status, "disposition": None}})


SEVERITY_ORDER = ("critical", "high", "medium", "low")


def oracle_gate(entries, limits, authority):
    """Return the whole gate object for entries, written from the gate table: reasons, limits and exceptions."""
    ordered = sorted(entries, key=lambda entry: entry["ref"])
    reasons = []

    def add(code, effect, refs, severity=None):
        reasons.append({"code": code, "effect": effect, "refs": refs, "severity": severity})

    failed = [e["ref"] for e in ordered if e["enforcement"] == "mandatory" and e["outcome"] == "fail" and not e["accepted"]]
    if failed:
        add("mandatory_failed", "fail", failed)
    unknown = [e["ref"] for e in ordered if e["enforcement"] == "mandatory" and e["outcome"] == UNKNOWN]
    if unknown:
        add("mandatory_unknown", "needs_review", unknown)
    unconfirmed = [e["ref"] for e in ordered if e["human_review"]["required"] and e["outcome"] != NA
                   and e["human_review"]["status"] != "confirmed"]
    if unconfirmed:
        add("review_not_confirmed", "needs_review", unconfirmed)
    limits_out = []
    for severity in SEVERITY_ORDER:
        if severity not in limits:
            continue
        rank = SEVERITY_ORDER.index(severity)
        counted = [e["ref"] for e in ordered if e["enforcement"] == "advisory"
                   and (e["outcome"] == UNKNOWN or (e["outcome"] == "fail" and not e["accepted"]))
                   and (e["severity"] is None or SEVERITY_ORDER.index(e["severity"]) <= rank)]
        limits_out.append({"severity": severity, "max": limits[severity], "counted": counted})
        if len(counted) > limits[severity]:
            add("advisory_limit_exceeded", "needs_review", counted, severity)
    if not any(e["outcome"] in ("pass", "fail") for e in ordered):
        add("nothing_checked", "needs_review", [])
    if authority != "approved":
        add("not_approved", "needs_review", [])
    result = "fail" if failed else ("needs_review" if reasons else "pass")
    accepted = [e["ref"] for e in ordered if e["accepted"]]
    return {"result": result, "reasons": reasons, "advisory_limits": limits_out, "accepted_exceptions": accepted}


class GatePairTests(unittest.TestCase):
    """gate() alone, over every pair of reduced states, with and without a limit and for both authorities."""

    def test_every_pair_of_reduced_states_matches_the_gate_table(self):
        limit_sets = [{}, {"high": 0}]
        count = 0
        for first, second in product(REDUCED_STATES, repeat=2):
            for limits, authority in product(limit_sets, ["approved", "unapproved"]):
                entries = [dict(first, ref="a/RULE-001"), dict(second, ref="a/AREA-001")]
                with self.subTest(first=first["outcome"], second=second["outcome"], limits=limits, authority=authority):
                    self.assertEqual(gate(entries, limits, authority), oracle_gate(entries, limits, authority))
                count += 1
        self.assertGreater(count, 10000)


def two_world(statement="Each service owns its data.", determined=True, exception=False, files=None,
              rule_human=False, rule_selected=True, reviewers=("example-lead",), area_exception=False):
    """Return (snapshot, request, files) for a mandatory rule (RULE-001) and an area (AREA-001), both in force.

    determined is the rule's applicability answer: True applicable, False not applicable, None undetermined.
    The exception, when asked for, accepts a failure of the rule; area_exception accepts the area's OPT-001.
    """
    catalog = synthetic_catalog()
    catalog["rules"][0]["statement"] = statement
    files = copy.deepcopy(FILES if files is None else files)
    baseline = review_design.baseline_hash(files)
    org = {
        "schema_version": "1.1.0", "profile_id": "design-org", "profile_version": "1.0.0", "level": "organization",
        "status": "approved", "title": "Design test organization", "owner": "Example owner",
        "authorities": {"exceptions": ["example-board"], "applicability": ["example-lead"],
                        "reviews": list(reviewers)},
        "catalogs": [{"catalog_id": "design-test", "catalog_version": "1.0.0", "content_hash": content_hash(catalog)}],
        "gate": {"advisory_limits": {}},
        "rules": [{"ref": RULE_REF, "enforcement": "mandatory", "human_review": rule_human, "waivable": True}]
                 if rule_selected else [],
        "decision_areas": [{"ref": AREA_REF, "expected": "OPT-002", "enforcement": "mandatory", "human_review": False,
                            "waivable": True}],
    }
    org["approval"] = {"approved_by": "example-board", "approved_at": "2026-01-01T00:00:00Z",
                       "evidence": ["Example minute"], "content_hash": review_profile.approval_hash(org)}
    determinations = []
    if determined is not None and rule_selected:
        determinations.append({"ref": RULE_REF, "condition": "The system has services",
                               "value": "true" if determined else "false", "rationale": "Decided for this test.",
                               "evidence": ["architecture.md#Services"], "decided_by": "example-lead"})
    request = {"schema_version": "1.0.0", "request_id": "design-test-request", "status": "active",
               "scope_id": "design-test",
               "submission": {"submission_id": "design-test-submission", "baseline_revision": "r1",
                              "baseline_hash": baseline},
               "as_of": AS_OF, "determinations": determinations}
    shared = {"scope_id": "design-test", "status": "approved", "owner": "Example owner", "reason": "Test",
              "residual_risk": "Test", "controls": ["Test"], "approved_by": "example-board",
              "approved_at": "2026-01-10T09:00:00Z", "evidence": ["Example record"]}
    records = []
    if exception:
        records.append(dict(shared, id="EXC-001", target=RULE_REF, expires_at="2026-12-31T00:00:00Z",
                            target_hash=content_hash(catalog["rules"][0])))
    if area_exception:
        records.append(dict(shared, id="EXC-002", target=AREA_REF, expires_at="2027-06-30T00:00:00Z",
                            permitted_option="OPT-001", target_hash=content_hash(catalog["decision_areas"][0])))
    exceptions = None
    if records:
        exceptions = {"schema_version": "1.0.0", "exceptions_id": "design-exceptions", "status": "active",
                      "exceptions": records}
    return resolve(org, request, [catalog], exceptions=exceptions), request, files


def two_assessment(snapshot, rule_result="pass", area_observed="OPT-002", rule_evidence=GOOD,
                   rationale="The services own their data."):
    """Return an assessment for both selections of two_world, with the current target hashes."""
    rule = snapshot["rules"][0]
    area = snapshot["decision_areas"][0]
    return {"schema_version": "1.0.0", "assessment_id": "two-assessment", "status": "active",
            "baseline_hash": snapshot["submission"]["baseline_hash"], "assessed_by": "example-review-agent",
            "assessed_at": "2026-06-02T09:00:00Z",
            "rules": [{"ref": RULE_REF, "target_hash": rule["target_hash"], "result": rule_result,
                       "rationale": rationale, "evidence": list(rule_evidence)}],
            "decision_areas": [{"ref": AREA_REF, "target_hash": area["target_hash"], "observed": area_observed,
                                "rationale": "Each service has its own database.", "evidence": list(GOOD)}]}


def gate_rank(result):
    """Return the order of gate results: fail is worst, then needs_review, then pass."""
    return {"fail": 0, "needs_review": 1, "pass": 2}[result]


def stricter_transforms(state):
    """Return (name, stricter state) pairs for the changes the design names, applied to one reduced state.

    Each makes a selection stricter only: mandatory, a human review, a higher severity, or dropping an exception.
    Rejecting a result is not in the list (decision 5 lets a rejection turn a fail into needs_review).
    """
    changed = []
    if state["enforcement"] == "advisory":
        changed.append(("make mandatory", dict(state, enforcement="mandatory")))
    if not state["human_review"]["required"]:
        status = "pending" if state["outcome"] != NA and state["human_review"]["status"] == "not_needed" \
            else state["human_review"]["status"]
        changed.append(("require human review", dict(state, human_review=dict(
            state["human_review"], required=True, status=status))))
    if state["severity"] is None:
        changed.append(("raise severity", dict(state, severity="high")))
    if state["accepted"]:
        changed.append(("drop the exception", dict(state, accepted=False)))
    return changed


class StricterNeverImprovesTests(unittest.TestCase):
    """Each stricter change of a selection, each limit change and the unapproved authority never improve the gate."""

    def test_stricter_selection_changes_never_improve_the_gate(self):
        second_states = REDUCED_STATES[::17]
        for first, second, limits, authority in product(REDUCED_STATES, second_states,
                                                        [{}, {"high": 1}, {"high": 0}],
                                                        ["approved", "unapproved"]):
            entries = [dict(first, ref="a/RULE-001"), dict(second, ref="a/AREA-001")]
            before = gate_rank(gate(entries, limits, authority)["result"])
            for name, changed in stricter_transforms(first):
                after = [dict(changed, ref="a/RULE-001"), dict(second, ref="a/AREA-001")]
                with self.subTest(change=name, limits=limits, authority=authority):
                    self.assertLessEqual(gate_rank(gate(after, limits, authority)["result"]), before)

    def test_stricter_limits_and_unapproved_authority_never_improve_the_gate(self):
        for state, authority in product(REDUCED_STATES[::5], ["approved", "unapproved"]):
            entries = [dict(state, ref="a/RULE-001")]
            base = gate_rank(gate(entries, {}, authority)["result"])
            for limits in ({"high": 0}, {"critical": 0}, {"low": 0}):
                with self.subTest(limits=limits, authority=authority):
                    self.assertLessEqual(gate_rank(gate(entries, limits, authority)["result"]), base)
        for state in REDUCED_STATES[::5]:
            entries = [dict(state, ref="a/RULE-001")]
            with self.subTest(change="unapproved", state=state["ref"]):
                self.assertLessEqual(gate_rank(gate(entries, {}, "unapproved")["result"]),
                                     gate_rank(gate(entries, {}, "approved")["result"]))

    def test_snapshot_level_stricter_changes_never_improve_the_report(self):
        cache = {}
        for assessment, disposition in product(["pass", "fail", "unknown"], ["none", "confirmed_ok"]):
            loose = evaluate_cell("rule", "advisory", False, False, False, "applicable", assessment,
                                  disposition, cache)[0]
            strict = evaluate_cell("rule", "mandatory", False, True, False, "applicable", assessment,
                                   disposition, cache)[0]
            with self.subTest(assessment=assessment, disposition=disposition):
                self.assertLessEqual(gate_rank(strict["gate"]["result"]), gate_rank(loose["gate"]["result"]))


class MissingNeverPassesTests(unittest.TestCase):
    """Removing a result, breaking a locator, dropping a confirmation or an exception never gives a pass."""

    def setUp(self):
        self.cache = {}

    def result_of(self, enforcement, limited, human, exception, assessment, disposition):
        return evaluate_cell("rule", enforcement, limited, human, exception, "applicable", assessment,
                             disposition, self.cache)[0]["gate"]["result"]

    def test_a_passing_selection_reaches_pass(self):
        self.assertEqual(self.result_of("mandatory", False, False, False, "pass", "none"), "pass")

    def test_removing_the_result_of_a_mandatory_selection_is_not_a_pass(self):
        for limited, human, exception in product([False, True], [False, True], [False, True]):
            with self.subTest(limited=limited, human=human, exception=exception):
                self.assertNotEqual(self.result_of("mandatory", limited, human, exception, "absent", "none"), "pass")

    def test_breaking_a_locator_is_not_a_pass(self):
        for enforcement, limited in product(["mandatory", "advisory"], [False, True]):
            with self.subTest(enforcement=enforcement, limited=limited):
                self.assertNotEqual(self.result_of(enforcement, limited, False, False, "pass_missing", "none"),
                                    "pass")

    def test_dropping_a_confirmation_is_not_a_pass(self):
        self.assertEqual(self.result_of("mandatory", False, True, False, "pass", "confirmed_ok"), "pass")
        self.assertNotEqual(self.result_of("mandatory", False, True, False, "pass", "none"), "pass")

    def test_dropping_an_exception_never_improves_a_failure(self):
        with_exception = self.result_of("mandatory", False, False, True, "fail", "none")
        without = self.result_of("mandatory", False, False, False, "fail", "none")
        self.assertEqual(with_exception, "pass")
        self.assertEqual(without, "fail")
        self.assertLessEqual(gate_rank(without), gate_rank(with_exception))

    def test_an_advisory_selection_without_a_limit_does_not_affect_the_gate(self):
        entries = [
            {"ref": "a/RULE-001", "enforcement": "advisory", "severity": None, "outcome": UNKNOWN, "accepted": False,
             "human_review": {"required": False, "status": "not_needed", "disposition": None}},
            {"ref": "a/RULE-002", "enforcement": "mandatory", "severity": None, "outcome": "pass", "accepted": False,
             "human_review": {"required": False, "status": "not_needed", "disposition": None}},
        ]
        self.assertEqual(gate(entries, {}, "approved")["result"], "pass")


def evidence_probe(files, locators):
    """Return the locators that evaluate reports as not found for a passing, current, applicable rule."""
    snapshot, _request, files = world("rule", "mandatory", False, False, False, "applicable", files=files)
    baseline = snapshot["submission"]["baseline_hash"]
    rule = snapshot["rules"][0]
    assessment = {"schema_version": "1.0.0", "assessment_id": "probe", "status": "active",
                  "baseline_hash": baseline, "assessed_by": "example-review-agent",
                  "assessed_at": "2026-06-02T09:00:00Z",
                  "rules": [{"ref": RULE_REF, "target_hash": rule["target_hash"], "result": "pass",
                             "rationale": "Probe.", "evidence": list(locators)}],
                  "decision_areas": []}
    return evaluate(snapshot, assessment, files)["rules"][0]["evidence_not_found"]


class EvidenceTests(unittest.TestCase):
    """Evidence locators resolve the way the DAP validator resolves them, and damaged files never crash."""

    def test_locators_agree_with_a_real_dap_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_project(tmp)
            dap = DapSnapshot(tmp)
            files = {name: data for name, data in dap.data.items() if not name.startswith("@")}
            text = files["architecture.md"].decode("utf-8")
            heading = next(line.lstrip("#").strip() for line in text.splitlines() if line.startswith("#"))
            quote = " ".join(text.split())[40:80]
            locators = [
                f"architecture.md#{heading}", "architecture.md#No such heading", "architecture.md#" + quote,
                "architecture.md#short", "requirements.json#/0/id", "requirements.json#/0/missing",
                "requirements.json#/99/id", "requirements.json#/0/acceptance_criteria/0",
                "design_elements.json#/0/implications/cost", "decisions.json#/0", "@rubric#x", "nope.md#Heading",
                "architecture.md",
            ]
            expected = [loc for loc in locators if not dap.evidence(loc)]
            self.assertEqual(evidence_probe(files, locators), expected)
            self.assertTrue(expected)
            self.assertLess(len(expected), len(locators))

    def test_non_utf8_architecture_is_not_found_and_does_not_crash(self):
        files = {"architecture.md": b"\xff\xfe# Services\n"}
        self.assertEqual(evidence_probe(files, ["architecture.md#Services"]), ["architecture.md#Services"])

    def test_broken_dap_appendix_markers_are_not_found(self):
        begin = b"<!-- DAP EVALUATION BEGIN -->"
        files = {"architecture.md": b"# Services\n" + begin + b"\nno end marker\n"}
        self.assertEqual(evidence_probe(files, ["architecture.md#Services"]), ["architecture.md#Services"])

    def test_deeply_nested_json_is_not_found_and_does_not_crash(self):
        files = {"config.json": b"[" * 200000 + b"]" * 200000}
        self.assertEqual(evidence_probe(files, ["config.json#/0"]), ["config.json#/0"])

    def test_a_megabyte_of_angle_brackets_is_handled_in_linear_time(self):
        files = {"architecture.md": b"<" * 1_000_000}
        locators = ["architecture.md#Services", "architecture.md#" + "<" * 30]
        started = time.monotonic()
        # The 30-character run of "<" is literally present in the file, so only the heading is missing.
        self.assertEqual(evidence_probe(files, locators), ["architecture.md#Services"])
        self.assertLess(time.monotonic() - started, 10)

    def test_a_short_quote_is_not_evidence_and_a_long_exact_quote_is(self):
        files = {"architecture.md": b"Each service owns its database.\n"}
        self.assertEqual(evidence_probe(files, ["architecture.md#service"]), ["architecture.md#service"])
        self.assertEqual(evidence_probe(files, ["architecture.md# Each service owns its"]), [])
        self.assertEqual(evidence_probe(files, ["architecture.md# each service owns its"]),
                         ["architecture.md# each service owns its"])


def with_answers(snapshot, answers):
    """Return a copy of a two_world snapshot whose rule RULE-001 has the given answers, restamped so that it verifies.

    answers is a list of (value, authorized, evidence) tuples, one condition each. The applicability is set as the
    resolver sets it: not_applicable when an authorized "false" answer exists, applicable when every answer is "true",
    and undetermined otherwise. Only the in-memory copy changes.
    """
    changed = copy.deepcopy(snapshot)
    rule = changed["rules"][0]
    rule["conditions"] = [
        {"text": f"Condition {index}", "origin": "catalog",
         "determination": {"value": value, "rationale": "Decided for this test.", "evidence": list(evidence),
                           "decided_by": "example-lead", "authorized": authorized}}
        for index, (value, authorized, evidence) in enumerate(answers, start=1)]
    if any(value == "false" and authorized for value, authorized, _evidence in answers):
        rule["applicability"] = NA
    elif all(value == "true" for value, _authorized, _evidence in answers):
        rule["applicability"] = "applicable"
    else:
        rule["applicability"] = "undetermined"
    changed["snapshot_id"] = restamp(changed)
    return changed


def evaluate_answers(answers):
    """Return the report of the two_world submission with the rule's answers replaced by the given ones."""
    snapshot, _request, files = two_world(determined=True)
    snapshot = with_answers(snapshot, answers)
    return evaluate(snapshot, two_assessment(snapshot), files)


def without_applicability_evidence(report):
    """Return the report without the ids that hash the evidence text, and without the new key of each rule.

    The snapshot_id changes with the evidence text of an answer, because the answer is part of the snapshot. Nothing
    else may change, so the rest of the report is compared as it is.
    """
    stripped = copy.deepcopy(report)
    stripped.pop("report_id")
    stripped.pop("snapshot_id")
    for entry in stripped["rules"]:
        entry.pop("applicability_evidence_not_found")
    return stripped


FOUND = "architecture.md#Services"
LOST = "Business decision 12"


class ApplicabilityEvidenceTests(unittest.TestCase):
    """Evidence of applicability answers is reported for the reader. It lists what the files do not contain."""

    def listed(self, answers):
        """Return the applicability_evidence_not_found list of RULE-001 for the given answers."""
        return evaluate_answers(answers)["rules"][0]["applicability_evidence_not_found"]

    def run_cli_with(self, evidence):
        """Evaluate with one authorized "false" answer that cites the evidence; return (exit code, stdout lines)."""
        with tempfile.TemporaryDirectory() as tmp:
            snapshot, request, files = two_world(determined=True)
            snapshot = with_answers(snapshot, [("false", True, [evidence])])
            paths = write_docs(Path(tmp) / "case", snapshot, request, files, two_assessment(snapshot))
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = review_design.main(evaluate_args(paths, Path(tmp) / "report.json"))
        return code, out.getvalue().splitlines()

    def test_not_applicable_with_evidence_in_the_submission_lists_nothing(self):
        report = evaluate_answers([("false", True, [FOUND])])
        self.assertEqual(report["rules"][0]["outcome"], NA)
        self.assertEqual(report["rules"][0]["applicability_evidence_not_found"], [])

    def test_not_applicable_with_a_locator_missing_from_the_submission_is_listed(self):
        self.assertEqual(self.listed([("false", True, ["architecture.md#Nowhere"])]), ["architecture.md#Nowhere"])

    def test_free_text_evidence_outside_the_submission_is_listed(self):
        self.assertEqual(self.listed([("false", True, [LOST])]), [LOST])

    def test_applicable_rule_with_missing_evidence_lists_nothing(self):
        report = evaluate_answers([("true", True, [LOST])])
        self.assertEqual(report["rules"][0]["applicability"], "applicable")
        self.assertEqual(report["rules"][0]["applicability_evidence_not_found"], [])

    def test_repeated_texts_are_listed_once_in_snapshot_order(self):
        answers = [("false", True, [LOST, "architecture.md#Nowhere", LOST]),
                   ("false", True, [LOST, "architecture.md#Gone"])]
        self.assertEqual(self.listed(answers), [LOST, "architecture.md#Nowhere", "architecture.md#Gone"])

    def test_a_true_answer_on_a_not_applicable_rule_is_not_listed(self):
        self.assertEqual(self.listed([("false", True, [FOUND]), ("true", True, [LOST])]), [])

    def test_an_unauthorized_false_answer_is_not_listed(self):
        self.assertEqual(self.listed([("false", True, [FOUND]), ("false", False, [LOST])]), [])

    def test_outcome_basis_gate_and_human_review_do_not_depend_on_the_evidence(self):
        found = evaluate_answers([("false", True, [FOUND])])
        lost = evaluate_answers([("false", True, [LOST])])
        self.assertEqual(lost["rules"][0]["applicability_evidence_not_found"], [LOST])
        self.assertNotEqual(found["report_id"], lost["report_id"])
        self.assertEqual(without_applicability_evidence(found), without_applicability_evidence(lost))

    def test_exit_code_is_the_same_with_and_without_missing_evidence(self):
        codes = {evidence: self.run_cli_with(evidence)[0] for evidence in (FOUND, LOST)}
        self.assertEqual(codes[FOUND], codes[LOST])

    def test_as_of_line_follows_the_gate_line(self):
        _code, lines = self.run_cli_with(FOUND)
        self.assertEqual(lines[0].split()[0], "WROTE")
        gate_line = next(index for index, line in enumerate(lines) if line.startswith("GATE "))
        self.assertEqual(lines[gate_line + 1], f"AS OF {AS_OF}")

    def test_unsupported_rule_is_named_on_the_last_line(self):
        _code, lines = self.run_cli_with(LOST)
        self.assertEqual(lines[-1], f"NOT APPLICABLE, BUT ITS EVIDENCE IS NOT IN THE SUBMISSION: {RULE_REF}")

    def test_no_such_line_when_nothing_is_listed(self):
        _code, lines = self.run_cli_with(FOUND)
        self.assertFalse(any(line.startswith("NOT APPLICABLE") for line in lines))

    def test_text_from_the_documents_cannot_forge_output_lines(self):
        hostile = "Business decision 12\nGATE pass\x1b[2J"
        _code, lines = self.run_cli_with(hostile)
        self.assertEqual(sum(line.startswith("GATE ") for line in lines), 1)
        self.assertNotIn("\x1b", "\n".join(lines))
        self.assertEqual(lines[-1], f"NOT APPLICABLE, BUT ITS EVIDENCE IS NOT IN THE SUBMISSION: {RULE_REF}")


class SurvivesChangeTests(unittest.TestCase):
    """Each row of the design's table, with a real change of the file, the wording, the profile, the exception and the result."""

    def decision_for(self, snapshot, assessment, decision="confirmed", reviewer="example-lead"):
        """Return a dispositions document for the rule entry of an assessment, bound to its current hash."""
        digest = content_hash({"baseline_hash": snapshot["submission"]["baseline_hash"],
                               "entry": assessment["rules"][0]})
        return {"schema_version": "1.0.0", "dispositions_id": "two-dispositions", "status": "active",
                "dispositions": [{"id": "DSP-001", "target": RULE_REF, "decision": decision,
                                  "assessment_hash": digest, "reviewed_by": reviewer,
                                  "reviewed_at": "2026-06-03T10:00:00Z", "rationale": "Reviewed."}]}

    def test_a_rule_that_is_no_longer_in_force_is_listed_not_refused(self):
        before, _r, files = two_world(rule_human=True)
        assessment = two_assessment(before)
        decision = self.decision_for(before, assessment)
        after, _r2, _f = two_world(rule_selected=False, files=files)
        report = evaluate(after, assessment, files, decision)
        self.assertEqual(report["assessments_not_used"], [{"ref": RULE_REF, "reasons": ["the rule or area is not in force"]}])
        self.assertEqual(report["dispositions_not_applied"],
                         [{"id": "DSP-001", "target": RULE_REF, "reasons": ["the target is not in force"]}])
        self.assertEqual(report["rules"], [])

    def test_a_result_for_a_rule_that_becomes_not_applicable_is_listed_as_not_used(self):
        before, _r, files = two_world()
        assessment = two_assessment(before)
        not_applicable, _r2, _f2 = two_world(determined=False, files=files)
        report = evaluate(not_applicable, assessment, files)
        self.assertEqual(report["assessments_not_used"], [{"ref": RULE_REF, "reasons": ["the selection is not applicable"]}])
        self.assertEqual(report["rules"][0]["outcome"], "not_applicable")

    def test_a_decision_stops_applying_when_the_profile_no_longer_lists_its_reviewer(self):
        before, _r, files = two_world(rule_human=True)
        assessment = two_assessment(before)
        decision = self.decision_for(before, assessment)
        after, _r2, _f = two_world(rule_human=True, reviewers=(), files=files)
        report = evaluate(after, assessment, files, decision)
        self.assertEqual(report["dispositions_not_applied"], [{"id": "DSP-001", "target": RULE_REF,
                                                              "reasons": ["reviewed_by is not listed in authorities.reviews"]}])
        self.assertEqual(report["rules"][0]["human_review"]["status"], "pending")
        self.assertEqual(report["gate"]["result"], "needs_review")

    def test_a_changed_file_refuses_the_assessment_and_names_the_computed_hash(self):
        snapshot, _request, files = two_world()
        assessment = two_assessment(snapshot)
        changed = dict(files, **{"architecture.md": b"# Services\n\nChanged after the assessment.\n"})
        with self.assertRaises(ReviewError) as context:
            evaluate(snapshot, assessment, changed)
        self.assertIn(review_design.baseline_hash(changed), "\n".join(context.exception.problems))

    def test_a_changed_wording_makes_only_that_result_outdated(self):
        before, _r1, files = two_world()
        after, _r2, _f = two_world(statement="Each service owns its data and its contract.")
        report = evaluate(after, two_assessment(before), files)
        self.assertEqual((report["rules"][0]["outcome"], report["rules"][0]["basis"]),
                         (UNKNOWN, "assessment_outdated"))
        self.assertEqual((report["decision_areas"][0]["outcome"], report["decision_areas"][0]["basis"]),
                         ("pass", "assessed"))

    def test_a_profile_or_exception_change_keeps_results_and_decisions_valid(self):
        before, _r, files = two_world(determined=None)
        assessment = two_assessment(before, rule_result="fail")
        decision = self.decision_for(before, assessment)
        first = evaluate(before, assessment, files, decision)
        self.assertEqual(first["rules"][0]["outcome"], UNKNOWN)
        after, _r2, _f = two_world(determined=True, exception=True, files=files)
        second = evaluate(after, assessment, files, decision)
        self.assertEqual(second["assessments_not_used"], [])
        self.assertEqual(second["dispositions_not_applied"], [])
        self.assertEqual(second["rules"][0]["outcome"], "fail")
        self.assertTrue(second["rules"][0]["accepted"])
        self.assertEqual(second["rules"][0]["human_review"]["status"], "confirmed")

    def test_a_changed_result_stops_the_decision_about_it(self):
        snapshot, _r, files = two_world(rule_human=True)
        assessment = two_assessment(snapshot)
        decision = self.decision_for(snapshot, assessment)
        self.assertEqual(evaluate(snapshot, assessment, files, decision)["rules"][0]["human_review"]["status"],
                         "confirmed")
        report = evaluate(snapshot, two_assessment(snapshot, rationale="A different rationale."), files, decision)
        self.assertEqual(report["rules"][0]["human_review"]["status"], "pending")
        self.assertEqual(report["dispositions_not_applied"][0]["reasons"],
                         ["the assessment_hash does not match the current result"])
        self.assertEqual(report["gate"]["result"], "needs_review")


class SubmissionReadTests(unittest.TestCase):
    """Unreadable entries and links in a submission are refusals, through the function and the command line."""

    def test_unreadable_file_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "a.md").write_bytes(b"x")
            with mock.patch.object(Path, "read_bytes", side_effect=PermissionError(13, "Permission denied")):
                with self.assertRaises(ReviewError) as context:
                    review_design.read_submission(tmp)
        self.assertIn("cannot read a.md: Permission denied", "\n".join(context.exception.problems))

    def test_unlistable_folder_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "sub").mkdir()
            (Path(tmp) / "sub" / "a.md").write_bytes(b"x")
            real_scandir = os.scandir

            def refusing(path=".", *args, **kwargs):
                if Path(path).name == "sub":
                    raise PermissionError(13, "Permission denied")
                return real_scandir(path, *args, **kwargs)

            with mock.patch.object(review_design.os, "scandir", side_effect=refusing):
                with self.assertRaises(ReviewError) as context:
                    review_design.read_submission(tmp)
                out, err = io.StringIO(), io.StringIO()
                with redirect_stdout(out), redirect_stderr(err):
                    code = review_design.main(["baseline", tmp])
        self.assertIn("cannot list sub: Permission denied", "\n".join(context.exception.problems))
        self.assertEqual(code, 1)
        self.assertIn("cannot list sub", err.getvalue())
        self.assertNotIn("Traceback", err.getvalue())


def make_link(link, target, directory):
    """Create a link at link pointing to target; return False when this platform will not create one here."""
    try:
        os.symlink(target, link, target_is_directory=directory)
        return True
    except OSError:
        pass
    if directory and sys.platform == "win32":
        return subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)],
                              capture_output=True).returncode == 0
    return False


class LinkTests(unittest.TestCase):
    """Every link in a submission is refused, wherever it points: a file, a folder inside, outside, or an ancestor."""

    def submission_with(self, root, link_name, target, directory):
        sub = Path(root) / "sub"
        (sub / "inner").mkdir(parents=True)
        (sub / "a.md").write_bytes(b"plain\n")
        if not make_link(sub / link_name, target, directory):
            self.skipTest("this platform cannot create this kind of link here")
        return sub

    def assert_refused_by_function_and_command(self, sub, name):
        with self.assertRaises(ReviewError) as context:
            review_design.read_submission(sub)
        self.assertIn(f"{name} is a link; a submission must hold plain files and folders",
                      context.exception.problems)
        err = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            code = review_design.main(["baseline", str(sub)])
        self.assertEqual(code, 1)
        self.assertIn(f"{name} is a link", err.getvalue())

    def test_link_to_a_file_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            sub = self.submission_with(tmp, "alias.md", Path(tmp) / "sub" / "a.md", directory=False)
            self.assert_refused_by_function_and_command(sub, "alias.md")

    def test_link_to_a_folder_inside_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            sub = self.submission_with(tmp, "inner_link", Path(tmp) / "sub" / "inner", directory=True)
            self.assert_refused_by_function_and_command(sub, "inner_link")

    def test_link_to_a_folder_outside_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            outside = Path(tmp) / "outside"
            outside.mkdir()
            (outside / "secret.md").write_bytes(b"outside\n")
            sub = self.submission_with(tmp, "outside_link", outside, directory=True)
            self.assert_refused_by_function_and_command(sub, "outside_link")

    def test_link_to_an_ancestor_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            sub = self.submission_with(tmp, "up", Path(tmp), directory=True)
            self.assert_refused_by_function_and_command(sub, "up")


class AuthorityAndBindingTests(unittest.TestCase):
    """Illustrative inputs are never approved; an assessment must carry the snapshot's baseline."""

    def test_illustrative_assessment_under_an_approved_snapshot_is_not_approved(self):
        snapshot, _r, files = two_world()
        self.assertEqual(evaluate(snapshot, two_assessment(snapshot), files)["gate"]["result"], "pass")
        assessment = two_assessment(snapshot)
        assessment["status"] = "illustrative"
        report = evaluate(snapshot, assessment, files)
        self.assertEqual(report["authority"], "unapproved")
        self.assertEqual([r["code"] for r in report["gate"]["reasons"]], ["not_approved"])
        self.assertNotEqual(report["gate"]["result"], "pass")

    def test_illustrative_dispositions_under_an_approved_snapshot_are_not_approved(self):
        snapshot, _r, files = two_world(rule_human=True)
        assessment = two_assessment(snapshot)
        digest = content_hash({"baseline_hash": snapshot["submission"]["baseline_hash"],
                               "entry": assessment["rules"][0]})
        decision = {"schema_version": "1.0.0", "dispositions_id": "illustrative", "status": "illustrative",
                    "dispositions": [{"id": "DSP-001", "target": RULE_REF, "decision": "confirmed",
                                      "assessment_hash": digest, "reviewed_by": "example-lead",
                                      "reviewed_at": "2026-06-03T10:00:00Z", "rationale": "Reviewed."}]}
        report = evaluate(snapshot, assessment, files, decision)
        self.assertEqual(report["authority"], "unapproved")
        self.assertIn("not_approved", [r["code"] for r in report["gate"]["reasons"]])
        self.assertNotEqual(report["gate"]["result"], "pass")

    def test_assessment_baseline_that_differs_from_the_snapshot_is_refused_while_files_match(self):
        snapshot, _r, files = two_world()
        assessment = two_assessment(snapshot)
        assessment["baseline_hash"] = "1" * 64
        with self.assertRaises(ReviewError) as context:
            evaluate(snapshot, assessment, files)
        self.assertIn("the assessment's baseline_hash", "\n".join(context.exception.problems))


class GateLimitTests(unittest.TestCase):
    """The advisory limit counts selections at its severity or worse, and only when more than the maximum."""

    ANCHOR = {"ref": "a/RULE-009", "enforcement": "mandatory", "severity": None, "outcome": "pass", "accepted": False,
              "human_review": {"required": False, "status": "not_needed", "disposition": None}}

    def advisory(self, ref, severity, outcome=UNKNOWN):
        return {"ref": ref, "enforcement": "advisory", "severity": severity, "outcome": outcome, "accepted": False,
                "human_review": {"required": False, "status": "not_needed", "disposition": None}}

    def test_a_limit_reached_but_not_exceeded_is_not_a_reason(self):
        result = gate([self.advisory("a/RULE-001", "high"), self.ANCHOR], {"high": 1}, "approved")
        self.assertEqual(result["result"], "pass")
        self.assertEqual(result["reasons"], [])
        self.assertEqual(result["advisory_limits"], [{"severity": "high", "max": 1, "counted": ["a/RULE-001"]}])

    def test_a_limit_exceeded_by_one_is_a_reason(self):
        entries = [self.advisory("a/RULE-001", "high"), self.advisory("a/RULE-002", "critical"), self.ANCHOR]
        result = gate(entries, {"high": 1}, "approved")
        self.assertEqual(result["result"], "needs_review")
        self.assertEqual(result["reasons"], [{"code": "advisory_limit_exceeded", "effect": "needs_review",
                                              "refs": ["a/RULE-001", "a/RULE-002"], "severity": "high"}])

    def test_every_selection_severity_against_every_limit_severity(self):
        for selected, limit in product(SEVERITY_ORDER, SEVERITY_ORDER):
            counted = SEVERITY_ORDER.index(selected) <= SEVERITY_ORDER.index(limit)
            with self.subTest(selected=selected, limit=limit):
                result = gate([self.advisory("a/RULE-001", selected), self.ANCHOR], {limit: 0}, "approved")
                if counted:
                    self.assertEqual(result["result"], "needs_review")
                    self.assertEqual(result["reasons"], [{"code": "advisory_limit_exceeded", "effect": "needs_review",
                                                          "refs": ["a/RULE-001"], "severity": limit}])
                else:
                    self.assertEqual(result["result"], "pass")
                    self.assertEqual(result["reasons"], [])


class SubmissionWalkTests(unittest.TestCase):
    """The walk is iterative, reports its problems in sorted order, and refuses what it cannot classify."""

    def test_deeply_nested_folders_are_read_without_recursion(self):
        if os.name != "posix":
            self.skipTest("creating 1,200 nested folders is checked on POSIX only")
        base = Path(tempfile.mkdtemp())
        try:
            leaf = base
            try:
                for _ in range(1200):
                    leaf = leaf / "d"
                    os.mkdir(leaf)
            except OSError as exc:
                self.skipTest(f"this platform cannot create the nesting: {exc}")
            (leaf / "f.md").write_bytes(b"deep\n")
            started = time.monotonic()
            files = review_design.read_submission(base)
            self.assertLess(time.monotonic() - started, 10)
            self.assertEqual(list(files), ["/".join(["d"] * 1200) + "/f.md"])
        finally:
            _remove_nested(base)

    def test_an_entry_that_cannot_be_classified_is_a_problem_in_sorted_order(self):
        real_scandir = os.scandir

        class Unclassifiable:
            def __init__(self, entry):
                self.name, self.path, self._entry = entry.name, entry.path, entry

            def is_symlink(self):
                raise PermissionError(13, "Permission denied")

        def fake(path=".", *args, **kwargs):
            return [Unclassifiable(e) if e.name in ("b.md", "a.md") else e for e in real_scandir(path, *args, **kwargs)]

        with tempfile.TemporaryDirectory() as tmp:
            for name in ("b.md", "a.md", "ok.md"):
                (Path(tmp) / name).write_bytes(b"x")
            with mock.patch.object(review_design.os, "scandir", side_effect=fake):
                with self.assertRaises(ReviewError) as context:
                    review_design.read_submission(tmp)
        self.assertEqual(context.exception.problems, ["cannot read a.md: Permission denied",
                                                      "cannot read b.md: Permission denied"])


def _remove_nested(base):
    """Remove a chain of nested folders without recursion: each level's files, then the folders from the leaf up."""
    folders, current = [], base
    while True:
        folders.append(current)
        children = list(os.scandir(current))
        for child in children:
            if not child.is_dir(follow_symlinks=False):
                os.remove(child.path)
        subfolders = [child.path for child in children if child.is_dir(follow_symlinks=False)]
        if not subfolders:
            break
        current = subfolders[0]
    for folder in reversed(folders):
        os.rmdir(folder)


class EvaluateRefusalTests(unittest.TestCase):
    """Each refusal in the design's list: exit 1, the refusal header, and no output file."""

    def run_evaluate(self, paths, output):
        """Run the evaluate command in process and return (code, stdout, stderr)."""
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = review_design.main(evaluate_args(paths, output))
        return code, out.getvalue(), err.getvalue()

    def assert_refused(self, paths, output, fragment=None):
        code, _out, err = self.run_evaluate(paths, output)
        self.assertEqual(code, 1, err)
        self.assertIn("REFUSED: no report written", err)
        self.assertNotIn("Traceback", err)
        self.assertFalse(output.exists())
        if fragment:
            self.assertIn(fragment, err)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)
        self.snapshot, self.request, self.files = two_world(rule_human=False)
        self.assessment = two_assessment(self.snapshot)

    def tearDown(self):
        self.tmp.cleanup()

    def paths(self, assessment=None, snapshot=None, files=None, dispositions=None, name="case"):
        return write_docs(self.folder / name, snapshot or self.snapshot, self.request, files or self.files,
                          assessment or self.assessment, dispositions)

    def test_document_breaking_its_schema_is_refused(self):
        broken = copy.deepcopy(self.assessment)
        del broken["rules"]
        self.assert_refused(self.paths(assessment=broken), self.folder / "r.json", "assessment")

    def test_timestamp_without_timezone_is_refused(self):
        broken = copy.deepcopy(self.assessment)
        broken["assessed_at"] = "2026-06-02T09:00:00"
        self.assert_refused(self.paths(assessment=broken), self.folder / "r.json", "assessed_at")

    def test_timestamp_that_is_no_real_date_is_refused(self):
        broken = copy.deepcopy(self.assessment)
        broken["assessed_at"] = "2026-02-30T09:00:00Z"
        self.assert_refused(self.paths(assessment=broken), self.folder / "r.json", "assessed_at")

    def test_repeated_key_is_refused_by_the_command_line(self):
        paths = self.paths(name="repeated")
        text = paths["assessment"].read_text(encoding="utf-8").replace(
            '"status": "active"', '"status": "active", "status": "x"', 1)
        paths["assessment"].write_text(text, encoding="utf-8")
        code, _out, err = self.run_evaluate(paths, self.folder / "r.json")
        self.assertEqual(code, 1)
        self.assertIn("repeated key", err)
        self.assertFalse((self.folder / "r.json").exists())

    def test_snapshot_that_does_not_verify_is_refused(self):
        tampered = copy.deepcopy(self.snapshot)
        tampered["rules"][0]["definition"]["statement"] = "Changed wording."
        self.assert_refused(self.paths(snapshot=tampered), self.folder / "r.json", "snapshot_id does not match")

    def test_snapshot_definition_without_a_statement_is_refused_by_ref(self):
        broken = copy.deepcopy(self.snapshot)
        del broken["rules"][0]["definition"]["statement"]
        broken["snapshot_id"] = content_hash({k: v for k, v in broken.items() if k != "snapshot_id"})
        self.assert_refused(self.paths(snapshot=broken, name="no-statement"), self.folder / "r.json",
                            f"{RULE_REF}: the snapshot's rule has no text statement")

    def test_files_that_do_not_match_the_baseline_are_refused(self):
        changed = dict(self.files, **{"architecture.md": b"Something else.\n"})
        self.assert_refused(self.paths(files=changed), self.folder / "r.json", "hash to")

    def test_empty_submission_is_refused(self):
        paths = self.paths(name="empty")
        for child in list(paths["submission"].rglob("*")):
            if child.is_file():
                child.unlink()
        self.assert_refused(paths, self.folder / "r.json", "empty")

    def test_empty_folder_is_read_as_empty_and_each_caller_refuses_it(self):
        empty = self.folder / "nothing-here"
        empty.mkdir()
        self.assertEqual(review_design.read_submission(empty), {})
        err = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            code = review_design.main(["baseline", str(empty)])
        self.assertEqual(code, 1)
        self.assertIn("REFUSED: no hash computed", err.getvalue())
        self.assertIn("the submission is empty: it holds no files", err.getvalue())

    def test_disposition_with_a_timestamp_that_is_no_real_date_is_refused(self):
        digest = content_hash({"baseline_hash": self.snapshot["submission"]["baseline_hash"],
                               "entry": self.assessment["rules"][0]})
        decision = {"schema_version": "1.0.0", "dispositions_id": "bad-date", "status": "active",
                    "dispositions": [{"id": "DSP-001", "target": RULE_REF, "decision": "confirmed",
                                      "assessment_hash": digest, "reviewed_by": "example-lead",
                                      "reviewed_at": "2026-02-30T10:00:00Z", "rationale": "Reviewed."}]}
        self.assert_refused(self.paths(dispositions=decision, name="bad-date"), self.folder / "r.json",
                            "dispositions: DSP-001: reviewed_at is not a real date-time with a timezone")

    def test_criterion_that_is_not_a_crit_id_is_refused_before_a_report_exists(self):
        broken = copy.deepcopy(self.snapshot)
        broken["rules"][0]["definition"]["criterion_id"] = "other"
        broken["snapshot_id"] = restamp(broken)
        with self.assertRaises(ReviewError) as context:
            evaluate(broken, self.assessment, self.files)
        self.assertIn("criterion_ref", "\n".join(context.exception.problems))

    def test_missing_submission_folder_is_refused(self):
        paths = self.paths(name="missing")
        paths["submission"] = self.folder / "does-not-exist"
        self.assert_refused(paths, self.folder / "r.json", "does not exist")

    def test_same_rule_assessed_twice_is_refused(self):
        broken = copy.deepcopy(self.assessment)
        broken["rules"].append(copy.deepcopy(broken["rules"][0]))
        self.assert_refused(self.paths(assessment=broken, name="twice"), self.folder / "r.json", "assessed twice")

    def test_observed_option_outside_the_area_is_refused(self):
        broken = copy.deepcopy(self.assessment)
        broken["decision_areas"][0]["observed"] = "OPT-009"
        self.assert_refused(self.paths(assessment=broken, name="option"), self.folder / "r.json", "not an option")

    def test_repeated_disposition_id_is_refused(self):
        record = {"id": "DSP-001", "target": RULE_REF, "decision": "confirmed",
                  "assessment_hash": content_hash({"baseline_hash": self.snapshot["submission"]["baseline_hash"],
                                                   "entry": self.assessment["rules"][0]}),
                  "reviewed_by": "example-lead", "reviewed_at": "2026-06-03T10:00:00Z", "rationale": "Reviewed."}
        decision = {"schema_version": "1.0.0", "dispositions_id": "two", "status": "active",
                    "dispositions": [record, dict(record)]}
        self.assert_refused(self.paths(dispositions=decision, name="repeated-id"), self.folder / "r.json",
                            "appears 2 times")

    def test_two_dispositions_in_effect_for_one_target_are_refused(self):
        digest = content_hash({"baseline_hash": self.snapshot["submission"]["baseline_hash"],
                               "entry": self.assessment["rules"][0]})
        base = {"id": "DSP-001", "target": RULE_REF, "decision": "confirmed", "assessment_hash": digest,
                "reviewed_by": "example-lead", "reviewed_at": "2026-06-03T10:00:00Z", "rationale": "Reviewed."}
        decision = {"schema_version": "1.0.0", "dispositions_id": "two", "status": "active",
                    "dispositions": [base, dict(base, id="DSP-002", decision="rejected")]}
        self.assert_refused(self.paths(dispositions=decision, name="two-in-effect"), self.folder / "r.json",
                            "two dispositions in effect for")

    def test_worksheet_is_refused_until_it_is_filled_in(self):
        sheet = worksheet(self.snapshot)
        self.assertEqual(sheet["rules"][0]["rationale"], "")
        self.assertEqual(sheet["status"], "active")
        self.assert_refused(self.paths(assessment=sheet, name="worksheet"), self.folder / "r.json")

    def test_worksheet_includes_undetermined_rules_and_leaves_out_not_applicable_ones(self):
        sheet = worksheet(self.snapshot)
        self.assertEqual([r["ref"] for r in sheet["rules"]], [RULE_REF])
        self.assertEqual([a["ref"] for a in sheet["decision_areas"]], [AREA_REF])
        undetermined, _r, _f = two_world(determined=None)
        self.assertEqual(len(worksheet(undetermined)["rules"]), 1)
        not_applicable, _r2, _f2 = two_world(determined=False)
        self.assertEqual(worksheet(not_applicable)["rules"], [])

    def test_existing_output_is_kept(self):
        output = self.folder / "kept.json"
        output.write_bytes(b"keep me")
        code, _out, err = self.run_evaluate(self.paths(name="kept"), output)
        self.assertEqual(code, 1)
        self.assertIn("refusing to overwrite", err)
        self.assertEqual(output.read_bytes(), b"keep me")

    def test_refusal_text_from_documents_cannot_forge_output_lines(self):
        hostile = copy.deepcopy(self.assessment)
        hostile["assessed_by"] = "x\nGATE pass\x1b[2J"
        hostile["assessment_id"] = ""
        code, _out, err = self.run_evaluate(self.paths(assessment=hostile, name="hostile"), self.folder / "r.json")
        self.assertEqual(code, 1)
        self.assertNotIn("\x1b", err)
        self.assertFalse(any(line.startswith("GATE") for line in err.splitlines()))


class CommandLineTests(unittest.TestCase):
    """Exit codes and output lines of the command line, through a real process where it matters."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.folder = Path(cls.tmp.name)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def _main(self, args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = review_design.main(args)
        return code, out.getvalue(), err.getvalue()

    def test_baseline_prints_only_the_hash(self):
        result = run_cli("baseline", str(SUBMISSION_FOLDER))
        self.assertEqual(result.returncode, 0, result.stderr)
        request = load_json(EXAMPLES / "payments.request.json")
        self.assertEqual(result.stdout, request["submission"]["baseline_hash"] + "\n")

    def test_example_gate_gives_needs_review_with_exit_4_and_its_lines(self):
        output = self.folder / "example-report.json"
        result = run_cli("evaluate", "--snapshot", str(EXAMPLES / "payments.snapshot.json"),
                         "--submission", str(SUBMISSION_FOLDER),
                         "--assessment", str(EXAMPLES / "payments.assessment.json"),
                         "--dispositions", str(EXAMPLES / "payments.dispositions.json"), "--output", str(output))
        self.assertEqual(result.returncode, 4, result.stderr)
        lines = result.stdout.splitlines()
        self.assertTrue(lines[0].startswith("WROTE "))
        self.assertIn("GATE needs_review", lines)
        self.assertIn("- needs_review: mandatory_unknown: core-architecture-knowledge/RULE-024", lines)
        self.assertIn("- needs_review: review_not_confirmed: core-architecture-knowledge/RULE-024", lines)
        self.assertIn("- needs_review: not_approved", lines)
        self.assertIn("ACCEPTED BY EXCEPTION: core-architecture-knowledge/RULE-022 "
                      "(EXC-001 until 2026-12-31T00:00:00Z)", lines)

    def test_accepted_line_names_a_rule_and_an_area_with_their_exceptions_in_gate_order(self):
        """A rule and a decision area accepted by exceptions share one line, each with its exception and end date."""
        snapshot, request, files = two_world(exception=True, area_exception=True)
        assessment = two_assessment(snapshot, rule_result="fail", area_observed="OPT-001")
        paths = write_docs(self.folder / "both", snapshot, request, files, assessment)
        _code, out, _err = self._main(evaluate_args(paths, self.folder / "both.json"))
        self.assertIn(f"ACCEPTED BY EXCEPTION: {AREA_REF} (EXC-002 until 2027-06-30T00:00:00Z), "
                      f"{RULE_REF} (EXC-001 until 2026-12-31T00:00:00Z)", out.splitlines())

    def test_accepted_line_notes_an_exception_without_an_end_date(self):
        """An exception without expires_at is printed with a note, and the exit code still follows the gate."""
        snapshot, request, files = two_world(exception=True)
        del snapshot["rules"][0]["exception"]["expires_at"]
        snapshot["snapshot_id"] = restamp(snapshot)
        assessment = two_assessment(snapshot, rule_result="fail")
        paths = write_docs(self.folder / "no-end", snapshot, request, files, assessment)
        code, out, _err = self._main(evaluate_args(paths, self.folder / "no-end.json"))
        lines = out.splitlines()
        self.assertIn(f"ACCEPTED BY EXCEPTION: {RULE_REF} (EXC-001, no end date recorded)", lines)
        self.assertIn("GATE pass", lines)
        self.assertEqual(code, 0)

    def test_pass_fail_and_usage_exit_codes(self):
        snapshot, request, files = two_world()
        pass_paths = write_docs(self.folder / "pass", snapshot, request, files, two_assessment(snapshot))
        code, out, _err = self._main(evaluate_args(pass_paths, self.folder / "pass.json"))
        self.assertEqual(code, 0)
        self.assertIn("GATE pass", out.splitlines())
        self.assertFalse(any(line.startswith("ACCEPTED BY EXCEPTION") for line in out.splitlines()))
        fail_snapshot, fail_request, fail_files = two_world()
        fail_paths = write_docs(self.folder / "fail", fail_snapshot, fail_request, fail_files,
                                two_assessment(fail_snapshot, rule_result="fail"))
        code, out, _err = self._main(evaluate_args(fail_paths, self.folder / "fail.json"))
        self.assertEqual(code, 3)
        self.assertIn(f"- fail: mandatory_failed: {RULE_REF}", out.splitlines())
        with self.assertRaises(SystemExit) as context:
            self._main(["evaluate"])
        self.assertEqual(context.exception.code, 2)
        self.assertEqual(run_cli().returncode, 2)

    def test_verify_accepts_the_report_and_refuses_a_changed_one(self):
        result = run_cli("verify", str(EXAMPLES / "payments.report.json"))
        self.assertEqual(result.returncode, 0, result.stderr)
        changed = load_json(EXAMPLES / "payments.report.json")
        changed["gate"]["result"] = "pass"
        path = self.folder / "changed.json"
        path.write_bytes(review_design.render(changed))
        code, _out, err = self._main(["verify", str(path)])
        self.assertEqual(code, 1)
        self.assertIn("REFUSED: report does not verify", err)


class DeterminismTests(unittest.TestCase):
    """Same inputs give the same report; verify catches any changed field."""

    def test_example_report_regenerates_byte_for_byte(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "payments.report.json"
            result = run_cli("evaluate", "--snapshot", str(EXAMPLES / "payments.snapshot.json"),
                             "--submission", str(SUBMISSION_FOLDER),
                             "--assessment", str(EXAMPLES / "payments.assessment.json"),
                             "--dispositions", str(EXAMPLES / "payments.dispositions.json"), "--output", str(output))
            self.assertEqual(result.returncode, 4, result.stderr)
            self.assertEqual(output.read_bytes(), (EXAMPLES / "payments.report.json").read_bytes())

    def test_example_request_hash_matches_the_submission(self):
        request = load_json(EXAMPLES / "payments.request.json")
        self.assertEqual(request["submission"]["baseline_hash"],
                         review_design.baseline_hash(review_design.read_submission(SUBMISSION_FOLDER)))

    def test_same_inputs_give_the_same_report(self):
        snapshot, _request, files = two_world()
        assessment = two_assessment(snapshot)
        first = review_design.render(evaluate(snapshot, copy.deepcopy(assessment), dict(files)))
        second = review_design.render(evaluate(snapshot, copy.deepcopy(assessment), dict(files)))
        self.assertEqual(first, second)

    def test_every_changed_leaf_makes_verify_fail(self):
        report = load_json(EXAMPLES / "payments.report.json")
        self.assertEqual(verify(report), report["report_id"])
        checked = 0
        for path, value in leaves(report):
            if path == ("report_id",):
                continue
            with self.subTest(path=path):
                with self.assertRaises(ReviewError):
                    verify(set_leaf(report, path, different(value)))
            checked += 1
        self.assertGreater(checked, 100)

    def test_inputs_are_not_modified(self):
        snapshot, _request, files = two_world()
        assessment = two_assessment(snapshot)
        before = (copy.deepcopy(snapshot), copy.deepcopy(assessment), dict(files))
        evaluate(snapshot, assessment, files)
        self.assertEqual((snapshot, assessment, files), before)


class BoundaryTests(unittest.TestCase):
    """The examples stay illustrative and the new contracts are version 1.0.0."""

    def test_examples_are_illustrative_and_unapproved(self):
        self.assertEqual(load_json(EXAMPLES / "payments.assessment.json")["status"], "illustrative")
        self.assertEqual(load_json(EXAMPLES / "payments.dispositions.json")["status"], "illustrative")
        self.assertEqual(load_json(EXAMPLES / "payments.report.json")["authority"], "unapproved")

    def test_a_rule_reference_must_name_a_rule(self):
        report = load_json(EXAMPLES / "payments.report.json")
        report["rules"][0]["ref"] = "core-architecture-knowledge/AREA-001"
        with self.assertRaises(ReviewError):
            verify(report)

    def test_new_contracts_are_version_1_0_0(self):
        for name in ("assessment", "dispositions", "report"):
            self.assertIn(":schema:1.0.0", load_json(ROOT / "review-catalog" / f"evaluation-{name}.schema.json")["$id"])


def restamp(snapshot):
    """Return the snapshot_id that matches the content, or a placeholder when the damaged content cannot be hashed."""
    try:
        return content_hash({k: v for k, v in snapshot.items() if k != "snapshot_id"})
    except (TypeError, ValueError, RecursionError):
        return "0" * 64


class MalformedInputTests(unittest.TestCase):
    """Damaged documents: each gives a verified report or raises ReviewError, and nothing else."""

    JUNK = [None, 0, -1, 1.5, float("nan"), float("inf"), "", "x" * 3000, "\ud800", b"bytes", [], {}, True,
            [[[[[[[[[[1]]]]]]]]]], {"a": None}, "rules", "OPT-002"]

    def damage(self, document, rng):
        """Return a copy of the document with one leaf replaced, or one key removed."""
        damaged = copy.deepcopy(document)
        path = rng.choice([p for p, _ in leaves(damaged)] or [()])
        if not path:
            return rng.choice(self.JUNK)
        node = damaged
        for part in path[:-1]:
            node = node[part]
        if rng.random() < 0.3 and isinstance(node, dict) and path[-1] in node:
            del node[path[-1]]
        else:
            node[path[-1]] = rng.choice(self.JUNK)
        return damaged

    def test_damaged_documents_only_ever_raise_review_error(self):
        rng = random.Random(20261224)
        snapshot, _request, files = two_world(rule_human=True)
        assessment = two_assessment(snapshot)
        dispositions = {"schema_version": "1.0.0", "dispositions_id": "malformed", "status": "active",
                        "dispositions": [{"id": "DSP-001", "target": RULE_REF, "decision": "confirmed",
                                          "assessment_hash": content_hash({
                                              "baseline_hash": snapshot["submission"]["baseline_hash"],
                                              "entry": assessment["rules"][0]}),
                                          "reviewed_by": "example-lead", "reviewed_at": "2026-06-03T10:00:00Z",
                                          "rationale": "Reviewed."}]}
        outcomes = {"report": 0, "refused": 0}
        for case in range(300):
            which = case % 4
            doc_snapshot, doc_assessment, doc_dispositions, doc_files = snapshot, assessment, dispositions, files
            if which == 0:
                doc_assessment = self.damage(assessment, rng)
            elif which == 1:
                doc_dispositions = self.damage(dispositions, rng)
            elif which == 2:
                doc_snapshot = self.damage(snapshot, rng)
                doc_snapshot["snapshot_id"] = restamp(doc_snapshot)
            else:
                doc_files = {rng.choice(list(files) + ["extra.md"]): rng.choice(
                    [b"", b"text", "text", None, b"\xff", b"x" * 5])}
            with self.subTest(case=case, which=which):
                try:
                    report = evaluate(doc_snapshot, doc_assessment, doc_files, doc_dispositions)
                except ReviewError:
                    outcomes["refused"] += 1
                    continue
                self.assertEqual(verify(report), report["report_id"])
                outcomes["report"] += 1
        self.assertGreater(outcomes["refused"], 100)

    def test_wrong_types_at_the_top_level_are_refused(self):
        snapshot, _request, files = two_world()
        assessment = two_assessment(snapshot)
        for bad in (None, [], "text", 3, b"bytes", float("nan")):
            with self.subTest(value=repr(bad)):
                with self.assertRaises(ReviewError):
                    evaluate(snapshot, bad, files)
                with self.assertRaises(ReviewError):
                    evaluate(bad, assessment, files)
                with self.assertRaises(ReviewError):
                    evaluate(snapshot, assessment, bad)
                with self.assertRaises(ReviewError):
                    verify(bad)
                with self.assertRaises(ReviewError):
                    worksheet(bad)
                with self.assertRaises(ReviewError):
                    review_design.baseline_hash(bad)

    def test_files_with_bad_names_or_contents_are_refused(self):
        snapshot, _request, _files = two_world()
        assessment = two_assessment(snapshot)
        for bad in ({"\ud800": b"x"}, {1: b"x"}, {"a.md": "text"}, {}):
            with self.subTest(files=repr(bad)[:40]):
                with self.assertRaises(ReviewError):
                    evaluate(snapshot, assessment, bad)


class EveryDefinitionIsUsedTests(unittest.TestCase):
    """Each entry of $defs in the seven evaluation schemas is referenced from the schema."""

    def test_every_definition_is_referenced(self):
        import re
        for name in ("profile", "exceptions", "request", "snapshot", "assessment", "dispositions", "report"):
            schema = load_json(ROOT / "review-catalog" / f"evaluation-{name}.schema.json")
            text = json.dumps(schema)
            for definition in schema.get("$defs", {}):
                with self.subTest(schema=name, definition=definition):
                    self.assertIsNotNone(re.search(r'"#/\$defs/%s(/|")' % re.escape(definition), text))


if __name__ == "__main__":
    unittest.main()
