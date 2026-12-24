"""Tests for the proposed architecture review catalog schema, example and validator."""
from __future__ import annotations

import copy
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import review_catalog  # noqa: E402
import source_audit  # noqa: E402
from review_catalog import CatalogError, coverage, coverage_line, schema_problems, validate_catalog, validate_file  # noqa: E402
from review_catalog import automation_coverage, check_problems, checks_schema_problems, load_checks_schema  # noqa: E402

SCHEMA_PATH = ROOT / "review-catalog" / "review-catalog.schema.json"
CHECKS_SCHEMA_PATH = ROOT / "review-catalog" / "rule-checks.schema.json"
CHECKS_PATH = ROOT / "review-catalog" / "checks" / "core.checks.json"
FIXTURE_CHECKS_GLOB = "review-fixtures/*/submission/checks/*.json"
EXAMPLE_PATH = ROOT / "review-catalog" / "examples" / "illustrative.catalog.json"
SCRIPT_PATH = ROOT / "scripts" / "review_catalog.py"
CATALOG_PATHS = sorted((ROOT / "review-catalog").glob("**/*.catalog.json"))
TAXONOMY_PATH = ROOT / "review-catalog" / "taxonomy.md"
CORE_CATALOG_PATH = ROOT / "review-catalog" / "catalogs" / "core.catalog.json"
START_MARKER = "<!-- needs-scripts:start -->"
END_MARKER = "<!-- needs-scripts:end -->"
URN_PREFIX = "urn:arch-skills:"

ANTI_PATTERN_SOURCE = {
    "id": "REF-004",
    "title": "Example anti-pattern catalogue",
    "classification": "anti_pattern",
    "authority": "project",
    "scope": "Example scope: interaction anti-patterns",
    "version": "0.0.0-example",
    "provenance": {"locator": "urn:example:patterns:anti"},
}


def load_example():
    return json.loads(EXAMPLE_PATH.read_text(encoding="utf-8"))


def catalog_with_relationships(relationships):
    """Return a 1.1.0 illustrative catalog with an anti-pattern source and the given relationships."""
    data = load_example()
    data["schema_version"] = "1.1.0"
    data["sources"].append(copy.deepcopy(ANTI_PATTERN_SOURCE))
    data["relationships"] = copy.deepcopy(relationships)
    return data


def github_slug(heading):
    """Return the GitHub-style anchor for a Markdown heading's text."""
    kept = "".join(c for c in heading.lower() if c.isalnum() or c in " -")
    return kept.replace(" ", "-")


def heading_slugs(path):
    """Return the anchors of every Markdown heading in a file, skipping fenced code blocks."""
    slugs = set()
    in_fence = False
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        match = re.match(r"^#{1,6}\s+(.+?)\s*$", line)
        if not in_fence and match:
            slugs.add(github_slug(match.group(1)))
    return slugs


def repo_urn_problem(reference, root):
    """Check the text after the urn:arch-skills: prefix: a repo-relative path with an optional anchor."""
    path_text, hash_sign, anchor = reference.partition("#")
    if not path_text or path_text.startswith(("/", "\\")) or ":" in path_text or ".." in Path(path_text).parts:
        return f"URN path must be repo-relative without '..': {reference}"
    target = Path(root) / path_text
    if not target.is_file():
        return f"URN path is not a file in the repository: {path_text}"
    if hash_sign and not anchor:
        return f"URN has an empty anchor: {reference}"
    if anchor and anchor not in heading_slugs(target):
        return f"URN anchor #{anchor} matches no heading in {path_text}"
    return None


def locator_problem(locator, allowed_urls, root=ROOT):
    """Return why a source locator is not offline-verifiable provenance, or None when it is."""
    if locator.startswith("https://"):
        return None if locator in allowed_urls else f"https URL is not cited by any skill: {locator}"
    if locator.startswith(URN_PREFIX):
        return repo_urn_problem(locator[len(URN_PREFIX):], root)
    return f"locator must be an https:// URL cited by a skill or a {URN_PREFIX} URN: {locator}"


def cited_urls():
    return {item["url"] for item in source_audit.inventory()}


# Taxonomy sections (matched by their "## " heading) and the schema enum each documents.
TAXONOMY_SECTIONS = {
    "Source classifications": ("source", "classification"),
    "Source authorities": ("source", "authority"),
    "Review dimensions": ("criterion", "dimension"),
    "Pattern and anti-pattern relationships": ("relationship", "type"),
}


def schema_enum(definition, prop):
    """Return an enum read from the schema, not a second hard-coded list."""
    return review_catalog.load_schema()["$defs"][definition]["properties"][prop]["enum"]


def expected_taxonomy():
    """Return {section heading: schema values the section must document}."""
    return {heading: schema_enum(*path) for heading, path in TAXONOMY_SECTIONS.items()}


