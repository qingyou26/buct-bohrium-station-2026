#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pdf_structure.py — turn a PDF into a page-anchored structural record.

Pipeline (all deterministic, no third-party packages):

    pdftext.extract          text runs + rules + rects + image boxes per page
      -> build_lines         merge runs into visual lines (baseline + gap aware)
      -> find_table_regions  horizontal/vertical rule grids, before anything else
      -> detect_gutters      vertical white corridors = column boundaries
      -> order_lines         spanning elements flush a band; inside a band the
                             left column is read before the right one
      -> segment_blocks      line -> paragraph/heading/caption/... using size,
                             leading, indentation and heading shape
      -> classify            title / authors / abstract / headings / captions /
                             equations / references / header / footer / footnote
      -> ids                 p<page>-b<order>, p<page>-t<n>, p<page>-m<n>
      -> missing             image-only regions, filled boxes, empty pages

Usage:
    python3 scripts/pdf_structure.py paper.pdf --out result.json
    python3 scripts/pdf_structure.py --case /input/case.json --out /app/output/result.json

Exit codes: 0 analysed (status ok/partial), 3 unreadable, 2 usage/IO error.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pdftext  # noqa: E402

# --------------------------------------------------------------------------
# constants
# --------------------------------------------------------------------------

SECTION_WORDS = {
    "abstract", "summary", "introduction", "background", "related work",
    "methods", "method", "materials and methods", "experimental",
    "experimental section", "results", "results and discussion", "discussion",
    "conclusion", "conclusions", "outlook", "acknowledgements",
    "acknowledgments", "references", "bibliography", "literature cited",
    "appendix", "supplementary information", "supporting information",
    "author contributions", "conflict of interest", "data availability",
    "摘要", "引言", "前言", "方法", "结果", "讨论", "结论", "参考文献", "致谢",
}

HEADING_NUM_RE = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){0,3})\.?\s+(\S.*)$")
HEADING_ROMAN_RE = re.compile(r"^([IVXLC]{1,6})\.\s+(\S.*)$")
HEADING_LETTER_RE = re.compile(r"^([A-Z])\.\s+(\S.*)$")
CAPTION_RE = re.compile(r"^(Fig(?:ure)?|Table|Scheme|Chart|Algorithm|Listing)\.?\s*"
                        r"([0-9]{1,3}|[IVXLC]{1,6})[A-Za-z]?\s*[:.|]?\s*(.*)$", re.I)
EQNUM_TAIL_RE = re.compile(r"[\(\[]\s*(\d{1,3})\s*[\)\]]\s*$")
PAGENUM_RE = re.compile(r"^(?:page\s*)?(\d{1,4})(?:\s*(?:/|of)\s*\d{1,4})?$", re.I)
REF_MARK_RE = re.compile(r"^\s*(?:\[(\d{1,3})\]|(\d{1,3})\.)\s+")
MATH_CHARS = set("=<>≤≥±∓×÷∑∫√∂∞≈≠→←↔αβγδεζηθικλμνξοπρστυφχψωΓΔΘΛΞΠΣΦΨΩ·")
TERMINATORS = (".", "!", "?", ":", "。", "！", "？", "：")


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------


def norm_ws(text):
    return re.sub(r"\s+", " ", text).strip()


def norm_key(text):
    """Normalise a line for cross-page repetition tests (digits -> #)."""
    return re.sub(r"\d+", "#", norm_ws(text).lower())


def median(values, default=0.0):
    values = sorted(v for v in values if v is not None)
    if not values:
        return default
    mid = len(values) // 2
    if len(values) % 2:
        return float(values[mid])
    return (values[mid - 1] + values[mid]) / 2.0


def clamp(value, lo, hi):
    return max(lo, min(hi, value))


# --------------------------------------------------------------------------
# 1. visual lines
# --------------------------------------------------------------------------


def build_lines(page):
    """Merge text runs that share a baseline into visual lines.

    Two runs join only when the horizontal gap is smaller than what a word
    space can explain; a bigger gap (a table column, an equation number set
    flush right) starts a new line fragment even on the same baseline.
    """
    spans = [s for s in page.get("spans", []) if s.get("text", "").strip()]
    spans.sort(key=lambda s: (-s["y"], s["x"]))
    lines = []
    for span in spans:
        target = None
        for line in reversed(lines[-8:]):
            tol = max(1.3, 0.28 * max(line["size"], span["size"]))
            if abs(line["y"] - span["y"]) > tol:
                continue
            gap = span["x"] - line["x1"]
            limit = max(3.5, 0.55 * max(line["size"], span["size"]))
            if -max(2.0, 0.25 * line["size"]) <= gap <= limit:
                target = line
                break
        if target is None:
            lines.append({
                "y": span["y"], "x0": span["x"], "x1": span["x"] + span["w"],
                "size": span["size"], "spans": [span], "font": span["font"],
            })
        else:
            gap = span["x"] - target["x1"]
            joiner = " " if gap > 0.18 * max(target["size"], span["size"]) else ""
            if target["spans"] and (target["spans"][-1]["text"].endswith(" ")
                                    or span["text"].startswith(" ")):
                joiner = ""
            target["spans"].append(span)
            target["x1"] = max(target["x1"], span["x"] + span["w"])
            target["size"] = max(target["size"], span["size"])
            target["text"] = (target.get("text", "") + joiner + span["text"]).strip()
        if "text" not in lines[-1] and target is None:
            pass
    for line in lines:
        if "text" not in line:
            line["text"] = " ".join(s["text"] for s in line["spans"]).strip()
    return [ln for ln in lines if ln["text"]]


def page_char_count(page):
    return sum(len(s.get("text", "").strip()) for s in page.get("spans", []))


# --------------------------------------------------------------------------
# 2. rule grids
# --------------------------------------------------------------------------


def _h_rules(page):
    out = []
    for r in page.get("rules", []):
        if abs(r["y1"] - r["y2"]) <= 0.8 and abs(r["x2"] - r["x1"]) >= 25:
            out.append({"y": (r["y1"] + r["y2"]) / 2.0,
                        "x0": min(r["x1"], r["x2"]), "x1": max(r["x1"], r["x2"])})
    return out


def _v_rules(page):
    out = []
    for r in page.get("rules", []):
        if abs(r["x1"] - r["x2"]) <= 0.8 and abs(r["y2"] - r["y1"]) >= 8:
            out.append({"x": (r["x1"] + r["x2"]) / 2.0,
                        "y0": min(r["y1"], r["y2"]), "y1": max(r["y1"], r["y2"])})
    return out


