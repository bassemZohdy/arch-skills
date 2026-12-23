"""Tests for the proposed architecture review catalog schema, example and validator."""
from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import review_catalog  # noqa: E402
from review_catalog import CatalogError, validate_catalog  # noqa: E402

SCHEMA_PATH = ROOT / "review-catalog" / "review-catalog.schema.json"
EXAMPLE_PATH = ROOT / "review-catalog" / "examples" / "illustrative.catalog.json"
SCRIPT_PATH = ROOT / "scripts" / "review_catalog.py"


def load_example():
    return json.loads(EXAMPLE_PATH.read_text(encoding="utf-8"))


class ExampleAndSchemaTests(unittest.TestCase):
    def test_example_validates(self):
        validate_catalog(load_example())

    def test_schema_is_valid_draft_2020_12(self):
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        self.assertEqual(schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
        Draft202012Validator.check_schema(schema)

    def test_example_is_marked_illustrative(self):
        data = load_example()
        self.assertEqual(data["status"], "illustrative")
        self.assertEqual(data["catalog_id"], "illustrative-architecture-review")
        self.assertEqual(data["catalog_version"], "0.1.0")

    def test_topology_and_interaction_are_separate_areas(self):
        areas = load_example()["decision_areas"]
        topology = next(a for a in areas if "topology" in a["title"].lower())
        interaction = next(a for a in areas if "interaction" in a["title"].lower())
        self.assertEqual(
            sorted(o["title"].lower() for o in topology["options"]),
            sorted(["monolith", "modular monolith", "service-oriented architecture", "microservices"]),
        )
        self.assertEqual(len(interaction["options"]), 3)

    def test_event_driven_is_not_a_competing_option(self):
        titles = " ".join(o["title"].lower() for a in load_example()["decision_areas"] for o in a["options"])
        self.assertNotIn("event", titles)

    def test_options_carry_only_neutral_keys(self):
        for area in load_example()["decision_areas"]:
            for option in area["options"]:
                self.assertEqual(set(option), {"id", "title", "description"})


class RejectionTests(unittest.TestCase):
    def setUp(self):
        self.base = load_example()

    def assertRejected(self, mutate, expected_fragment=None):
        data = copy.deepcopy(self.base)
        mutate(data)
        with self.assertRaises(CatalogError) as ctx:
            validate_catalog(data)
        if expected_fragment:
            self.assertIn(expected_fragment, str(ctx.exception))

    def test_duplicate_source_id_is_rejected(self):
        self.assertRejected(
            lambda d: d["sources"][1].update(id=d["sources"][0]["id"]), "duplicate id"
        )

    def test_duplicate_option_id_across_areas_is_rejected(self):
        self.assertRejected(
            lambda d: d["decision_areas"][1]["options"][0].update(id="OPT-001"), "duplicate id"
        )

    def test_dangling_criterion_id_is_rejected(self):
        self.assertRejected(lambda d: d["rules"][0].update(criterion_id="CRIT-999"), "CRIT-999")

    def test_dangling_source_ref_on_criterion_is_rejected(self):
        self.assertRejected(lambda d: d["criteria"][0]["source_refs"].append("REF-999"), "REF-999")

    def test_dangling_source_ref_on_rule_is_rejected(self):
        self.assertRejected(lambda d: d["rules"][0]["source_refs"].append("REF-999"), "REF-999")

    def test_wrong_id_prefix_is_rejected(self):
        self.assertRejected(lambda d: d["rules"][0].update(id="REF-900"))

    def test_dap_prefix_is_not_reused(self):
        self.assertRejected(lambda d: d["sources"][0].update(id="SRC-001"))

    def test_non_semver_catalog_version_is_rejected(self):
        self.assertRejected(lambda d: d.update(catalog_version="1.0"))

    def test_unknown_classification_is_rejected(self):
        self.assertRejected(lambda d: d["sources"][0].update(classification="hearsay"))

    def test_unknown_dimension_is_rejected(self):
        self.assertRejected(lambda d: d["criteria"][0].update(dimension="vibes"))

    def test_option_with_preferred_key_is_rejected(self):
        self.assertRejected(lambda d: d["decision_areas"][0]["options"][0].update(preferred=True))

    def test_option_with_score_or_default_key_is_rejected(self):
        self.assertRejected(lambda d: d["decision_areas"][0]["options"][0].update(score=1))
        self.assertRejected(lambda d: d["decision_areas"][0]["options"][0].update(default=True))

    def test_exclusive_area_with_one_option_is_rejected(self):
        def mutate(d):
            area = d["decision_areas"][2]
            area["exclusive"] = True
            area["options"] = area["options"][:1]

        self.assertRejected(mutate)

    def test_rule_with_empty_evidence_is_rejected(self):
        self.assertRejected(lambda d: d["rules"][0].update(evidence=[]))

    def test_unknown_top_level_key_is_rejected(self):
        self.assertRejected(lambda d: d.update(extra=1))

    def test_bad_status_is_rejected(self):
        self.assertRejected(lambda d: d.update(status="final"))

    def test_source_with_enforcement_key_is_rejected(self):
        self.assertRejected(lambda d: d["sources"][0].update(enforcement="mandatory"))


class DapBoundaryTests(unittest.TestCase):
    def test_dap_rubric_is_unchanged(self):
        rubric = json.loads((ROOT / "framework" / "criteria-catalog.json").read_text(encoding="utf-8"))
        self.assertEqual(rubric["rubric_version"], "1.0.0")

    def test_build_scripts_do_not_package_review_catalog(self):
        for name in ("build_packages.py", "build_plugin.py"):
            text = (ROOT / "scripts" / name).read_text(encoding="utf-8")
            self.assertNotIn("review-catalog", text, name)
            self.assertNotIn("review_catalog", text, name)


class CommandLineTests(unittest.TestCase):
    def run_cli(self, path):
        return subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "validate", str(path)],
            cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8",
        )

    def test_valid_example_exits_zero(self):
        result = self.run_cli(EXAMPLE_PATH)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_invalid_catalog_exits_one(self):
        data = load_example()
        data["status"] = "final"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            result = self.run_cli(path)
        self.assertEqual(result.returncode, 1)
        self.assertIn("status", result.stdout + result.stderr)

    def test_invalid_json_exits_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "broken.json"
            path.write_text("{not json", encoding="utf-8")
            result = self.run_cli(path)
        self.assertEqual(result.returncode, 1)

    def test_missing_file_exits_one(self):
        result = self.run_cli(ROOT / "review-catalog" / "does-not-exist.json")
        self.assertEqual(result.returncode, 1)


class ModuleTests(unittest.TestCase):
    def test_error_type_is_value_error(self):
        self.assertTrue(issubclass(CatalogError, ValueError))

    def test_schema_path_points_into_review_catalog_folder(self):
        self.assertEqual(review_catalog.SCHEMA_PATH, SCHEMA_PATH)


if __name__ == "__main__":
    unittest.main()