def taxonomy_tokens(text):
    """Return {section heading: backticked tokens in the first column of its table rows}."""
    tokens = {}
    heading = None
    for line in text.splitlines():
        if line.startswith("## "):
            heading = line[3:].strip()
            tokens.setdefault(heading, [])
        elif heading is not None and line.lstrip().startswith("|"):
            first = line.strip().strip("|").split("|")[0].strip()
            match = re.fullmatch(r"`([^`]+)`", first)
            if match:
                tokens[heading].append(match.group(1))
    return tokens


def taxonomy_drift(text):
    """Return (missing, stale) as 'section: value' strings for the four documented enums."""
    tokens = taxonomy_tokens(text)
    missing, stale = [], []
    for heading, values in expected_taxonomy().items():
        found = tokens.get(heading, [])
        missing += [f"{heading}: {value}" for value in values if value not in found]
        stale += [f"{heading}: {token}" for token in found if token not in values]
    return missing, stale


def drop_row(text, token):
    """Return the taxonomy text without the table row whose first cell is the given token."""
    return "\n".join(line for line in text.splitlines() if not line.startswith(f"| `{token}` |")) + "\n"


def unused_source_ids(data):
    """Return the ids of sources that no criterion, rule or relationship references."""
    used = set()
    for owner in data["criteria"] + data["rules"]:
        used.update(owner["source_refs"])
    for rel in data.get("relationships", []):
        used.update((rel["from"], rel["to"]))
    return [source["id"] for source in data["sources"] if source["id"] not in used]