def find_table_regions(page):
    """Group stacked horizontal rules into table regions (grid or rule-only)."""
    hs = _h_rules(page)
    if len(hs) < 2:
        return []
    hs.sort(key=lambda r: -r["y"])
    levels = []
    for r in hs:
        if levels and abs(levels[-1]["y"] - r["y"]) <= 2.0:
            levels[-1]["x0"] = min(levels[-1]["x0"], r["x0"])
            levels[-1]["x1"] = max(levels[-1]["x1"], r["x1"])
        else:
            levels.append({"y": r["y"], "x0": r["x0"], "x1": r["x1"]})
    groups, cur = [], [levels[0]]
    for lv in levels[1:]:
        prev = cur[-1]
        overlap = min(prev["x1"], lv["x1"]) - max(prev["x0"], lv["x0"])
        width = min(prev["x1"] - prev["x0"], lv["x1"] - lv["x0"])
        if (prev["y"] - lv["y"]) <= 48 and width > 0 and overlap >= 0.55 * width:
            cur.append(lv)
        else:
            groups.append(cur)
            cur = [lv]
    groups.append(cur)

    regions = []
    vs = _v_rules(page)
    for group in groups:
        if len(group) < 2:
            continue
        top, bottom = group[0]["y"], group[-1]["y"]
        x0 = min(g["x0"] for g in group)
        x1 = max(g["x1"] for g in group)
        if (x1 - x0) < 40 or (top - bottom) < 8:
            continue
        verts = sorted({round(v["x"], 1) for v in vs
                        if x0 - 3 <= v["x"] <= x1 + 3
                        and v["y0"] >= bottom - 4 and v["y1"] <= top + 4})
        regions.append({
            "page": page["page"],
            "top": round(top, 2), "bottom": round(bottom, 2),
            "x0": round(x0, 2), "x1": round(x1, 2),
            "row_lines": [round(g["y"], 2) for g in group],
            "col_lines": verts,
            "n_rows": len(group) - 1,
            "n_cols": max(1, len(verts) - 1),
            "has_grid": len(verts) >= 3,
        })
    return regions


def _point_in_box(x, y, box, pad=2.0):
    x1 = box.get("x1_eff", box["x1"]) if isinstance(box, dict) else box["x1"]
    return (box["x0"] - pad <= x <= x1 + pad
            and box["bottom"] - pad <= y <= box["top"] + pad)


def _table_cap(page, region, gutters=()):
    """Right-hand limit of a table's cell text: the next column gutter."""
    cap = region["x1"] + 160.0
    for g0, g1 in gutters:
        if region["x1"] <= g0 + 2:
            return g0 - 2.0
        if region["x0"] <= g0 and region["x1"] >= g1:
            return page["width"]  # the table spans the gutter
    return cap


# --------------------------------------------------------------------------
# 3. column detection
# --------------------------------------------------------------------------


def detect_gutters(lines, page, exclude_boxes=()):
    """Return vertical corridors that no body text crosses.

    Only lines narrower than 86 % of the page contribute evidence, so a
    full-width title or abstract line does not hide the gutter.  Lines inside
    a known table region are ignored: table cells would otherwise fill the
    corridor.
    """
    if not lines:
        return []
    text_x0 = min(ln["x0"] for ln in lines)
    text_x1 = max(ln["x1"] for ln in lines)
    text_width = max(1.0, text_x1 - text_x0)
    body = []
    for ln in lines:
        if (ln["x1"] - ln["x0"]) >= 0.60 * text_width:
            continue  # a full-measure line hides the gutter by construction
        if CAPTION_RE.match(norm_ws(ln["text"])):
            continue  # a wide caption is not body-column evidence
        cx = (ln["x0"] + ln["x1"]) / 2.0
        if any(_point_in_box(cx, ln["y"], b, pad=6) for b in exclude_boxes):
            continue
        body.append(ln)
    if len(body) < 6:
        return []
    xmin = min(ln["x0"] for ln in lines)
    xmax = max(ln["x1"] for ln in lines)
    n = max(1, int(xmax - xmin) + 1)
    covered = bytearray(n)
    for ln in body:
        a = clamp(int(ln["x0"] - xmin), 0, n - 1)
        b = clamp(int(ln["x1"] - xmin), 0, n - 1)
        for i in range(a, b + 1):
            covered[i] = 1
    corridors = []
    i = 0
    while i < n:
        if covered[i]:
            i += 1
            continue
        j = i
        while j + 1 < n and not covered[j + 1]:
            j += 1
        g0, g1 = xmin + i, xmin + j
        if (g1 - g0) >= max(9.0, 0.022 * page["width"]):
            left = [ln for ln in body if ln["x1"] <= g0 + 1.0]
            right = [ln for ln in body if ln["x0"] >= g1 - 1.0]
            if len(left) < 3 or len(right) < 3:
                i = j + 1
                continue
            # the corridor must actually separate two columns, not just short
            # lines: the text on both sides must be vertically interleaved
            # (same baselines) or overlap over a substantial height (tables).
            paired = sum(1 for l in left
                         if any(abs(l["y"] - r["y"]) <= max(2.0, 0.35 * max(l["size"], r["size"]))
                                for r in right))
            lo = max(min(l["y"] for l in left), min(r["y"] for r in right))
            hi = min(max(l["y"] for l in left), max(r["y"] for r in right))
            span_y = max(l["y"] for l in left) - min(l["y"] for l in left)
            overlap = max(0.0, hi - lo) / span_y if span_y > 0 else 0.0
            interior = (g0 > text_x0 + 0.18 * text_width
                        and g1 < text_x1 - 0.18 * text_width)
            if paired >= 4 or (interior and overlap >= 0.30
                               and len(left) >= 3 and len(right) >= 3):
                corridors.append((round(g0, 2), round(g1, 2)))
        i = j + 1
    # keep at most two gutters (three columns), widest first, then restore order
    corridors.sort(key=lambda g: -(g[1] - g[0]))
    corridors = sorted(corridors[:2])
    return corridors


def assign_columns(lines, gutters, width=0.0):
    for ln in lines:
        ln["spanning"] = False
        for g0, g1 in gutters:
            if ln["x0"] < g0 - 6 and ln["x1"] > g1 + 6:
                ln["spanning"] = True
                break
        if ln["spanning"]:
            ln["col"] = "span"
        else:
            centre = (ln["x0"] + ln["x1"]) / 2.0
            ln["col"] = sum(1 for _, g1 in gutters if centre > g1)


def merge_equation_fragments(lines, gutters):
    """Re-join a display formula and its flush-right ``(n)`` tag.

    Line building splits them because the gap is wider than a word space, but
    the field ``(1)`` is part of the same structural element.
    """
    lines = sorted(lines, key=lambda l: (-l["y"], l["x0"]))
    out = []
    i = 0
    while i < len(lines):
        ln = lines[i]
        if (i + 1 < len(lines) and not ln["spanning"]):
            nxt = lines[i + 1]
            same_base = abs(ln["y"] - nxt["y"]) <= 1.6
            gap = nxt["x0"] - ln["x1"]
            cross = any(ln["x1"] <= g0 + 1 and nxt["x0"] >= g1 - 1 for g0, g1 in gutters)
            if (same_base and 0 <= gap <= 130 and not cross
                    and ln["col"] == nxt["col"] and EQNUM_TAIL_RE.match(nxt["text"].strip())):
                ln["spans"].extend(nxt["spans"])
                ln["text"] = norm_ws(ln["text"] + " " + nxt["text"])
                ln["x1"] = max(ln["x1"], nxt["x1"])
                i += 1
        out.append(ln)
        i += 1
    return out


