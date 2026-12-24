"""Tests for the synthetic review fixtures in tests/review-fixtures, run through the profile resolver and executor.

Expected outcomes, gate results and reasons come only from the hand-written `expected` block of each review.json
(and from the expectations written in these tests), never from the scripts. Changes to documents are made in
memory through tests/review_fixture.py.
"""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from dap.snapshot import resolve_locator  # noqa: E402
from review_catalog import load_json  # noqa: E402
from review_fixture import (  # noqa: E402
    FIXTURES, NAMES, accepted, approve, entry_of, load, outcomes, reasons, review, short, stamp,
)
from review_profile import ResolutionError, resolve  # noqa: E402

MONOLITH = "modular-monolith"
MICROSERVICES = "microservices"
CORE_RULE_PREFIX = "core-architecture-knowledge/"
HEX_64 = re.compile(r"[0-9a-fA-F]{64}")
SYNTHETIC = re.compile(r"synthetic test fixture", re.IGNORECASE)


def expected_of(name):
    """Return the hand-written expected block of a fixture, read from its review.json."""
    return load_json(FIXTURES / name / "review.json")["expected"]


def scoped_area(documents, identifier):
    """Return the scoped profile's decision-area selection for one area, by short id."""
    return next(item for item in documents["scoped"]["decision_areas"]
                if item["ref"] == CORE_RULE_PREFIX + identifier)


def determination(documents, identifier, condition_prefix=None):
    """Return the request determination for one rule, optionally by the start of its condition text."""
    return next(item for item in documents["request"]["determinations"]
                if item["ref"] == CORE_RULE_PREFIX + identifier
                and (condition_prefix is None or item["condition"].startswith(condition_prefix)))


def results_all_pass(documents):
    """Set every rule result of the assessment to pass, in memory, and return the documents."""
    for entry in documents["assessment"]["rules"]:
        entry["result"] = "pass"
    return documents


def statuses(node, where=()):
    """Yield (location, value) for every "status" key of a parsed JSON document, depth first."""
    if isinstance(node, dict):
        if "status" in node:
            yield where, node["status"]
        for key, value in node.items():
            yield from statuses(value, where + (key,))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from statuses(value, where + (index,))


class AsWrittenTest(unittest.TestCase):
    """Check each fixture as written, without approval: outcomes, evidence, exceptions and gate reasons."""

    def test_as_written_matches_expected_outcomes(self):
        """Every outcome, every accepted exception and the expected reasons match, with not_approved added."""
        for name in NAMES:
            with self.subTest(fixture=name):
                expected = expected_of(name)
                _, report = review(load(name))
                self.assertEqual(outcomes(report), expected["outcomes"])
                self.assertEqual(accepted(report), sorted(expected["accepted"]))
                wanted = {code: sorted(refs) for code, refs in expected["reasons_when_approved"].items()}
                wanted["not_approved"] = []
                self.assertEqual(reasons(report), wanted)

    def test_as_written_cites_no_missing_evidence_and_never_passes(self):
        """No rule or area cites evidence that the submission lacks, and the unapproved gate is not pass."""
        for name in NAMES:
            with self.subTest(fixture=name):
                _, report = review(load(name))
                for entry in report["rules"] + report["decision_areas"]:
                    self.assertEqual(entry["evidence_not_found"], [], entry["ref"])
                self.assertEqual(report["authority"], "unapproved")
                self.assertNotEqual(report["gate"]["result"], "pass")


class ApprovedTest(unittest.TestCase):
    """Check the gate of each fixture when both profiles are approved in memory."""

    def test_approved_gate_matches_expected(self):
        """The gate result and the reasons match gate_when_approved and reasons_when_approved."""
        for name in NAMES:
            with self.subTest(fixture=name):
                expected = expected_of(name)
                _, report = review(approve(load(name)))
                self.assertEqual(report["authority"], "approved")
                self.assertEqual(report["gate"]["result"], expected["gate_when_approved"])
                wanted = {code: sorted(refs) for code, refs in expected["reasons_when_approved"].items()}
                self.assertEqual(reasons(report), wanted)


