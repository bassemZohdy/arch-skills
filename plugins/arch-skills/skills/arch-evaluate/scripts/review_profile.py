"""Resolve an evaluation profile for one review into a frozen, verifiable snapshot.

Usage:
  python scripts/review_profile.py resolve --organization P --request R --catalog C [--catalog C2 ...]
      [--scoped S] [--exceptions E] --output O
  python scripts/review_profile.py verify SNAPSHOT
  python scripts/review_profile.py show SNAPSHOT
  python scripts/review_profile.py hash FILE
  python scripts/review_profile.py hash --approval FILE

Exit 0 on success, 1 on a refusal or an unreadable input, 2 on a usage error. A refusal writes no file.
The design is in the source repository: docs/evaluation-profile-resolver-design.md. Checks run in layers
(documents, pins and references, combination, determinations, exceptions); a layer reports every problem it
finds, and a failing layer stops the run before a later layer could read malformed input.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from collections import Counter
from functools import lru_cache
from pathlib import Path

from dap.persistence import canonical_json, content_hash
from review_catalog import CatalogError, integrity_problems, load_json, schema_problems
from review_documents import (
    RefusalError, content_id, document_problems, emit, exception_label, id_problems, output_is_free,
    parse_timestamp, render, report_refusal, text_or_json, write_new_file,
)

SNAPSHOT_VERSION = "1.1.0"
SEVERITIES = ("critical", "high", "medium", "low")
NOT_APPLICABLE = "not_applicable"
MANDATORY = "mandatory"
EXCLUDED = "excluded"
APPROVAL_EXCLUDED_KEYS = ("status", "approval")


class ResolutionError(RefusalError):
    """Raised when inputs are refused or a snapshot does not verify.

    Attributes:
        problems: Every problem found, in a deterministic order, as readable sentences.
    """


def _refuse(problems):
    """Raise ResolutionError when any problem has been found."""
    if problems:
        raise ResolutionError(problems)


def approval_hash(profile):
    """Return the hash an approval block must carry: the profile without its status and approval keys.

    Args:
        profile: A parsed profile object.

    Returns:
        The SHA-256 content hash, so a draft can be hashed, approved, then marked approved.
    """
    return content_hash({key: value for key, value in profile.items() if key not in APPROVAL_EXCLUDED_KEYS})


def _profile_problems(document, label, level):
    """Return schema, level, retirement and approval problems for one profile."""
    problems = document_problems("profile", document, label)
    if problems:
        return problems
    if document["level"] != level:
        return [f"{label}: level must be {level}"]
    if document["status"] == "retired":
        return [f"{label}: profile {document['profile_id']} is retired and cannot be used"]
    if document["status"] != "approved":
        return []
    problems = []
    if document["approval"]["content_hash"] != approval_hash(document):
        problems.append(f"{label}: approval content_hash does not match the profile content")
    if parse_timestamp(document["approval"]["approved_at"]) is None:
        problems.append(f"{label}: approval approved_at is not a real date-time with a timezone")
    return problems


def _exceptions_problems(document):
    """Return schema and timestamp problems for an exceptions document, including entries that would not apply."""
    problems = document_problems("exceptions", document, "exceptions")
    if problems:
        return problems
    for entry in document["exceptions"]:
        for field in ("approved_at", "expires_at"):
            if field in entry and parse_timestamp(entry[field]) is None:
                problems.append(f"exceptions: {entry['id']} {field} is not a real date-time with a timezone")
    return problems


def _request_problems(document):
    """Return schema and timestamp problems for a request."""
    problems = document_problems("request", document, "request")
    if problems or parse_timestamp(document["as_of"]) is not None:
        return problems
    return ["request: as_of is not a real date-time with a timezone"]


def _catalog_problems(document, label):
    """Return encoding, schema and reference-integrity problems for one catalog."""
    try:
        text = canonical_json(document).decode("utf-8")
    except (TypeError, ValueError, RecursionError) as exc:
        return [f"{label}: is not valid UTF-8 JSON text ({exc})"]
    return [f"{label}: {problem}" for problem in _catalog_findings(text)]


@lru_cache(maxsize=16)
def _catalog_findings(canonical):
    """Return a catalog's schema or integrity problems, given as canonical JSON text.

    The answer depends only on the content, so it is memoised: a combination grid that resolves the same
    catalog many times validates it once.
    """
    document = json.loads(canonical)
    return tuple(schema_problems(document) or integrity_problems(document))


def check_documents(organization, request, catalogs, scoped=None, exceptions=None):
    """Return the schema and self-consistency problems of every input document (layer 1).

    Args:
        organization: The parsed organization profile.
        request: The parsed request.
        catalogs: A list of parsed catalogs.
        scoped: The parsed scoped profile, or None.
        exceptions: The parsed exceptions document, or None.

    Returns:
        A list of problem sentences; empty when every document is well formed.
    """
    problems = _profile_problems(organization, "organization", "organization")
    if scoped is not None:
        problems += _profile_problems(scoped, "scoped", "scoped")
    if exceptions is not None:
        problems += _exceptions_problems(exceptions)
    problems += _request_problems(request)
    if not isinstance(catalogs, list):
        return problems + ["catalogs must be a list of catalog documents"]
    for index, catalog in enumerate(catalogs):
        problems += _catalog_problems(catalog, f"catalog {index}")
    return problems


def _scope_problems(organization, scoped, request):
    """Return problems where the scoped profile does not extend this organization or does not match the request."""
    if scoped is None:
        return []
    problems = []
    if scoped["extends"] != organization["profile_id"]:
        problems.append(f"scoped: extends {scoped['extends']} does not match organization profile "
                        f"{organization['profile_id']}")
    if scoped["scope_id"] != request["scope_id"]:
        problems.append(f"scoped: scope_id {scoped['scope_id']} does not match the request scope_id "
                        f"{request['scope_id']}")
    return problems


def pin_catalogs(organization, scoped, request, catalogs):
    """Check that the supplied catalogs are exactly the pinned ones, and that every reference resolves.

    Args:
        organization: The parsed organization profile, already schema-valid.
        scoped: The parsed scoped profile, or None.
        request: The parsed request, already schema-valid.
        catalogs: A list of schema-valid catalogs.

    Returns:
        A tuple (pinned, objects, problems): the pinned catalogs by id, every rule, area, criterion and
        source keyed by qualified ref such as core/RULE-012, and the problem sentences.
    """
    problems = _pin_count_problems(organization["catalogs"], catalogs)
    by_id = {catalog["catalog_id"]: catalog for catalog in catalogs}
    pinned_ids = {pin["catalog_id"] for pin in organization["catalogs"]}
    for pin in organization["catalogs"]:
        problems += _pin_match_problems(pin, by_id.get(pin["catalog_id"]))
    problems += [f"catalog {cid} is supplied but not pinned by the organization profile"
                 for cid in sorted(set(by_id) - pinned_ids)]
    pinned = {cid: catalog for cid, catalog in by_id.items() if cid in pinned_ids}
    objects = _catalog_objects(pinned)
    problems += _scope_problems(organization, scoped, request)
    problems += _reference_problems("organization", organization, objects)
    if scoped is not None:
        problems += _reference_problems("scoped", scoped, objects)
    return pinned, objects, problems


def _pin_count_problems(pins, catalogs):
    """Return problems for a catalog pinned twice or supplied twice."""
    problems = [f"catalog {cid} is pinned twice" for cid, count in sorted(Counter(p["catalog_id"] for p in pins).items())
                if count > 1]
    supplied = Counter(catalog["catalog_id"] for catalog in catalogs)
    problems += [f"catalog {cid} is supplied twice" for cid, count in sorted(supplied.items()) if count > 1]
    return problems


def _pin_match_problems(pin, catalog):
    """Return problems where a pinned catalog is missing, or its version or content hash differs."""
    cid = pin["catalog_id"]
    if catalog is None:
        return [f"catalog {cid} is pinned but not supplied"]
    problems = []
    if catalog["catalog_version"] != pin["catalog_version"]:
        problems.append(f"catalog {cid}: version {pin['catalog_version']} is pinned but "
                        f"{catalog['catalog_version']} was supplied")
    if content_hash(catalog) != pin["content_hash"]:
        problems.append(f"catalog {cid}: content_hash does not match the pinned hash")
    return problems


def _catalog_objects(pinned):
    """Return every rule, area, criterion and source of the pinned catalogs, keyed by qualified ref."""
    objects = {}
    for cid, catalog in pinned.items():
        for group in ("rules", "decision_areas", "criteria", "sources"):
            for item in catalog[group]:
                objects[f"{cid}/{item['id']}"] = item
    return objects


def _reference_problems(label, document, objects):
    """Return problems for duplicate selections and for references that do not resolve."""
    problems = []
    for field in ("rules", "decision_areas"):
        counts = Counter(entry["ref"] for entry in document[field])
        problems += [f"{label}: {ref} is selected twice" for ref, count in sorted(counts.items()) if count > 1]
        for ref in sorted(counts):
            if ref not in objects:
                problems.append(f"{label}: {ref} does not exist in a pinned catalog")
    return problems


def _by_ref(entries):
    """Return the entries keyed by their ref."""
    return {entry["ref"]: entry for entry in entries}


def _override(ref, field, organization_value, scoped_value, rationale):
    """Return one recorded change to an organization setting."""
    return {"ref": ref, "field": field, "organization": organization_value, "scoped": scoped_value,
            "rationale": rationale}


def _effective(ref, kind, enforcement, human_review, waivable, expected, selected_by, rationale, severity=None):
    """Return the effective setting of one selected rule or decision area."""
    entry = {"ref": ref, "kind": kind, "enforcement": enforcement, "human_review": human_review,
             "waivable": waivable, "selected_by": selected_by, "rationale": rationale, "severity": severity}
    if kind == "area":
        entry["expected"] = expected
    return entry


def _combine_entry(ref, kind, org, sc, problems):
    """Combine one organization entry with one scoped entry (either may be None); return (effective, overrides)."""
    if org is None:
        return _addition(ref, kind, sc, problems), []
    if sc is None:
        return _inherit(ref, kind, org), []
    if sc.get("enforcement") == EXCLUDED:
        return _exclude(ref, org, sc, problems)
    return _tighten(ref, kind, org, sc, problems)


def _addition(ref, kind, sc, problems):
    """Return the effective setting for a rule or area only the scoped profile selects."""
    if sc.get("enforcement") == EXCLUDED:
        problems.append(f"scoped: excludes {ref}, which the organization did not select")
        return None
    required = ["enforcement", "human_review"] + (["expected"] if kind == "area" else [])
    missing = [field for field in required if field not in sc]
    if missing:
        problems.append(f"scoped: adding {ref} needs {', '.join(missing)}")
        return None
    entry = _effective(ref, kind, sc["enforcement"], sc["human_review"], sc.get("waivable", False),
                       sc.get("expected"), "scoped", sc.get("rationale"), sc.get("severity"))
    entry["extra_conditions"] = [(text, "scoped") for text in sc.get("additional_conditions", [])]
    return entry


def _inherit(ref, kind, org):
    """Return the effective setting for an organization selection that the scope leaves alone."""
    entry = _effective(ref, kind, org["enforcement"], org["human_review"], org.get("waivable", False),
                       org.get("expected"), "organization", org.get("rationale"), org.get("severity"))
    entry["extra_conditions"] = [(text, "organization") for text in org.get("additional_conditions", [])]
    return entry


def _exclude(ref, org, sc, problems):
    """Return (None, override) for an exclusion, or refuse one that the organization made mandatory or unexplained."""
    if org["enforcement"] == MANDATORY:
        problems.append(f"scoped: excludes {ref}, which the organization makes mandatory")
        return None, []
    if not sc.get("rationale"):
        problems.append(f"scoped: excluding advisory {ref} needs a rationale")
        return None, []
    return None, [_override(ref, "enforcement", org["enforcement"], EXCLUDED, sc["rationale"])]


def _organization_values(org, kind):
    """Return the organization's settings with the defaults the design states (waivable is false when missing)."""
    values = {"enforcement": org["enforcement"], "human_review": org["human_review"],
              "waivable": bool(org.get("waivable", False))}
    if kind == "area":
        values["expected"] = org["expected"]
    values["severity"] = org.get("severity")
    return values