def order_lines(lines, gutters):
    """Reading order: spanning elements bound bands, columns read left to right."""
    assign_columns(lines, gutters, gutters[-1][1] if gutters else 0)
    ordered = []

    def flush(band):
        if not band:
            return
        by_col = {}
        for ln in band:
            by_col.setdefault(ln["col"], []).append(ln)
        for col in sorted(by_col, key=lambda c: (str(c))):
            for ln in sorted(by_col[col], key=lambda l: -l["y"]):
                ordered.append(ln)

    band = []
    for ln in sorted(lines, key=lambda l: (-l["y"], l["x0"])):
        if ln["spanning"]:
            flush(band)
            band = []
            ordered.append(ln)
        else:
            band.append(ln)
    flush(band)
    for i, ln in enumerate(ordered):
        ln["order"] = i
    return ordered


# --------------------------------------------------------------------------
# 4. header / footer / footnote zones
# --------------------------------------------------------------------------


def detect_margins(pages, page_lines):
    """Flag running heads, footers and page numbers, using repetition + zone."""
    n = len(pages)
    candidates = []
    for page, lines in zip(pages, page_lines):
        h = page["height"]
        top_zone = h - max(38.0, 0.06 * h)
        bottom_zone = max(38.0, 0.065 * h)
        for ln in lines:
            zone = None
            if ln["y"] >= top_zone:
                zone = "header"
            elif ln["y"] <= bottom_zone:
                zone = "footer"
            if zone:
                candidates.append((zone, ln))
    counts = Counter()
    for zone, ln in candidates:
        counts[(zone, norm_key(ln["text"]))] += 1
    flagged = {}
    for zone, ln in candidates:
        text = norm_ws(ln["text"])
        if not text:
            continue
        key = norm_key(text)
        repeated = counts[(zone, key)] >= max(2, int(0.5 * n))
        pagenum = bool(PAGENUM_RE.match(text)) or bool(
            re.match(r"^(?:page|p\.)\s*\d+", text, re.I))
        is_caption = bool(CAPTION_RE.match(text))
        if is_caption and zone == "header":
            continue
        if repeated or pagenum:
            flagged[id(ln)] = {"zone": zone, "repeated": repeated, "pagenum": pagenum,
                               "text": text, "page": page["page"], "y": ln["y"]}
    return flagged


# --------------------------------------------------------------------------
# 5. block segmentation
# --------------------------------------------------------------------------


def _heading_shape(text, size, body_size):
    """Cheap but explicit heading test; returns (bool, number, title)."""
    t = norm_ws(text)
    if not t or len(t) > 140:
        return False, None, t
    low = t.lower().rstrip(":")
    if low in SECTION_WORDS:
        return True, None, t
    m = HEADING_NUM_RE.match(t)
    if m and size >= body_size + 0.3 and len(t) <= 110:
        return True, m.group(1), t
    m = HEADING_ROMAN_RE.match(t) or HEADING_LETTER_RE.match(t)
    if m and size >= body_size + 0.5 and len(t) <= 110:
        return True, m.group(1), t
    letters = [c for c in t if c.isalpha()]
    if (size >= body_size + 0.9 and len(t) <= 100
            and letters and sum(1 for c in letters if c.isupper()) / len(letters) >= 0.5):
        return True, None, t
    return False, None, t


def _looks_like_heading_start(ln, body_size):
    ok, _, _ = _heading_shape(ln["text"], ln["size"], body_size)
    if ok:
        return True
    if CAPTION_RE.match(norm_ws(ln["text"])):
        return True
    if len(norm_ws(ln["text"])) <= 60 and ln["size"] >= body_size + 1.2:
        return True
    return False


def segment_blocks(ordered, page, table_regions, body_size, dehyphenate=True):
    """Merge consecutive ordered lines into blocks."""
    blocks = []
    table_lines = 0
    for ln in ordered:
        if any(_point_in_box((ln["x0"] + ln["x1"]) / 2.0, ln["y"], tr, pad=1.5)
               for tr in table_regions):
            table_lines += 1
            continue
        prev = blocks[-1] if blocks else None
        join = False
        if prev is not None:
            size = max(prev["size"], ln["size"])
            gap = prev["y_bottom"] - ln["y"]
            same_col = prev["col"] == ln["col"]
            same_size = abs(prev["size"] - ln["size"]) <= 0.9
            lead_ok = -0.75 <= gap <= size * 1.38 + 0.6
            indented = (ln["x0"] - prev["x_left"]) > max(6.0, 1.05 * ln["size"])
            big_same = (size >= body_size + 2.0 and prev["size"] >= body_size + 2.0
                        and not HEADING_NUM_RE.match(prev["text"])
                        and not HEADING_NUM_RE.match(ln["text"]))
            # a full-measure block (title/abstract) can absorb its short last line
            span_ok = prev["col"] == "span"
            if (same_size and lead_ok and not indented and prev["mergeable"]
                    and ((same_col and not _looks_like_heading_start(ln, body_size)
                          and not prev["heading_stop"])
                         or (span_ok and not _looks_like_heading_start(ln, body_size))
                         or big_same)):
                join = True
        if join:
            prev["lines"].append(ln)
            prev["y_bottom"] = ln["y"]
            prev["x1"] = max(prev["x1"], ln["x1"])
            prev["x_left"] = min(prev["x_left"], ln["x0"])
            prev["text"] = _join_lines(prev["lines"], dehyphenate)
        else:
            block = {
                "page": page["page"], "col": ln["col"],
                "y_top": ln["y"], "y_bottom": ln["y"],
                "x0": ln["x0"], "x1": ln["x1"], "x_left": ln["x0"],
                "size": ln["size"], "lines": [ln],
                "text": _join_lines([ln], dehyphenate),
                "mergeable": True, "heading_stop": _looks_like_heading_start(ln, body_size),
                "flags": [],
            }
            blocks.append(block)
    return blocks, table_lines


def _join_lines(lines, dehyphenate=True):
    text = ""
    for ln in lines:
        piece = ln["text"].strip()
        if not piece:
            continue
        if not text:
            text = piece
            continue
        if dehyphenate and re.search(r"[A-Za-z]-$", text) and piece[:1].islower():
            text = text[:-1] + piece
        else:
            text = text + " " + piece
    return norm_ws(text)


# --------------------------------------------------------------------------
# 6. classification
# --------------------------------------------------------------------------


CAPTION_VERBS = ("shows", "show", "summarises", "summarizes", "lists", "list",
                 "reports", "report", "compares", "compare", "presents", "present",
                 "gives", "give", "indicates", "indicate")