class TopologyTest(unittest.TestCase):
    """Check that each fixture is neutral toward topology: the other option fails, its own option passes."""

    def test_other_topology_fails_area_001_as_mandatory(self):
        """Each fixture fails AREA-001 under mandatory_failed when its scope expects the other fixture's option."""
        cases = ((MONOLITH, "OPT-004"), (MICROSERVICES, "OPT-002"))
        for name, other_option in cases:
            with self.subTest(fixture=name):
                documents = load(name)
                scoped_area(documents, "AREA-001")["expected"] = other_option
                _, report = review(approve(documents))
                self.assertEqual(outcomes(report)["AREA-001"], "fail")
                self.assertIn("AREA-001", reasons(report)["mandatory_failed"])
                self.assertEqual(report["gate"]["result"], "fail")

    def test_monolith_passes_under_its_own_topology(self):
        """The monolith, approved in memory with its own topology, passes its gate and AREA-001."""
        _, report = review(approve(load(MONOLITH)))
        self.assertEqual(outcomes(report)["AREA-001"], "pass")
        self.assertEqual(report["gate"]["result"], "pass")

    def test_microservices_passes_under_its_own_topology(self):
        """With every result set to pass, no exception, and RULE-006 and RULE-012 confirmed, the gate passes."""
        documents = results_all_pass(load(MICROSERVICES))
        documents["exceptions"]["exceptions"] = []
        documents["dispositions"]["dispositions"] = [
            {"id": "DSP-001", "target": CORE_RULE_PREFIX + "RULE-006", "decision": "confirmed",
             "reviewed_by": "fixture-reviewer", "reviewed_at": "2026-05-21T09:00:00Z",
             "rationale": "Confirmed for this test only."},
            {"id": "DSP-002", "target": CORE_RULE_PREFIX + "RULE-012", "decision": "confirmed",
             "reviewed_by": "fixture-reviewer", "reviewed_at": "2026-05-21T09:20:00Z",
             "rationale": "Confirmed for this test only."},
        ]
        _, report = review(approve(stamp(documents)))
        self.assertEqual(outcomes(report)["AREA-001"], "pass")
        self.assertEqual(report["gate"]["result"], "pass")
        self.assertEqual(reasons(report), {})


class ConflictTest(unittest.TestCase):
    """Check that a scope which conflicts with the organization is refused, and the refusal names the rule."""

    def assert_refused_naming(self, documents, identifier):
        """Assert that the resolver refuses the documents and that a problem names the rule."""
        with self.assertRaises(ResolutionError) as context:
            resolve(documents["organization"], documents["request"], documents["catalogs"],
                    scoped=documents["scoped"], exceptions=documents["exceptions"])
        self.assertTrue(any(identifier in problem for problem in context.exception.problems),
                        context.exception.problems)

    def test_scope_cannot_make_mandatory_rule_advisory(self):
        """A scope that makes RULE-022 advisory is refused, and the refusal names RULE-022."""
        documents = load(MONOLITH)
        documents["scoped"]["rules"].append({
            "ref": CORE_RULE_PREFIX + "RULE-022", "enforcement": "advisory", "human_review": False,
            "severity": "high", "rationale": "Test: try to weaken a mandatory rule."})
        self.assert_refused_naming(documents, "RULE-022")

    def test_scope_cannot_exclude_mandatory_rule(self):
        """A scope that excludes RULE-018, which the organization makes mandatory, is refused and names it."""
        documents = load(MONOLITH)
        documents["scoped"]["rules"].append({
            "ref": CORE_RULE_PREFIX + "RULE-018", "enforcement": "excluded", "rationale": "Test: try to drop it."})
        self.assert_refused_naming(documents, "RULE-018")

    def test_scope_cannot_lower_severity_of_mandatory_rule(self):
        """A scope that lowers the severity of RULE-006 is refused, and the refusal names RULE-006."""
        documents = load(MICROSERVICES)
        documents["scoped"]["rules"].append({
            "ref": CORE_RULE_PREFIX + "RULE-006", "severity": "low", "rationale": "Test: try to lower it."})
        self.assert_refused_naming(documents, "RULE-006")


class ExceptionTest(unittest.TestCase):
    """Check that the microservices exception accepts RULE-024 until it expires."""

    def test_exception_accepts_while_in_time(self):
        """At the fixture's own time, EXC-001 accepts the RULE-024 failure and the gate lists it as accepted."""
        _, report = review(load(MICROSERVICES))
        self.assertEqual(outcomes(report)["RULE-024"], "fail")
        self.assertTrue(entry_of(report, "RULE-024")["accepted"])
        self.assertEqual(accepted(report), ["RULE-024"])

    def test_expired_exception_no_longer_accepts(self):
        """With as_of on 2026-09-01 the exception has expired, so RULE-024 is in mandatory_failed."""
        documents = load(MICROSERVICES)
        documents["request"]["as_of"] = "2026-09-01T00:00:00Z"
        _, report = review(documents)
        self.assertIn("RULE-024", reasons(report)["mandatory_failed"])
        self.assertFalse(entry_of(report, "RULE-024")["accepted"])
        self.assertIsNone(entry_of(report, "RULE-024")["exception"])
        self.assertEqual(report["gate"]["result"], "fail")