def _tighten(ref, kind, org, sc, problems):
    """Return the effective setting and overrides for a scoped entry that changes or restates an organization entry."""
    old = _organization_values(org, kind)
    new = {field: sc.get(field, value) for field, value in old.items()}
    old_conditions = list(org.get("additional_conditions", []))
    scoped_conditions = list(sc.get("additional_conditions", []))
    changed = [field for field in old if new[field] != old[field]]
    if scoped_conditions:
        changed.append("additional_conditions")
    if org["enforcement"] == MANDATORY:
        problems += _mandatory_violations(ref, old, new, scoped_conditions)
    elif changed and not sc.get("rationale"):
        problems.append(f"scoped: changing advisory {ref} needs a rationale ({', '.join(changed)})")
    overrides = [_field_override(ref, field, old, new, old_conditions, scoped_conditions, sc.get("rationale"))
                 for field in changed]
    # The selection belongs to the organization; a scoped change is recorded in overrides, not here.
    entry = _effective(ref, kind, new["enforcement"], new["human_review"], new["waivable"], new.get("expected"),
                       "organization", org.get("rationale"), new["severity"])
    entry["extra_conditions"] = ([(text, "organization") for text in old_conditions]
                                 + [(text, "scoped") for text in scoped_conditions])
    return entry, overrides