class ExampleAndSchemaTests(unittest.TestCase):
    def test_example_validates(self):
        validate_catalog(load_example())

    def test_example_stays_on_schema_1_0_0(self):
        self.assertEqual(load_example()["schema_version"], "1.0.0")

    def test_schema_is_valid_draft_2020_12(self):
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        self.assertEqual(schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
        Draft202012Validator.check_schema(schema)

    def test_schema_id_and_title_name_1_1_0(self):
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        self.assertEqual(schema["$id"], "urn:arch-skills:review-catalog:schema:1.1.0")
        self.assertIn("1.1.0", schema["title"])

    def test_schema_version_accepts_1_0_0_and_1_1_0(self):
        for version in ("1.0.0", "1.1.0"):
            data = load_example()
            data["schema_version"] = version
            self.assertEqual(schema_problems(data), [], version)

    def test_schema_version_rejects_other_versions(self):
        data = load_example()
        data["schema_version"] = "2.0.0"
        self.assertTrue(schema_problems(data))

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


class RelationshipSchemaTests(unittest.TestCase):
    def setUp(self):
        self.good = {"from": "REF-004", "type": "remedied_by", "to": "REF-003"}

    def test_1_1_0_catalog_with_relationships_validates(self):
        validate_catalog(catalog_with_relationships([self.good]))

    def test_relationships_are_optional_in_1_1_0(self):
        data = catalog_with_relationships([])
        del data["relationships"]
        validate_catalog(data)

    def test_relationships_are_rejected_under_1_0_0(self):
        data = load_example()
        data["relationships"] = [copy.deepcopy(self.good)]
        problems = schema_problems(data)
        self.assertTrue(problems)
        self.assertIn("relationships", " ".join(problems))

    def test_unknown_relationship_type_is_rejected(self):
        data = catalog_with_relationships([dict(self.good, type="depends_on")])
        self.assertTrue(schema_problems(data))

    def test_relationship_with_extra_key_is_rejected(self):
        data = catalog_with_relationships([dict(self.good, id="REL-001")])
        self.assertTrue(schema_problems(data))

    def test_relationship_missing_a_key_is_rejected(self):
        bad = {"from": "REF-004", "type": "remedied_by"}
        self.assertTrue(schema_problems(catalog_with_relationships([bad])))

    def test_relationship_with_criterion_endpoint_is_rejected(self):
        self.assertTrue(schema_problems(catalog_with_relationships([dict(self.good, to="CRIT-001")])))

    def test_relationship_with_source_prefix_is_rejected(self):
        self.assertTrue(schema_problems(catalog_with_relationships([{**self.good, "from": "SRC-004"}])))

    def test_decision_area_options_stay_neutral_in_1_1_0(self):
        data = catalog_with_relationships([self.good])
        data["decision_areas"][0]["options"][0]["preferred"] = True
        self.assertTrue(schema_problems(data))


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


class RelationshipIntegrityTests(unittest.TestCase):
    def assertInvalid(self, relationships, expected_fragment):
        with self.assertRaises(CatalogError) as ctx:
            validate_catalog(catalog_with_relationships(relationships))
        self.assertIn(expected_fragment, str(ctx.exception))

    def test_valid_remedied_by_and_related_to_pass(self):
        validate_catalog(catalog_with_relationships([
            {"from": "REF-004", "type": "remedied_by", "to": "REF-003"},
            {"from": "REF-004", "type": "related_to", "to": "REF-003"},
        ]))

    def test_related_to_between_two_patterns_passes(self):
        data = catalog_with_relationships([{"from": "REF-003", "type": "related_to", "to": "REF-004"}])
        validate_catalog(data)

    def test_unresolved_from_endpoint_is_reported(self):
        self.assertInvalid([{"from": "REF-999", "type": "remedied_by", "to": "REF-003"}], "REF-999")

    def test_unresolved_to_endpoint_is_reported(self):
        self.assertInvalid([{"from": "REF-004", "type": "related_to", "to": "REF-999"}], "REF-999")

    def test_remedied_by_from_must_be_anti_pattern(self):
        self.assertInvalid([{"from": "REF-003", "type": "remedied_by", "to": "REF-004"}], "remedied_by")

    def test_remedied_by_to_must_be_pattern(self):
        self.assertInvalid([{"from": "REF-004", "type": "remedied_by", "to": "REF-001"}], "remedied_by")

    def test_related_to_endpoint_must_be_pattern_or_anti_pattern(self):
        self.assertInvalid([{"from": "REF-001", "type": "related_to", "to": "REF-003"}], "REF-001")

    def test_self_relationship_is_rejected(self):
        self.assertInvalid([{"from": "REF-003", "type": "related_to", "to": "REF-003"}], "self")

    def test_duplicate_remedied_by_is_rejected(self):
        edge = {"from": "REF-004", "type": "remedied_by", "to": "REF-003"}
        self.assertInvalid([edge, dict(edge)], "duplicate relationship")

    def test_related_to_duplicate_is_order_insensitive(self):
        self.assertInvalid([
            {"from": "REF-003", "type": "related_to", "to": "REF-004"},
            {"from": "REF-004", "type": "related_to", "to": "REF-003"},
        ], "duplicate relationship")

    def test_same_pair_with_different_types_is_not_a_duplicate(self):
        validate_catalog(catalog_with_relationships([
            {"from": "REF-004", "type": "remedied_by", "to": "REF-003"},
            {"from": "REF-003", "type": "related_to", "to": "REF-004"},
        ]))

    def test_remedied_by_is_not_order_insensitive(self):
        validate_catalog(catalog_with_relationships([
            {"from": "REF-004", "type": "remedied_by", "to": "REF-003"},
        ]))
        data = catalog_with_relationships([
            {"from": "REF-004", "type": "remedied_by", "to": "REF-003"},
            {"from": "REF-003", "type": "remedied_by", "to": "REF-004"},
        ])
        with self.assertRaises(CatalogError) as ctx:
            validate_catalog(data)
        self.assertIn("remedied_by", str(ctx.exception))
        self.assertNotIn("duplicate", str(ctx.exception))


class PlaceholderLocatorTests(unittest.TestCase):
    def test_illustrative_catalog_may_use_urn_example(self):
        validate_catalog(load_example())

    def test_proposed_catalog_with_placeholder_locators_is_rejected(self):
        data = load_example()
        data["status"] = "proposed"
        with self.assertRaises(CatalogError) as ctx:
            validate_catalog(data)
        message = str(ctx.exception)
        for source_id in ("REF-001", "REF-002", "REF-003"):
            self.assertIn(source_id, message)
        self.assertIn("urn:example:", message)

    def test_approved_catalog_with_placeholder_locators_is_rejected(self):
        data = load_example()
        data["status"] = "approved"
        with self.assertRaises(CatalogError) as ctx:
            validate_catalog(data)
        self.assertIn("REF-001", str(ctx.exception))
        self.assertIn("urn:example:", str(ctx.exception))

    def test_proposed_catalog_with_real_locators_passes(self):
        data = load_example()
        data["status"] = "proposed"
        for source in data["sources"]:
            source["provenance"]["locator"] = URN_PREFIX + "README.md"
        validate_catalog(data)


class CoverageTests(unittest.TestCase):
    def test_schema_lists_fourteen_dimensions(self):
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        self.assertEqual(len(schema["$defs"]["criterion"]["properties"]["dimension"]["enum"]), 14)

    def test_example_coverage_lists_used_dimensions_in_schema_order(self):
        result = coverage(load_example())
        self.assertEqual(result["total"], 14)
        self.assertEqual(result["covered"], ["security_privacy", "data", "integration_interoperability"])
        self.assertEqual(len(result["uncovered"]), 11)
        self.assertNotIn("data", result["uncovered"])

    def test_full_coverage_reports_none_uncovered(self):
        data = load_example()
        dimensions = review_catalog.load_schema()["$defs"]["criterion"]["properties"]["dimension"]["enum"]
        data["criteria"] = [
            {"id": f"CRIT-{i + 1:03d}", "title": "t", "dimension": d, "description": "d", "source_refs": ["REF-003"]}
            for i, d in enumerate(dimensions)
        ]
        result = coverage(data)
        self.assertEqual(result["uncovered"], [])
        self.assertEqual(coverage_line(data), "dimensions covered: 14/14; not covered: none")

    def test_coverage_line_names_uncovered_dimensions(self):
        self.assertEqual(
            coverage_line(load_example()),
            "dimensions covered: 3/14; not covered: completeness, consistency, design_fitness, resilience, "
            "performance_scalability, maintainability_evolution, deployment_operability, "
            "technology_suitability, trade_offs, cost, risks",
        )

    def test_uncovered_dimensions_do_not_fail_validation(self):
        validate_catalog(load_example())


class CatalogCorpusTests(unittest.TestCase):
    """Invariants for every catalog in review-catalog/, found by glob so new files are covered."""

    def test_at_least_one_catalog_is_found(self):
        self.assertTrue(CATALOG_PATHS)

    def test_every_catalog_validates(self):
        for path in CATALOG_PATHS:
            with self.subTest(catalog=path.name):
                validate_file(path)

    def test_no_catalog_is_approved(self):
        for path in CATALOG_PATHS:
            with self.subTest(catalog=path.name):
                self.assertNotEqual(json.loads(path.read_text(encoding="utf-8"))["status"], "approved")

    def test_non_illustrative_catalogs_disclaim_completeness_and_normativity(self):
        for path in CATALOG_PATHS:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data["status"] == "illustrative":
                continue
            with self.subTest(catalog=path.name):
                description = data["description"].lower()
                self.assertIn("not exhaustive", description)
                self.assertIn("not normative", description)

    def test_non_illustrative_sources_have_offline_provenance(self):
        allowed = cited_urls()
        for path in CATALOG_PATHS:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data["status"] == "illustrative":
                continue
            with self.subTest(catalog=path.name):
                problems = [
                    f"{source['id']}: {problem}"
                    for source in data["sources"]
                    for problem in [locator_problem(source["provenance"]["locator"], allowed)]
                    if problem
                ]
                self.assertEqual(problems, [])


class CoreCatalogCoverageTests(unittest.TestCase):
    """Project decision: the curated core catalog must cover every schema dimension.

    This is a test about the core catalog only, not a validator rule: uncovered dimensions in other
    catalogs, and in the illustrative example, still do not fail validation.
    """

    def load_core(self):
        return json.loads(CORE_CATALOG_PATH.read_text(encoding="utf-8"))

    def test_every_dimension_is_used_by_a_core_criterion(self):
        data = self.load_core()
        used = {criterion["dimension"] for criterion in data["criteria"]}
        uncovered = [d for d in review_catalog.dimensions() if d not in used]
        self.assertEqual(
            uncovered, [], "core catalog has no criterion for dimensions: " + ", ".join(uncovered)
        )

    def test_every_dimension_is_backed_by_a_rule(self):
        data = self.load_core()
        ruled_criteria = {rule["criterion_id"] for rule in data["rules"]}
        ruled_dimensions = {
            criterion["dimension"] for criterion in data["criteria"] if criterion["id"] in ruled_criteria
        }
        unruled = [d for d in review_catalog.dimensions() if d not in ruled_dimensions]
        self.assertEqual(
            unruled, [], "core catalog has no rule for a criterion of dimensions: " + ", ".join(unruled)
        )


class ProvenanceHelperTests(unittest.TestCase):
    """Fixture-based checks proving the provenance rules fail on bad input, independent of the real files."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "doc.md").write_text(
            "# Title\n\n## Review Catalog (proposal)\n\n```\n## Not a heading\n```\n\n## Validate & check\n",
            encoding="utf-8",
        )
        self.allowed = {"https://example.org/cited"}

    def tearDown(self):
        self.tmp.cleanup()

    def problem(self, locator):
        return locator_problem(locator, self.allowed, root=self.root)

    def test_github_slug_matches_github_rules(self):
        self.assertEqual(github_slug("Review Catalog (proposal)"), "review-catalog-proposal")
        self.assertEqual(github_slug("Validate & check"), "validate--check")

    def test_heading_slugs_skip_fenced_code(self):
        slugs = heading_slugs(self.root / "doc.md")
        self.assertIn("review-catalog-proposal", slugs)
        self.assertIn("validate--check", slugs)
        self.assertNotIn("not-a-heading", slugs)

    def test_cited_https_url_passes(self):
        self.assertIsNone(self.problem("https://example.org/cited"))

    def test_uncited_https_url_fails(self):
        self.assertIsNotNone(self.problem("https://example.org/other"))

    def test_http_url_fails(self):
        self.assertIsNotNone(self.problem("http://example.org/cited"))

    def test_urn_example_placeholder_fails(self):
        self.assertIsNotNone(self.problem("urn:example:policy:encryption"))

    def test_other_scheme_fails(self):
        self.assertIsNotNone(self.problem("file:///etc/passwd"))

    def test_urn_with_existing_file_passes(self):
        self.assertIsNone(self.problem(URN_PREFIX + "doc.md"))

    def test_urn_with_existing_anchor_passes(self):
        self.assertIsNone(self.problem(URN_PREFIX + "doc.md#review-catalog-proposal"))

    def test_urn_with_missing_anchor_fails(self):
        self.assertIsNotNone(self.problem(URN_PREFIX + "doc.md#no-such-heading"))

    def test_urn_anchor_inside_code_fence_fails(self):
        self.assertIsNotNone(self.problem(URN_PREFIX + "doc.md#not-a-heading"))

    def test_urn_with_empty_anchor_fails(self):
        self.assertIsNotNone(self.problem(URN_PREFIX + "doc.md#"))

    def test_urn_with_missing_file_fails(self):
        self.assertIsNotNone(self.problem(URN_PREFIX + "missing.md"))

    def test_urn_with_parent_traversal_fails(self):
        self.assertIsNotNone(self.problem(URN_PREFIX + "../doc.md"))

    def test_urn_with_absolute_path_fails(self):
        self.assertIsNotNone(self.problem(URN_PREFIX + "/doc.md"))


class TaxonomySyncTests(unittest.TestCase):
    """review-catalog/taxonomy.md must list every schema value of the four enums it documents."""

    def read_taxonomy(self):
        return TAXONOMY_PATH.read_text(encoding="utf-8")

    def test_taxonomy_lists_every_schema_value(self):
        missing, _ = taxonomy_drift(self.read_taxonomy())
        self.assertEqual(missing, [], "taxonomy.md has no table row for schema values: " + ", ".join(missing))

    def test_taxonomy_has_no_stale_value_outside_schema(self):
        _, stale = taxonomy_drift(self.read_taxonomy())
        self.assertEqual(stale, [], "taxonomy.md lists values the schema does not have: " + ", ".join(stale))

    def test_removed_row_is_reported_as_missing(self):
        text = drop_row(self.read_taxonomy(), "waiver")
        self.assertEqual(taxonomy_drift(text)[0], ["Source classifications: waiver"])

    def test_value_outside_first_column_does_not_count(self):
        text = drop_row(self.read_taxonomy(), "waiver") + "\n| Waiver | `waiver` |\n"
        self.assertIn("Source classifications: waiver", taxonomy_drift(text)[0])

    def test_empty_taxonomy_reports_every_value(self):
        missing, stale = taxonomy_drift("")
        self.assertEqual(len(missing), sum(len(v) for v in expected_taxonomy().values()))
        self.assertEqual(stale, [])

    def test_added_row_with_unknown_value_is_reported_as_stale(self):
        text = self.read_taxonomy().replace(
            "| `waiver` |", "| `hearsay` | Not in the schema. |\n| `waiver` |", 1
        )
        self.assertEqual(taxonomy_drift(text)[1], ["Source classifications: hearsay"])


class OrphanSourceTests(unittest.TestCase):
    """Every source of a non-illustrative catalog must be used by a criterion, a rule or a relationship."""

    def test_non_illustrative_catalogs_have_no_orphan_sources(self):
        for path in CATALOG_PATHS:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data["status"] == "illustrative":
                continue
            with self.subTest(catalog=path.name):
                self.assertEqual(unused_source_ids(data), [], f"{path.name}: sources never referenced")

    def test_unreferenced_source_is_reported(self):
        data = load_example()
        data["status"] = "proposed"
        data["sources"].append(copy.deepcopy(ANTI_PATTERN_SOURCE))
        self.assertEqual(unused_source_ids(data), ["REF-004"])

    def test_relationship_endpoint_counts_as_use(self):
        data = catalog_with_relationships([{"from": "REF-004", "type": "remedied_by", "to": "REF-003"}])
        self.assertEqual(unused_source_ids(data), [])

    def test_source_used_only_by_criterion_or_rule_counts_as_use(self):
        data = load_example()
        self.assertEqual(unused_source_ids(data), [])


class ExecutorSchemaTests(unittest.TestCase):
    """The three contracts of the design-review executor are valid draft 2020-12 schemas at version 1.0.0."""

    def test_executor_schemas_are_valid_draft_2020_12(self):
        from jsonschema import Draft202012Validator
        for name in ("assessment", "dispositions", "report"):
            with self.subTest(schema=name):
                schema = json.loads((ROOT / "review-catalog" / f"evaluation-{name}.schema.json").read_text(encoding="utf-8"))
                Draft202012Validator.check_schema(schema)
                self.assertIn(f"urn:arch-skills:evaluation-{name}:schema:1.0.0", schema["$id"])
                self.assertIn("(proposal, not an approved standard)", schema["title"])
                self.assertIs(schema["additionalProperties"], False)


class DapBoundaryTests(unittest.TestCase):
    def test_dap_rubric_is_unchanged(self):
        rubric = json.loads((ROOT / "framework" / "criteria-catalog.json").read_text(encoding="utf-8"))
        self.assertEqual(rubric["rubric_version"], "1.0.0")

    def test_committed_script_free_edition_carries_no_review_tools(self):
        """The plugin directory's listing must not change, so its committed tree has no review tool and no pointer to one."""
        edition = ROOT / "directory"
        everything = list(edition.rglob("*"))
        files = [path for path in everything if path.is_file()]
        self.assertTrue(files)
        marker_lines = {START_MARKER, END_MARKER}
        for path in everything:
            self.assertNotEqual(path.name, "review-catalog", path)
            self.assertFalse(re.fullmatch(r"review_\w+\.py", path.name), path)
        for path in files:
            data = path.read_bytes()
            for needle in (b"review-catalog/", b"scripts/review_"):
                self.assertNotIn(needle, data, f"{path}: {needle!r}")
            if path.suffix in {".md", ".json", ".yaml", ".txt"}:
                lines = {line.strip() for line in data.decode("utf-8").splitlines()}
                self.assertFalse(lines & marker_lines, path)


class CommandLineTests(unittest.TestCase):
    def run_cli(self, path):
        return subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "validate", str(path)],
            cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8",
        )

    def test_valid_example_exits_zero(self):
        result = self.run_cli(EXAMPLE_PATH)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_valid_example_prints_verdict_then_coverage(self):
        result = self.run_cli(EXAMPLE_PATH)
        lines = result.stdout.splitlines()
        self.assertEqual(lines[0], f"VALID: illustrative-architecture-review 0.1.0 ({EXAMPLE_PATH})")
        self.assertEqual(
            lines[1],
            "dimensions covered: 3/14; not covered: completeness, consistency, design_fitness, resilience, "
            "performance_scalability, maintainability_evolution, deployment_operability, "
            "technology_suitability, trade_offs, cost, risks",
        )
        self.assertEqual(len(lines), 2)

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


