"""Lifecycle of one synthetic architecture: its authoring snapshot, a first review, and a second review after a change.

The order desk of tests/review-fixtures/modular-monolith is followed through three histories that share one set of
rules: create/ (requirements only), the base submission (the first review) and update/ (the change and the second
review). Expected outcomes, gates, the change's impact and the decision records are taken from the hand-written
blocks of the fixture files and from the expectations written here, never from the scripts' output. Everything runs
in memory through tests/review_fixture.py.
"""
from __future__ import annotations

import argparse
import contextlib
import copy
import io
import re
import shlex
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import review_catalog  # noqa: E402
import review_design  # noqa: E402
import review_profile  # noqa: E402
from dap import workflow  # noqa: E402
from review_catalog import load_json  # noqa: E402
from review_design import ReviewError, evaluate  # noqa: E402
import review_fixture  # noqa: E402
from review_fixture import (  # noqa: E402
    FIXTURES, ORDER_DESK, accepted, approve, entry_of, load, load_create, load_update, outcomes, reasons, review,
    short, snapshot_of, stamp,
)

CORE_CATALOG = ROOT / "review-catalog" / "catalogs" / "core.catalog.json"
RULE_SOURCES = (ROOT / "skills", ROOT / "framework")
COMMAND_DOCS = (ROOT / "review-catalog" / "workflow.md", ROOT / "review-catalog" / "README.md")
SCRIPTS = {"review_catalog": review_catalog, "review_profile": review_profile, "review_design": review_design}
MIN_COMMANDS = 10
FENCE = re.compile(r"^[ \t]*```sh[ \t]*\n(.*?)^[ \t]*```[ \t]*$", re.M | re.S)
CONTINUATION = re.compile(r"\\[ \t]*\n")
ACCEPTED = re.compile(r"^- Status: Accepted", re.M)
STATUS_LINE = re.compile(r"^- Status:.*$\n?", re.M)
SUPERSEDES_LINE = re.compile(r"^- Supersedes:(.*)$", re.M)
ADR_ID = re.compile(r"ADR-\d+")
SUPERSEDED_BY = re.compile(r"Superseded by (ADR-\d+)")
FIXTURE_DIR = FIXTURES / ORDER_DESK
WORKFLOW = COMMAND_DOCS[0]
EXAMPLE_BLOCK = re.compile(r"^```markdown[ \t]*\n(.*?)^```[ \t]*$", re.M | re.S)


def target_hashes(snapshot):
    """Return {short id: target_hash} for every rule and decision area in force in a snapshot."""
    return {short(entry["ref"]): entry["target_hash"] for entry in snapshot["rules"] + snapshot["decision_areas"]}


def trace_links(change_links, earlier_assessment):
    """Return the links of an impact analysis: the trace links of the change, plus one link from each earlier result
    to each element of its affected list."""
    links = [dict(link) for link in change_links]
    for entry in earlier_assessment["rules"] + earlier_assessment["decision_areas"]:
        links += [{"from": short(entry["ref"]), "to": target} for target in entry.get("affected", [])]
    return links


def changed_files(before, after):
    """Return the sorted relative paths that were added, removed or whose bytes differ between two submissions."""
    return sorted(path for path in set(before) | set(after) if before.get(path) != after.get(path))


def cited_paths(entry):
    """Return the file paths that the evidence locators of one assessment entry cite."""
    return {locator.split("#", 1)[0] for locator in entry["evidence"]}


def _records(files):
    """Return {ADR id: text} for the decision records of a submission."""
    records = {}
    for path, data in files.items():
        match = ADR_ID.search(Path(path).name) if path.startswith("decisions/") else None
        if match:
            records[match.group(0)] = data.decode("utf-8")
    return records


def _status(text):
    """Return the text after "- Status:" of a decision record, or an empty string."""
    match = re.search(r"^- Status: (.*)$", text, re.M)
    return match.group(1) if match else ""


def _supersedes(text):
    """Return the ADR ids named in the Supersedes line of a decision record."""
    match = SUPERSEDES_LINE.search(text)
    return ADR_ID.findall(match.group(1)) if match else []


def _successor_of(text):
    """Return the ADR id that a decision record's status says supersedes it, or None."""
    match = SUPERSEDED_BY.search(_status(text))
    return match.group(1) if match else None