def _field_override(ref, field, old, new, old_conditions, scoped_conditions, rationale):
    """Return the override for one changed field; conditions are recorded as the lists that were added."""
    if field == "additional_conditions":
        return _override(ref, field, old_conditions, scoped_conditions, rationale)
    return _override(ref, field, old[field], new[field], rationale)


def _mandatory_violations(ref, old, new, scoped_conditions):
    """Return the ways a scoped entry weakens or extends an organization mandatory selection."""
    problems = []
    if new["enforcement"] != MANDATORY:
        problems.append(f"scoped: {ref} cannot be made {new['enforcement']}: the organization makes it mandatory")
    if old["human_review"] and not new["human_review"]:
        problems.append(f"scoped: {ref} cannot drop the human review the organization requires")
    if new["waivable"] and not old["waivable"]:
        problems.append(f"scoped: {ref} cannot become waivable: the organization makes it non-waivable")
    if "expected" in old and new["expected"] != old["expected"]:
        problems.append(f"scoped: {ref} cannot change the option the organization makes mandatory")
    if old["severity"] is not None and SEVERITIES.index(new["severity"]) > SEVERITIES.index(old["severity"]):
        problems.append(f"scoped: {ref} cannot lower the severity the organization makes mandatory "
                        f"({old['severity']} to {new['severity']})")
    if scoped_conditions:
        problems.append(f"scoped: {ref} cannot add conditions to a mandatory selection")
    return problems


def _finish(ref, kind, entry, obj, problems):
    """Attach the rule's conditions or check the area's option; return the entry or None."""
    if entry is None:
        return None
    extra = entry.pop("extra_conditions", [])
    if kind == "rule":
        entry["conditions"] = _rule_conditions(ref, obj, extra, problems)
        return entry
    valid = {option["id"] for option in obj["options"]}
    if entry["expected"] != NOT_APPLICABLE and entry["expected"] not in valid:
        problems.append(f"{ref}: expected {entry['expected']} is not an option of this decision area")
    return entry