def _caption_kind(text, size, body_size):
    """Separate a real caption from a body sentence that starts with 'Table 1 ...'."""
    m = CAPTION_RE.match(text)
    if not m:
        return None
    rest = (m.group(3) or "").strip()
    if len(text) > 160:
        return None
    words = re.findall(r"[A-Za-z]+", rest)
    if words and words[0].lower() in CAPTION_VERBS:
        return None  # "Table 1 summarises the ..." is prose, not a caption
    if rest and rest[:1].islower() and len(words) > 6 and size >= body_size:
        return None
    return "caption"


def classify(blocks, body_size, margin_flags, page, ref_started):
    """Assign ``kind`` and section role to every block, in reading order."""
    for idx, block in enumerate(blocks):
        block.setdefault("kind", None)
        text = block["text"]
        size = block["size"]
        first = block["lines"][0]
        flag = margin_flags.get(id(first))
        kind = None
        if flag:
            kind = flag["zone"]
            block["flags"].append("margin_zone")
        elif ref_started["on"]:
            kind = "reference"
        elif _caption_kind(text, size, body_size):
            kind = "caption"
        elif EQNUM_TAIL_RE.search(text) and _is_equation(text, first, page):
            kind = "equation"
        elif text.lower().startswith(("abstract", "摘要")):
            kind = "abstract"
        elif text.lower().startswith(("keywords", "key words", "关键词")):
            kind = "keywords"
        elif _heading_shape(text, size, body_size)[0]:
            kind = "heading"
        elif (size <= body_size * 0.95 and re.match(r"^[A-Z][A-Za-z0-9/().·\- ]{0,18}:\s", text)):
            kind = "note"  # table/figure abbreviation key
        elif page["page"] == 1 and size >= body_size * 1.18:
            kind = "title"
        elif (page["page"] == 1 and idx > 0 and blocks[idx - 1]["kind"] in ("title", "authors")
              and size < blocks[idx - 1]["size"]
              and re.search(r"[,|]|\band\b", text) and len(text) <= 300):
            kind = "authors"
        elif size <= body_size * 0.92 and block["y_bottom"] <= max(60.0, 0.09 * page["height"]):
            kind = "footnote"
        else:
            kind = "paragraph"
        block["kind"] = kind
        if kind == "heading":
            m = HEADING_NUM_RE.match(text) or HEADING_ROMAN_RE.match(text) or HEADING_LETTER_RE.match(text)
            block["number"] = m.group(1) if m else None
            block["heading_text"] = text
            if text.lower().rstrip(":") in ("references", "bibliography", "literature cited", "参考文献"):
                ref_started["on"] = True
    return blocks


def _is_equation(text, line, page):
    """A trailing (n) counts as an equation number only on a formula-like line."""
    body = EQNUM_TAIL_RE.sub("", text).strip()
    if not body:
        return False
    words = body.split()
    mathy = any(ch in MATH_CHARS for ch in body) or bool(re.search(r"[A-Za-z]\s*[_\^]", body))
    centred = (line["x0"] - 0) > 0.18 * page["width"] and (page["width"] - line["x1"]) > 0.12 * page["width"]
    return (mathy and len(words) <= 14) or (len(words) <= 6 and centred)


# --------------------------------------------------------------------------
# 7. tables
# --------------------------------------------------------------------------


def _derive_bounds(spans, region):
    """Column boundaries when the table has no (or too few) vertical rules.

    Cells are left-aligned in most scientific tables, so cluster the span start
    x positions and cut halfway between neighbouring clusters.  The outer edges
    are widened to cover every cell, because producers often draw the rules
    narrower than the cell text.
    """
    xs = sorted(s["x"] for s in spans)
    starts = []
    for x in xs:
        if not starts or x - starts[-1] > 8:
            starts.append(x)
    x0 = min(region["x0"], min(xs))
    x1 = max(region["x1"], max(s["x"] + s["w"] for s in spans))
    bounds = [round(x0, 2)]
    for k in range(len(starts) - 1):
        bounds.append(round((starts[k] + starts[k + 1]) / 2.0, 2))
    bounds.append(round(x1, 2))
    return bounds


def _is_header_row(cells):
    if not cells:
        return False
    return all(len(c) <= 32 and not re.fullmatch(r"[\d.,%±\-\s]+", c)
               for c in cells if c)


def _table_spans(page, region, gutters=()):
    """Text spans that belong to a table, including cells wider than its rules.

    Producers often draw horizontal rules narrower than the cell text, so the
    horizontal window is widened up to the column gutter (never into the
    neighbouring column).
    """
    cap = region["x1"] + 160.0
    for g0, g1 in gutters:
        if region["x1"] <= g0 + 2:
            cap = g0 - 2.0
            break
        if region["x0"] <= g0 and region["x1"] >= g1:
            cap = page["width"]  # the table spans the gutter
            break
    return [s for s in page["spans"]
            if region["x0"] - 3.0 <= s["x"] <= cap
            and region["bottom"] - 1.0 <= s["y"] <= region["top"] + 1.0]