def decision_problems(before, after):
    """Return the problems with the decision records of a later submission, compared with an earlier one.

    Every record accepted in the earlier submission must still exist and may differ only in its "- Status:" line.
    A record whose new status says "Superseded by" a successor must be named in that successor's "- Supersedes:"
    line, and the successor must be accepted. A successor that is only proposed is a problem too, because the old
    record stays in force until the new one is accepted. An accepted record that supersedes an earlier one must be
    named by that one, and every predecessor named by a new record must exist in the earlier submission. A proposed
    record may name a predecessor without the predecessor naming it back.

    Args:
        before: The earlier submission's files, as a mapping from relative path to bytes.
        after: The later submission's files, in the same form.

    Returns:
        A list of problems, empty when the records were superseded and not rewritten.
    """
    old, new = _records(before), _records(after)
    problems = []
    for identifier, text in sorted(old.items()):
        if not ACCEPTED.search(text):
            continue
        if identifier not in new:
            problems.append(f"{identifier} was accepted and is deleted")
            continue
        if STATUS_LINE.sub("", text) != STATUS_LINE.sub("", new[identifier]):
            problems.append(f"{identifier} was changed beyond its status line")
        successor = _successor_of(new[identifier])
        if successor and successor in new and not ACCEPTED.search(new[successor]):
            problems.append(f"{identifier} names {successor} as its successor, which is not accepted")
        elif successor and identifier not in _supersedes(new.get(successor, "")):
            problems.append(f"{identifier} names {successor} as its successor, which does not supersede it")
    for identifier, text in sorted(new.items()):
        for predecessor in _supersedes(text):
            if predecessor not in old:
                problems.append(f"{identifier} supersedes {predecessor}, which is not in the earlier submission")
            elif ACCEPTED.search(text) and _successor_of(new.get(predecessor, "")) != identifier:
                problems.append(f"{predecessor} does not name {identifier} as its successor")
    return problems


def documented_commands(text):
    """Return the argument lists of the review commands in the sh blocks of a Markdown text.

    A command is a line that starts with "python scripts/review_" after its continuation lines are joined. Each one is
    split with shlex, so quoted values stay whole.

    Args:
        text: The Markdown text.

    Returns:
        A list of lists of words, one per command.
    """
    found = []
    for block in FENCE.findall(text):
        for line in CONTINUATION.sub(" ", block).splitlines():
            if line.strip().startswith("python scripts/review_"):
                found.append(shlex.split(line.strip()))
    return found


class _Parsed(Exception):
    """Stops a script after its arguments parsed, so that its command does not run."""

    def __init__(self, namespace):
        super().__init__("arguments parsed")
        self.namespace = namespace


def parse_arguments(main, argv):
    """Parse the arguments of a script's command line with the script's own parser, and run no command.

    The review scripts build their parser inside main(), so this patches parse_args of argparse: once the arguments
    parse, the patch stops main before the command runs. An unknown option, a missing value or an unknown command
    makes argparse exit with SystemExit, which propagates to the caller.

    Args:
        main: The script's main function.
        argv: The arguments after the script name.

    Returns:
        The parsed argparse namespace.

    Raises:
        SystemExit: When argparse refuses the arguments.
    """
    original = argparse.ArgumentParser.parse_args

    def stop_after_parsing(parser, args=None, namespace=None):
        raise _Parsed(original(parser, args, namespace))

    with mock.patch.object(argparse.ArgumentParser, "parse_args", stop_after_parsing):
        with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            try:
                main(argv)
            except _Parsed as parsed:
                return parsed.namespace
    raise AssertionError("the script ran a command instead of stopping after its arguments parsed")


def parse_command(words):
    """Parse one documented command ("python scripts/review_x.py ...") and raise AssertionError when it is refused."""
    script = Path(words[1]).stem
    if script not in SCRIPTS:
        raise AssertionError(f"{' '.join(words)}: no such review script")
    try:
        return parse_arguments(SCRIPTS[script].main, words[2:])
    except SystemExit as exc:
        raise AssertionError(f"{' '.join(words)} is refused by its parser (exit {exc.code})") from None


def _normalized(text):
    """Return the text with every run of whitespace replaced by one space."""
    return " ".join(text.split())


def example_section(text):
    """Return the workflow's example section, from its "### Example" heading to the next "## " heading."""
    start = text.index("### Example")
    return text[start:text.index("\n## ", start)]