def _rule_conditions(ref, obj, extra, problems):
    """Return the rule's conditions in order: catalog conditions (or the summary), then the added ones."""
    catalog = obj["applicability"]["conditions"]
    items = ([(text, "catalog") for text in catalog] if catalog
             else [(obj["applicability"]["summary"], "applicability_summary")])
    items += extra
    counts = Counter(text for text, _ in items)
    problems.extend(f"{ref}: condition appears twice after combining: {text}"
                    for text, count in counts.items() if count > 1)
    return [{"text": text, "origin": origin, "determination": None} for text, origin in items]


def combine(organization, scoped, objects):
    """Combine the organization and scoped selections (layer 3).

    Args:
        organization: The parsed organization profile.
        scoped: The parsed scoped profile, or None.
        objects: The qualified-ref map from pin_catalogs().

    Returns:
        A tuple (effective, overrides, excluded, selected, problems). effective maps "rules" and "areas" to
        the in-force entries by ref; excluded is the set of refs the scope excluded; selected is every
        ref either profile names; problems lists refusals.
    """
    problems, overrides, excluded = [], [], set()
    effective = {"rules": {}, "areas": {}}
    org_sel = {"rules": _by_ref(organization["rules"]), "areas": _by_ref(organization["decision_areas"])}
    sc_sel = {"rules": {}, "areas": {}}
    if scoped is not None:
        sc_sel = {"rules": _by_ref(scoped["rules"]), "areas": _by_ref(scoped["decision_areas"])}
    for group, kind in (("rules", "rule"), ("areas", "area")):
        for ref in sorted(set(org_sel[group]) | set(sc_sel[group])):
            obj = objects[ref]
            if kind == "area" and not obj["exclusive"]:
                problems.append(f"{ref}: decision area is not exclusive; version 1 supports exclusive areas only")
                continue
            sc = sc_sel[group].get(ref)
            if sc is not None and sc.get("enforcement") == EXCLUDED:
                excluded.add(ref)
            entry, found = _combine_entry(ref, kind, org_sel[group].get(ref), sc, problems)
            overrides += found
            entry = _finish(ref, kind, entry, obj, problems)
            if entry is not None:
                effective[group][ref] = entry
    problems += _limit_problems(organization, effective)
    selected = set(org_sel["rules"]) | set(org_sel["areas"]) | set(sc_sel["rules"]) | set(sc_sel["areas"])
    return effective, overrides, excluded, selected, problems


def _limit_problems(organization, effective):
    """Return one problem per advisory selection without a severity, when the organization sets a limit."""
    if not organization.get("gate", {}).get("advisory_limits"):
        return []
    return [f"{entry['ref']}: an advisory selection needs a severity because the organization sets advisory limits"
            for group in ("rules", "areas") for entry in effective[group].values()
            if entry["enforcement"] == "advisory" and entry["severity"] is None]


def apply_determinations(request, rules, authorities, objects):
    """Attach the request's answers to the rules' conditions and set each rule's applicability (layer 4).

    Args:
        request: The parsed request.
        rules: The in-force rules by ref, as returned by combine(). Modified in place with the answers.
        authorities: The organization's authorities.
        objects: The qualified-ref map, used to tell "not in force" from "does not exist".

    Returns:
        A list of problem sentences.
    """
    problems, seen = [], set()
    for answer in request["determinations"]:
        problems += _attach_answer(answer, rules, authorities, objects, seen)
    for ref in sorted(rules):
        rules[ref]["applicability"] = _applicability(rules[ref])
    return problems


def _attach_answer(answer, rules, authorities, objects, seen):
    """Attach one answer to its condition; return the problems that prevent it."""
    ref, text = answer["ref"], answer["condition"]
    if ref not in rules:
        state = "is not in force" if ref in objects else "does not exist"
        return [f"determination for {ref}: rule {state}"]
    condition = next((item for item in rules[ref]["conditions"] if item["text"] == text), None)
    if condition is None:
        return [f"determination for {ref}: '{text}' is not one of this rule's conditions"]
    if (ref, text) in seen:
        return [f"determination for {ref}: the same condition is answered twice"]
    seen.add((ref, text))
    condition["determination"] = {
        "value": answer["value"], "rationale": answer["rationale"], "evidence": list(answer["evidence"]),
        "decided_by": answer["decided_by"], "authorized": answer["decided_by"] in authorities["applicability"],
    }
    return []


def _applicability(rule):
    """Return applicable, not_applicable or undetermined from the rule's answers."""
    answers = [item["determination"] for item in rule["conditions"]]
    if any(a and a["value"] == "false" and a["authorized"] for a in answers):
        return NOT_APPLICABLE
    if all(a and a["value"] == "true" for a in answers):
        return "applicable"
    return "undetermined"


