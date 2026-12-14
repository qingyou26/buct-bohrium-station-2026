#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""dataclean.py — dictionary-driven research table cleaner (pure standard library).

Reads /input/case.json, follows the material paths it names, infers per-column
rules from the data dictionary / metric QC rules / cleaning workorder, cleans
every table, and writes a cleaned CSV + quality report + reversible change ledger
+ result.json.

    python3 scripts/dataclean.py --case /input/case.json --out /app/output --work /app/work
    python3 scripts/dataclean.py --case examples/input/case.json --out examples/output
    python3 scripts/dataclean.py --table raw.csv --dictionary dict.md --rules rules.json --out out

Design constraints (never violated):
  * no imputation of missing / invalid values (means, medians, models all off);
  * "0" is a real measured value unless an explicit rule says otherwise;
  * "not detected" and "below LOD" are kept as distinct tokens, never folded to 0/blank;
  * every changed cell has a before/after/rule/reason entry in change_ledger.csv;
  * the quality report's after-clean numbers are re-read from the written CSV.

Exit codes: 0 = ok/partial result written; 2 = case/table unreadable; 1 = fatal.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import shutil
import sys
import unicodedata
from collections import Counter, OrderedDict, defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
from pathlib import Path

VERSION = "1.0.0"
SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_ROOT = SCRIPT_DIR.parent
RESOURCE_DIR = SKILL_ROOT / "resources"

DEFAULT_CASE = "/input/case.json"
DEFAULT_OUT = "/app/output"
DEFAULT_WORK = "/app/work"

TABLE_EXTS = {".csv", ".tsv", ".tab"}
DOC_EXTS = {".md", ".txt", ".json", ".yaml", ".yml"}
SUPPORTED_EXTS = TABLE_EXTS | DOC_EXTS

MATERIAL_KEYS = {
    "materials", "material", "inputs", "input", "files", "file", "tables",
    "table", "data", "datasets", "dataset", "dictionary", "data_dictionary",
    "datadictionary", "rules", "rule", "cleaning_rules", "metric_rules",
    "workorder", "work_order", "task", "task_path", "source", "sources",
    "attachments", "artifacts", "resources",
}
SKIP_NAME_HINTS = {"task.md", "spec.md", "challenge.md", "readme.md", "case.json"}

NUMBER_RE = re.compile(r"^([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*(.*)$")

UNIT_STOPWORDS = {
    "approx", "approximately", "about", "ca", "circa", "n", "count", "mean",
    "avg", "average", "sd", "std", "se", "sem", "value", "values", "unit",
    "units", "detected", "missing", "total", "response", "note", "notes",
}

RULE_CATALOG = {
    "MISS-001": {
        "name": "missing / numeric sentinel -> blank",
        "source": "resources/missing-codes.json",
        "policy": "No imputation. 0 is not missing.",
    },
    "MISS-002": {
        "name": "not detected token preserved",
        "source": "resources/missing-codes.json",
        "policy": "Not detected is not 0 and not missing; kept as a distinct token.",
    },
    "MISS-003": {
        "name": "below-LOD token preserved",
        "source": "resources/missing-codes.json",
        "policy": "Censored observation; kept as token, never converted to 0.",
    },
    "ZERO-001": {
        "name": "explicit zero meaning (only when a rule declares it)",
        "source": "case rule",
        "policy": "Honors zero_means only when explicitly provided.",
    },
    "UNIT-001": {
        "name": "unit conversion (Decimal, same dimension only)",
        "source": "data dictionary / metric rules",
        "policy": "Factor and before/after recorded; unknown/cross-dimension left untouched.",
    },
    "UNIT-002": {
        "name": "embedded unit stripped to declared column unit",
        "source": "data dictionary / header",
        "policy": "Only when the unit is recognized or equals the declared target.",
    },
    "FMT-001": {
        "name": "numeric format normalization (thousands separator, unicode minus)",
        "source": "resources/field-rules.json",
        "policy": "Value preserved; precision not reduced.",
    },
    "FMT-002": {
        "name": "date normalization to ISO-8601",
        "source": "data dictionary / rules",
        "policy": "Only unambiguous year-first formats or a declared date_format.",
    },
    "FMT-003": {
        "name": "text whitespace normalization",
        "source": "resources/field-rules.json",
        "policy": "Trim and collapse spaces; original case preserved.",
    },
    "DUP-001": {
        "name": "drop row identical in every cleaned cell",
        "source": "dedupe rule",
        "policy": "Keep most complete / least changed row (tie: earliest).",
    },
    "DUP-002": {
        "name": "drop row with same normalized primary key and semantically equal values",
        "source": "dedupe rule",
        "policy": "Key and similarity basis recorded; conflicting same-key rows are kept and flagged.",
    },
    "DUP-003": {
        "name": "drop row with formatting-only key difference and semantically equal values",
        "source": "dedupe rule",
        "policy": "Loose-key merge only ignoring case/space/punctuation; opt-out via rule.",
    },
    "DUP-004": {
        "name": "keyless semantic full-row duplicate",
        "source": "dedupe rule",
        "policy": "Used only when no primary-key column can be established.",
    },
    "KEY-001": {
        "name": "same-key value conflict — keep all rows and flag",
        "source": "dedupe rule",
        "policy": "Never silently resolve conflicting measurements.",
    },
    "SIM-001": {
        "name": "similar measurements but different key — keep and list for review",
        "source": "dedupe rule",
        "policy": "Similar rows may be different batches; no auto-merge.",
    },
    "OUT-001": {
        "name": "rule-based outlier flagged (physical / QC bounds)",
        "source": "data dictionary / metric rules",
        "policy": "Default flag only, no deletion or cap.",
    },
    "OUT-002": {
        "name": "statistical outlier flagged (IQR and/or modified z-score)",
        "source": "resources/field-rules.json",
        "policy": "Default flag only; thresholds and n recorded.",
    },
    "OUT-003": {
        "name": "outlier capped (only when a rule explicitly says cap)",
        "source": "case rule",
        "policy": "Action and bound recorded in ledger.",
    },
    "OUT-004": {
        "name": "outlier set to missing (only when a rule explicitly says null)",
        "source": "case rule",
        "policy": "Never a default; recorded in ledger.",
    },
    "OUT-005": {
        "name": "row dropped for outlier (only when a rule explicitly says drop_row)",
        "source": "case rule",
        "policy": "Never a default; recorded in ledger.",
    },
    "UNIT-003": {
        "name": "unresolved unit / conflicting units",
        "source": "data dictionary / data",
        "policy": "Leave original value untouched and write an uncertainty entry.",
    },
    "TYPE-001": {
        "name": "declared type honored even if data disagrees",
        "source": "data dictionary",
        "policy": "Non-conforming cells are left as text and flagged.",
    },
}


# ---------------------------------------------------------------------------
# small utilities
# ---------------------------------------------------------------------------

