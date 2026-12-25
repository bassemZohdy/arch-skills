"""Tests for the review consumer contract: the run record schema, the page's examples and the "Who did it" table.

run_operation() is a reference for consumers. It starts the real scripts as processes and builds the run record
from the exit code, the standard error and the output file, by the table "From a process to a status" of
docs/review-consumer-contract.md. Each record it builds is checked against review-catalog/evaluation-run.schema.json.
"""
from __future__ import annotations

import copy
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import review_design  # noqa: E402
import review_profile  # noqa: E402
from dap.persistence import content_hash  # noqa: E402
from jsonschema import Draft202012Validator  # noqa: E402
from review_catalog import CatalogError, load_json  # noqa: E402
from review_documents import RefusalError, render  # noqa: E402
from review_fixture import approve, load  # noqa: E402

CATALOG_DIR = ROOT / "review-catalog"
SCHEMA_PATH = CATALOG_DIR / "evaluation-run.schema.json"
CONTRACT_PATH = ROOT / "docs" / "review-consumer-contract.md"
SCHEMA = load_json(SCHEMA_PATH)
VALIDATOR = Draft202012Validator(SCHEMA)
STATUSES = ("requested", "completed", "refused", "unavailable")
KEYS_BY_STATUS = ("finished_at", "output", "gate", "problems", "reason")
JSON_BLOCK = re.compile(r"^```json\n(.*?)^```", re.S | re.M)
PROFILE_SCRIPT = SCRIPTS / "review_profile.py"
DESIGN_SCRIPT = SCRIPTS / "review_design.py"
SCRIPT_OF = {"resolve": PROFILE_SCRIPT, "worksheet": DESIGN_SCRIPT, "evaluate": DESIGN_SCRIPT}
OUTPUT_KIND = {"resolve": "snapshot", "worksheet": "assessment", "evaluate": "report"}
OK_CODES = {"resolve": {0}, "worksheet": {0}, "evaluate": {0, 3, 4}}
GATE_EXIT = {"pass": 0, "fail": 3, "needs_review": 4}
TOOL = {"id": "arch-skills", "version": "0.0.0-test"}
MONOLITH = "modular-monolith"
MICROSERVICES = "microservices"
SNAPSHOT_TABLE = "evaluation-snapshot.schema.json"
# The schema of each document that the table names.
DOCUMENT_SCHEMAS = {
    "Organization and scoped profile": "evaluation-profile.schema.json",
    "Organization profile": "evaluation-profile.schema.json",
    "Exceptions": "evaluation-exceptions.schema.json",
    "Request": "evaluation-request.schema.json",
    "Assessment": "evaluation-assessment.schema.json",
    "Dispositions": "evaluation-dispositions.schema.json",
}
FILLED = {"finished_at": "2026-06-03T10:05:02Z", "gate": "pass", "problems": ["x"], "reason": "x"}