def decide_exceptions(exceptions, request, authorities, objects, rules, areas, excluded):
    """Decide which exceptions are in effect and why the others are not (layer 5).

    Returns:
        A tuple (in_effect, not_applied, problems). in_effect maps a target ref to its one exception;
        not_applied lists the others, sorted by id, each with every reason it failed.
    """
    entries = exceptions["exceptions"] if exceptions is not None else []
    problems = [f"exception {eid} appears {count} times"
                for eid, count in sorted(Counter(e["id"] for e in entries).items()) if count > 1]
    as_of = parse_timestamp(request["as_of"])
    found, not_applied = {}, []
    for entry in sorted(entries, key=lambda e: e["id"]):
        reasons = _exception_reasons(entry, request, as_of, authorities, objects, rules, areas, excluded)
        if reasons:
            not_applied.append({"id": entry["id"], "target": entry["target"], "reasons": reasons})
        else:
            found.setdefault(entry["target"], []).append(entry)
    for target, matches in sorted(found.items()):
        if len(matches) > 1:
            problems.append(f"two exceptions in effect for {target}: {', '.join(e['id'] for e in matches)}")
    in_effect = {target: matches[0] for target, matches in found.items() if len(matches) == 1}
    return in_effect, not_applied, problems


def _exception_reasons(entry, request, as_of, authorities, objects, rules, areas, excluded):
    """Return every reason an exception does not take effect; an empty list means it does."""
    target = entry["target"]
    if target not in objects:
        return ["target does not exist in any catalog"]
    in_force = rules if "/RULE-" in target else areas
    reasons = []
    if entry["status"] != "approved":
        reasons.append(f"status is {entry['status']}, not approved")
    if entry["scope_id"] != request["scope_id"]:
        reasons.append(f"scope_id {entry['scope_id']} differs from the review scope {request['scope_id']}")
    if target not in in_force:
        reasons.append("target is excluded by the scoped profile" if target in excluded
                       else "target is not selected by the organization or the scope")
    elif not in_force[target]["waivable"]:
        reasons.append("target is not waivable")
    reasons += _approver_and_hash_reasons(entry, authorities, objects[target])
    if "/AREA-" in target and entry.get("permitted_option") not in {o["id"] for o in objects[target]["options"]}:
        reasons.append("permitted_option is not an option of the area")
    reasons += _time_reasons(entry, as_of)
    return reasons


def _approver_and_hash_reasons(entry, authorities, obj):
    """Return the reasons about the approver and the target hash."""
    reasons = []
    approver = entry.get("approved_by")
    if approver is None:
        reasons.append("approved_by is missing")
    elif approver not in authorities["exceptions"]:
        reasons.append("approved_by is not an authority for exceptions")
    if "target_hash" not in entry:
        reasons.append("target_hash is missing")
    elif entry["target_hash"] != content_hash(obj):
        reasons.append("target_hash does not match the current rule or area")
    return reasons


def _time_reasons(entry, as_of):
    """Return the reasons about approved_at and expires_at relative to as_of."""
    reasons = []
    approved_at = parse_timestamp(entry.get("approved_at"))
    if approved_at is None:
        reasons.append("approved_at is missing")
    elif as_of < approved_at:
        reasons.append("as_of is before approved_at")
    expires_at = parse_timestamp(entry["expires_at"])
    if expires_at is not None and as_of >= expires_at:
        reasons.append("as_of is not before expires_at (expired)")
    return reasons


def _authority(organization, scoped, exceptions, request, catalogs, as_of):
    """Return approved only when every profile is approved in time and no input is illustrative."""
    profiles = [organization] + ([scoped] if scoped is not None else [])
    approved = all(p["status"] == "approved" and parse_timestamp(p["approval"]["approved_at"]) <= as_of
                   for p in profiles)
    inputs = profiles + [request] + ([exceptions] if exceptions is not None else []) + catalogs
    illustrative = any(document["status"] == "illustrative" for document in inputs)
    return "approved" if approved and not illustrative else "unapproved"


def _input_record(document, identifier, version=None):
    """Return the record of one input document for the snapshot."""
    record = {"id": document[identifier], "status": document["status"], "content_hash": content_hash(document)}
    if version is not None:
        record["version"] = document[version]
    return record


def _rule_record(entry, obj, exception):
    """Return one in-force rule as stored in the snapshot."""
    return {
        "ref": entry["ref"], "enforcement": entry["enforcement"], "human_review": entry["human_review"],
        "waivable": entry["waivable"], "severity": entry["severity"], "selected_by": entry["selected_by"],
        "rationale": entry["rationale"],
        "target_hash": content_hash(obj), "applicability": entry["applicability"],
        "conditions": copy.deepcopy(entry["conditions"]), "exception": copy.deepcopy(exception),
        "definition": copy.deepcopy(obj),
    }


def _area_record(entry, obj, exception):
    """Return one in-force decision area as stored in the snapshot."""
    return {
        "ref": entry["ref"], "enforcement": entry["enforcement"], "human_review": entry["human_review"],
        "waivable": entry["waivable"], "severity": entry["severity"], "selected_by": entry["selected_by"],
        "rationale": entry["rationale"],
        "target_hash": content_hash(obj), "expected": entry["expected"],
        "exception": copy.deepcopy(exception), "definition": copy.deepcopy(obj),
    }