def example_rules(section):
    """Return (rule id, condition, earlier answer, new request) for each table row of the example that names a rule."""
    rows = []
    for line in section.splitlines():
        if line.startswith("| RULE-"):
            first, earlier, new = [cell.strip() for cell in line.strip().strip("|").split("|")]
            identifier, _, condition = first.partition(": ")
            rows.append((identifier, condition, earlier.split("`")[1], new))
    return rows


def example_files(section):
    """Return {path: what happens to it} for the rows of the example's file table, without the backticks."""
    rows = {}
    for line in section.splitlines():
        if line.startswith("| `"):
            path, what = [cell.strip() for cell in line.strip().strip("|").split("|")]
            rows[path.strip("`")] = what
    return rows


def example_prose(section):
    """Return the text of the example outside its tables and its markdown block, as one line."""
    return " ".join(line for line in EXAMPLE_BLOCK.sub("", section).splitlines() if not line.startswith("|"))


class LifecycleTest(unittest.TestCase):
    """Build the three histories once for the tests of this class. Tests must not change these documents."""

    @classmethod
    def setUpClass(cls):
        cls.authoring = load_create()
        cls.first = load(ORDER_DESK)
        cls.second = load_update()
        cls.authoring_snapshot = snapshot_of(cls.authoring)
        cls.first_snapshot, cls.first_report = review(cls.first)
        cls.second_snapshot, cls.second_report = review(cls.second)
        cls.expected_authoring = load_json(FIXTURE_DIR / "create" / "review.json")["expected"]
        cls.expected_first = load_json(FIXTURE_DIR / "review.json")["expected"]
        cls.expected_second = load_json(FIXTURE_DIR / "update" / "review.json")["expected"]
        cls.change = cls.second["change"]


class SameRulesTest(LifecycleTest):
    """Check that the authoring snapshot and both reviews use the same catalog, profiles and rule wording."""

    def test_catalog_version_and_hash_are_the_same(self):
        """The authoring snapshot and both reviews pin the same catalog version and content hash."""
        pins = [(c["id"], c["version"], c["content_hash"]) for c in self.authoring_snapshot["inputs"]["catalogs"]]
        self.assertTrue(pins)
        for snapshot in (self.first_snapshot, self.second_snapshot):
            with self.subTest(snapshot=snapshot["snapshot_id"][:12]):
                self.assertEqual([(c["id"], c["version"], c["content_hash"])
                                  for c in snapshot["inputs"]["catalogs"]], pins)

    def test_profile_hashes_are_the_same(self):
        """Both profiles have the same content hash in the authoring snapshot and in both reviews."""
        def profiles(snapshot):
            inputs = snapshot["inputs"]
            return (inputs["organization_profile"]["content_hash"], inputs["scoped_profile"]["content_hash"])

        expected = profiles(self.authoring_snapshot)
        self.assertEqual(profiles(self.first_snapshot), expected)
        self.assertEqual(profiles(self.second_snapshot), expected)

    def test_every_rule_and_area_has_the_same_target_hash_in_all_three(self):
        """Every rule and area in force has one target_hash in the authoring snapshot and in both reviews."""
        expected = target_hashes(self.authoring_snapshot)
        self.assertEqual(len(expected), 12)
        self.assertEqual(target_hashes(self.first_snapshot), expected)
        self.assertEqual(target_hashes(self.second_snapshot), expected)

    def test_every_result_of_both_reports_carries_the_hash_of_its_rule(self):
        """Each result of the two reports has the target_hash of its rule or area in the snapshot it was made from."""
        for snapshot, report in ((self.first_snapshot, self.first_report), (self.second_snapshot, self.second_report)):
            hashes = target_hashes(snapshot)
            for entry in report["rules"] + report["decision_areas"]:
                with self.subTest(ref=entry["ref"]):
                    self.assertEqual(entry["target_hash"], hashes[short(entry["ref"])])