def extract_tables(pages, page_lines, page_blocks, table_regions, body_size, page_gutters=None):
    """Build table objects: rows/cols/cells from rule geometry, plus captions.

    Tables that continue on the next page (same x extent, consecutive page) are
    merged into one object: the repeated header row is dropped and every row
    keeps the page it came from in ``row_pages``.
    """
    raw = []
    page_gutters = page_gutters or {}
    for page, regions in zip(pages, table_regions):
        for region in regions:
            spans = _table_spans(page, region, page_gutters.get(page["page"], ()))
            if len(spans) < 3:
                continue
            if len(region["col_lines"]) >= 2:
                bounds = [region["x0"]] + [x for x in region["col_lines"]
                                           if region["x0"] < x < region["x1"]] + [region["x1"]]
                bounds[0] = min(bounds[0], min(s["x"] for s in spans))
                bounds[-1] = max(bounds[-1], max(s["x"] + s["w"] for s in spans))
            else:
                bounds = _derive_bounds(spans, region)
            rows_y = sorted(region["row_lines"], reverse=True)
            cells, row_pages = [], []
            for ri in range(len(rows_y) - 1):
                top, bottom = rows_y[ri], rows_y[ri + 1]
                row = [""] * (len(bounds) - 1)
                for span in spans:
                    if not (bottom - 1.0 <= span["y"] <= top + 1.0):
                        continue
                    ci = 0
                    for k in range(len(bounds) - 1):
                        if bounds[k] - 1.0 <= span["x"] <= bounds[k + 1] + 1.0:
                            ci = k
                            break
                    row[ci] = norm_ws(row[ci] + " " + span["text"])
                cells.append(row)
                row_pages.append(page["page"])
            caption = _find_caption(page_blocks.get(page["page"], []), region)
            raw.append({
                "page_start": page["page"], "page_end": page["page"],
                "bbox": [round(bounds[0], 2), region["bottom"],
                         round(bounds[-1], 2), region["top"]],
                "rows": len(cells), "cols": len(bounds) - 1,
                "header_rows": 1 if _is_header_row(cells[0]) else 0,
                "cells": cells, "row_pages": row_pages,
                "column_bounds": bounds,
                "has_grid": region["has_grid"],
                "caption": caption["text"] if caption else None,
                "caption_block": caption["block_id"] if caption else None,
                "continued": False, "parts": [],
            })
    merged = []
    for table in raw:
        prev = merged[-1] if merged else None
        same_shape = (prev is not None
                      and table["page_start"] == prev["page_end"] + 1
                      and table["cols"] == prev["cols"]
                      and abs(table["bbox"][0] - prev["bbox"][0]) <= 6
                      and abs(table["bbox"][2] - prev["bbox"][2]) <= 6)
        if same_shape:
            drop = 0
            if prev["header_rows"] and table["header_rows"]:
                drop = 1  # repeated header on the continuation page
            prev["parts"].append({"page": prev["page_end"],
                                  "rows": len(prev["cells"]) - prev["header_rows"],
                                  "caption": prev["caption"]})
            for i in range(drop, len(table["cells"])):
                prev["cells"].append(table["cells"][i])
                prev["row_pages"].append(table["row_pages"][i])
            prev["page_end"] = table["page_end"]
            prev["continued"] = True
            prev["bbox"][1] = min(prev["bbox"][1], table["bbox"][1])
            prev["bbox"][3] = max(prev["bbox"][3], table["bbox"][3])
            prev["rows"] = len(prev["cells"])
            if table["caption"] and "(continued" in table["caption"].lower():
                prev["continued_caption"] = table["caption"]
            if not prev.get("caption") and table["caption"]:
                prev["caption"] = table["caption"]
                prev["caption_block"] = table["caption_block"]
            continue
        table["parts"] = [{"page": table["page_start"],
                           "rows": len(table["cells"]) - table["header_rows"],
                           "caption": table["caption"]}]
        merged.append(table)
    for i, table in enumerate(merged, 1):
        table["table_id"] = "t%03d" % i
        table["data_rows"] = len(table["cells"]) - table["header_rows"]
    return merged


def _find_caption(blocks, region):
    best = None
    for block in blocks:
        if block.get("kind") != "caption" or not re.match(r"(?i)^table", block["text"]):
            continue
        above = block["y_bottom"] - region["top"]
        below = region["bottom"] - block["y_top"]
        d = above if 0 <= above <= 80 else (below if 0 <= below <= 80 else None)
        if d is not None and (best is None or d < best[0]):
            best = (d, block)
    return best[1] if best else None


# --------------------------------------------------------------------------
# 8. equations, figures, references
# --------------------------------------------------------------------------


def extract_equations(blocks):
    equations = []
    for block in blocks:
        if block["kind"] != "equation":
            continue
        m = EQNUM_TAIL_RE.search(block["text"])
        number = m.group(1) if m else None
        body = EQNUM_TAIL_RE.sub("", block["text"]).strip()
        equations.append({"number": number, "text": body, "raw": block["text"],
                          "page": block["page"], "block_id": block["block_id"]})
    for i, eq in enumerate(equations, 1):
        eq["eq_id"] = "e%03d" % i
    return equations


def extract_figures(pages, page_blocks):
    figures = []
    for page in pages:
        captions = [b for b in page_blocks.get(page["page"], [])
                    if b.get("kind") == "caption" and re.match(r"(?i)^(fig|scheme|chart)", b["text"])]
        for img in page.get("images", []):
            if img["w"] * img["h"] < 900:
                continue
            cap = None
            for block in captions:
                if block["x1"] < img["x"] - 30 or block["x0"] > img["x"] + img["w"] + 30:
                    continue
                dy = img["y"] - block["y_bottom"] if block["y_bottom"] < img["y"] else block["y_top"] - (img["y"] + img["h"])
                if 0 <= dy <= 90:
                    cap = block
                    break
            figures.append({
                "page": page["page"], "kind": "raster",
                "bbox": [img["x"], img["y"], round(img["x"] + img["w"], 2), round(img["y"] + img["h"], 2)],
                "pixels": [img.get("px"), img.get("py")],
                "caption": cap["text"] if cap else None,
                "caption_block": cap["block_id"] if cap else None,
                "text_in_image": True,
            })
        # captions with no raster image: vector figure or a figure we cannot box
        for block in captions:
            if any(f["page"] == page["page"] and f["caption_block"] == block["block_id"] for f in figures):
                continue
            figures.append({
                "page": page["page"], "kind": "vector_or_unboxed",
                "bbox": [block["x0"], block["y_bottom"], block["x1"], block["y_top"]],
                "pixels": None, "caption": block["text"], "caption_block": block["block_id"],
                "text_in_image": False,
            })
    for i, fig in enumerate(figures, 1):
        fig["figure_id"] = "f%03d" % i
    return figures


def extract_references(blocks):
    refs = []
    started = False
    level = None
    for block in blocks:
        if block["kind"] == "heading":
            low = block["text"].lower().rstrip(":")
            if low in ("references", "bibliography", "literature cited", "参考文献"):
                started = True
                level = block.get("number")
                continue
            if started:
                break
        if not started or block["kind"] != "reference":
            continue
        parts = re.split(r"\s+(?=(?:\[\d{1,3}\]|\d{1,3}\.\s+[A-Z]))", block["text"])
        for part in parts:
            part = part.strip()
            if not part:
                continue
            m = REF_MARK_RE.match(part)
            refs.append({
                "marker": (m.group(1) or m.group(2)) if m else None,
                "text": re.sub(r"^\s*(?:\[\d{1,3}\]|\d{1,3}\.)\s*", "", part),
                "page": block["page"], "block_id": block.get("block_id"),
            })
    for i, ref in enumerate(refs, 1):
        ref["ref_id"] = "r%03d" % i
    return refs


# --------------------------------------------------------------------------
# 9. missing content
# --------------------------------------------------------------------------