def now():
    """Return the current UTC time as an RFC 3339 timestamp with seconds."""
    return datetime.now(timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def check(record):
    """Return the record when it satisfies the run schema, else raise AssertionError with every problem."""
    errors = sorted(error.message for error in VALIDATOR.iter_errors(record))
    if errors:
        raise AssertionError("; ".join(errors))
    return record


def input_record(role, identifier, digest):
    """Return one input of a run record: its role, its id and its content hash."""
    return {"role": role, "id": identifier, "content_hash": digest}


def run_operation(operation, args, output, inputs, *, script=None, interpreter=(sys.executable,), timeout=60,
                  before_verify=None):
    """Run one operation as a process and return its run record.

    This is a reference for consumers. The application writes the record as requested before the call and replaces
    it once with the outcome, by the table "From a process to a status". Both records are checked against the schema.

    Args:
        operation: "resolve", "worksheet" or "evaluate". It is also the sub-command of the tool.
        args: The command-line arguments, without the sub-command and --output.
        output: The new file that the tool writes.
        inputs: The input records of the call, as input_record() builds them.
        script: The tool to start. Defaults to the tool of the operation.
        interpreter: The Python command, with any flags.
        timeout: The time limit in seconds.
        before_verify: Optional callable(path) that runs after the process and before the output is verified.

    Returns:
        The run record as a dict.
    """
    requested_at = now()
    check(_record(operation, inputs, requested_at, "requested"))
    command = [*interpreter, str(script or SCRIPT_OF[operation]), operation, *args, "--output", str(output)]
    # The tools print UTF-8 text on standard error, and the console encoding of Windows must not change it.
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    try:
        done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        status, fields = "unavailable", {"reason": f"No answer within {timeout:g} seconds"}
    except OSError as exc:
        status, fields = "unavailable", {"reason": f"The program could not be started: {exc.strerror}"}
    else:
        status, fields = _outcome(operation, done, Path(output), before_verify)
    return check(_record(operation, inputs, requested_at, status, **fields))


def _record(operation, inputs, requested_at, status, **fields):
    """Return a run record with every key present; the fields replace the empty defaults."""
    record = {
        "schema_version": "1.0.0", "run_id": f"run-test-{operation}", "operation": operation, "status": status,
        "tool": TOOL, "requested_at": requested_at, "finished_at": None if status == "requested" else now(),
        "inputs": inputs, "output": None, "gate": None, "problems": [], "reason": None,
    }
    record.update(fields)
    return record


def _outcome(operation, done, output, before_verify):
    """Return (status, fields) for a finished process. The first line of the table that matches decides."""
    if done.returncode == 1 and done.stderr.startswith(("REFUSED:", "ERROR:")):
        problems = _problems(done.stderr)
        if problems:
            return "refused", {"problems": problems}
    if done.returncode not in OK_CODES[operation]:
        return "unavailable", {"reason": f"Exit code {done.returncode} is not an answer"}
    if before_verify:
        before_verify(output)
    return _verified(operation, done.returncode, output)


def _problems(stderr):
    """Return the problems of a refusal: the text after ERROR:, or the lines after REFUSED: that start with "- "."""
    lines = stderr.splitlines()
    if lines[0].startswith("ERROR:"):
        return [lines[0][len("ERROR:"):].strip()]
    return [line[2:] for line in lines if line.startswith("- ")]


def _verified(operation, code, output):
    """Verify the output file and take the gate from the verified report. Returns (status, fields)."""
    try:
        document = load_json(output)
        if operation == "resolve":
            return _completed("snapshot", review_profile.verify(document))
        if operation == "worksheet":
            return _completed("assessment", content_hash(document))
        report_id = review_design.verify(document)
    except (RefusalError, CatalogError):
        return "unavailable", {"reason": "The output file does not verify"}
    gate = document["gate"]["result"]
    if GATE_EXIT[gate] != code:
        return "unavailable", {"reason": f"Exit code {code} does not match the gate {gate}"}
    return "completed", {"output": {"kind": "report", "id": report_id}, "gate": gate}


def _completed(kind, identifier):
    """Return the outcome of a run whose output verifies."""
    return "completed", {"output": {"kind": kind, "id": identifier}}


def write_fixture(folder, documents):
    """Write the documents and the submission of a fixture below folder and return the paths by name."""
    folder.mkdir(parents=True, exist_ok=True)
    paths = {}
    for name in ("organization", "scoped", "request", "exceptions", "assessment", "dispositions"):
        paths[name] = folder / f"{name}.json"
        paths[name].write_bytes(render(documents[name]))
    paths["catalog"] = folder / "core.catalog.json"
    paths["catalog"].write_bytes(render(documents["catalogs"][0]))
    for relative, data in documents["files"].items():
        target = folder / "submission" / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return paths


def resolve_args(paths):
    """Return the command-line arguments of resolve for the paths that write_fixture returned."""
    return ["--organization", str(paths["organization"]), "--request", str(paths["request"]),
            "--catalog", str(paths["catalog"]), "--scoped", str(paths["scoped"]),
            "--exceptions", str(paths["exceptions"])]


def resolve_inputs(documents):
    """Return the input records of a resolve call."""
    return [
        input_record("organization_profile", documents["organization"]["profile_id"],
                     content_hash(documents["organization"])),
        input_record("scoped_profile", documents["scoped"]["profile_id"], content_hash(documents["scoped"])),
        input_record("request", documents["request"]["request_id"], content_hash(documents["request"])),
        input_record("catalog", documents["catalogs"][0]["catalog_id"], content_hash(documents["catalogs"][0])),
        input_record("exceptions", documents["exceptions"]["exceptions_id"], content_hash(documents["exceptions"])),
    ]


def snapshot_input(snapshot):
    """Return the input record of a snapshot."""
    return input_record("snapshot", snapshot["snapshot_id"], content_hash(snapshot))


def evaluate_inputs(documents, snapshot):
    """Return the input records of an evaluate call. The submission is named by its id and its baseline hash."""
    request_submission = documents["request"]["submission"]
    return [
        snapshot_input(snapshot),
        input_record("submission", request_submission["submission_id"], request_submission["baseline_hash"]),
        input_record("assessment", documents["assessment"]["assessment_id"], content_hash(documents["assessment"])),
        input_record("dispositions", documents["dispositions"]["dispositions_id"],
                     content_hash(documents["dispositions"])),
    ]


def page_examples():
    """Return the fenced json blocks of the contract page, parsed."""
    return [json.loads(block) for block in JSON_BLOCK.findall(CONTRACT_PATH.read_text(encoding="utf-8"))]


def who_did_it_rows():
    """Return (document name, [dotted field paths]) for each row of the "Who did it" table of the page."""
    text = CONTRACT_PATH.read_text(encoding="utf-8")
    section = text.split("## Who did it", 1)[1].split("\n## ", 1)[0]
    rows = []
    for line in section.splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) == 3 and "`" in cells[0]:
            rows.append((cells[1], re.findall(r"`([^`]+)`", cells[0])))
    return rows