class AuthoringTest(LifecycleTest):
    """Check what the author sees before the design exists: applicable and undetermined rules, with their wording."""

    def test_applicable_and_undetermined_rules_match_expected(self):
        """The authoring snapshot marks exactly the expected rules applicable and undetermined, and no others."""
        rules = self.authoring_snapshot["rules"]
        applicable = sorted(short(r["ref"]) for r in rules if r["applicability"] == "applicable")
        undetermined = sorted(short(r["ref"]) for r in rules if r["applicability"] == "undetermined")
        self.assertEqual(applicable, sorted(self.expected_authoring["applicable"]))
        self.assertEqual(undetermined, sorted(self.expected_authoring["undetermined"]))
        self.assertEqual(sorted(short(r["ref"]) for r in rules), sorted(applicable + undetermined))

    def test_every_rule_in_the_authoring_snapshot_has_a_statement_and_evidence(self):
        """Each rule of the authoring snapshot carries a statement and at least one evidence text."""
        for rule in self.authoring_snapshot["rules"]:
            with self.subTest(ref=rule["ref"]):
                definition = rule["definition"]
                self.assertTrue(definition["statement"].strip())
                self.assertTrue([text for text in definition["evidence"] if text.strip()])


class ReviewMatchesExpectationTest(LifecycleTest):
    """Check both reviews against their hand-written expected blocks, as written and approved in memory."""

    def assert_as_written(self, documents, expected):
        """Assert the outcomes, accepted exceptions and reasons of a review without approval."""
        _, report = review(documents)
        self.assertEqual(outcomes(report), expected["outcomes"])
        self.assertEqual(accepted(report), sorted(expected["accepted"]))
        wanted = {code: sorted(refs) for code, refs in expected["reasons_when_approved"].items()}
        wanted["not_approved"] = []
        self.assertEqual(reasons(report), wanted)
        self.assertNotEqual(report["gate"]["result"], "pass")

    def assert_approved(self, documents, expected):
        """Assert the outcomes and the gate of a review when both profiles are approved in memory."""
        _, report = review(approve(documents))
        self.assertEqual(outcomes(report), expected["outcomes"])
        self.assertEqual(report["gate"]["result"], expected["gate_when_approved"])
        wanted = {code: sorted(refs) for code, refs in expected["reasons_when_approved"].items()}
        self.assertEqual(reasons(report), wanted)

    def test_first_review_matches_expected_as_written(self):
        """The first review, as written, has the expected outcomes, no accepted exception and no approved reasons."""
        self.assert_as_written(self.first, self.expected_first)

    def test_first_review_matches_expected_when_approved(self):
        """The first review, approved in memory, passes its gate as the expected block says."""
        self.assert_approved(self.first, self.expected_first)

    def test_second_review_matches_expected_as_written(self):
        """The second review, as written, has the expected outcomes, no accepted exception and no approved reasons."""
        self.assert_as_written(self.second, self.expected_second)

    def test_second_review_matches_expected_when_approved(self):
        """The second review, approved in memory, passes its gate as the expected block says."""
        self.assert_approved(self.second, self.expected_second)