def _embedded(refs, objects):
    """Return the criteria and sources, each once and sorted, that the given rules and their criteria need."""
    criteria, sources = set(), set()
    for ref in refs:
        cid = ref.split("/")[0]
        rule = objects[ref]
        criteria.add(f"{cid}/{rule['criterion_id']}")
        sources.update(f"{cid}/{source}" for source in rule["source_refs"])
    for criterion in list(criteria):
        sources.update(f"{criterion.split('/')[0]}/{source}" for source in objects[criterion]["source_refs"])
    return ([{"ref": ref, "definition": copy.deepcopy(objects[ref])} for ref in sorted(criteria)],
            [{"ref": ref, "definition": copy.deepcopy(objects[ref])} for ref in sorted(sources)])


def resolve(organization, request, catalogs, scoped=None, exceptions=None):
    """Resolve the inputs for one review into a snapshot, or refuse with every problem found.

    The inputs are read and never modified. The function reads no clock, no network and no file
    besides its own schemas, so the same inputs always give the same snapshot.

    Args:
        organization: The parsed organization profile.
        request: The parsed request.
        catalogs: A list of parsed review catalogs, one per pinned catalog.
        scoped: The parsed scoped profile, or None.
        exceptions: The parsed exceptions document, or None.

    Returns:
        The snapshot as a dict, including its snapshot_id.

    Raises:
        ResolutionError: When any input is refused. Its problems lists every problem in its layer.
    """
    try:
        return _resolve(organization, request, catalogs, scoped, exceptions)
    except RecursionError:
        raise ResolutionError(["the inputs are nested too deeply to resolve"]) from None


def _resolve(organization, request, catalogs, scoped, exceptions):
    """Run the five layers in order and build the snapshot."""
    _refuse(check_documents(organization, request, catalogs, scoped, exceptions))
    pinned, objects, problems = pin_catalogs(organization, scoped, request, catalogs)
    _refuse(problems)
    effective, overrides, excluded, selected, problems = combine(organization, scoped, objects)
    _refuse(problems)
    rules = effective["rules"]
    _refuse(apply_determinations(request, rules, organization["authorities"], objects))
    in_effect, not_applied, problems = decide_exceptions(
        exceptions, request, organization["authorities"], objects, rules, effective["areas"], excluded)
    _refuse(problems)
    return _snapshot(organization, scoped, exceptions, request, pinned, objects, effective, overrides,
                     selected, in_effect, not_applied)


def _snapshot(organization, scoped, exceptions, request, pinned, objects, effective, overrides, selected,
              in_effect, not_applied):
    """Assemble the snapshot and stamp it with its content hash."""
    rule_refs = sorted(effective["rules"])
    area_refs = sorted(effective["areas"])
    criteria, sources = _embedded(rule_refs, objects)
    unselected = sorted(ref for ref in objects if ("/RULE-" in ref or "/AREA-" in ref) and ref not in selected)
    as_of = parse_timestamp(request["as_of"])
    snapshot = {
        "schema_version": SNAPSHOT_VERSION,
        "snapshot_id": "",
        "authority": _authority(organization, scoped, exceptions, request, list(pinned.values()), as_of),
        "as_of": request["as_of"],
        "scope_id": request["scope_id"],
        "submission": copy.deepcopy(request["submission"]),
        "inputs": {
            "organization_profile": _input_record(organization, "profile_id", "profile_version"),
            "scoped_profile": _input_record(scoped, "profile_id", "profile_version") if scoped is not None else None,
            "exceptions": _input_record(exceptions, "exceptions_id") if exceptions is not None else None,
            "request": _input_record(request, "request_id"),
            "catalogs": [_input_record(pinned[cid], "catalog_id", "catalog_version") for cid in sorted(pinned)],
        },
        "authorities": _snapshot_authorities(organization),
        "gate": {"advisory_limits": copy.deepcopy(organization.get("gate", {}).get("advisory_limits", {}))},
        "rules": [_rule_record(effective["rules"][ref], objects[ref], _exception_for(ref, in_effect))
                  for ref in rule_refs],
        "decision_areas": [_area_record(effective["areas"][ref], objects[ref], _exception_for(ref, in_effect))
                           for ref in area_refs],
        "criteria": criteria,
        "sources": sources,
        "overrides": sorted(overrides, key=lambda o: (o["ref"], o["field"])),
        "unselected": [{"ref": ref} for ref in unselected],
        "exceptions_not_applied": not_applied,
    }
    snapshot["snapshot_id"] = content_id(snapshot, "snapshot_id")
    return snapshot


def _snapshot_authorities(organization):
    """Return the organization's authorities with reviews, an empty list when the profile names nobody."""
    authorities = copy.deepcopy(organization["authorities"])
    authorities.setdefault("reviews", [])
    return authorities


def _exception_for(ref, in_effect):
    """Return the exception in effect for a target, or None."""
    return in_effect.get(ref)


def verify(snapshot):
    """Check a snapshot against its schema and its snapshot_id.

    Args:
        snapshot: A parsed snapshot document.

    Returns:
        The snapshot_id, when the snapshot is intact.

    Raises:
        ResolutionError: When the snapshot breaks its schema or its snapshot_id does not match.
    """
    _refuse(document_problems("snapshot", snapshot, "snapshot"))
    _refuse(id_problems(snapshot, "snapshot_id", "snapshot"))
    return snapshot["snapshot_id"]