class LoaderTests(unittest.TestCase):
    """load_json refuses inputs that a standard parser would silently accept or crash on."""

    def load_bytes(self, raw):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "input.json"
            path.write_bytes(raw)
            return review_catalog.load_json(path), path

    def assertRefused(self, raw, *fragments):
        with self.assertRaises(CatalogError) as context:
            self.load_bytes(raw)
        for fragment in fragments:
            self.assertIn(fragment, str(context.exception))

    def test_valid_document_loads(self):
        value, _ = self.load_bytes(b'{"a": [1, 2.5, true, null, {"b": "c"}]}\r\n')
        self.assertEqual(value, {"a": [1, 2.5, True, None, {"b": "c"}]})

    def test_repeated_top_level_key_is_named_with_its_file(self):
        self.assertRefused(b'{"status": "illustrative", "status": "approved"}', "'status'", "input.json")

    def test_repeated_nested_key_is_refused(self):
        self.assertRefused(b'{"outer": {"enforcement": "advisory", "enforcement": "mandatory"}}', "'enforcement'")

    def test_repeated_key_inside_array_item_is_refused(self):
        self.assertRefused(b'{"rules": [{"ref": "a", "ref": "b"}]}', "'ref'")

    def test_nan_is_refused(self):
        self.assertRefused(b'{"x": NaN}', "NaN")

    def test_infinity_is_refused(self):
        self.assertRefused(b'{"x": Infinity}', "Infinity")
        self.assertRefused(b'{"x": -Infinity}', "-Infinity")

    def test_non_utf8_bytes_are_refused(self):
        self.assertRefused(b'{"title": "caf\xe9"}', "UTF-8", "input.json")

    def test_deeply_nested_input_is_refused_not_a_traceback(self):
        self.assertRefused(b"[" * 100000 + b"]" * 100000, "input.json")

    def test_path_with_a_nul_byte_is_a_catalog_error(self):
        with self.assertRaises(CatalogError):
            review_catalog.load_json("bad\0name.json")

    def test_missing_file_is_a_catalog_error(self):
        with self.assertRaises(CatalogError):
            review_catalog.load_json(ROOT / "review-catalog" / "missing-file.json")


