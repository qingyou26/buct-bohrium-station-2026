#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared helpers for the results-to-writing skill. Standard library only.

Everything that decides "is this number traceable" lives here so that the
extractor and the checker cannot drift apart:

  * number / unit tokenisation (`find_numbers`)
  * value equivalence with rounding, percent and unit rules (`match_number`)
  * tolerant BibTeX / JSON / CSV reference loading (`load_refs`)
  * deterministic evidence ids

No third-party imports. Python >= 3.8.
"""

import csv
import io
import json
import os
import re

# --------------------------------------------------------------------------
# units
# --------------------------------------------------------------------------
# Longest-first so that "min" wins over "m" and "mM" over "m".
UNITS = [
    "percent", "pct", "arcsec", "epochs", "samples", "steps", "mbar", "kcal",
    "mmol", "µmol", "umol", "Myr", "Gyr", "GHz", "kHz", "MHz", "MPa", "kPa",
    "hPa", "mAh", "ppm", "deg", "mas", "dex", "mag", "Mpc", "kpc", "AU",
    "days", "day", "wk", "yr", "sec", "hr", "mins", "min", "ms", "ns", "us",
    "µs", "µL", "uL", "mL", "ml", "µg", "ug", "ng", "pg", "mg", "kg", "kJ",
    "kW", "kV", "mV", "mA", "eV", "rpm", "dB", "mol", "bar", "nm", "um",
    "µm", "mm", "cm", "km", "Pa", "Hz", "MB", "GB", "KB", "TB", "%", "‰",
    "x", "g", "L", "l", "M", "m", "K", "s", "V", "A", "W", "J", "N", "n", "h",
]

_UNIT_ALT = "|".join(re.escape(u) for u in sorted(UNITS, key=len, reverse=True))
_UNIT_AFTER = re.compile(r"[ \t]*(?:" + _UNIT_ALT + r")(?![A-Za-z])")

# exact-substring fixes, then case-insensitive aliases that are unambiguous
_UNIT_FIX = {"μ": "u", "µ": "u", "℃": "°C", "×": "x"}
_UNIT_ALIAS = {
    "percent": "%", "pct": "%", "ml": "mL", "ul": "uL", "ug": "ug",
    "mmol": "mmol", "sec": "s", "hr": "h", "mins": "min", "deg": "°",
    "days": "day",
}

NUM_RE = re.compile(r"(?<![\w.])([+-]?)(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)(?![0-9])")

# an identifier such as "Fig. 3" / "Table 2" / "Section 4.1" is not a value
ID_CONTEXT = re.compile(
    r"(?:fig(?:ure)?s?|tab(?:le)?s?|sec(?:tion)?s?|eq(?:uation)?s?|alg(?:orithm)?|"
    r"appendix|supp(?:lementary)?|step|stage|phase|hypothesis|"
    r"图|表|式|第)\s*[.．:：]?\s*$",
    re.IGNORECASE,
)

YEAR_RANGE = (1900, 2100)


def canonical_unit(u):
    """Normalise a unit string only where the mapping is unambiguous."""
    if not u:
        return ""
    u = u.strip()
    for a, b in _UNIT_FIX.items():
        u = u.replace(a, b)
    return _UNIT_ALIAS.get(u.lower(), u)


def find_numbers(text):
    """Tokenise numbers with their optional trailing unit.

    Returns a list of dicts: raw, value, decimals, unit, start, end.
    """
    out = []
    if not text:
        return out
    for m in NUM_RE.finditer(text):
        sign, digits = m.group(1), m.group(2)
        cleaned = digits.replace(",", "")
        try:
            val = float(cleaned)
        except ValueError:
            continue
        if sign == "-":
            val = -val
        decimals = len(cleaned.split(".")[1]) if "." in cleaned else 0
        um = _UNIT_AFTER.match(text, m.end())
        unit = ""
        end = m.end()
        if um:
            unit = canonical_unit(um.group(0).strip())
            end = um.end()
        out.append({
            "raw": (sign + digits),
            "value": val,
            "decimals": decimals,
            "unit": unit,
            "start": m.start(),
            "end": end,
        })
    return out


def token_class(tok, text):
    """Classify a token: 'id' | 'year' | 'value'."""
    before = text[:tok["start"]]
    if ID_CONTEXT.search(before[-24:]):
        return "id"
    if (not tok["unit"] and tok["decimals"] == 0
            and float(tok["value"]).is_integer()
            and YEAR_RANGE[0] <= abs(tok["value"]) <= YEAR_RANGE[1]
            and abs(tok["value"]) >= 1000):
        return "year"
    return "value"


def _tol(decimals, rules):
    return 0.5 * (10 ** (-decimals)) + float(rules.get("abs_epsilon", 1e-9))


def units_compatible(a, b):
    return canonical_unit(a) == canonical_unit(b)


def match_number(draft_tok, ev_value, ev_unit, rules):
    """Compare a draft token to one evidence value.

    Returns (ok, reason). ok=True reasons:
      exact       same value, same unit
      rounded     same unit, draft carries fewer decimals (tolerance decides)
      percent     draft in %, evidence as a fraction (or the other way round)
      bare_unit   value matches but one side has no unit; caller decides
                  whether that is a warning (rules.bare_unit_policy)
    ok=False reasons: unit_mismatch | value_mismatch
    """
    dv = draft_tok["value"]
    du = canonical_unit(draft_tok["unit"])
    ev = float(ev_value)
    eu = canonical_unit(ev_unit or "")
    tol = _tol(draft_tok["decimals"], rules)
    same_unit = units_compatible(du, eu)
    pct = rules.get("percent_equivalence", True)

    if abs(dv - ev) <= tol:
        if same_unit:
            return True, "rounded" if draft_tok["decimals"] < _ev_decimals(ev) else "exact"
        if pct:
            if du == "%" and eu in ("", "%"):
                if abs(dv / 100.0 - ev) <= _tol(draft_tok["decimals"] + 2, rules):
                    return True, "percent"
            if eu == "%" and du in ("", "%"):
                if abs(dv - ev / 100.0) <= tol:
                    return True, "percent"
        if bool(du) != bool(eu):
            return True, "bare_unit"
        return False, "unit_mismatch"

    if pct:
        if du == "%" and eu in ("", "%"):
            if abs(dv / 100.0 - ev) <= _tol(draft_tok["decimals"] + 2, rules):
                return True, "percent"
        if eu == "%" and du in ("", "%"):
            if abs(dv - ev / 100.0) <= tol:
                return True, "percent"
    return False, "value_mismatch"


def _ev_decimals(value):
    """How many decimals an evidence value was written with."""
    try:
        f = float(value)
    except (TypeError, ValueError):
        return 0
    if f == int(f) and abs(f) < 1e15:
        return 0
    s = repr(f)
    if "e" in s or "E" in s:
        return 6
    return len(s.split(".")[1]) if "." in s else 0


# --------------------------------------------------------------------------
# references
# --------------------------------------------------------------------------
def _bib_entries(text):
    """Very tolerant BibTeX reader: brace matching, no full parser."""
    out = []
    for m in re.finditer(r"@\s*(\w+)\s*\{", text):
        kind = m.group(1).lower()
        if kind in ("comment", "string", "preamble"):
            continue
        i = m.end() - 1
        depth = 0
        for j in range(i, len(text)):
            if text[j] == "{":
                depth += 1
            elif text[j] == "}":
                depth -= 1
                if depth == 0:
                    break
        body = text[i + 1:j]
        cm = re.match(r"\s*([^,\s]+)\s*,", body)
        if not cm:
            continue
        key = cm.group(1)
        fields = {}
        for fm in re.finditer(
            r"(\w[\w\-]*)\s*=\s*(\{(?:[^{}]|\{[^{}]*\})*\}|\"[^\"]*\"|[^,\n]+)",
            body[cm.end():],
        ):
            name = fm.group(1).lower()
            val = fm.group(2).strip()
            if val.startswith("{") and val.endswith("}"):
                val = val[1:-1]
            elif val.startswith('"') and val.endswith('"'):
                val = val[1:-1]
            val = re.sub(r"\s+", " ", val.replace("\\&", "&")).strip()
            fields[name] = val
        out.append({"key": key, "type": kind, "fields": fields})
    return out


REQUIRED = {
    "article": ["author", "title", "journal", "year"],
    "inproceedings": ["author", "title", "booktitle", "year"],
    "conference": ["author", "title", "booktitle", "year"],
    "book": ["title", "publisher", "year"],
    "incollection": ["author", "title", "booktitle", "year"],
    "techreport": ["author", "title", "institution", "year"],
    "phdthesis": ["author", "title", "school", "year"],
    "mastersthesis": ["author", "title", "school", "year"],
    "misc": ["author", "title", "year"],
    "preprint": ["author", "title", "year"],
    "dataset": ["author", "title", "year"],
}

VENUE_KEYS = ("journal", "booktitle", "publisher", "school", "institution",
              "howpublished", "archiveprefix", "eprint")


def load_refs(path):
    """Load .bib / .json / .csv references into a normalised list.

    Each item: key, type, author, year, title, venue, doi, fields, missing.
    """
    if not path or not os.path.exists(path):
        return [], ["reference file not found: %s" % path]
    warnings = []
    ext = os.path.splitext(path)[1].lower()
    raw = open(path, encoding="utf-8", errors="replace").read()
    items = []

    if ext == ".bib":
        for e in _bib_entries(raw):
            f = e["fields"]
            items.append({
                "key": e["key"], "type": e["type"],
                "author": f.get("author", ""), "year": f.get("year", ""),
                "title": f.get("title", ""),
                "venue": next((f[k] for k in VENUE_KEYS if f.get(k)), ""),
                "doi": f.get("doi", ""), "fields": f,
            })
    elif ext == ".json":
        try:
            data = json.loads(raw)
        except ValueError as exc:
            return [], ["%s is not valid JSON: %s" % (path, exc)]
        if isinstance(data, dict):
            data = data.get("references") or data.get("items") or []
        for row in data:
            if not isinstance(row, dict):
                continue
            f = {str(k).lower(): str(v) for k, v in row.items()}
            items.append({
                "key": f.get("key") or f.get("id") or f.get("citekey") or "",
                "type": f.get("type", "misc"),
                "author": f.get("author", ""), "year": f.get("year", ""),
                "title": f.get("title", ""),
                "venue": f.get("venue") or f.get("journal") or f.get("booktitle") or "",
                "doi": f.get("doi", ""), "fields": f,
            })
    elif ext in (".csv", ".tsv"):
        delim = "\t" if ext == ".tsv" else ","
        for row in csv.DictReader(io.StringIO(raw), delimiter=delim):
            f = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
            items.append({
                "key": f.get("key") or f.get("id") or "",
                "type": f.get("type", "misc"),
                "author": f.get("author", ""), "year": f.get("year", ""),
                "title": f.get("title", ""),
                "venue": f.get("venue") or f.get("journal") or f.get("booktitle") or "",
                "doi": f.get("doi", ""), "fields": f,
            })
    else:
        warnings.append("unsupported reference format: %s" % ext)

    out = []
    for it in items:
        if not it["key"]:
            warnings.append("reference without a citation key skipped")
            continue
        missing = []
        need = REQUIRED.get(it["type"], ["author", "title", "year"])
        for fld in need:
            if not it["fields"].get(fld):
                missing.append(fld)
        if "year" not in need and not it["year"]:
            missing.append("year")
        out.append({
            "key": it["key"], "type": it["type"], "author": it["author"],
            "year": it["year"], "title": it["title"], "venue": it["venue"],
            "doi": it["doi"], "fields": it["fields"], "missing": missing,
        })
    return out, warnings


# --------------------------------------------------------------------------
# misc
# --------------------------------------------------------------------------
def read_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def write_json(path, obj):
    d = os.path.dirname(os.path.abspath(path))
    if d:
        os.makedirs(d, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2, sort_keys=False)
        fh.write("\n")


def write_text(path, text):
    d = os.path.dirname(os.path.abspath(path))
    if d:
        os.makedirs(d, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def as_list(x):
    if x is None:
        return []
    if isinstance(x, (list, tuple)):
        return list(x)
    return [x]


def norm_space(s):
    return re.sub(r"\s+", " ", (s or "")).strip()


CITE_MARK = re.compile(r"\[@([^\]]+)\]")
NUM_CITE = re.compile(r"\[(\d+(?:\s*[,-]\s*\d+)*)\]")
CLAIM_MARK = re.compile(r"<!--\s*([A-Za-z]+-\d+)\s*-->")