def find_missing(pages, page_blocks, table_regions):
    missing = []
    unreadable_pages = []
    for page, regions in zip(pages, table_regions):
        chars = page_char_count(page)
        if chars < 20:
            unreadable_pages.append({
                "page": page["page"], "chars": chars,
                "reason": "no usable text layer on this page",
                "images": len(page.get("images", [])),
            })
            continue
        for rect in page.get("rects", []):
            if rect["w"] < 60 or rect["h"] < 25:
                continue
            area = rect["w"] * rect["h"]
            if area < 2500:
                continue
            inside = [s for s in page["spans"]
                      if rect["x"] <= s["x"] <= rect["x"] + rect["w"]
                      and rect["y"] <= s["y"] <= rect["y"] + rect["h"]]
            if not inside:
                missing.append({
                    "page": page["page"], "kind": "filled_region",
                    "bbox": [rect["x"], rect["y"], rect["x"] + rect["w"], rect["y"] + rect["h"]],
                    "reason": "filled region without a text layer (image-only content)",
                    "recovered_text": None, "needs": "OCR or human check",
                })
        for img in page.get("images", []):
            if img["w"] * img["h"] < 8000:
                continue
            inside = [s for s in page["spans"]
                      if img["x"] <= s["x"] <= img["x"] + img["w"]
                      and img["y"] <= s["y"] <= img["y"] + img["h"]]
            if len(inside) <= 2:
                missing.append({
                    "page": page["page"], "kind": "image_region",
                    "bbox": [img["x"], img["y"], img["x"] + img["w"], img["y"] + img["h"]],
                    "reason": "raster image; any text inside is not in the text layer",
                    "recovered_text": None,
                    "needs": "OCR only if the case asks for text inside this figure",
                })
    for i, item in enumerate(missing, 1):
        item["region_id"] = "p%02d-m%03d" % (item["page"], i)
    return missing, unreadable_pages


# --------------------------------------------------------------------------
# 10. document assembly
# --------------------------------------------------------------------------


def body_font_size(all_lines):
    weight = Counter()
    for ln in all_lines:
        weight[round(ln["size"], 1)] += max(1, len(ln["text"]))
    if not weight:
        return 10.0
    return weight.most_common(1)[0][0]


def analyze(pdf_path, case_id=None, max_pages=None, dehyphenate=True):
    blob = Path(pdf_path).read_bytes()
    doc, pages = pdftext.extract(blob, max_pages=max_pages)
    page_lines = [build_lines(page) for page in pages]
    all_lines = [ln for lines in page_lines for ln in lines]
    body_size = body_font_size(all_lines)
    margin_flags = detect_margins(pages, page_lines)

    page_regions = [find_table_regions(page) for page in pages]
    page_report = []
    blocks_by_page = {}
    ordered_pages = {}
    page_gutters = {}
    for page, lines, regions in zip(pages, page_lines, page_regions):
        gutters = detect_gutters(lines, page, exclude_boxes=regions)
        page_gutters[page["page"]] = gutters
        assign_columns(lines, gutters)
        lines = merge_equation_fragments(lines, gutters)
        ordered = order_lines(lines, gutters)
        ordered_pages[page["page"]] = ordered
        page_report.append({
            "page": page["page"], "width": page["width"], "height": page["height"],
            "rotate": page["rotate"], "columns": len(gutters) + 1,
            "gutters": [list(g) for g in gutters],
            "spans": len(page["spans"]), "chars": page_char_count(page),
            "table_regions": len(regions),
        })

    # blocks per page: table regions become their own blocks
    ref_state = {"on": False}
    for page, regions in zip(pages, page_regions):
        blocks, table_lines = segment_blocks(ordered_pages[page["page"]], page,
                                             regions, body_size, dehyphenate)
        blocks = classify(blocks, body_size, margin_flags, page, ref_state)
        # a table block is emitted at the region's reading position
        for region in regions:
            table_block = {
                "page": page["page"], "col": "table",
                "y_top": region["top"], "y_bottom": region["bottom"],
                "x0": region["x0"], "x1": region["x1"], "x_left": region["x0"],
                "size": round(median([b["size"] for b in blocks], body_size), 1),
                "lines": [], "text": "[table region]",
                "kind": "table", "mergeable": False, "heading_stop": True,
                "flags": ["table_region"], "region": region,
            }
            pos = len(blocks)
            for i, block in enumerate(blocks):
                if block["kind"] in ("header", "footer"):
                    continue
                if block["y_top"] < region["top"]:
                    pos = i
                    break
            blocks.insert(pos, table_block)
        blocks_by_page[page["page"]] = blocks

    # ids in reading order (page by page) -- before tables, which cite captions
    for page in pages:
        for i, block in enumerate(blocks_by_page[page["page"]], 1):
            block["block_id"] = "p%02d-b%03d" % (page["page"], i)
            block["order"] = i

    tables = extract_tables(pages, page_lines, blocks_by_page, page_regions, body_size,
                            page_gutters=page_gutters)

    # attach table ids to their blocks; a continuation region maps to the table
    # that started on an earlier page
    for page in pages:
        for block in blocks_by_page[page["page"]]:
            if block["kind"] != "table":
                continue
            table = next((t for t in tables
                          if t["page_start"] <= page["page"] <= t["page_end"]
                          and abs(t["bbox"][0] - block["x0"]) <= 8), None)
            if table is None:
                block["flags"].append("table_region_unmatched")
                continue
            block["table_id"] = table["table_id"]
            if page["page"] == table["page_start"]:
                table["block_id"] = block["block_id"]
                block["flags"].append("table_start")
            else:
                block["flags"].append("table_continuation")

    figures = extract_figures(pages, blocks_by_page)
    all_blocks = [b for page in pages for b in blocks_by_page[page["page"]]]
    sections = build_sections(all_blocks)
    equations = extract_equations(all_blocks)
    references = extract_references(all_blocks)
    missing, unreadable_pages = find_missing(pages, blocks_by_page, page_regions)

    total_spans = sum(len(p["spans"]) for p in pages)
    in_blocks = sum(len(ln["spans"]) for b in all_blocks if b["kind"] != "table"
                    for ln in b["lines"])
    in_tables = sum(1 for page, regions in zip(pages, page_regions)
                    for s in page["spans"]
                    if any(_point_in_box(s["x"], s["y"], r, pad=1.0) for r in regions))
    assigned = min(total_spans, in_blocks + in_tables)
    total_chars = sum(page_char_count(p) for p in pages)
    block_chars = sum(len(b["text"]) for b in all_blocks if b["kind"] != "table")
    table_chars = sum(sum(len(c) for c in row) for t in tables for row in t["cells"])
    undecodable = sum(1 for p in pages for s in p["spans"] if "\ufffd" in s.get("text", ""))

    status = "ok"
    if total_chars < 20:
        status = "unreadable"
    elif unreadable_pages or missing or undecodable or doc.encrypted:
        status = "partial"

    stats = {
        "pages": len(pages),
        "pages_with_text": sum(1 for p in pages if page_char_count(p) >= 20),
        "spans": total_spans,
        "spans_assigned": assigned,
        "chars": total_chars,
        "chars_in_blocks": block_chars,
        "chars_in_tables": table_chars,
        "coverage_spans": round(assigned / total_spans, 4) if total_spans else 0.0,
        "coverage_chars": round((block_chars + table_chars) / total_chars, 4) if total_chars else 0.0,
        "undecodable_spans": undecodable,
        "blocks": len(all_blocks),
        "sections": len(sections),
        "tables": len(tables),
        "equations": len(equations),
        "figures": len(figures),
        "references": len(references),
        "headers_footers": sum(1 for b in all_blocks if b["kind"] in ("header", "footer")),
        "footnotes": sum(1 for b in all_blocks if b["kind"] == "footnote"),
        "missing_regions": len(missing),
        "body_font_size": body_size,
        "document_warnings": doc.warnings,
    }

    uncertainty = []
    for item in unreadable_pages:
        uncertainty.append({"id": "page-%02d" % item["page"], "reason": item["reason"],
                            "detail": "%d characters recovered" % item["chars"],
                            "needs": "OCR pass or a text-layer copy of the PDF"})
    if doc.encrypted:
        uncertainty.append({"id": "document", "reason": "PDF is encrypted",
                            "detail": "payload may be partially readable",
                            "needs": "decrypted copy before trusting the text"})
    for item in missing:
        uncertainty.append({"id": item["region_id"], "reason": item["reason"],
                            "detail": "bbox %s" % item["bbox"], "needs": item["needs"]})
    if undecodable:
        uncertainty.append({"id": "fonts", "reason": "unmapped glyphs",
                            "detail": "%d span(s) contain U+FFFD" % undecodable,
                            "needs": "ToUnicode CMap or a font-aware extractor"})
    for table in tables:
        if not table["has_grid"]:
            uncertainty.append({"id": table["table_id"],
                                "reason": "table has no vertical rules; columns inferred",
                                "detail": "%d rows x %d cols by cell geometry" % (table["rows"], table["cols"]),
                                "needs": "check column count against the page image"})
    for page in pages:
        if page["rotate"]:
            uncertainty.append({"id": "page-%02d" % page["page"],
                                "reason": "page rotated %d deg; coordinates rewritten" % page["rotate"],
                                "detail": "reading order may need a visual check",
                                "needs": "human check on the first rotated page"})

    result = {
        "case_id": case_id,
        "status": status,
        "document": {
            "path": str(pdf_path),
            "sha256": hashlib.sha256(blob).hexdigest(),
            "bytes": len(blob),
            "pdf_version": doc.version.decode("latin-1", "replace") if isinstance(doc.version, bytes) else str(doc.version),
            "pages": len(pages),
            "encrypted": bool(doc.encrypted),
            "producer_notes": doc.warnings,
        },
        "layout": {
            "body_font_size": body_size,
            "pages": page_report,
        },
        "sections": sections,
        "blocks": [
            {
                "block_id": b["block_id"], "page": b["page"], "order": b["order"],
                "kind": b["kind"], "column": b["col"],
                "bbox": [round(b["x0"], 2), round(b["y_bottom"], 2),
                         round(b["x1"], 2), round(b["y_top"], 2)],
                "font_size": b["size"], "text": b["text"],
                "line_count": len(b["lines"]), "flags": b["flags"],
            }
            for b in all_blocks
        ],
        "tables": tables,
        "equations": equations,
        "figures": figures,
        "references": references,
        "missing": missing,
        "unreadable_pages": unreadable_pages,
        "stats": stats,
        "sources": [],
        "uncertainty": uncertainty,
        "change_log": [
            {"action": "extracted", "detail": "%d page(s), %d span(s), %d char(s)"
             % (len(pages), total_spans, total_chars), "at": "step 1"},
            {"action": "ordered", "detail": "gutters per page: %s"
             % [p["gutters"] for p in page_report], "at": "step 3"},
            {"action": "segmented", "detail": "%d block(s) over %d page(s)"
             % (len(all_blocks), len(pages)), "at": "step 4"},
            {"action": "classified", "detail": "%d section(s), %d table(s), %d equation(s), %d reference(s)"
             % (len(sections), len(tables), len(equations), len(references)), "at": "step 5"},
            {"action": "missing_reported", "detail": "%d region(s), %d unreadable page(s)"
             % (len(missing), len(unreadable_pages)), "at": "step 6"},
        ],
    }
    result["sources"] = build_sources(result)
    return result