class ModuleTests(unittest.TestCase):
    def test_error_type_is_value_error(self):
        self.assertTrue(issubclass(CatalogError, ValueError))

    def test_schema_path_points_into_review_catalog_folder(self):
        self.assertEqual(review_catalog.SCHEMA_PATH, SCHEMA_PATH)


def load_core_catalog():
    return json.loads(CORE_CATALOG_PATH.read_text(encoding="utf-8"))


def load_core_checks():
    return json.loads(CHECKS_PATH.read_text(encoding="utf-8"))


def checks_with(change):
    """Return a deep copy of the core checks file after one change(checks) call."""
    checks = load_core_checks()
    change(checks)
    return checks


def refs_in(node):
    """Return every local $ref target name used anywhere in a schema node, as '#/$defs/<name>' strings."""
    found = set()
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "$ref" and isinstance(value, str):
                found.add(value)
            found |= refs_in(value)
    elif isinstance(node, list):
        for item in node:
            found |= refs_in(item)
    return found


class RuleChecksTests(unittest.TestCase):
    def setUp(self):
        self.catalog = load_core_catalog()

    def problems(self, checks):
        return check_problems(checks, self.catalog)

    def run_checks_cli(self, checks_path):
        return subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "validate-checks", str(checks_path),
             "--catalog", str(CORE_CATALOG_PATH)],
            cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8",
        )

    def write_checks(self, directory, checks):
        path = Path(directory) / "checks.json"
        path.write_text(json.dumps(checks), encoding="utf-8")
        return path

    def test_core_checks_validate_against_core_catalog(self):
        self.assertEqual(self.problems(load_core_checks()), [])

    def test_core_checks_command_exits_zero_with_three_kinds_of_line(self):
        result = self.run_checks_cli(CHECKS_PATH)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        lines = result.stdout.splitlines()
        self.assertEqual(len(lines), 3, result.stdout)
        self.assertEqual(lines[0], f"VALID: core-checks 0.1.0 ({CHECKS_PATH})")
        self.assertEqual(lines[1], "automatable rules with a check: 9/9; rules for a person: 33")
        self.assertEqual(
            lines[2],
            "left to a person: RULE-010: Reference to the published contract that fixes a different error format, "
            "where one applies",
        )

    def test_repeated_check_id_is_a_problem(self):
        checks = checks_with(lambda c: c["checks"].append(copy.deepcopy(c["checks"][1])))
        self.assertIn("duplicate check id CHK-002 appears 2 times", self.problems(checks))

    def test_rule_of_another_catalog_is_a_problem(self):
        checks = checks_with(lambda c: c["checks"][0].update(rule="other-catalog/RULE-002"))
        self.assertEqual(
            self.problems(checks),
            ["CHK-001: rule other-catalog/RULE-002 belongs to another catalog, not core-architecture-knowledge",
             "RULE-002 is automatable but has no check"],
        )

    def test_nonexistent_rule_is_a_problem(self):
        checks = checks_with(lambda c: c["checks"][0].update(rule="core-architecture-knowledge/RULE-999"))
        self.assertEqual(
            self.problems(checks),
            ["CHK-001: rule core-architecture-knowledge/RULE-999 does not exist in the catalog",
             "RULE-002 is automatable but has no check"],
        )

    def test_rule_that_needs_a_person_is_a_problem(self):
        checks = checks_with(lambda c: c["checks"][0].update(rule="core-architecture-knowledge/RULE-001"))
        problems = self.problems(checks)
        self.assertIn(
            "CHK-001: rule core-architecture-knowledge/RULE-001 is not automatable: it needs a person's judgment, "
            "a check cannot replace it",
            problems,
        )

    def test_changed_rule_wording_is_a_problem(self):
        checks = checks_with(lambda c: c["checks"][0].update(target_hash="0" * 64))
        self.assertEqual(
            self.problems(checks),
            ["CHK-001: target_hash does not match rule core-architecture-knowledge/RULE-002; "
             "the rule changed, reread this check"],
        )

    def test_covers_text_that_is_not_evidence_is_a_problem(self):
        checks = checks_with(lambda c: c["checks"][0].update(covers=["Not an evidence item of the rule"]))
        self.assertEqual(
            self.problems(checks),
            ["CHK-001: covers text 'Not an evidence item of the rule' is not an evidence item of rule RULE-002"],
        )

    def test_automatable_rule_without_check_is_a_problem(self):
        checks = checks_with(lambda c: c["checks"].pop(0))
        self.assertEqual(self.problems(checks), ["RULE-002 is automatable but has no check"])

    def test_schema_problems_come_first_and_alone(self):
        def break_everything(c):
            c["checks_version"] = "not-semver"
            c["checks"][0]["target_hash"] = "0" * 64
        problems = self.problems(checks_with(break_everything))
        self.assertEqual(len(problems), 1)
        self.assertTrue(problems[0].startswith("checks_version"), problems)

    def test_problem_lines_escape_text_from_the_file(self):
        def add_newline(c):
            c["checks"][0]["covers"] = ["x\nFAKE LINE"]
        with tempfile.TemporaryDirectory() as directory:
            path = self.write_checks(directory, checks_with(add_newline))
            result = self.run_checks_cli(path)
        self.assertEqual(result.returncode, 1)
        self.assertIn("covers text 'x\\nFAKE LINE' is not an evidence item", result.stderr)
        self.assertNotIn("\nFAKE LINE", result.stderr)

    def test_text_a_narrow_console_cannot_encode_exits_one_without_traceback(self):
        def add_arabic(c):
            c["checks"][0]["covers"] = ["\u0645\u0644\u0641 \u062a\u0642\u064a\u064a\u0645"]
        with tempfile.TemporaryDirectory() as directory:
            path = self.write_checks(directory, checks_with(add_arabic))
            env = dict(os.environ, PYTHONIOENCODING="cp1252")
            result = subprocess.run(
                [sys.executable, str(SCRIPT_PATH), "validate-checks", str(path), "--catalog", str(CORE_CATALOG_PATH)],
                cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", env=env,
            )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertIn("\\u0645", result.stderr)

    def test_changed_hash_fails_through_the_command_line_with_exit_one(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self.write_checks(directory, checks_with(lambda c: c["checks"][0].update(target_hash="0" * 64)))
            result = self.run_checks_cli(path)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr.splitlines()[0], f"INVALID: {path}")
        self.assertIn("CHK-001: target_hash does not match rule core-architecture-knowledge/RULE-002", result.stderr)

    def test_unreadable_checks_file_fails_through_the_command_line(self):
        with tempfile.TemporaryDirectory() as directory:
            result = self.run_checks_cli(Path(directory) / "missing.json")
        self.assertEqual(result.returncode, 1)
        self.assertIn("cannot read", result.stderr)

    def test_invalid_catalog_is_refused_before_the_checks(self):
        with tempfile.TemporaryDirectory() as directory:
            bad_catalog = Path(directory) / "catalog.json"
            bad_catalog.write_text("{}", encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(SCRIPT_PATH), "validate-checks", str(CHECKS_PATH), "--catalog", str(bad_catalog)],
                cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8",
            )
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr.splitlines()[0], f"INVALID: {bad_catalog}")

    def test_coverage_counts_and_lists_only_uncovered_evidence(self):
        coverage_summary = automation_coverage(load_core_checks(), self.catalog)
        self.assertEqual(coverage_summary["automatable"], 9)
        self.assertEqual(coverage_summary["with_check"], 9)
        self.assertEqual(coverage_summary["for_person"], 33)
        self.assertEqual([rule_id for rule_id, _ in coverage_summary["left"]], ["RULE-010"])


