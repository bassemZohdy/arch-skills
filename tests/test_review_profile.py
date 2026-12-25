"""Tests for the evaluation profile resolver: profiles, exceptions, requests, snapshots and the CLI."""
from __future__ import annotations

import contextlib
import copy
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import review_catalog  # noqa: E402
import review_documents  # noqa: E402
import review_profile  # noqa: E402
from dap import contracts  # noqa: E402
from dap.persistence import content_hash  # noqa: E402
from review_catalog import CatalogError, load_json  # noqa: E402
from review_profile import ResolutionError, check_documents, parse_timestamp, resolve, verify  # noqa: E402

CATALOG_DIR = ROOT / "review-catalog"
EXAMPLES = CATALOG_DIR / "examples"
CORE_PATH = CATALOG_DIR / "catalogs" / "core.catalog.json"
SCRIPT_PATH = ROOT / "scripts" / "review_profile.py"
NA = "not_applicable"
HASH_A = "ab" * 32
CORE = load_json(CORE_PATH)

MINI = {
    "schema_version": "1.0.0",
    "catalog_id": "mini-catalog",
    "catalog_version": "1.0.0",
    "status": "illustrative",
    "title": "Synthetic test catalog",
    "description": "Synthetic catalog for resolver tests. Not exhaustive and not normative.",
    "sources": [{
        "id": "REF-001", "title": "Example source", "classification": "principle", "authority": "project",
        "scope": "Example scope", "version": "0.0.0-example", "provenance": {"locator": "urn:example:mini:source"},
    }],
    "criteria": [{
        "id": "CRIT-001", "title": "Example criterion", "dimension": "completeness",
        "description": "Example description", "source_refs": ["REF-001"],
    }],
    "rules": [
        {"id": "RULE-001", "criterion_id": "CRIT-001", "statement": "Example rule one.",
         "applicability": {"summary": "Applies to example one.", "conditions": ["Condition A"]},
         "evidence": ["Example evidence"], "source_refs": ["REF-001"], "automatable": False},
        {"id": "RULE-002", "criterion_id": "CRIT-001", "statement": "Example rule two.",
         "applicability": {"summary": "Applies to example two.", "conditions": []},
         "evidence": ["Example evidence"], "source_refs": ["REF-001"], "automatable": False},
    ],
    "decision_areas": [{
        "id": "AREA-001", "title": "Example area", "scope": "Example scope", "exclusive": True,
        "options": [
            {"id": "OPT-001", "title": "One", "description": "First option."},
            {"id": "OPT-002", "title": "Two", "description": "Second option."},
            {"id": "OPT-003", "title": "Three", "description": "Third option."},
        ],
    }],
}


def mini_catalog(catalog_id="mini-catalog", statement="Example rule one."):
    """Return a copy of the synthetic catalog with another id and statement for RULE-001."""
    data = copy.deepcopy(MINI)
    data["catalog_id"] = catalog_id
    data["rules"][0]["statement"] = statement
    return data


def mini_org(rules=(), areas=(), catalogs=None):
    """Return an illustrative organization profile pinning the synthetic catalog."""
    if catalogs is None:
        catalogs = [MINI]
    return {
        "schema_version": "1.0.0", "profile_id": "mini-org", "profile_version": "1.0.0",
        "level": "organization", "status": "illustrative", "title": "Mini organization", "owner": "Example owner",
        "authorities": {"exceptions": ["example-board"], "applicability": ["example-lead"]},
        "catalogs": [{"catalog_id": c["catalog_id"], "catalog_version": c["catalog_version"],
                      "content_hash": content_hash(c)} for c in catalogs],
        "rules": list(rules), "decision_areas": list(areas),
    }


def mini_scoped(rules=(), areas=()):
    """Return an illustrative scoped profile extending the synthetic organization."""
    return {
        "schema_version": "1.0.0", "profile_id": "mini-scoped", "profile_version": "1.0.0", "level": "scoped",
        "status": "illustrative", "title": "Mini scope", "owner": "Example owner", "extends": "mini-org",
        "scope_id": "mini", "rules": list(rules), "decision_areas": list(areas),
    }


def mini_request(determinations=()):
    """Return an illustrative request for the synthetic scope."""
    return {
        "schema_version": "1.0.0", "request_id": "mini-request", "status": "illustrative", "scope_id": "mini",
        "submission": {"submission_id": "mini-submission", "baseline_revision": "r1", "baseline_hash": HASH_A},
        "as_of": "2026-06-01T12:00:00Z", "determinations": list(determinations),
    }


def example(name):
    """Return a fresh parsed copy of an illustrative example document."""
    return load_json(EXAMPLES / name)


def payments_docs():
    """Return fresh copies of the payments example: organization, scope, exceptions, request and catalog."""
    return {
        "organization": example("organization.profile.json"),
        "scoped": example("payments.profile.json"),
        "exceptions": example("payments.exceptions.json"),
        "request": example("payments.request.json"),
        "catalogs": [copy.deepcopy(CORE)],
    }


def resolve_docs(docs):
    """Resolve a dict of documents as produced by payments_docs()."""
    return resolve(docs["organization"], docs["request"], docs["catalogs"],
                   scoped=docs.get("scoped"), exceptions=docs.get("exceptions"))


def run_cli(*args, env=None):
    """Run the resolver command line and return the completed process."""
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), *args], cwd=str(ROOT), capture_output=True,
        env=env, encoding="utf-8", errors="replace",
    )


def write_json(directory, name, document, newline="\n", sort_keys=False):
    """Write a document as JSON into a directory and return its path."""
    path = Path(directory) / name
    text = json.dumps(document, indent=2, sort_keys=sort_keys, ensure_ascii=False) + "\n"
    path.write_bytes(text.replace("\n", newline).encode("utf-8"))
    return path


def cli_inputs(directory, docs):
    """Write the payments documents into a directory; return the resolve command-line arguments."""
    args = ["--organization", str(write_json(directory, "org.json", docs["organization"])),
            "--request", str(write_json(directory, "req.json", docs["request"]))]
    for catalog in docs["catalogs"]:
        args += ["--catalog", str(write_json(directory, f"{catalog['catalog_id']}.json", catalog))]
    if docs.get("scoped") is not None:
        args += ["--scoped", str(write_json(directory, "scoped.json", docs["scoped"]))]
    if docs.get("exceptions") is not None:
        args += ["--exceptions", str(write_json(directory, "exc.json", docs["exceptions"]))]
    return args


def strictness_oracle_allows(kind, org, scoped):
    """Return True when the design allows a scoped entry, given the organization entry (None when unselected).

    Written from the design's combination table, not from the resolver.
    """
    if scoped.get("enforcement") == "excluded" and set(scoped) - {"ref", "enforcement", "rationale"}:
        return False
    if org is None:
        if scoped.get("enforcement") in (None, "excluded") or scoped.get("human_review") is None:
            return False
        if kind == "area":
            if scoped.get("expected") is None:
                return False
            if scoped["expected"] == NA and scoped.get("rationale") is None:
                return False
        return True
    if scoped.get("enforcement") == "excluded":
        return org["enforcement"] == "advisory" and scoped.get("rationale") is not None
    if kind == "area" and scoped.get("expected") == NA and scoped.get("rationale") is None:
        return False
    org_waivable = bool(org.get("waivable", False))
    changed = []
    if scoped.get("enforcement") not in (None, org["enforcement"]):
        changed.append("enforcement")
    if scoped.get("human_review") not in (None, org["human_review"]):
        changed.append("human_review")
    if scoped.get("waivable") is not None and scoped["waivable"] != org_waivable:
        changed.append("waivable")
    if kind == "area" and scoped.get("expected") not in (None, org["expected"]):
        changed.append("expected")
    if scoped.get("additional_conditions"):
        changed.append("additional_conditions")
    if org["enforcement"] == "mandatory":
        return not (
            scoped.get("enforcement") == "advisory"
            or (org["human_review"] and scoped.get("human_review") is False)
            or (not org_waivable and scoped.get("waivable") is True)
            or "expected" in changed
            or "additional_conditions" in changed
        )
    return not changed or scoped.get("rationale") is not None


def rule_org_entries():
    """Return every organization rule entry, including the unselected case (None)."""
    entries = [None]
    for enforcement in ("mandatory", "advisory"):
        for human_review in (True, False):
            for waivable in (None, True, False):
                for conditions in (None, ["Org condition"]):
                    entry = {"ref": "mini-catalog/RULE-001", "enforcement": enforcement, "human_review": human_review}
                    if waivable is not None:
                        entry["waivable"] = waivable
                    if conditions is not None:
                        entry["additional_conditions"] = conditions
                    entries.append(entry)
    return entries


def rule_scoped_entries():
    """Return every scoped rule entry: each field omitted or given, with and without rationale."""
    entries = []
    for enforcement in (None, "mandatory", "advisory", "excluded"):
        for human_review in (None, True, False):
            for waivable in (None, True, False):
                for conditions in (None, ["Scoped condition"]):
                    for rationale in (None, "Scoped reason"):
                        entries.append(_build(
                            {"ref": "mini-catalog/RULE-001"}, enforcement=enforcement, human_review=human_review,
                            waivable=waivable, additional_conditions=conditions, rationale=rationale))
    return entries


def area_org_entries():
    """Return every organization decision area entry, including the unselected case (None)."""
    entries = [None]
    for enforcement in ("mandatory", "advisory"):
        for human_review in (True, False):
            for waivable in (None, True, False):
                for expected in ("OPT-002", NA):
                    entry = {"ref": "mini-catalog/AREA-001", "expected": expected,
                             "enforcement": enforcement, "human_review": human_review}
                    if waivable is not None:
                        entry["waivable"] = waivable
                    if expected == NA:
                        entry["rationale"] = "Org reason"
                    entries.append(entry)
    return entries


def area_scoped_entries():
    """Return every scoped decision area entry: each field omitted or given, with and without rationale."""
    entries = []
    for enforcement in (None, "mandatory", "advisory", "excluded"):
        for human_review in (None, True, False):
            for waivable in (None, True, False):
                for expected in (None, "OPT-002", "OPT-003", NA):
                    for rationale in (None, "Scoped reason"):
                        entries.append(_build(
                            {"ref": "mini-catalog/AREA-001"}, enforcement=enforcement, human_review=human_review,
                            waivable=waivable, expected=expected, rationale=rationale))
    return entries


def _build(base, **fields):
    """Return base plus every field whose value is not None."""
    entry = dict(base)
    entry.update({key: value for key, value in fields.items() if value is not None})
    return entry


def outcome(org_entry_list, scoped_entry_list, kind):
    """Resolve the synthetic catalog for one combination; return the snapshot or None when refused."""
    if kind == "rule":
        org = mini_org(rules=[org_entry_list] if org_entry_list else [])
        scoped = mini_scoped(rules=[scoped_entry_list])
    else:
        org = mini_org(areas=[org_entry_list] if org_entry_list else [])
        scoped = mini_scoped(areas=[scoped_entry_list])
    try:
        return resolve(org, mini_request(), [MINI], scoped=scoped)
    except ResolutionError:
        return None