def _as_list(value):
    """Return a value as a list: None as no items, a list as it is, and any other value as one item."""
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _names(names):
    """Return names joined with commas, or 'nobody' when the list is empty."""
    return ", ".join(text_or_json(name) for name in names) or "nobody"


def _field_line(label, definition, key):
    """Return the line of one definition field, or no line when the field is absent."""
    value = definition.get(key)
    return [] if value is None else [f"  {label}: {text_or_json(value)}"]


def _flag_words(entry, *before):
    """Return the words after a ref: enforcement, severity when set, the given words, then the flags that are true."""
    words = [entry["enforcement"], *([entry["severity"]] if entry["severity"] else []), *before]
    words += [label for flag, label in (("human_review", "human review"), ("waivable", "waivable")) if entry[flag]]
    return ", ".join(words)


def _option_text(option):
    """Return an option as 'OPT-001 Monolith', or as JSON when it is not an object with an id or a title."""
    if not isinstance(option, dict):
        return text_or_json(option)
    parts = [text_or_json(option[key]) for key in ("id", "title") if option.get(key) is not None]
    return " ".join(parts) or text_or_json(option)


def _expected_text(entry, definition):
    """Return the expected option with its title, or the expected value as it is when no option has its id."""
    match = next((item for item in _as_list(definition.get("options"))
                  if isinstance(item, dict) and item.get("id") == entry["expected"]), None)
    return entry["expected"] if match is None else _option_text(match)


def _condition_lines(condition):
    """Return one condition with its answer: who gave it, a note when that person may not answer, and what it cites."""
    text = text_or_json(condition["text"])
    answer = condition["determination"]
    if answer is None:
        return [f"  condition: {text} => no answer"]
    note = "" if answer["authorized"] else ", not authorized to answer"
    lines = [f"  condition: {text} => {text_or_json(answer['value'])} ({text_or_json(answer['decided_by'])}{note})"]
    if answer["evidence"]:
        lines.append("    cites: " + "; ".join(text_or_json(item) for item in answer["evidence"]))
    return lines


def _input_line(label, document, versioned=True):
    """Return one INPUT line: the id, the version when the schema has one, the status and the content hash."""
    version = f" {document['version']}" if versioned else ""
    return f"INPUT {label} {document['id']}{version}, {document['status']}, {document['content_hash']}"


def _input_lines(inputs):
    """Return one INPUT line per document the resolution read, in schema order; absent optional documents get none."""
    lines = [_input_line("organization_profile", inputs["organization_profile"])]
    if inputs["scoped_profile"] is not None:
        lines.append(_input_line("scoped_profile", inputs["scoped_profile"]))
    if inputs["exceptions"] is not None:
        lines.append(_input_line("exceptions", inputs["exceptions"], versioned=False))
    lines.append(_input_line("request", inputs["request"], versioned=False))
    return lines + [_input_line("catalog", catalog) for catalog in inputs["catalogs"]]


def _exception_lines(exception, permits=False):
    """Return the exception line of a rule or an area, or no line when no exception is in effect."""
    if exception is None:
        return []
    line = f"  exception: {exception_label(exception)}"
    if permits and exception.get("permitted_option") is not None:
        line += f", permits {text_or_json(exception['permitted_option'])}"
    return [line]


def _rule_lines(entry):
    """Return the lines of one rule: its header, statement, evidence, conditions and exception."""
    definition = entry["definition"]
    lines = [f"RULE {entry['ref']}: {_flag_words(entry, entry['applicability'])}"]
    lines += _field_line("statement", definition, "statement")
    lines += [f"  evidence: {text_or_json(item)}" for item in _as_list(definition.get("evidence"))]
    lines += [line for condition in entry["conditions"] for line in _condition_lines(condition)]
    return lines + _exception_lines(entry["exception"])


def _area_lines(entry):
    """Return the lines of one decision area: its header, title, expected option, options and exception."""
    definition = entry["definition"]
    lines = [f"AREA {entry['ref']}: {_flag_words(entry)}"]
    lines += _field_line("title", definition, "title")
    lines.append(f"  expected: {_expected_text(entry, definition)}")
    options = _as_list(definition.get("options"))
    if options:
        lines.append("  options: " + "; ".join(_option_text(option) for option in options))
    return lines + _exception_lines(entry["exception"], permits=True)


def _override_line(item):
    """Return one change made by a scope, with its rationale when it has one."""
    rationale = "" if item["rationale"] is None else f" ({text_or_json(item['rationale'])})"
    return (f"CHANGED BY SCOPE {item['ref']} {item['field']}: {text_or_json(item['organization'])} => "
            f"{text_or_json(item['scoped'])}{rationale}")