class LimitTest(unittest.TestCase):
    """Check the advisory limit of the organization on the approved monolith."""

    def test_zero_medium_limit_is_exceeded_by_rule_026(self):
        """With medium lowered to 0, the approved monolith needs review, and RULE-026 exceeds the limit."""
        documents = load(MONOLITH)
        documents["organization"]["gate"]["advisory_limits"]["medium"] = 0
        _, report = review(approve(documents))
        self.assertEqual(report["gate"]["result"], "needs_review")
        self.assertEqual(reasons(report), {"advisory_limit_exceeded": ["RULE-026"]})


class ApplicabilityTest(unittest.TestCase):
    """Check that an applicability answer from someone who is not an authority leaves the rule unknown."""

    def test_answer_by_non_authority_makes_rule_unknown_and_counts_against_limit(self):
        """RULE-009 becomes unknown, and with RULE-026 it exceeds the medium limit of 1."""
        documents = load(MONOLITH)
        determination(documents, "RULE-009").update(decided_by="fixture-intern")
        _, report = review(approve(documents))
        rule_009 = entry_of(report, "RULE-009")
        self.assertEqual(rule_009["outcome"], "unknown")
        self.assertEqual(rule_009["basis"], "applicability_undetermined")
        self.assertEqual(report["gate"]["result"], "needs_review")
        exceeded = [r for r in report["gate"]["reasons"] if r["code"] == "advisory_limit_exceeded"]
        self.assertEqual([sorted(short(ref) for ref in r["refs"]) for r in exceeded], [["RULE-009", "RULE-026"]])


class EvidenceTest(unittest.TestCase):
    """Check that a removed evidence file leaves the rule unknown with the evidence_not_found basis."""

    def test_missing_restore_exercise_gives_unknown_and_needs_review(self):
        """Without evidence/restore-exercise.md, RULE-024 is unknown and the gate needs review."""
        files = dict(load(MONOLITH)["files"])
        del files["evidence/restore-exercise.md"]
        _, report = review(approve(load(MONOLITH, files=files)))
        rule_024 = entry_of(report, "RULE-024")
        self.assertEqual(rule_024["outcome"], "unknown")
        self.assertEqual(rule_024["basis"], "evidence_not_found")
        self.assertEqual(len(rule_024["evidence_not_found"]), 3)
        self.assertEqual(report["gate"]["result"], "needs_review")
        self.assertEqual(reasons(report), {"mandatory_unknown": ["RULE-024"]})


class FixtureFilesTest(unittest.TestCase):
    """Check the fixture files on disk: locators, statuses, hashes and the synthetic notice."""

    def test_request_locators_resolve_in_submission(self):
        """Every evidence locator in the request's determinations resolves in the submitted files."""
        for name in NAMES:
            with self.subTest(fixture=name):
                documents = load(name)
                for determination_record in documents["request"]["determinations"]:
                    for locator in determination_record["evidence"]:
                        self.assertTrue(resolve_locator(documents["files"], locator), locator)

    def test_statuses_on_disk_are_illustrative_except_exception_entries(self):
        """Every JSON status on disk is illustrative, except the status of an exception entry."""
        checked = 0
        for path in sorted(FIXTURES.rglob("*.json")):
            for where, value in statuses(load_json(path)):
                if where[:1] == ("exceptions",):
                    continue
                checked += 1
                self.assertEqual(value, "illustrative", f"{path.relative_to(FIXTURES)} {where}")
        self.assertGreater(checked, 0, "the walk must find at least one status")

    def test_no_file_on_disk_holds_a_64_digit_hex_hash(self):
        """No file under tests/review-fixtures contains a 64-digit hexadecimal string."""
        for path in sorted(p for p in FIXTURES.rglob("*") if p.is_file()):
            with self.subTest(path=str(path.relative_to(FIXTURES))):
                self.assertIsNone(HEX_64.search(path.read_text(encoding="utf-8")))

    def test_requirements_and_architecture_declare_synthetic_fixture(self):
        """Each requirements.md and architecture.md says that it is a synthetic test fixture."""
        documents = sorted(p for p in FIXTURES.rglob("*.md") if p.name in ("requirements.md", "architecture.md"))
        self.assertGreater(len(documents), 0, "the walk must find at least one requirements or architecture file")
        for path in documents:
            with self.subTest(path=str(path.relative_to(FIXTURES))):
                self.assertRegex(path.read_text(encoding="utf-8"), SYNTHETIC)


if __name__ == "__main__":
    unittest.main()