class DecisionRecordTest(LifecycleTest):
    """Check that accepted decision records are superseded and not rewritten, and that the helper notices breaks."""

    def test_accepted_records_are_superseded_not_rewritten(self):
        """Between the two submissions, the accepted record changed only its status and the new record supersedes it."""
        self.assertEqual(decision_problems(self.first["files"], self.second["files"]), [])
        old, new = _records(self.first["files"]), _records(self.second["files"])
        self.assertEqual(_supersedes(new["ADR-0003"]), ["ADR-0002"])
        self.assertEqual(_successor_of(new["ADR-0002"]), "ADR-0003")
        self.assertEqual(_status(old["ADR-0002"]), "Accepted on 2026-04-21 by the lead architect")
        self.assertEqual(_status(new["ADR-0002"]),
                         "Superseded by ADR-0003 on 2026-06-10. Accepted on 2026-04-21 by the lead architect")

    def test_a_proposed_successor_needs_no_naming_by_the_old_record(self):
        """With ADR-0003 only proposed and ADR-0002 unchanged, the old record stays in force and nothing is wrong."""
        after = dict(self.second["files"])
        key = next(path for path in after if path.endswith("ADR-0002-billing-does-not-call-orders.md"))
        after[key] = self.first["files"][key]
        after[self._adr_3_key(after)] = after[self._adr_3_key(after)].replace(
            b"- Status: Accepted on 2026-06-10", b"- Status: Proposed on 2026-06-10")
        self.assertEqual(decision_problems(self.first["files"], after), [])

    def test_old_record_that_names_a_proposed_successor_is_a_problem(self):
        """ADR-0002 says it is superseded by ADR-0003, which is only proposed: exactly that problem is reported."""
        after = dict(self.second["files"])
        after[self._adr_3_key(after)] = after[self._adr_3_key(after)].replace(
            b"- Status: Accepted on 2026-06-10", b"- Status: Proposed on 2026-06-10")
        self.assertEqual(decision_problems(self.first["files"], after),
                         ["ADR-0002 names ADR-0003 as its successor, which is not accepted"])

    def test_accepted_successor_that_the_old_record_does_not_name_is_still_a_problem(self):
        """ADR-0003 is accepted, but ADR-0002 is unchanged: the existing problem is reported, and only that one."""
        after = dict(self.second["files"])
        key = next(path for path in after if path.endswith("ADR-0002-billing-does-not-call-orders.md"))
        after[key] = self.first["files"][key]
        self.assertEqual(decision_problems(self.first["files"], after),
                         ["ADR-0002 does not name ADR-0003 as its successor"])

    @staticmethod
    def _adr_3_key(files):
        """Return the path of the ADR-0003 record in a submission."""
        return next(path for path in files if path.endswith("ADR-0003-orders-reports-address-changes.md"))

    def test_helper_notices_a_supersession_that_the_old_record_does_not_name(self):
        """The helper reports a new record that supersedes an old one whose status still says Accepted."""
        after = dict(self.second["files"])
        key = next(path for path in after if path.endswith("ADR-0002-billing-does-not-call-orders.md"))
        after[key] = self.first["files"][key]
        self.assertIn("ADR-0002 does not name ADR-0003 as its successor",
                      decision_problems(self.first["files"], after))

    def test_helper_notices_an_edited_reasoning(self):
        """The helper reports a record of the earlier submission whose reasoning was edited."""
        after = dict(self.second["files"])
        key = next(path for path in after if path.endswith("ADR-0002-billing-does-not-call-orders.md"))
        after[key] = after[key].replace(b"Option 2.", b"Option 1.")
        self.assertIn("ADR-0002 was changed beyond its status line", decision_problems(self.first["files"], after))

    def test_helper_notices_a_deleted_record(self):
        """The helper reports an accepted record of the earlier submission that is missing from the later one."""
        after = {path: data for path, data in self.second["files"].items()
                 if not path.endswith("ADR-0002-billing-does-not-call-orders.md")}
        self.assertIn("ADR-0002 was accepted and is deleted", decision_problems(self.first["files"], after))

    def test_helper_notices_a_successor_that_does_not_supersede(self):
        """The helper reports a superseded record whose successor does not name it in its Supersedes line."""
        after = dict(self.second["files"])
        key = next(path for path in after if path.endswith("ADR-0003-orders-reports-address-changes.md"))
        after[key] = after[key].replace(b"- Supersedes: ADR-0002", b"- Supersedes: none")
        self.assertTrue(decision_problems(self.first["files"], after))


class ImpactTest(LifecycleTest):
    """Check which rules the change reaches through the trace links and the earlier results' affected elements."""

    def plan(self):
        """Return the change plan of the second submission, built from the links of the first review."""
        links = trace_links(self.change["links"], self.first["assessment"])
        return workflow.plan_change(self.change["changed_ids"], links, self.change["kind"])

    def test_plan_reaches_exactly_the_expected_rules(self):
        """The change reaches exactly the expected rules, and none of the unaffected ones."""
        reached = sorted(i for i in self.plan()["affected_ids"] if i.startswith("RULE-"))
        self.assertEqual(reached, sorted(self.change["expected_affected_rules"]))
        for identifier in self.change["expected_unaffected_rules"]:
            self.assertNotIn(identifier, reached)

    def test_links_do_not_lead_to_the_rule_whose_answer_changed(self):
        """The changed answer's rule is not reached by the links, though the second assessment has a result for it."""
        reached = set(self.plan()["affected_ids"])
        assessed = {short(entry["ref"]) for entry in self.second["assessment"]["rules"]}
        for identifier in self.change["expected_changed_answers"]:
            with self.subTest(identifier=identifier):
                self.assertIn(identifier, assessed)
                self.assertNotIn(identifier, reached)