def build_sections(blocks):
    sections = []
    counters = Counter()
    for block in blocks:
        if block["kind"] != "heading":
            continue
        number = block.get("number")
        if number and re.match(r"^\d", number):
            level = number.count(".") + 1
        elif number and re.match(r"^[A-Z]$", number):
            level = 2
        elif number and re.match(r"^[IVXLC]+$", number):
            level = 1
        else:
            level = 1 if block["size"] >= block["size"] else 1
        title = block["text"]
        counters[level] += 1
        sections.append({
            "section_id": "s%02d" % (len(sections) + 1),
            "level": min(level, 3),
            "number": number,
            "title": title,
            "page": block["page"],
            "block_id": block["block_id"],
            "order": block["order"],
            "font_size": block["size"],
        })
    # promote/demote unnumbered headings by relative size in a stable way
    if sections:
        sizes = sorted({s["font_size"] for s in sections}, reverse=True)
        for section in sections:
            if section["number"] is None:
                section["level"] = min(3, sizes.index(section["font_size"]) + 1)
    return sections


def build_sources(result, limit=60):
    """Short verbatim anchors so a reader can re-find each structural claim."""
    sources = []
    for section in result["sections"][:limit]:
        block = next((b for b in result["blocks"] if b["block_id"] == section["block_id"]), None)
        sources.append({"id": section["section_id"], "kind": "section",
                        "page": section["page"], "block_id": section["block_id"],
                        "quote": (block["text"][:120] if block else section["title"])})
    for table in result["tables"][:limit]:
        sources.append({"id": table["table_id"], "kind": "table",
                        "page": table["page_start"], "block_id": table["block_id"],
                        "quote": table["caption"] or "[table without caption]"})
    for eq in result["equations"][:limit]:
        sources.append({"id": eq.get("eq_id"), "kind": "equation", "page": eq["page"],
                        "block_id": eq["block_id"], "quote": eq["raw"][:120]})
    for ref in result["references"][:limit]:
        sources.append({"id": ref["ref_id"], "kind": "reference", "page": ref["page"],
                        "block_id": ref["block_id"], "quote": ref["text"][:120]})
    return sources


# --------------------------------------------------------------------------
# 11. human-readable rendering
# --------------------------------------------------------------------------


