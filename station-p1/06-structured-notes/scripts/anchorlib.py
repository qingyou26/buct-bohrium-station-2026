#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared helpers for the structured-notes skill. Standard library only.

Used by notes_qc.py and metrics.py so that "anchor verified" means exactly the
same thing in both places.
"""

import json
import re
import sys

CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
WS_RE = re.compile(r"\s+")
# A number a note asserts. The lookbehind keeps "P0012", "v1.2", "COVID-19" out
# of the value set: those are identifiers, not measurements.
NUM_RE = re.compile(r"(?<![\w.])\d+(?:\.\d+)?")
# Reference numbers ("Figure 3", "Table 2", "Section 3.2", "§4") are labels, not
# values; they are checked against the figure/table index instead.
REF_RE = re.compile(
    r"(?:\bfig(?:ure)?\.?|\btab(?:le)?\.?|\beq(?:uation)?\.?|\bsection|\bsec\.?|"
    r"\bappendix|\bsupp\.?|\bref\.?|§)\s*(\d+(?:\.\d+)*)",
    re.I,
)

FIELD_STATUSES = ("reported", "not_reported", "uncertain", "not_applicable")
STATUSES = ("ok", "partial", "unreadable", "refused")


def load_json(path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def norm_ws(value):
    if value is None:
        return ""
    return WS_RE.sub(" ", str(value)).strip()


def has_cjk(text):
    return bool(CJK_RE.search(text or ""))


def values_in(text):
    """Numeric tokens asserted by a note string, reference labels removed."""
    return NUM_RE.findall(REF_RE.sub(" ", text or ""))


def reference_labels(text):
    return REF_RE.findall(text or "")


def quote_status(quote, paragraph_text):
    """Return exact | case | too_short | empty | missing."""
    q = norm_ws(quote)
    t = norm_ws(paragraph_text)
    if not q:
        return "empty"
    if len(q) < 8:
        return "too_short"
    if q in t:
        return "exact"
    if q.lower() in t.lower():
        return "case"
    return "missing"


def iter_fields(result):
    """Yield (json_path, field_key, field_object) for every note field."""
    card = result.get("paper_card") or {}
    for key, obj in card.items():
        yield ("paper_card.%s" % key, key, obj)
    for idx, note in enumerate(result.get("section_notes") or []):
        sec = note.get("section", "?")
        for key, obj in (note.get("fields") or {}).items():
            yield ("section_notes[%d](%s).fields.%s" % (idx, sec, key), key, obj)


def iter_anchor_refs(result):
    """Yield (json_path, pid) for every anchor reference in the result."""
    for path, _key, obj in iter_fields(result):
        if isinstance(obj, dict):
            for pid in obj.get("anchors") or []:
                yield (path, pid)
    for idx, note in enumerate(result.get("section_notes") or []):
        for pid in note.get("anchors") or []:
            yield ("section_notes[%d].anchors" % idx, pid)
    for idx, item in enumerate(result.get("knowledge_items") or []):
        for pid in item.get("anchors") or []:
            yield ("knowledge_items[%d]" % idx, pid)
    for idx, gap in enumerate(result.get("gaps") or []):
        for pid in gap.get("anchors") or []:
            yield ("gaps[%d]" % idx, pid)


def field_text(obj):
    """Flatten a field object's text (string or list of strings)."""
    if not isinstance(obj, dict):
        return ""
    text = obj.get("text")
    if isinstance(text, list):
        return " | ".join(norm_ws(t) for t in text if norm_ws(t))
    return norm_ws(text)


def field_numbers(obj, paragraphs):
    """(numeric tokens asserted by a field, numbers present in its anchors)."""
    tokens = values_in(field_text(obj))
    allowed = set()
    if isinstance(obj, dict):
        for pid in obj.get("anchors") or []:
            para = paragraphs.get(pid)
            if para:
                allowed.update(values_in(para.get("text", "")))
    return tokens, allowed


def collect_number_claims(result, paragraphs):
    """Every number a note asserts, with whether an anchored paragraph has it.

    Shared by notes_qc.py (which turns the False rows into failures) and
    metrics.py (which turns them into the number-fidelity rate).
    """
    out = []
    for path, _key, obj in iter_fields(result):
        tokens, allowed = field_numbers(obj, paragraphs)
        for token in tokens:
            out.append((path, token, token in allowed))
    return out


def rate(num, den):
    if not den:
        return None
    return round(float(num) / float(den), 4)


def fmt_rate(num, den):
    if not den:
        return "-"
    return "%d/%d = %.0f%%" % (num, den, 100.0 * num / den)


def utf8_stdout():
    """Make Chinese/typographic output survivable on a cp936 console."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