class ApplicabilityChangeTest(LifecycleTest):
    """Check which applicability answers the change alters, between the first and the second snapshot."""

    def test_only_the_expected_answers_change_applicability(self):
        """The rules whose applicability differs between the two snapshots are the expected changed answers."""
        first = {short(r["ref"]): r["applicability"] for r in self.first_snapshot["rules"]}
        second = {short(r["ref"]): r["applicability"] for r in self.second_snapshot["rules"]}
        changed = sorted(identifier for identifier in first if first[identifier] != second.get(identifier))
        self.assertEqual(changed, sorted(self.change["expected_changed_answers"]))

    def test_changed_answer_goes_from_not_applicable_to_applicable(self):
        """Each expected changed rule is not applicable in the first snapshot and applicable in the second."""
        first = {short(r["ref"]): r["applicability"] for r in self.first_snapshot["rules"]}
        second = {short(r["ref"]): r["applicability"] for r in self.second_snapshot["rules"]}
        for identifier in self.change["expected_changed_answers"]:
            with self.subTest(identifier=identifier):
                self.assertEqual(first[identifier], "not_applicable")
                self.assertEqual(second[identifier], "applicable")


class DeterminationOverlayTest(unittest.TestCase):
    """Check that the update's determinations are laid over the first request's, and that a typo is refused."""

    def test_unknown_update_answer_is_refused(self):
        """An update answer whose condition matches no earlier answer makes load_update refuse, and no file changes."""
        original = review_fixture.load_json

        def with_typo(path, *args, **kwargs):
            data = original(path, *args, **kwargs)
            if Path(path).parent.name == "update":
                data = copy.deepcopy(data)
                data["request"]["determinations"][0]["condition"] = "A condition that no earlier answer has"
            return data

        with mock.patch.object(review_fixture, "load_json", side_effect=with_typo):
            with self.assertRaises(ValueError) as caught:
                review_fixture.load_update()
        self.assertIn("matches no earlier answer", str(caught.exception))


class EveryRuleAgainTest(LifecycleTest):
    """Check that the rules the links do not reach are still assessed again when they cite a changed file."""

    def test_rule_008_cites_a_changed_file_that_the_links_miss(self):
        """RULE-008 cites a changed file that the links do not reach, so the impact list alone would miss it."""
        changed = changed_files(self.first["files"], self.second["files"])
        self.assertIn("checks/openapi-edition.json", changed)
        reached = {i for i in workflow.plan_change(self.change["changed_ids"],
                                                   trace_links(self.change["links"], self.first["assessment"]),
                                                   self.change["kind"])["affected_ids"]}
        citing = {short(entry["ref"]) for entry in self.second["assessment"]["rules"]
                  if cited_paths(entry) & set(changed)}
        missed = sorted(identifier for identifier in citing if identifier not in reached)
        self.assertIn("RULE-008", missed)


class NothingCarriedOverTest(LifecycleTest):
    """Check that the first assessment and its dispositions do not carry over to the second submission."""

    def test_first_assessment_is_refused_and_the_refusal_names_the_baseline(self):
        """The first assessment is refused for the second submission, and the refusal names the baseline hash."""
        with self.assertRaises(ReviewError) as caught:
            evaluate(self.second_snapshot, self.first["assessment"], self.second["files"], None)
        self.assertTrue(any("baseline_hash" in problem for problem in caught.exception.problems),
                        caught.exception.problems)

    def test_first_dispositions_are_not_applied_and_the_reviews_reopen(self):
        """With the second assessment and the first dispositions, both are not applied and the reviews reopen."""
        report = evaluate(self.second_snapshot, self.second["assessment"], self.second["files"],
                          self.first["dispositions"])
        self.assertEqual(sorted(item["id"] for item in report["dispositions_not_applied"]), ["DSP-001", "DSP-002"])
        for identifier in ("RULE-006", "RULE-012"):
            with self.subTest(identifier=identifier):
                self.assertEqual(entry_of(report, identifier)["human_review"]["status"], "pending")

    def test_gate_needs_review_while_the_first_dispositions_are_carried_over(self):
        """Approved in memory, the second review with only the first dispositions does not pass its gate."""
        documents = approve(self.second)
        documents["dispositions"] = approve(self.first)["dispositions"]
        _, report = review(documents)
        self.assertEqual(report["gate"]["result"], "needs_review")