def render(result, show_blocks=40):
    out = []
    doc = result["document"]
    stats = result["stats"]
    out.append("# PDF structure report")
    out.append("")
    out.append("- file: `%s` (sha256 %s…, %d bytes)"
               % (doc["path"], doc["sha256"][:12], doc["bytes"]))
    out.append("- status: **%s**" % result["status"])
    out.append("- pages: %d (%d with text) · spans: %d · chars: %d"
               % (stats["pages"], stats["pages_with_text"], stats["spans"], stats["chars"]))
    out.append("- body font size: %.1f pt · columns per page: %s"
               % (stats["body_font_size"], [p["columns"] for p in result["layout"]["pages"]]))
    out.append("- blocks: %d · sections: %d · tables: %d · equations: %d · figures: %d · references: %d"
               % (stats["blocks"], stats["sections"], stats["tables"],
                  stats["equations"], stats["figures"], stats["references"]))
    out.append("- coverage: %d/%d spans, %d/%d chars inside blocks"
               % (stats["spans_assigned"], stats["spans"],
                  stats["chars_in_blocks"], stats["chars"]))
    out.append("")

    out.append("## Page geometry")
    out.append("")
    out.append("| page | size | rotate | columns | gutters | spans | chars | tables |")
    out.append("|---|---|---|---|---|---|---|---|")
    for page in result["layout"]["pages"]:
        out.append("| %d | %.0f×%.0f | %d | %d | %s | %d | %d | %d |"
                   % (page["page"], page["width"], page["height"], page["rotate"],
                      page["columns"], page["gutters"] or "-", page["spans"],
                      page["chars"], page["table_regions"]))
    out.append("")

    out.append("## Sections")
    out.append("")
    if result["sections"]:
        out.append("| id | level | number | title | page | block |")
        out.append("|---|---|---|---|---|---|")
        for section in result["sections"]:
            out.append("| %s | %d | %s | %s | p%02d | `%s` |"
                       % (section["section_id"], section["level"], section["number"] or "-",
                          section["title"], section["page"], section["block_id"]))
    else:
        out.append("_no heading detected_")
    out.append("")

    out.append("## Blocks (reading order)")
    out.append("")
    out.append("| block | page | kind | col | y | size | text |")
    out.append("|---|---|---|---|---|---|---|")
    shown = 0
    for block in result["blocks"]:
        if shown >= show_blocks:
            out.append("| … | | | | | | _%d more blocks in result.json_ |"
                       % (len(result["blocks"]) - shown))
            break
        text = block["text"].replace("|", "\\|")[:100]
        out.append("| `%s` | p%02d | %s | %s | %.0f | %.1f | %s |"
                   % (block["block_id"], block["page"], block["kind"], block["column"],
                      block["bbox"][3], block["font_size"], text))
        shown += 1
    out.append("")

    if result["tables"]:
        out.append("## Tables")
        out.append("")
        for table in result["tables"]:
            out.append("### %s — pages %d–%d, %d×%d, grid=%s"
                       % (table["table_id"], table["page_start"], table["page_end"],
                          table["rows"], table["cols"], table["has_grid"]))
            out.append("")
            if table["caption"]:
                out.append("caption: %s (`%s`)" % (table["caption"], table["caption_block"]))
                out.append("")
            out.append("| " + " | ".join("c%d" % i for i in range(table["cols"])) + " |")
            out.append("|" + "---|" * table["cols"])
            for row in table["cells"]:
                out.append("| " + " | ".join(c.replace("|", "\\|") for c in row) + " |")
            out.append("")

    if result["equations"]:
        out.append("## Equations")
        out.append("")
        out.append("| id | (n) | page | block | text |")
        out.append("|---|---|---|---|---|")
        for eq in result["equations"]:
            out.append("| %s | (%s) | p%02d | `%s` | `%s` |"
                       % (eq.get("eq_id"), eq["number"], eq["page"], eq["block_id"],
                          eq["text"].replace("|", "\\|")))
        out.append("")

    if result["figures"]:
        out.append("## Figures")
        out.append("")
        for fig in result["figures"]:
            out.append("- %s p%02d %s bbox=%s caption=%s"
                       % (fig["figure_id"], fig["page"], fig["kind"], fig["bbox"],
                          fig["caption"] or "-"))
        out.append("")

    out.append("## Missing / unreadable")
    out.append("")
    if result["missing"] or result["unreadable_pages"]:
        for item in result["unreadable_pages"]:
            out.append("- p%02d: **unreadable page** — %s (%d chars)"
                       % (item["page"], item["reason"], item["chars"]))
        for item in result["missing"]:
            out.append("- `%s` p%02d: %s, bbox %s → `recovered_text: null`"
                       % (item["region_id"], item["page"], item["reason"], item["bbox"]))
    else:
        out.append("- none reported")
    out.append("")

    if result["uncertainty"]:
        out.append("## Uncertainty")
        out.append("")
        for item in result["uncertainty"]:
            out.append("- `%s`: %s (%s) → %s"
                       % (item["id"], item["reason"], item.get("detail", ""), item.get("needs", "")))
        out.append("")
    return "\n".join(out) + "\n"


# --------------------------------------------------------------------------
# 12. CLI
# --------------------------------------------------------------------------


def find_pdfs(obj, base=None):
    found = []
    if isinstance(obj, str):
        if obj.lower().endswith(".pdf"):
            found.append(obj)
    elif isinstance(obj, dict):
        for value in obj.values():
            found.extend(find_pdfs(value, base))
    elif isinstance(obj, list):
        for value in obj:
            found.extend(find_pdfs(value, base))
    return found


def load_case(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    pdfs = find_pdfs(data)
    base = Path(path).resolve().parent
    resolved = []
    for item in pdfs:
        candidate = Path(item)
        if not candidate.is_absolute():
            candidate = base / candidate
        resolved.append(candidate)
    return data, resolved


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Structure a text-layer PDF: pages, columns, blocks, sections, "
                    "tables, equations, figures, references, missing regions.")
    parser.add_argument("pdf", nargs="?", help="input PDF path")
    parser.add_argument("--case", help="case.json to read the PDF path and case_id from")
    parser.add_argument("--out", help="write result JSON here")
    parser.add_argument("--md", help="write the human-readable report here")
    parser.add_argument("--max-pages", type=int, default=None)
    parser.add_argument("--no-dehyphenate", action="store_true")
    parser.add_argument("--show-blocks", type=int, default=40)
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    case_id = None
    pdf_path = args.pdf
    if args.case:
        case, pdfs = load_case(args.case)
        case_id = case.get("case_id") or case.get("id")
        if pdf_path is None and pdfs:
            pdf_path = str(pdfs[0])
    if pdf_path is None:
        for default in ("/input/case.json", "input/case.json", "case.json"):
            if Path(default).exists():
                case, pdfs = load_case(default)
                case_id = case_id or case.get("case_id") or case.get("id")
                if pdfs:
                    pdf_path = str(pdfs[0])
                    break
    if pdf_path is None:
        parser.error("no PDF given and no case.json found")

    if not Path(pdf_path).exists():
        print("ERROR: %s does not exist" % pdf_path, file=sys.stderr)
        return 2

    result = analyze(pdf_path, case_id=case_id, max_pages=args.max_pages,
                     dehyphenate=not args.no_dehyphenate)

    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                                  encoding="utf-8")
    report = render(result, show_blocks=args.show_blocks)
    if args.md:
        Path(args.md).parent.mkdir(parents=True, exist_ok=True)
        Path(args.md).write_text(report, encoding="utf-8")
    if not args.quiet:
        sys.stdout.write(report)
        if args.out:
            print("wrote %s" % args.out)
        if args.md:
            print("wrote %s" % args.md)
    return 0 if result["status"] in ("ok", "partial") else 3


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    raise SystemExit(main())