class CombinationTests(unittest.TestCase):
    """Check 1: every organization and scoped combination is refused or at least as strict."""

    def check_kind(self, kind, org_entries, scoped_entries):
        ref = "mini-catalog/RULE-001" if kind == "rule" else "mini-catalog/AREA-001"
        collection = "rules" if kind == "rule" else "decision_areas"
        for org_entry in org_entries:
            for scoped_entry in scoped_entries:
                with self.subTest(org=org_entry, scoped=scoped_entry):
                    snapshot = outcome(org_entry, scoped_entry, kind)
                    allowed = strictness_oracle_allows(kind, org_entry, scoped_entry)
                    self.assertEqual(snapshot is not None, allowed)
                    if snapshot is None or org_entry is None or org_entry["enforcement"] != "mandatory":
                        continue
                    effective = next(item for item in snapshot[collection] if item["ref"] == ref)
                    self.assertEqual(effective["enforcement"], "mandatory")
                    self.assertTrue(effective["human_review"] or not org_entry["human_review"])
                    self.assertFalse(effective["waivable"] and not org_entry.get("waivable", False))
                    if kind == "area":
                        self.assertEqual(effective["expected"], org_entry["expected"])
                    else:
                        self.assertNotIn("Scoped condition", [c["text"] for c in effective["conditions"]])

    def test_every_rule_combination_matches_the_design(self):
        self.check_kind("rule", rule_org_entries(), rule_scoped_entries())

    def test_every_decision_area_combination_matches_the_design(self):
        self.check_kind("area", area_org_entries(), area_scoped_entries())

    def test_mandatory_rule_cannot_be_weakened_to_advisory(self):
        org = mini_org(rules=[{"ref": "mini-catalog/RULE-001", "enforcement": "mandatory", "human_review": True}])
        with self.assertRaises(ResolutionError) as context:
            resolve(org, mini_request(), [MINI], scoped=mini_scoped(
                rules=[{"ref": "mini-catalog/RULE-001", "enforcement": "advisory"}]))
        self.assertIn("mini-catalog/RULE-001", "\n".join(context.exception.problems))

    def test_advisory_change_without_rationale_is_refused(self):
        org = mini_org(rules=[{"ref": "mini-catalog/RULE-001", "enforcement": "advisory", "human_review": False}])
        self.assertIsNone(outcome(org["rules"][0], {"ref": "mini-catalog/RULE-001", "human_review": True}, "rule"))

    def test_advisory_change_with_rationale_is_recorded_as_override(self):
        org = mini_org(rules=[{"ref": "mini-catalog/RULE-001", "enforcement": "advisory", "human_review": False}])
        snapshot = resolve(org, mini_request(), [MINI], scoped=mini_scoped(rules=[
            {"ref": "mini-catalog/RULE-001", "human_review": True, "rationale": "Team needs a person to check"}]))
        self.assertEqual(snapshot["overrides"], [{
            "ref": "mini-catalog/RULE-001", "field": "human_review", "organization": False, "scoped": True,
            "rationale": "Team needs a person to check"}])

    def test_restating_an_organization_value_is_not_recorded(self):
        org = mini_org(rules=[{"ref": "mini-catalog/RULE-001", "enforcement": "advisory", "human_review": False}])
        snapshot = resolve(org, mini_request(), [MINI], scoped=mini_scoped(rules=[
            {"ref": "mini-catalog/RULE-001", "enforcement": "advisory", "human_review": False}]))
        self.assertEqual(snapshot["overrides"], [])
        self.assertEqual(snapshot["rules"][0]["selected_by"], "organization")

    def test_selected_by_and_rationale_describe_the_selection_not_the_change(self):
        org = mini_org(rules=[{"ref": "mini-catalog/RULE-001", "enforcement": "mandatory", "human_review": False,
                               "rationale": "Org reason"}])
        snapshot = resolve(org, mini_request(), [MINI], scoped=mini_scoped(rules=[
            {"ref": "mini-catalog/RULE-001", "human_review": True, "rationale": "Scoped reason"}]))
        rule = snapshot["rules"][0]
        self.assertEqual(rule["selected_by"], "organization")
        self.assertEqual(rule["rationale"], "Org reason")
        self.assertEqual(snapshot["overrides"][0]["rationale"], "Scoped reason")
        self.assertEqual(snapshot["overrides"][0]["field"], "human_review")

    def test_rationale_is_null_when_the_organization_gave_none(self):
        org = mini_org(rules=[{"ref": "mini-catalog/RULE-001", "enforcement": "mandatory", "human_review": False}])
        snapshot = resolve(org, mini_request(), [MINI], scoped=mini_scoped(rules=[
            {"ref": "mini-catalog/RULE-001", "human_review": True}]))
        self.assertEqual(snapshot["rules"][0]["selected_by"], "organization")
        self.assertIsNone(snapshot["rules"][0]["rationale"])

    def test_decision_area_change_keeps_the_organization_as_selector(self):
        org = mini_org(areas=[{"ref": "mini-catalog/AREA-001", "expected": "OPT-002", "enforcement": "advisory",
                               "human_review": False, "rationale": "Org reason"}])
        snapshot = resolve(org, mini_request(), [MINI], scoped=mini_scoped(areas=[
            {"ref": "mini-catalog/AREA-001", "expected": "OPT-003", "rationale": "Scoped reason"}]))
        area = snapshot["decision_areas"][0]
        self.assertEqual(area["selected_by"], "organization")
        self.assertEqual(area["rationale"], "Org reason")
        self.assertEqual(area["expected"], "OPT-003")

    def test_addition_is_selected_by_the_scope_with_its_own_rationale(self):
        snapshot = resolve(mini_org(), mini_request(), [MINI], scoped=mini_scoped(rules=[
            {"ref": "mini-catalog/RULE-002", "enforcement": "advisory", "human_review": False,
             "rationale": "Scoped reason"}]))
        self.assertEqual(snapshot["rules"][0]["selected_by"], "scoped")
        self.assertEqual(snapshot["rules"][0]["rationale"], "Scoped reason")

    def test_duplicate_condition_after_combining_is_refused(self):
        org = mini_org(rules=[{"ref": "mini-catalog/RULE-001", "enforcement": "advisory", "human_review": False,
                               "additional_conditions": ["Org condition"]}])
        with self.assertRaises(ResolutionError) as context:
            resolve(org, mini_request(), [MINI], scoped=mini_scoped(rules=[
                {"ref": "mini-catalog/RULE-001", "additional_conditions": ["Org condition"], "rationale": "x"}]))
        self.assertIn("twice", "\n".join(context.exception.problems))

    def test_non_exclusive_decision_area_is_refused(self):
        catalog = copy.deepcopy(MINI)
        catalog["decision_areas"][0]["exclusive"] = False
        catalog["decision_areas"][0]["options"] = catalog["decision_areas"][0]["options"][:2]
        org = mini_org(catalogs=[catalog], areas=[
            {"ref": "mini-catalog/AREA-001", "expected": "OPT-002", "enforcement": "advisory", "human_review": False}])
        with self.assertRaises(ResolutionError) as context:
            resolve(org, mini_request(), [catalog])
        self.assertIn("exclusive", "\n".join(context.exception.problems))

    def test_expected_option_must_belong_to_the_area(self):
        org = mini_org(areas=[
            {"ref": "mini-catalog/AREA-001", "expected": "OPT-099", "enforcement": "advisory", "human_review": False}])
        with self.assertRaises(ResolutionError) as context:
            resolve(org, mini_request(), [MINI])
        self.assertIn("OPT-099", "\n".join(context.exception.problems))