def resolve_node(schema, node):
    """Follow $ref pointers within the schema until the node is no longer a reference."""
    while isinstance(node, dict) and "$ref" in node:
        assert node["$ref"].startswith("#/"), node["$ref"]
        target = schema
        for part in node["$ref"][2:].split("/"):
            target = target[part]
        node = target
    return node


def has_field(schema, path):
    """Return True when the dotted path names a property of the schema. A "[]" suffix steps into the items."""
    node = schema
    for part in path.split("."):
        is_list = part.endswith("[]")
        name = part[:-2] if is_list else part
        node = resolve_node(schema, node).get("properties", {}).get(name)
        if node is None:
            return False
        if is_list:
            node = resolve_node(schema, node).get("items")
            if node is None:
                return False
    return True


def property_names(node):
    """Return every property name that a schema declares, at any depth."""
    names = set()
    if isinstance(node, dict):
        if isinstance(node.get("properties"), dict):
            names.update(node["properties"])
        for value in node.values():
            names |= property_names(value)
    elif isinstance(node, list):
        for value in node:
            names |= property_names(value)
    return names


def example(status):
    """Return a deep copy of the page's example for one status."""
    return copy.deepcopy(EXAMPLES[status])


def flipped(record, key):
    """Return a value that breaks the status rule for one key: a set value becomes empty, an empty one a filled one."""
    if record[key] in (None, []):
        if key == "output":
            return {"kind": OUTPUT_KIND[record["operation"]], "id": "9" * 64}
        return copy.deepcopy(FILLED[key])
    return [] if key == "problems" else None


EXAMPLES = {block["status"]: block for block in page_examples()}