class ReplayedApplicabilityTest(LifecycleTest):
    """An applicability answer given for the first design, replayed on the second, can cite text that is gone."""

    def replayed_report(self):
        """Return the report of the second submission with the first request's answers, in memory only."""
        documents = copy.deepcopy(self.second)
        documents["request"]["determinations"] = copy.deepcopy(self.first["request"]["determinations"])
        return review(documents)[1]

    def test_replayed_answer_lists_exactly_the_rule_whose_quote_is_gone(self):
        """RULE-029 keeps its not_applicable outcome, and its cited sentence is listed as not in the submission."""
        report = self.replayed_report()
        listed = {short(entry["ref"]): entry["applicability_evidence_not_found"]
                  for entry in report["rules"] if entry["applicability_evidence_not_found"]}
        self.assertEqual(sorted(listed), ["RULE-029"])
        self.assertEqual(listed["RULE-029"], ["architecture.md#There is no cache and no materialized copy of data."])
        self.assertEqual(outcomes(report)["RULE-029"], "not_applicable")

    def test_second_review_as_written_lists_nothing(self):
        """Neither review of the order desk as written lists an applicability evidence text."""
        for report in (self.first_report, self.second_report):
            with self.subTest(report=report["report_id"]):
                for entry in report["rules"]:
                    self.assertEqual(entry["applicability_evidence_not_found"], [], entry["ref"])


class WorkflowExampleTest(unittest.TestCase):
    """Check that the worked example of the update section agrees with the core catalog and the record rules."""

    @classmethod
    def setUpClass(cls):
        cls.section = example_section(WORKFLOW.read_text(encoding="utf-8"))
        cls.files = example_files(cls.section)
        cls.old_path = next(p for p, what in cls.files.items() if what.startswith("Unchanged") and "decisions/" in p)
        cls.new_path = next(p for p, what in cls.files.items() if what.startswith("New") and "decisions/" in p)
        cls.old_id = ADR_ID.search(Path(cls.old_path).name).group(0)
        cls.new_id = ADR_ID.search(Path(cls.new_path).name).group(0)
        cls.new_text = EXAMPLE_BLOCK.search(cls.section).group(1)

    def test_every_example_row_quotes_a_core_condition_and_its_answer_decides_the_column(self):
        """Each row names a core rule and one of its conditions word for word; true is Kept, false is Left out."""
        rows = example_rules(self.section)
        self.assertGreaterEqual(len(rows), 2)
        catalog = {rule["id"]: rule for rule in load_json(CORE_CATALOG)["rules"]}
        for identifier, condition, answer, new_request in rows:
            with self.subTest(rule=identifier):
                self.assertIn(condition, catalog[identifier]["applicability"]["conditions"])
                self.assertTrue(new_request.startswith({"true": "Kept", "false": "Left out"}[answer]))
        self.assertEqual({answer for _, _, answer, _ in rows}, {"true", "false"})

    def test_new_record_beside_the_unchanged_accepted_record_has_no_problem(self):
        """The example's new record, next to the unchanged accepted record, gives no problem and supersedes it."""
        old_text = f"# {self.old_id}: Partners sign in with client certificates\n\n" \
                   "- Status: Accepted on 2026-04-01 by the lead architect\n"
        before = {self.old_path: old_text.encode("utf-8")}
        after = {self.old_path: before[self.old_path], self.new_path: self.new_text.encode("utf-8")}
        self.assertEqual(decision_problems(before, after), [])
        record = _records(after)[self.new_id]
        self.assertTrue(_status(record).startswith("Proposed"))
        self.assertEqual(_supersedes(record), [self.old_id])

    def test_old_record_is_the_one_the_prose_calls_accepted_and_in_force(self):
        """The old record's ADR id appears in the example's prose, once where it says accepted and once in force."""
        sentences = re.split(r"(?<=\.) ", example_prose(self.section))
        for word in ("accepted", "in force"):
            with self.subTest(word=word):
                self.assertTrue(any(self.old_id in sentence and word in sentence for sentence in sentences))