def snapshot_lines(snapshot):
    """Return the lines that show prints for a verified snapshot: what is in force, how strict it is and who decided.

    Args:
        snapshot: A parsed snapshot document that has passed verify().

    Returns:
        The lines in print order. A line may still hold line breaks from the document; emit() escapes them.
    """
    authorities, submission, gate = snapshot["authorities"], snapshot["submission"], snapshot["gate"]
    limits = [f"{severity} {gate['advisory_limits'][severity]}" for severity in SEVERITIES
              if severity in gate["advisory_limits"]]
    lines = [
        f"SNAPSHOT {snapshot['snapshot_id']}",
        f"AUTHORITY {snapshot['authority']}",
        f"AS OF {snapshot['as_of']}",
        f"SCOPE {snapshot['scope_id']}",
        f"SUBMISSION {submission['submission_id']}, revision {submission['baseline_revision']}, "
        f"baseline_hash {submission['baseline_hash']}",
        *_input_lines(snapshot["inputs"]),
        f"MAY DECIDE applicability: {_names(authorities['applicability'])}; "
        f"exceptions: {_names(authorities['exceptions'])}; reviews: {_names(authorities['reviews'])}",
        "ADVISORY LIMITS " + (", ".join(limits) or "none"),
    ]
    for entry in snapshot["rules"]:
        lines += _rule_lines(entry)
    for entry in snapshot["decision_areas"]:
        lines += _area_lines(entry)
    lines += [_override_line(item) for item in snapshot["overrides"]]
    for item in snapshot["exceptions_not_applied"]:
        lines.append(f"EXCEPTION NOT APPLIED {item['id']} for {item['target']}: {'; '.join(item['reasons'])}")
    lines.append(f"NOT SELECTED {len(snapshot['unselected'])} other catalog entries")
    return lines


def _command_show(args):
    """Print a snapshot in short form. A snapshot that does not verify prints nothing on standard output."""
    snapshot = load_json(args.snapshot)
    try:
        verify(snapshot)
    except ResolutionError as exc:
        report_refusal(exc, "REFUSED: snapshot does not verify")
        return 1
    for line in snapshot_lines(snapshot):
        emit(sys.stdout, line)
    return 0


def _command_resolve(args):
    """Resolve the given documents and write the snapshot to a new file."""
    output = output_is_free(Path(args.output))
    snapshot = resolve(
        load_json(args.organization), load_json(args.request),
        [load_json(path) for path in args.catalog],
        scoped=load_json(args.scoped) if args.scoped else None,
        exceptions=load_json(args.exceptions) if args.exceptions else None,
    )
    write_new_file(output, render(snapshot))
    emit(sys.stdout, f"WROTE {output} snapshot_id {snapshot['snapshot_id']}")
    return 0


def _command_verify(args):
    """Verify a snapshot file."""
    snapshot_id = verify(load_json(args.snapshot))
    emit(sys.stdout, f"VERIFIED {args.snapshot} snapshot_id {snapshot_id}")
    return 0


def _command_hash(args):
    """Print the content hash of a file, or its approval hash when --approval is given."""
    document = load_json(args.file)
    try:
        if args.approval:
            if not isinstance(document, dict):
                raise CatalogError(f"{args.file} is not a profile object")
            value = approval_hash(document)
        else:
            value = content_hash(document)
    except (TypeError, ValueError, RecursionError) as exc:
        raise CatalogError(f"cannot hash {args.file}: {exc}") from exc
    emit(sys.stdout, value)
    return 0


def _parser():
    """Build the command-line parser."""
    parser = argparse.ArgumentParser(description="Resolve and verify evaluation profile snapshots.")
    commands = parser.add_subparsers(dest="command", required=True)
    resolve_cmd = commands.add_parser("resolve", help="resolve inputs into a new snapshot file")
    resolve_cmd.add_argument("--organization", required=True, help="organization profile JSON")
    resolve_cmd.add_argument("--request", required=True, help="request JSON")
    resolve_cmd.add_argument("--catalog", action="append", required=True, help="pinned catalog JSON (repeatable)")
    resolve_cmd.add_argument("--scoped", help="scoped profile JSON")
    resolve_cmd.add_argument("--exceptions", help="exceptions JSON")
    resolve_cmd.add_argument("--output", required=True, help="new snapshot file; never overwritten")
    resolve_cmd.set_defaults(handler=_command_resolve)
    verify_cmd = commands.add_parser("verify", help="check a snapshot's schema and snapshot_id")
    verify_cmd.add_argument("snapshot", help="snapshot JSON")
    verify_cmd.set_defaults(handler=_command_verify)
    show_cmd = commands.add_parser("show", help="print a verified snapshot in short, readable form")
    show_cmd.add_argument("snapshot", help="snapshot JSON")
    show_cmd.set_defaults(handler=_command_show)
    hash_cmd = commands.add_parser("hash", help="print the content hash used for pinning")
    hash_cmd.add_argument("file", help="JSON file")
    hash_cmd.add_argument("--approval", action="store_true", help="print the approval hash of a profile")
    hash_cmd.set_defaults(handler=_command_hash)
    return parser


def main(argv=None):
    """Run the command-line interface and return the process exit code."""
    args = _parser().parse_args(argv)
    try:
        return args.handler(args)
    except ResolutionError as exc:
        report_refusal(exc, "REFUSED: no snapshot written")
        return 1
    except CatalogError as exc:
        emit(sys.stderr, f"ERROR: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