class ExceptionTests(unittest.TestCase):
    """Check 4: each exception condition alone, including the exact boundaries."""

    def resolve_with(self, exception_changes=None, org_changes=None, request_changes=None):
        docs = payments_docs()
        exception = docs["exceptions"]["exceptions"][0]
        for key, value in (exception_changes or {}).items():
            if value is None:
                exception.pop(key, None)
            else:
                exception[key] = value
        if org_changes:
            for key, value in org_changes.items():
                rule = next(r for r in docs["organization"]["rules"] if r["ref"].endswith("RULE-022"))
                rule[key] = value
        docs["exceptions"]["exceptions"] = [exception]
        docs["request"].update(request_changes or {})
        return resolve_docs(docs)

    def applied_entry(self, snapshot, ref="core-architecture-knowledge/RULE-022"):
        return next(r for r in snapshot["rules"] if r["ref"] == ref)["exception"]

    def reasons(self, snapshot):
        return [" ".join(item["reasons"]) for item in snapshot["exceptions_not_applied"]]

    def test_in_effect_when_every_condition_holds(self):
        snapshot = self.resolve_with()
        self.assertEqual(self.applied_entry(snapshot)["id"], "EXC-001")
        self.assertEqual(snapshot["exceptions_not_applied"], [])

    def test_in_effect_exactly_at_approval_instant(self):
        snapshot = self.resolve_with(request_changes={"as_of": "2026-01-10T09:00:00Z"})
        self.assertEqual(self.applied_entry(snapshot)["id"], "EXC-001")

    def test_not_in_effect_exactly_at_expiry(self):
        snapshot = self.resolve_with(request_changes={"as_of": "2026-12-31T00:00:00Z"})
        self.assertIsNone(self.applied_entry(snapshot))
        self.assertIn("expires_at", " ".join(self.reasons(snapshot)))

    def test_not_in_effect_before_approval(self):
        snapshot = self.resolve_with(request_changes={"as_of": "2026-01-10T08:59:59Z"})
        self.assertIsNone(self.applied_entry(snapshot))
        self.assertIn("before approved_at", " ".join(self.reasons(snapshot)))

    def test_equal_instants_in_different_timezones_count_as_equal(self):
        snapshot = self.resolve_with(
            exception_changes={"approved_at": "2026-01-10T11:00:00+02:00"},
            request_changes={"as_of": "2026-01-10T09:00:00Z"})
        self.assertEqual(self.applied_entry(snapshot)["id"], "EXC-001")
        snapshot = self.resolve_with(
            exception_changes={"expires_at": "2026-06-01T14:00:00+02:00"},
            request_changes={"as_of": "2026-06-01T12:00:00Z"})
        self.assertIsNone(self.applied_entry(snapshot))

    def test_pending_status_is_not_in_effect(self):
        snapshot = self.resolve_with(exception_changes={"status": "pending", "approved_by": None,
                                                        "approved_at": None, "target_hash": None})
        self.assertIsNone(self.applied_entry(snapshot))
        self.assertIn("status is pending", " ".join(self.reasons(snapshot)))

    def test_unauthorized_approver_is_not_in_effect(self):
        snapshot = self.resolve_with(exception_changes={"approved_by": "someone-else"})
        self.assertIsNone(self.applied_entry(snapshot))
        self.assertIn("approved_by", " ".join(self.reasons(snapshot)))

    def test_scope_mismatch_is_not_in_effect(self):
        snapshot = self.resolve_with(exception_changes={"scope_id": "checkout"})
        self.assertIsNone(self.applied_entry(snapshot))
        self.assertIn("scope_id", " ".join(self.reasons(snapshot)))

    def test_changed_target_hash_is_not_in_effect(self):
        snapshot = self.resolve_with(exception_changes={"target_hash": "0" * 64})
        self.assertIsNone(self.applied_entry(snapshot))
        self.assertIn("target_hash", " ".join(self.reasons(snapshot)))

    def test_non_waivable_target_is_not_in_effect(self):
        snapshot = self.resolve_with(org_changes={"waivable": False})
        self.assertIsNone(self.applied_entry(snapshot))
        self.assertIn("not waivable", " ".join(self.reasons(snapshot)))

    def test_scoped_waivable_false_stops_an_exception_on_a_waivable_rule(self):
        docs = payments_docs()
        org_rule = next(r for r in docs["organization"]["rules"] if r["ref"].endswith("RULE-022"))
        self.assertTrue(org_rule["waivable"])
        docs["scoped"]["rules"].append({"ref": "core-architecture-knowledge/RULE-022", "waivable": False})
        snapshot = resolve_docs(docs)
        rule = next(r for r in snapshot["rules"] if r["ref"].endswith("RULE-022"))
        self.assertFalse(rule["waivable"])
        self.assertIsNone(rule["exception"])
        self.assertIn("not waivable", " ".join(self.reasons(snapshot)))

    def test_excluded_target_is_not_in_effect(self):
        docs = payments_docs()
        docs["exceptions"]["exceptions"][0]["target"] = "core-architecture-knowledge/RULE-009"
        docs["exceptions"]["exceptions"][0]["target_hash"] = content_hash(
            next(r for r in CORE["rules"] if r["id"] == "RULE-009"))
        snapshot = resolve_docs(docs)
        self.assertIn("excluded", " ".join(self.reasons(snapshot)))
        self.assertIn("RULE-009", next(r["ref"] for r in snapshot["overrides"] if r["field"] == "enforcement"))

    def test_target_that_exists_nowhere_is_not_a_refusal(self):
        snapshot = self.resolve_with(exception_changes={"target": "core-architecture-knowledge/RULE-999"})
        self.assertIn("does not exist", " ".join(self.reasons(snapshot)))

    def test_timestamp_without_timezone_is_refused_even_when_not_applied(self):
        docs = payments_docs()
        docs["exceptions"]["exceptions"][1]["expires_at"] = "2026-03-01T00:00:00"
        with self.assertRaises(ResolutionError) as context:
            resolve_docs(docs)
        self.assertIn("expires_at", "\n".join(context.exception.problems))

    def test_duplicate_exception_ids_are_refused(self):
        docs = payments_docs()
        docs["exceptions"]["exceptions"][1]["id"] = "EXC-001"
        with self.assertRaises(ResolutionError) as context:
            resolve_docs(docs)
        self.assertIn("EXC-001", "\n".join(context.exception.problems))

    def test_two_exceptions_in_effect_for_one_target_are_refused(self):
        docs = payments_docs()
        docs["exceptions"]["exceptions"][1]["expires_at"] = "2026-12-31T00:00:00Z"
        with self.assertRaises(ResolutionError) as context:
            resolve_docs(docs)
        self.assertIn("RULE-022", "\n".join(context.exception.problems))

    def test_decision_area_exception_names_the_permitted_option(self):
        docs = payments_docs()
        docs["organization"]["decision_areas"][0]["waivable"] = True
        docs["exceptions"]["exceptions"] = [{
            "id": "EXC-010", "target": "core-architecture-knowledge/AREA-001", "scope_id": "payments",
            "status": "approved", "owner": "Example owner", "reason": "Example reason",
            "residual_risk": "Example risk", "controls": [], "approved_by": "example-board",
            "approved_at": "2026-01-10T09:00:00Z", "expires_at": "2026-12-31T00:00:00Z",
            "evidence": ["Example record"], "permitted_option": "OPT-004",
            "target_hash": content_hash(next(a for a in CORE["decision_areas"] if a["id"] == "AREA-001")),
        }]
        snapshot = resolve_docs(docs)
        area = next(a for a in snapshot["decision_areas"] if a["ref"].endswith("AREA-001"))
        self.assertEqual(area["exception"]["id"], "EXC-010")

    def test_decision_area_exception_with_unknown_option_is_not_applied(self):
        docs = payments_docs()
        docs["organization"]["decision_areas"][0]["waivable"] = True
        docs["exceptions"]["exceptions"] = [{
            "id": "EXC-011", "target": "core-architecture-knowledge/AREA-001", "scope_id": "payments",
            "status": "approved", "owner": "Example owner", "reason": "Example reason",
            "residual_risk": "Example risk", "controls": [], "approved_by": "example-board",
            "approved_at": "2026-01-10T09:00:00Z", "expires_at": "2026-12-31T00:00:00Z",
            "evidence": ["Example record"], "permitted_option": "OPT-099",
            "target_hash": content_hash(next(a for a in CORE["decision_areas"] if a["id"] == "AREA-001")),
        }]
        snapshot = resolve_docs(docs)
        self.assertIn("not an option", " ".join(self.reasons(snapshot)))


class ApplicabilityTests(unittest.TestCase):
    """Check 5: missing or unauthorized answers never make a rule not applicable."""

    def applicability(self, determinations):
        docs = payments_docs()
        docs["request"]["determinations"] = determinations
        snapshot = resolve_docs(docs)
        return {r["ref"].split("/")[1]: r["applicability"] for r in snapshot["rules"]}

    def det(self, rule, value, decided_by="example-lead-architect", condition=None):
        source = next(r for r in CORE["rules"] if r["id"] == rule)
        return {"ref": f"core-architecture-knowledge/{rule}", "condition": condition or source["applicability"]["conditions"][0],
                "value": value, "rationale": "Example rationale", "evidence": ["Example evidence"] if value == "false" else [],
                "decided_by": decided_by}

    def test_no_answers_are_undetermined(self):
        self.assertEqual(self.applicability([])["RULE-012"], "undetermined")

    def test_all_true_is_applicable(self):
        self.assertEqual(self.applicability([self.det("RULE-012", "true")])["RULE-012"], "applicable")

    def test_unknown_is_undetermined(self):
        self.assertEqual(self.applicability([self.det("RULE-012", "unknown")])["RULE-012"], "undetermined")

    def test_false_by_an_unauthorized_person_is_undetermined(self):
        result = self.applicability([self.det("RULE-012", "false", decided_by="someone-else")])
        self.assertEqual(result["RULE-012"], "undetermined")

    def test_false_by_an_authority_is_not_applicable(self):
        result = self.applicability([self.det("RULE-012", "false")])
        self.assertEqual(result["RULE-012"], "not_applicable")

    def test_rule_without_any_answer_is_not_turned_into_not_applicable_by_others(self):
        result = self.applicability([self.det("RULE-022", "false", decided_by="someone-else")])
        self.assertEqual(result["RULE-022"], "undetermined")
        self.assertEqual(result["RULE-012"], "undetermined")

    def test_determination_for_missing_rule_is_refused(self):
        docs = payments_docs()
        docs["request"]["determinations"] = [{
            "ref": "core-architecture-knowledge/RULE-999", "condition": "x", "value": "true", "rationale": "x",
            "evidence": [], "decided_by": "example-lead-architect"}]
        with self.assertRaises(ResolutionError) as context:
            resolve_docs(docs)
        self.assertIn("does not exist", "\n".join(context.exception.problems))

    def test_determination_for_rule_not_in_force_is_refused(self):
        docs = payments_docs()
        docs["request"]["determinations"] = [{
            "ref": "core-architecture-knowledge/RULE-009", "condition": "x", "value": "true", "rationale": "x",
            "evidence": [], "decided_by": "example-lead-architect"}]
        with self.assertRaises(ResolutionError) as context:
            resolve_docs(docs)
        self.assertIn("not in force", "\n".join(context.exception.problems))

    def test_determination_for_unknown_condition_is_refused(self):
        docs = payments_docs()
        docs["request"]["determinations"] = [self.det("RULE-012", "true", condition="Not a condition")]
        with self.assertRaises(ResolutionError):
            resolve_docs(docs)

    def test_same_condition_answered_twice_is_refused(self):
        docs = payments_docs()
        docs["request"]["determinations"] = [self.det("RULE-012", "true"), self.det("RULE-012", "unknown")]
        with self.assertRaises(ResolutionError) as context:
            resolve_docs(docs)
        self.assertIn("twice", "\n".join(context.exception.problems))

    def test_summary_is_the_condition_of_a_rule_without_conditions(self):
        catalog = copy.deepcopy(MINI)
        org = mini_org(rules=[{"ref": "mini-catalog/RULE-002", "enforcement": "advisory", "human_review": False}])
        request = mini_request([{"ref": "mini-catalog/RULE-002", "condition": "Applies to example two.",
                                 "value": "true", "rationale": "x", "evidence": [], "decided_by": "example-lead"}])
        snapshot = resolve(org, request, [catalog])
        rule = snapshot["rules"][0]
        self.assertEqual(rule["conditions"][0]["origin"], "applicability_summary")
        self.assertEqual(rule["applicability"], "applicable")