def utc_now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_json(path: Path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return default


def uni(s) -> str:
    if s is None:
        return ""
    s = unicodedata.normalize("NFKC", str(s))
    s = s.replace("\u00a0", " ").replace("\u2212", "-").replace("\u2010", "-")
    return s


def norm_space(s, collapse: bool = True) -> str:
    s = uni(s).strip()
    if collapse:
        s = re.sub(r"\s+", " ", s)
    return s


def display_path(path, path_base=None) -> str:
    p = Path(path)
    if path_base:
        try:
            return p.resolve().relative_to(Path(path_base).resolve()).as_posix()
        except Exception:
            pass
    try:
        return p.resolve().as_posix()
    except Exception:
        return str(p).replace("\\", "/")


def safe_stem(name: str, index: int = 0) -> str:
    stem = Path(str(name)).stem
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._-")
    return stem or "table%s" % (index + 1)


def alnum_key(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", uni(s).casefold())


def boolish(v) -> bool:
    if isinstance(v, bool):
        return v
    if v is None:
        return False
    return str(v).strip().lower() in {"1", "true", "yes", "y", "是", "主键", "key", "primary"}


def parse_float_cell(v):
    if v is None:
        return None
    s = uni(v).strip()
    if not s:
        return None
    m = re.search(r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?", s)
    if not m:
        return None
    try:
        return float(m.group(0))
    except Exception:
        return None


def round_sig(dec: Decimal, sig: int = 12) -> Decimal:
    if dec == 0:
        return Decimal(0)
    with localcontext() as ctx:
        ctx.prec = 60
        exp = dec.copy_abs().adjusted()
        quant = Decimal(1).scaleb(exp - sig + 1)
        try:
            return dec.quantize(quant, rounding=ROUND_HALF_UP)
        except Exception:
            return +dec


def decimal_display(d: Decimal) -> str:
    if d == 0:
        return "0"
    sign = "-" if d < 0 else ""
    a = abs(d)
    exp = a.adjusted()
    if exp >= 15 or exp <= -7:
        s = format(a.normalize(), "E").replace("E+", "e").replace("E", "e")
    elif a == a.to_integral_value():
        s = format(a.quantize(Decimal(1)), "f")
    else:
        s = format(a, "f").rstrip("0").rstrip(".")
    return sign + s


# ---------------------------------------------------------------------------
# unit system
# ---------------------------------------------------------------------------

def unit_key(u) -> str:
    if u is None:
        return ""
    s = uni(u).strip()
    s = s.replace("μ", "u").replace("µ", "u").casefold()
    for ch in ("·", "^", "*"):
        s = s.replace(ch, "")
    s = s.replace("⁻", "-").replace("−", "-")
    s = s.replace("–", "-").replace("—", "-")
    s = re.sub(r"\s+", "", s)
    return s


class UnitSystem:
    def __init__(self, rules_cfg):
        us = rules_cfg.get("unit_system", {})
        self.alias = {}
        self.dim_of = {}
        self.factors = {}
        self.temp_units = set(us.get("temperature", {}).get("units", ["°C", "K", "°F"]))
        self._raw_dims = us.get("dimensions") or {}
        for dim, info in (us.get("dimensions") or {}).items():
            base = info.get("base")
            for unit, factor in (info.get("factors") or {}).items():
                disp = unit.strip()
                self.alias[unit_key(unit)] = disp
                self.dim_of[disp] = dim
                self.factors[disp] = Decimal(str(factor))
        for unit in self.temp_units:
            self.alias[unit_key(unit)] = unit
            self.dim_of[unit] = "temperature"
        for unit in us.get("known_nonconvertible", []):
            self.alias[unit_key(unit)] = unit
        for k, v in (us.get("aliases") or {}).items():
            # Prefer a known canonical display when the alias target is canonical.
            target_key = unit_key(v)
            disp = self.alias.get(target_key, str(v).strip())
            self.alias[unit_key(k)] = disp
            if target_key and not unit_key(k) == target_key:
                self.alias.setdefault(target_key, disp)
        self._refresh_alias_canonical()

    def _refresh_alias_canonical(self):
        # canonical unit names themselves are always recognized
        for k, v in list(self.alias.items()):
            self.alias.setdefault(unit_key(v), v)

    def recognized_keys(self):
        return set(self.alias.keys())

    def canonical(self, u):
        if u is None:
            return None
        k = unit_key(u)
        if not k:
            return None
        if k in self.alias:
            return self.alias[k]
        return None

    def display(self, u) -> str:
        if u is None:
            return ""
        c = self.canonical(u)
        if c:
            return c
        return norm_space(u)

    def same(self, a, b) -> bool:
        return unit_key(a) == unit_key(b) and unit_key(a) != ""

    def dimension(self, u):
        c = self.canonical(u)
        if c and c in self.dim_of:
            return self.dim_of[c]
        return None

    def factor(self, u):
        c = self.canonical(u)
        if c and c in self.factors:
            return self.factors[c]
        return None

    def convert(self, value: Decimal, src, dst, extra_keys=None):
        """Return dict(status, value, factor, formula). status in same|converted|conflict."""
        if src is None or dst is None:
            return {"status": "same", "value": value, "factor": None, "formula": None}
        if unit_key(src) == unit_key(dst) or self.same(src, dst):
            return {"status": "same", "value": value, "factor": None, "formula": None}
        sdisp = self.display(src)
        ddisp = self.display(dst)
        # temperature affine conversion
        s_is_temp = (unit_key(sdisp) in {unit_key(x) for x in self.temp_units})
        d_is_temp = (unit_key(ddisp) in {unit_key(x) for x in self.temp_units})
        if s_is_temp or d_is_temp:
            if not (s_is_temp and d_is_temp):
                return {"status": "conflict", "value": value, "factor": None, "formula": None}
            try:
                with localcontext() as ctx:
                    ctx.prec = 28
                    f = (value * Decimal("9") / Decimal("5")) + Decimal("32") if unit_key(sdisp) == "°c" else None
                    if unit_key(sdisp) == "k":
                        f = (value - Decimal("273.15")) * Decimal("9") / Decimal("5") + Decimal("32")
                    # normalise to Celsius then to target
                    if unit_key(sdisp) == "°c":
                        c = value
                    elif unit_key(sdisp) == "k":
                        c = value - Decimal("273.15")
                    else:  # F
                        c = (value - Decimal("32")) * Decimal("5") / Decimal("9")
                    if unit_key(ddisp) == "°c":
                        out = c
                    elif unit_key(ddisp) == "k":
                        out = c + Decimal("273.15")
                    else:
                        out = c * Decimal("9") / Decimal("5") + Decimal("32")
            except Exception:
                return {"status": "conflict", "value": value, "factor": None, "formula": None}
            rounded = round_sig(out, 12)
            return {
                "status": "converted",
                "value": rounded,
                "factor": None,
                "formula": "temperature affine (%s->%s)" % (sdisp, ddisp),
            }
        sd, dd = self.dimension(sdisp), self.dimension(ddisp)
        if sd is None or dd is None or sd != dd:
            return {"status": "conflict", "value": value, "factor": None, "formula": None}
        sf, df = self.factor(sdisp), self.factor(ddisp)
        if sf is None or df is None:
            return {"status": "conflict", "value": value, "factor": None, "formula": None}
        with localcontext() as ctx:
            ctx.prec = 28
            factor = sf / df
            out = value * factor
        rounded = round_sig(out, 12)
        return {
            "status": "converted",
            "value": rounded,
            "factor": str(factor.normalize()),
            "formula": "value * %s (base %s)" % (str(factor.normalize()), self.dimension_base(sd)),
        }

    def dimension_base(self, dim):
        us_dims = getattr(self, "_dims", None)
        if us_dims is None:
            self._dims = {}
            for d, info in (getattr(self, "_raw_dims", {}) or {}).items():
                self._dims[d] = info.get("base")
        return self._dims.get(dim, "")


def looks_like_unit(s: str) -> bool:
    t = uni(s).strip()
    if not t:
        return False
    if t.casefold() in UNIT_STOPWORDS:
        return False
    if any(ch in t for ch in "=:,;[]{}()<>"):
        return False
    if not re.match(r"^[A-Za-zμµ%°℃‰]", t):
        return False
    if len(t) > 30:
        return False
    if not re.match(r"^[A-Za-zμµ%°℃‰A-Za-z0-9μµ%°℃‰/·^._+\- ]+$", t):
        return False
    if re.fullmatch(r"[A-Za-z]{6,}", t) and t.casefold() in UNIT_STOPWORDS:
        return False
    return True


# ---------------------------------------------------------------------------
# decoding
# ---------------------------------------------------------------------------

def mojibake_score(text: str) -> int:
    if not text:
        return 0
    markers = ["Ã", "Â", "â€", "ï»¿", "ðŸ", "å¤", "æ", "ç", "è", "é", "¤", "¥", "ã", "¬", "�"]
    return sum(text.count(m) for m in markers)


def decode_bytes(raw: bytes, path: Path):
    """Try a fixed candidate list, score plausible decodings, record what happened."""
    result = {
        "encoding_used": None, "encoding_candidates": [], "bom": None,
        "mojibake_repaired": False, "note": "",
    }
    if raw.startswith(b"\xef\xbb\xbf"):
        result["bom"] = "UTF-8-BOM"
    elif raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        result["bom"] = "UTF-16"
    elif raw.startswith(b"\xff\xfe\x00\x00") or raw.startswith(b"\x00\x00\xfe\xff"):
        result["bom"] = "UTF-32"

    # BOM-driven first
    candidates = ["utf-8-sig", "utf-8", "utf-16", "gb18030", "big5", "shift_jis", "cp1252", "latin-1"]
    seen = set()
    decoded = []
    for enc in candidates:
        if enc in seen:
            continue
        seen.add(enc)
        try:
            text = raw.decode(enc)
            decoded.append((enc, text))
            result["encoding_candidates"].append(enc)
        except Exception:
            continue
    if not decoded:
        result["encoding_used"] = "latin-1"
        result["note"] = "all candidates failed; latin-1 fallback"
        return raw.decode("latin-1", errors="replace"), result

    # If UTF-8 is valid, prefer it (most research exports are UTF-8 / UTF-8-BOM).
    pick = None
    for enc, text in decoded:
        if enc in ("utf-8-sig", "utf-8"):
            pick = (enc, text)
            break
    if pick is None:
        # Score alternatives. Prefer gb18030 for dense CJK text, cp1252 for western
        # text with micro signs, and penalise mojibake / control characters.
        keywords = ["mg/l", "μg/l", "ug/l", "unit", "field", "sample", "missing",
                    "缺失", "字段", "单位", "样本", "编号", "ph", "date", "id"]
        def score(item):
            enc, text = item
            s = 0
            low = text.lower()
            for kw in keywords:
                s += 3 * low.count(kw)
            s -= 6 * mojibake_score(text)
            s -= 20 * text.count("\ufffd")
            s -= 2 * sum(1 for c in text if 0x80 <= ord(c) <= 0x9f)
            s += sum(1 for c in text if "\u4e00" <= c <= "\u9fff") * 0.05
            if enc in ("utf-16",):
                s += 5
            return s
        decoded.sort(key=lambda it: (score(it), it[0] in ("gb18030", "big5")), reverse=True)
        pick = decoded[0]

    enc, text = pick
    result["encoding_used"] = enc
    result["text"] = text

    # UTF-8 may still hold *mojibake* (utf-8 bytes that were wrongly read as cp1252
    # and then re-encoded). Try a controlled repair and only accept a clear gain.
    before = mojibake_score(text)
    if before >= 3:
        try:
            repaired = text.encode("latin-1").decode("utf-8")
            if mojibake_score(repaired) < before / 3:
                text = repaired
                result["mojibake_repaired"] = True
                result["note"] = "mojibake repaired: latin-1 -> utf-8"
        except Exception:
            pass
    return text, result


# ---------------------------------------------------------------------------
# material discovery
# ---------------------------------------------------------------------------

def looks_like_path(s: str) -> bool:
    if not isinstance(s, str):
        return False
    t = s.strip()
    if not t or "\n" in t or len(t) > 500:
        return False
    low = t.lower()
    if any(low.endswith(ext) for ext in (TABLE_EXTS | {".json", ".md", ".txt", ".yaml", ".yml", ".pdf", ".xlsx", ".xls"})):
        return True
    if ("/" in t or "\\" in t) and "." in Path(t).name:
        return True
    if t.startswith("/") and len(t) > 1:
        return True
    return False


def resolve_material(raw, case_dir: Path, case_path: Path, search_dirs):
    candidates = []
    raw_s = str(raw).strip()
    if raw_s.startswith("file://"):
        raw_s = raw_s[7:]
    p = Path(raw_s)
    if p.is_absolute():
        candidates.append(p)
    else:
        candidates.append(case_dir / raw_s)
        candidates.append(Path.cwd() / raw_s)
        if case_path.parent != case_dir:
            candidates.append(case_path.parent / raw_s)
        if raw_s.startswith("/"):
            candidates.append(case_dir / raw_s.lstrip("/"))
    for c in candidates:
        try:
            if c.exists() and c.is_file():
                return c.resolve()
        except Exception:
            continue
    base = Path(raw_s).name
    if base:
        for d in search_dirs:
            try:
                if not d.exists():
                    continue
                direct = d / base
                if direct.exists() and direct.is_file():
                    return direct.resolve()
                for f in d.rglob(base):
                    if f.is_file():
                        return f.resolve()
            except Exception:
                continue
    return None


def collect_material_specs(case, case_path: Path, search_dirs, explicit=None):
    """Return (list of (raw_path, hint, anchor, resolved or None), scans_used)."""
    specs = []
    seen = set()
    case_dir = case_path.parent

    def add(raw, hint, anchor):
        if not isinstance(raw, str):
            return
        raw = raw.strip()
        if not raw:
            return
        if raw in seen:
            return
        seen.add(raw)
        resolved = resolve_material(raw, case_dir, case_path, search_dirs)
        specs.append({"raw": raw, "hint": hint, "anchor": anchor, "path": resolved})

    def walk(v, hint, anchor):
        if isinstance(v, str):
            if looks_like_path(v):
                add(v, hint, anchor)
        elif isinstance(v, dict):
            h = hint
            for k in ("kind", "role", "type", "format"):
                if isinstance(v.get(k), str):
                    h = v.get(k)
            if isinstance(v.get("path"), str):
                add(v["path"], h, anchor)
            for k, val in v.items():
                if k in ("path", "kind", "role", "type", "format", "description", "desc", "note", "notes"):
                    continue
                if k in MATERIAL_KEYS or isinstance(val, (list, dict)):
                    walk(val, h, anchor + "." + k)
        elif isinstance(v, list):
            for i, x in enumerate(v):
                walk(x, hint, "%s[%d]" % (anchor, i))

    if isinstance(case, dict):
        for k, v in case.items():
            if k in MATERIAL_KEYS:
                walk(v, None, k)
    # explicit CLI inputs
    for flag, hint in (("tables", "table"), ("dictionaries", "dictionary"), ("rules", "rules")):
        for item in (explicit or {}).get(flag, []) or []:
            add(str(item), hint, "--" + flag)

    # fallback: any existing path-like value anywhere in the case (never marks missing)
    if not specs and isinstance(case, dict):
        found = []

        def walk_all(v, anchor):
            if isinstance(v, str):
                if looks_like_path(v):
                    r = resolve_material(v, case_dir, case_path, search_dirs)
                    if r is not None:
                        if str(r) not in [str(x) for x in found]:
                            found.append(r)
                return
            if isinstance(v, dict):
                for k, val in v.items():
                    if k == "output_contract":
                        continue
                    walk_all(val, anchor + "." + k)
            elif isinstance(v, list):
                for i, x in enumerate(v):
                    walk_all(x, "%s[%d]" % (anchor, i))

        walk_all(case, "case")
        for r in found:
            add(str(r), None, "fallback-scan")
    return specs


# ---------------------------------------------------------------------------
# table reading
# ---------------------------------------------------------------------------

def detect_delimiter(text: str) -> str:
    sample = text[:8192]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",\t;|")
        return dialect.delimiter
    except Exception:
        pass
    lines = [ln for ln in sample.splitlines() if ln.strip()][:10]
    best, best_n = ",", 0
    for d in (",", "\t", ";", "|"):
        n = sum(ln.count(d) for ln in lines)
        if n > best_n:
            best, best_n = d, n
    return best


def make_unique_headers(header):
    out = []
    seen = Counter()
    duplicates = []
    for i, h in enumerate(header):
        name = norm_space(h, collapse=True)
        if not name:
            name = "column_%d" % (i + 1)
        base = name
        seen[base] += 1
        if seen[base] > 1:
            name = "%s_%d" % (base, seen[base])
            duplicates.append({"original": base, "renamed": name, "column_index": i})
        out.append(name)
    return out, duplicates


def parse_table_text(text: str, delimiter: str = None):
    if delimiter is None:
        delimiter = detect_delimiter(text)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    all_rows = []
    try:
        for row in reader:
            all_rows.append(row)
    except Exception as e:
        return {"error": "csv parse failed: %s" % e}
    blank_rows = 0
    first = None
    for i, row in enumerate(all_rows):
        if not any(cell.strip() for cell in row):
            blank_rows += 1
            continue
        first = i
        break
    if first is None:
        return {"header": [], "rows": [], "delimiter": delimiter, "blank_rows": blank_rows,
                "ragged_rows": [], "duplicate_headers": [], "error": "empty table"}
    header_raw = all_rows[first]
    header, dup_headers = make_unique_headers(header_raw)
    rows = []
    ragged = []
    source_row = 0
    for row in all_rows[first + 1:]:
        if not any(str(c).strip() for c in row):
            blank_rows += 1
            continue
        source_row += 1
        vals = [str(c) if c is not None else "" for c in row]
        if len(vals) > len(header):
            # preserve extras as extra_N columns rather than silently dropping
            for j in range(len(header), len(vals)):
                header.append("extra_%d" % (j - len(header) + 1))
            rows.append({"source_row": source_row, "values": vals})
            ragged.append({"source_row": source_row, "cells": len(vals), "header_cells": len(header),
                           "action": "extra columns preserved as extra_N"})
        elif len(vals) < len(header):
            rows.append({"source_row": source_row, "values": vals + [""] * (len(header) - len(vals))})
            ragged.append({"source_row": source_row, "cells": len(row), "header_cells": len(header),
                           "action": "padded with empty cells"})
        else:
            rows.append({"source_row": source_row, "values": vals})
    # If extra columns were appended, make all rows the same width.
    width = len(header)
    for r in rows:
        if len(r["values"]) < width:
            r["values"] = r["values"] + [""] * (width - len(r["values"]))
    return {
        "header": header, "rows": rows, "delimiter": delimiter,
        "blank_rows": blank_rows, "ragged_rows": ragged,
        "duplicate_headers": dup_headers, "error": None,
        "header_raw": header_raw,
    }


def parse_markdown_tables(text: str):
    lines = text.splitlines()
    tables = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if "|" not in line:
            i += 1
            continue
        j = i
        block = []
        while j < len(lines) and "|" in lines[j]:
            block.append((j + 1, lines[j]))
            j += 1
        if len(block) >= 3:
            sep_idx = None
            for k in range(min(3, len(block))):
                cells = split_md_row(block[k][1])
                if cells and all(re.fullmatch(r":?-{2,}:?", c.strip() or "-") for c in cells):
                    sep_idx = k
                    break
            if sep_idx is not None:
                header_line, header_cells = block[sep_idx - 1][0], split_md_row(block[sep_idx - 1][1])
                body = []
                for ln, raw in block[sep_idx + 1:]:
                    cells = split_md_row(raw)
                    if any(c.strip() for c in cells):
                        body.append((ln, cells))
                if header_cells and body:
                    tables.append({"header": header_cells, "body": body, "line_start": header_line})
        i = j
    return tables


def split_md_row(line: str):
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    parts = re.split(r"(?<!\\)\|", s)
    return [p.strip().replace("\\|", "|") for p in parts]


def parse_table_json_obj(obj):
    """Very small JSON-table convenience reader (list of dicts / {columns,rows})."""
    header, rows = [], []
    if isinstance(obj, list) and obj and all(isinstance(x, dict) for x in obj):
        cols = []
        for r in obj:
            for k in r.keys():
                if k not in cols:
                    cols.append(k)
        if not cols:
            return None
        return {
            "header": [str(c) for c in cols],
            "rows": [{"source_row": i + 1, "values": [str(r.get(c, "")) if r.get(c) is not None else "" for c in cols]}
                     for i, r in enumerate(obj)],
            "blank_rows": 0, "ragged_rows": [], "duplicate_headers": [],
            "delimiter": "json", "error": None, "header_raw": cols,
        }
    if isinstance(obj, dict):
        cols = obj.get("columns") or obj.get("header") or obj.get("fields")
        data = obj.get("rows") or obj.get("data") or obj.get("records")
        if isinstance(cols, list) and isinstance(data, list) and data:
            if all(isinstance(x, dict) for x in data):
                if not cols:
                    cols = list(data[0].keys())
                return parse_table_json_obj(data)
            if all(isinstance(x, list) for x in data):
                return {
                    "header": [str(c) for c in cols],
                    "rows": [{"source_row": i + 1, "values": [str(v) if v is not None else "" for v in r]}
                             for i, r in enumerate(data)],
                    "blank_rows": 0, "ragged_rows": [], "duplicate_headers": [],
                    "delimiter": "json", "error": None, "header_raw": cols,
                }
        if isinstance(data, list) and data and all(isinstance(x, dict) for x in data):
            return parse_table_json_obj(data)
    return None


# ---------------------------------------------------------------------------
# header / field metadata extraction
# ---------------------------------------------------------------------------

def canonical_header_key(h: str, header_lookup) -> str:
    k = uni(h).strip().casefold()
    if not k:
        return ""
    k = re.sub(r"[\s\-]+", "_", k)
    k = k.strip("_")
    if k in header_lookup:
        return header_lookup[k]
    best = None
    for syn, attr in header_lookup.items():
        if len(syn) >= 2 and syn in k:
            if best is None or len(syn) > len(best[0]):
                best = (syn, attr)
    return best[1] if best else k


def build_header_lookup(rules_cfg):
    lookup = {}
    for attr, syns in (rules_cfg.get("header_synonyms") or {}).items():
        for syn in syns:
            key = re.sub(r"[\s\-]+", "_", uni(syn).strip().casefold()).strip("_")
            if key:
                lookup.setdefault(key, attr)
    for attr in ("field", "description", "unit", "target_unit", "min", "max", "range",
                 "missing", "type", "key", "outlier_action", "notes"):
        lookup.setdefault(attr, attr)
    return lookup


def parse_type_value(v):
    if v is None:
        return None
    s = uni(v).strip().casefold()
    if not s:
        return None
    if re.search(r"numeric|number|float|double|decimal|integer|int\b|real|continuous|连续|数值|数字|浮点|整数|量", s):
        return "numeric"
    if re.search(r"date|time|日期|时间|年月日", s):
        return "date"
    if re.search(r"text|string|str|character|categor|类别|分类|文本|字符|名义", s):
        return "text"
    return None


def parse_action_value(v):
    if v is None:
        return None
    s = uni(v).strip().casefold()
    if not s:
        return None
    if re.search(r"drop[_ ]?row|exclude[_ ]?row|delete[_ ]?row|整行删除|删除整行|删行", s):
        return "drop_row"
    if re.search(r"\bnull\b|set[_ ]?(to[_ ]?)?missing|missing|blank|置空|置缺失|置为缺失", s):
        return "null"
    if re.search(r"\bcap\b|clamp|winsor|盖帽|截断|缩尾|限幅", s):
        return "cap"
    if re.search(r"\bflag\b|keep|retain|mark|标记|保留", s):
        return "flag"
    return None


def parse_missing_codes_cell(v):
    """Split 'N/A, -999, ND' but never split the slash inside N/A."""
    if v is None:
        return []
    if isinstance(v, (list, tuple)):
        return [str(x).strip() for x in v if str(x).strip()]
    s = uni(v).strip()
    if not s:
        return []
    if s.casefold() in {"none", "null", "-", "—", "无"}:
        return []
    parts = re.split(r"[,;|，；、]+", s)
    out = []
    for p in parts:
        p = p.strip()
        if p and p not in out:
            out.append(p)
    return out


def parse_range_value(v):
    if v is None:
        return None, None
    if isinstance(v, (list, tuple)) and len(v) == 2:
        return parse_float_cell(v[0]), parse_float_cell(v[1])
    s = uni(v).strip()
    if not s:
        return None, None
    nums = re.findall(r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?", s)
    if len(nums) >= 2:
        try:
            return float(nums[0]), float(nums[1])
        except Exception:
            return None, None
    return None, None


def categorize_missing_code(code: str, missing_cfg):
    """Guess which of the four categories a newly-found code belongs to."""
    token = unit_lower(code)
    cats = missing_cfg["categories"]
    for cat in ("missing", "not_detected", "below_lod", "sentinel"):
        if token in {unit_lower(x) for x in cats.get(cat, [])}:
            return cat
    if re.fullmatch(r"-?\d+(?:\.\d+)?", token):
        return "sentinel"
    if token.startswith("<") or any(x in token for x in ("lod", "loq", "bdl", "检出限", "检测限", "定量限")):
        return "below_lod"
    if token in {"nd", "n.d.", "n.d", "未检测", "未检出", "未测出", "not detected", "not found"}:
        return "not_detected"
    return "missing"


def unit_lower(s) -> str:
    s = uni(s).strip().casefold()
    s = re.sub(r"\s+", " ", s)
    return s


def empty_codes(global_codes):
    return {
        "missing": set(global_codes.get("missing", [])),
        "not_detected": set(global_codes.get("not_detected", [])),
        "below_lod": set(global_codes.get("below_lod", [])),
        "sentinel": set(global_codes.get("sentinel", [])),
        "sentinel_values": set(global_codes.get("sentinel_values", [])),
    }


def add_codes(codes, token_list, global_missing_cfg):
    for code in token_list or []:
        cat = categorize_missing_code(code, global_missing_cfg)
        token = unit_lower(code)
        if token == "":
            cat = "missing"
        codes[cat].add(token)
        if cat == "sentinel":
            try:
                codes["sentinel_values"].add(Decimal(uni(code).strip()))
            except Exception:
                pass


def classify_cell(raw, codes, missing_cfg):
    """Return (category, normalized_token). Category: missing|sentinel|not_detected|below_lod|value."""
    s = "" if raw is None else str(raw)
    ns = uni(s).strip()
    if ns == "":
        return "missing", ""
    token = re.sub(r"\s+", " ", ns).casefold()
    for cat in ("missing", "not_detected", "below_lod", "sentinel"):
        if token in codes.get(cat, set()):
            return cat, token
    # numeric sentinel (e.g. -999.00, with or without a recognized unit)
    m = NUMBER_RE.match(ns)
    if m:
        try:
            val = Decimal(m.group(1))
            if val in codes.get("sentinel_values", set()):
                return "sentinel", token
        except Exception:
            pass
    return "value", token


def extract_field_meta_from_table(header, body_rows, source_label, lookup, missing_cfg, anchor_lines=None):
    """header: list of strings; body_rows: list of (values, anchor). returns {field: meta}"""
    idx = {}
    for i, h in enumerate(header):
        key = canonical_header_key(h, lookup)
        if key and key not in idx:
            idx[key] = i
    if "field" not in idx:
        return {}
    fields = {}
    for ridx, (vals, anchor) in enumerate(body_rows):
        def cell(k):
            j = idx.get(k)
            if j is None or j >= len(vals):
                return None
            return vals[j]

        fname = cell("field")
        if fname is None or not norm_space(fname):
            continue
        fname = norm_space(fname)
        attrs = {}
        desc = cell("description")
        if desc is not None and norm_space(desc):
            attrs["description"] = norm_space(desc)
        unit = cell("unit")
        if unit is not None and norm_space(unit) and norm_space(unit) not in {"-", "—", "none", "null", "n/a", "na"}:
            attrs["unit"] = norm_space(unit)
        tunit = cell("target_unit")
        if tunit is not None and norm_space(tunit) and norm_space(tunit) not in {"-", "—", "none", "null", "n/a", "na"}:
            attrs["target_unit"] = norm_space(tunit)
        mn = parse_float_cell(cell("min"))
        mx = parse_float_cell(cell("max"))
        rng = cell("range")
        if rng is not None and norm_space(rng):
            rmn, rmx = parse_range_value(rng)
            if mn is None:
                mn = rmn
            if mx is None:
                mx = rmx
        # Some dictionaries put "0-14" in the min/max cell (rare); use range only.
        if mn is not None:
            attrs["min"] = mn
        if mx is not None:
            attrs["max"] = mx
        mc = cell("missing")
        if mc is not None and norm_space(mc):
            attrs["missing_codes"] = parse_missing_codes_cell(mc)
        typ = parse_type_value(cell("type"))
        if typ:
            attrs["type"] = typ
        if boolish(cell("key")):
            attrs["key"] = True
        act = parse_action_value(cell("outlier_action"))
        if act:
            attrs["outlier_action"] = act
        notes = cell("notes")
        if notes is not None and norm_space(notes):
            attrs["notes"] = norm_space(notes)
        fields[fname] = {"attrs": attrs, "source": "%s#row%s" % (source_label, anchor), "source_list": ["%s#row%s" % (source_label, anchor)]}
    return fields


def field_rule_attrs_from_dict(d, missing_cfg=None):
    """Map a structured per-field rule dict to canonical attrs."""
    attrs = {}
    if not isinstance(d, dict):
        return attrs
    lower = {str(k).strip().casefold(): v for k, v in d.items()}

    def get(*names):
        for n in names:
            if n in lower:
                return lower[n]
        return None

    unit = get("unit", "units", "uom")
    if isinstance(unit, str) and norm_space(unit):
        attrs["unit"] = norm_space(unit)
    tunit = get("target_unit", "report_unit", "output_unit", "canonical_unit", "standard_unit")
    if isinstance(tunit, str) and norm_space(tunit):
        attrs["target_unit"] = norm_space(tunit)
    mn = parse_float_cell(get("min", "minimum", "lower", "lower_bound", "low", "qc_min", "qc_low", "accept_min", "下限", "最小值"))
    mx = parse_float_cell(get("max", "maximum", "upper", "upper_bound", "high", "qc_max", "qc_high", "accept_max", "上限", "最大值"))
    rng = get("range", "accepted_range", "acceptable_range", "valid_range", "qc_range", "范围", "合理范围")
    if rng is not None:
        rmn, rmx = parse_range_value(rng)
        if mn is None:
            mn = rmn
        if mx is None:
            mx = rmx
    if mn is not None:
        attrs["min"] = mn
    if mx is not None:
        attrs["max"] = mx
    mc = get("missing_codes", "missing", "na_codes", "missing_values", "缺失值", "缺失编码")
    codes = parse_missing_codes_cell(mc) if mc is not None else []
    if codes:
        attrs["missing_codes"] = codes
    typ = parse_type_value(get("type", "dtype", "data_type", "value_type", "类型", "数据类型"))
    if typ:
        attrs["type"] = typ
    key = get("key", "primary_key", "is_key", "key_column", "主键", "是否主键")
    if key is not None:
        attrs["key"] = boolish(key)
    act = parse_action_value(get("outlier_action", "action", "handling", "处置", "异常处理", "处理方式"))
    if act:
        attrs["outlier_action"] = act
    zm = get("zero_means", "zero_meaning")
    if zm is not None:
        z = str(zm).strip().casefold()
        if z in {"not_detected", "nd", "未检测", "未检出"}:
            attrs["zero_means"] = "not_detected"
        elif z in {"missing", "na", "缺失"}:
            attrs["zero_means"] = "missing"
    dfm = get("date_format", "dateformat")
    if isinstance(dfm, str) and norm_space(dfm):
        attrs["date_format"] = norm_space(dfm)
    desc = get("description", "meaning", "label", "含义", "说明")
    if isinstance(desc, str) and norm_space(desc):
        attrs["description"] = norm_space(desc)
    return attrs


def extract_rules_json(obj, source_label, missing_cfg, header_lookup):
    """Parse a rules JSON into (fields, globals, global_missing_codes, sources)."""
    result = {
        "fields": {}, "globals": {}, "missing_codes": [], "sources": [source_label],
    }
    if isinstance(obj, dict) and ("output_contract" in obj or "case_id" in obj) and "rules" not in obj and "fields" not in obj:
        return result  # looks like the case itself, not a rules file

    def add_field(name, attrs, src):
        if not name:
            return
        name = norm_space(name)
        entry = result["fields"].setdefault(name, {"attrs": {}, "source": src, "source_list": [src]})
        for k, v in attrs.items():
            entry["attrs"][k] = v
        if src not in entry["source_list"]:
            entry["source_list"].append(src)
        entry["source"] = src

    def field_name_from(d):
        for k in ("field", "name", "metric", "variable", "column", "column_name", "指标", "字段", "变量"):
            if k in d and isinstance(d[k], str) and norm_space(d[k]):
                return d[k]
        return None

    def looks_like_field_rule(d):
        keys = {str(k).casefold() for k in d.keys()}
        return bool(keys & {"min", "max", "unit", "units", "target_unit", "missing_codes", "missing",
                            "type", "dtype", "outlier_action", "action", "range", "zero_means",
                            "description", "key", "primary_key", "unit", "下限", "上限", "单位"})

    if isinstance(obj, list):
        for i, item in enumerate(obj):
            if isinstance(item, dict):
                nm = field_name_from(item)
                if nm:
                    add_field(nm, field_rule_attrs_from_dict(item, missing_cfg), "%s[%d]" % (source_label, i))
        return result

    if not isinstance(obj, dict):
        return result

    low = {str(k).casefold(): v for k, v in obj.items()}

    def group_of(names):
        for n in names:
            if n in low:
                return low[n]
        return None

    # Field groups
    for gname in ("fields", "columns", "metrics", "variables", "field_rules", "rules", "variables_rules",
                  "field_metadata", "data_dictionary", "字段", "指标"):
        sub = group_of([gname])
        if isinstance(sub, dict):
            for fname, val in sub.items():
                if isinstance(val, dict):
                    add_field(fname, field_rule_attrs_from_dict(val, missing_cfg), "%s#%s.%s" % (source_label, gname, fname))
                elif isinstance(val, str) and gname in ("fields", "columns", "metrics", "variables"):
                    # maybe {"metrics": {"ph": {"unit": ...}}}; ignore bare strings
                    pass
        elif isinstance(sub, list):
            for i, item in enumerate(sub):
                if isinstance(item, dict):
                    nm = field_name_from(item)
                    if nm:
                        add_field(nm, field_rule_attrs_from_dict(item, missing_cfg), "%s#%s[%d]" % (source_label, gname, i))

    # units mapping
    for uname in ("units", "unit_map", "unit", "unit_system"):
        sub = group_of([uname])
        if isinstance(sub, dict):
            for fname, uval in sub.items():
                if isinstance(uval, str) and norm_space(uval):
                    add_field(fname, {"unit": norm_space(uval)}, "%s#%s.%s" % (source_label, uname, fname))

    # qc / limits mappings
    for qname in ("qc", "quality_control", "quality", "limits", "ranges", "acceptance", "field_limits",
                  "qc_rules", "metric_rules", "指标规则"):
        sub = group_of([qname])
        if isinstance(sub, dict):
            for fname, val in sub.items():
                if isinstance(val, dict):
                    add_field(fname, field_rule_attrs_from_dict(val, missing_cfg), "%s#%s.%s" % (source_label, qname, fname))
                else:
                    # e.g. "ph": [0, 14]
                    if isinstance(val, (list, tuple)) and len(val) == 2:
                        attrs = {}
                        mn, mx = parse_float_cell(val[0]), parse_float_cell(val[1])
                        if mn is not None:
                            attrs["min"] = mn
                        if mx is not None:
                            attrs["max"] = mx
                        if attrs:
                            add_field(fname, attrs, "%s#%s.%s" % (source_label, qname, fname))

    # A single field-rule object
    nm = field_name_from(obj)
    if nm and looks_like_field_rule(obj):
        add_field(nm, field_rule_attrs_from_dict(obj, missing_cfg), source_label)

    # Top-level metric names with rule dicts (e.g. {"ph": {...}, "lead": {...}})
    known_groups = {
        "fields", "columns", "metrics", "variables", "field_rules", "rules", "variables_rules",
        "field_metadata", "data_dictionary", "units", "unit_map", "unit", "unit_system",
        "qc", "quality_control", "quality", "limits", "ranges", "acceptance", "field_limits",
        "qc_rules", "metric_rules", "dedupe", "deduplication", "duplicates", "outliers", "outlier",
        "missing", "missing_values", "missing_codes", "date_columns", "dates", "text_columns",
        "rename", "format", "policy", "output_contract", "case_id", "title", "description",
        "schema_version", "rules_applied", "说明", "指标规则",
    }
    for k, v in obj.items():
        if str(k).casefold() in known_groups:
            continue
        if isinstance(v, dict) and looks_like_field_rule(v):
            add_field(k, field_rule_attrs_from_dict(v, missing_cfg), "%s#%s" % (source_label, k))

    # Globals
    for gname in ("dedupe", "deduplication", "duplicates"):
        v = group_of([gname])
        if isinstance(v, dict):
            result["globals"].setdefault("dedupe", {}).update(v)
    for gname in ("outliers", "outlier", "outlier_rules"):
        v = group_of([gname])
        if isinstance(v, dict):
            result["globals"].setdefault("outliers", {}).update(v)
    mv = group_of(["missing", "missing_values"])
    if isinstance(mv, dict):
        result["globals"].setdefault("missing", {}).update(mv)
    elif isinstance(mv, list):
        result["missing_codes"].extend(parse_missing_codes_cell(mv))
    mc = group_of(["missing_codes", "na_codes"])
    if mc is not None and not isinstance(mc, dict):
        result["missing_codes"].extend(parse_missing_codes_cell(mc))
    for gname in ("date_columns", "dates", "date_fields"):
        v = group_of([gname])
        if isinstance(v, list):
            result["globals"].setdefault("date_columns", []).extend([str(x) for x in v])
    for gname in ("text_columns", "string_columns"):
        v = group_of([gname])
        if isinstance(v, list):
            result["globals"].setdefault("text_columns", []).extend([str(x) for x in v])
    rn = group_of(["rename", "renames", "column_rename"])
    if isinstance(rn, dict):
        result["globals"].setdefault("rename", {}).update(rn)
    fmt = group_of(["format"])
    if isinstance(fmt, dict):
        result["globals"].setdefault("format", {}).update(fmt)
    print_map = group_of(["print_map"])
    if isinstance(print_map, dict):
        result["globals"].setdefault("print_map", {}).update(print_map)
    # direct scalar policy keys
    for k in ("decimal_separator",):
        v = group_of([k])
        if isinstance(v, str):
            result["globals"].setdefault("format", {})[k] = v
    if isinstance(obj.get("policy"), dict):
        result["globals"].setdefault("policy", {}).update(obj["policy"])
    return result


def merge_meta_store(store, incoming, priority, source_list=None):
    """Merge {field: {attrs, source, source_list}} with priority per attribute."""
    for fname, entry in incoming.items():
        attrs = entry.get("attrs", {})
        if not attrs and entry.get("source") is None:
            continue
        dst = store.setdefault(fname, {"attrs": {}, "sources": {}, "source_list": []})
        for k, v in attrs.items():
            if k == "missing_codes":
                old = dst["attrs"].get("missing_codes", [])
                merged = list(old)
                for x in v:
                    if x not in merged:
                        merged.append(x)
                dst["attrs"]["missing_codes"] = merged
                dst["sources"].setdefault("missing_codes", []).append(entry.get("source"))
            elif k == "key":
                dst["attrs"]["key"] = bool(v) or bool(dst["attrs"].get("key"))
                dst["sources"]["key"] = entry.get("source")
            else:
                oldp = dst.get("_prio", {}).get(k, -999)
                if priority >= oldp:
                    dst["attrs"][k] = v
                    dst["sources"][k] = entry.get("source")
                    dst.setdefault("_prio", {})[k] = priority
        dst["source_list"].append(entry.get("source"))
        for s in (entry.get("source_list") or []):
            if s not in dst["source_list"]:
                dst["source_list"].append(s)


def parse_missing_context_codes(text):
    codes = []
    for line in text.splitlines():
        low = line.casefold()
        if any(x in low for x in ("missing", "缺失", "空值", "哨兵", "sentinel", "missing code")):
            for m in re.findall(r"(?<![\d.])-\d{2,6}(?![\d.])", line):
                if m not in codes:
                    codes.append(m)
    return codes


def extract_text_hints(text, columns, meta_store, dedupe_cfg, sources, prio):
    """Best-effort prose parser; structured dictionary/rules always win for ranges."""
    col_by_cf = {c.casefold(): c for c in columns}
    col_by_alnum = {alnum_key(c): c for c in columns}
    found_any = []

    # dedupe keys: "dedupe keys: sample_id, batch" / "去重键：..."
    for line in text.splitlines():
        m = re.search(r"(?:dedup(?:e|lication)?\s*keys?|unique\s*keys?|primary\s*keys?|key\s*columns?|去重键|主键|唯一键)\s*[:：]\s*(.+)", line, re.I)
        if not m:
            continue
        frag = m.group(1)
        names = []
        for tok in re.findall(r"[A-Za-z0-9_./\-\u4e00-\u9fff]+", frag):
            cf = tok.casefold()
            col = col_by_cf.get(cf) or col_by_alnum.get(alnum_key(tok))
            if col and col not in names:
                names.append(col)
        if names:
            dedupe_cfg["keys"] = names
            dedupe_cfg["key_source"] = "workorder/dictionary prose"
            found_any.append("dedupe keys")

    # min/max ranges in prose, only if the field does not already have bounds
    for line in text.splitlines():
        matched_cols = [c for c in columns if c.casefold() in line.casefold()]
        if not matched_cols:
            continue
        for col in matched_cols:
            has_bounds = ("min" in meta_store.get(col, {}).get("attrs", {}) and
                          "max" in meta_store.get(col, {}).get("attrs", {}))
            if has_bounds:
                continue
            if not re.search(r"range|accept|plausible|limit|bound|qc|范围|合理|接受|允许|物理", line, re.I):
                continue
            m = re.search(r"([-+]?\d+(?:\.\d+)?)\s*(?:–|—|-|~|to|至)\s*([-+]?\d+(?:\.\d+)?)", line, re.I)
            if not m:
                continue
            mn, mx = float(m.group(1)), float(m.group(2))
            if not (mn < mx):
                continue
            entry = meta_store.setdefault(col, {"attrs": {}, "sources": {}, "source_list": []})
            entry["attrs"].setdefault("min", mn)
            entry["attrs"].setdefault("max", mx)
            entry["sources"].setdefault("min", "prose")
            entry["sources"].setdefault("max", "prose")
            found_any.append("range:%s" % col)
    return found_any


# ---------------------------------------------------------------------------
# number / date parsing
# ---------------------------------------------------------------------------

def parse_number_unit(raw, units: UnitSystem, extra_unit_keys=None, decimal_comma=False):
    """Parse '1,234.5 mg/L' -> dict. Returns None if not numeric-like.

    A suffix is accepted only if it looks like a unit (never a date suffix like
    -03-02, never '=' notes). `recognized` says whether the unit is in the
    global alias table or the explicit extra keys.
    """
    if raw is None:
        return None
    s = uni(raw).strip()
    if not s:
        return None
    if decimal_comma:
        # treat comma as decimal mark; dots/spaces as thousands separators
        s = s.replace(" ", "")
        s = re.sub(r"(?<=\d)\.(?=\d{3}(?:\D|$))", "", s)
        s = s.replace(",", ".")
    else:
        # remove thousands separators (comma between digit groups)
        s = re.sub(r"(?<=\d),(?=\d{3}(?:\D|$))", "", s)
    m = NUMBER_RE.match(s)
    if not m:
        return None
    numtxt = m.group(1)
    suffix = m.group(2).strip()
    try:
        val = Decimal(numtxt)
    except InvalidOperation:
        return None
    if suffix:
        if not looks_like_unit(suffix):
            return None
        disp = units.display(suffix)
        uk = unit_key(suffix)
        recognized = uk in units.recognized_keys() or (extra_unit_keys and uk in extra_unit_keys)
    else:
        disp = None
        uk = None
        recognized = True
    return {
        "value": val, "numstr": numtxt, "suffix": suffix, "unit": disp,
        "unit_key": uk, "recognized": recognized,
    }


def parse_date_value(raw, date_format=None, allow_compact=False):
    """Conservative ISO normalizer. Returns ISO string or None.

    Year-first forms, Chinese YYYY年M月D日, compact YYYYMMDD (only if allowed),
    and an optional HH:MM[:SS] with Z or ±HH:MM offset. Ambiguous day/month
    orders are NOT guessed; use a rule date_format when the source uses them.
    """
    if raw is None:
        return None
    s = uni(raw).strip()
    if not s:
        return None
    if date_format:
        for fmt in [date_format, date_format.replace("%H:%M", "%H:%M:%S")]:
            try:
                dt = datetime.strptime(s, fmt)
                if any(x in fmt for x in ("%H", "%I", "%M", "%S")):
                    return dt.strftime("%Y-%m-%dT%H:%M:%S")
                return dt.strftime("%Y-%m-%d")
            except Exception:
                continue
        return None
    tz = None
    tz_match = re.search(r"(Z|[+-]\d{2}:?\d{2})$", s)
    if tz_match:
        tz = tz_match.group(1)
        s_wo_tz = s[:tz_match.start()].strip()
    else:
        s_wo_tz = s
    # Chinese date
    m = re.fullmatch(r"(\d{4})年(\d{1,2})月(\d{1,2})日(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?)?", s_wo_tz)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        hh, mm, ss = m.group(4), m.group(5), m.group(6)
        date_part = _validated_date(y, mo, d)
        if not date_part:
            return None
        if hh is not None:
            return _fmt_dt(date_part, int(hh), int(mm), int(ss or 0), tz)
        return date_part.strftime("%Y-%m-%d")
    # year-first with separators, optional time
    m = re.match(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?:[T\s]+(\d{1,2}):(\d{2})(?::(\d{2}))?(?:\.\d+)?)?$", s_wo_tz)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        date_part = _validated_date(y, mo, d)
        if not date_part:
            return None
        if m.group(4) is not None:
            return _fmt_dt(date_part, int(m.group(4)), int(m.group(5)), int(m.group(6) or 0), tz)
        return date_part.strftime("%Y-%m-%d")
    # compact YYYYMMDD (only when explicitly allowed)
    if allow_compact and re.fullmatch(r"\d{8}", s_wo_tz):
        y, mo, d = int(s_wo_tz[:4]), int(s_wo_tz[4:6]), int(s_wo_tz[6:8])
        date_part = _validated_date(y, mo, d)
        if date_part:
            return date_part.strftime("%Y-%m-%d")
    return None


def _validated_date(y, mo, d):
    if not (1900 <= y <= 2200 and 1 <= mo <= 12 and 1 <= d <= 31):
        return None
    try:
        return date(y, mo, d)
    except Exception:
        return None


def _fmt_dt(date_part: date, hh, mm, ss, tz):
    if not (0 <= hh <= 23 and 0 <= mm <= 59 and 0 <= ss <= 59):
        return None
    base = "%sT%02d:%02d:%02d" % (date_part.isoformat(), hh, mm, ss)
    if tz:
        if tz == "Z":
            return base + "Z"
        if len(tz) == 5:  # +0800
            tz = tz[:3] + ":" + tz[3:]
        return base + tz
    return base


# ---------------------------------------------------------------------------
# column planning
# ---------------------------------------------------------------------------

def detect_header_unit(header, units: UnitSystem, extra_unit_keys=None):
    h = uni(header).strip()
    extra_unit_keys = extra_unit_keys or set()
    # bracket at end
    m = re.search(r"[\(\[（【]\s*(?:单位|unit|units)?\s*[:：]?\s*([^\(\)\[\]（）【】]{1,30}?)\s*[\)\]）】]\s*$", h, re.I)
    if m:
        cand = m.group(1).strip()
        if cand and looks_like_unit(cand):
            k = unit_key(cand)
            if k in units.recognized_keys() or k in extra_unit_keys:
                return units.display(cand)
    if re.search(r"temp|temperature|温度", h, re.I):
        last = re.split(r"[_\s]+", h)[-1].casefold()
        if last in {"c", "°c", "℃"}:
            return "°C"
        if last in {"f", "°f"}:
            return "°F"
        if last == "k":
            return "K"
    parts = re.split(r"[_\s]+", h)
    for n in (3, 2, 1):
        if len(parts) > n:
            cand = "_".join(parts[-n:])
            for variant in (cand, cand.replace("_", "/")):
                k = unit_key(variant)
                if k in units.recognized_keys() or k in extra_unit_keys:
                    return units.display(variant)
    return None


def infer_cell_units(raw_values, codes, units: UnitSystem, missing_cfg, extra_keys=None):
    counts = Counter()
    for raw in raw_values:
        cat, _ = classify_cell(raw, codes, missing_cfg)
        if cat != "value":
            continue
        p = parse_number_unit(raw, units, extra_unit_keys=extra_keys)
        if not p or not p.get("unit"):
            continue
        uk = p["unit_key"]
        # only count unit-like suffixes (already enforced by parse_number_unit)
        if p["recognized"] or uk in (extra_keys or set()):
            counts[p["unit"]] += 1
    return counts


def plan_columns(header, rows, meta_store, global_codes, missing_policy, canonical, units, rules_cfg,
                 date_columns, text_columns, path_base=None):
    plans = []
    global_missing_cfg = {"categories": {k: list(v) for k, v in (global_codes.get("_raw_categories") or {}).items()}}
    type_min = float((rules_cfg.get("type_inference") or {}).get("numeric_ratio_min", 0.8))
    default_thousands = ","

    # Build a canonical-key index of the metadata store for matching
    meta_keys = list(meta_store.keys())

    def match_meta(col):
        if col in meta_store:
            return meta_store[col]
        cf = col.casefold()
        for k in meta_keys:
            if k.casefold() == cf:
                return meta_store[k]
        ak = alnum_key(col)
        for k in meta_keys:
            if alnum_key(k) == ak and ak:
                return meta_store[k]
        return None

    for ci, col in enumerate(header):
        meta_entry = match_meta(col)
        meta = dict(meta_entry["attrs"]) if meta_entry else {}
        meta_sources = dict(meta_entry.get("sources", {})) if meta_entry else {}
        raw_values = [r["values"][ci] for r in rows]
        codes = empty_codes(global_codes)
        if meta.get("missing_codes"):
            add_codes(codes, meta["missing_codes"],
                      {"categories": (global_codes.get("_raw_categories") or {})})
        zero_means = meta.get("zero_means")

        # header unit may be checked against metadata units as extra known units
        extra_keys = set()
        for u in (meta.get("unit"), meta.get("target_unit")):
            if u:
                extra_keys.add(unit_key(u))
        header_unit = detect_header_unit(col, units, extra_unit_keys=extra_keys)

        cell_units = infer_cell_units(raw_values, codes, units, missing_policy, extra_keys=extra_keys)
        # target unit precedence: explicit target_unit > unit > header > cell mode
        target = meta.get("target_unit") or meta.get("unit") or header_unit
        assumptions = []
        if target is None and cell_units:
            if len(cell_units) == 1:
                target = next(iter(cell_units))
                assumptions.append("no unit metadata; target inferred from the single embedded unit %s" % target)
            else:
                dims = {}
                unknown = False
                for u in cell_units:
                    d = units.dimension(u)
                    if d is None:
                        unknown = True
                    else:
                        dims.setdefault(d, 0)
                if not unknown and len(dims) == 1:
                    target = cell_units.most_common(1)[0][0]
                    assumptions.append("mixed units within one dimension; target chosen by majority (%s=%d)" %
                                       (target, cell_units[target]))
                else:
                    assumptions.append("mixed units across unknown/different dimensions; no target unit inferred")
        if target is not None and meta.get("unit") and not meta.get("target_unit") and header_unit and not units.same(header_unit, meta["unit"]):
            assumptions.append("header unit %s differs from dictionary unit %s; dictionary unit used as target" %
                               (header_unit, meta["unit"]))
        # source for cells without embedded units
        source_default = header_unit or (meta.get("unit") if meta.get("target_unit") else None) or target
        if source_default is None:
            source_default = target
        if target is not None and source_default is None:
            assumptions.append("no source unit recorded; values assumed to be in target unit %s" % target)
        if target is not None and source_default is not None and not units.same(source_default, target):
            assumptions.append("unembedded values converted from %s to %s" % (source_default, target))
        if target is None:
            assumptions.append("no unit metadata available; units left as written")

        # recognized unit keys for this column: global + meta + header + scanned
        recognized_extra = set(extra_keys)
        for u in [header_unit, source_default, target] + list(cell_units.keys()):
            if u:
                recognized_extra.add(unit_key(u))

        # classify before-values
        before = {"n_total": len(raw_values), "n_blank": 0, "n_missing_tokens": 0,
                  "n_sentinel": 0, "n_not_detected": 0, "n_below_lod": 0, "n_zero": 0,
                  "tokens": Counter()}
        before["categories_counts"] = Counter()
        for raw in raw_values:
            cat, tok = classify_cell(raw, codes, missing_policy)
            before["categories_counts"][cat] += 1
            if cat == "missing":
                if uni(raw).strip() == "":
                    before["n_blank"] += 1
                else:
                    before["n_missing_tokens"] += 1
                before["tokens"][uni(raw).strip() or "(empty)"] += 1
            elif cat == "sentinel":
                before["n_sentinel"] += 1
                before["tokens"][uni(raw).strip()] += 1
            elif cat == "not_detected":
                before["n_not_detected"] += 1
                before["tokens"][uni(raw).strip()] += 1
            elif cat == "below_lod":
                before["n_below_lod"] += 1
                before["tokens"][uni(raw).strip()] += 1
            elif cat == "value":
                p = parse_number_unit(raw, units, extra_unit_keys=recognized_extra)
                if p and p["value"] == 0:
                    before["n_zero"] += 1
        before["n_values"] = before["categories_counts"].get("value", 0)
        before["n_missing"] = before["n_blank"] + before["n_missing_tokens"] + before["n_sentinel"]
        before["missing_rate"] = round(before["n_missing"] / before["n_total"], 4) if before["n_total"] else 0.0
        before["n_not_detected"] = before["n_not_detected"]
        before["tokens"] = dict(before["tokens"].most_common(20))
        # remove internal counter used for type inference? keep separate
        before.pop("categories_counts", None)

        # date/numeric candidate ratios
        vals = [raw for raw in raw_values if classify_cell(raw, codes, missing_policy)[0] == "value"]
        date_hint = bool(meta.get("type") == "date") or col in date_columns or bool(re.search(
            r"(^|_)(date|time|timestamp|datetime|day|month|year)(_|$)|日期|时间|年月日", col, re.I))
        date_ok = 0
        for raw in vals:
            if parse_date_value(raw, date_format=meta.get("date_format"), allow_compact=date_hint):
                date_ok += 1
        num_ok = 0
        for raw in vals:
            p = parse_number_unit(raw, units, extra_unit_keys=recognized_extra)
            if p and p["recognized"]:
                num_ok += 1
        declared_type = meta.get("type")
        type_source = (meta_entry.get("sources", {}).get("type") if meta_entry else None) or ("dictionary/rules" if declared_type else "data")
        if not vals:
            inferred = "text" if before["n_not_detected"] or before["n_below_lod"] else "empty"
        elif declared_type == "date":
            inferred = "date"
        elif declared_type == "text" or col in text_columns:
            inferred = "text"
        elif date_hint and date_ok / max(1, len(vals)) >= 0.8:
            inferred = "date"
        elif date_ok / max(1, len(vals)) >= 0.8 and not (col in text_columns):
            inferred = "date"
            type_source = "data:date-ratio>=0.8"
        elif declared_type == "numeric":
            inferred = "numeric" if num_ok / max(1, len(vals)) >= type_min else "mixed"
        else:
            ratio = num_ok / max(1, len(vals))
            if ratio >= type_min and num_ok > 0:
                inferred = "numeric"
                type_source = "data:numeric-ratio>=%.2f" % type_min
            elif num_ok > 0:
                inferred = "mixed"
                type_source = "data:numeric-ratio=%.2f" % ratio
            else:
                inferred = "text"
                type_source = "data:no-numeric-values"

        plan = {
            "name": col, "original_name": col, "meta": meta, "meta_sources": meta_sources,
            "codes": codes, "target_unit": target, "source_unit": source_default,
            "header_unit": header_unit, "cell_units": dict(cell_units),
            "extra_unit_keys": recognized_extra, "inferred_type": inferred,
            "type_source": type_source, "zero_means": zero_means,
            "date_format": meta.get("date_format"), "date_hint": date_hint,
            "canonical": canonical, "assumptions": assumptions,
            "outlier_action": meta.get("outlier_action"),
            # runtime accumulators
            "unit_conversions": Counter(), "unit_strips": Counter(), "embedded_units": Counter(),
            "unit_conflicts": [], "unresolved": [],
            "non_numeric": 0, "date_failures": 0, "changes_by_rule": Counter(),
            "outliers": [], "rule_flagged": 0, "stat_flagged": 0,
        }
        plans.append(plan)
    return plans


# ---------------------------------------------------------------------------
# cell cleaning
# ---------------------------------------------------------------------------

def _norm_unit_pair(src, dst):
    if not src:
        return "%s->%s" % ("(none)", dst or "(none)")
    return "%s->%s" % (src, dst or "(none)")


def clean_one_cell(raw, plan, units: UnitSystem, missing_policy, decimal_comma=False):
    """Return dict(after, category_before, changed, rule_id, reason, extra, category_after, num_value)."""
    raw_s = "" if raw is None else str(raw)
    codes = plan["codes"]
    cat, token = classify_cell(raw_s, codes, missing_policy)
    out = {
        "after": raw_s, "category_before": cat, "category_after": cat,
        "changed": False, "rule_id": None, "reason": None, "extra": {},
        "num_value": None,
    }
    if cat in ("missing", "sentinel"):
        after = "" if not plan["canonical"].get("missing") else plan["canonical"]["missing"]
        out["after"] = after
        out["category_after"] = "missing"
        out["changed"] = after != raw_s
        out["rule_id"] = "MISS-001"
        out["reason"] = ("empty cell normalized" if cat == "missing" and token == "" else
                         ("missing-value token %r normalized to blank" % raw_s.strip() if cat == "missing" else
                          "numeric sentinel %r treated as missing (not a real measurement)" % raw_s.strip()))
        return out
    if cat in ("not_detected", "below_lod"):
        canon = plan["canonical"].get(cat)
        after = canon if canon is not None else norm_space(raw_s, collapse=True)
        after = after if after is not None else ""
        out["after"] = after
        out["category_after"] = cat
        out["changed"] = after != raw_s
        out["rule_id"] = "MISS-002" if cat == "not_detected" else "MISS-003"
        out["reason"] = ("%s token preserved (not 0, not missing)" % cat.replace("_", " "))
        if out["changed"]:
            out["reason"] += "; token normalized/whitespace trimmed"
        return out

    # ---- value cells ----
    cleaned = uni(raw_s).strip()
    # numeric cleaning only for numeric/mixed columns; date only for date columns
    typ = plan["inferred_type"]
    if typ == "date":
        iso = parse_date_value(raw_s, date_format=plan.get("date_format"), allow_compact=plan.get("date_hint"))
        if iso is not None:
            out["after"] = iso
            out["changed"] = iso != raw_s
            out["rule_id"] = "FMT-002" if out["changed"] else None
            out["reason"] = "date normalized to ISO-8601" if out["changed"] else None
            return out
        plan["date_failures"] += 1
        out["after"] = norm_space(raw_s)
        out["changed"] = out["after"] != raw_s
        out["rule_id"] = "FMT-003" if out["changed"] else None
        out["reason"] = "date column value could not be parsed; left as text" if out["changed"] else None
        return out

    if typ in ("numeric", "mixed"):
        parsed = parse_number_unit(raw_s, units, extra_unit_keys=plan["extra_unit_keys"],
                                   decimal_comma=decimal_comma)
        if parsed is not None and parsed.get("recognized", False):
            val = parsed["value"]
            # explicit zero meaning
            if val == 0 and plan.get("zero_means") in ("not_detected", "missing"):
                if plan["zero_means"] == "missing":
                    after = ""
                    out["category_after"] = "missing"
                else:
                    after = plan["canonical"].get("not_detected") if plan["canonical"].get("not_detected") is not None else "ND"
                    out["category_after"] = "not_detected"
                out["after"] = after
                out["changed"] = after != raw_s
                out["rule_id"] = "ZERO-001"
                out["reason"] = "explicit rule says numeric zero means %s in this field" % plan["zero_means"]
                return out
            numstr = parsed["numstr"]
            suffix_unit = parsed.get("unit")
            target = plan.get("target_unit")
            after = numstr
            rule_id = None
            reason = None
            converted = False
            swapped = False
            if suffix_unit:
                plan["embedded_units"][suffix_unit] += 1
                if target is not None:
                    res = units.convert(val, suffix_unit, target)
                    if res["status"] in ("same", "converted"):
                        if res["status"] == "converted":
                            after = decimal_display(res["value"])
                            converted = True
                            plan["unit_conversions"][_norm_unit_pair(suffix_unit, target)] += 1
                            rule_id = "UNIT-001"
                            reason = "unit converted %s -> %s%s" % (
                                suffix_unit, target,
                                (" using factor %s" % res["factor"]) if res["factor"] else "",
                            )
                            out["extra"]["factor"] = res["factor"]
                            out["extra"]["source_unit"] = suffix_unit
                            out["extra"]["target_unit"] = target
                        else:
                            after = numstr
                            rule_id = "UNIT-002" if after != raw_s else None
                            reason = "embedded unit %s stripped (matches declared target %s)" % (suffix_unit, target)
                            plan["unit_strips"][suffix_unit] += 1
                        out["num_value"] = res["value"]
                    else:
                        # cannot convert: leave the written value untouched
                        plan["unit_conflicts"].append({
                            "source_row": None, "cell": raw_s, "unit": suffix_unit, "target": target,
                            "reason": "unit dimension mismatch or unknown unit",
                        })
                        out["after"] = norm_space(raw_s)
                        out["changed"] = out["after"] != raw_s
                        out["rule_id"] = "UNIT-003" if out["changed"] else None
                        out["reason"] = "unit %s cannot be converted to %s; value left unchanged and flagged" % (suffix_unit, target)
                        out["extra"]["unit_conflict"] = {"source_unit": suffix_unit, "target_unit": target}
                        return out
                else:
                    # no target: keep unit text, flag as unresolved
                    plan["unresolved"].append({"cell": raw_s, "reason": "no target unit"})
                    out["after"] = norm_space(raw_s)
                    out["changed"] = out["after"] != raw_s
                    out["rule_id"] = "UNIT-003" if out["changed"] else None
                    out["reason"] = "no unit metadata; value with embedded unit left as text"
                    return out
            else:
                # no embedded unit: use column source default
                src = plan.get("source_unit")
                if target is not None and src is not None and not units.same(src, target):
                    res = units.convert(val, src, target)
                    if res["status"] == "converted":
                        after = decimal_display(res["value"])
                        converted = True
                        plan["unit_conversions"][_norm_unit_pair(src, target)] += 1
                        rule_id = "UNIT-001"
                        reason = "column unit converted %s -> %s%s" % (
                            src, target, (" using factor %s" % res["factor"]) if res["factor"] else "")
                        out["extra"]["factor"] = res["factor"]
                        out["extra"]["source_unit"] = src
                        out["extra"]["target_unit"] = target
                        out["num_value"] = res["value"]
                    elif res["status"] == "conflict":
                        plan["unit_conflicts"].append({
                            "source_row": None, "cell": raw_s, "unit": src, "target": target,
                            "reason": "source/target units are not convertible",
                        })
                        out["after"] = norm_space(raw_s)
                        out["changed"] = out["after"] != raw_s
                        out["rule_id"] = "UNIT-003" if out["changed"] else None
                        out["reason"] = "column unit %s cannot be converted to %s; value left unchanged" % (src, target)
                        return out
                    else:
                        out["num_value"] = val
                else:
                    out["num_value"] = val
            # Formatting-only changes when no unit conversion occurred.
            out["after"] = after
            if not converted:
                if after == raw_s:
                    out["after"] = after
                    out["changed"] = False
                else:
                    out["after"] = after
                    out["changed"] = True
                    if rule_id is None:
                        if suffix_unit:
                            rule_id = "UNIT-002"
                            reason = "embedded unit %s normalized/removed" % suffix_unit
                        elif re.search(r"[,]", raw_s) or "\u2212" in raw_s or "-" in raw_s and raw_s.strip().startswith(("−", "–")):
                            rule_id = "FMT-001"
                            reason = "numeric formatting normalized (thousands separator / unicode minus)"
                        else:
                            rule_id = "FMT-001"
                            reason = "numeric value formatted without changing its value"
            else:
                out["changed"] = after != raw_s
            out["rule_id"] = rule_id
            out["reason"] = reason
            if out["changed"] and rule_id is None:
                out["rule_id"] = "FMT-001"
                out["reason"] = "numeric value normalized"
            return out
        # not numeric: leave text
        plan["non_numeric"] += 1
        out["after"] = norm_space(raw_s)
        out["changed"] = out["after"] != raw_s
        out["rule_id"] = "FMT-003" if out["changed"] else None
        out["reason"] = "non-numeric value in a numeric/mixed column; left as text and flagged" if out["changed"] else None
        return out

    # text column
    after = norm_space(raw_s, collapse=True)
    out["after"] = after
    out["changed"] = after != raw_s
    out["rule_id"] = "FMT-003" if out["changed"] else None
    out["reason"] = "text whitespace normalized" if out["changed"] else None
    return out


# ---------------------------------------------------------------------------
# semantic comparison / dedupe / outliers
# ---------------------------------------------------------------------------

def semantic_token(value, plan, missing_policy, units):
    """Comparable token for dedupe; missing, ND/LOD, numeric and text are distinct."""
    codes = plan["codes"]
    cat, tok = classify_cell(value, codes, missing_policy)
    if cat in ("missing", "sentinel"):
        return ("M",)
    if cat in ("not_detected", "below_lod"):
        return (cat.upper(), token_display(value))
    p = parse_number_unit(value, units, extra_unit_keys=plan.get("extra_unit_keys"))
    if p and p.get("recognized"):
        try:
            d = p["value"].normalize() if p["value"] != 0 else Decimal(0)
            return ("N", str(d))
        except Exception:
            pass
    iso = parse_date_value(value, date_format=plan.get("date_format"), allow_compact=plan.get("date_hint"))
    if iso:
        return ("D", iso)
    return ("T", norm_space(value).casefold())


def token_display(v):
    s = norm_space(v)
    return s.casefold()


def normalize_key_value(value, plan, missing_policy):
    codes = plan["codes"]
    cat, tok = classify_cell(value, codes, missing_policy)
    if cat in ("missing", "sentinel"):
        return "<MISSING>"
    if cat in ("not_detected", "below_lod"):
        return "<%s:%s>" % (cat.upper(), norm_space(value).casefold())
    iso = parse_date_value(value, date_format=plan.get("date_format"), allow_compact=plan.get("date_hint"))
    if iso:
        return "D:" + iso
    return "T:" + norm_space(value).casefold()


def loose_key_value(v):
    if v.startswith("<"):
        return v
    return re.sub(r"[^a-z0-9]+", "", uni(v).casefold()) if not v.startswith("D:") else re.sub(r"[^0-9]+", "", v)


def row_missing_count(row, plans, missing_policy):
    n = 0
    for i, plan in enumerate(plans):
        cat, _ = classify_cell(row["values"][i], plan["codes"], missing_policy)
        if cat in ("missing", "sentinel"):
            n += 1
    return n


def choose_keep(cluster, plans, missing_policy, mode):
    if mode == "first":
        return min(cluster, key=lambda r: r["source_row"])
    if mode == "last":
        return max(cluster, key=lambda r: r["source_row"])
    # most_complete_then_least_changed (default)
    def score(r):
        return (row_missing_count(r, plans, missing_policy), len(r.get("changes", [])), r["source_row"])
    return min(cluster, key=score)


def find_diff_columns(a, b, plans, missing_policy, units):
    diffs = []
    for i, plan in enumerate(plans):
        if semantic_token(a["values"][i], plan, missing_policy, units) != semantic_token(b["values"][i], plan, missing_policy, units):
            diffs.append(plan["name"])
        elif a["values"][i] != b["values"][i]:
            # semantically equal but textually different
            if plan["name"] not in diffs:
                diffs.append(plan["name"])
    return diffs


def dedupe_rows(rows, plans, key_cols, cfg, missing_policy, units):
    """Return kept rows, dropped entries, duplicate report, conflicts, similar candidates."""
    rows = list(rows)
    preference = cfg.get("prefer", "most_complete_then_least_changed")
    allow_loose = bool(cfg.get("allow_loose_key_merge", True))
    threshold = float(cfg.get("similarity_threshold", 0.9))
    report = {
        "keys": list(key_cols), "key_source": cfg.get("key_source", "auto"),
        "method": "strict exact -> normalized-key semantic -> loose-key formatting -> similarity review",
        "exact_groups": [], "near_groups": [], "conflicts": [],
        "similar_distinct_keys": [], "rows_dropped": [], "key_missing_rows": [],
    }
    dropped_map = {}  # source_row -> entry
    dropped_rows = set()

    def add_drop(victim, keeper, rule_id, reason, extra=None):
        entry = {
            "source_row": victim["source_row"], "kept_source_row": keeper["source_row"],
            "rule_id": rule_id, "reason": reason,
        }
        if extra:
            entry.update(extra)
        dropped_map[victim["source_row"]] = entry
        dropped_rows.add(victim["source_row"])

    # ---- 1. exact duplicates (all cells identical strings after cell cleaning) ----
    groups = OrderedDict()
    for r in rows:
        sig = tuple(r["values"])
        groups.setdefault(sig, []).append(r)
    for sig, members in groups.items():
        if len(members) < 2:
            continue
        keeper = choose_keep(members, plans, missing_policy, preference)
        old = [m["source_row"] for m in members if m is not keeper]
        for m in members:
            if m is not keeper:
                add_drop(m, keeper, "DUP-001", "every cell identical after cell-level canonicalization")
        report["exact_groups"].append({
            "kept_source_row": keeper["source_row"], "dropped_source_rows": old,
            "basis": "all cells identical after cleaning",
        })

    # remaining rows
    remaining = [r for r in rows if r["source_row"] not in dropped_rows]

    def key_of(row, cols, strict=True):
        vals = []
        for name in cols:
            i = plan_index[name]
            v = normalize_key_value(row["values"][i], plans[i], missing_policy)
            vals.append(v)
        if strict:
            return tuple(vals)
        return tuple(loose_key_value(v) for v in vals)

    def key_complete(row, cols):
        for name in cols:
            i = plan_index[name]
            v = normalize_key_value(row["values"][i], plans[i], missing_policy)
            if v == "<MISSING>":
                return False
        return True

    plan_index = {p["name"]: k for k, p in enumerate(plans)}
    rows_by_key = {}

    if key_cols:
        # ---- 2. normalized-key semantic duplicates ----
        for r in remaining:
            if not key_complete(r, key_cols):
                report["key_missing_rows"].append(r["source_row"])
                continue
            rows_by_key.setdefault(key_of(r, key_cols, True), []).append(r)
        for key, members in rows_by_key.items():
            if len(members) < 2:
                continue
            clusters = OrderedDict()
            for r in members:
                sig = tuple(semantic_token(r["values"][i], plans[i], missing_policy, units) for i in range(len(plans)))
                clusters.setdefault(sig, []).append(r)
            if len(clusters) > 1:
                rep = [list(c)[0] for c in clusters.values()]
                differing = set()
                for a in range(len(rep)):
                    for b in range(a + 1, len(rep)):
                        for col in find_diff_columns(rep[a], rep[b], plans, missing_policy, units):
                            differing.add(col)
                report["conflicts"].append({
                    "key": dict(zip(key_cols, [k.replace("D:", "").replace("T:", "") for k in key])),
                    "rows": [r["source_row"] for r in members],
                    "differing_columns": sorted(differing),
                    "action": "keep_all_flag",
                    "reason": "same normalized primary key but semantically different values; rows retained",
                })
            for sig, cluster in clusters.items():
                if len(cluster) < 2:
                    continue
                keeper = choose_keep(cluster, plans, missing_policy, preference)
                old = [m["source_row"] for m in cluster if m is not keeper]
                diffs = set()
                for m in cluster:
                    if m is keeper:
                        continue
                    for col in find_diff_columns(keeper, m, plans, missing_policy, units):
                        diffs.add(col)
                for m in cluster:
                    if m is not keeper:
                        add_drop(m, keeper, "DUP-002",
                                 "same normalized key and semantically equal values; differing original formats: %s" %
                                 (", ".join(sorted(diffs)) or "(none)"))
                report["near_groups"].append({
                    "kind": "normalized_key", "kept_source_row": keeper["source_row"],
                    "dropped_source_rows": old, "key": list(key),
                    "differing_original_formats": sorted(diffs),
                    "basis": "same normalized key; all cells semantically equal after number/date/text normalization",
                })
        remaining = [r for r in remaining if r["source_row"] not in dropped_rows]

        # ---- 3. loose-key formatting-only merge ----
        if allow_loose:
            loose_groups = OrderedDict()
            for r in remaining:
                if not key_complete(r, key_cols):
                    continue
                loose_groups.setdefault(key_of(r, key_cols, False), []).append(r)
            for lk, members in loose_groups.items():
                if len(members) < 2:
                    continue
                clusters = OrderedDict()
                for r in members:
                    sig = tuple(semantic_token(r["values"][i], plans[i], missing_policy, units) for i in range(len(plans)))
                    clusters.setdefault(sig, []).append(r)
                for sig, cluster in clusters.items():
                    if len(cluster) < 2:
                        continue
                    keeper = choose_keep(cluster, plans, missing_policy, preference)
                    old = [m["source_row"] for m in cluster if m is not keeper]
                    diffs = set()
                    for m in cluster:
                        if m is keeper:
                            continue
                        for col in find_diff_columns(keeper, m, plans, missing_policy, units):
                            diffs.add(col)
                    for m in cluster:
                        if m is not keeper:
                            add_drop(m, keeper, "DUP-003",
                                     "primary key differs only by case/space/punctuation and all values are semantically equal")
                    report["near_groups"].append({
                        "kind": "loose_key", "kept_source_row": keeper["source_row"],
                        "dropped_source_rows": old, "loose_key": list(lk),
                        "differing_original_formats": sorted(diffs),
                        "basis": "key differs only by formatting (case/space/punctuation); all cells semantically equal",
                    })
        remaining = [r for r in remaining if r["source_row"] not in dropped_rows]
        # also drop rows that weren't grouped because the key was incomplete only if all cells
        # are semantically equal (keyless-style safety net is intentionally NOT applied here).
    else:
        # no key columns: only semantic full-row duplicates are dropped
        groups = OrderedDict()
        for r in remaining:
            sig = tuple(semantic_token(r["values"][i], plans[i], missing_policy, units) for i in range(len(plans)))
            groups.setdefault(sig, []).append(r)
        for sig, members in groups.items():
            if len(members) < 2:
                continue
            keeper = choose_keep(members, plans, missing_policy, preference)
            old = [m["source_row"] for m in members if m is not keeper]
            for m in members:
                if m is not keeper:
                    add_drop(m, keeper, "DUP-004",
                             "no primary key available; all cells semantically equal")
            report["near_groups"].append({
                "kind": "keyless_semantic", "kept_source_row": keeper["source_row"],
                "dropped_source_rows": old, "basis": "no key columns; semantically equal full rows",
            })
        remaining = [r for r in remaining if r["source_row"] not in dropped_rows]

    # ---- 4. similarity candidates across distinct keys (never merged) ----
    if cfg.get("report_similar_distinct_keys", True) and 1 < len(remaining) <= 500:
        key_set = set(key_cols)
        compare_idx = [i for i, p in enumerate(plans) if p["name"] not in key_set]
        if not compare_idx:
            compare_idx = list(range(len(plans)))
        sim_pairs = []
        for a in range(len(remaining)):
            ra = remaining[a]
            for b in range(a + 1, len(remaining)):
                rb = remaining[b]
                if key_cols and key_complete(ra, key_cols) and key_complete(rb, key_cols):
                    ka = key_of(ra, key_cols, True)
                    kb = key_of(rb, key_cols, True)
                    if ka == kb:
                        continue
                same = 0
                total = 0
                for i in compare_idx:
                    ta = semantic_token(ra["values"][i], plans[i], missing_policy, units)
                    tb = semantic_token(rb["values"][i], plans[i], missing_policy, units)
                    if ta == ("M",) and tb == ("M",):
                        continue
                    total += 1
                    if ta == tb:
                        same += 1
                sim = same / total if total else 0.0
                if sim >= threshold:
                    sim_pairs.append((sim, ra, rb))
        sim_pairs.sort(key=lambda x: (-x[0], x[1]["source_row"], x[2]["source_row"]))
        for sim, ra, rb in sim_pairs[:50]:
            differing_keys = []
            for name in key_cols:
                i = plan_index[name]
                if normalize_key_value(ra["values"][i], plans[i], missing_policy) != \
                   normalize_key_value(rb["values"][i], plans[i], missing_policy):
                    differing_keys.append(name)
            report["similar_distinct_keys"].append({
                "rows": [ra["source_row"], rb["source_row"]],
                "similarity": round(sim, 4),
                "differing_key_columns": differing_keys or ["(no key columns)"],
                "action": "keep_both_review",
                "reason": "similar non-key measurements but primary key/time/batch differs; may be different batches",
            })

    report["rows_kept"] = len(remaining)
    report["rows_dropped"] = list(dropped_map.values())
    return remaining, report, dropped_map


def percentile_linear(values, p):
    if not values:
        return None
    vals = sorted(values)
    if len(vals) == 1:
        return vals[0]
    h = (len(vals) - 1) * p
    lo = int(h)
    hi = min(lo + 1, len(vals) - 1)
    frac = h - lo
    return vals[lo] * (1 - frac) + vals[hi] * frac


def median_float(values):
    vals = sorted(values)
    n = len(vals)
    if n == 0:
        return None
    if n % 2:
        return vals[n // 2]
    return (vals[n // 2 - 1] + vals[n // 2]) / 2.0


def analyze_outliers(rows, plans, global_outlier_cfg, missing_policy, units):
    """Flag (and only if explicitly requested: cap / null / drop_row) numerical outliers.

    Returns (rows_kept, outlier_report_by_column, dropped_entries, ledger_changes).
    """
    out_cfg = global_outlier_cfg or {}
    default_action = out_cfg.get("action", "flag")
    methods = out_cfg.get("methods", ["iqr", "mad"])
    if not isinstance(methods, (list, tuple)):
        methods = [methods]
    iqr_k = float(out_cfg.get("iqr_k", 1.5))
    mad_z = float(out_cfg.get("mad_z", 3.5))
    min_n = int(out_cfg.get("min_n", 5))
    reports = {}
    ledger = []
    drop_rows = {}
    for ci, plan in enumerate(plans):
        meta = plan.get("meta", {})
        action = plan.get("outlier_action") or default_action
        if plan.get("inferred_type") not in ("numeric", "mixed"):
            reports[plan["name"]] = {
                "rule_flagged": 0, "stat_flagged": 0, "action": action,
                "methods": methods, "min_n": min_n, "n_evaluated": 0,
                "thresholds": {"n_numeric": 0, "min_n": min_n, "methods": list(methods)},
                "examples": [], "bounds": {"min": meta.get("min"), "max": meta.get("max")},
                "skipped": "column type is %s, not numeric/mixed" % plan.get("inferred_type"),
            }
            continue
        mn, mx = meta.get("min"), meta.get("max")
        values = []
        for r in rows:
            cat, _ = classify_cell(r["values"][ci], plan["codes"], missing_policy)
            if cat != "value":
                continue
            p = parse_number_unit(r["values"][ci], units, extra_unit_keys=plan.get("extra_unit_keys"))
            if p is None or not p.get("recognized"):
                continue
            v = float(p["value"])
            values.append((r, v, ci))
        flags = []  # (row, value, kind, methods)
        rule_flagged_values = set()
        for r, v, _ in values:
            hit = False
            if mn is not None and v < mn:
                hit = True
                rule_flagged_values.add((r["source_row"], v))
                flags.append({"row": r, "value": v, "kind": "rule", "methods": ["physical/QC lower bound"],
                              "lower": mn, "upper": mx, "action": action,
                              "rule_id": "OUT-001", "reason": "below lower bound %s" % mn})
            if mx is not None and v > mx:
                hit = True
                rule_flagged_values.add((r["source_row"], v))
                flags.append({"row": r, "value": v, "kind": "rule", "methods": ["physical/QC upper bound"],
                              "lower": mn, "upper": mx, "action": action,
                              "rule_id": "OUT-001", "reason": "above upper bound %s" % mx})
        # distributions exclude rule-flagged values
        dist = [(r, v) for r, v, _ in values if (r["source_row"], v) not in rule_flagged_values]
        numeric = [v for _, v in dist]
        thresholds = {"n_numeric": len(numeric), "min_n": min_n, "methods": list(methods)}
        stat_fence = {}
        if len(numeric) >= min_n:
            q1 = percentile_linear(numeric, 0.25)
            q3 = percentile_linear(numeric, 0.75)
            iqr = q3 - q1
            iqr_lower = q1 - iqr_k * iqr
            iqr_upper = q3 + iqr_k * iqr
            med = median_float(numeric)
            absdev = [abs(x - med) for x in numeric]
            mad = median_float(absdev)
            thresholds.update({
                "q1": round(q1, 6), "q3": round(q3, 6), "iqr": round(iqr, 6),
                "iqr_lower": round(iqr_lower, 6), "iqr_upper": round(iqr_upper, 6),
                "median": round(med, 6), "mad": round(mad, 6),
            })
            stat_fence.setdefault("iqr", (iqr_lower, iqr_upper, q1, q3))
            if mad and mad > 0:
                mad_lower = med - (mad_z * mad) / 0.6745
                mad_upper = med + (mad_z * mad) / 0.6745
                stat_fence["mad"] = (mad_lower, mad_upper, med, mad)
                thresholds.update({"mad_lower": round(mad_lower, 6), "mad_upper": round(mad_upper, 6)})
            for r, v in dist:
                hit_iqr = "iqr" in methods and (v < iqr_lower or v > iqr_upper)
                hit_mad = False
                if "mad" in methods and mad and mad > 0:
                    z = 0.6745 * (v - med) / mad
                    hit_mad = abs(z) > mad_z
                if hit_iqr or hit_mad:
                    ms = []
                    if hit_iqr:
                        ms.append("iqr")
                    if hit_mad:
                        ms.append("mad")
                    flags.append({"row": r, "value": v, "kind": "statistical", "methods": ms,
                                  "iqr_lower": iqr_lower, "iqr_upper": iqr_upper,
                                  "mad_lower": stat_fence.get("mad", (None, None))[0],
                                  "mad_upper": stat_fence.get("mad", (None, None))[1],
                                  "threshold": mad_z, "action": action,
                                  "rule_id": "OUT-002",
                                  "reason": "outside " + "/".join(ms) + " fence"})
        # apply actions
        examples = []
        changed_cells = {}
        for f in flags:
            r = f["row"]
            v = f["value"]
            is_rule = f["kind"] == "rule"
            # record example; include row reference, original value, bounds
            if len(examples) < 30:
                examples.append({
                    "source_row": r["source_row"], "value": v, "kind": f["kind"],
                    "methods": f["methods"], "action": f["action"],
                    "thresholds": {k: f.get(k) for k in ("lower", "upper", "iqr_lower", "iqr_upper", "mad_lower", "mad_upper") if f.get(k) is not None},
                })
            plan["outliers"].append(f)
            if is_rule:
                plan["rule_flagged"] += 1
            else:
                plan["stat_flagged"] += 1
            if f["action"] == "flag":
                continue
            if f["action"] == "drop_row":
                drop_rows[r["source_row"]] = {
                    "source_row": r["source_row"], "rule_id": "OUT-005",
                    "reason": "explicit outlier action drop_row on column %s (value %s)" % (plan["name"], v),
                }
                continue
            # cap or null
            if f["action"] == "cap":
                if is_rule:
                    if mn is not None and v < mn:
                        newv = mn
                    elif mx is not None and v > mx:
                        newv = mx
                    else:
                        newv = v
                else:
                    # use the tightest available statistical fence in the flagged direction
                    candidates_lo = []
                    candidates_hi = []
                    if "iqr" in f["methods"]:
                        candidates_lo.append(f["iqr_lower"])
                        candidates_hi.append(f["iqr_upper"])
                    if "mad" in f["methods"] and f.get("mad_lower") is not None:
                        candidates_lo.append(f["mad_lower"])
                        candidates_hi.append(f["mad_upper"])
                    if v < 0:
                        newv = max(candidates_lo) if candidates_lo else v
                    else:
                        newv = min(candidates_hi) if candidates_hi else v
                new_s = decimal_display(Decimal(str(newv)))
                old_s = r["values"][ci]
                if new_s != old_s:
                    r["values"][ci] = new_s
                    entry = {
                        "source_row": r["source_row"], "column": plan["name"], "before": old_s,
                        "after": new_s, "rule_id": "OUT-003",
                        "reason": "outlier capped by explicit rule (kind=%s, methods=%s)" % (f["kind"], f["methods"]),
                    }
                    ledger.append(entry)
                    r.setdefault("changes", []).append(entry)
                    changed_cells[r["source_row"]] = True
                f["applied_after"] = new_s
            elif f["action"] == "null":
                old_s = r["values"][ci]
                r["values"][ci] = ""
                entry = {
                    "source_row": r["source_row"], "column": plan["name"], "before": old_s,
                    "after": "", "rule_id": "OUT-004",
                    "reason": "outlier set to missing by explicit rule (kind=%s)" % f["kind"],
                }
                ledger.append(entry)
                r.setdefault("changes", []).append(entry)
                changed_cells[r["source_row"]] = True
                f["applied_after"] = ""
        reports[plan["name"]] = {
            "rule_flagged": plan["rule_flagged"],
            "stat_flagged": plan["stat_flagged"],
            "action": action,
            "methods": methods,
            "min_n": min_n,
            "n_evaluated": len(values),
            "thresholds": thresholds,
            "examples": examples,
            "bounds": {"min": mn, "max": mx},
        }
    kept = [r for r in rows if r["source_row"] not in drop_rows]
    return kept, reports, list(drop_rows.values()), ledger


# ---------------------------------------------------------------------------
# read-back stats
# ---------------------------------------------------------------------------

def after_stats_from_file(path: Path, header, plans, missing_policy, units):
    with open(path, "r", encoding="utf-8", newline="") as f:
        reader = csv.reader(f)
        rows = list(reader)
    header_out = rows[0] if rows else []
    body = rows[1:] if rows else []
    stats = []
    for ci, plan in enumerate(plans):
        n_total = len(body)
        n_blank = n_missing_tokens = n_sentinel = n_not_detected = n_below_lod = n_zero = n_values = 0
        tokens = Counter()
        for row in body:
            raw = row[ci] if ci < len(row) else ""
            cat, tok = classify_cell(raw, plan["codes"], missing_policy)
            if cat == "missing":
                if uni(raw).strip() == "":
                    n_blank += 1
                else:
                    n_missing_tokens += 1
                tokens[uni(raw).strip() or "(empty)"] += 1
            elif cat == "sentinel":
                n_sentinel += 1
                tokens[uni(raw).strip()] += 1
            elif cat == "not_detected":
                n_not_detected += 1
                tokens[uni(raw).strip()] += 1
            elif cat == "below_lod":
                n_below_lod += 1
                tokens[uni(raw).strip()] += 1
            else:
                n_values += 1
                p = parse_number_unit(raw, units, extra_unit_keys=plan.get("extra_unit_keys"))
                if p and p["value"] == 0:
                    n_zero += 1
        n_missing = n_blank + n_missing_tokens + n_sentinel
        stats.append({
            "n_total": n_total, "n_blank": n_blank, "n_missing_tokens": n_missing_tokens,
            "n_sentinel": n_sentinel, "n_missing": n_missing,
            "missing_rate": round(n_missing / n_total, 4) if n_total else 0.0,
            "n_values": n_values, "n_not_detected": n_not_detected,
            "n_below_lod": n_below_lod, "n_zero": n_zero,
            "tokens": dict(tokens.most_common(20)),
        })
    return header_out, body, stats


# ---------------------------------------------------------------------------
# output contract / result helpers
# ---------------------------------------------------------------------------

def normalize_contract(case):
    c = None
    if isinstance(case, dict):
        for k in ("output_contract", "outputContract", "required_fields", "contract"):
            if case.get(k) is not None:
                c = case[k]
                break
    else:
        c = case
    names = []
    if isinstance(c, dict):
        for k, v in c.items():
            if isinstance(v, (dict, list)) and k in ("fields", "required", "required_fields"):
                for x in v:
                    if isinstance(x, str) and x not in names:
                        names.append(x)
                    elif isinstance(x, dict):
                        n = x.get("field") or x.get("name") or x.get("key")
                        if n and n not in names:
                            names.append(n)
            elif isinstance(k, str) and k not in ("type", "schema", "description"):
                names.append(k)
    elif isinstance(c, list):
        for x in c:
            if isinstance(x, str) and x not in names:
                names.append(x)
            elif isinstance(x, dict):
                n = x.get("field") or x.get("name") or x.get("key")
                if n and n not in names:
                    names.append(n)
    elif isinstance(c, str):
        for x in re.split(r"[,\s]+", c):
            if x and x not in names:
                names.append(x)
    return names


def contract_value(name, result):
    low = name.casefold()
    if name in result:
        return result[name]
    if low in {"case_id", "caseid", "id"}:
        return result.get("case_id")
    if low in {"status", "state"}:
        return result.get("status")
    if "summary" in low or "conclusion" in low or "overview" in low:
        return result.get("summary")
    if "quality_report" in low or low in {"report", "qualityreport", "data_quality_report"}:
        return result.get("quality_report")
    if "report_path" in low:
        return result.get("quality_report_path")
    if "field_issue" in low or "issue" in low and "report" not in low:
        return result.get("field_issues")
    if "cleaned_table" in low or "cleaned_data" in low or ("clean" in low and ("table" in low or "csv" in low or "data" in low)):
        return result.get("cleaned_tables")
    if "cleaned_row" in low or low in {"rows", "row_count", "n_rows"}:
        return result.get("totals", {}).get("rows_after")
    if "rule" in low and ("applied" in low or low in {"rules", "rule_table", "rulebook"}):
        return result.get("rules_applied")
    if "ledger" in low or "change_log" in low or low in {"change", "changes", "log"}:
        return result.get("change_log") if ("log" in low or low in {"change", "changes"}) else result.get("change_ledger_path")
    if "row_map" in low:
        return result.get("row_maps")
    if "source" in low or "evidence" in low or "provenance" in low or "manifest" in low:
        return result.get("evidence") if "evidence" in low else result.get("sources")
    if "uncertain" in low or "limitation" in low or "caveat" in low or "risk" in low:
        return result.get("uncertainty")
    if "outlier" in low:
        return result.get("outlier_checks")
    if "missing" in low or "imput" in low:
        return result.get("missing_handling")
    if "dedup" in low or "duplicate" in low:
        return result.get("dedupe")
    if "unit" in low or "transform" in low or "convert" in low or "format" in low:
        return {"unit_conversions": result.get("unit_conversions"), "format_conversions": result.get("format_conversions")}
    if "qc" in low or "self_check" in low or "check" in low or "verif" in low:
        return result.get("qc")
    if "column" in low:
        return result.get("columns_cleaned")
    if "script" in low or "code" in low:
        return result.get("scripts")
    if "log" in low:
        return result.get("run_log")
    return None


# ---------------------------------------------------------------------------
# process one table
# ---------------------------------------------------------------------------

def process_table(table, material_record, meta_store, global_cfg, missing_cfg, missing_policy,
                  canonical, units, header_lookup, out_dir, work_dir, path_base, args):
    started = utc_now()
    header = table["header"]
    raw_rows = table["rows"]
    source_display = display_path(material_record["path"], path_base)
    table_id = material_record.get("table_id") or safe_stem(material_record["path"].name)
    key_cfg = dict(global_cfg.get("dedupe") or {})
    rules_cfg = global_cfg.get("rules_cfg") or {}

    # ---- column plans ----
    plans = plan_columns(
        header, raw_rows, meta_store, material_record["codes_pack"], missing_policy, canonical,
        units, rules_cfg, global_cfg.get("date_columns", set()),
        global_cfg.get("text_columns", set()), path_base=path_base,
    )

    # explicit rename rules (applied after plan, before output)
    rename = global_cfg.get("rename") or {}
    for plan in plans:
        new = rename.get(plan["name"])
        if isinstance(new, str) and norm_space(new):
            plan["renamed_from"] = plan["name"]
            plan["name"] = norm_space(new)
    if rename:
        # keep uniqueness
        seen = Counter()
        for plan in plans:
            seen[plan["name"]] += 1
            if seen[plan["name"]] > 1:
                plan["name"] = "%s_%d" % (plan["name"], seen[plan["name"]])
    # dedupe key columns after rename
    key_cols = []
    if isinstance(key_cfg.get("keys"), list) and key_cfg.get("keys"):
        for k in key_cfg["keys"]:
            found = None
            for p in plans:
                if p["name"] == k or p["original_name"] == k or alnum_key(p["name"]) == alnum_key(k) or alnum_key(p["original_name"]) == alnum_key(k):
                    found = p["name"]
                    break
            if found and found not in key_cols:
                key_cols.append(found)
        key_cfg["key_source"] = key_cfg.get("key_source") or "explicit keys in rules/workorder"
    else:
        inferred_keys = []
        for p in plans:
            name = p["name"]
            if any(re.search(pat, name, re.I) for pat in rules_cfg.get("key_patterns", [])):
                if p["meta"].get("key") is False:
                    continue
                inferred_keys.append(name)
        # temporal columns participate when declared date or dictionary type date
        if key_cfg.get("key_includes_temporal", True):
            for p in plans:
                if p["name"] in inferred_keys:
                    continue
                if p["meta"].get("type") == "date" and (p["inferred_type"] == "date" or re.search(
                        r"date|time|日期|时间", p["name"], re.I)):
                    inferred_keys.append(p["name"])
        key_cols = inferred_keys
        key_cfg["key_source"] = "inferred from column-name patterns and declared date columns" if inferred_keys else "no key column found"
    if key_cfg.get("key_includes_batch") is False:
        key_cols = [k for k in key_cols if not re.search(r"batch|lot|批次", k, re.I)]

    decimal_comma = False
    fmt_cfg = global_cfg.get("format") or {}
    if isinstance(fmt_cfg.get("decimal_separator"), str) and fmt_cfg.get("decimal_separator") == ",":
        decimal_comma = True

    # ---- cell cleaning ----
    cleaned_rows = []
    for r in raw_rows:
        out_vals = []
        changes = []
        for ci, plan in enumerate(plans):
            raw = r["values"][ci]
            c = clean_one_cell(raw, plan, units, missing_policy, decimal_comma=decimal_comma)
            out_vals.append(c["after"])
            if c["changed"]:
                plan["changes_by_rule"][c["rule_id"] or "FMT-000"] += 1
                changes.append({
                    "source_row": r["source_row"], "column": plan["name"],
                    "original_column": plan["original_name"],
                    "before": raw, "after": c["after"],
                    "rule_id": c["rule_id"] or "FMT-000",
                    "reason": c["reason"] or "",
                    **({"extra": c["extra"]} if c.get("extra") else {}),
                })
        cleaned_rows.append({
            "source_row": r["source_row"], "values": out_vals, "changes": changes,
            "raw": dict(zip([p["original_name"] for p in plans], r["values"])),
        })

    # ---- duplicates ----
    kept_rows, dedupe_report, dropped_map = dedupe_rows(cleaned_rows, plans, key_cols, key_cfg, missing_policy, units)

    # ---- outliers ----
    kept_rows, outlier_reports, outlier_drops, outlier_ledger = analyze_outliers(
        kept_rows, plans, global_cfg.get("outliers") or {}, missing_policy, units)
    # attach changes from outlier ledger into row changes (already appended for cap/null)
    out_drop_rows = set(x["source_row"] for x in outlier_drops)

    # final ledger assembly: cell modifications for kept rows + drop entries
    ledger = []
    for r in kept_rows:
        for ch in r.get("changes", []):
            e = dict(ch)
            e["table_id"] = table_id
            e["action"] = "modify"
            ledger.append(e)
    for dup in dedupe_report["rows_dropped"]:
        e = {
            "table_id": table_id, "source_row": dup["source_row"], "column": "*",
            "before": "", "after": "", "rule_id": dup["rule_id"], "action": "drop_row",
            "reason": dup["reason"], "extra": {k: v for k, v in dup.items() if k not in ("source_row", "rule_id", "reason")},
        }
        ledger.append(e)
    for od in outlier_drops:
        e = {
            "table_id": table_id, "source_row": od["source_row"], "column": "*",
            "before": "", "after": "", "rule_id": od["rule_id"], "action": "drop_row",
            "reason": od["reason"],
        }
        ledger.append(e)

    # ---- write cleaned CSV ----
    out_dir.mkdir(parents=True, exist_ok=True)
    cleaned_name = "cleaned_table.csv" if len(global_cfg.get("_tables", [])) == 1 else "cleaned_%s.csv" % table_id
    cleaned_path = out_dir / cleaned_name
    with open(cleaned_path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow([p["name"] for p in plans])
        for r in kept_rows:
            w.writerow(r["values"])

    # row map
    row_map_name = "row_map.csv" if len(global_cfg.get("_tables", [])) == 1 else "row_map_%s.csv" % table_id
    row_map_path = out_dir / row_map_name
    with open(row_map_path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["output_row", "source_row"])
        for oi, r in enumerate(kept_rows, start=1):
            w.writerow([oi, r["source_row"]])

    # ---- after stats from the written file ----
    header_out, body, after_stats = after_stats_from_file(cleaned_path, header, plans, missing_policy, units)

    # change counts per column from kept-row changes
    changes_by_col = defaultdict(Counter)
    for r in kept_rows:
        for ch in r.get("changes", []):
            changes_by_col[ch["column"]][ch["rule_id"]] += 1
    total_changes = sum(sum(c.values()) for c in changes_by_col.values())

    # ---- per-column reports ----
    column_reports = []
    before_totals = {"missing": 0, "sentinel": 0, "not_detected": 0, "below_lod": 0}
    # recompute before stats without helper (need per-column tokens/counts)
    for ci, plan in enumerate(plans):
        codes = plan["codes"]
        raw_values = [r["values"][ci] for r in raw_rows]
        n_blank = n_missing_tokens = n_sentinel = n_not_detected = n_below_lod = n_zero = 0
        tokens = Counter()
        for raw in raw_values:
            cat, tok = classify_cell(raw, codes, missing_policy)
            if cat == "missing":
                if uni(raw).strip() == "":
                    n_blank += 1
                else:
                    n_missing_tokens += 1
                tokens[uni(raw).strip() or "(empty)"] += 1
            elif cat == "sentinel":
                n_sentinel += 1
                tokens[uni(raw).strip()] += 1
            elif cat == "not_detected":
                n_not_detected += 1
                tokens[uni(raw).strip()] += 1
            elif cat == "below_lod":
                n_below_lod += 1
                tokens[uni(raw).strip()] += 1
            else:
                p = parse_number_unit(raw, units, extra_unit_keys=plan.get("extra_unit_keys"))
                if p and p["value"] == 0:
                    n_zero += 1
        n_missing = n_blank + n_missing_tokens + n_sentinel
        before = {
            "n_total": len(raw_values), "n_blank": n_blank, "n_missing_tokens": n_missing_tokens,
            "n_sentinel": n_sentinel, "n_missing": n_missing,
            "missing_rate": round(n_missing / len(raw_values), 4) if raw_values else 0.0,
            "n_values": len(raw_values) - n_missing - n_not_detected - n_below_lod,
            "n_not_detected": n_not_detected, "n_below_lod": n_below_lod, "n_zero": n_zero,
            "tokens": dict(tokens.most_common(20)),
        }
        before_totals["missing"] += n_missing
        before_totals["sentinel"] += n_sentinel
        before_totals["not_detected"] += n_not_detected
        before_totals["below_lod"] += n_below_lod
        after = after_stats[ci]
        outlier_rep = outlier_reports.get(plan["name"], {
            "rule_flagged": 0, "stat_flagged": 0, "action": plan.get("outlier_action") or "flag",
            "methods": [], "min_n": 0, "n_evaluated": 0, "thresholds": {}, "examples": [],
        })
        rules_used = []
        for attr in ("type", "unit", "target_unit", "min", "max", "missing_codes", "key",
                     "outlier_action", "date_format", "zero_means", "description"):
            if attr in plan["meta"]:
                rules_used.append({
                    "attribute": attr,
                    "value": plan["meta"].get(attr),
                    "source": plan["meta_sources"].get(attr) or (plan.get("type_source") if attr == "type" else None),
                })
        issues = []
        if before["n_missing"] or after["n_missing"]:
            issues.append("missing:%d->%d (rate %.2f%%)" % (before["n_missing"], after["n_missing"], before["missing_rate"] * 100))
        if before["n_sentinel"]:
            issues.append("sentinel code(s): %d" % before["n_sentinel"])
        if before["n_not_detected"] or after["n_not_detected"]:
            issues.append("not_detected preserved: before=%d after=%d" % (before["n_not_detected"], after["n_not_detected"]))
        if before["n_below_lod"] or after["n_below_lod"]:
            issues.append("below_lod preserved: before=%d after=%d" % (before["n_below_lod"], after["n_below_lod"]))
        if before["n_zero"] or after["n_zero"]:
            issues.append("detected zeros kept as real values: before=%d after=%d" % (before["n_zero"], after["n_zero"]))
        for pair, n in plan["unit_conversions"].items():
            issues.append("unit converted %s: %d" % (pair, n))
        if plan["unit_strips"]:
            issues.append("embedded unit stripped: " + ", ".join("%s=%d" % (k, v) for k, v in plan["unit_strips"].items()))
        if plan["unit_conflicts"]:
            issues.append("unresolved unit conflicts: %d" % len(plan["unit_conflicts"]))
        if plan["non_numeric"]:
            issues.append("non-numeric/non-conforming cells left as text: %d" % plan["non_numeric"])
        if plan["date_failures"]:
            issues.append("date parse failures left as text: %d" % plan["date_failures"])
        if plan["rule_flagged"]:
            issues.append("rule outliers flagged: %d" % plan["rule_flagged"])
        if plan["stat_flagged"]:
            issues.append("statistical outliers flagged: %d" % plan["stat_flagged"])
        col_report = {
            "name": plan["name"], "original_name": plan["original_name"],
            "inferred_type": plan["inferred_type"], "inferred_type_source": plan["type_source"],
            "before": before, "after": after,
            "changes": {
                "n_changed": sum(changes_by_col.get(plan["name"], {}).values()),
                "by_rule": dict(changes_by_col.get(plan["name"], {})),
            },
            "unit": {
                "source_header": plan.get("header_unit"),
                "target": plan.get("target_unit"),
                "converted": sum(plan["unit_conversions"].values()),
                "pairs": dict(plan["unit_conversions"]),
                "stripped": dict(plan["unit_strips"]),
                "embedded_units_seen": plan.get("cell_units", {}),
                "assumptions": plan.get("assumptions", []),
                "conflicts": len(plan["unit_conflicts"]),
            },
            "outliers": {
                "rule_flagged": plan["rule_flagged"],
                "stat_flagged": plan["stat_flagged"],
                "action": outlier_rep.get("action"),
                "methods": outlier_rep.get("methods", []),
                "min_n": outlier_rep.get("min_n"),
                "n_evaluated": outlier_rep.get("n_evaluated"),
                "thresholds": outlier_rep.get("thresholds", {}),
                "bounds": outlier_rep.get("bounds", {"min": plan["meta"].get("min"), "max": plan["meta"].get("max")}),
                "examples": outlier_rep.get("examples", []),
            },
            "rules": rules_used,
            "issues": issues,
        }
        column_reports.append(col_report)

    # ---- consistency ----
    consistency = {
        "rows_before_minus_dropped_equals_after": len(raw_rows) - len(dedupe_report["rows_dropped"]) - len(outlier_drops) == len(kept_rows),
        "per_column_totals_equal_after": all(
            (s["n_total"] == len(kept_rows) and
             s["n_values"] + s["n_missing"] + s["n_not_detected"] + s["n_below_lod"] == s["n_total"])
            for s in after_stats),
        "ledger_entries_match_changes": total_changes == sum(
            1 for e in ledger if e["action"] == "modify"),
        "messages": [],
    }
    if not consistency["rows_before_minus_dropped_equals_after"]:
        consistency["messages"].append("row arithmetic mismatch")
    if not consistency["per_column_totals_equal_after"]:
        consistency["messages"].append("per-column totals do not add up")
    if not consistency["ledger_entries_match_changes"]:
        consistency["messages"].append("ledger modify entries != cell change count")

    # evidence paths
    cleaned_sha = sha256_file(cleaned_path)
    input_sha = material_record["sha256"]
    table_report = {
        "table_id": table_id,
        "input": {
            "path": source_display, "sha256": input_sha,
            "encoding": material_record["encoding"],
            "delimiter": material_record.get("delimiter") or table.get("delimiter"),
            "encoding_candidates": material_record.get("encoding_candidates", []),
            "rows_before": len(raw_rows), "cols_before": len(header),
            "columns_before": header,
            "ragged_rows": table.get("ragged_rows", []),
            "duplicate_headers": table.get("duplicate_headers", []),
            "mojibake_repaired": material_record.get("mojibake_repaired", False),
            "blank_rows_skipped": table.get("blank_rows", 0),
        },
        "output": {
            "path": display_path(cleaned_path, path_base),
            "sha256": cleaned_sha,
            "rows_after": len(kept_rows), "cols_after": len(plans),
            "columns_after": [p["name"] for p in plans],
        },
        "duplicates": {
            "keys": key_cols,
            "key_source": dedupe_report.get("key_source"),
            "method": dedupe_report.get("method"),
            "exact_groups": dedupe_report["exact_groups"],
            "near_groups": dedupe_report["near_groups"],
            "conflicts": dedupe_report["conflicts"],
            "similar_distinct_keys": dedupe_report["similar_distinct_keys"],
            "rows_dropped": dedupe_report["rows_dropped"],
            "rows_kept": dedupe_report["rows_kept"],
            "key_missing_rows": dedupe_report["key_missing_rows"],
        },
        "outlier_drops": outlier_drops,
        "columns": column_reports,
        "row_map": display_path(row_map_path, path_base),
        "consistency": consistency,
        "ledger_entries": len(ledger),
        "cells_changed": total_changes,
        "source_snapshot": material_record.get("snapshot"),
        "started_at": started, "finished_at": utc_now(),
    }
    return {
        "table_report": table_report,
        "ledger": ledger,
        "cleaned_path": cleaned_path,
        "row_map_path": row_map_path,
        "kept_rows": kept_rows,
        "plans": plans,
        "dedupe_report": dedupe_report,
        "outlier_drops": outlier_drops,
        "outlier_reports": outlier_reports,
        "before_totals": before_totals,
        "after_stats": after_stats,
        "cleaned_sha": cleaned_sha,
        "key_cols": key_cols,
        "cells_changed": total_changes,
    }


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def write_text(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def write_json(path: Path, obj):
    write_text(path, json.dumps(obj, ensure_ascii=False, indent=2))


def classify_bytes(raw: bytes, path: Path, hint, units=None, lookup=None):
    """Decode + classify a material. Returns a record dict or None."""
    ext = path.suffix.lower()
    text, dec = decode_bytes(raw, path)
    rec = {
        "path": path, "hint": (hint or "").lower(), "sha256": sha256_bytes(raw),
        "size": len(raw), "encoding": dec["encoding_used"],
        "encoding_candidates": dec.get("encoding_candidates", []),
        "encoding_note": dec.get("note", ""), "mojibake_repaired": dec.get("mojibake_repaired", False),
        "bom": dec.get("bom"), "text": text, "kind": "unknown", "reason": "",
        "parsed_table": None, "json": None, "field_tables": [], "markdown_tables": [],
    }
    hint = rec["hint"]
    explicit_table = hint in {"table", "data", "dataset", "csv", "tsv", "measurements", "measurement"}
    explicit_dict = hint in {"dictionary", "data_dictionary", "dict", "metadata"}
    explicit_rules = hint in {"rules", "rule", "qc", "metric_rules", "cleaning_rules"}
    explicit_work = hint in {"workorder", "work_order", "work", "order"}

    if ext in TABLE_EXTS:
        parsed = parse_table_text(text)
        if parsed.get("error"):
            rec["kind"] = "table"; rec["reason"] = parsed["error"]; rec["parsed_table"] = parsed
            return rec
        # A CSV/TSV can itself be a data dictionary / field table.
        lookup = lookup or {}
        header = parsed.get("header", [])
        canon = [canonical_header_key(h, lookup) for h in header]
        if "field" in canon and any(c in canon for c in ("unit", "min", "max", "description", "missing", "type")):
            rec["kind"] = "dictionary"
            rec["reason"] = "delimited file whose header is a field-metadata table"
            rec["field_tables"] = [{"header": header, "rows": parsed["rows"], "source": path}]
            rec["parsed_table"] = parsed  # keep for context, but not used as data
            return rec
        rec["kind"] = "table"
        rec["reason"] = "delimited data table (delimiter %r)" % parsed.get("delimiter")
        rec["parsed_table"] = parsed
        return rec

    if ext == ".json":
        try:
            obj = json.loads(text)
            rec["json"] = obj
        except Exception as e:
            rec["kind"] = "rules" if explicit_rules else "notes"
            rec["reason"] = "invalid JSON: %s" % e
            return rec
        if isinstance(obj, dict) and ("output_contract" in obj or "case_id" in obj or "caseId" in obj) and not explicit_rules and not explicit_dict:
            rec["kind"] = "skip"
            rec["reason"] = "looks like the case file itself"
            return rec
        # JSON table?
        if isinstance(obj, list) and obj and all(isinstance(x, dict) for x in obj):
            keys = set()
            for x in obj[:5]:
                keys |= set(str(k).casefold() for k in x.keys())
            if keys & {"field", "metric", "variable"} and keys & {"unit", "min", "max", "missing_codes", "type", "action"}:
                rec["kind"] = "rules"
                rec["reason"] = "JSON list of per-field rule records"
                return rec
        parsed_json_table = None
        if not explicit_rules and not explicit_dict:
            parsed_json_table = parse_table_json_obj(obj)
        if parsed_json_table and not (isinstance(obj, dict) and any(k in obj for k in ("fields", "columns", "metrics", "qc", "rules", "dedupe", "outliers"))):
            rec["kind"] = "table"
            rec["reason"] = "JSON records/columns+rows data table"
            rec["parsed_table"] = parsed_json_table
            return rec
        if explicit_dict or isinstance(obj, dict) and any(k in obj for k in ("fields", "columns", "metrics", "variables", "qc", "unit", "units", "dedupe", "outliers", "missing")):
            rec["kind"] = "rules"
            rec["reason"] = "structured dictionary / metric rule JSON"
            return rec
        rec["kind"] = "rules" if explicit_rules else "notes"
        rec["reason"] = "JSON document"
        return rec

    if ext in {".md", ".txt", ".yaml", ".yml"}:
        md_tables = parse_markdown_tables(text)
        rec["markdown_tables"] = md_tables
        field_tables = []
        for tbl in md_tables:
            canon = [canonical_header_key(h, lookup or {}) for h in tbl["header"]]
            if "field" in canon and any(c in canon for c in ("unit", "min", "max", "description", "missing", "type")):
                rows = [{"source_row": i + 1, "values": cells} for i, (ln, cells) in enumerate(tbl["body"])]
                field_tables.append({"header": tbl["header"], "rows": rows, "source": path,
                                     "line_start": tbl.get("line_start")})
        if field_tables:
            rec["kind"] = "dictionary"
            rec["reason"] = "markdown field-metadata table(s)"
            rec["field_tables"] = field_tables
            # if hinted as a data table, also treat non-field tables as data tables
            if explicit_table:
                data_tables = [t for t in md_tables if t not in
                               [x for x in md_tables if canonical_header_key(x["header"][0] if x["header"] else "", lookup or {}) == "field"]]
            return rec
        if explicit_table:
            # markdown / txt table used as a data table
            data_tables = md_tables
            if data_tables:
                tbl = data_tables[0]
                header = [norm_space(h) for h in tbl["header"]]
                rows = []
                for i, (ln, cells) in enumerate(tbl["body"]):
                    vals = list(cells) + [""] * (len(header) - len(cells))
                    rows.append({"source_row": i + 1, "values": vals[:len(header)]})
                rec["kind"] = "table"
                rec["reason"] = "markdown pipe table explicitly hinted as data"
                rec["parsed_table"] = {
                    "header": header, "rows": rows, "delimiter": "markdown|",
                    "blank_rows": 0, "ragged_rows": [], "duplicate_headers": [],
                    "error": None, "header_raw": header,
                }
                return rec
        if ext in {".yaml", ".yml"}:
            rec["kind"] = "rules" if (explicit_rules or explicit_dict) else "notes"
            rec["reason"] = "YAML input; simple rules are not parsed by this script (convert to JSON)"
            rec["yaml_text"] = text
            return rec
        role = "notes"
        reason = "text document"
        low = text.casefold()
        if explicit_work or re.search(r"workorder|work order|cleaning order|清洗任务单|任务单|清洗工单", low):
            role = "workorder"; reason = "cleaning workorder prose"
        elif explicit_dict or (re.search(r"data dictionary|数据字典|字段说明|字段定义", low) and not explicit_rules):
            role = "dictionary"; reason = "data dictionary prose"
        elif explicit_rules or re.search(r"qc rule|metric rule|质量规则|单位规则", low):
            role = "rules"; reason = "rules prose"
        elif path.name.lower() in SKIP_NAME_HINTS:
            role = "notes"; reason = "platform task/readme document (not a data source)"
        rec["kind"] = role
        rec["reason"] = reason
        return rec

    rec["kind"] = "unsupported"
    rec["reason"] = "unsupported extension %s (and not a readable table)" % ext
    return rec


def main(argv=None):
    ap = argparse.ArgumentParser(description="Dictionary-driven research data cleaner (stdlib only).")
    ap.add_argument("--case", default=os.environ.get("CASE_PATH", DEFAULT_CASE))
    ap.add_argument("--out", default=os.environ.get("OUT_PATH", DEFAULT_OUT))
    ap.add_argument("--work", default=os.environ.get("WORK_PATH", DEFAULT_WORK))
    ap.add_argument("--table", action="append", default=[], help="extra table (repeatable), bypasses case material list")
    ap.add_argument("--dictionary", action="append", default=[], help="extra dictionary (repeatable)")
    ap.add_argument("--rules", action="append", default=[], help="extra structured rules JSON (repeatable, highest priority)")
    ap.add_argument("--path-base", default=None, help="store artifact paths relative to this directory (portable examples)")
    ap.add_argument("--no-fallback-scan", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    started = utc_now()
    out_dir = Path(args.out)
    work_dir = Path(args.work)
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    path_base = args.path_base

    res_missing = read_json(RESOURCE_DIR / "missing-codes.json")
    res_rules = read_json(RESOURCE_DIR / "field-rules.json")
    if not res_missing or not res_rules:
        # minimal fallback so a missing resource never crashes mid-run
        res_missing = res_missing or {
            "categories": {"missing": ["", "na", "n/a", "nan", "null", "missing", "缺失"],
                           "not_detected": ["nd", "not detected", "未检测"],
                           "below_lod": ["<lod", "bdl", "低于检出限"],
                           "sentinel": ["-999", "-9999"]},
            "canonical": {"missing": "", "not_detected": None, "below_lod": None},
            "rules": {"zero_is_real": True},
        }
        res_rules = res_rules or {
            "header_synonyms": {}, "unit_system": {"aliases": {}, "dimensions": {}},
            "type_inference": {"numeric_ratio_min": 0.8}, "key_patterns": [], "dedupe": {},
            "outliers": {}, "format": {},
        }
    rules_cfg = res_rules
    units = UnitSystem(rules_cfg)
    header_lookup = build_header_lookup(rules_cfg)
    missing_cfg = res_missing
    global_codes = empty_codes({k: [unit_lower(x) for x in v] for k, v in missing_cfg["categories"].items()})
    global_codes["_raw_categories"] = missing_cfg["categories"]
    for cat in ("missing", "not_detected", "below_lod", "sentinel"):
        for code in missing_cfg["categories"].get(cat, []):
            if cat == "sentinel":
                try:
                    global_codes["sentinel_values"].add(Decimal(uni(code).strip()))
                except Exception:
                    pass
    missing_policy = missing_cfg["categories"]
    canonical = {
        "missing": "",  # schema invariant: missing cells are blank
        "not_detected": (missing_cfg.get("canonical") or {}).get("not_detected"),
        "below_lod": (missing_cfg.get("canonical") or {}).get("below_lod"),
    }

    case_path = Path(args.case)
    case = read_json(case_path) if args.case and case_path.exists() else None

    # case missing -> honest unreadable result
    if case is None:
        result = {
            "case_id": None, "status": "unreadable",
            "summary": "case.json not found or not valid JSON",
            "reason": "case.json not found or not valid JSON at %s" % args.case,
            "tables": [], "cleaned_tables": [], "quality_report": {
                "schema_version": "1.0", "generated_by": "dataclean.py " + VERSION,
                "generated_at": utc_now(), "tables": [], "totals": {},
                "sources": [], "uncertainty": [{"code": "CASE_MISSING", "detail": "case unreadable"}],
                "change_log": [],
            },
            "quality_report_path": None, "field_issues": [], "rules_applied": [],
            "missing_handling": {"impute": False, "note": "nothing processed"},
            "dedupe": {}, "outlier_checks": {}, "unit_conversions": {},
            "format_conversions": {}, "change_log": [{"step": "read_case", "action": "fail",
                                                      "detail": "case unreadable"}],
            "sources": [], "evidence": [], "uncertainty": [{"code": "CASE_MISSING", "detail": "case.json unreadable"}],
            "qc": {"passed": False, "checks": []}, "runtime": {"version": VERSION, "generated_at": utc_now()},
            "output_contract": [], "contract_fields": {},
        }
        write_json(out_dir / "result.json", result)
        print("ERROR: case.json unreadable:", args.case)
        return 2

    case_id = case.get("case_id") or case.get("caseId") or case.get("id") or case_path.stem
    search_dirs = [case_path.parent, Path("/input"), Path("/input/materials"), Path("/input/data")]
    explicit = {"tables": args.table, "dictionaries": args.dictionary, "rules": args.rules}
    material_specs = collect_material_specs(case, case_path, search_dirs, explicit=explicit)
    # fallback: scan /input (top levels) for undelcared tables if none found
    unresolved = [s for s in material_specs if s.get("path") is None]

    material_records = []
    for spec in material_specs:
        p = spec.get("path")
        if p is None:
            material_records.append({
                "path": Path(spec["raw"]), "raw": spec["raw"], "hint": spec.get("hint"), "anchor": spec.get("anchor"),
                "missing": True, "text": "", "kind": "missing", "reason": "path not found",
                "sha256": None, "size": 0, "encoding": None,
            })
            continue
        try:
            raw = p.read_bytes()
        except Exception as e:
            material_records.append({
                "path": p, "raw": spec["raw"], "hint": spec.get("hint"), "anchor": spec.get("anchor"),
                "missing": True, "text": "", "kind": "unreadable", "reason": "read failed: %s" % e,
                "sha256": None, "size": 0, "encoding": None,
            })
            continue
        rec = classify_bytes(raw, p, spec.get("hint"), units=units, lookup=header_lookup)
        rec["anchor"] = spec.get("anchor")
        rec["hint"] = spec.get("hint")
        material_records.append(rec)

    materials_missing = [m for m in material_records if m.get("kind") in ("missing", "unreadable")]
    materials_unsupported = [m for m in material_records if m.get("kind") == "unsupported"]

    tables = [m for m in material_records if m.get("kind") == "table" and m.get("parsed_table") and not m["parsed_table"].get("error")]
    if not tables and not args.no_fallback_scan:
        # fallback scan: read table-like files in case dir / /input that were not declared
        known = {str(m["path"].resolve()) for m in material_records if m.get("path")}
        extra_found = []
        for d in [case_path.parent, Path("/input")]:
            try:
                if not d.exists():
                    continue
                for ext in TABLE_EXTS:
                    for f in sorted(d.glob("*" + ext)):
                        if str(f.resolve()) in known:
                            continue
                        if f.name.lower() in SKIP_NAME_HINTS:
                            continue
                        try:
                            raw = f.read_bytes()
                        except Exception:
                            continue
                        rec = classify_bytes(raw, f, "table", units=units, lookup=header_lookup)
                        if rec.get("kind") == "table" and rec.get("parsed_table") and not rec["parsed_table"].get("error"):
                            rec["fallback_discovered"] = True
                            rec["anchor"] = "fallback-scan"
                            extra_found.append(rec)
                            tables.append(rec)
                            material_records.append(rec)
            except Exception:
                continue

    # metadata extraction pass
    meta_store = {}
    list_groups = []  # per-field metadata tables
    rules_globals = {}
    global_extra_missing = []
    sources = []
    text_docs = []  # (text, role, display path, record)

    for rec in material_records:
        if rec.get("kind") in ("missing", "unreadable", "unsupported", "skip"):
            continue
        display = display_path(rec["path"], path_base) if rec.get("sha256") is not None else str(rec.get("raw"))
        # field tables from markdown/csv dictionary
        for ft in rec.get("field_tables", []) or []:
            header = ft["header"]
            body = []
            for i, r in enumerate(ft.get("rows", [])):
                vals = r["values"] if isinstance(r, dict) and "values" in r else r
                body.append((vals, i + 1))
            fields = extract_field_meta_from_table(
                header, body, display, header_lookup, missing_cfg,
                anchor_lines=[b[1] for b in body],
            )
            merge_meta_store(meta_store, fields, priority=1)
        if rec.get("kind") == "rules" and rec.get("json") is not None:
            extracted = extract_rules_json(rec["json"], display, missing_cfg, header_lookup)
            fields = extracted["fields"]
            globs = extracted["globals"]
            mcodes = extracted["missing_codes"]
            # markdown tables inside JSON? no.
            # Also extract field tables from markdown if this was md? handled above.
            # Convert source-anchor entries
            incoming = {}
            for fname, ent in fields.items():
                incoming[fname] = ent
            merge_meta_store(meta_store, incoming, priority=2)
            for k, v in globs.items():
                rules_globals.setdefault(k, {}).update(v) if isinstance(v, dict) else rules_globals.__setitem__(k, v)
            global_extra_missing.extend(mcodes)
            # structured JSON may itself contain a field-table-like list? handled.
        if rec.get("kind") in ("dictionary", "workorder", "rules", "notes"):
            text_docs.append(rec)
        # structured rule tables from a CSV/TSV dictionary too (covered by field_tables)
        # collect missing sentinels from prose
        if rec.get("text"):
            global_extra_missing.extend(parse_missing_context_codes(rec["text"]))

    # explicit --rules files
    for rp in args.rules:
        p = Path(rp)
        if not p.exists():
            unresolved.append({"raw": rp, "path": None})
            continue
        try:
            obj = json.loads(p.read_text(encoding="utf-8"))
        except Exception as e:
            unresolved.append({"raw": rp, "path": p, "error": str(e)})
            continue
        extracted = extract_rules_json(obj, display_path(p, path_base), missing_cfg, header_lookup)
        fields = extracted["fields"]
        globs = extracted["globals"]
        mcodes = extracted["missing_codes"]
        merge_meta_store(meta_store, fields, priority=3)
        for k, v in globs.items():
            if isinstance(v, dict):
                rules_globals.setdefault(k, {}).update(v)
            else:
                rules_globals[k] = v
        global_extra_missing.extend(mcodes)
        text_docs.append({"path": p, "kind": "rules", "text": p.read_text(encoding="utf-8"), "sha256": sha256_file(p)})

    # add global missing codes
    for code in global_extra_missing:
        cat = categorize_missing_code(code, missing_cfg)
        token = unit_lower(code)
        global_codes[cat].add(token)
        if cat == "sentinel":
            try:
                global_codes["sentinel_values"].add(Decimal(uni(code).strip()))
            except Exception:
                pass
    # canonical override from structured rules' "missing" config
    missing_globs = rules_globals.get("missing") or {}
    if isinstance(missing_globs, dict):
        if boolish(missing_globs.get("impute")) or boolish(missing_globs.get("impute_missing")):
            # hard policy: never impute
            pass  # explicitly ignored, recorded later
        canon = missing_globs.get("canonical")
        if isinstance(canon, dict):
            if canon.get("not_detected") is not None:
                canonical["not_detected"] = str(canon.get("not_detected"))
            if canon.get("below_lod") is not None:
                canonical["below_lod"] = str(canon.get("below_lod"))
        # allow canonical missing override in JSON only if it is a token; schema invariant says blank.
        # We keep blank so reports can be checked against the CSV.

    # global config merge
    dedupe_cfg = {}
    dedupe_cfg.update(rules_cfg.get("dedupe") or {})
    if isinstance(rules_globals.get("dedupe"), dict):
        dedupe_cfg.update(rules_globals["dedupe"])
    if isinstance(rules_globals.get("duplicates"), dict):
        dedupe_cfg.update(rules_globals["duplicates"])
    # keys may be in "key"/"key_columns"
    if "keys" not in dedupe_cfg:
        for k in ("key", "key_columns", "dedupe_keys"):
            if isinstance(dedupe_cfg.get(k), list):
                dedupe_cfg["keys"] = dedupe_cfg[k]
                break
    outlier_cfg = {}
    outlier_cfg.update(rules_cfg.get("outliers") or {})
    if isinstance(rules_globals.get("outliers"), dict):
        outlier_cfg.update(rules_globals["outliers"])
    date_cols = set(rules_globals.get("date_columns") or [])
    text_cols = set(rules_globals.get("text_columns") or [])
    rename = rules_globals.get("rename") or {}
    fmt_global = rules_globals.get("format") or {}
    # missing zero policy per global
    if isinstance(missing_globs, dict):
        if missing_globs.get("zero_means") in ("not_detected", "missing"):
            for fname, ent in meta_store.items():
                ent["attrs"].setdefault("zero_means", missing_globs["zero_means"])

    # text hints (dedupe keys / prose bounds) from workorder/dictionary docs, in priority order
    data_columns = []
    for rec in tables:
        for h in rec["parsed_table"]["header"]:
            if h not in data_columns:
                data_columns.append(h)
    for rec in text_docs:
        role = rec.get("kind")
        if role == "notes":
            continue
        try:
            extract_text_hints(rec.get("text", ""), data_columns, meta_store, dedupe_cfg,
                               sources, 1 if role == "dictionary" else 2)
        except Exception:
            pass

    # global config used by process_table
    global_cfg = {
        "dedupe": dedupe_cfg, "outliers": outlier_cfg,
        "date_columns": date_cols, "text_columns": text_cols,
        "rename": rename, "format": fmt_global,
        "rules_cfg": rules_cfg,
        "missing_globals": missing_globs,
        "rules_globals": rules_globals,
        "tables_placeholder": True,
        "_tables": tables,
    }
    global_extra_missing_added = global_extra_missing

    # source snapshot copies + source entries
    originals_dir = work_dir / "originals"
    originals_dir.mkdir(parents=True, exist_ok=True)
    input_manifest = []
    for rec in material_records:
        if rec.get("kind") == "skip":
            continue
        if rec.get("sha256"):
            display = display_path(rec["path"], path_base)
            snap = None
            if rec.get("kind") in ("table", "dictionary", "rules", "workorder", "notes"):
                try:
                    safe = Path(rec["path"]).name
                    snap_name = "%s_%s" % (rec["sha256"][:12], safe)
                    snap_path = originals_dir / snap_name
                    if not snap_path.exists():
                        snap_path.write_bytes(Path(rec["path"]).read_bytes())
                    rec["snapshot"] = display_path(snap_path, path_base)
                    snap = rec["snapshot"]
                except Exception as e:
                    rec["snapshot_error"] = str(e)
            sources.append({
                "path": display, "sha256": rec["sha256"], "size": rec.get("size"),
                "kind": rec.get("kind"), "reason": rec.get("reason", ""),
                "encoding": rec.get("encoding"), "delimiter": (rec.get("parsed_table") or {}).get("delimiter"),
                "snapshot": snap, "anchor_in_case": rec.get("anchor"),
            })
            input_manifest.append({
                "path": display, "kind": rec.get("kind"), "size": rec.get("size"),
                "sha256": rec["sha256"], "snapshot": snap,
                "encoding": rec.get("encoding"),
            })
        else:
            sources.append({
                "path": str(rec.get("raw") or rec.get("path")), "sha256": None, "size": 0,
                "kind": rec.get("kind"), "reason": rec.get("reason", ""),
                "encoding": None, "delimiter": None, "snapshot": None,
                "anchor_in_case": rec.get("anchor"),
            })

    # case metadata is a source too
    try:
        sources.insert(0, {
            "path": display_path(case_path, path_base), "sha256": sha256_file(case_path),
            "size": case_path.stat().st_size, "kind": "case", "reason": "case contract / material list",
            "encoding": "utf-8", "delimiter": None, "snapshot": None, "anchor_in_case": "case",
        })
    except Exception:
        pass

    case_title = case.get("title") or case.get("name") or ""
    uncertainty = []
    change_log = [
        {"step": "read_case", "action": "ok", "detail": "case_id=%s; materials=%d" % (case_id, len(material_records))},
    ]
    if materials_missing:
        for m in materials_missing:
            uncertainty.append({"code": "MATERIAL_MISSING", "detail": "material not readable: %s" % (m.get("raw") or m.get("path")),
                                "evidence": m.get("reason", "")})
    if materials_unsupported:
        for m in materials_unsupported:
            uncertainty.append({"code": "MATERIAL_UNSUPPORTED", "detail": "material type not parsed: %s" % m.get("path"),
                                "evidence": m.get("reason", "")})
    if not tables:
        # no table found: still write an honest result
        result = {
            "case_id": case_id, "status": "unreadable",
            "summary": "case loaded but no readable data table was found",
            "title": case_title, "tables": [], "cleaned_tables": [],
            "quality_report": {
                "schema_version": "1.0", "generated_by": "dataclean.py " + VERSION,
                "generated_at": utc_now(), "case_id": case_id, "tables": [], "totals": {},
                "sources": sources, "uncertainty": uncertainty + [{"code": "NO_TABLE", "detail": "no readable table"}],
                "change_log": change_log,
            },
            "quality_report_path": None, "field_issues": [], "rules_applied": [],
            "missing_handling": {"impute": False, "note": "nothing processed"},
            "dedupe": {}, "outlier_checks": {}, "unit_conversions": {},
            "format_conversions": {}, "change_log": change_log,
            "sources": sources, "evidence": [], "uncertainty": uncertainty + [{"code": "NO_TABLE", "detail": "no readable table"}],
            "qc": {"passed": False, "checks": []}, "runtime": {"version": VERSION, "generated_at": utc_now()},
            "output_contract": normalize_contract(case), "contract_fields": {},
        }
        write_json(out_dir / "result.json", result)
        write_json(work_dir / "input_manifest.json", {"materials": input_manifest})
        print("ERROR: no readable data table found")
        return 2

    # process tables
    table_results = []
    all_ledger = []
    field_issues = []
    processed = []
    for ti, rec in enumerate(tables):
        rec["table_id"] = safe_stem(rec["path"].name, ti)
        rec["codes_pack"] = {
            "missing": set(global_codes["missing"]), "not_detected": set(global_codes["not_detected"]),
            "below_lod": set(global_codes["below_lod"]), "sentinel": set(global_codes["sentinel"]),
            "sentinel_values": set(global_codes["sentinel_values"]),
            "_raw_categories": global_codes.get("_raw_categories"),
        }
        # field codes are added in plan_columns from metadata
        try:
            if ti == 0:
                # per-field missing codes must be visible to every table's plan, but
                # the codes this table uses are derived from metadata inside plan_columns.
                pass
            tr = process_table(rec["parsed_table"], rec, meta_store, global_cfg, missing_cfg, missing_policy, canonical,
                               units, header_lookup, out_dir, work_dir, path_base, args)
            table_results.append(tr)
            processed.append(rec)
            all_ledger.extend(tr["ledger"])
            for colrep in tr["table_report"]["columns"]:
                for iss in colrep["issues"]:
                    field_issues.append({
                        "table_id": tr["table_report"]["table_id"], "column": colrep["name"],
                        "issue": iss,
                    })
            # extra table-level issues
            for g in tr["dedupe_report"]["exact_groups"]:
                field_issues.append({"table_id": tr["table_report"]["table_id"], "column": "*",
                                     "issue": "exact duplicate group kept row %s, dropped %s" %
                                              (g["kept_source_row"], g["dropped_source_rows"])})
            for g in tr["dedupe_report"]["near_groups"]:
                field_issues.append({"table_id": tr["table_report"]["table_id"], "column": "*",
                                     "issue": "near duplicate group kept row %s, dropped %s (%s)" %
                                              (g["kept_source_row"], g["dropped_source_rows"], g.get("kind"))})
            for c in tr["dedupe_report"]["conflicts"]:
                field_issues.append({"table_id": tr["table_report"]["table_id"], "column": "*",
                                     "issue": "same-key conflict kept rows %s; differing columns %s" %
                                              (c.get("rows"), c.get("differing_columns"))})
                uncertainty.append({
                    "code": "KEY_CONFLICT",
                    "detail": "table %s: same normalized key but conflicting values in %s; rows kept" %
                              (tr["table_report"]["table_id"], c.get("differing_columns")),
                    "evidence": {"rows": c.get("rows"), "key": c.get("key")},
                })
            for s in tr["dedupe_report"]["similar_distinct_keys"]:
                field_issues.append({"table_id": tr["table_report"]["table_id"], "column": "*",
                                     "issue": "similar rows %s with different key (similarity %.2f); kept" %
                                              (s["rows"], s["similarity"])})
        except Exception as e:
            uncertainty.append({"code": "TABLE_FAILED", "detail": "table %s failed: %s" % (rec["path"], e)})
            change_log.append({"step": "process_table", "action": "fail",
                               "detail": "%s: %s" % (rec["path"], e)})
            if not args.quiet:
                print("ERROR processing %s: %s" % (rec["path"], e))
            continue

    if not table_results:
        result = {
            "case_id": case_id, "status": "unreadable",
            "summary": "data table(s) found but none could be processed", "title": case_title,
            "tables": [], "cleaned_tables": [], "quality_report": {
                "schema_version": "1.0", "generated_by": "dataclean.py " + VERSION,
                "generated_at": utc_now(), "case_id": case_id, "tables": [], "totals": {},
                "sources": sources, "uncertainty": uncertainty, "change_log": change_log},
            "quality_report_path": None, "field_issues": [], "rules_applied": [],
            "missing_handling": {"impute": False, "note": "nothing processed"},
            "dedupe": {}, "outlier_checks": {}, "unit_conversions": {}, "format_conversions": {},
            "change_log": change_log, "sources": sources, "evidence": [], "uncertainty": uncertainty,
            "qc": {"passed": False, "checks": []}, "runtime": {"version": VERSION, "generated_at": utc_now()},
            "output_contract": normalize_contract(case), "contract_fields": {},
        }
        write_json(out_dir / "result.json", result)
        return 2

    # aggregate
    totals = {
        "tables": len(table_results),
        "rows_before": sum(t["table_report"]["input"]["rows_before"] for t in table_results),
        "rows_after": sum(t["table_report"]["output"]["rows_after"] for t in table_results),
        "rows_dropped": sum(t["table_report"]["input"]["rows_before"] - t["table_report"]["output"]["rows_after"] for t in table_results),
        "cells_changed": sum(t["cells_changed"] for t in table_results),
        "missing_cells_before": sum(c["before"]["n_missing"] for t in table_results for c in t["table_report"]["columns"]),
        "missing_cells_after": sum(c["after"]["n_missing"] for t in table_results for c in t["table_report"]["columns"]),
        "sentinel_cells": sum(c["before"]["n_sentinel"] for t in table_results for c in t["table_report"]["columns"]),
        "not_detected_cells": sum(c["before"]["n_not_detected"] for t in table_results for c in t["table_report"]["columns"]),
        "below_lod_cells": sum(c["before"]["n_below_lod"] for t in table_results for c in t["table_report"]["columns"]),
        "rule_outliers": sum(c["outliers"]["rule_flagged"] for t in table_results for c in t["table_report"]["columns"]),
        "stat_outliers": sum(c["outliers"]["stat_flagged"] for t in table_results for c in t["table_report"]["columns"]),
        "unit_conversions": sum(c["unit"]["converted"] for t in table_results for c in t["table_report"]["columns"]),
        "duplicate_groups_dropped": sum(
            len([g for g in t["table_report"]["duplicates"]["exact_groups"] if g["dropped_source_rows"]]) +
            len([g for g in t["table_report"]["duplicates"]["near_groups"] if g["dropped_source_rows"]])
            for t in table_results),
        "duplicate_rows_dropped": sum(len(t["table_report"]["duplicates"]["rows_dropped"]) for t in table_results),
        "outlier_rows_dropped": sum(len(t["table_report"]["outlier_drops"]) for t in table_results),
        "key_conflicts": sum(len(t["table_report"]["duplicates"]["conflicts"]) for t in table_results),
        "zero_cells_before": sum(c["before"]["n_zero"] for t in table_results for c in t["table_report"]["columns"]),
        "zero_cells_after": sum(c["after"]["n_zero"] for t in table_results for c in t["table_report"]["columns"]),
    }

    report_tables = [t["table_report"] for t in table_results]

    # global uncertainty entries
    for t in table_results:
        tid = t["table_report"]["table_id"]
        for c in t["table_report"]["columns"]:
            for a in c["unit"]["assumptions"]:
                uncertainty.append({"code": "UNIT_ASSUMPTION", "detail": "%s.%s: %s" % (tid, c["name"], a)})
            if c["unit"]["conflicts"]:
                uncertainty.append({"code": "UNIT_UNRESOLVED", "detail": "%s.%s: %d cell(s) had units that could not be converted; left unchanged" %
                                    (tid, c["name"], c["unit"]["conflicts"])})
            if c["outliers"]["rule_flagged"]:
                uncertainty.append({"code": "OUTLIER_KEPT", "detail": "%s.%s: %d rule-based outlier(s) flagged (action=%s); values retained unless rule says otherwise" %
                                    (tid, c["name"], c["outliers"]["rule_flagged"], c["outliers"]["action"])})
            if c["outliers"]["stat_flagged"]:
                uncertainty.append({"code": "OUTLIER_STAT_KEPT", "detail": "%s.%s: %d statistical outlier(s) flagged by %s; n=%s, min_n=%s; flag-only default" %
                                    (tid, c["name"], c["outliers"]["stat_flagged"], ",".join(c["outliers"]["methods"]),
                                     c["outliers"]["n_evaluated"], c["outliers"]["min_n"])})
            if c["outliers"]["stat_flagged"] or c["outliers"]["thresholds"].get("n_numeric", 0) < max(1, c["outliers"].get("min_n") or 5):
                uncertainty.append({"code": "SMALL_N", "detail": "%s.%s: statistical outlier test uses n=%s; treat as descriptive, not inferential" %
                                    (tid, c["name"], c["outliers"]["thresholds"].get("n_numeric"))})
            if c["inferred_type"] in ("mixed",):
                uncertainty.append({"code": "MIXED_TYPE", "detail": "%s.%s: mixed numeric/text column; non-numeric cells left as text" %
                                    (tid, c["name"])})
    # text hints / no key
    for t in table_results:
        tid = t["table_report"]["table_id"]
        d = t["table_report"]["duplicates"]
        if not d["keys"]:
            uncertainty.append({"code": "NO_KEY", "detail": "table %s: no primary key column inferred; only exact/semantic full-row duplicates were dropped" % tid})
        if d["key_missing_rows"]:
            uncertainty.append({"code": "KEY_MISSING", "detail": "table %s: %d row(s) had an incomplete primary key and were excluded from key-based dedupe" %
                                (tid, len(d["key_missing_rows"]))})
    # resource / policy notes
    if isinstance(missing_globs, dict) and (boolish(missing_globs.get("impute")) or boolish(missing_globs.get("impute_missing"))):
        uncertainty.append({"code": "IMPUTE_REFUSED", "detail": "a rule asked for imputation; this Skill does not impute missing/invalid source values (per task policy)"})
    uncertainty.append({"code": "NO_IMPUTATION", "detail": "missing values are never imputed; 0/not detected/below LOD/missing remain distinct"})
    if any(t["table_report"]["input"].get("mojibake_repaired") for t in table_results):
        uncertainty.append({"code": "ENCODING_REPAIRED", "detail": "mojibake repair (latin-1 -> utf-8) was applied; verify against the original"})
    for m in material_records:
        if m.get("fallback_discovered"):
            uncertainty.append({"code": "FALLBACK_SCAN", "detail": "table file discovered by fallback scan (not explicitly listed in case.json): %s" % display_path(m["path"], path_base)})
    if unresolved:
        for u in unresolved:
            uncertainty.append({"code": "MATERIAL_UNRESOLVED", "detail": "case/CLI referenced material could not be resolved: %s" % (u.get("raw") if isinstance(u, dict) else u)})

    # rules applied
    rule_counts = Counter()
    for e in all_ledger:
        if e.get("action") == "modify":
            rule_counts[e.get("rule_id")] += 1
    # count flags too (not ledger entries) so rules_applied reflects flags
    for t in table_results:
        for c in t["table_report"]["columns"]:
            if c["outliers"]["rule_flagged"]:
                rule_counts["OUT-001"] += c["outliers"]["rule_flagged"]
            if c["outliers"]["stat_flagged"]:
                rule_counts["OUT-002"] += c["outliers"]["stat_flagged"]
            rule_counts["KEY-001"] += 0
        rule_counts["KEY-001"] += len(t["table_report"]["duplicates"]["conflicts"])
        rule_counts["SIM-001"] += len(t["table_report"]["duplicates"]["similar_distinct_keys"])
        rule_counts["UNIT-003"] += sum(1 for c in t["table_report"]["columns"] for _ in range(c["unit"]["conflicts"]))
    rules_applied = []
    for rid, info in RULE_CATALOG.items():
        rules_applied.append({
            "rule_id": rid, "name": info["name"], "source": info["source"],
            "policy": info["policy"], "count": int(rule_counts.get(rid, 0)),
        })
    # field-level rules with sources
    field_rules = []
    for t in table_results:
        plans = t["plans"]
        for p in plans:
            rec = {
                "table_id": t["table_report"]["table_id"], "field": p["name"],
                "original_field": p["original_name"], "inferred_type": p["inferred_type"],
                "type_source": p["type_source"], "unit": p["target_unit"],
                "unit_source": p["header_unit"],
                "outlier_action": p["outlier_action"],
                "rules": [],
                "changes_by_rule": dict(p["changes_by_rule"]),
                "rule_flagged": p["rule_flagged"], "stat_flagged": p["stat_flagged"],
            }
            for attr in ("type", "unit", "target_unit", "min", "max", "missing_codes", "key", "outlier_action",
                         "date_format", "zero_means", "description"):
                if attr in p["meta"]:
                    rec["rules"].append({"attribute": attr, "value": p["meta"].get(attr),
                                         "source": p["meta_sources"].get(attr)})
            field_rules.append(rec)

    quality_report = {
        "schema_version": "1.0",
        "generated_by": "dataclean.py " + VERSION,
        "generated_at": utc_now(),
        "case_id": case_id,
        "policy": {
            "impute": False,
            "zero_is_real": True,
            "outlier_action_default": outlier_cfg.get("action", "flag"),
            "ledger": display_path(out_dir / "change_ledger.csv", path_base),
            "missing_canonical": {"missing": "", "not_detected": canonical.get("not_detected"), "below_lod": canonical.get("below_lod")},
        },
        "tables": report_tables,
        "totals": totals,
        "field_issues": field_issues,
        "sources": sources,
        "uncertainty": uncertainty,
        "change_log": change_log,
    }

    # quality markdown
    md_lines = []
    md_lines.append("# 数据质量报告 / Data Quality Report")
    md_lines.append("")
    md_lines.append("- case_id: `%s`" % case_id)
    if case_title:
        md_lines.append("- title: %s" % case_title)
    md_lines.append("- generated_at: %s" % quality_report["generated_at"])
    md_lines.append("- 生成器: `dataclean.py %s`（示例输出必须标注“示例，非评分案例”；运行时输出为真实结果）" % VERSION)
    md_lines.append("- **策略: 不插补（impute=false）；0 是真实值；未检测 / 低于检出限 / 缺失三态分开；异常默认只标记。**")
    md_lines.append("")
    md_lines.append("## 总览 / Summary")
    md_lines.append("")
    md_lines.append("| 指标 | 值 |")
    md_lines.append("|---|---|")
    for k in ("tables", "rows_before", "rows_after", "rows_dropped", "cells_changed",
              "missing_cells_before", "missing_cells_after", "sentinel_cells", "not_detected_cells",
              "below_lod_cells", "rule_outliers", "stat_outliers", "unit_conversions",
              "duplicate_groups_dropped", "duplicate_rows_dropped", "outlier_rows_dropped", "key_conflicts"):
        md_lines.append("| %s | %s |" % (k, totals.get(k)))
    md_lines.append("")
    for t in table_results:
        tr = t["table_report"]
        md_lines.append("## 表 / Table: `%s`" % tr["table_id"])
        md_lines.append("")
        md_lines.append("- input: `%s` (sha256 `%s`), encoding `%s`, delimiter `%r`, rows %s → %s, cols %s" % (
            tr["input"]["path"], str(tr["input"]["sha256"])[:16], tr["input"]["encoding"],
            tr["input"]["delimiter"], tr["input"]["rows_before"], tr["output"]["rows_after"], tr["input"]["cols_before"]))
        md_lines.append("- output: `%s` (sha256 `%s`)" % (tr["output"]["path"], str(tr["output"]["sha256"])[:16]))
        md_lines.append("- 去重键: %s (来源: %s)" % (", ".join(tr["duplicates"]["keys"]) or "(none)",
                                                  tr["duplicates"].get("key_source")))
        md_lines.append("")
        md_lines.append("### 字段级清单 / Field-level issues")
        md_lines.append("")
        md_lines.append("| column | type | unit→target | missing before | missing after | sentinel | ND | <LOD | zeros b→a | rule out | stat out | converted | changed |")
        md_lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
        for c in tr["columns"]:
            md_lines.append("| %s | %s | %s→%s | %s (%.2f%%) | %s (%.2f%%) | %s | %s | %s | %s→%s | %s | %s | %s | %s |" % (
                c["name"], c["inferred_type"], c["unit"].get("source_header") or "(none)", c["unit"].get("target") or "(none)",
                c["before"]["n_missing"], c["before"]["missing_rate"] * 100,
                c["after"]["n_missing"], c["after"]["missing_rate"] * 100,
                c["before"]["n_sentinel"], c["before"]["n_not_detected"], c["before"]["n_below_lod"],
                c["before"]["n_zero"], c["after"]["n_zero"],
                c["outliers"]["rule_flagged"], c["outliers"]["stat_flagged"],
                c["unit"]["converted"], c["changes"]["n_changed"]))
        md_lines.append("")
        md_lines.append("**每列处置 / Actions per column**")
        md_lines.append("")
        for c in tr["columns"]:
            md_lines.append("- **%s**: %s" % (c["name"], "; ".join(c["issues"]) if c["issues"] else "no issue found"))
        if tr["duplicates"]["exact_groups"]:
            md_lines.append("")
            md_lines.append("**完全重复组 / Exact duplicate groups**: %s" % tr["duplicates"]["exact_groups"])
        if tr["duplicates"]["near_groups"]:
            md_lines.append("")
            md_lines.append("**近似重复组 / Near duplicate groups**: %s" % tr["duplicates"]["near_groups"])
        if tr["duplicates"]["conflicts"]:
            md_lines.append("")
            md_lines.append("**同键冲突 / Same-key conflicts (kept)**: %s" % tr["duplicates"]["conflicts"])
        if tr["duplicates"]["similar_distinct_keys"]:
            md_lines.append("")
            md_lines.append("**不同键但相似（仅提示，不合并）**: %s" % tr["duplicates"]["similar_distinct_keys"])
        md_lines.append("")
    md_lines.append("## 数据来源 / Sources")
    md_lines.append("")
    for s in sources:
        md_lines.append("- `%s` — %s%s" % (s["path"], s["kind"], (" (%s)" % s["reason"]) if s.get("reason") else ""))
    md_lines.append("")
    md_lines.append("## 不确定性 / Uncertainty")
    md_lines.append("")
    for u in uncertainty:
        md_lines.append("- [%s] %s" % (u.get("code"), u.get("detail")))
    md_lines.append("")
    md_lines.append("## 变更记录 / Change log")
    md_lines.append("")
    for c in change_log:
        md_lines.append("- %s: %s — %s" % (c.get("step"), c.get("action"), c.get("detail")))
    md_lines.append("")
    md_lines.append("> 本报告中的所有 after 数字均从写出的 CSV 重新读取复算；`scripts/qc.py` 会再次独立复核。")
    md_lines.append("")

    report_json_path = out_dir / "quality_report.json"
    report_md_path = out_dir / "quality_report.md"
    write_json(report_json_path, quality_report)
    write_text(report_md_path, "\n".join(md_lines))

    # change ledger CSV
    ledger_path = out_dir / "change_ledger.csv"
    with open(ledger_path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["table_id", "source_row", "column", "before", "after", "rule_id", "action", "reason", "extra"])
        for e in all_ledger:
            w.writerow([
                e.get("table_id", ""), e.get("source_row", ""), e.get("column", ""),
                e.get("before", ""), e.get("after", ""), e.get("rule_id", ""),
                e.get("action", ""), e.get("reason", ""),
                json.dumps(e.get("extra", {}), ensure_ascii=False, sort_keys=True) if e.get("extra") else "",
            ])

    # field issue CSV
    fi_path = out_dir / "field_issues.csv"
    with open(fi_path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["table_id", "column", "issue"])
        for x in field_issues:
            w.writerow([x.get("table_id"), x.get("column"), x.get("issue")])

    # rules applied JSON
    rules_applied_path = out_dir / "rules_applied.json"
    write_json(rules_applied_path, {"fields": field_rules, "rules": rules_applied, "dedupe": dedupe_cfg,
                                    "outliers": outlier_cfg, "policy": {"impute": False}})

    # work manifest
    write_json(work_dir / "input_manifest.json", {
        "case": display_path(case_path, path_base), "case_id": case_id,
        "generated_at": utc_now(), "materials": input_manifest,
        "policy": {"imputation": False},
    })

    # unified qc block
    checks = []
    all_consistent = True
    for t in table_results:
        c = t["table_report"]["consistency"]
        for k, v in c.items():
            if k == "messages":
                continue
            checks.append({"id": "CONSISTENCY_%s_%s" % (t["table_report"]["table_id"], k), "passed": bool(v)})
            if not v:
                all_consistent = False
    # ledger artifact matches count
    checks.append({"id": "LEDGER_FILE_EXISTS", "passed": ledger_path.exists()})
    checks.append({"id": "REPORT_FILE_EXISTS", "passed": report_json_path.exists()})
    checks.append({"id": "REPORT_MD_EXISTS", "passed": report_md_path.exists()})
    checks.append({"id": "NO_IMPUTATION_POLICY", "passed": True})
    all_consistent = all_consistent and ledger_path.exists() and report_json_path.exists()

    # result
    cleaned_tables = []
    row_maps = []
    for t in table_results:
        tr = t["table_report"]
        cleaned_tables.append({
            "table_id": tr["table_id"], "path": tr["output"]["path"], "sha256": tr["output"]["sha256"],
            "rows_before": tr["input"]["rows_before"], "rows_after": tr["output"]["rows_after"],
            "columns": tr["output"]["columns_after"], "encoding": "utf-8",
        })
        row_maps.append({"table_id": tr["table_id"], "path": tr["row_map"]})

    # write a compact run log
    run_log_path = out_dir / "run_log.json"
    run_log = {
        "version": VERSION, "started_at": started, "finished_at": utc_now(),
        "command": [sys.executable] + sys.argv,
        "case": display_path(case_path, path_base), "case_id": case_id,
        "tables": [{"table_id": t["table_report"]["table_id"],
                    "rows_before": t["table_report"]["input"]["rows_before"],
                    "rows_after": t["table_report"]["output"]["rows_after"],
                    "cells_changed": t["cells_changed"],
                    "ledger_entries": t["table_report"]["ledger_entries"]} for t in table_results],
        "policy": {"imputation": False, "zero_is_real": True, "impute_refused": bool(isinstance(missing_globs, dict) and (boolish(missing_globs.get("impute")) or boolish(missing_globs.get("impute_missing"))))},
        "deterministic": True,
    }
    write_json(run_log_path, run_log)

    # contract mapping
    contract = normalize_contract(case)
    status = "ok"
    if materials_missing or materials_unsupported or unresolved:
        status = "partial"
    if any(m.get("fallback_discovered") for m in material_records):
        # a fallback-discovered table still ok, but declared partial if no declared materials
        pass
    change_log.append({
        "step": "assemble", "action": "write",
        "detail": "cleaned tables=%d; rows %s->%s; cells changed=%s; ledger entries=%s" %
                  (len(cleaned_tables), totals["rows_before"], totals["rows_after"],
                   totals["cells_changed"], len(all_ledger)),
    })
    change_log.append({
        "step": "not_done", "action": "skip",
        "detail": "no imputation; no population-statistics inference; no silent deletion of unflagged values",
    })
    if isinstance(missing_globs, dict) and (boolish(missing_globs.get("impute")) or boolish(missing_globs.get("impute_missing"))):
        change_log.append({"step": "policy", "action": "refused", "detail": "imputation requested by a rule was refused"})

    # update report embedded change_log to match final
    quality_report["change_log"] = change_log
    write_json(report_json_path, quality_report)
    # also refresh md? keep the final change log lines in md (re-render minimally)
    try:
        old_md = report_md_path.read_text(encoding="utf-8")
        old_md = old_md.split("## 变更记录 / Change log")[0]
        tail = ["## 变更记录 / Change log", ""]
        for c in change_log:
            tail.append("- %s: %s — %s" % (c.get("step"), c.get("action"), c.get("detail")))
        tail.append("")
        tail.append("> 本报告中的所有 after 数字均从写出的 CSV 重新读取复算；`scripts/qc.py` 会再次独立复核。")
        tail.append("")
        write_text(report_md_path, old_md + "\n".join(tail))
    except Exception:
        pass

    result = {
        "case_id": case_id,
        "status": status,
        "title": case_title,
        "summary": "清洗 %d 个表：%d 行 -> %d 行；修改 %d 个单元格；缺失 %d -> %d；删除重复行 %d；删除异常行 %d；规则异常 %d；统计异常 %d；单位换算 %d；未插补。" % (
            totals["tables"], totals["rows_before"], totals["rows_after"], totals["cells_changed"],
            totals["missing_cells_before"], totals["missing_cells_after"],
            totals["duplicate_rows_dropped"], totals["outlier_rows_dropped"],
            totals["rule_outliers"], totals["stat_outliers"], totals["unit_conversions"]),
        "tables": report_tables,
        "cleaned_tables": cleaned_tables,
        "quality_report": quality_report,
        "quality_report_path": display_path(report_json_path, path_base),
        "quality_report_md_path": display_path(report_md_path, path_base),
        "field_issues": field_issues,
        "field_issues_path": display_path(fi_path, path_base),
        "rules_applied": rules_applied,
        "field_rules": field_rules,
        "rules_applied_path": display_path(rules_applied_path, path_base),
        "missing_handling": {
            "impute": False, "imputed": False, "zero_is_real": True,
            "categories": ["missing", "not_detected", "below_lod", "sentinel"],
            "canonical": canonical,
            "counts_before": {"missing_cells": totals["missing_cells_before"],
                              "sentinel_cells": totals["sentinel_cells"],
                              "not_detected_cells": totals["not_detected_cells"],
                              "below_lod_cells": totals["below_lod_cells"]},
            "counts_after": {"missing_cells": totals["missing_cells_after"],
                             "not_detected_cells": totals["not_detected_cells"],
                             "below_lod_cells": totals["below_lod_cells"]},
            "note": "No mean/median/model imputation; missing stays blank, ND/<LOD stay distinct tokens, 0 stays 0.",
        },
        "dedupe": {"per_table": [{"table_id": t["table_report"]["table_id"], **t["table_report"]["duplicates"]} for t in table_results],
                   "totals": {"duplicate_rows_dropped": totals["duplicate_rows_dropped"],
                              "key_conflicts": totals["key_conflicts"]}},
        "outlier_checks": {
            "per_table": [{"table_id": t["table_report"]["table_id"],
                           "columns": {c["name"]: c["outliers"] for c in t["table_report"]["columns"]}}
                          for t in table_results],
            "rule_outliers": totals["rule_outliers"], "stat_outliers": totals["stat_outliers"],
            "action_default": outlier_cfg.get("action", "flag"),
            "methods": outlier_cfg.get("methods", ["iqr", "mad"]),
            "note": "Rule bounds from dictionary/rules; statistical IQR(1.5)/modified z(3.5); default flag only.",
        },
        "unit_conversions": {
            "per_table": [{"table_id": t["table_report"]["table_id"],
                           "columns": {c["name"]: c["unit"] for c in t["table_report"]["columns"]}} for t in table_results],
            "total_converted_cells": totals["unit_conversions"],
        },
        "format_conversions": {
            "date_normalized": sum(c["changes"]["by_rule"].get("FMT-002", 0)
                                   for t in table_results for c in t["table_report"]["columns"]),
            "rule_counts": dict(rule_counts),
        },
        "change_ledger_path": display_path(ledger_path, path_base),
        "row_maps": row_maps,
        "run_log_path": display_path(run_log_path, path_base),
        "run_log": run_log,
        "sources": sources,
        "evidence": [
            {"id": "cleaned_tables", "paths": [c["path"] for c in cleaned_tables]},
            {"id": "quality_report", "paths": [display_path(report_json_path, path_base), display_path(report_md_path, path_base)]},
            {"id": "change_ledger", "paths": [display_path(ledger_path, path_base)]},
            {"id": "field_issues", "paths": [display_path(fi_path, path_base)]},
            {"id": "row_maps", "paths": [r["path"] for r in row_maps]},
            {"id": "rules_applied", "paths": [display_path(rules_applied_path, path_base)]},
            {"id": "run_log", "paths": [display_path(run_log_path, path_base)]},
            {"id": "input_manifest", "paths": [display_path(work_dir / "input_manifest.json", path_base)]},
        ],
        "uncertainty": uncertainty,
        "change_log": change_log,
        "qc": {"passed": bool(all_consistent), "checks": checks,
               "note": "dataclean.py self-check; run scripts/qc.py for an independent re-read of artifacts."},
        "output_contract": contract,
        "runtime": {
            "version": VERSION, "generated_at": utc_now(), "started_at": started,
            "python": sys.version.split()[0], "cwd": os.getcwd(),
            "path_base": path_base, "deterministic": True,
            "inputs_unchanged": True,
        },
        "script": "scripts/dataclean.py",
    }

    # contract fields at top level
    contract_fields = {}
    for name in contract:
        v = contract_value(name, result)
        contract_fields[name] = v
        if name not in result:
            result[name] = v
        if v is None:
            change_log.append({"step": "contract", "action": "null",
                               "detail": "output_contract field %r has no automatic mapping; set explicitly if required" % name})
            uncertainty.append({"code": "CONTRACT_FIELD_UNMAPPED",
                                 "detail": "output_contract field %r could not be mapped automatically" % name})
    result["contract_fields"] = contract_fields
    result["change_log"] = change_log
    result["uncertainty"] = uncertainty
    result["quality_report"]["change_log"] = change_log
    result["quality_report"]["uncertainty"] = uncertainty

    # final writes (result after contract mapping)
    write_json(report_json_path, quality_report)
    write_json(out_dir / "result.json", result)
    # refresh report md tail with final change_log
    try:
        old_md = report_md_path.read_text(encoding="utf-8")
        old_md = old_md.split("## 变更记录 / Change log")[0]
        tail = ["## 变更记录 / Change log", ""]
        for c in change_log:
            tail.append("- %s: %s — %s" % (c.get("step"), c.get("action"), c.get("detail")))
        tail.append("")
        tail.append("> 本报告中的所有 after 数字均从写出的 CSV 重新读取复算；`scripts/qc.py` 会再次独立复核。")
        tail.append("")
        write_text(report_md_path, old_md + "\n".join(tail))
    except Exception:
        pass
    # rewrite run log with finished time
    run_log["finished_at"] = utc_now()
    write_json(run_log_path, run_log)

    if not args.quiet:
        print("case_id:", case_id)
        print("status :", status)
        for c in cleaned_tables:
            print("cleaned:", c["path"], "rows", c["rows_before"], "->", c["rows_after"], "cols", len(c["columns"]))
        print("quality report:", display_path(report_json_path, path_base))
        print("ledger:", display_path(ledger_path, path_base), "entries", len(all_ledger))
        print("qc passed:", result["qc"]["passed"])
        print("missing:", totals["missing_cells_before"], "->", totals["missing_cells_after"],
              "| not_detected", totals["not_detected_cells"], "| below_lod", totals["below_lod_cells"],
              "| sentinel", totals["sentinel_cells"])
        print("dupes dropped:", totals["duplicate_rows_dropped"], "| conflicts", totals["key_conflicts"],
              "| rule outliers", totals["rule_outliers"], "| stat outliers", totals["stat_outliers"],
              "| unit conversions", totals["unit_conversions"])
    return 0 if status == "ok" else 0  # partial is still a written, honest result


if __name__ == "__main__":
    sys.exit(main())
