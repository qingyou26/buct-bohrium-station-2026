#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Check a structured reading note against the paragraph index it claims to cite.

This is the part a language model cannot talk its way out of:

* every anchor id must exist in the index,
* every anchor must have a quote, and the quote must be verbatim in that paragraph,
* every number in a note field must occur in at least one anchored paragraph,
* every filled field must carry an anchor; an empty field must carry a gap code,
* the note's section order must follow the paper's own order, and no body
  section may be silently skipped.

Usage
-----
    python3 scripts/notes_qc.py --index /app/work/index.json \
        --result /app/output/result.json --json /app/work/qc.json

Exit codes: 0 = all hard checks passed (warnings may still exist),
            1 = hard failures, 2 = input unusable.

The report is deterministic: same inputs, same output.
"""

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from anchorlib import (  # noqa: E402
    FIELD_STATUSES, STATUSES, field_numbers, field_text, fmt_rate, iter_anchor_refs,
    iter_fields, load_json, norm_ws, quote_status, values_in, utf8_stdout,
)

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_RESOURCES = os.path.join(HERE, "..", "resources")
PID_RE = re.compile(r"^P\d{4,}$")
FIG_REF_RE = re.compile(r"\b(fig(?:ure)?\.?|tab(?:le)?\.?)\s*(\d+[a-zA-Z]?)\b", re.I)

EXEMPT_SECTION_ROLES = {"references", "acknowledgments", "funding", "appendix",
                        "data_availability", "front_matter"}


def minimal_fields():
    return {
        "paper_card_fields": [{"key": k, "required": True} for k in
                              ("research_question", "data", "method", "key_findings",
                               "limitations", "conclusion")],
        "section_note_fields": [{"key": "purpose", "required": True},
                                {"key": "approach"}, {"key": "findings"},
                                {"key": "claim"}, {"key": "link"}, {"key": "caveat"}],
    }


def minimal_gap_codes():
    return {"codes": [{"code": c} for c in
                      ("not_reported", "not_extractable", "not_applicable",
                       "ambiguous", "conflicting", "out_of_scope")]}


def load_resource(base, name, fallback):
    path = os.path.join(base, name)
    if os.path.exists(path):
        return load_json(path)
    return fallback()


class Report(object):
    def __init__(self, case_id):
        self.case_id = case_id
        self.failures = []
        self.warnings = []
        self.checks = {}

    def fail(self, check, path, detail):
        self.failures.append({"check": check, "path": path, "detail": detail})

    def warn(self, check, path, detail):
        self.warnings.append({"check": check, "path": path, "detail": detail})

    def count(self, name, ok, total):
        row = self.checks.setdefault(name, [0, 0])
        row[0] += total
        row[1] += ok


def check_schema(report, result, schema):
    required = schema.get("required", [])
    props = schema.get("properties", {})
    for key in required:
        if key not in result:
            report.fail("schema_required", key, "required top-level key missing")
    for key, spec in props.items():
        if key not in result:
            continue
        value = result[key]
        wanted = spec.get("type")
        if wanted is None:
            continue
        types = wanted if isinstance(wanted, list) else [wanted]
        if not any(matches_type(value, t) for t in types):
            report.fail("schema_type", key, "expected %s, got %s" % (types, type(value).__name__))
        if "enum" in spec and value not in spec["enum"]:
            report.fail("schema_enum", key, "value %r not in %s" % (value, spec["enum"]))


def matches_type(value, wanted):
    if wanted == "object":
        return isinstance(value, dict)
    if wanted == "array":
        return isinstance(value, list)
    if wanted == "string":
        return isinstance(value, str)
    if wanted == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if wanted == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if wanted == "boolean":
        return isinstance(value, bool)
    if wanted == "null":
        return value is None
    return True


def build_index_view(index):
    paragraphs = {}
    for para in index.get("paragraphs", []):
        paragraphs[para.get("pid")] = para
    sections = {sec.get("section"): sec for sec in index.get("sections", [])}
    figure_labels = {(fig.get("kind"), str(fig.get("number"))) for fig in index.get("figures", [])}
    return paragraphs, sections, figure_labels


def check_sources(report, result, paragraphs, figures):
    sources = result.get("sources") or []
    if not isinstance(sources, list) or not sources:
        report.fail("sources", "sources", "sources[] is empty: no anchor table means nothing can be verified")
        return {}
    table = {}
    for idx, row in enumerate(sources):
        path = "sources[%d]" % idx
        if not isinstance(row, dict):
            report.fail("sources", path, "row is not an object")
            continue
        pid = row.get("pid")
        quote = row.get("quote")
        if not pid:
            report.fail("sources", path, "missing pid")
            continue
        if pid in table:
            report.fail("source_duplicate", path, "pid %s appears twice in sources" % pid)
        if not PID_RE.match(str(pid)):
            report.fail("source_pid_format", path, "pid %r does not look like P0001" % (pid,))
        para = paragraphs.get(pid)
        if para is None:
            report.fail("source_pid_unresolved", path,
                        "%s is not a paragraph id in the index (index has %d paragraphs)"
                        % (pid, len(paragraphs)))
            table[pid] = row
            continue
        status = quote_status(quote, para.get("text", ""))
        if status == "empty":
            report.fail("source_quote", path, "pid %s has no quote" % pid)
        elif status == "too_short":
            report.fail("source_quote", path, "quote for %s is shorter than 8 characters: %r" % (pid, quote))
        elif status == "missing":
            report.fail("source_quote_verbatim", path,
                        "quote for %s is not a verbatim substring of %s: %r"
                        % (pid, pid, norm_ws(quote)[:120]))
        elif status == "case":
            report.warn("source_quote_case", path,
                        "quote for %s differs from the paragraph only in letter case; copy, do not retype" % pid)
        page = row.get("page")
        if page is not None and para.get("page") is not None and page != para.get("page"):
            report.fail("source_page_mismatch", path,
                        "page %s for %s but the index says page %s" % (page, pid, para.get("page")))
        if page is None and para.get("page") is not None:
            report.warn("source_page_missing", path, "page is null for %s; index knows it is page %s"
                        % (pid, para.get("page")))
        table[pid] = row
    # figure labels mentioned in quotes should exist in the figure index
    for idx, row in enumerate(sources):
        if not isinstance(row, dict):
            continue
        for kind, number in FIG_REF_RE.findall(str(row.get("quote", ""))):
            key = ("figure" if kind.lower().startswith("fig") else "table", number)
            if figures and key not in figures:
                report.warn("figure_label_not_in_index", "sources[%d]" % idx,
                            "%s %s is not a caption found in the index" % key)
    return table


def check_anchor_coverage(report, result, table, paragraphs):
    referenced = set()
    ok = 0
    total = 0
    for path, pid in iter_anchor_refs(result):
        total += 1
        referenced.add(pid)
        if pid in table and pid in paragraphs:
            ok += 1
        elif pid not in paragraphs:
            report.fail("anchor_unresolved", path, "%s is not a paragraph in the index" % pid)
        else:
            report.fail("anchor_no_source", path, "%s is used but has no row in sources[]" % pid)
    report.count("anchor_resolution", ok, total)
    for pid in table:
        if pid not in referenced:
            report.warn("orphan_source", "sources", "%s is in sources[] but no field cites it" % pid)
    return total, ok


def check_fields(report, result, field_cfg, paragraphs, table, numbers_out):
    """Validate every field object and collect numbers it asserts."""
    claimed = []  # (path, text, set(anchored paragraph numbers))
    card_keys = [f["key"] for f in field_cfg.get("paper_card_fields", [])]
    required_card = [f["key"] for f in field_cfg.get("paper_card_fields", []) if f.get("required")]
    section_keys = [f["key"] for f in field_cfg.get("section_note_fields", [])]
    gaps = result.get("gaps") or []

    card = result.get("paper_card") or {}
    for key in required_card:
        if key not in card:
            report.fail("paper_card_required", "paper_card.%s" % key, "required field is missing")
    for key in card:
        if card_keys and key not in card_keys:
            report.warn("paper_card_unknown_field", "paper_card.%s" % key, "not in the field dictionary")

    for path, key, obj in iter_fields(result):
        if not isinstance(obj, dict):
            report.fail("field_shape", path, "field must be an object {text,status,anchors}, got %s"
                        % type(obj).__name__)
            continue
        if section_keys and path.startswith("section_notes") and key not in section_keys:
            report.warn("section_field_unknown", path, "not in the field dictionary")
        status = obj.get("status")
        anchors = obj.get("anchors") or []
        text = field_text(obj)
        if status not in FIELD_STATUSES:
            report.fail("field_status", path, "status %r not in %s" % (status, list(FIELD_STATUSES)))
            continue
        if not isinstance(anchors, list):
            report.fail("field_anchors", path, "anchors must be a list")
            continue
        if status == "reported":
            if not text:
                report.fail("field_empty_reported", path, "status reported but text is empty")
            if not anchors:
                report.fail("field_no_anchor", path, "status reported but no anchor: a claim without a locator")
        elif status in ("not_reported", "not_applicable"):
            if text:
                report.fail("gap_as_fact", path,
                            "%s field must stay empty; the text carries a claim without a source" % status)
        else:  # uncertain
            if not anchors:
                report.fail("field_uncertain_no_anchor", path, "uncertain field still needs the span it is unsure about")
        # numbers asserted by this field must live in an anchored paragraph
        if text:
            tokens, allowed = field_numbers(obj, paragraphs)
            for token in tokens:
                numbers_out.append((path, token, token in allowed))
                if token not in allowed:
                    report.fail("number_not_in_anchor", path,
                                "asserts %r but none of its anchored paragraphs contains that number"
                                % token)
            claimed.append((path, text, allowed))
        # every anchor of a field must be in sources (already checked) and
        # must belong to a section that exists
        for pid in anchors:
            para = paragraphs.get(pid)
            if para and para.get("role") == "references":
                report.warn("anchor_in_references", path,
                            "%s is a references entry, not a body claim" % pid)

    # gap-backed exceptions for empty required fields
    gap_scopes = {g.get("scope") for g in gaps if isinstance(g, dict)}
    for key in required_card:
        obj = card.get(key)
        if not isinstance(obj, dict):
            continue
        if obj.get("status") in ("not_reported", "not_applicable"):
            if ("paper_card:%s" % key) not in gap_scopes and "paper" not in gap_scopes:
                report.fail("gap_missing_for_field", "paper_card.%s" % key,
                            "field is marked %s but no gap entry explains it" % obj.get("status"))
    return claimed


def check_sections(report, result, index_sections, gap_scopes):
    notes = result.get("section_notes") or []
    if not notes:
        report.fail("sections", "section_notes", "no section notes: the note cannot be aligned to the paper")
        return
    order_of = {}
    for sec in index_sections.values():
        order_of[sec.get("section")] = sec.get("order", 0)
    seen = []
    for idx, note in enumerate(notes):
        path = "section_notes[%d]" % idx
        if not isinstance(note, dict):
            report.fail("section_shape", path, "note is not an object")
            continue
        sid = note.get("section")
        if sid not in index_sections:
            report.fail("section_unknown", path, "section %r is not in the detected outline" % (sid,))
            continue
        order = order_of.get(sid, 0)
        if seen and order < seen[-1]:
            report.fail("section_order", path,
                        "section %s appears after a later section: the note does not follow the paper's order" % sid)
        seen.append(order)
        if not note.get("anchors"):
            report.fail("section_note_no_anchor", path, "section note has no anchors")
        fields = note.get("fields") or {}
        if not isinstance(fields, dict):
            report.fail("section_fields_shape", path, "fields must be an object")
            continue
        has_gap = bool(note.get("gap")) or ("section:%s" % sid) in gap_scopes
        filled = [k for k in ("purpose", "approach", "findings", "claim", "caveat")
                  if isinstance(fields.get(k), dict) and field_text(fields[k])]
        if not has_gap:
            if "purpose" not in filled:
                report.fail("section_purpose_missing", path, "%s has no purpose and no gap" % sid)
            elif len(filled) < 2:
                report.fail("section_thin", path,
                            "%s fills only %s; a section note needs purpose plus approach/findings/claim"
                            % (sid, filled or "nothing"))
    # coverage: every body section with text needs a note or a gap
    covered = set()
    for note in notes:
        if isinstance(note, dict):
            covered.add(note.get("section"))
    missing = []
    for sec in index_sections.values():
        role = sec.get("role")
        if role in EXEMPT_SECTION_ROLES:
            continue
        if not sec.get("paragraph_count"):
            continue
        sid = sec.get("section")
        if sid in covered:
            continue
        if ("section:%s" % sid) in gap_scopes:
            continue
        missing.append(sid)
    if missing:
        report.fail("section_coverage", "section_notes",
                    "body sections with no note and no gap: %s" % ", ".join(str(m) for m in missing))
    total_body = len([s for s in index_sections.values()
                      if s.get("role") not in EXEMPT_SECTION_ROLES and s.get("paragraph_count")])
    report.count("section_coverage", total_body - len(missing), total_body)


def check_knowledge(report, result, paragraphs):
    items = result.get("knowledge_items") or []
    if not isinstance(items, list):
        report.fail("knowledge_items", "knowledge_items", "must be a list")
        return
    seen_ids = set()
    for idx, item in enumerate(items):
        path = "knowledge_items[%d]" % idx
        if not isinstance(item, dict):
            report.fail("knowledge_shape", path, "item is not an object")
            continue
        item_id = item.get("item_id")
        if not item_id:
            report.fail("knowledge_id", path, "missing item_id")
        elif item_id in seen_ids:
            report.fail("knowledge_duplicate", path, "duplicate item_id %s" % item_id)
        seen_ids.add(item_id)
        if not item.get("term"):
            report.fail("knowledge_term", path, "missing term")
        if item.get("type") not in ("term", "abbreviation", "variable", "metric", "dataset", "tool", "claim"):
            report.fail("knowledge_type", path, "unknown type %r" % (item.get("type"),))
        if not item.get("anchors"):
            report.fail("knowledge_no_anchor", path, "knowledge item without an anchor")
        definition = norm_ws(item.get("definition"))
        if definition:
            allowed = set()
            for pid in item.get("anchors") or []:
                para = paragraphs.get(pid)
                if para:
                    allowed.update(values_in(para.get("text", "")))
            for token in values_in(definition):
                if token not in allowed:
                    report.fail("knowledge_number_unsupported", path,
                                "definition asserts %r but no anchored paragraph contains it" % token)


def check_gaps(report, result, gap_codes, index_sections):
    codes = {c["code"] for c in gap_codes.get("codes", [])}
    gaps = result.get("gaps") or []
    if not isinstance(gaps, list):
        report.fail("gaps_shape", "gaps", "must be a list")
        return set()
    scopes = set()
    seen = set()
    for idx, gap in enumerate(gaps):
        path = "gaps[%d]" % idx
        if not isinstance(gap, dict):
            report.fail("gap_shape", path, "gap is not an object")
            continue
        code = gap.get("code")
        if code not in codes:
            report.fail("gap_code", path, "code %r is not in resources/gap_codes.json" % (code,))
        gap_id = gap.get("gap_id")
        if not gap_id:
            report.fail("gap_id", path, "missing gap_id")
        elif gap_id in seen:
            report.fail("gap_duplicate", path, "duplicate gap_id %s" % gap_id)
        seen.add(gap_id)
        if not gap.get("detail"):
            report.fail("gap_detail", path, "missing detail")
        scope = gap.get("scope") or ""
        scopes.add(scope)
        if scope.startswith("section:"):
            parts = scope.split(":")
            if parts[1] not in index_sections:
                report.fail("gap_scope", path, "section %r is not in the outline" % parts[1])
        elif scope.startswith("paper_card:"):
            pass
        elif scope in ("paper", "material"):
            pass
        elif not scope:
            report.fail("gap_scope", path, "missing scope")
        else:
            report.warn("gap_scope_custom", path, "custom scope %r (allowed, but document it)" % scope)
        if code in ("not_extractable", "ambiguous") and not gap.get("anchors"):
            report.warn("gap_no_anchor", path,
                        "%s gaps are more useful with an anchor or a page/box in detail" % code)
    return scopes


def check_top_level(report, result):
    status = result.get("status")
    if status not in STATUSES:
        report.fail("status", "status", "status %r not in %s" % (status, list(STATUSES)))
    if not result.get("case_id"):
        report.fail("case_id", "case_id", "case_id is empty: copy it from case.json")
    if not (result.get("change_log") or []):
        report.fail("change_log", "change_log", "change_log is empty: record what was done and what was skipped")
    uncertainty = result.get("uncertainty") or []
    if status == "partial" and not uncertainty:
        report.fail("uncertainty", "uncertainty", "status=partial requires at least one uncertainty entry")
    if status == "unreadable" and (result.get("section_notes") or []):
        report.fail("status_notes", "status", "status=unreadable but section notes exist")
    if status == "ok" and uncertainty:
        report.warn("status_ok_with_uncertainty", "status",
                    "status=ok but uncertainty is not empty; consider status=partial")


def recompute_quality(result, index, paragraphs, table):
    sections = index.get("sections", [])
    notes = result.get("section_notes") or []
    return {
        "sections_detected": len([s for s in sections
                                  if s.get("role") not in EXEMPT_SECTION_ROLES and s.get("paragraph_count")]),
        "sections_noted": len([n for n in notes if isinstance(n, dict)]),
        "notes_total": len([n for n in notes if isinstance(n, dict)]),
        "anchors_total": len(table),
        "anchors_verified": len([1 for pid, row in table.items() if pid in paragraphs]),
        "gaps_labeled": len(result.get("gaps") or []),
        "knowledge_items": len(result.get("knowledge_items") or []),
    }


def compute_metrics(result, index, paragraphs, table, numbers):
    sections = [s for s in index.get("sections", [])
                if s.get("role") not in EXEMPT_SECTION_ROLES and s.get("paragraph_count")]
    notes = [n for n in (result.get("section_notes") or []) if isinstance(n, dict)]
    noted = {n.get("section") for n in notes}
    detected = {s.get("section") for s in sections}
    covered = len(detected & noted)
    card = result.get("paper_card") or {}
    field_cfg = result.get("_field_cfg") or {}
    required = [f for f in field_cfg.get("paper_card_fields", []) if f.get("required")]
    filled = 0
    for field in required:
        obj = card.get(field["key"])
        if (isinstance(obj, dict) and obj.get("status") == "reported"
                and field_text(obj) and obj.get("anchors")):
            filled += 1
    verified_anchors = len([1 for pid in table if pid in paragraphs])
    num_total = len(numbers)
    num_ok = len([1 for _p, _t, ok in numbers if ok])
    gaps = result.get("gaps") or []
    codes = {}
    for gap in gaps:
        if isinstance(gap, dict):
            codes[gap.get("code")] = codes.get(gap.get("code"), 0) + 1
    return {
        "sections_detected": len(detected),
        "sections_noted": len(noted),
        "section_coverage": fmt_rate(covered, len(detected)),
        "section_coverage_raw": [covered, len(detected)],
        "fields_required": len(required),
        "fields_filled": filled,
        "field_coverage": fmt_rate(filled, len(required)),
        "field_coverage_raw": [filled, len(required)],
        "notes_total": len(notes),
        "notes_anchored": len([n for n in notes if n.get("anchors")]),
        "anchors_total": len(table),
        "anchors_verified": verified_anchors,
        "anchor_verification": fmt_rate(verified_anchors, len(table)),
        "anchor_verification_raw": [verified_anchors, len(table)],
        "numbers_checked": num_total,
        "numbers_verified": num_ok,
        "number_fidelity": fmt_rate(num_ok, num_total),
        "number_fidelity_raw": [num_ok, num_total],
        "gaps_labeled": len(gaps),
        "gaps_by_code": codes,
        "knowledge_items": len(result.get("knowledge_items") or []),
        "knowledge_items_anchored": len([i for i in (result.get("knowledge_items") or [])
                                         if isinstance(i, dict) and i.get("anchors")]),
    }


def main(argv=None):
    utf8_stdout()
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--index", required=True, help="index.json from segment_paper.py")
    ap.add_argument("--result", required=True, help="result.json written by the agent")
    ap.add_argument("--resources", default=DEFAULT_RESOURCES)
    ap.add_argument("--json", default=None, help="write the full report here")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--max-list", type=int, default=25)
    args = ap.parse_args(argv)

    try:
        index = load_json(args.index)
        result = load_json(args.result)
    except (OSError, ValueError) as exc:
        sys.stderr.write("cannot read input: %s\n" % exc)
        return 2
    if not isinstance(result, dict):
        sys.stderr.write("result.json must be a JSON object\n")
        return 2

    schema = load_resource(args.resources, "note_schema.json", lambda: {"required": [], "properties": {}})
    field_cfg = load_resource(args.resources, "fields.json", minimal_fields)
    gap_cfg = load_resource(args.resources, "gap_codes.json", minimal_gap_codes)
    result["_field_cfg"] = field_cfg

    paragraphs, index_sections, figures = build_index_view(index)
    report = Report(result.get("case_id") or result.get("caseId") or "(missing)")

    check_top_level(report, result)
    check_schema(report, result, schema)
    table = check_sources(report, result, paragraphs, figures)
    check_anchor_coverage(report, result, table, paragraphs)
    numbers = []
    check_fields(report, result, field_cfg, paragraphs, table, numbers)
    gap_scopes = check_gaps(report, result, gap_cfg, index_sections)
    check_sections(report, result, index_sections, gap_scopes)
    check_knowledge(report, result, paragraphs)

    quality = recompute_quality(result, index, paragraphs, table)
    declared = result.get("quality") or {}
    drift = {k: (declared.get(k), v) for k, v in quality.items()
             if k in declared and declared.get(k) != v}
    if drift:
        report.warn("quality_drift", "quality",
                    "declared quality differs from recomputed: %s (use recomputed_quality)" % drift)
    metrics = compute_metrics(result, index, paragraphs, table, numbers)

    passed = not report.failures
    payload = {
        "case_id": report.case_id,
        "passed": passed,
        "failures": report.failures,
        "warnings": report.warnings,
        "checks": {k: "%d/%d" % (v[1], v[0]) for k, v in report.checks.items()},
        "metrics": metrics,
        "recomputed_quality": quality,
        "index": {"paragraphs": len(paragraphs), "sections": len(index_sections),
                  "figures": len(index.get("figures", []))},
    }
    if args.json:
        directory = os.path.dirname(os.path.abspath(args.json))
        if directory and not os.path.isdir(directory):
            os.makedirs(directory, exist_ok=True)
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=1)
            fh.write("\n")

    if not args.quiet:
        print("case %s | index: %d paragraphs, %d sections" % (
            report.case_id, len(paragraphs), len(index_sections)))
        print("checks: %s" % ", ".join("%s %s" % (k, v) for k, v in payload["checks"].items()))
        print("metrics: sections %s | fields %s | anchors %s | numbers %s | gaps %d" % (
            metrics["section_coverage"], metrics["field_coverage"],
            metrics["anchor_verification"], metrics["number_fidelity"],
            metrics["gaps_labeled"]))
        print("failures: %d" % len(report.failures))
        for failure in report.failures[:args.max_list]:
            print("  - [%s] %s: %s" % (failure["check"], failure["path"], failure["detail"]))
        print("warnings: %d" % len(report.warnings))
        for warning in report.warnings[:args.max_list]:
            print("  - [%s] %s: %s" % (warning["check"], warning["path"], warning["detail"]))
        print("result: %s" % ("PASS" if passed else "FAIL"))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