class RuleChecksSchemaTests(unittest.TestCase):
    def test_schema_refuses_fields_that_would_record_a_result_or_state(self):
        for field in ("result", "state", "status"):
            with self.subTest(field=field):
                checks = load_core_checks()
                checks["checks"][0][field] = "pass"
                problems = checks_schema_problems(checks)
                self.assertTrue(any(f"'{field}' was unexpected" in problem for problem in problems), problems)

    def test_schema_says_it_has_no_field_for_a_result(self):
        self.assertIn("no field for a result", load_checks_schema()["description"])

    def test_schema_refuses_a_repeated_covers_text_and_an_empty_covers_list(self):
        duplicated = checks_with(lambda c: c["checks"][0].update(covers=["Statement of the quality model and its edition"] * 2))
        self.assertTrue(checks_schema_problems(duplicated))
        empty = checks_with(lambda c: c["checks"][0].update(covers=[]))
        self.assertTrue(checks_schema_problems(empty))

    def test_schema_is_valid_draft_2020_12_with_identity_and_proposal_title(self):
        schema = json.loads(CHECKS_SCHEMA_PATH.read_text(encoding="utf-8"))
        self.assertEqual(schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
        self.assertEqual(schema["$id"], "urn:arch-skills:rule-checks:schema:1.0.0")
        self.assertIn("(proposal, not an approved standard)", schema["title"])
        Draft202012Validator.check_schema(schema)

    def test_schema_has_no_unused_defs(self):
        schema = json.loads(CHECKS_SCHEMA_PATH.read_text(encoding="utf-8"))
        used = refs_in(schema)
        for name in schema["$defs"]:
            with self.subTest(definition=name):
                self.assertIn(f"#/$defs/{name}", used)

    def test_core_checks_file_is_marked_proposed_not_approved(self):
        self.assertEqual(load_core_checks()["status"], "proposed")


class RuleChecksCoverageTests(unittest.TestCase):
    def test_every_kind_is_used_by_the_core_checks(self):
        kinds = load_checks_schema()["$defs"]["check"]["properties"]["kind"]["enum"]
        used = {check["kind"] for check in load_core_checks()["checks"]}
        self.assertEqual(used, set(kinds))

    def test_no_check_names_a_rule_that_needs_a_person(self):
        catalog = load_core_catalog()
        person_rules = {f"{catalog['catalog_id']}/{rule['id']}" for rule in catalog["rules"] if not rule["automatable"]}
        named = {check["rule"] for check in load_core_checks()["checks"]}
        self.assertEqual(named & person_rules, set())
        self.assertEqual(len(person_rules), 33)

    def test_fixture_check_outputs_name_a_core_check_with_the_same_rule(self):
        checks_by_id = {check["id"]: check for check in load_core_checks()["checks"]}
        fixtures = sorted((ROOT / "tests").glob(FIXTURE_CHECKS_GLOB))
        self.assertTrue(fixtures)
        for path in fixtures:
            with self.subTest(fixture=path.name):
                output = json.loads(path.read_text(encoding="utf-8"))
                self.assertIn(output["check_id"], checks_by_id)
                self.assertEqual(output["rule"], checks_by_id[output["check_id"]]["rule"])
                for field in ("result", "tool", "revision", "environment", "executed_at"):
                    self.assertIn(field, output)


if __name__ == "__main__":
    unittest.main()