class ReferenceAndPinTests(unittest.TestCase):
    """Layer 2: pins, references and scope checks."""

    def assertRefused(self, org, scoped=None, catalogs=None, request=None, fragment=None):
        with self.assertRaises(ResolutionError) as context:
            resolve(org, request or mini_request(), catalogs if catalogs is not None else [MINI], scoped=scoped)
        if fragment:
            self.assertIn(fragment, "\n".join(context.exception.problems))
        return context.exception

    def test_pinned_but_not_supplied_is_refused(self):
        self.assertRefused(mini_org(), catalogs=[], fragment="not supplied")

    def test_supplied_but_not_pinned_is_refused(self):
        org = mini_org()
        org["catalogs"] = [{"catalog_id": "other", "catalog_version": "1.0.0", "content_hash": "0" * 64}]
        self.assertRefused(org, fragment="not pinned")

    def test_supplied_twice_is_refused(self):
        self.assertRefused(mini_org(), catalogs=[MINI, MINI], fragment="supplied twice")

    def test_pinned_twice_is_refused(self):
        org = mini_org()
        org["catalogs"] = org["catalogs"] * 2
        self.assertRefused(org, fragment="pinned twice")

    def test_version_mismatch_is_refused(self):
        org = mini_org()
        org["catalogs"][0]["catalog_version"] = "2.0.0"
        self.assertRefused(org, fragment="version")

    def test_content_hash_mismatch_is_refused(self):
        org = mini_org()
        org["catalogs"][0]["content_hash"] = "0" * 64
        self.assertRefused(org, fragment="content_hash")

    def test_rule_that_does_not_exist_is_refused(self):
        org = mini_org(rules=[{"ref": "mini-catalog/RULE-404", "enforcement": "advisory", "human_review": False}])
        self.assertRefused(org, fragment="RULE-404")

    def test_area_option_that_does_not_exist_is_refused(self):
        org = mini_org(areas=[{"ref": "mini-catalog/AREA-001", "expected": "OPT-404", "enforcement": "advisory",
                               "human_review": False}])
        self.assertRefused(org, fragment="OPT-404")

    def test_rule_selected_twice_is_refused(self):
        entry = {"ref": "mini-catalog/RULE-001", "enforcement": "advisory", "human_review": False}
        self.assertRefused(mini_org(rules=[entry, dict(entry)]), fragment="twice")

    def test_scoped_reference_to_unpinned_catalog_is_refused(self):
        scoped = mini_scoped(rules=[{"ref": "other-catalog/RULE-001", "enforcement": "advisory", "human_review": False}])
        self.assertRefused(mini_org(), scoped=scoped, fragment="other-catalog")

    def test_scope_mismatch_is_refused(self):
        request = mini_request()
        request["scope_id"] = "elsewhere"
        self.assertRefused(mini_org(), scoped=mini_scoped(), request=request, fragment="scope_id")

    def test_extending_a_different_organization_is_refused(self):
        scoped = mini_scoped()
        scoped["extends"] = "other-org"
        self.assertRefused(mini_org(), scoped=scoped, fragment="extends")

    def test_excluding_a_selection_the_organization_never_made_is_refused(self):
        scoped = mini_scoped(rules=[{"ref": "mini-catalog/RULE-001", "enforcement": "excluded"}])
        self.assertRefused(mini_org(), scoped=scoped, fragment="did not select")

    def test_retired_profile_is_refused(self):
        org = mini_org()
        org["status"] = "retired"
        self.assertRefused(org, fragment="retired")

    def test_approval_hash_mismatch_is_refused(self):
        org = mini_org()
        org["status"] = "approved"
        org["approval"] = {"approved_by": "example-board", "approved_at": "2026-01-01T00:00:00Z",
                           "evidence": ["Example minute"], "content_hash": "0" * 64}
        self.assertRefused(org, fragment="approval")

    def test_wrong_top_level_type_is_a_refusal(self):
        for bad in ([], "text", 3, None):
            with self.subTest(bad=bad):
                with self.assertRaises(ResolutionError):
                    resolve(bad, mini_request(), [MINI])

    def test_catalogs_must_be_a_list(self):
        with self.assertRaises(ResolutionError):
            resolve(mini_org(), mini_request(), MINI)

    def test_text_that_cannot_be_encoded_is_a_refusal(self):
        org = mini_org()
        org["title"] = "bad \ud800 surrogate"
        with self.assertRaises(ResolutionError) as context:
            resolve(org, mini_request(), [MINI])
        self.assertTrue(context.exception.problems)

    def test_non_json_values_are_refused_not_crashing(self):
        org = mini_org()
        org["title"] = float("nan")
        with self.assertRaises(ResolutionError):
            resolve(org, mini_request(), [MINI])

    def test_every_problem_in_a_layer_is_reported_in_a_stable_order(self):
        org = mini_org(rules=[
            {"ref": "mini-catalog/RULE-404", "enforcement": "advisory", "human_review": False},
            {"ref": "mini-catalog/RULE-405", "enforcement": "advisory", "human_review": False},
        ])
        org["catalogs"][0]["content_hash"] = "0" * 64
        scoped = mini_scoped(rules=[{"ref": "other-catalog/RULE-001", "enforcement": "advisory",
                                     "human_review": False}])
        request = mini_request()
        request["scope_id"] = "elsewhere"
        runs = []
        for _ in range(2):
            with self.assertRaises(ResolutionError) as context:
                resolve(org, request, [MINI], scoped=scoped)
            runs.append(context.exception.problems)
        problems = "\n".join(runs[0])
        for fragment in ("content_hash", "RULE-404", "RULE-405", "other-catalog/RULE-001", "scope_id"):
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, problems)
        self.assertEqual(len(runs[0]), len(set(runs[0])))
        self.assertGreaterEqual(len(runs[0]), 5)
        self.assertEqual(runs[0], runs[1])


class TimestampTests(unittest.TestCase):
    """Timestamps must be real date-times with seconds and a timezone; they compare as instants."""

    def test_valid_forms_parse(self):
        self.assertIsNotNone(parse_timestamp("2026-06-01T12:00:00Z"))
        self.assertIsNotNone(parse_timestamp("2026-06-01T12:00:00+02:00"))
        self.assertIsNotNone(parse_timestamp("2026-06-01T12:00:00.123456-05:30"))

    def test_invalid_forms_do_not_parse(self):
        for text in ("2026-06-01T12:00:00", "2026-06-01T12:00Z", "2026-02-30T00:00:00Z",
                     "2026-06-01T12:00:00.1234567Z", "2026-06-01T12:00:00z", "2026-06-01T12:00:00+24:00",
                     "2026-06-01 12:00:00Z", None, 20260601):
            with self.subTest(text=text):
                self.assertIsNone(parse_timestamp(text))

    def test_as_of_without_timezone_is_refused_naming_the_field(self):
        docs = payments_docs()
        docs["request"]["as_of"] = "2026-06-01T12:00:00"
        with self.assertRaises(ResolutionError) as context:
            resolve_docs(docs)
        self.assertIn("as_of", "\n".join(context.exception.problems))

    def test_approved_at_that_is_not_a_real_date_is_refused(self):
        org = mini_org()
        org["status"] = "approved"
        org["approval"] = {"approved_by": "example-board", "approved_at": "2026-02-30T00:00:00Z",
                           "evidence": ["Example minute"], "content_hash": review_profile.approval_hash(org)}
        with self.assertRaises(ResolutionError) as context:
            resolve(org, mini_request(), [MINI])
        self.assertIn("approved_at", "\n".join(context.exception.problems))


class AuthorityTests(unittest.TestCase):
    """authority is approved only when every profile is approved in time and no input is illustrative.

    The approved case is non-illustrative everywhere. Each negative test changes exactly one input from it.
    """

    def build(self, approved_at="2026-01-01T00:00:00Z", org_status="approved", catalog_status="proposed",
              request_status="active", exceptions_status=None, scoped_status=None):
        """Return (organization, request, catalogs, exceptions, scoped) with one input set as named."""
        catalog = copy.deepcopy(MINI)
        catalog["status"] = catalog_status
        catalog["description"] = "Not exhaustive and not normative."
        catalog["sources"][0]["provenance"]["locator"] = "https://example.com/source"
        org = mini_org(rules=[{"ref": "mini-catalog/RULE-001", "enforcement": "advisory", "human_review": False}],
                       catalogs=[catalog])
        org["status"] = org_status
        if org_status == "approved":
            org["approval"] = {"approved_by": "example-board", "approved_at": approved_at,
                               "evidence": ["Example minute"], "content_hash": review_profile.approval_hash(org)}
        request = mini_request()
        request["status"] = request_status
        exceptions = None
        if exceptions_status is not None:
            exceptions = {"schema_version": "1.0.0", "exceptions_id": "mini-exceptions",
                          "status": exceptions_status, "exceptions": []}
        scoped = None
        if scoped_status is not None:
            scoped = mini_scoped()
            scoped["status"] = scoped_status
        return org, request, [catalog], exceptions, scoped

    def authority(self, **changes):
        """Return the authority the resolver assigns to the case built with the given changes."""
        org, request, catalogs, exceptions, scoped = self.build(**changes)
        return resolve(org, request, catalogs, scoped=scoped, exceptions=exceptions)["authority"]

    def test_approved_profile_with_no_illustrative_input_is_approved(self):
        self.assertEqual(self.authority(), "approved")

    def test_approval_after_the_review_time_is_unapproved(self):
        self.assertEqual(self.authority(approved_at="2026-06-01T12:00:01Z"), "unapproved")

    def test_approval_exactly_at_the_review_time_is_still_approved(self):
        self.assertEqual(self.authority(approved_at="2026-06-01T12:00:00Z"), "approved")

    def test_illustrative_request_is_unapproved(self):
        self.assertEqual(self.authority(request_status="illustrative"), "unapproved")

    def test_illustrative_catalog_is_unapproved(self):
        self.assertEqual(self.authority(catalog_status="illustrative"), "unapproved")

    def test_illustrative_exceptions_are_unapproved(self):
        self.assertEqual(self.authority(exceptions_status="illustrative"), "unapproved")

    def test_active_exceptions_keep_the_approved_authority(self):
        self.assertEqual(self.authority(exceptions_status="active"), "approved")

    def test_draft_organization_is_unapproved(self):
        self.assertEqual(self.authority(org_status="draft"), "unapproved")

    def test_draft_scoped_profile_is_unapproved(self):
        self.assertEqual(self.authority(scoped_status="draft"), "unapproved")

    def test_approval_hash_ignores_status_and_approval(self):
        draft = mini_org()
        approved = copy.deepcopy(draft)
        approved["status"] = "approved"
        approved["approval"] = {"approved_by": "example-board", "approved_at": "2026-01-01T00:00:00Z",
                                "evidence": ["Example minute"], "content_hash": review_profile.approval_hash(draft)}
        self.assertEqual(review_profile.approval_hash(approved), review_profile.approval_hash(draft))
        self.assertEqual(review_profile.approval_hash(draft), content_hash({
            key: value for key, value in draft.items() if key not in ("status", "approval")}))