class SchemaShapeTests(unittest.TestCase):
    """The run schema is a valid draft 2020-12 schema without unused definitions."""

    def test_schema_is_valid_draft_2020_12(self):
        Draft202012Validator.check_schema(SCHEMA)

    def test_every_definition_is_referenced(self):
        text = SCHEMA_PATH.read_text(encoding="utf-8")
        referenced = set(re.findall(r'"#/\$defs/([A-Za-z0-9_]+)', text))
        self.assertEqual(sorted(name for name in SCHEMA["$defs"] if name not in referenced), [])


class PageExampleTests(unittest.TestCase):
    """The examples of the contract page are valid run records, one for each status."""

    def test_page_has_one_example_per_status(self):
        blocks = page_examples()
        self.assertEqual(sorted(block["status"] for block in blocks), sorted(STATUSES))

    def test_every_json_block_validates(self):
        for block in page_examples():
            with self.subTest(status=block["status"]):
                check(block)


class RefusedRecordTests(unittest.TestCase):
    """The schema refuses records that break a rule of the run record."""

    def assert_refused(self, record):
        self.assertFalse(VALIDATOR.is_valid(record))

    def test_each_key_must_match_its_status(self):
        """Each of the five keys is empty or set as its status says; flipping any one of the 20 breaks the schema."""
        for status in STATUSES:
            for key in KEYS_BY_STATUS:
                with self.subTest(status=status, key=key):
                    record = example(status)
                    record[key] = flipped(record, key)
                    self.assert_refused(record)

    def test_gate_on_a_run_that_is_not_a_completed_evaluation(self):
        worksheet = example("completed")
        worksheet["operation"] = "worksheet"
        worksheet["inputs"] = worksheet["inputs"][:1]
        worksheet["output"] = {"kind": "assessment", "id": "9" * 64}
        worksheet["gate"] = "pass"
        self.assert_refused(worksheet)
        worksheet["gate"] = None
        check(worksheet)

    def test_role_that_does_not_belong_to_the_operation(self):
        worksheet = example("unavailable")
        worksheet["inputs"].append(input_record("submission", "submission", "a" * 64))
        self.assert_refused(worksheet)
        resolved = example("refused")
        resolved["inputs"].append(input_record("submission", "submission", "a" * 64))
        self.assert_refused(resolved)

    def test_two_snapshots(self):
        evaluated = example("completed")
        evaluated["inputs"].append(snapshot_input({"snapshot_id": "b" * 64}))
        self.assert_refused(evaluated)

    def test_evaluation_without_assessment(self):
        evaluated = example("requested")
        evaluated["inputs"] = [item for item in evaluated["inputs"] if item["role"] != "assessment"]
        self.assert_refused(evaluated)

    def test_output_kind_must_follow_the_operation(self):
        evaluated = example("completed")
        evaluated["output"]["kind"] = "snapshot"
        self.assert_refused(evaluated)

    def test_unknown_keys_are_refused(self):
        for label, mutate in (
            ("top level", lambda record: record.update(token="x")),
            ("tool", lambda record: record["tool"].update(password="x")),
            ("input", lambda record: record["inputs"][0].update(token="x")),
        ):
            with self.subTest(label=label):
                record = example("completed")
                mutate(record)
                self.assert_refused(record)


class WhoDidItTests(unittest.TestCase):
    """The "Who did it" table names fields that exist, and it lists every identity field of the schemas."""

    def test_every_named_field_exists_in_the_document_it_names(self):
        rows = who_did_it_rows()
        self.assertGreaterEqual(sum(len(fields) for _, fields in rows), 9)
        for document, fields in rows:
            schema = load_json(CATALOG_DIR / DOCUMENT_SCHEMAS[document])
            for field in fields:
                with self.subTest(document=document, field=field):
                    self.assertTrue(has_field(schema, field))

    def test_every_by_property_is_listed_for_its_own_document(self):
        """A document's identity fields are checked against the rows that name that document's schema."""
        listed_by_file = {}
        for document, fields in who_did_it_rows():
            file_name = DOCUMENT_SCHEMAS[document]
            listed_by_file.setdefault(file_name, set()).update(path.rsplit(".", 1)[-1] for path in fields)
        for file_name, listed in sorted(listed_by_file.items()):
            for name in sorted(property_names(load_json(CATALOG_DIR / file_name))):
                if name.endswith("_by"):
                    with self.subTest(schema=file_name, name=name):
                        self.assertIn(name, listed)

    def test_every_by_property_of_the_snapshot_and_report_is_listed_somewhere(self):
        """The snapshot and the report copy identity fields of the documents, so the table lists the names only."""
        listed = {path.rsplit(".", 1)[-1] for _, fields in who_did_it_rows() for path in fields}
        for file_name in (SNAPSHOT_TABLE, "evaluation-report.schema.json"):
            for name in sorted(property_names(load_json(CATALOG_DIR / file_name))):
                if not name.endswith("_by") or (file_name == SNAPSHOT_TABLE and name == "selected_by"):
                    continue
                with self.subTest(schema=file_name, name=name):
                    self.assertIn(name, listed)


