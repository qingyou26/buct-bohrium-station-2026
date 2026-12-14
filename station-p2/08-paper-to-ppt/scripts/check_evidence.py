#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_evidence.py - page-level evidence QC for a deck plan or result.

Pure standard library. Checks that every slide has anchored evidence, that
figure/table references in the slide text are also declared in the evidence,
that referenced figures exist in the source index, that schematics are not used
as experimental data, and that numeric values and units on the slide are
supported by the quoted source text.

    python3 scripts/check_evidence.py --result /app/work/deck_plan.json \
        --source-index /app/work/source_index.json \
        --source-text /app/work/paper.txt \
        --json-out /app/work/evidence_report.json
    python3 scripts/check_evidence.py --result /app/output/result.json

Exit codes: 0 = pass, 1 = input/tool error, 2 = QC failures.
If the input looks like result.json, the summary is written to qc.evidence.
"""

import argparse
import json
import math
import re
import sys
import unicodedata
from pathlib import Path

# ---------------------------------------------------------------------------
# text helpers
# ---------------------------------------------------------------------------


def read_json(path):
    p = Path(path)
    if not p.exists():
        return None, "missing file"
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return json.loads(p.read_text(encoding=enc)), None
        except Exception as exc:
            last = exc
    return None, "not valid JSON: %s" % last


def read_text(path):
    p = Path(path)
    if not p.exists():
        return None
    for enc in ("utf-8-sig", "utf-8", "gb18030", "utf-16"):
        try:
            return p.read_text(encoding=enc)
        except Exception:
            continue
    return None


def norm_space(text):
    return re.sub(r"\s+", " ", str(text or "")).strip()


def norm_match(text):
    """Normalization used only for substring comparison, never for output."""
    s = unicodedata.normalize("NFKC", str(text or ""))
    s = s.replace("\u00ad", "")
    s = s.replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-")
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def is_empty(value):
    if value is None:
        return True
    if isinstance(value, (str, list, dict)) and len(value) == 0:
        return True
    return False


# ---------------------------------------------------------------------------
# figure / table / equation references
# ---------------------------------------------------------------------------

REF_PATTERNS = [
    ("figure", re.compile(r"(?:图|figure|fig\.?)\s*([0-9]+)\s*([a-zA-Z])?", re.I)),
    ("table", re.compile(r"(?:表|table|tab\.?)\s*([0-9]+)\s*([a-zA-Z])?", re.I)),
    ("equation", re.compile(r"(?:式|equation|eq\.?)\s*\(?\s*([0-9]+)\s*\)?", re.I)),
]


def canonical_ref(text, kind=None):
    """Return e.g. 'figure:2', 'table:1', 'equation:3' or None."""
    if text is None:
        return None
    raw = norm_match(text)
    if not raw:
        return None
    if kind:
        m = re.search(r"([0-9]+)", raw)
        if not m:
            return None
        k = {"figure": "figure", "fig": "figure", "table": "table",
             "tab": "table", "equation": "equation", "eq": "equation"}.get(str(kind).lower(), str(kind).lower())
        return "%s:%d" % (k, int(m.group(1)))
    for k, pat in REF_PATTERNS:
        m = pat.search(raw)
        if m:
            return "%s:%d" % (k, int(m.group(1)))
    return None


def refs_in_text(text):
    found = []
    for kind, pat in REF_PATTERNS:
        for m in pat.finditer(str(text or "")):
            found.append("%s:%d" % (kind, int(m.group(1))))
    return sorted(set(found), key=lambda s: (s.split(":")[0], int(s.split(":")[1])))


def locator_refs(locator):
    if not isinstance(locator, dict):
        return []
    out = []
    for key in ("figure", "table", "equation"):
        val = locator.get(key)
        if val not in (None, ""):
            ref = canonical_ref(val, key.rstrip("s"))
            if ref:
                out.append(ref)
    return out


# ---------------------------------------------------------------------------
# numeric tokens and units
# ---------------------------------------------------------------------------

# Ordered longest-first where a shorter unit is a prefix of a longer one.
_UNIT_ALTERNATIVES = [
    r"mAh\s*g(?:\s*[-−–]\s*1|/g)?",
    r"mAh\s*g[−–-]1",
    r"mAh\s*g\s*[-−–]\s*1",
    r"mAh\s*/\s*g",
    r"mAh\s+per\s+g",
    r"Wh\s*/\s*kg",
    r"Wh\s*/\s*L",
    r"mAh\s*/\s*cm2",
    r"mA\s*h",
    r"wt\s*%",
    r"at\s*%",
    r"vol\s*%",
    r"mol\s*%",
    r"cycle",
    r"cycles",
    r"samples?",
    r"times",
    r"次循环",
    r"rpm",
    r"ppm",
    r"ppb",
    r"kPa",
    r"MPa",
    r"GPa",
    r"Torr",
    r"ohm",
    r"kJ",
    r"MJ",
    r"eV",
    r"meV",
    r"keV",
    r"kHz",
    r"MHz",
    r"GHz",
    r"mV",
    r"kV",
    r"mAh",
    r"mWh",
    r"kWh",
    r"Wh",
    r"mW",
    r"kW",
    r"mA",
    r"µA",
    r"μA",
    r"uA",
    r"Ah",
    r"nm",
    r"µm",
    r"μm",
    r"um",
    r"mm",
    r"cm",
    r"kg",
    r"mg",
    r"µg",
    r"μg",
    r"ug",
    r"mL",
    r"ml",
    r"µL",
    r"μL",
    r"uL",
    r"mM",
    r"µM",
    r"μM",
    r"uM",
    r"mmol",
    r"mol",
    r"min",
    r"ms",
    r"Hz",
    r"bar",
    r"atm",
    r"°C",
    r"℃",
    r"%",
    r"‰",
    r"Å",
    r"Ω",
    r"次",
    r"圈",
    r"个",
    r"组",
    r"例",
    r"J",
    r"W",
    r"V",
    r"A",
    r"K",
    r"M",
    r"L",
    r"g",
    r"m",
    r"s",
    r"h",
    r"d",
    r"C",
]
_UNIT_PATTERN = "(?:" + "|".join(_UNIT_ALTERNATIVES) + ")(?![A-Za-z])"
NUM_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9./])"
    r"(?P<num>\d{1,3}(?:,\d{3})*(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(?![\d])"
    r"(?:(?P<space>\s*)(?P<unit>" + _UNIT_PATTERN + r"))?"
)

COUNT_UNITS = {
    "cycle", "cycles", "sample", "samples", "times", "次循环", "次", "圈",
    "个", "组", "例",
}

# canonical unit spellings (only for the units above)
_UNIT_CANON = {
    "%": "%", "‰": "‰", "wt%": "wt%", "at%": "at%", "vol%": "vol%", "mol%": "mol%",
    "℃": "°C", "°c": "°C", "°C": "°C",
    "µm": "um", "μm": "um", "um": "um", "µg": "ug", "μg": "ug", "ug": "ug",
    "µA": "uA", "μA": "uA", "uA": "uA", "µL": "uL", "μL": "uL", "uL": "uL",
    "µM": "uM", "μM": "uM", "uM": "uM",
    "mL": "mL", "ml": "mL", "kg": "kg", "mg": "mg", "g": "g", "L": "L",
    "Ω": "ohm", "ohm": "ohm", "Å": "angstrom",
    "mAh": "mAh", "mAh/g": "mAh/g", "mAh g-1": "mAh/g", "mAh g−1": "mAh/g",
    "mAh g⁻¹": "mAh/g", "mAh/g": "mAh/g",
    "min": "min", "h": "h", "hr": "h", "s": "s", "sec": "s", "ms": "ms",
    "d": "d", "day": "d", "days": "d",
    "rpm": "rpm", "ppm": "ppm", "ppb": "ppb",
    "M": "M", "mM": "mM", "mol": "mol", "mmol": "mmol",
    "J": "J", "kJ": "kJ", "MJ": "MJ", "W": "W", "mW": "mW", "kW": "kW",
    "Wh": "Wh", "mWh": "mWh", "kWh": "kWh", "Ah": "Ah",
    "V": "V", "mV": "mV", "kV": "kV", "A": "A", "mA": "mA", "uA": "uA",
    "K": "K", "Hz": "Hz", "kHz": "kHz", "MHz": "MHz", "GHz": "GHz",
    "Pa": "Pa", "kPa": "kPa", "MPa": "MPa", "GPa": "GPa", "bar": "bar",
    "atm": "atm", "Torr": "Torr", "eV": "eV", "meV": "meV", "keV": "keV",
    "nm": "nm", "um": "um", "mm": "mm", "cm": "cm", "m": "m",
    "Wh/kg": "Wh/kg", "Wh/L": "Wh/L", "mAh/cm2": "mAh/cm2",
    "mAh g-1": "mAh/g", "mAh g−1": "mAh/g",
    "C": "C",
}


def canon_unit(unit):
    if unit is None:
        return None
    u = norm_space(unit)
    if not u:
        return None
    if u in COUNT_UNITS:
        return "count"
    u2 = u.replace(" ", "")
    for key, val in _UNIT_CANON.items():
        if key.replace(" ", "").replace("⁺", "+") == u2.replace("⁺", "+"):
            return val
    if u in _UNIT_CANON:
        return _UNIT_CANON[u]
    low = u.lower()
    for key, val in _UNIT_CANON.items():
        if key.lower() == low:
            return val
    return u


def tokenize_numbers(text):
    """Return numeric tokens with a recognized unit (or none)."""
    out = []
    if not text:
        return out
    for m in NUM_TOKEN_RE.finditer(str(text)):
        raw_num = m.group("num")
        try:
            value = float(raw_num.replace(",", ""))
        except ValueError:
            continue
        unit = m.group("unit")
        out.append({
            "raw": norm_space(m.group(0)),
            "num_text": raw_num,
            "value": value,
            "unit": unit,
            "unit_canon": canon_unit(unit) if unit else None,
        })
    return out


def strip_non_result_numbers(text):
    """Remove page/section/figure/table/equation labels and citation years."""
    s = norm_match(text)
    if not s:
        return ""
    patterns = [
        r"(?:图|figure|fig\.?)\s*\(?\d+[a-zA-Z]?\)?",
        r"(?:表|table|tab\.?)\s*\(?\d+[a-zA-Z]?\)?",
        r"(?:式|equation|eq\.?)\s*\(?\d+\)?",
        r"§\s*\d+(?:\.\d+)*",
        r"(?:section|sec\.?)\s*\d+(?:\.\d+)*",
        r"第\s*\d+(?:\.\d+)*\s*(?:节|章|部分)",
        r"第\s*\d+\s*页",
        r"(?:pp?\.?)\s*\d+(?:\s*[-–]\s*\d+)?",
    ]
    for pat in patterns:
        s = re.sub(pat, " ", s, flags=re.I)
    return s


def number_matches(token, source_tokens):
    if token["unit_canon"] in (None, "count"):
        return any(abs(t["value"] - token["value"]) < 1e-12 for t in source_tokens)
    return any(
        abs(t["value"] - token["value"]) < 1e-12 and t["unit_canon"] == token["unit_canon"]
        for t in source_tokens
    )


def number_value_exists(token, source_tokens):
    return any(abs(t["value"] - token["value"]) < 1e-12 for t in source_tokens)


# ---------------------------------------------------------------------------
# slide text extraction
# ---------------------------------------------------------------------------


def bullets_texts(slide):
    out = []
    for item in slide.get("bullets") or []:
        if isinstance(item, str):
            out.append(item)
        elif isinstance(item, dict):
            out.append(str(item.get("text") or ""))
    return out


def slide_text_parts(slide):
    parts = [
        slide.get("title"),
        slide.get("claim"),
        slide.get("subtitle"),
    ]
    parts.extend(bullets_texts(slide))
    visual = slide.get("visual")
    if isinstance(visual, dict):
        parts.append(visual.get("caption"))
        parts.append(visual.get("alt_text"))
    table = slide.get("table")
    if isinstance(table, dict):
        parts.append(table.get("caption"))
        if isinstance(table.get("headers"), list):
            parts.extend(str(x) for x in table["headers"])
        for row in table.get("rows") or []:
            if isinstance(row, list):
                parts.extend(str(x) for x in row)
    parts.append(slide.get("source_line"))
    return [p for p in parts if p not in (None, "")]


def slide_notes(slide):
    return slide.get("notes") or slide.get("speaker_notes") or ""


# ---------------------------------------------------------------------------
# source index
# ---------------------------------------------------------------------------


def collect_index(index_doc):
    entries = {}
    if not isinstance(index_doc, dict):
        return entries
    for group, kind in (("figures", "figure"), ("tables", "table"), ("equations", "equation")):
        for item in index_doc.get(group) or []:
            if not isinstance(item, dict):
                continue
            entry_kind = str(item.get("type") or kind).lower().rstrip("s")
            if entry_kind in ("fig", "figure"):
                entry_kind = "figure"
            elif entry_kind in ("tab", "table"):
                entry_kind = "table"
            elif entry_kind in ("eq", "equation"):
                entry_kind = "equation"
            for candidate in (item.get("id"), item.get("label"), item.get("figure"), item.get("table")):
                ref = canonical_ref(candidate, entry_kind)
                if ref:
                    entries[ref] = item
                    break
            else:
                # Some indexes only give a number in "id": 2
                if str(item.get("id", "")).strip().isdigit():
                    entries["%s:%s" % (entry_kind, str(item["id"]).strip())] = item
    return entries


def index_group_kind(entry, ref):
    kind = str(entry.get("kind") or "").lower()
    if kind:
        return kind
    if ref.startswith("table:"):
        return "table"
    if ref.startswith("equation:"):
        return "equation"
    return "unknown"


NON_DATA_KINDS = {"schematic", "diagram", "conceptual", "illustration", "cartoon"}
DATA_KINDS = {"data", "plot", "curve", "spectrum", "micrograph", "photo", "image", "table", "fit"}
CITED_ORIGINS = {"cited", "external", "literature", "reference", "previous", "prior"}


# ---------------------------------------------------------------------------
# main checking
# ---------------------------------------------------------------------------


def add_failure(failures, code, detail, slide_id=None, severity="failure"):
    item = {"code": code, "detail": detail}
    if slide_id is not None:
        item["slide_id"] = slide_id
    item["severity"] = severity
    failures.append(item)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True,
                    help="result.json or deck_plan.json to inspect")
    ap.add_argument("--source-index", default=None,
                    help="source_index.json (figures/tables/numbers extracted from the paper)")
    ap.add_argument("--source-text", action="append", default=[],
                    help="verbatim extracted paper text; repeat for multiple files")
    ap.add_argument("--json-out", default=None)
    ap.add_argument("--no-update", action="store_true",
                    help="do not write qc.evidence into a result.json input")
    ap.add_argument("--check-notes-numbers", action="store_true",
                    help="also check numeric tokens in speaker notes (off by default)")
    args = ap.parse_args()

    doc, err = read_json(args.result)
    if doc is None or not isinstance(doc, dict):
        print("ERROR: cannot read", args.result, "-", err)
        return 1

    failures, warnings = [], []
    doc_path = Path(args.result)

    slides = doc.get("slides")
    if not isinstance(slides, list) or not slides:
        add_failure(failures, "no_slides", "slides[] is missing or empty")
        slides = []

    # --- doc kind -----------------------------------------------------------
    is_result = any(k in doc for k in ("evidence_map", "deck", "qc", "render_check"))
    doc_kind = "result" if is_result else "plan"

    # --- storyline ----------------------------------------------------------
    storyline = doc.get("storyline")
    if not isinstance(storyline, dict):
        add_failure(failures, "storyline_incomplete",
                    "storyline object is missing; extract problem/method/key evidence/conclusion/limitations")
    else:
        required_story = ("problem", "method", "key_evidence", "conclusion", "limitations")
        missing_story = [k for k in required_story if is_empty(storyline.get(k))]
        if missing_story:
            add_failure(failures, "storyline_incomplete",
                        "storyline missing: %s" % ", ".join(missing_story))

    # --- sources ------------------------------------------------------------
    sources = doc.get("sources") or []
    source_ids = set()
    if isinstance(sources, list):
        for i, s in enumerate(sources):
            if isinstance(s, dict):
                sid = s.get("source_id") or s.get("id")
                if sid:
                    source_ids.add(str(sid))
            else:
                add_failure(failures, "bad_source", "sources[%d] is not an object" % i)
    if not source_ids:
        warnings.append({"code": "no_sources_declared",
                         "detail": "sources[] declares no source_id; anchor source_id values cannot be checked"})

    # --- source index -------------------------------------------------------
    index_doc = None
    index_entries = {}
    if args.source_index:
        index_doc, ierr = read_json(args.source_index)
        if index_doc is None:
            add_failure(failures, "source_index_unreadable",
                        "%s: %s" % (args.source_index, ierr))
        else:
            index_entries = collect_index(index_doc)
            if not index_entries:
                warnings.append({"code": "source_index_empty",
                                 "detail": "source index has no figure/table/equation entries"})
    else:
        warnings.append({"code": "source_index_absent",
                         "detail": "no --source-index supplied; figure/table existence and schematic/data type were not checked"})

    # --- source text and numeric corpus ------------------------------------
    source_text_blobs = []
    for p in args.source_text:
        txt = read_text(p)
        if txt is None:
            add_failure(failures, "source_text_unreadable", "cannot read %s" % p)
        else:
            source_text_blobs.append(txt)
    # optional text path recorded in sources entries
    for s in sources if isinstance(sources, list) else []:
        if not isinstance(s, dict):
            continue
        for key in ("text_path", "extracted_text_path"):
            tp = s.get(key)
            if tp:
                p = Path(tp)
                if not p.is_absolute():
                    p = doc_path.parent / p
                txt = read_text(p)
                if txt is not None and str(p) not in args.source_text:
                    source_text_blobs.append(txt)

    global_source_tokens = []
    for blob in source_text_blobs:
        global_source_tokens.extend(tokenize_numbers(strip_non_result_numbers(blob)))
    index_numbers = []
    if isinstance(index_doc, dict):
        for n in index_doc.get("numbers") or []:
            if isinstance(n, str):
                index_numbers.extend(tokenize_numbers(n))
            elif isinstance(n, dict):
                if n.get("token") is not None:
                    index_numbers.extend(tokenize_numbers(str(n["token"])))
                elif n.get("value") is not None:
                    unit = n.get("unit")
                    index_numbers.extend(tokenize_numbers(str(n["value"]) + (" " + str(unit) if unit else "")))
    global_source_tokens.extend(index_numbers)
    source_text_used = bool(source_text_blobs)

    # slide-id uniqueness
    seen_ids = set()
    slide_ids_by_id = {}
    for i, slide in enumerate(slides):
        if not isinstance(slide, dict):
            add_failure(failures, "bad_slide", "slides[%d] is not an object" % i)
            continue
        sid = slide.get("slide_id")
        if is_empty(sid):
            sid = "SH%02d" % (i + 1)
            warnings.append({"code": "missing_slide_id",
                             "detail": "slides[%d] has no slide_id; treated as %s" % (i, sid)})
        sid = str(sid)
        if sid in seen_ids:
            add_failure(failures, "duplicate_slide_id", "slide_id %s is used more than once" % sid, sid)
        seen_ids.add(sid)
        slide_ids_by_id[sid] = slide

    # slide-level checks
    anchors_count = 0
    refs_checked = 0
    numbers_checked = 0
    referenced_figures = set()

    for i, slide in enumerate(slides):
        if not isinstance(slide, dict):
            continue
        sid = str(slide.get("slide_id") or ("SH%02d" % (i + 1)))
        if is_empty(slide.get("claim")):
            add_failure(failures, "missing_claim", "slide has no claim (one page = one claim)", sid)
        if is_empty(slide.get("title")):
            add_failure(failures, "missing_title", "slide has no title", sid)

        anchors = slide.get("evidence")
        if not isinstance(anchors, list) or not anchors:
            add_failure(failures, "slide_without_evidence",
                        "every slide must keep at least one source anchor", sid)
            anchors = []

        anchor_refs = set()
        slide_quote_blobs = []
        for j, a in enumerate(anchors):
            anchors_count += 1
            label = "evidence[%d]" % j
            if not isinstance(a, dict):
                add_failure(failures, "bad_anchor", label + " is not an object", sid)
                continue
            if is_empty(a.get("source_id")):
                add_failure(failures, "anchor_missing_source_id", label + " has no source_id", sid)
            elif source_ids and str(a.get("source_id")) not in source_ids:
                add_failure(failures, "unknown_source_id",
                            "%s source_id %r is not declared in sources[]" % (label, a.get("source_id")), sid)
            loc = a.get("locator")
            if not isinstance(loc, dict):
                add_failure(failures, "anchor_missing_locator", label + " has no locator object", sid)
                loc = {}
            if not any(loc.get(k) not in (None, "") for k in
                       ("page", "section", "paragraph", "line", "block", "slide",
                        "figure", "table", "equation")):
                add_failure(failures, "locator_empty",
                            label + " locator has no page/section/figure/table/equation", sid)
            if loc and loc.get("page") in (None, "") and loc.get("section") in (None, ""):
                warnings.append({"code": "locator_without_page_or_section",
                                 "slide_id": sid, "detail": label + " locator has no page or section"})
            quote = a.get("quote")
            if is_empty(quote):
                add_failure(failures, "anchor_missing_quote", label + " has no verbatim quote", sid)
            else:
                quote = str(quote)
                slide_quote_blobs.append(quote)
                if len(norm_match(quote)) < 4:
                    add_failure(failures, "quote_too_short", label + " quote is shorter than 4 characters", sid)
            role = a.get("role")
            if is_empty(role):
                add_failure(failures, "anchor_missing_role", label + " has no role", sid)
            elif str(role).lower() not in {
                "data", "schematic", "method", "text", "metadata", "caption",
                "limitation", "backup", "cited", "conclusion", "definition",
            }:
                warnings.append({"code": "unknown_role", "slide_id": sid,
                                 "detail": "%s role=%r is not in the documented vocabulary" % (label, role)})
            attribution = a.get("attribution")
            if is_empty(attribution):
                add_failure(failures, "anchor_missing_attribution", label + " has no attribution (own/cited)", sid)
            elif str(attribution).lower() not in ("own", "cited", "secondary"):
                add_failure(failures, "unknown_attribution",
                            "%s attribution=%r is not own/cited/secondary" % (label, attribution), sid)

            refs = locator_refs(loc)
            anchor_refs.update(refs)
            for ref in refs:
                referenced_figures.add(ref)
                entry = index_entries.get(ref)
                if index_entries and entry is None:
                    add_failure(failures, "unknown_figure_or_table",
                                "%s references %s, which is not in source index" % (label, ref), sid)
                    continue
                if entry is not None:
                    kind = index_group_kind(entry, ref)
                    origin = str(entry.get("origin") or entry.get("source") or "own").lower()
                    if kind in NON_DATA_KINDS and str(role or "").lower() == "data":
                        add_failure(failures, "schematic_used_as_data",
                                    "%s has role=data but %s is a %s, not experimental data" % (label, ref, kind), sid)
                    if origin in CITED_ORIGINS and str(attribution or "").lower() != "cited":
                        add_failure(failures, "cited_figure_attributed_own",
                                    "%s references cited figure %s but attribution=%r" %
                                    (label, ref, attribution), sid)

            # quote must be verbatim in the supplied text when we have it
            if source_text_blobs and quote:
                corpus = " ".join(norm_match(b) for b in source_text_blobs)
                if norm_match(quote) not in corpus:
                    add_failure(failures, "quote_not_in_source",
                                "%s quote not found verbatim in supplied source text" % label, sid)

        # visible references must be anchored on this slide
        visible_texts = slide_text_parts(slide)
        visible_refs = set()
        for txt in visible_texts:
            visible_refs.update(refs_in_text(txt))
        refs_checked += len(visible_refs)
        for ref in sorted(visible_refs - anchor_refs):
            add_failure(failures, "ref_not_in_anchor",
                        "slide text references %s but evidence[] does not anchor it" % ref, sid)
        for ref in sorted(visible_refs):
            if index_entries and ref not in index_entries:
                add_failure(failures, "unknown_figure_or_table",
                            "slide text references %s, which is not in source index" % ref, sid)

        # optional visual/table provenance
        for key in ("visual", "table"):
            block = slide.get(key)
            if not isinstance(block, dict):
                continue
            source_ref = block.get("source_ref")
            if source_ref in (None, ""):
                continue
            ref = canonical_ref(source_ref)
            if not ref:
                add_failure(failures, "bad_source_ref",
                            "%s.source_ref %r is not a figure/table reference" % (key, source_ref), sid)
                continue
            if ref not in anchor_refs:
                add_failure(failures, "visual_not_in_evidence",
                            "%s.source_ref=%s is not anchored in evidence[]" % (key, ref), sid)
            entry = index_entries.get(ref)
            if index_entries and entry is None:
                add_failure(failures, "unknown_figure_or_table",
                            "%s.source_ref=%s is not in source index" % (key, ref), sid)
            if entry is not None:
                kind = index_group_kind(entry, ref)
                origin = str(entry.get("origin") or entry.get("source") or "own").lower()
                vkind = str(block.get("kind") or "").lower()
                if key == "visual" and vkind == "data" and kind in NON_DATA_KINDS:
                    add_failure(failures, "schematic_presented_as_data",
                                "visual.source_ref=%s is a %s but visual.kind=data" % (ref, kind), sid)
                if key == "visual" and vkind == "schematic" and kind in DATA_KINDS:
                    warnings.append({"code": "visual_kind_understated", "slide_id": sid,
                                     "detail": "source %s is %s but visual.kind=schematic" % (ref, kind)})
                if origin in CITED_ORIGINS:
                    # visual/table blocks do not carry attribution in v1; make the
                    # cited origin visible so the slide author fixes the anchor.
                    warnings.append({"code": "cited_visual_needs_attribution", "slide_id": sid,
                                     "detail": "%s.source_ref=%s comes from a cited source; "
                                               "make attribution explicit in the slide and notes" % (key, ref)})

        # numeric checks
        slide_quote_tokens = []
        for q in slide_quote_blobs:
            slide_quote_tokens.extend(tokenize_numbers(strip_non_result_numbers(q)))
        local_tokens = []
        for txt in visible_texts:
            cleaned = strip_non_result_numbers(txt)
            local_tokens.extend(tokenize_numbers(cleaned))
        for tok in local_tokens:
            # skip bare years
            if tok["unit_canon"] is None and re.fullmatch(r"(19|20)\d{2}", tok["num_text"]):
                continue
            numbers_checked += 1
            if not number_matches(tok, global_source_tokens):
                if number_value_exists(tok, global_source_tokens):
                    add_failure(failures, "unit_mismatch",
                                "number %s appears in the source but with a different unit" % tok["raw"], sid)
                else:
                    add_failure(failures, "number_not_supported",
                                "number %s on the slide is not supported by supplied source text/quotes" % tok["raw"], sid)
            elif not number_matches(tok, slide_quote_tokens):
                warnings.append({"code": "number_not_in_slide_quotes", "slide_id": sid,
                                 "detail": "%s is supported by the paper corpus but not by this slide's quotes" % tok["raw"]})

        if args.check_notes_numbers:
            for txt in (slide_notes(slide) if isinstance(slide_notes(slide), str) else [slide_notes(slide)]):
                for tok in tokenize_numbers(strip_non_result_numbers(txt)):
                    if tok["unit_canon"] is None and re.fullmatch(r"(19|20)\d{2}", tok["num_text"]):
                        continue
                    numbers_checked += 1
                    if not number_matches(tok, global_source_tokens):
                        add_failure(failures, "notes_number_not_supported",
                                    "number %s in speaker notes is not supported" % tok["raw"], sid)

    # --- evidence_map consistency (result only) -----------------------------
    if is_result:
        emap = doc.get("evidence_map")
        if not isinstance(emap, list) or not emap:
            add_failure(failures, "evidence_map_missing",
                        "result has no evidence_map[]; project slides[].evidence into it")
        else:
            by_id = {}
            for i, entry in enumerate(emap):
                if not isinstance(entry, dict):
                    add_failure(failures, "bad_evidence_map_entry", "evidence_map[%d] is not an object" % i)
                    continue
                sid = entry.get("slide_id")
                if not sid:
                    add_failure(failures, "bad_evidence_map_entry", "evidence_map[%d] has no slide_id" % i)
                    continue
                if sid in by_id:
                    add_failure(failures, "duplicate_evidence_map_entry",
                                "evidence_map has duplicate slide_id %s" % sid)
                by_id[str(sid)] = entry
            for sid, slide in slide_ids_by_id.items():
                entry = by_id.get(sid)
                if entry is None:
                    add_failure(failures, "evidence_map_missing_slide",
                                "evidence_map has no entry for slide %s" % sid, sid)
                    continue
                locators = entry.get("locators")
                if locators != slide.get("evidence"):
                    add_failure(failures, "evidence_map_mismatch",
                                "evidence_map.locators differs from slides[].evidence", sid)
                if entry.get("claim") is not None and entry.get("claim") != slide.get("claim"):
                    add_failure(failures, "evidence_map_mismatch",
                                "evidence_map.claim differs from slides[].claim", sid)
            for sid in by_id:
                if sid not in slide_ids_by_id:
                    add_failure(failures, "evidence_map_unknown_slide",
                                "evidence_map references unknown slide_id %s" % sid)

    # --- report -------------------------------------------------------------
    failures.sort(key=lambda x: (str(x.get("slide_id") or ""), x["code"], x["detail"]))
    report = {
        "schema": "paper2ppt-evidence-report/1",
        "checked_file": str(doc_path),
        "doc_kind": doc_kind,
        "slide_count": len(slides),
        "anchor_count": anchors_count,
        "ref_count": refs_checked,
        "numbers_checked": numbers_checked,
        "source_index_used": bool(args.source_index),
        "source_index_entries": len(index_entries),
        "source_text_files": args.source_text,
        "source_text_used": source_text_used,
        "index_numbers_used": len(index_numbers),
        "referenced_figures": sorted(referenced_figures),
        "failures": failures,
        "warnings": warnings,
        "verdict": "fail" if failures else "pass",
    }

    if args.json_out:
        p = Path(args.json_out)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if is_result and not args.no_update:
        result = doc
        qc = result.get("qc")
        if not isinstance(qc, dict):
            qc = {}
            result["qc"] = qc
        qc["evidence"] = {
            "verdict": report["verdict"],
            "slides_checked": len(slides),
            "anchors_checked": anchors_count,
            "refs_checked": refs_checked,
            "numbers_checked": numbers_checked,
            "source_index_used": report["source_index_used"],
            "source_text_used": report["source_text_used"],
            "failure_count": len(failures),
            "warning_count": len(warnings),
            "failure_codes": sorted({f["code"] for f in failures}),
        }
        doc_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print("checked:", doc_path, "as", doc_kind)
    print("slides:", len(slides), "anchors:", anchors_count, "refs:", refs_checked,
          "numbers:", numbers_checked)
    print("source index entries:", len(index_entries), "| source text used:", source_text_used)
    if failures:
        print("FAILURES (%d):" % len(failures))
        for f in failures:
            print("  [%s] %s%s" % (f["code"], (f.get("slide_id") + ": ") if f.get("slide_id") else "", f["detail"]))
    if warnings:
        print("warnings (%d):" % len(warnings))
        for w in warnings[:30]:
            print("  [%s]%s %s" % (w["code"], (" " + w["slide_id"] + ":") if w.get("slide_id") else "", w["detail"]))
        if len(warnings) > 30:
            print("  ... %d more warnings" % (len(warnings) - 30))
    print("VERDICT:", report["verdict"])
    if report["verdict"] == "fail":
        print("Fix the failures; do not delete slides or anchors just to silence a check.")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