class SnapshotTests(unittest.TestCase):
    """Check 2 and 3: determinism and tamper detection, using the payments example."""

    @classmethod
    def setUpClass(cls):
        cls.example_path = EXAMPLES / "payments.snapshot.json"
        cls.snapshot = load_json(cls.example_path)

    def test_example_snapshot_verifies(self):
        self.assertEqual(verify(self.snapshot), self.snapshot["snapshot_id"])

    def test_every_changed_leaf_makes_verify_fail(self):
        leaves = []

        def walk(node, path):
            if isinstance(node, dict):
                for key in node:
                    walk(node[key], path + [key])
            elif isinstance(node, list):
                for index, item in enumerate(node):
                    walk(item, path + [index])
            else:
                leaves.append(path)

        walk(self.snapshot, [])
        self.assertGreater(len(leaves), 100)
        for path in leaves:
            with self.subTest(path=path):
                changed = copy.deepcopy(self.snapshot)
                parent = changed
                for key in path[:-1]:
                    parent = parent[key]
                parent[path[-1]] = _different(parent[path[-1]])
                with self.assertRaises(ResolutionError):
                    verify(changed)

    def test_key_order_and_line_endings_do_not_change_the_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            docs = payments_docs()
            base = self.regenerate(tmp, docs, "base")
            reversed_docs = {key: _reverse_keys(value) if isinstance(value, dict) else value
                             for key, value in docs.items()}
            shuffled = self.regenerate(tmp, reversed_docs, "shuffled", newline="\r\n")
        self.assertEqual(base, shuffled)

    def regenerate(self, tmp, docs, name, newline="\n"):
        output = Path(tmp) / f"{name}.json"
        directory = Path(tmp) / name
        directory.mkdir()
        args = cli_inputs_with_newline(directory, docs, newline)
        result = run_cli("resolve", *args, "--output", str(output))
        self.assertEqual(result.returncode, 0, result.stderr)
        return output.read_bytes()

    def test_example_snapshot_is_regenerated_byte_for_byte(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "payments.snapshot.json"
            args = cli_inputs(tmp, payments_docs())
            result = run_cli("resolve", *args, "--output", str(output))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(output.read_bytes(), self.example_path.read_bytes())

    def test_inputs_are_not_mutated(self):
        docs = payments_docs()
        before = copy.deepcopy(docs)
        resolve_docs(docs)
        self.assertEqual(docs, before)

    def test_snapshot_shows_the_payments_decisions(self):
        rules = {r["ref"].split("/")[1]: r for r in self.snapshot["rules"]}
        self.assertEqual(sorted(rules), ["RULE-012", "RULE-022", "RULE-024"])
        self.assertEqual(rules["RULE-024"]["selected_by"], "scoped")
        self.assertEqual(rules["RULE-022"]["exception"]["id"], "EXC-001")
        self.assertEqual(rules["RULE-012"]["applicability"], "applicable")
        self.assertEqual(rules["RULE-024"]["applicability"], "undetermined")
        area = self.snapshot["decision_areas"][0]
        self.assertEqual(area["expected"], "OPT-004")
        self.assertEqual(self.snapshot["authority"], "unapproved")

    def test_snapshot_records_the_excluded_and_changed_settings(self):
        keys = {(o["ref"].split("/")[1], o["field"]) for o in self.snapshot["overrides"]}
        self.assertIn(("RULE-009", "enforcement"), keys)
        self.assertIn(("AREA-001", "expected"), keys)
        self.assertNotIn("RULE-009", [r["ref"].split("/")[1] for r in self.snapshot["rules"]])

    def test_unselected_and_exceptions_not_applied_are_listed(self):
        unselected = [item["ref"] for item in self.snapshot["unselected"]]
        self.assertIn("core-architecture-knowledge/RULE-001", unselected)
        self.assertNotIn("core-architecture-knowledge/RULE-009", unselected)
        not_applied = self.snapshot["exceptions_not_applied"]
        self.assertEqual([item["id"] for item in not_applied], ["EXC-002"])
        self.assertIn("expires_at", " ".join(not_applied[0]["reasons"]))

    def test_every_catalog_rule_and_area_is_in_force_excluded_or_unselected(self):
        for group, prefix, items in (("rules", "RULE", CORE["rules"]),
                                     ("decision_areas", "AREA", CORE["decision_areas"])):
            with self.subTest(group=group):
                every = {f"core-architecture-knowledge/{item['id']}" for item in items}
                in_force = {entry["ref"] for entry in self.snapshot[group]}
                excluded = {o["ref"] for o in self.snapshot["overrides"] if o["scoped"] == "excluded"
                            and f"/{prefix}-" in o["ref"]}
                unselected = {item["ref"] for item in self.snapshot["unselected"] if f"/{prefix}-" in item["ref"]}
                self.assertEqual(in_force | excluded | unselected, every)
                self.assertEqual(len(in_force) + len(excluded) + len(unselected), len(every))

    def test_criteria_and_sources_are_only_those_needed(self):
        criteria = {c["ref"] for c in self.snapshot["criteria"]}
        self.assertEqual(criteria, {"core-architecture-knowledge/CRIT-005", "core-architecture-knowledge/CRIT-010"})
        sources = [s["ref"] for s in self.snapshot["sources"]]
        self.assertEqual(sources, sorted(set(sources)))
        self.assertIn("core-architecture-knowledge/REF-014", sources)
        self.assertNotIn("core-architecture-knowledge/REF-001", sources)


def _different(value):
    """Return a value of the same kind as value but different from it."""
    if isinstance(value, bool):
        return not value
    if isinstance(value, str):
        return value + "x"
    if isinstance(value, list):
        return value + ["extra"]
    if value is None:
        return "changed"
    if isinstance(value, int):
        return value + 1
    return "changed"


def _reverse_keys(document):
    """Return a copy of a JSON-like dict with its keys inserted in reverse order."""
    if isinstance(document, dict):
        return {key: _reverse_keys(document[key]) for key in reversed(list(document))}
    if isinstance(document, list):
        return [_reverse_keys(item) for item in document]
    return document


def cli_inputs_with_newline(directory, docs, newline):
    """Write the payments documents with the given line endings and return resolve arguments."""
    args = ["--organization", str(write_json(directory, "org.json", docs["organization"], newline=newline)),
            "--request", str(write_json(directory, "req.json", docs["request"], newline=newline))]
    for catalog in docs["catalogs"]:
        args += ["--catalog", str(write_json(directory, f"{catalog['catalog_id']}.json", catalog, newline=newline))]
    args += ["--scoped", str(write_json(directory, "scoped.json", docs["scoped"], newline=newline))]
    args += ["--exceptions", str(write_json(directory, "exc.json", docs["exceptions"], newline=newline))]
    return args


class TwoCatalogTests(unittest.TestCase):
    """Check 7: two catalogs with the same plain ids never mix."""

    def test_same_plain_ids_resolve_to_their_own_catalog(self):
        first = mini_catalog("mini-catalog", "Statement from the first catalog.")
        second = mini_catalog("mini-catalog-two", "Statement from the second catalog.")
        org = mini_org(catalogs=[first, second], rules=[
            {"ref": "mini-catalog/RULE-001", "enforcement": "mandatory", "human_review": False, "waivable": True},
            {"ref": "mini-catalog-two/RULE-001", "enforcement": "advisory", "human_review": False},
        ])
        snapshot = resolve(org, mini_request(), [first, second])
        by_ref = {r["ref"]: r for r in snapshot["rules"]}
        self.assertEqual(by_ref["mini-catalog/RULE-001"]["definition"]["statement"], "Statement from the first catalog.")
        self.assertEqual(by_ref["mini-catalog-two/RULE-001"]["definition"]["statement"],
                         "Statement from the second catalog.")
        self.assertEqual(by_ref["mini-catalog/RULE-001"]["enforcement"], "mandatory")
        self.assertEqual(by_ref["mini-catalog-two/RULE-001"]["enforcement"], "advisory")

    def test_exception_targets_only_its_own_catalog(self):
        first = mini_catalog("mini-catalog", "Statement from the first catalog.")
        second = mini_catalog("mini-catalog-two", "Statement from the second catalog.")
        org = mini_org(catalogs=[first, second], rules=[
            {"ref": "mini-catalog-two/RULE-001", "enforcement": "advisory", "human_review": False, "waivable": True},
        ])
        request = mini_request()
        request["determinations"] = []
        exception = {
            "id": "EXC-100", "target": "mini-catalog-two/RULE-001", "scope_id": "mini", "status": "approved",
            "owner": "Example owner", "reason": "Example reason", "residual_risk": "Example risk", "controls": [],
            "approved_by": "example-board", "approved_at": "2026-01-01T00:00:00Z",
            "expires_at": "2026-12-31T00:00:00Z", "evidence": ["Example record"],
            "target_hash": content_hash(second["rules"][0]),
        }
        snapshot = resolve(org, request, [first, second], exceptions={
            "schema_version": "1.0.0", "exceptions_id": "mini-exceptions", "status": "illustrative",
            "exceptions": [exception]})
        by_ref = {r["ref"]: r for r in snapshot["rules"]}
        self.assertEqual(by_ref["mini-catalog-two/RULE-001"]["exception"]["id"], "EXC-100")
        self.assertNotIn("mini-catalog/RULE-001", by_ref)
        self.assertIn("mini-catalog/RULE-001", [item["ref"] for item in snapshot["unselected"]])


class ExampleCorpusTests(unittest.TestCase):
    """Check 8: no JSON document in review-catalog/ is approved, and the DAP contracts are unchanged."""

    def test_no_json_document_in_review_catalog_has_top_level_status_approved(self):
        for path in sorted(CATALOG_DIR.glob("**/*.json")):
            with self.subTest(document=path.name):
                document = load_json(path)
                if isinstance(document, dict):
                    self.assertNotEqual(document.get("status"), "approved")

    def test_dap_contracts_are_unchanged(self):
        self.assertEqual(contracts.SCHEMA_VERSION, "2.0.0")
        self.assertEqual(contracts.RUBRIC_VERSION, "1.0.0")

    def test_examples_are_illustrative(self):
        for path in sorted(EXAMPLES.glob("*.json")):
            with self.subTest(document=path.name):
                document = load_json(path)
                if "status" in document and not path.name.endswith("snapshot.json"):
                    self.assertEqual(document["status"], "illustrative")


class CommandLineTests(unittest.TestCase):
    """Check 6: every refusal kind, through the command line, writes no file."""

    def assert_refused_without_output(self, docs, mutate=None, extra_args=()):
        with tempfile.TemporaryDirectory() as tmp:
            if mutate:
                mutate(docs)
            args = cli_inputs(tmp, docs)
            output = Path(tmp) / "snapshot.json"
            result = run_cli("resolve", *args, *extra_args, "--output", str(output))
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertFalse(output.exists())
            self.assertFalse(list(Path(tmp).glob("*.tmp")))

    def test_schema_violation_in_the_request_is_refused(self):
        self.assert_refused_without_output(payments_docs(), lambda d: d["request"].pop("as_of"))

    def test_repeated_key_in_a_profile_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            docs = payments_docs()
            args = cli_inputs(tmp, docs)
            text = (Path(tmp) / "org.json").read_text(encoding="utf-8")
            (Path(tmp) / "org.json").write_text(text.replace('"title"', '"title": "a", "title"', 1), encoding="utf-8")
            output = Path(tmp) / "snapshot.json"
            result = run_cli("resolve", *args, "--output", str(output))
            self.assertEqual(result.returncode, 1)
            self.assertIn("title", result.stderr)
            self.assertFalse(output.exists())

    def test_non_standard_constant_in_a_file_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = cli_inputs(tmp, payments_docs())
            text = (Path(tmp) / "req.json").read_text(encoding="utf-8")
            (Path(tmp) / "req.json").write_text(text.replace('"schema_version"', '"x": NaN, "schema_version"', 1),
                                                encoding="utf-8")
            output = Path(tmp) / "snapshot.json"
            result = run_cli("resolve", *args, "--output", str(output))
            self.assertEqual(result.returncode, 1)
            self.assertFalse(output.exists())

    def test_non_utf8_file_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = cli_inputs(tmp, payments_docs())
            (Path(tmp) / "req.json").write_bytes(b'{"title": "caf\xe9"}')
            output = Path(tmp) / "snapshot.json"
            result = run_cli("resolve", *args, "--output", str(output))
            self.assertEqual(result.returncode, 1)
            self.assertNotIn("Traceback", result.stderr)
            self.assertFalse(output.exists())

    def test_catalog_hash_mismatch_is_refused(self):
        def mutate(docs):
            docs["organization"]["catalogs"][0]["content_hash"] = "0" * 64
        self.assert_refused_without_output(payments_docs(), mutate)

    def test_scoped_weakening_of_mandatory_is_refused(self):
        def mutate(docs):
            docs["scoped"]["rules"].append({"ref": "core-architecture-knowledge/RULE-022",
                                            "enforcement": "advisory", "rationale": "Team preference"})
        self.assert_refused_without_output(payments_docs(), mutate)

    def test_scoped_exclusion_of_unselected_rule_is_refused(self):
        def mutate(docs):
            docs["scoped"]["decision_areas"].append({"ref": "core-architecture-knowledge/AREA-003",
                                                     "enforcement": "excluded", "rationale": "Not needed"})
        self.assert_refused_without_output(payments_docs(), mutate)

    def test_scoped_extension_of_another_profile_is_refused(self):
        self.assert_refused_without_output(payments_docs(), lambda d: d["scoped"].update(extends="other-org"))

    def test_scope_mismatch_is_refused(self):
        self.assert_refused_without_output(payments_docs(), lambda d: d["request"].update(scope_id="checkout"))

    def test_retired_profile_is_refused(self):
        self.assert_refused_without_output(payments_docs(), lambda d: d["organization"].update(status="retired"))

    def test_bad_approval_hash_is_refused(self):
        def mutate(docs):
            docs["organization"].update(status="approved", approval={
                "approved_by": "example-board", "approved_at": "2026-01-01T00:00:00Z",
                "evidence": ["Example minute"], "content_hash": "0" * 64})
        self.assert_refused_without_output(payments_docs(), mutate)

    def test_timestamp_without_timezone_is_refused(self):
        self.assert_refused_without_output(payments_docs(),
                                           lambda d: d["request"].update(as_of="2026-06-01T12:00:00"))

    def test_determination_for_missing_rule_is_refused(self):
        def mutate(docs):
            docs["request"]["determinations"].append({
                "ref": "core-architecture-knowledge/RULE-404", "condition": "x", "value": "true",
                "rationale": "x", "evidence": [], "decided_by": "example-lead-architect"})
        self.assert_refused_without_output(payments_docs(), mutate)

    def test_determination_for_rule_not_in_force_is_refused(self):
        def mutate(docs):
            docs["request"]["determinations"].append({
                "ref": "core-architecture-knowledge/RULE-009", "condition": "x", "value": "true",
                "rationale": "x", "evidence": [], "decided_by": "example-lead-architect"})
        self.assert_refused_without_output(payments_docs(), mutate)

    def test_duplicate_exception_id_is_refused(self):
        self.assert_refused_without_output(payments_docs(), lambda d: d["exceptions"]["exceptions"][1].update(id="EXC-001"))

    def test_two_exceptions_in_effect_for_one_target_are_refused(self):
        self.assert_refused_without_output(payments_docs(),
                                           lambda d: d["exceptions"]["exceptions"][1].update(expires_at="2027-01-01T00:00:00Z"))

    def test_option_that_is_not_in_the_area_is_refused(self):
        self.assert_refused_without_output(payments_docs(),
                                           lambda d: d["scoped"]["decision_areas"][0].update(expected="OPT-099"))

    def test_rule_selected_twice_is_refused(self):
        self.assert_refused_without_output(
            payments_docs(), lambda d: d["scoped"]["rules"].append(dict(d["scoped"]["rules"][0])))

    def test_missing_output_folder_is_a_clean_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = cli_inputs(tmp, payments_docs())
            output = Path(tmp) / "no-such-folder" / "snapshot.json"
            result = run_cli("resolve", *args, "--output", str(output))
            self.assertEqual(result.returncode, 1)
            self.assertNotIn("Traceback", result.stderr)
            self.assertFalse(output.parent.exists())

    def test_existing_output_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = cli_inputs(tmp, payments_docs())
            output = Path(tmp) / "snapshot.json"
            output.write_text("keep me", encoding="utf-8")
            result = run_cli("resolve", *args, "--output", str(output))
            self.assertEqual(result.returncode, 1)
            self.assertEqual(output.read_text(encoding="utf-8"), "keep me")

    def test_unreadable_input_is_a_clean_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = cli_inputs(tmp, payments_docs())
            args[1] = str(Path(tmp) / "missing.json")
            output = Path(tmp) / "snapshot.json"
            result = run_cli("resolve", *args, "--output", str(output))
            self.assertEqual(result.returncode, 1)
            self.assertNotIn("Traceback", result.stderr)
            self.assertFalse(output.exists())

    def test_usage_error_exits_two(self):
        self.assertEqual(run_cli("resolve").returncode, 2)

    def test_verify_accepts_the_example_and_rejects_a_change(self):
        example_path = EXAMPLES / "payments.snapshot.json"
        self.assertEqual(run_cli("verify", str(example_path)).returncode, 0)
        with tempfile.TemporaryDirectory() as tmp:
            changed = Path(tmp) / "changed.json"
            changed.write_text(example_path.read_text(encoding="utf-8").replace("OPT-004", "OPT-003", 1),
                               encoding="utf-8")
            result = run_cli("verify", str(changed))
            self.assertEqual(result.returncode, 1)

    def test_hash_prints_the_content_hash_and_the_approval_hash(self):
        result = run_cli("hash", str(EXAMPLES / "organization.profile.json"))
        self.assertEqual(result.stdout.strip(), content_hash(example("organization.profile.json")))
        result = run_cli("hash", "--approval", str(EXAMPLES / "organization.profile.json"))
        self.assertEqual(result.stdout.strip(), review_profile.approval_hash(example("organization.profile.json")))

    def test_unprintable_text_does_not_crash_a_non_utf8_console(self):
        env = dict(os.environ, PYTHONIOENCODING="ascii")
        with tempfile.TemporaryDirectory() as tmp:
            docs = payments_docs()
            docs["organization"]["profile_id"] = "Caf\u00e9-organization"
            args = cli_inputs(tmp, docs)
            output = Path(tmp) / "snapshot.json"
            result = run_cli("resolve", *args, "--output", str(output), env=env)
            self.assertEqual(result.returncode, 1)
            self.assertNotIn("Traceback", result.stderr)
            self.assertFalse(output.exists())


class WriteAndConsoleTests(unittest.TestCase):
    """Every failure to create the output is a clean refusal, and console text cannot forge or style lines."""

    def test_os_error_while_creating_the_output_is_a_clean_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "snapshot.json"
            with mock.patch.object(review_documents, "open", create=True, side_effect=PermissionError(13, "Denied")):
                with self.assertRaises(CatalogError):
                    review_documents.write_new_file(output, b"x")
            self.assertFalse(output.exists())

    def test_os_error_from_the_command_line_exits_one_without_a_traceback(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = cli_inputs(tmp, payments_docs())
            output = Path(tmp) / "snapshot.json"
            stderr = io.StringIO()
            with mock.patch.object(review_documents, "open", create=True, side_effect=OSError(22, "Invalid argument")):
                with contextlib.redirect_stderr(stderr):
                    code = review_profile.main(["resolve", *args, "--output", str(output)])
            self.assertEqual(code, 1)
            self.assertNotIn("Traceback", stderr.getvalue())
            self.assertFalse(output.exists())

    def test_null_byte_in_the_output_name_exits_one_without_a_traceback(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = cli_inputs(tmp, payments_docs())
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = review_profile.main(["resolve", *args, "--output", str(Path(tmp) / "bad\0name.json")])
            self.assertEqual(code, 1)
            self.assertNotIn("Traceback", stderr.getvalue())

    def test_write_helper_never_truncates_an_existing_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "snapshot.json"
            path.write_bytes(b"keep me")
            with self.assertRaises(CatalogError):
                review_documents.write_new_file(path, b"replacement")
            self.assertEqual(path.read_bytes(), b"keep me")

    def test_control_characters_in_problem_text_are_escaped_one_problem_per_line(self):
        text = "x\nVERIFIED fake \x1b[2J"
        docs = {
            "organization": mini_org(rules=[{"ref": "mini-catalog/RULE-001", "enforcement": "advisory",
                                             "human_review": False, "additional_conditions": [text]}]),
            "scoped": mini_scoped(rules=[{"ref": "mini-catalog/RULE-001", "additional_conditions": [text],
                                          "rationale": "Scoped reason"}]),
            "request": mini_request(),
            "catalogs": [copy.deepcopy(MINI)],
        }
        with tempfile.TemporaryDirectory() as tmp:
            args = cli_inputs(tmp, docs)
            output = Path(tmp) / "snapshot.json"
            result = run_cli("resolve", *args, "--output", str(output))
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("\x1b", result.stderr)
        lines = result.stderr.splitlines()
        self.assertFalse(any(line.startswith("VERIFIED") for line in lines))
        self.assertEqual(lines[0], "REFUSED: no snapshot written")
        self.assertEqual(len(lines), 2)
        self.assertIn("\\n", lines[1])
        self.assertIn("\\x1b", lines[1])

    def test_printable_text_is_kept_and_other_characters_are_escaped(self):
        self.assertEqual(review_documents.printable("Caf\u00e9 \u2014 ok"), "Caf\u00e9 \u2014 ok")
        self.assertEqual(review_documents.printable("a\nb\tc\x07"), "a\\nb\\tc\\x07")
        self.assertEqual(review_documents.printable("bad \ud800"), "bad \\ud800")


class SnapshotFormatTests(unittest.TestCase):
    """The output is indented JSON with sorted keys, LF endings and a final newline."""

    def test_output_bytes_follow_the_documented_format(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "snapshot.json"
            result = run_cli("resolve", *cli_inputs(tmp, payments_docs()), "--output", str(output))
            self.assertEqual(result.returncode, 0, result.stderr)
            data = output.read_bytes()
        self.assertTrue(data.endswith(b"}\n"))
        self.assertNotIn(b"\r", data)
        document = json.loads(data.decode("utf-8"))
        expected = json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
        self.assertEqual(data, expected.encode("utf-8"))


class SchemaFileTests(unittest.TestCase):
    """The four new contracts are valid JSON Schema draft 2020-12 documents."""

    def test_schema_files_are_valid_draft_2020_12(self):
        from jsonschema import Draft202012Validator
        for name in ("evaluation-profile", "evaluation-exceptions", "evaluation-request", "evaluation-snapshot"):
            with self.subTest(schema=name):
                Draft202012Validator.check_schema(load_json(CATALOG_DIR / f"{name}.schema.json"))


def v11(document):
    """Return the document marked as schema 1.1.0 (the version that carries severity, gate and reviewers)."""
    document["schema_version"] = "1.1.0"
    return document


def advisory(ref, **fields):
    """Return an advisory organization or scoped entry for RULE-001 (or the given ref) with the given fields."""
    entry = {"ref": ref, "enforcement": "advisory", "human_review": False}
    entry.update(fields)
    return entry


MINI_RULE = "mini-catalog/RULE-001"
MINI_RULE_TWO = "mini-catalog/RULE-002"


class SeverityAndGateTests(unittest.TestCase):
    """Profile schema 1.1.0: severity, the organization's advisory limits and the reviewers (design section B)."""

    def test_schema_1_0_0_cannot_carry_severity(self):
        org = mini_org([advisory(MINI_RULE, severity="high")])
        self.assertTrue(check_documents(org, mini_request(), [MINI]))

    def test_schema_1_0_0_cannot_carry_gate_or_reviewers(self):
        org = mini_org()
        org["gate"] = {"advisory_limits": {}}
        self.assertTrue(check_documents(org, mini_request(), [MINI]))
        org = mini_org()
        org["authorities"]["reviews"] = ["example-lead"]
        self.assertTrue(check_documents(org, mini_request(), [MINI]))

    def test_schema_1_1_0_accepts_all_three_settings(self):
        org = v11(mini_org([advisory(MINI_RULE, severity="high")]))
        org["authorities"]["reviews"] = ["example-lead"]
        org["gate"] = {"advisory_limits": {"high": 0, "low": 3}}
        self.assertEqual(check_documents(org, mini_request(), [MINI]), [])

    def test_gate_accepts_only_known_severities_and_non_negative_integers(self):
        bad_gates = [
            {}, {"advisory_limits": {}, "extra": 1}, {"advisory_limits": {"urgent": 1}},
            {"advisory_limits": {"high": -1}}, {"advisory_limits": {"high": "2"}}, {"advisory_limits": {"high": 1.5}},
        ]
        for gate in bad_gates:
            org = v11(mini_org())
            org["gate"] = gate
            with self.subTest(gate=gate):
                self.assertTrue(check_documents(org, mini_request(), [MINI]))

    def test_severity_accepts_only_the_four_levels(self):
        org = v11(mini_org([advisory(MINI_RULE, severity="blocker")]))
        self.assertTrue(check_documents(org, mini_request(), [MINI]))

    def test_gate_belongs_to_the_organization_only(self):
        scoped = v11(mini_scoped())
        scoped["gate"] = {"advisory_limits": {}}
        self.assertTrue(check_documents(v11(mini_org()), mini_request(), [MINI], scoped=scoped))

    def test_excluded_selection_cannot_carry_severity(self):
        scoped = v11(mini_scoped([{"ref": MINI_RULE, "enforcement": "excluded", "rationale": "Not here",
                                   "severity": "low"}]))
        org = v11(mini_org([advisory(MINI_RULE, severity="high")]))
        self.assertTrue(check_documents(org, mini_request(), [MINI], scoped=scoped))

    def test_advisory_limits_need_a_severity_on_every_advisory_selection(self):
        org = v11(mini_org([advisory(MINI_RULE), advisory(MINI_RULE_TWO, severity="low")]))
        org["gate"] = {"advisory_limits": {"high": 0}}
        with self.assertRaises(ResolutionError) as context:
            resolve(org, mini_request(), [MINI])
        problems = "\n".join(context.exception.problems)
        self.assertIn(MINI_RULE + ": an advisory selection needs a severity", problems)
        self.assertNotIn(MINI_RULE_TWO, problems)

    def test_scoped_advisory_addition_needs_a_severity_when_limits_are_set(self):
        org = v11(mini_org())
        org["gate"] = {"advisory_limits": {"medium": 1}}
        scoped = v11(mini_scoped([{"ref": MINI_RULE_TWO, "enforcement": "advisory", "human_review": False,
                                   "rationale": "Added for this scope"}]))
        with self.assertRaises(ResolutionError) as context:
            resolve(org, mini_request(), [MINI], scoped=scoped)
        self.assertIn(MINI_RULE_TWO, "\n".join(context.exception.problems))

    def test_mandatory_addition_needs_no_severity_when_limits_are_set(self):
        org = v11(mini_org())
        org["gate"] = {"advisory_limits": {"medium": 1}}
        scoped = v11(mini_scoped([{"ref": MINI_RULE_TWO, "enforcement": "mandatory", "human_review": False}]))
        resolve(org, mini_request(), [MINI], scoped=scoped)

    def test_no_limits_means_no_severity_is_needed(self):
        org = v11(mini_org([advisory(MINI_RULE)]))
        org["gate"] = {"advisory_limits": {}}
        resolve(org, mini_request(), [MINI])

    def test_mandatory_severity_may_be_set_or_raised_but_not_lowered(self):
        def scoped_with(severity):
            return v11(mini_scoped([{"ref": MINI_RULE, "severity": severity}]))

        org = v11(mini_org([{"ref": MINI_RULE, "enforcement": "mandatory", "human_review": False,
                             "severity": "high"}]))
        resolve(org, mini_request(), [MINI], scoped=scoped_with("critical"))
        resolve(org, mini_request(), [MINI], scoped=scoped_with("high"))
        with self.assertRaises(ResolutionError) as context:
            resolve(org, mini_request(), [MINI], scoped=scoped_with("medium"))
        self.assertIn("cannot lower the severity", "\n".join(context.exception.problems))

    def test_mandatory_selection_without_severity_accepts_any_scoped_severity(self):
        org = v11(mini_org([{"ref": MINI_RULE, "enforcement": "mandatory", "human_review": False}]))
        scoped = v11(mini_scoped([{"ref": MINI_RULE, "severity": "low"}]))
        snapshot = resolve(org, mini_request(), [MINI], scoped=scoped)
        self.assertEqual(snapshot["rules"][0]["severity"], "low")
        self.assertIn("severity", [o["field"] for o in snapshot["overrides"]])

    def test_advisory_severity_change_needs_a_rationale_and_is_recorded(self):
        org = v11(mini_org([advisory(MINI_RULE, severity="medium")]))
        without = v11(mini_scoped([{"ref": MINI_RULE, "severity": "high"}]))
        with self.assertRaises(ResolutionError) as context:
            resolve(org, mini_request(), [MINI], scoped=without)
        self.assertIn("changing advisory", "\n".join(context.exception.problems))
        with_reason = v11(mini_scoped([{"ref": MINI_RULE, "severity": "high", "rationale": "Payments scope"}]))
        snapshot = resolve(org, mini_request(), [MINI], scoped=with_reason)
        self.assertEqual(snapshot["rules"][0]["severity"], "high")
        self.assertIn({"ref": MINI_RULE, "field": "severity", "organization": "medium", "scoped": "high",
                       "rationale": "Payments scope"}, snapshot["overrides"])

    def test_advisory_severity_may_be_lowered_with_a_rationale(self):
        org = v11(mini_org([advisory(MINI_RULE, severity="high")]))
        scoped = v11(mini_scoped([{"ref": MINI_RULE, "severity": "low", "rationale": "Internal tool"}]))
        self.assertEqual(resolve(org, mini_request(), [MINI], scoped=scoped)["rules"][0]["severity"], "low")

    def test_snapshot_carries_severity_reviewers_and_limits(self):
        org = v11(mini_org([advisory(MINI_RULE, severity="high")]))
        org["authorities"]["reviews"] = ["example-lead"]
        org["gate"] = {"advisory_limits": {"high": 0}}
        snapshot = resolve(org, mini_request(), [MINI])
        self.assertEqual(snapshot["schema_version"], "1.1.0")
        self.assertEqual(snapshot["rules"][0]["severity"], "high")
        self.assertEqual(snapshot["authorities"]["reviews"], ["example-lead"])
        self.assertEqual(snapshot["gate"], {"advisory_limits": {"high": 0}})
        self.assertEqual(review_profile.verify(snapshot), snapshot["snapshot_id"])

    def test_snapshot_without_reviewers_or_limits_has_empty_settings(self):
        snapshot = resolve(mini_org([advisory(MINI_RULE)]), mini_request(), [MINI])
        self.assertEqual(snapshot["authorities"]["reviews"], [])
        self.assertEqual(snapshot["gate"], {"advisory_limits": {}})
        self.assertIsNone(snapshot["rules"][0]["severity"])

    def test_snapshot_of_the_previous_version_is_refused(self):
        snapshot = resolve(mini_org(), mini_request(), [MINI])
        snapshot["schema_version"] = "1.0.0"
        with self.assertRaises(ResolutionError):
            verify(snapshot)


SHOW_RULE_ONE = {"ref": "mini-catalog/RULE-001", "enforcement": "mandatory", "human_review": False,
                 "waivable": True, "severity": "high"}
SHOW_RULE_TWO = {"ref": "mini-catalog/RULE-002", "enforcement": "advisory", "human_review": False,
                 "waivable": False, "severity": "medium"}
SHOW_AREA_ONE = {"ref": "mini-catalog/AREA-001", "expected": "OPT-002", "enforcement": "advisory",
                 "human_review": False, "waivable": False, "severity": "medium"}


def show_catalog():
    """Return the synthetic catalog for the show tests: RULE-002 has a second condition and AREA-002 exists."""
    catalog = mini_catalog()
    catalog["rules"][0]["applicability"]["conditions"] = ["Condition A", "Condition C"]
    catalog["rules"][1]["applicability"]["conditions"] = ["Condition B"]
    second_area = copy.deepcopy(catalog["decision_areas"][0])
    second_area.update(id="AREA-002", title="Second area", options=[
        {"id": "OPT-004", "title": "Four", "description": "Fourth option."},
        {"id": "OPT-005", "title": "Five", "description": "Fifth option."},
        {"id": "OPT-006", "title": "Six", "description": "Sixth option."},
    ])
    catalog["decision_areas"].append(second_area)
    return catalog


def show_exception(target, target_object, **changes):
    """Return an approved exception on a target, in effect at the request's as-of time, with changes applied."""
    record = {
        "id": "EXC-001", "target": target, "scope_id": "mini", "status": "approved", "owner": "Example owner",
        "reason": "Example reason", "residual_risk": "Example risk", "controls": [],
        "approved_by": "example-board", "approved_at": "2026-01-10T09:00:00Z",
        "expires_at": "2026-12-31T00:00:00Z", "evidence": ["Example record"],
        "target_hash": content_hash(target_object),
    }
    record.update(changes)
    return record


def show_answer(condition, value, decided_by="example-lead", ref="mini-catalog/RULE-001",
                evidence=("Example evidence",)):
    """Return a determination of one synthetic condition, citing the given evidence."""
    return {"ref": ref, "condition": condition, "value": value, "rationale": "Example rationale",
            "evidence": list(evidence), "decided_by": decided_by}


def show_snapshot(rules=(), areas=(), scoped_areas=(), determinations=(), exception_records=()):
    """Resolve the synthetic catalog for the show tests and return the snapshot, with advisory limits set."""
    catalog = show_catalog()
    organization = mini_org(copy.deepcopy(list(rules)), copy.deepcopy(list(areas)), catalogs=[catalog])
    organization["schema_version"] = "1.1.0"
    organization["gate"] = {"advisory_limits": {"medium": 1, "high": 0}}
    scoped = mini_scoped(areas=copy.deepcopy(list(scoped_areas))) if scoped_areas else None
    exceptions = None
    if exception_records:
        exceptions = {"schema_version": "1.0.0", "exceptions_id": "mini-exceptions", "status": "illustrative",
                      "exceptions": copy.deepcopy(list(exception_records))}
    return resolve(organization, mini_request(list(determinations)), [catalog], scoped=scoped, exceptions=exceptions)


def block(lines, prefix):
    """Return the line that starts with a prefix and the indented lines under it."""
    start = next(index for index, line in enumerate(lines) if line.startswith(prefix))
    end = start + 1
    while end < len(lines) and lines[end].startswith("  "):
        end += 1
    return lines[start:end]


class ShowPrintTests(unittest.TestCase):
    """What show prints for a synthetic snapshot: the wording, the order and the empty cases."""

    def test_complete_output_for_one_snapshot(self):
        catalog = show_catalog()
        snapshot = show_snapshot(
            rules=[SHOW_RULE_ONE, SHOW_RULE_TWO],
            areas=[dict(SHOW_AREA_ONE, human_review=True)],
            scoped_areas=[{"ref": "mini-catalog/AREA-001", "expected": "OPT-003", "rationale": "Scope reason"}],
            determinations=[show_answer("Condition A", "true"), show_answer("Condition C", "true", evidence=())],
            exception_records=[show_exception("mini-catalog/RULE-001", catalog["rules"][0])],
        )
        inputs = snapshot["inputs"]
        self.assertEqual(review_profile.snapshot_lines(snapshot), [
            f"SNAPSHOT {snapshot['snapshot_id']}",
            "AUTHORITY unapproved",
            "AS OF 2026-06-01T12:00:00Z",
            "SCOPE mini",
            f"SUBMISSION mini-submission, revision r1, baseline_hash {HASH_A}",
            "INPUT organization_profile mini-org 1.0.0, illustrative, "
            f"{inputs['organization_profile']['content_hash']}",
            f"INPUT scoped_profile mini-scoped 1.0.0, illustrative, {inputs['scoped_profile']['content_hash']}",
            f"INPUT exceptions mini-exceptions, illustrative, {inputs['exceptions']['content_hash']}",
            f"INPUT request mini-request, illustrative, {inputs['request']['content_hash']}",
            f"INPUT catalog mini-catalog 1.0.0, illustrative, {inputs['catalogs'][0]['content_hash']}",
            "MAY DECIDE applicability: example-lead; exceptions: example-board; reviews: nobody",
            "ADVISORY LIMITS high 0, medium 1",
            "RULE mini-catalog/RULE-001: mandatory, high, applicable, waivable",
            "  statement: Example rule one.",
            "  evidence: Example evidence",
            "  condition: Condition A => true (example-lead)",
            "    cites: Example evidence",
            "  condition: Condition C => true (example-lead)",
            "  exception: EXC-001 until 2026-12-31T00:00:00Z",
            "RULE mini-catalog/RULE-002: advisory, medium, undetermined",
            "  statement: Example rule two.",
            "  evidence: Example evidence",
            "  condition: Condition B => no answer",
            "AREA mini-catalog/AREA-001: advisory, medium, human review",
            "  title: Example area",
            "  expected: OPT-003 Three",
            "  options: OPT-001 One; OPT-002 Two; OPT-003 Three",
            "CHANGED BY SCOPE mini-catalog/AREA-001 expected: OPT-002 => OPT-003 (Scope reason)",
            "NOT SELECTED 1 other catalog entries",
        ])

    def test_unauthorized_answer_and_authorized_false_answer(self):
        snapshot = show_snapshot(
            rules=[SHOW_RULE_ONE, SHOW_RULE_TWO],
            determinations=[show_answer("Condition A", "true", decided_by="someone-else"),
                            show_answer("Condition B", "false", ref="mini-catalog/RULE-002")],
        )
        lines = review_profile.snapshot_lines(snapshot)
        self.assertIn("RULE mini-catalog/RULE-001: mandatory, high, undetermined, waivable", lines)
        self.assertIn("  condition: Condition A => true (someone-else, not authorized to answer)", lines)
        self.assertIn("RULE mini-catalog/RULE-002: advisory, medium, not_applicable", lines)
        self.assertIn("  condition: Condition B => false (example-lead)", lines)

    def test_area_exception_permits_an_option_and_not_applicable_expected_is_printed_as_it_is(self):
        catalog = show_catalog()
        area_one = dict(SHOW_AREA_ONE, waivable=True)
        area_two = {"ref": "mini-catalog/AREA-002", "expected": "not_applicable", "enforcement": "advisory",
                    "human_review": False, "severity": "low", "rationale": "Example reason"}
        snapshot = show_snapshot(
            areas=[area_one, area_two],
            exception_records=[show_exception("mini-catalog/AREA-001", catalog["decision_areas"][0],
                                              id="EXC-002", permitted_option="OPT-003",
                                              expires_at="2027-06-30T00:00:00Z")],
        )
        lines = review_profile.snapshot_lines(snapshot)
        self.assertEqual(block(lines, "AREA mini-catalog/AREA-001:"), [
            "AREA mini-catalog/AREA-001: advisory, medium, waivable",
            "  title: Example area",
            "  expected: OPT-002 Two",
            "  options: OPT-001 One; OPT-002 Two; OPT-003 Three",
            "  exception: EXC-002 until 2027-06-30T00:00:00Z, permits OPT-003",
        ])
        self.assertEqual(block(lines, "AREA mini-catalog/AREA-002:"), [
            "AREA mini-catalog/AREA-002: advisory, low",
            "  title: Second area",
            "  expected: not_applicable",
            "  options: OPT-004 Four; OPT-005 Five; OPT-006 Six",
        ])

    def test_open_records_print_what_they_hold_and_leave_out_what_is_missing(self):
        catalog = show_catalog()
        snapshot = show_snapshot(
            rules=[SHOW_RULE_ONE, SHOW_RULE_TWO],
            areas=[SHOW_AREA_ONE],
            determinations=[show_answer("Condition A", "true"), show_answer("Condition C", "true", evidence=())],
            exception_records=[show_exception("mini-catalog/RULE-001", catalog["rules"][0])],
        )
        rule_one, rule_two = snapshot["rules"]
        rule_one["definition"] = {"id": "RULE-001"}
        rule_one["exception"].pop("expires_at")
        rule_two["definition"].update(statement=42, evidence="Plain text")
        snapshot["decision_areas"][0]["definition"]["options"] = ["OPT-X", 7]
        snapshot["snapshot_id"] = review_documents.content_id(snapshot, "snapshot_id")
        self.assertEqual(verify(snapshot), snapshot["snapshot_id"])
        lines = review_profile.snapshot_lines(snapshot)
        self.assertEqual(block(lines, "RULE mini-catalog/RULE-001:"), [
            "RULE mini-catalog/RULE-001: mandatory, high, applicable, waivable",
            "  condition: Condition A => true (example-lead)",
            "    cites: Example evidence",
            "  condition: Condition C => true (example-lead)",
            "  exception: EXC-001, no end date recorded",
        ])
        self.assertEqual(block(lines, "RULE mini-catalog/RULE-002:"), [
            "RULE mini-catalog/RULE-002: advisory, medium, undetermined",
            "  statement: 42",
            "  evidence: Plain text",
            "  condition: Condition B => no answer",
        ])
        self.assertEqual(block(lines, "AREA mini-catalog/AREA-001:"), [
            "AREA mini-catalog/AREA-001: advisory, medium",
            "  title: Example area",
            "  expected: OPT-002",
            "  options: OPT-X; 7",
        ])

    def test_line_break_in_statement_stays_on_one_line(self):
        snapshot = show_snapshot(rules=[SHOW_RULE_ONE])
        snapshot["rules"][0]["definition"]["statement"] = "First line\nSecond line"
        snapshot["snapshot_id"] = review_documents.content_id(snapshot, "snapshot_id")
        with tempfile.TemporaryDirectory() as tmp:
            result = run_cli("show", str(write_json(tmp, "snapshot.json", snapshot)))
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.splitlines()
        self.assertIn("  statement: First line\\nSecond line", lines)
        self.assertFalse(any(line.startswith("Second line") for line in lines))


class ShowPaymentsTests(unittest.TestCase):
    """The payments example, shown through the command line: every text of the snapshot appears on a line."""

    def test_every_rule_area_and_refused_exception_text_is_printed(self):
        snapshot = load_json(EXAMPLES / "payments.snapshot.json")
        result = run_cli("show", str(EXAMPLES / "payments.snapshot.json"))
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.splitlines()
        self.assertEqual(lines, review_profile.snapshot_lines(snapshot))
        for rule in snapshot["rules"]:
            self.assertTrue(any(line.startswith(f"RULE {rule['ref']}:") for line in lines), rule["ref"])
            self.assertIn(f"  statement: {rule['definition']['statement']}", lines)
            for item in rule["definition"]["evidence"]:
                self.assertIn(f"  evidence: {item}", lines)
        for area in snapshot["decision_areas"]:
            option = next(o for o in area["definition"]["options"] if o["id"] == area["expected"])
            self.assertIn(f"  expected: {area['expected']} {option['title']}", lines)
        for item in snapshot["exceptions_not_applied"]:
            self.assertIn(
                f"EXCEPTION NOT APPLIED {item['id']} for {item['target']}: {'; '.join(item['reasons'])}", lines)
        inputs = snapshot["inputs"]
        documents = [inputs["organization_profile"], inputs["request"], *inputs["catalogs"]]
        documents += [document for document in (inputs["scoped_profile"], inputs["exceptions"]) if document]
        for document in documents:
            self.assertTrue(any(line.startswith("INPUT ") and document["id"] in line
                                and document["content_hash"] in line for line in lines), document["id"])
        for rule in snapshot["rules"]:
            for condition in rule["conditions"]:
                answer = condition["determination"]
                for item in (answer or {}).get("evidence", []):
                    self.assertTrue(any(line.startswith("    cites: ") and item in line for line in lines), item)


class ShowCommandTests(unittest.TestCase):
    """Refusals and usage errors of show: nothing is printed for a snapshot that does not verify."""

    def test_changed_snapshot_is_refused_with_nothing_on_stdout(self):
        snapshot = copy.deepcopy(load_json(EXAMPLES / "payments.snapshot.json"))
        snapshot["as_of"] = "2026-06-02T12:00:00Z"
        with tempfile.TemporaryDirectory() as tmp:
            result = run_cli("show", str(write_json(tmp, "snapshot.json", snapshot)))
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertNotIn("Traceback", result.stderr)

    def test_unreadable_snapshot_exits_one_with_nothing_on_stdout(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = run_cli("show", str(Path(tmp) / "missing.json"))
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertNotIn("Traceback", result.stderr)

    def test_missing_or_extra_argument_is_a_usage_error(self):
        self.assertEqual(run_cli("show").returncode, 2)
        self.assertEqual(run_cli("show", "a.json", "b.json").returncode, 2)


if __name__ == "__main__":
    unittest.main()