class RunRecordTests(unittest.TestCase):
    """The reference helper builds records from real runs, and every record is valid."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)

    def resolve(self, documents, folder=None, **options):
        """Run resolve as a process. Returns (record, snapshot path, input paths)."""
        folder = folder or self.folder
        paths = write_fixture(folder, documents)
        output = folder / "snapshot.json"
        record = run_operation("resolve", resolve_args(paths), output, resolve_inputs(documents), **options)
        return record, output, paths

    def prepared(self, documents, folder):
        """Write the fixture and its snapshot, resolved in this process, to folder. Returns (snapshot path, paths).

        Only the call under test runs as a process in the tests that use this, to keep the test file fast.
        """
        paths = write_fixture(folder, documents)
        snapshot = review_profile.resolve(documents["organization"], documents["request"], documents["catalogs"],
                                          scoped=documents["scoped"], exceptions=documents["exceptions"])
        snapshot_path = folder / "snapshot.json"
        snapshot_path.write_bytes(render(snapshot))
        return snapshot_path, paths

    def evaluate(self, documents, folder=None, **options):
        """Evaluate the documents against their snapshot and return the record of the evaluation."""
        folder = folder or self.folder
        snapshot_path, paths = self.prepared(documents, folder)
        args = ["--snapshot", str(snapshot_path), "--submission", str(folder / "submission"),
                "--assessment", str(paths["assessment"]), "--dispositions", str(paths["dispositions"])]
        return run_operation("evaluate", args, folder / "report.json",
                             evaluate_inputs(documents, load_json(snapshot_path)), **options)

    def test_resolve_completed(self):
        documents = load(MONOLITH)
        record, output, _ = self.resolve(documents)
        self.assertEqual(record["status"], "completed")
        self.assertEqual(record["output"], {"kind": "snapshot", "id": load_json(output)["snapshot_id"]})
        self.assertIsNone(record["gate"])

    def test_worksheet_completed(self):
        snapshot_path, _ = self.prepared(load(MONOLITH), self.folder)
        worksheet = self.folder / "worksheet.json"
        record = run_operation("worksheet", ["--snapshot", str(snapshot_path)], worksheet,
                               [snapshot_input(load_json(snapshot_path))])
        self.assertEqual(record["status"], "completed")
        self.assertEqual(record["output"], {"kind": "assessment", "id": content_hash(load_json(worksheet))})

    def test_evaluate_gate_pass_with_the_approved_monolith(self):
        record = self.evaluate(approve(load(MONOLITH)), self.folder / "pass")
        self.assertEqual((record["status"], record["gate"]), ("completed", "pass"))
        self.assertEqual(record["output"]["kind"], "report")

    def test_evaluate_gate_fail_with_the_approved_microservices(self):
        record = self.evaluate(approve(load(MICROSERVICES)), self.folder / "fail")
        self.assertEqual((record["status"], record["gate"]), ("completed", "fail"))

    def test_evaluate_gate_needs_review_with_the_monolith_as_written(self):
        record = self.evaluate(load(MONOLITH), self.folder / "review")
        self.assertEqual((record["status"], record["gate"]), ("completed", "needs_review"))

    def test_scope_that_weakens_a_mandatory_rule_is_refused_with_the_same_problems(self):
        documents = load(MONOLITH)
        documents["scoped"]["rules"].append({"ref": "core-architecture-knowledge/RULE-022",
                                             "enforcement": "advisory", "human_review": False,
                                             "severity": "low", "rationale": "Test weakening"})
        with self.assertRaises(review_profile.ResolutionError) as caught:
            review_profile.resolve(documents["organization"], documents["request"], documents["catalogs"],
                                   scoped=documents["scoped"], exceptions=documents["exceptions"])
        record, _, _ = self.resolve(documents)
        self.assertEqual(record["status"], "refused")
        self.assertIsNone(record["output"])
        self.assertEqual(record["problems"], caught.exception.problems)
        self.assertIn("RULE-022 cannot be made advisory", record["problems"][0])

    def test_unreadable_input_is_refused_with_its_error_text(self):
        """The error text names the bad file, which has a non-ASCII name, and carries no ERROR: prefix."""
        documents = load(MONOLITH)
        paths = write_fixture(self.folder, documents)
        bad_name = self.folder / "organização-ü.json"
        bad_name.write_bytes(b"{ not json")
        args = resolve_args(paths)
        args[args.index("--organization") + 1] = str(bad_name)
        record = run_operation("resolve", args, self.folder / "snapshot.json", resolve_inputs(documents))
        self.assertEqual(record["status"], "refused")
        self.assertEqual(len(record["problems"]), 1)
        self.assertFalse(record["problems"][0].startswith("ERROR:"))
        self.assertIn("organização-ü.json", record["problems"][0])

    def test_missing_dependency_is_unavailable(self):
        record, _, _ = self.resolve(load(MONOLITH), interpreter=(sys.executable, "-S"))
        self.assertEqual(record["status"], "unavailable")
        self.assertIsNotNone(record["reason"])

    def test_program_that_cannot_be_started_is_unavailable(self):
        record, _, _ = self.resolve(load(MONOLITH), interpreter=("no-such-program-for-the-contract-test",))
        self.assertEqual(record["status"], "unavailable")
        self.assertTrue(record["reason"].startswith("The program could not be started"))

    def test_wrong_call_is_unavailable(self):
        snapshot_input_only = [input_record("snapshot", "payments review 001", "1" * 64)]
        record = run_operation("worksheet", [], self.folder / "worksheet.json", snapshot_input_only)
        self.assertEqual((record["status"], record["reason"]), ("unavailable", "Exit code 2 is not an answer"))

    def test_time_limit_is_unavailable(self):
        record, _, _ = self.resolve(load(MONOLITH), timeout=0.001)
        self.assertEqual((record["status"], record["reason"]), ("unavailable", "No answer within 0.001 seconds"))

    def test_output_changed_after_the_run_is_unavailable(self):
        def tamper(path):
            report = load_json(path)
            report["scope_id"] = "changed-after-the-run"
            path.write_bytes(render(report))

        record = self.evaluate(approve(load(MONOLITH)), self.folder / "tamper", before_verify=tamper)
        self.assertEqual((record["status"], record["gate"]), ("unavailable", None))

    def test_exit_code_that_does_not_match_the_gate_is_unavailable(self):
        standin = self.folder / "standin_exit.py"
        standin.write_text(
            "import sys\n"
            f"sys.path.insert(0, {str(SCRIPTS)!r})\n"
            "import review_design\n"
            "code = review_design.main(sys.argv[1:])\n"
            "sys.exit(4 if code == 0 else code)\n",
            encoding="utf-8",
        )
        record = self.evaluate(approve(load(MONOLITH)), self.folder / "standin", script=standin)
        self.assertEqual((record["status"], record["gate"]), ("unavailable", None))
        self.assertIn("does not match the gate pass", record["reason"])


if __name__ == "__main__":
    unittest.main()