class LeftOutAnswerTest(LifecycleTest):
    """Check that a left-out answer makes its rule unknown, and that a kept answer keeps its rule in force."""

    @staticmethod
    def _with_result(documents, identifier, result):
        """Return a copy of the documents in which one rule of the second assessment has the given result."""
        changed = copy.deepcopy(documents)
        entry = next(e for e in changed["assessment"]["rules"] if short(e["ref"]) == identifier)
        entry["result"] = result
        return stamp(changed)

    @staticmethod
    def _without_answer(documents, identifier):
        """Return a copy of the documents in which the request gives no answer for one rule."""
        changed = copy.deepcopy(documents)
        changed["request"]["determinations"] = [a for a in changed["request"]["determinations"]
                                                if short(a["ref"]) != identifier]
        return stamp(changed)

    def test_left_out_true_answer_hides_a_recorded_failure(self):
        """Without the answer of RULE-018 its recorded failure is unknown, and the gate no longer names it as failed."""
        failing = self._with_result(self.second, "RULE-018", "fail")
        _, with_answer = review(failing)
        self.assertEqual(outcomes(with_answer)["RULE-018"], "fail")
        self.assertIn("RULE-018", reasons(with_answer)["mandatory_failed"])
        _, left_out = review(self._without_answer(failing, "RULE-018"))
        self.assertEqual(outcomes(left_out)["RULE-018"], "unknown")
        self.assertEqual(entry_of(left_out, "RULE-018")["basis"], "applicability_undetermined")
        self.assertNotIn("RULE-018", reasons(left_out).get("mandatory_failed", []))

    def test_rule_without_answer_is_unknown_whatever_is_recorded(self):
        """RULE-029 without an answer is unknown with a recorded pass, fail or unknown, and its basis says why."""
        left_out = self._without_answer(self.second, "RULE-029")
        for result in ("pass", "fail", "unknown"):
            with self.subTest(result=result):
                _, report = review(self._with_result(left_out, "RULE-029", result))
                self.assertEqual(outcomes(report)["RULE-029"], "unknown")
                self.assertEqual(entry_of(report, "RULE-029")["basis"], "applicability_undetermined")

    def test_kept_true_answer_with_a_gone_citation_keeps_its_rule_in_force(self):
        """A true answer whose cited place is gone keeps RULE-018 applicable, with the same outcomes and no listing."""
        changed = copy.deepcopy(self.second)
        answer = next(a for a in changed["request"]["determinations"] if short(a["ref"]) == "RULE-018")
        answer["evidence"] = ["architecture.md#A place that the submission no longer has"]
        _, report = review(stamp(changed))
        self.assertEqual(outcomes(report), outcomes(self.second_report))
        self.assertEqual(entry_of(report, "RULE-018")["applicability"], "applicable")
        self.assertEqual(entry_of(report, "RULE-018")["applicability_evidence_not_found"], [])


class NoCopyTest(unittest.TestCase):
    """Check that no core catalog rule is copied into the skills, the framework or the review workflow."""

    def test_no_core_rule_statement_appears_word_for_word_in_a_document(self):
        """No core catalog rule statement appears in a Markdown file under skills/ or framework/, or in the workflow."""
        statements = [(rule["id"], _normalized(rule["statement"])) for rule in load_json(CORE_CATALOG)["rules"]]
        self.assertTrue(statements)
        paths = [path for source in RULE_SOURCES for path in sorted(source.rglob("*.md"))] + [COMMAND_DOCS[0]]
        self.assertGreater(len(paths), 1)
        for path in paths:
            text = _normalized(path.read_text(encoding="utf-8"))
            for identifier, statement in statements:
                with self.subTest(path=str(path.relative_to(ROOT)), rule=identifier):
                    self.assertNotIn(statement, text)


class DocumentedCommandsTest(unittest.TestCase):
    """Check that every review command in the documentation parses with the script's own arguments."""

    def test_every_documented_review_command_parses(self):
        """Each command of the sh blocks in the workflow and the catalog README is accepted by its parser."""
        commands = []
        for path in COMMAND_DOCS:
            commands += documented_commands(path.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(commands), MIN_COMMANDS, f"only {len(commands)} commands were found")
        for words in commands:
            with self.subTest(command=" ".join(words)):
                parse_command(words)

    def test_unknown_option_and_command_are_refused(self):
        """A bogus option or a bogus command is refused by the same check, so a documented typo would fail the test."""
        with self.assertRaises(AssertionError):
            parse_command(["python", "scripts/review_design.py", "baseline", "SUBMISSION", "--bogus"])
        with self.assertRaises(AssertionError):
            parse_command(["python", "scripts/review_design.py", "bake", "SUBMISSION"])


if __name__ == "__main__":
    unittest.main()
