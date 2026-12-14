#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""analyze.py — evidence-preserving statistical analysis runner.

    # explicit
    python3 scripts/analyze.py --data input.csv --mode two_group \
        --outcome enzyme_activity --group group \
        --out /app/output/result.json --report /app/output/report.md

    # case-driven (reads analysis spec / field hints / output_contract)
    python3 scripts/analyze.py --case /input/case.json

    # SQLite
    python3 scripts/analyze.py --sqlite lab.sqlite --table measurements \
        --outcome value --group arm ...

What it does, in order
----------------------
1. load CSV/TSV/JSON/SQLite (encoding fallback, delimiter detection, read-only SQL)
2. audit fields (type, unit, missing tokens, non-numeric values)
3. account for duplicates (exact row or key), listwise-delete missing/invalid
   required fields, flag outliers and rerun a sensitivity analysis
4. descriptive statistics overall and by group (n is always reported)
5. normality (D'Agostino-Pearson K2) and variance homogeneity (Levene)
6. rule-based test selection: Student/Welch t, Mann-Whitney, ANOVA/Welch ANOVA,
   Kruskal-Wallis, paired t/Wilcoxon, Pearson/Spearman, chi-square/Fisher
7. effect size + 95% CI for every key estimate, including bootstrap CIs
8. multiplicity correction (Holm primary; Bonferroni and BH FDR also shown)
9. interpretation that binds p, effect, CI, n and caveats together
10. write result.json + report.md + run log; fill case output_contract fields

The runner never invents a value: any unavailable quantity is null with a
reason in uncertainty / change_log. Exit codes: 0 = wrote result (status may
be partial), 2 = fatal data/argument problem (an honest result is still written).
"""

from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import io
import json
import math
import os
import platform
import random
import re
import sqlite3
import sys
import time
import traceback
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
SKILL_ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import statkit as sk  # noqa: E402

TOOL_NAME = "p2-stat-analysis"
TOOL_VERSION = "1.0.0"
STANDARD_FIELDS = [
    "cleaning_summary", "descriptive_stats", "assumption_checks",
    "hypothesis_tests", "effect_sizes", "confidence_intervals",
    "multiple_comparison", "interpretation", "figure_plan", "sources",
    "uncertainty", "change_log", "reproducibility",
]
NA_TOKENS = {
    "", "na", "n/a", "nan", "null", "none", "missing", "#n/a", "n.a.",
    "缺失", "无", "未测", "未记录",
}
DATE_PATTERNS = [
    re.compile(r"^\d{4}[-/]\d{1,2}[-/]\d{1,2}([ T].*)?$"),
    re.compile(r"^\d{1,2}/\d{1,2}/\d{4}$"),
    re.compile(r"^\d{4}年\d{1,2}月\d{1,2}日$"),
]
MODE_SYNONYMS = {
    "two_group": "group", "two_group_independent": "group", "two-group": "group",
    "independent_two_group": "group", "t_test": "group", "welch": "group",
    "multi_group": "group", "multi_group_independent": "group", "one_way": "group",
    "anova": "group", "group": "group",
    "paired": "paired", "paired_t": "paired", "paired_test": "paired",
    "correlation": "correlation", "corr": "correlation",
    "categorical": "categorical", "association": "categorical",
    "chi_square": "categorical", "contingency": "categorical",
    "describe": "describe", "descriptive": "describe", "summary": "describe",
}


# ---------------------------------------------------------------------------
# small utilities
# ---------------------------------------------------------------------------
def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def as_text(v):
    if v is None:
        return None
    if isinstance(v, str):
        return v.strip()
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float) and math.isnan(v):
        return None
    return str(v).strip()


def is_missing(v) -> bool:
    if v is None:
        return True
    s = as_text(v)
    return s == "" or s.lower() in NA_TOKENS


def parse_number(v):
    """Return (float|None, reason). reason is None, 'missing' or 'invalid_numeric'."""
    if is_missing(v):
        return None, "missing"
    s = as_text(v)
    try:
        x = float(s)
    except (TypeError, ValueError):
        return None, "invalid_numeric"
    if not math.isfinite(x):
        return None, "invalid_numeric"
    return x, None


def infer_type(values):
    vals = [as_text(v) for v in values if not is_missing(v)]
    if not vals:
        return "empty"
    numeric_ok = 0
    for v in vals:
        try:
            x = float(v)
            if math.isfinite(x):
                numeric_ok += 1
        except (TypeError, ValueError):
            pass
    if numeric_ok == len(vals):
        return "numeric"
    if all(any(p.match(v) for p in DATE_PATTERNS) for v in vals):
        return "date"
    low = {v.lower() for v in vals}
    if low <= {"true", "false", "yes", "no", "t", "f", "y", "n"}:
        return "boolean"
    unique = len(set(vals))
    if unique <= max(20, int(len(vals) * 0.5)):
        return "categorical"
    return "text"


def _first(*vals):
    for v in vals:
        if v is not None and v != "":
            return v
    return None


def fmt_num(x, digits=3):
    if x is None:
        return "NA"
    if isinstance(x, float) and math.isinf(x):
        return "Inf" if x > 0 else "-Inf"
    if abs(x) >= 1e6 or (abs(x) > 0 and abs(x) < 1e-4):
        return f"{x:.{digits}g}"
    return f"{x:.{digits}f}".rstrip("0").rstrip(".") if "." in f"{x:.{digits}f}" else f"{x:.{digits}f}"


def fmt_p(p):
    if p is None:
        return "NA"
    if p < 0.0001:
        return "<0.0001"
    return f"{p:.4f}"


def fmt_df(df):
    if df is None:
        return "NA"
    if isinstance(df, float) and abs(df - round(df)) < 1e-9:
        return str(int(round(df)))
    return fmt_num(df, 2)


def _resource_path(rel):
    p = SKILL_ROOT / rel
    return rel.replace("\\", "/") if p.exists() else rel


# ---------------------------------------------------------------------------
# loading: CSV / TSV / JSON / SQLite
# ---------------------------------------------------------------------------
def _read_text_with_fallback(path: Path):
    last_err = None
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return path.read_text(encoding=enc), enc
        except UnicodeDecodeError as exc:
            last_err = exc
    raise last_err


def _normalise_header(cells):
    headers = []
    seen = {}
    for i, raw in enumerate(cells):
        name = (raw or "").replace("\ufeff", "").strip() or f"column_{i + 1}"
        if name in seen:
            seen[name] += 1
            name = f"{name}_{seen[name]}"
        else:
            seen[name] = 1
        headers.append(name)
    return headers


def read_csv_file(path: Path):
    text, encoding = _read_text_with_fallback(path)
    suffix = path.suffix.lower()
    delimiter = "\t" if suffix == ".tsv" else None
    warnings = []
    if delimiter is None:
        sample = text[:8192]
        try:
            delimiter = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
        except csv.Error:
            delimiter = ","
            warnings.append("delimiter detection failed; assumed comma")
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    raw_rows = list(reader)
    if not raw_rows:
        raise ValueError("empty CSV/TSV file: %s" % path)
    headers = _normalise_header(raw_rows[0])
    rows = []
    blank = 0
    ragged = 0
    for r in raw_rows[1:]:
        if all((c or "").strip() == "" for c in r):
            blank += 1
            continue
        if len(r) < len(headers):
            r = list(r) + [None] * (len(headers) - len(r))
            ragged += 1
        elif len(r) > len(headers):
            r = list(r[: len(headers)])
            ragged += 1
        rows.append(dict(zip(headers, r)))
    if ragged:
        warnings.append("%d row(s) had a different number of cells and were padded/truncated" % ragged)
    source = {
        "kind": "csv" if suffix != ".tsv" else "tsv",
        "path": str(path),
        "sha256": sha256_file(path),
        "bytes": path.stat().st_size,
        "encoding": encoding,
        "delimiter": "tab" if delimiter == "\t" else delimiter,
        "rows": len(rows),
        "columns": headers,
        "blank_rows_skipped": blank,
    }
    return rows, headers, source, warnings


def read_json_file(path: Path):
    obj = json.loads(_read_text_with_fallback(path)[0])
    warnings = []
    if isinstance(obj, list):
        raw = obj
    elif isinstance(obj, dict):
        raw = None
        for key in ("data", "rows", "records", "table", "items"):
            if isinstance(obj.get(key), list):
                raw = obj[key]
                break
        if raw is None and isinstance(obj.get("columns"), list) and isinstance(obj.get("rows"), list):
            cols = obj["columns"]
            raw = [dict(zip(cols, row)) for row in obj["rows"]]
        if raw is None and obj and all(isinstance(v, list) for v in obj.values()):
            n = max(len(v) for v in obj.values())
            raw = [{k: (v[i] if i < len(v) else None) for k, v in obj.items()} for i in range(n)]
            warnings.append("interpreted JSON object of column arrays as records")
    else:
        raise ValueError("JSON data must be a list of records or an object containing 'data'/'rows'")
    if not raw:
        raise ValueError("empty JSON data: %s" % path)
    if not all(isinstance(r, dict) for r in raw):
        raise ValueError("JSON records must be objects")
    headers = []
    for r in raw:
        for k in r:
            if k not in headers:
                headers.append(str(k))
    rows = []
    for r in raw:
        row = {}
        for c in headers:
            v = r.get(c, None) if c in r else r.get(c, None)
            row[c] = v if isinstance(v, str) or v is None else as_text(v)
        rows.append(row)
    source = {
        "kind": "json", "path": str(path), "sha256": sha256_file(path),
        "bytes": path.stat().st_size, "rows": len(rows), "columns": headers,
    }
    return rows, headers, source, warnings


def read_sqlite_file(path: Path, sql=None, table=None):
    warnings = []
    if not path.exists():
        raise FileNotFoundError("SQLite database not found: %s" % path)
    con = sqlite3.connect(str(path))
    declared_types = {}
    try:
        if table is None and sql is None:
            tables = [r[0] for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()]
            if len(tables) == 1:
                table = tables[0]
            else:
                raise ValueError(
                    "SQLite database has %d tables (%s); pass --table or --sql"
                    % (len(tables), ", ".join(tables))
                )
        if sql is None:
            safe = table.replace('"', '""')
            sql = 'SELECT * FROM "%s"' % safe
            try:
                declared_types = {
                    r[1]: r[2] for r in con.execute('PRAGMA table_info("%s")' % safe).fetchall()
                }
            except sqlite3.Error:
                warnings.append("could not read PRAGMA table_info")
        cur = con.execute(sql)
        headers = [d[0] for d in (cur.description or [])]
        fetched = cur.fetchall()
    finally:
        con.close()
    rows = []
    for tup in fetched:
        row = {}
        for c, v in zip(headers, tup):
            if v is None:
                row[c] = None
            elif isinstance(v, (int, float)):
                row[c] = as_text(v)
            elif isinstance(v, bytes):
                row[c] = v.hex()
            else:
                row[c] = as_text(v)
        rows.append(row)
    source = {
        "kind": "sqlite", "path": str(path), "sha256": sha256_file(path),
        "bytes": path.stat().st_size, "sql": sql, "table": table,
        "rows": len(rows), "columns": headers,
        "declared_column_types": declared_types,
    }
    return rows, headers, source, warnings


def resolve_path(value, base_dir: Path):
    p = Path(str(value))
    if p.is_absolute():
        return p
    candidate = base_dir / p
    if candidate.exists():
        return candidate
    return Path.cwd() / p


def find_case_data_path(case, case_dir: Path):
    """Best-effort discovery of the data file named by a case.json."""
    candidates = []
    for key in ("data", "data_file", "data_path", "dataset", "input_file", "input"):
        v = case.get(key)
        if isinstance(v, str):
            candidates.append(v)
        elif isinstance(v, dict) and isinstance(v.get("path"), str):
            candidates.append(v["path"])
    mats = case.get("materials") or case.get("files") or case.get("resources")
    if isinstance(mats, dict):
        for k, v in mats.items():
            if isinstance(v, str) and v.lower().endswith((".csv", ".tsv", ".db", ".sqlite", ".sqlite3", ".json")):
                if k.lower() in ("data", "dataset") or "dict" not in k.lower():
                    candidates.append(v)
            elif isinstance(v, dict) and isinstance(v.get("path"), str):
                low = (k + " " + str(v.get("role", ""))).lower()
                if "dict" not in low and "schema" not in low:
                    candidates.append(v["path"])
    if isinstance(mats, list):
        for item in mats:
            if isinstance(item, str):
                candidates.append(item)
            elif isinstance(item, dict):
                p = item.get("path") or item.get("file")
                if isinstance(p, str) and "dict" not in str(item.get("role", "")).lower():
                    candidates.append(p)
    exts = (".csv", ".tsv", ".db", ".sqlite", ".sqlite3", ".json")
    filtered = []
    for c in candidates:
        low = c.lower()
        if low.endswith(exts) and "data_dictionary" not in low and "dictionary" not in low:
            filtered.append(c)
    if not filtered:
        return None
    # prefer tabular extensions over json
    for ext in (".csv", ".tsv", ".db", ".sqlite", ".sqlite3"):
        for c in filtered:
            if c.lower().endswith(ext):
                p = resolve_path(c, case_dir)
                if p.exists():
                    return p
    p = resolve_path(filtered[0], case_dir)
    return p if p.exists() else None


def read_data_dictionary(case, case_dir, spec):
    candidates = []
    for obj in (case, spec):
        if not isinstance(obj, dict):
            continue
        for key in ("data_dictionary", "data_dictionary_file", "dictionary", "fields"):
            if key in obj:
                candidates.append(obj[key])
        mats = obj.get("materials")
        if isinstance(mats, dict):
            for key in ("data_dictionary", "data_dictionary_path", "dictionary"):
                if key in mats:
                    candidates.append(mats[key])
    for c in candidates:
        if isinstance(c, dict):
            return c, {"role": "data_dictionary", "inline": True}
        if isinstance(c, str):
            p = resolve_path(c, case_dir)
            if p.exists():
                try:
                    obj = json.loads(p.read_text(encoding="utf-8"))
                    if isinstance(obj, dict):
                        return obj, {"role": "data_dictionary", "path": str(p),
                                     "sha256": sha256_file(p)}
                except Exception:
                    pass
    return None, None


def extract_contract(case):
    oc = case.get("output_contract") if isinstance(case, dict) else None
    names = []
    if isinstance(oc, list):
        for item in oc:
            if isinstance(item, str):
                names.append(item)
            elif isinstance(item, dict):
                n = item.get("field") or item.get("name") or item.get("key")
                if isinstance(n, str):
                    names.append(n)
    elif isinstance(oc, dict):
        fields = oc.get("fields")
        if isinstance(fields, list):
            names.extend([f for f in fields if isinstance(f, str)])
        else:
            names.extend([k for k in oc.keys()])
    return names


# ---------------------------------------------------------------------------
# argument parsing and spec resolution
# ---------------------------------------------------------------------------
def build_parser():
    ap = argparse.ArgumentParser(description="Evidence-preserving statistical analysis runner")
    ap.add_argument("--case", help="case.json path (reads analysis spec, data, output_contract)")
    ap.add_argument("--case-id")
    ap.add_argument("--data", help="CSV/TSV/JSON data file")
    ap.add_argument("--sqlite", help="SQLite database file")
    ap.add_argument("--sql", help="SQL SELECT to run against --sqlite")
    ap.add_argument("--table", help="SQLite table (default: only table if unique)")
    ap.add_argument("--mode", default=None,
                    help="auto|describe|two_group|multi_group|paired|correlation|categorical")
    ap.add_argument("--outcome", help="numeric outcome column")
    ap.add_argument("--outcome-b", help="second numeric column for paired mode")
    ap.add_argument("--group", help="group column")
    ap.add_argument("--x", help="x column (correlation)")
    ap.add_argument("--y", help="y column (correlation)")
    ap.add_argument("--cat-a", help="row category column (categorical association)")
    ap.add_argument("--cat-b", help="column category column (categorical association)")
    ap.add_argument("--alpha", type=float)
    ap.add_argument("--seed", type=int)
    ap.add_argument("--bootstrap", type=int)
    ap.add_argument("--permutations", type=int)
    ap.add_argument("--dedup", choices=["exact", "key", "none"])
    ap.add_argument("--dedup-key", help="comma separated key columns for --dedup key")
    ap.add_argument("--outlier", choices=["flag", "exclude", "off"])
    ap.add_argument("--units", nargs="*", help="column=unit pairs, e.g. value=U/mL")
    ap.add_argument("--question", help="analysis question for the interpretation")
    ap.add_argument("--example-label", help="mark outputs as an example (e.g. '示例，非评分案例')")
    ap.add_argument("--out", default="/app/output/result.json")
    ap.add_argument("--report", default=None)
    ap.add_argument("--log", default=None)
    ap.add_argument("--quiet", action="store_true")
    return ap


# ---------------------------------------------------------------------------
# cleaning and n accounting
# ---------------------------------------------------------------------------
class DataProblem(Exception):
    pass


def _cell_key(v):
    if is_missing(v):
        return None
    return as_text(v)


def prepare_data(rows, columns, role_cols, mode, spec):
    """Apply duplicate policy and listwise handling of required fields.

    Returns a dict with parsed records, per-column missing/invalid counts, n
    accounting up to the complete-case stage, and exclusion reasons.
    """
    n_raw = len(rows)
    dedup_policy = str(spec.get("dedup", "exact") or "exact").lower()
    if dedup_policy not in ("exact", "key", "none"):
        dedup_policy = "exact"

    exact_dups = []
    if not spec.get("_suppress_exact_dedup"):
        seen = set()
        for i, r in enumerate(rows):
            key = tuple(_cell_key(r.get(c)) for c in columns)
            if key in seen:
                exact_dups.append(i + 1)
            else:
                seen.add(key)

    key_dups = []
    key_incomplete = 0
    removed_rows = []
    if dedup_policy == "key":
        key_cols = spec.get("dedup_key") or []
        if isinstance(key_cols, str):
            key_cols = [c.strip() for c in key_cols.split(",") if c.strip()]
        if not key_cols or any(c not in columns for c in key_cols):
            raise DataProblem(
                "--dedup key needs --dedup-key with existing columns; got %r" % (key_cols,)
            )
        seen_keys = set()
        for i, r in enumerate(rows):
            vals = [_cell_key(r.get(c)) for c in key_cols]
            if any(v is None for v in vals):
                key_incomplete += 1
                continue
            key = tuple(vals)
            if key in seen_keys:
                key_dups.append(i + 1)
            else:
                seen_keys.add(key)

    removed_set = set()
    if dedup_policy == "exact":
        removed_set = set(exact_dups)
        removed_rows = list(exact_dups)
    elif dedup_policy == "key":
        removed_set = set(key_dups)
        removed_rows = list(key_dups)

    kept = [(i + 1, rows[i]) for i in range(n_raw) if (i + 1) not in removed_set]
    n_after_dedup = len(kept)

    def missing_counts(target_rows):
        return {c: sum(1 for r in target_rows if is_missing(r.get(c))) for c in columns}

    missing_raw = missing_counts(rows)
    missing_after = missing_counts([r for _, r in kept])

    required = []
    for role in ("outcome", "outcome_b", "group", "x", "y", "cat_a", "cat_b"):
        c = role_cols.get(role)
        if c and c not in required:
            required.append(c)

    numeric_roles = {
        "group": [],
        "paired": ["outcome", "outcome_b"],
        "correlation": ["x", "y"],
        "categorical": [],
        "describe": ["outcome"],
    }
    mode_for_numeric = "group" if mode == "group" else mode
    numeric_fields = numeric_roles.get(mode_for_numeric, [])
    if mode == "group":
        numeric_fields = ["outcome"]

    invalid_numeric = {c: 0 for c in columns}
    missing_required = {c: 0 for c in columns}
    excluded_rows = []
    excluded_reason_counts = {}
    records = []
    labels_seen = []
    for row_num, r in kept:
        rec = {"_row": row_num}
        reasons = []
        for role in ("outcome", "outcome_b", "x", "y"):
            col = role_cols.get(role)
            if not col:
                continue
            val, why = parse_number(r.get(col))
            if why == "missing":
                missing_required[col] = missing_required.get(col, 0) + 1
                if role in numeric_fields:
                    reasons.append("missing_%s" % col)
            elif why == "invalid_numeric":
                invalid_numeric[col] = invalid_numeric.get(col, 0) + 1
                reasons.append("invalid_numeric_%s" % col)
            rec[role] = val
        for role in ("group", "cat_a", "cat_b"):
            col = role_cols.get(role)
            if not col:
                continue
            raw = r.get(col)
            if is_missing(raw):
                missing_required[col] = missing_required.get(col, 0) + 1
                reasons.append("missing_%s" % col)
                lab = None
            else:
                lab = as_text(raw)
            rec[role] = lab
        if reasons:
            excluded_rows.append({"row": row_num, "reasons": reasons})
            for reason in reasons:
                excluded_reason_counts[reason] = excluded_reason_counts.get(reason, 0) + 1
            continue
        if mode == "categorical":
            labels_seen.append(rec["cat_a"])
            labels_seen.append(rec["cat_b"])
        records.append(rec)

    if mode == "group":
        group_order = []
        for rec in records:
            if rec["group"] not in group_order:
                group_order.append(rec["group"])
    else:
        group_order = []

    # Some fields may be non-numeric only because of the chosen role; report
    # type coercion counters for every role column that was actually numeric.
    field_types = {
        c: infer_type([r.get(c) for r in rows]) for c in columns
    }
    return {
        "records": records,
        "group_order": group_order,
        "n_raw": n_raw,
        "n_after_dedup": n_after_dedup,
        "n_complete": len(records),
        "n_excluded_listwise": n_after_dedup - len(records),
        "dedup": {
            "policy": dedup_policy,
            "exact_duplicate_rows": exact_dups,
            "key_duplicate_rows": key_dups,
            "key_columns": spec.get("dedup_key"),
            "key_incomplete_rows": key_incomplete,
            "rows_removed": len(removed_rows),
            "removed_row_numbers": removed_rows[:50],
            "note": ("categorical-table mode: identical category combinations are expected; exact duplicate rows are not treated as duplicate records unless a key policy is requested"
                     if spec.get("_suppress_exact_dedup") else None),
        },
        "missing": {
            "counts_by_column_raw": missing_raw,
            "counts_by_column_after_dedup": missing_after,
            "required_columns": required,
            "missing_required_counts": missing_required,
            "invalid_numeric_by_column": invalid_numeric,
            "rows_excluded_listwise": len(excluded_rows),
            "exclusion_reasons": excluded_reason_counts,
            "excluded_rows_sample": excluded_rows[:40],
            "total_excluded_rows": len(excluded_rows),
        },
        "types": field_types,
    }


def count_by_group(records):
    counts = {}
    for rec in records:
        g = rec.get("group")
        if g is not None:
            counts[g] = counts.get(g, 0) + 1
    return counts


def outlier_analysis(records, mode, group_order, policy, alpha):
    """Detect outliers and return (primary_records, sensitivity_records, info)."""
    info = {
        "method": "Tukey IQR (1.5*IQR) and modified z-score (MAD, |0.6745*(x-median)/MAD|>3.5); union used for sensitivity",
        "policy": policy,
        "vectors": [],
        "flagged_rows": [],
        "total_flagged": 0,
        "note": "Outliers are flagged, not silently deleted. Small groups (n<4) are not flagged.",
    }
    if policy == "off" or mode == "categorical":
        info["note"] = "outlier detection skipped (policy=off or categorical mode)"
        return records, None, info

    def detect_vector(indices, values, label):
        det = sk.detect_outliers(values)
        flags = set(det["union"])
        rows_iqr = [records[indices[k]]["_row"] for k in det["iqr"]]
        rows_mod = [records[indices[k]]["_row"] for k in det["modified_z"]]
        rows_union = [records[indices[k]]["_row"] for k in sorted(flags)]
        info["vectors"].append({
            "group": label, "n": len(values),
            "iqr_flagged_rows": rows_iqr,
            "modified_z_flagged_rows": rows_mod,
            "flagged_rows": rows_union,
            "flagged_values": [values[k] for k in sorted(flags)],
        })
        return flags

    all_global = set()
    if mode == "group":
        for g in group_order:
            inds = [i for i, r in enumerate(records) if r["group"] == g]
            vals = [records[i]["outcome"] for i in inds]
            flags = detect_vector(inds, vals, g)
            all_global |= {inds[k] for k in flags}
    elif mode == "paired":
        inds = list(range(len(records)))
        vals = [r["a"] - r["b"] for r in records]
        flags = detect_vector(inds, vals, "paired differences (a - b)")
        all_global |= {inds[k] for k in flags}
    elif mode == "correlation":
        for role, label in (("x", "x"), ("y", "y")):
            inds = list(range(len(records)))
            vals = [r[role] for r in records]
            flags = detect_vector(inds, vals, label)
            all_global |= {inds[k] for k in flags}
    elif mode == "describe":
        inds = list(range(len(records)))
        vals = [r["outcome"] for r in records]
        flags = detect_vector(inds, vals, "outcome")
        all_global |= {inds[k] for k in flags}

    info["flagged_rows"] = [records[i]["_row"] for i in sorted(all_global)]
    info["total_flagged"] = len(all_global)
    info["flagged_values"] = {
        "outcome": [records[i].get("outcome") for i in sorted(all_global)]
    }
    if not all_global:
        return records, None, info
    if policy == "exclude":
        primary = [r for i, r in enumerate(records) if i not in all_global]
        return primary, None, info
    sensitivity_records = [r for i, r in enumerate(records) if i not in all_global]
    return records, sensitivity_records, info


# ---------------------------------------------------------------------------
# shared result builders
# ---------------------------------------------------------------------------
def _normal_entry(values, label, alpha):
    res = sk.dagostino_pearson(values)
    entry = {
        "label": label,
        "n": len(values),
        "test": "D'Agostino-Pearson K2 normality test",
        "alpha": alpha,
        "testable": bool(res.get("applicable")),
    }
    if res.get("applicable"):
        entry.update({
            "statistic": res["statistic"],
            "df": 2,
            "p_value": res["p_value"],
            "skewness": res.get("skewness"),
            "kurtosis_pearson": res.get("kurtosis_pearson"),
            "verdict": "violates_normality" if res["p_value"] < alpha
                       else "consistent_with_normality",
        })
    else:
        entry.update({
            "statistic": None, "df": None, "p_value": None,
            "verdict": "not_testable", "reason": res.get("reason"),
        })
    return entry


def _status_from_normality(entries):
    if not entries:
        return "undetermined"
    verdicts = [e["verdict"] for e in entries]
    if "violates_normality" in verdicts:
        return "violated"
    if all(v == "consistent_with_normality" for v in verdicts):
        return "ok"
    return "undetermined"


def _homogeneity_entry(group_values, group_order, alpha):
    res = sk.levene(group_values, center="median", alpha=alpha)
    entry = {
        "test": "Levene test (median-centered / Brown-Forsythe)",
        "alpha": alpha,
        "applicable": bool(res.get("applicable")),
    }
    if res.get("applicable"):
        entry.update({
            "statistic": res["statistic"], "df1": res.get("df1"), "df2": res.get("df2"),
            "p_value": res["p_value"],
            "verdict": "violates_homogeneity" if res["p_value"] < alpha
                       else "consistent_with_homogeneity",
        })
    else:
        entry.update({"statistic": None, "p_value": None,
                      "verdict": "not_testable", "reason": res.get("reason")})
    variances = [sk.variance(g) for g in group_values]
    if all(v is not None for v in variances):
        nz = [v for v in variances if v > 0]
        if nz:
            entry["variance_ratio_max_min"] = max(nz) / min(nz) if min(nz) > 0 else None
        entry["group_variances"] = dict(zip(group_order, variances))
    return entry


def _effect_entry(name, value, ci, method, direction, band, kind, B, seed, alpha,
                  definition, extra=None):
    out = {
        "name": name,
        "value": value,
        "ci95": ci if ci else [None, None],
        "ci_method": method,
        "direction": direction,
        "band": band,
        "threshold_kind": kind,
        "B": B,
        "seed": seed,
        "alpha": alpha,
        "definition": definition,
    }
    if extra:
        out.update(extra)
    return out


def _boot_or_reason(B):
    if B and B > 0:
        return True, None
    return False, "bootstrap disabled (--bootstrap 0); CI not computed"


def _ci_list_two_group(primary, groups, group_order, effects, overall_descriptives):
    direction = "%s - %s" % (group_order[1], group_order[0])
    entries = []
    for g in group_order:
        st = overall_descriptives[g]
        ci = st.get("ci95_mean")
        if ci:
            entries.append({
                "parameter": "mean(%s)" % g,
                "estimate": st["mean"],
                "ci95": ci,
                "method": "t-based 95% CI of the mean",
                "role": "group_mean",
            })
    md = primary.get("mean_diff")
    md_ci = primary.get("ci95_mean_diff")
    md_method = "t-based 95% CI from the primary test" if md_ci else None
    if md is None:
        for t in effects.get("_tests", []):
            if t.get("mean_diff") is not None:
                md, md_ci = t["mean_diff"], t.get("ci95_mean_diff")
                md_method = "t-based 95% CI from the %s (secondary)" % t["test"]
                break
    if md is not None and md_ci:
        entries.append({
            "parameter": "mean difference (%s)" % direction,
            "estimate": md,
            "ci95": md_ci,
            "method": md_method,
            "role": "primary_effect" if primary.get("test", "").find("Mann") < 0 else "secondary_parametric_check",
        })
    for eff in effects.get("entries", []):
        entries.append({
            "parameter": eff["name"],
            "estimate": eff["value"],
            "ci95": eff["ci95"],
            "method": eff["ci_method"],
            "role": "effect_size",
        })
    return {"confidence_level": 0.95, "intervals": entries, "note": "..."}


def _effect_entries_from_points(points, B, seed, alpha, direction, boot_map):
    entries = []
    for p in points:
        name = p["name"]
        value = p["value"]
        boot = boot_map.get(name)
        ci = boot.get("ci95") if boot else None
        entries.append({
            "name": name,
            "value": value,
            "ci95": ci if ci else [None, None],
            "ci_method": ("percentile bootstrap (B=%d, seed=%s)" % (B, seed)) if boot else None,
            "direction": direction,
            "band": p.get("band"),
            "threshold_kind": p.get("kind"),
            "B": B,
            "seed": seed,
            "alpha": alpha,
            "definition": p.get("definition"),
        })
    return entries


def make_standard_fields(descriptive_stats, assumption_checks, hypothesis_tests,
                         effect_sizes, confidence_intervals, multiple_comparison):
    return {
        "descriptive_stats": descriptive_stats,
        "assumption_checks": assumption_checks,
        "hypothesis_tests": hypothesis_tests,
        "effect_sizes": effect_sizes,
        "confidence_intervals": confidence_intervals,
        "multiple_comparison": multiple_comparison,
    }


def _bootstrap_groups_stat(groups, stat_fn, B, seed, alpha):
    if not B or B <= 0:
        return {"ci95": [None, None], "B": B, "seed": seed, "valid_replicates": 0,
                "method": "bootstrap disabled"}
    rng = random.Random(seed)
    vals = []
    for _ in range(B):
        resampled = [[g[rng.randrange(len(g))] for _ in range(len(g))] for g in groups]
        try:
            v = stat_fn(resampled)
        except Exception:
            v = None
        if v is not None and isinstance(v, (int, float)) and math.isfinite(v):
            vals.append(float(v))
    if not vals:
        return {"ci95": [None, None], "B": B, "seed": seed, "valid_replicates": 0,
                "method": "bootstrap produced no valid replicates"}
    return {
        "ci95": [sk.quantile(vals, alpha / 2.0), sk.quantile(vals, 1.0 - alpha / 2.0)],
        "B": B, "seed": seed, "valid_replicates": len(vals),
        "method": "percentile bootstrap (B=%d, seed=%s)" % (B, seed),
    }


def _bootstrap_cramers_v(row_labels, col_labels, row_cats, col_cats, B, seed, alpha):
    if not B or B <= 0:
        return {"ci95": [None, None], "valid_replicates": 0, "B": B, "seed": seed}
    rng = random.Random(seed)
    n = len(row_labels)
    r_idx = {c: i for i, c in enumerate(row_cats)}
    c_idx = {c: i for i, c in enumerate(col_cats)}
    vals = []
    for _ in range(B):
        table = [[0] * len(col_cats) for _ in row_cats]
        for _ in range(n):
            k = rng.randrange(n)
            table[r_idx[row_labels[k]]][c_idx[col_labels[k]]] += 1
        res = sk.chi_square_independence(table)
        if res.get("applicable") and res.get("cramers_v") is not None:
            vals.append(res["cramers_v"])
    if not vals:
        return {"ci95": [None, None], "valid_replicates": 0, "B": B, "seed": seed}
    return {
        "ci95": [sk.quantile(vals, alpha / 2.0), sk.quantile(vals, 1.0 - alpha / 2.0)],
        "valid_replicates": len(vals), "B": B, "seed": seed,
    }


def _effect_point(name, value, kind, definition):
    return {
        "name": name, "value": value, "kind": kind,
        "definition": definition, "band": sk.effect_band(value, kind),
    }


def _effect_full(name, value, kind, definition, ci, ci_method, direction, B, seed, alpha):
    return {
        "name": name, "value": value, "ci95": ci if ci else [None, None],
        "ci_method": ci_method, "direction": direction,
        "band": sk.effect_band(value, kind), "threshold_kind": kind,
        "B": B, "seed": seed, "alpha": alpha, "definition": definition,
    }


def _ci_entry(parameter, estimate, ci, method, role):
    return {
        "parameter": parameter,
        "estimate": estimate,
        "ci95": ci if ci else [None, None],
        "method": method,
        "role": role,
    }


def _selection_note_two(norm_status, homog_status):
    if norm_status == "violated":
        return ("T03", "At least one group violates normality (D'Agostino-Pearson p < alpha); "
                       "Mann-Whitney U is the pre-specified robust choice. Parametric tests are "
                       "reported as sensitivity only.")
    if norm_status == "undetermined":
        return ("T04", "Normality could not be established (at least one group has n < 8); "
                       "the more conservative Mann-Whitney U is primary. Parametric tests are "
                       "reported as sensitivity only.")
    if homog_status == "violated":
        return ("T02", "Normality is consistent with the data but Levene p < alpha; Welch's "
                       "t-test (unequal variances) is primary, not Student's t.")
    if homog_status == "ok":
        return ("T01", "Normality and variance homogeneity are both consistent with the data; "
                       "Student's t-test is primary; Welch's t-test is reported as robustness.")
    return ("T02", "Normality is consistent but variance homogeneity could not be established "
                   "(Levene not applicable); Welch's t-test is the conservative primary test.")


def _selection_note_multi(norm_status, homog_status):
    if norm_status == "violated":
        return ("T07", "At least one group violates normality; Kruskal-Wallis is primary. "
                       "ANOVA and Welch ANOVA are reported as parametric sensitivity.")
    if norm_status == "undetermined":
        return ("T08", "Normality could not be established for at least one group; "
                       "Kruskal-Wallis is the conservative primary test.")
    if homog_status == "violated":
        return ("T06", "Normality is consistent but Levene p < alpha; Welch ANOVA is primary; "
                       "the equal-variance ANOVA is reported for comparability only.")
    if homog_status == "ok":
        return ("T05", "Normality and variance homogeneity are consistent with the data; "
                       "one-way ANOVA is primary.")
    return ("T06", "Normality is consistent but homogeneity is not established; "
                   "Welch ANOVA is the conservative primary test.")


# ---------------------------------------------------------------------------
# core analysis: two independent groups
# ---------------------------------------------------------------------------
def core_two_group(records, group_order, alpha, seed, B, permutations,
                   outcome_name, group_name, unit):
    g1, g2 = group_order[0], group_order[1]
    vals = {g: [r["outcome"] for r in records if r["group"] == g] for g in group_order}
    a_vals, b_vals = vals[g2], vals[g1]   # direction: second group minus first
    direction = "%s - %s" % (g2, g1)
    all_vals = [r["outcome"] for r in records]

    descriptive_stats = {
        "variables": [
            {
                "name": outcome_name, "role": "outcome", "type": "numeric",
                "unit": unit or "unspecified",
                "overall": sk.describe(all_vals, alpha),
                "by_group": [
                    {"group": g, "n": len(vals[g]), "stats": sk.describe(vals[g], alpha)}
                    for g in group_order
                ],
            },
            {
                "name": group_name, "role": "group", "type": "categorical",
                "counts": count_by_group(records),
            },
        ],
        "n": len(records),
        "note": "SD uses n-1; quantiles use R type 7; skewness/kurtosis are bias-corrected.",
    }

    norm_entries = [_normal_entry(vals[g], g, alpha) for g in group_order]
    norm_status = _status_from_normality(norm_entries)
    homog = _homogeneity_entry([vals[g] for g in group_order], group_order, alpha)
    homog_status = "not_applicable"
    if homog.get("applicable"):
        homog_status = "violated" if homog["p_value"] < alpha else "ok"

    tests = {
        "student": sk.student_t_test(a_vals, b_vals, alpha),
        "welch": sk.welch_t_test(a_vals, b_vals, alpha),
        "mw": sk.mann_whitney(a_vals, b_vals, alpha, seed=seed, permutations=permutations),
    }
    for key, test in tests.items():
        test["direction"] = direction
        test["n_by_group"] = {g: len(vals[g]) for g in group_order}
    rule_id, rule_reason = _selection_note_two(norm_status, homog_status)
    if norm_status in ("violated", "undetermined"):
        primary_key = "mw"
    elif homog_status == "ok":
        primary_key = "student"
    else:
        primary_key = "welch"

    primary = copy.deepcopy(tests[primary_key])
    primary["role"] = "primary"
    primary["selection_rule"] = rule_id
    primary["significant"] = primary.get("p_value") is not None and primary["p_value"] < alpha
    secondary = []
    for key, test in tests.items():
        if key == primary_key:
            continue
        t = copy.deepcopy(test)
        t["role"] = "secondary"
        secondary.append(t)

    # effect sizes
    d_point = sk.cohens_d(a_vals, b_vals)
    g_point = sk.hedges_g(a_vals, b_vals)
    rb_point = tests["mw"].get("rank_biserial")
    n1, n2 = len(a_vals), len(b_vals)
    J = 1.0 - 3.0 / (4.0 * (n1 + n2) - 9.0) if (n1 + n2) > 3 else None
    boot_d = sk.bootstrap_cohens_d_ci(a_vals, b_vals, B, seed, alpha) if B and B > 0 else None
    boot_rb = sk.bootstrap_rank_biserial_ci(a_vals, b_vals, B, seed, alpha) if B and B > 0 else None
    d_ci = boot_d["ci95"] if boot_d else [None, None]
    rb_ci = boot_rb["ci95"] if boot_rb else [None, None]
    g_ci = ([d_ci[0] * J, d_ci[1] * J] if (d_ci[0] is not None and J is not None)
            else [None, None])
    d_method = boot_d["method"] if boot_d else "bootstrap disabled"
    g_method = ("percentile bootstrap of Cohen's d scaled by Hedges' J=%.4f" % J
                if (boot_d and J is not None) else "bootstrap disabled")
    rb_method = ("percentile bootstrap (B=%d, seed=%s)" % (B, seed)) if boot_rb else "bootstrap disabled"

    d_entry = _effect_full(
        "Cohen's d", d_point, "d",
        "(mean(%s) - mean(%s)) / pooled SD; positive = %s larger" % (g2, g1, g2),
        d_ci, d_method, direction, B, seed, alpha)
    g_entry = _effect_full(
        "Hedges' g", g_point, "d",
        "Cohen's d multiplied by small-sample correction J; positive = %s larger" % g2,
        g_ci, g_method, direction, B, seed, alpha)
    rb_entry = _effect_full(
        "rank-biserial correlation", rb_point, "r",
        "2*U1/(n1*n2) - 1 for %s vs %s; positive = %s tends larger" % (g2, g1, g2),
        rb_ci, rb_method, direction, B, seed, alpha)
    if primary_key == "mw":
        primary_eff, secondary_eff = rb_entry, [d_entry, g_entry]
    else:
        primary_eff, secondary_eff = d_entry, [g_entry, rb_entry]
    effect_sizes = {
        "primary": primary_eff,
        "secondary": secondary_eff,
        "note": "Magnitude bands (negligible/small/medium/large) are conventions, not a decision rule; see resources/effect-sizes.json.",
        "definitions_ref": _resource_path("resources/effect-sizes.json"),
    }

    # confidence intervals
    md_test = primary if primary_key in ("student", "welch") else tests["welch"]
    ci_entries = []
    for g in group_order:
        st = descriptive_stats["variables"][0]["by_group"][group_order.index(g)]["stats"]
        ci_entries.append(_ci_entry(
            "mean(%s)" % g, st["mean"], st.get("ci95_mean"),
            "t-based 95%% CI of the mean (df=%d)" % (st["n"] - 1), "group_mean"))
    ci_entries.append(_ci_entry(
        "mean difference (%s)" % direction, md_test.get("mean_diff"),
        md_test.get("ci95_mean_diff"),
        "t-based 95%% CI from %s" % md_test.get("test", "t test"),
        "primary" if primary_key in ("student", "welch") else "secondary_parametric_check"))
    ci_entries.append(_ci_entry(primary_eff["name"], primary_eff["value"],
                                primary_eff["ci95"], primary_eff["ci_method"], "effect_size"))
    for eff in secondary_eff:
        ci_entries.append(_ci_entry(eff["name"], eff["value"], eff["ci95"],
                                    eff["ci_method"], "effect_size"))
    confidence_intervals = {
        "confidence_level": 0.95,
        "intervals": ci_entries,
        "note": "A 95% CI describes uncertainty of the estimated parameter under the model; it is NOT the range containing 95% of individuals.",
    }

    hypothesis_tests = {
        "primary": primary,
        "secondary": secondary,
        "selection": {
            "rule_id": rule_id, "reason": rule_reason,
            "normality_status": norm_status, "homogeneity_status": homog_status,
        },
        "alpha": alpha,
        "significant": primary["significant"],
        "family": "single pre-specified primary test (two groups)",
    }
    multiple_comparison = {
        "applied": False,
        "family_size": 1,
        "reason": "Two groups and one pre-specified primary test; no multiplicity correction is needed. The three tests are alternative candidates chosen by assumptions, not three chances to find significance.",
    }
    assumption_checks = {
        "alpha": alpha,
        "normality": norm_entries,
        "homogeneity": homog,
        "normality_status": norm_status,
        "homogeneity_status": homog_status,
        "normality_test_note": "Pure standard-library implementation uses D'Agostino-Pearson K2 (n>=8). Shapiro-Wilk is preferred where SciPy is available; cross-check if the runtime provides it.",
        "caveats": [
            "Normality tests have low power in small samples and can be over-sensitive in large samples; the decision also uses skewness, kurtosis and study design.",
            "Levene's test is sensitive to non-normality; a non-significant result does not prove equal variances.",
        ],
    }
    summary = {
        "mode": "two_group_independent",
        "groups": group_order,
        "n_by_group": count_by_group(records),
        "outcome": outcome_name,
        "unit": unit,
        "direction": direction,
        "primary_key": primary_key,
        "primary_test": primary["test"],
        "primary_rule": rule_id,
        "p_method": primary.get("p_method"),
        "statistic": primary.get("statistic"),
        "df": primary.get("df"),
        "p_value": primary.get("p_value"),
        "significant": primary["significant"],
        "mean_diff": md_test.get("mean_diff"),
        "ci95_mean_diff": md_test.get("ci95_mean_diff"),
        "effect": {
            "name": primary_eff["name"], "value": primary_eff["value"],
            "ci95": primary_eff["ci95"], "band": primary_eff["band"],
        },
        "normality_status": norm_status,
        "homogeneity_status": homog_status,
        "multiplicity_applied": False,
    }
    out = make_standard_fields(descriptive_stats, assumption_checks, hypothesis_tests,
                               effect_sizes, confidence_intervals, multiple_comparison)
    out["summary"] = summary
    out["_tests"] = tests
    return out


# ---------------------------------------------------------------------------
# core analysis: k independent groups
# ---------------------------------------------------------------------------
def core_multi_group(records, group_order, alpha, seed, B, permutations,
                     outcome_name, group_name, unit):
    vals = {g: [r["outcome"] for r in records if r["group"] == g] for g in group_order}
    groups_list = [vals[g] for g in group_order]
    all_vals = [r["outcome"] for r in records]
    k = len(group_order)

    descriptive_stats = {
        "variables": [
            {
                "name": outcome_name, "role": "outcome", "type": "numeric",
                "unit": unit or "unspecified",
                "overall": sk.describe(all_vals, alpha),
                "by_group": [
                    {"group": g, "n": len(vals[g]), "stats": sk.describe(vals[g], alpha)}
                    for g in group_order
                ],
            },
            {"name": group_name, "role": "group", "type": "categorical",
             "counts": count_by_group(records)},
        ],
        "n": len(records),
        "note": "SD uses n-1; quantiles use R type 7; skewness/kurtosis are bias-corrected.",
    }

    norm_entries = [_normal_entry(vals[g], g, alpha) for g in group_order]
    norm_status = _status_from_normality(norm_entries)
    homog = _homogeneity_entry(groups_list, group_order, alpha)
    homog_status = "not_applicable"
    if homog.get("applicable"):
        homog_status = "violated" if homog["p_value"] < alpha else "ok"

    anova = sk.one_way_anova(groups_list, alpha)
    welch_an = sk.welch_anova(groups_list, alpha)
    kw = sk.kruskal_wallis(groups_list, alpha)
    tests = {"anova": anova, "welch_anova": welch_an, "kruskal_wallis": kw}
    for t in tests.values():
        t["direction"] = "omnibus: any difference among groups"
        t["n_by_group"] = {g: len(vals[g]) for g in group_order}
    rule_id, rule_reason = _selection_note_multi(norm_status, homog_status)
    if norm_status in ("violated", "undetermined"):
        primary_key = "kruskal_wallis"
    elif homog_status == "ok":
        primary_key = "anova"
    else:
        primary_key = "welch_anova"
    primary = copy.deepcopy(tests[primary_key])
    primary["role"] = "primary"
    primary["selection_rule"] = rule_id
    primary["significant"] = primary.get("p_value") is not None and primary["p_value"] < alpha
    secondary = []
    for key, test in tests.items():
        if key == primary_key:
            continue
        t = copy.deepcopy(test)
        t["role"] = "secondary"
        secondary.append(t)

    # effect sizes with bootstrap CIs
    eta_point = anova.get("eta_squared") if anova.get("applicable") else None
    omega_point = anova.get("omega_squared") if anova.get("applicable") else None
    eps_point = kw.get("epsilon_squared") if kw.get("applicable") else None
    boot_eta = _bootstrap_groups_stat(
        groups_list,
        lambda gs: sk.one_way_anova(gs).get("eta_squared"),
        B, seed, alpha) if B and B > 0 and eta_point is not None else None
    boot_omega = _bootstrap_groups_stat(
        groups_list,
        lambda gs: sk.one_way_anova(gs).get("omega_squared"),
        B, seed + 1, alpha) if B and B > 0 and omega_point is not None else None
    boot_eps = _bootstrap_groups_stat(
        groups_list,
        lambda gs: sk.kruskal_wallis(gs).get("epsilon_squared"),
        B, seed + 2, alpha) if B and B > 0 and eps_point is not None else None
    eta_entry = _effect_full(
        "eta squared", eta_point, "eta2",
        "SS_between / SS_total for one-way ANOVA (equal-variance decomposition)",
        boot_eta["ci95"] if boot_eta else [None, None],
        boot_eta["method"] if boot_eta else "bootstrap disabled", "omnibus", B, seed, alpha) \
        if eta_point is not None else None
    omega_entry = _effect_full(
        "omega squared", omega_point, "eta2",
        "(SS_between - (k-1)*MS_within) / (SS_total + MS_within); less biased than eta squared",
        boot_omega["ci95"] if boot_omega else [None, None],
        boot_omega["method"] if boot_omega else "bootstrap disabled", "omnibus", B, seed + 1, alpha) \
        if omega_point is not None else None
    eps_entry = _effect_full(
        "epsilon squared", eps_point, "eta2",
        "(H - k + 1) / (N - k) for Kruskal-Wallis; robust rank-based effect size",
        boot_eps["ci95"] if boot_eps else [None, None],
        boot_eps["method"] if boot_eps else "bootstrap disabled", "omnibus", B, seed + 2, alpha) \
        if eps_point is not None else None
    all_effects = [e for e in (eta_entry, omega_entry, eps_entry) if e is not None]
    if primary_key == "kruskal_wallis" and eps_entry is not None:
        primary_eff = eps_entry
    elif eta_entry is not None:
        primary_eff = eta_entry
    elif all_effects:
        primary_eff = all_effects[0]
    else:
        primary_eff = None
    secondary_eff = [e for e in all_effects if e is not primary_eff]
    effect_sizes = {
        "primary": primary_eff,
        "secondary": secondary_eff,
        "note": "eta squared / omega squared come from the equal-variance SS decomposition. When Welch ANOVA is primary they are descriptive companions; use epsilon squared when Kruskal-Wallis is primary.",
        "definitions_ref": _resource_path("resources/effect-sizes.json"),
    }

    # pairwise post-hoc: parametric families use Welch pairwise t, nonparametric use MW
    pair_specs = []
    for i in range(k):
        for j in range(i + 1, k):
            pair_specs.append((i, j))
    raw_pairs = []
    pair_test_name = "Mann-Whitney U test" if primary_key == "kruskal_wallis" else "Welch two-sample t-test"
    for idx, (i, j) in enumerate(pair_specs):
        g_i, g_j = group_order[i], group_order[j]
        dir_ij = "%s - %s" % (g_j, g_i)
        a_pair, b_pair = vals[g_j], vals[g_i]
        if primary_key == "kruskal_wallis":
            pt = sk.mann_whitney(a_pair, b_pair, alpha, seed=seed + 100 + idx,
                                 permutations=permutations)
            p_raw = pt["p_value"]
            stat = pt.get("statistic")
            entry = {
                "comparison": dir_ij, "group_a": g_j, "group_b": g_i,
                "test": "Mann-Whitney U test",
                "statistic": stat, "p_raw": p_raw,
                "mean_diff": (sum(a_pair) / len(a_pair)) - (sum(b_pair) / len(b_pair)),
                "ci95_mean_diff": None,
                "p_method": pt.get("p_method"),
                "effect": {"name": "rank-biserial correlation",
                           "value": pt.get("rank_biserial"), "direction": dir_ij},
            }
        else:
            pt = sk.welch_t_test(a_pair, b_pair, alpha)
            p_raw = pt["p_value"]
            gpoint = sk.hedges_g(a_pair, b_pair)
            entry = {
                "comparison": dir_ij, "group_a": g_j, "group_b": g_i,
                "test": "Welch two-sample t-test",
                "statistic": pt.get("statistic"), "df": pt.get("df"), "p_raw": p_raw,
                "mean_diff": pt.get("mean_diff"),
                "ci95_mean_diff": pt.get("ci95_mean_diff"),
                "effect": {"name": "Hedges' g", "value": gpoint, "direction": dir_ij},
            }
        raw_pairs.append((entry, p_raw))

    p_list = [p for _, p in raw_pairs]
    holm = sk.p_adjust(p_list, "holm")
    bonf = sk.p_adjust(p_list, "bonferroni")
    fdr = sk.p_adjust(p_list, "fdr_bh")
    for (entry, _), ph, pb, pf in zip(raw_pairs, holm, bonf, fdr):
        entry["p_holm"] = ph
        entry["p_bonferroni"] = pb
        entry["p_fdr_bh"] = pf
        entry["significant_holm"] = bool(ph is not None and ph < alpha)
    significant_pairs = [e["comparison"] for e in (x[0] for x in raw_pairs)
                         if e["significant_holm"]]
    multiple_comparison = {
        "applied": True,
        "family": "all pairwise comparisons among %d groups" % k,
        "family_size": len(raw_pairs),
        "method_primary": "holm",
        "methods_reported": ["holm", "bonferroni", "fdr_bh"],
        "pairwise_test": pair_test_name,
        "alpha": alpha,
        "tests": [entry for entry, _ in raw_pairs],
        "significant_pairs_holm": significant_pairs,
        "note": "Holm is the primary adjustment; Bonferroni and Benjamini-Hochberg FDR are shown for transparency. FDR controls the expected proportion of false discoveries, not the family-wise error rate.",
    }

    ci_entries = []
    for g in group_order:
        st = sk.describe(vals[g], alpha)
        ci_entries.append(_ci_entry(
            "mean(%s)" % g, st["mean"], st.get("ci95_mean"),
            "t-based 95%% CI of the mean (df=%d)" % (st["n"] - 1), "group_mean"))
    if primary_eff is not None:
        ci_entries.append(_ci_entry(primary_eff["name"], primary_eff["value"],
                                    primary_eff["ci95"], primary_eff["ci_method"], "effect_size"))
    for eff in secondary_eff:
        ci_entries.append(_ci_entry(eff["name"], eff["value"], eff["ci95"],
                                    eff["ci_method"], "effect_size"))
    for entry, _ in raw_pairs:
        if entry.get("ci95_mean_diff"):
            ci_entries.append(_ci_entry(
                "mean difference (%s)" % entry["comparison"], entry["mean_diff"],
                entry["ci95_mean_diff"], "Welch t-based 95% CI (pairwise; unadjusted)",
                "pairwise_secondary"))
    confidence_intervals = {
        "confidence_level": 0.95,
        "intervals": ci_entries,
        "note": "Pairwise mean-difference CIs are unadjusted; the Holm-adjusted p-values are in multiple_comparison. A 95% CI is not an individual-segment range.",
    }

    hypothesis_tests = {
        "primary": primary,
        "secondary": secondary,
        "selection": {
            "rule_id": rule_id, "reason": rule_reason,
            "normality_status": norm_status, "homogeneity_status": homog_status,
        },
        "alpha": alpha,
        "significant": primary["significant"],
        "family": "omnibus test first; pairwise tests only after a significant omnibus result should be interpreted (see multiple_comparison)",
        "post_hoc_family_size": len(raw_pairs),
    }
    assumption_checks = {
        "alpha": alpha,
        "normality": norm_entries,
        "homogeneity": homog,
        "normality_status": norm_status,
        "homogeneity_status": homog_status,
        "normality_test_note": "Pure standard-library implementation uses D'Agostino-Pearson K2 (n>=8). Shapiro-Wilk is preferred where SciPy is available; cross-check if the runtime provides it.",
        "caveats": [
            "Normality tests have low power in small samples and can be over-sensitive in large samples.",
            "Levene's test is sensitive to non-normality.",
            "Post-hoc tests are not Tukey HSD; pairwise Welch t / Mann-Whitney with Holm correction is used.",
        ],
    }
    summary = {
        "mode": "multi_group_independent",
        "groups": group_order,
        "n_by_group": count_by_group(records),
        "outcome": outcome_name,
        "unit": unit,
        "direction": "omnibus (any group difference)",
        "primary_key": primary_key,
        "primary_test": primary["test"],
        "primary_rule": rule_id,
        "statistic": primary.get("statistic"),
        "df": primary.get("df") if "df" in primary else None,
        "df1": primary.get("df1"),
        "df2": primary.get("df2"),
        "p_value": primary.get("p_value"),
        "significant": primary["significant"],
        "effect": ({"name": primary_eff["name"], "value": primary_eff["value"],
                    "ci95": primary_eff["ci95"], "band": primary_eff["band"]}
                   if primary_eff else None),
        "normality_status": norm_status,
        "homogeneity_status": homog_status,
        "multiplicity_applied": True,
        "significant_pairs_holm": significant_pairs,
        "pairwise_test": pair_test_name,
        "k": k,
    }
    out = make_standard_fields(descriptive_stats, assumption_checks, hypothesis_tests,
                               effect_sizes, confidence_intervals, multiple_comparison)
    out["summary"] = summary
    out["_tests"] = tests
    return out


# ---------------------------------------------------------------------------
# core analysis: paired design
# ---------------------------------------------------------------------------
def core_paired(records, alpha, seed, B, name_a, name_b, unit_a, unit_b):
    a_vals = [r["a"] for r in records]
    b_vals = [r["b"] for r in records]
    diffs = [x - y for x, y in zip(a_vals, b_vals)]
    n = len(a_vals)
    direction = "%s - %s" % (name_a, name_b)
    descriptive_stats = {
        "variables": [
            {"name": name_a, "role": "condition_a", "type": "numeric",
             "unit": unit_a or "unspecified", "overall": sk.describe(a_vals, alpha)},
            {"name": name_b, "role": "condition_b", "type": "numeric",
             "unit": unit_b or "unspecified", "overall": sk.describe(b_vals, alpha)},
            {"name": "difference (%s)" % direction, "role": "paired_difference",
             "type": "numeric", "unit": unit_a or "unspecified",
             "overall": sk.describe(diffs, alpha)},
        ],
        "n_pairs": n,
        "note": "Each variable is summarized over complete pairs. Paired design: rows are matched observations.",
    }
    norm_entries = [_normal_entry(diffs, "paired differences (%s)" % direction, alpha)]
    norm_status = _status_from_normality(norm_entries)
    homog = {"applicable": False, "verdict": "not_applicable",
             "reason": "Paired design: variance homogeneity between two conditions is not an assumption of the paired t-test; the assumption is on the differences."}
    pt = sk.paired_t_test(a_vals, b_vals, alpha)
    wx = sk.wilcoxon_signed_rank(a_vals, b_vals, alpha)
    tests = {"paired_t": pt, "wilcoxon": wx}
    for t in tests.values():
        t["direction"] = direction
        t["n_pairs"] = n
    if norm_status == "ok":
        primary_key = "paired_t"
        rule_id = "P01"
        rule_reason = "Differences are consistent with normality (D'Agostino-Pearson p >= alpha); paired t-test is primary."
    else:
        primary_key = "wilcoxon"
        rule_id = "P02" if norm_status == "violated" else "P03"
        rule_reason = ("Differences violate normality; Wilcoxon signed-rank is primary." if norm_status == "violated"
                       else "Normality of differences could not be established (n < 8); Wilcoxon signed-rank is the conservative primary test.")
    primary = copy.deepcopy(tests[primary_key])
    primary["role"] = "primary"
    primary["selection_rule"] = rule_id
    primary["significant"] = primary.get("p_value") is not None and primary["p_value"] < alpha
    secondary = [copy.deepcopy(tests[k]) for k in tests if k != primary_key]
    for t in secondary:
        t["role"] = "secondary"

    d_point = pt.get("cohens_dz")
    rb_point = wx.get("rank_biserial")
    boot_dz = sk.bootstrap_paired_dz_ci(a_vals, b_vals, B, seed, alpha) if B and B > 0 else None
    boot_rb = sk.bootstrap_paired_rank_biserial_ci(a_vals, b_vals, B, seed + 1, alpha) if B and B > 0 else None
    dz_entry = _effect_full(
        "Cohen's d_z", d_point, "d",
        "mean(paired difference) / SD(paired difference); positive = %s larger" % name_a,
        boot_dz["ci95"] if boot_dz else [None, None],
        boot_dz["method"] if boot_dz else "bootstrap disabled", direction, B, seed, alpha)
    rb_entry = _effect_full(
        "rank-biserial correlation (paired)", rb_point, "r",
        "(W+ - W-) / (W+ + W-) for Wilcoxon signed-rank; positive = %s larger" % name_a,
        boot_rb["ci95"] if boot_rb else [None, None],
        boot_rb["method"] if boot_rb else "bootstrap disabled", direction, B, seed + 1, alpha)
    if primary_key == "paired_t":
        primary_eff, secondary_eff = dz_entry, [rb_entry]
    else:
        primary_eff, secondary_eff = rb_entry, [dz_entry]
    effect_sizes = {
        "primary": primary_eff,
        "secondary": secondary_eff,
        "note": "Magnitude bands are conventions; see resources/effect-sizes.json.",
        "definitions_ref": _resource_path("resources/effect-sizes.json"),
    }
    ci_entries = [
        _ci_entry("mean(%s)" % name_a, sk.mean(a_vals), sk.mean_ci(a_vals, alpha),
                  "t-based 95% CI of the mean", "group_mean"),
        _ci_entry("mean(%s)" % name_b, sk.mean(b_vals), sk.mean_ci(b_vals, alpha),
                  "t-based 95% CI of the mean", "group_mean"),
        _ci_entry("mean paired difference (%s)" % direction, pt.get("mean_diff"),
                  pt.get("ci95_mean_diff"), "paired t-based 95% CI",
                  "primary" if primary_key == "paired_t" else "secondary_parametric_check"),
        _ci_entry(primary_eff["name"], primary_eff["value"], primary_eff["ci95"],
                  primary_eff["ci_method"], "effect_size"),
    ]
    for eff in secondary_eff:
        ci_entries.append(_ci_entry(eff["name"], eff["value"], eff["ci95"],
                                    eff["ci_method"], "effect_size"))
    confidence_intervals = {
        "confidence_level": 0.95,
        "intervals": ci_entries,
        "note": "Paired analysis: the unit of analysis is the pair, not the 2*n individual measurements. The CI of the mean difference is not an individual range.",
    }
    hypothesis_tests = {
        "primary": primary,
        "secondary": secondary,
        "selection": {"rule_id": rule_id, "reason": rule_reason,
                      "normality_status": norm_status,
                      "homogeneity_status": "not_applicable (paired design)"},
        "alpha": alpha,
        "significant": primary["significant"],
        "family": "single paired test",
    }
    multiple_comparison = {
        "applied": False, "family_size": 1,
        "reason": "Single paired comparison; no multiplicity correction is needed.",
    }
    assumption_checks = {
        "alpha": alpha,
        "normality": norm_entries,
        "homogeneity": homog,
        "normality_status": norm_status,
        "homogeneity_status": "not_applicable",
        "normality_test_note": "Normality is assessed on the paired differences (the relevant assumption for the paired t-test).",
        "caveats": [
            "Paired tests require complete pairs; rows with a missing member were excluded listwise and counted.",
            "Wilcoxon signed-rank assumes roughly symmetric differences; it is not a test of equality of means.",
        ],
    }
    summary = {
        "mode": "paired",
        "n_pairs": n,
        "direction": direction,
        "primary_key": primary_key,
        "primary_test": primary["test"],
        "primary_rule": rule_id,
        "statistic": primary.get("statistic"),
        "df": primary.get("df"),
        "p_value": primary.get("p_value"),
        "significant": primary["significant"],
        "mean_diff": pt.get("mean_diff"),
        "ci95_mean_diff": pt.get("ci95_mean_diff"),
        "effect": {"name": primary_eff["name"], "value": primary_eff["value"],
                   "ci95": primary_eff["ci95"], "band": primary_eff["band"]},
        "normality_status": norm_status,
        "multiplicity_applied": False,
    }
    out = make_standard_fields(descriptive_stats, assumption_checks, hypothesis_tests,
                               effect_sizes, confidence_intervals, multiple_comparison)
    out["summary"] = summary
    out["_tests"] = tests
    return out


# ---------------------------------------------------------------------------
# core analysis: correlation
# ---------------------------------------------------------------------------
def core_correlation(records, alpha, seed, B, x_name, y_name, unit_x, unit_y):
    xs = [r["x"] for r in records]
    ys = [r["y"] for r in records]
    n = len(xs)
    descriptive_stats = {
        "variables": [
            {"name": x_name, "role": "x", "type": "numeric",
             "unit": unit_x or "unspecified", "overall": sk.describe(xs, alpha)},
            {"name": y_name, "role": "y", "type": "numeric",
             "unit": unit_y or "unspecified", "overall": sk.describe(ys, alpha)},
        ],
        "n": n,
        "note": "Association analysis: report the pair count n; rows with missing x or y were excluded listwise.",
    }
    norm_entries = [_normal_entry(xs, x_name, alpha), _normal_entry(ys, y_name, alpha)]
    norm_status = _status_from_normality(norm_entries)
    pear = sk.pearson_r(xs, ys, alpha)
    spear = sk.spearman_rho(xs, ys, alpha)
    tests = {"pearson": pear, "spearman": spear}
    for t in tests.values():
        t["direction"] = "association (two-sided)"
        t["n"] = n
    if norm_status == "ok":
        primary_key = "pearson"
        rule_id = "C01"
        rule_reason = "Both variables are consistent with marginal normality (D'Agostino-Pearson p >= alpha); Pearson r is primary; bivariate linearity is still an untested assumption."
    else:
        primary_key = "spearman"
        rule_id = "C02" if norm_status == "violated" else "C03"
        rule_reason = ("At least one variable violates marginal normality; Spearman rho is primary." if norm_status == "violated"
                       else "Marginal normality could not be established; Spearman rho is the conservative primary test.")
    primary = copy.deepcopy(tests[primary_key])
    primary["role"] = "primary"
    primary["selection_rule"] = rule_id
    primary["significant"] = primary.get("p_value") is not None and primary["p_value"] < alpha
    secondary = [copy.deepcopy(tests[k]) for k in tests if k != primary_key]
    for t in secondary:
        t["role"] = "secondary"
    r_val = pear.get("r") if primary_key == "pearson" else spear.get("rho")
    r_ci = pear.get("ci95_r") if primary_key == "pearson" else spear.get("ci95_rho")
    r_name = "Pearson r" if primary_key == "pearson" else "Spearman rho"
    r_entry = _effect_full(
        r_name, r_val, "r",
        "Pearson product-moment correlation (range -1 to 1)" if primary_key == "pearson"
        else "Spearman rank correlation (range -1 to 1); p uses t approximation",
        r_ci, "Fisher z 95% CI (approximate for Spearman)" if r_ci else "CI not available (n <= 3)",
        "association", B, seed, alpha)
    effect_sizes = {"primary": r_entry, "secondary": [],
                    "note": "Correlation magnitude bands are conventions; association is not causation.",
                    "definitions_ref": _resource_path("resources/effect-sizes.json")}
    ci_entries = [
        _ci_entry("mean(%s)" % x_name, sk.mean(xs), sk.mean_ci(xs, alpha),
                  "t-based 95% CI of the mean", "variable_mean"),
        _ci_entry("mean(%s)" % y_name, sk.mean(ys), sk.mean_ci(ys, alpha),
                  "t-based 95% CI of the mean", "variable_mean"),
        _ci_entry(r_name, r_val, r_ci, r_entry["ci_method"], "effect_size"),
    ]
    confidence_intervals = {
        "confidence_level": 0.95, "intervals": ci_entries,
        "note": "A correlation CI describes uncertainty of the association parameter; it is not a prediction interval for individuals.",
    }
    hypothesis_tests = {
        "primary": primary, "secondary": secondary,
        "selection": {"rule_id": rule_id, "reason": rule_reason,
                      "normality_status": norm_status,
                      "homogeneity_status": "not_applicable (correlation)"},
        "alpha": alpha, "significant": primary["significant"],
        "family": "single correlation",
    }
    multiple_comparison = {
        "applied": False, "family_size": 1,
        "reason": "Single pre-specified correlation; no multiplicity correction is needed.",
    }
    assumption_checks = {
        "alpha": alpha, "normality": norm_entries,
        "homogeneity": {"applicable": False, "verdict": "not_applicable",
                        "reason": "Variance homogeneity across groups is not a correlation assumption."},
        "normality_status": norm_status,
        "homogeneity_status": "not_applicable",
        "normality_test_note": "D'Agostino-Pearson K2 on each marginal. Bivariate normality and linearity are not formally tested; a scatterplot must be inspected (see figure_plan).",
        "caveats": [
            "Marginal normality does not establish bivariate normality or linearity.",
            "Correlation is not causation; confounding and range restriction are not addressed by r or rho.",
        ],
    }
    summary = {
        "mode": "correlation",
        "x": x_name, "y": y_name, "n": n,
        "direction": "association (sign of coefficient)",
        "primary_key": primary_key,
        "primary_test": primary["test"],
        "primary_rule": rule_id,
        "statistic": primary.get("statistic"),
        "df": primary.get("df"),
        "p_value": primary.get("p_value"),
        "significant": primary["significant"],
        "effect": {"name": r_entry["name"], "value": r_entry["value"],
                   "ci95": r_entry["ci95"], "band": r_entry["band"]},
        "normality_status": norm_status,
        "multiplicity_applied": False,
    }
    out = make_standard_fields(descriptive_stats, assumption_checks, hypothesis_tests,
                               effect_sizes, confidence_intervals, multiple_comparison)
    out["summary"] = summary
    out["_tests"] = tests
    return out


# ---------------------------------------------------------------------------
# core analysis: categorical association
# ---------------------------------------------------------------------------
def core_categorical(records, alpha, seed, B, a_name, b_name):
    row_labels = [r["cat_a"] for r in records]
    col_labels = [r["cat_b"] for r in records]
    row_cats = []
    col_cats = []
    for v in row_labels:
        if v not in row_cats:
            row_cats.append(v)
    for v in col_labels:
        if v not in col_cats:
            col_cats.append(v)
    table = [[0] * len(col_cats) for _ in row_cats]
    for a, b in zip(row_labels, col_labels):
        table[row_cats.index(a)][col_cats.index(b)] += 1
    chi = sk.chi_square_independence(table, alpha)
    if not chi.get("applicable"):
        raise DataProblem("chi-square not applicable: %s" % chi.get("reason"))
    fisher = sk.fisher_exact_2x2(table) if len(row_cats) == 2 and len(col_cats) == 2 else None
    tests = {"chi_square": chi}
    if fisher and fisher.get("applicable"):
        tests["fisher_exact"] = fisher
    primary_key = "chi_square"
    rule_id = "K01"
    rule_reason = "Chi-square test of independence; Cramer's V as association strength."
    if fisher and fisher.get("applicable") and chi.get("cells_expected_lt_5", 0) > 0:
        primary_key = "fisher_exact"
        rule_id = "K02"
        rule_reason = "2x2 table with expected counts < 5; Fisher exact test is primary, chi-square is reported for transparency."
    primary = copy.deepcopy(tests[primary_key])
    primary["role"] = "primary"
    primary["selection_rule"] = rule_id
    primary["significant"] = primary.get("p_value") is not None and primary["p_value"] < alpha
    secondary = [copy.deepcopy(tests[k]) for k in tests if k != primary_key]
    for t in secondary:
        t["role"] = "secondary"
    v_point = chi.get("cramers_v")
    boot_v = _bootstrap_cramers_v(row_labels, col_labels, row_cats, col_cats, B, seed, alpha) \
        if B and B > 0 else None
    v_entry = _effect_full(
        "Cramer's V", v_point, "v",
        "sqrt(chi-square / (N * (min(rows, cols) - 1))) for the contingency table",
        boot_v["ci95"] if boot_v else [None, None],
        ("percentile bootstrap (B=%d, seed=%s)" % (B, seed)) if boot_v else "bootstrap disabled",
        "association", B, seed, alpha)
    effect_sizes = {
        "primary": v_entry, "secondary": [],
        "note": "Cramer's V is a descriptive association strength for the table; its magnitude bands are conventions.",
        "definitions_ref": _resource_path("resources/effect-sizes.json"),
    }
    # 2x2 odds ratio (Haldane-Anscombe correction if any zero cell)
    if fisher and fisher.get("applicable"):
        a, b = table[0]
        c, d = table[1]
        corrected = any(v == 0 for v in (a, b, c, d))
        aa, bb, cc, dd = (a + 0.5, b + 0.5, c + 0.5, d + 0.5) if corrected else (a, b, c, d)
        odds = (aa * dd) / (bb * cc) if bb * cc > 0 else None
        if odds is not None and odds > 0 and all(v > 0 for v in (aa, bb, cc, dd)):
            se = math.sqrt(1.0 / aa + 1.0 / bb + 1.0 / cc + 1.0 / dd)
            zc = sk.norm_ppf(1.0 - alpha / 2.0)
            ci = [math.exp(math.log(odds) - zc * se), math.exp(math.log(odds) + zc * se)]
        else:
            ci = None
        or_entry = _effect_full(
            "odds ratio (2x2)", odds, "v",
            "a*d/(b*c) from the 2x2 table; Haldane-Anscombe +0.5 correction applied if any cell is zero" +
            (" (applied)" if corrected else ""),
            ci, "Woolf log-OR 95% CI", "association", B, seed, alpha)
        or_entry.pop("band", None)
        or_entry["band"] = None
        effect_sizes["secondary"].append(or_entry)
        if ci:
            # add to intervals after construction below
            pass

    ci_entries = [_ci_entry(v_entry["name"], v_entry["value"], v_entry["ci95"],
                            v_entry["ci_method"], "effect_size")]
    for eff in effect_sizes["secondary"]:
        ci_entries.append(_ci_entry(eff["name"], eff["value"], eff["ci95"],
                                    eff["ci_method"], "effect_size"))
    confidence_intervals = {
        "confidence_level": 0.95, "intervals": ci_entries,
        "note": "Bootstrap CI for Cramer's V resamples observation pairs. The odds-ratio CI is Woolf log-scale.",
    }
    hypothesis_tests = {
        "primary": primary, "secondary": secondary,
        "selection": {"rule_id": rule_id, "reason": rule_reason,
                      "normality_status": "not_applicable",
                      "homogeneity_status": "not_applicable"},
        "alpha": alpha, "significant": primary["significant"],
        "family": "single test of independence",
        "expected_count_warning": bool(chi.get("expected_lt_5_warning")),
    }
    multiple_comparison = {
        "applied": False, "family_size": 1,
        "reason": "Single contingency table; no multiplicity correction is needed.",
    }
    assumption_checks = {
        "alpha": alpha,
        "normality": [],
        "homogeneity": {"applicable": False, "verdict": "not_applicable",
                        "reason": "Not applicable to contingency tables."},
        "normality_status": "not_applicable",
        "homogeneity_status": "not_applicable",
        "normality_test_note": "Not applicable; see chi-square assumptions.",
        "categorical_assumptions": {
            "independence_of_observations": "assumed; verify design",
            "expected_counts": {
                "min_expected": chi.get("min_expected"),
                "cells_expected_lt_5": chi.get("cells_expected_lt_5"),
                "warning": bool(chi.get("expected_lt_5_warning")),
            },
        },
        "caveats": [
            "Chi-square requires independent observations; paired/repeated categorical data need McNemar or a paired design test.",
            "Expected counts below 5 reduce chi-square accuracy; a 2x2 table with small expected counts uses Fisher exact instead.",
        ],
    }
    summary = {
        "mode": "categorical_association",
        "row_variable": a_name, "column_variable": b_name,
        "n": len(records), "table": table, "row_categories": row_cats, "col_categories": col_cats,
        "direction": "association (no ordering)",
        "primary_key": primary_key,
        "primary_test": primary.get("test"),
        "primary_rule": rule_id,
        "statistic": primary.get("statistic"),
        "df": primary.get("df"),
        "p_value": primary.get("p_value"),
        "significant": primary["significant"],
        "effect": {"name": v_entry["name"], "value": v_entry["value"],
                   "ci95": v_entry["ci95"], "band": v_entry["band"]},
        "normality_status": "not_applicable",
        "multiplicity_applied": False,
        "expected_lt_5_warning": bool(chi.get("expected_lt_5_warning")),
    }
    out = make_standard_fields(descriptive_stats_categorical(row_labels, col_labels, row_cats, col_cats, table, alpha, a_name, b_name),
                               assumption_checks, hypothesis_tests, effect_sizes,
                               confidence_intervals, multiple_comparison)
    out["summary"] = summary
    out["_tests"] = tests
    return out


def descriptive_stats_categorical(row_labels, col_labels, row_cats, col_cats, table, alpha,
                                  row_name="row_category", col_name="column_category"):
    n = len(row_labels)
    def counts(labels, cats):
        total = len(labels)
        out = {}
        for c in cats:
            k = sum(1 for v in labels if v == c)
            out[c] = {"n": k, "percent": (100.0 * k / total) if total else None}
        return out

    return {
        "variables": [
            {"name": row_name, "role": "categorical", "type": "categorical",
             "counts": counts(row_labels, row_cats)},
            {"name": col_name, "role": "categorical", "type": "categorical",
             "counts": counts(col_labels, col_cats)},
        ],
        "contingency_table": {
            "rows": row_cats, "columns": col_cats, "counts": table,
        },
        "n": n,
        "note": "Counts and row percentages. Percentages are descriptive; no causal claim follows from a contingency table.",
    }


# ---------------------------------------------------------------------------
# core analysis: describe only
# ---------------------------------------------------------------------------
def core_describe(records, alpha, seed, B, outcome_name, unit):
    vals = [r["outcome"] for r in records]
    descriptive_stats = {
        "variables": [
            {"name": outcome_name, "role": "outcome", "type": "numeric",
             "unit": unit or "unspecified", "overall": sk.describe(vals, alpha)},
        ],
        "n": len(records),
        "note": "Descriptive-only mode. No hypothesis test is run; no p-value is reported.",
    }
    norm_entries = [_normal_entry(vals, outcome_name, alpha)]
    norm_status = _status_from_normality(norm_entries)
    assumption_checks = {
        "alpha": alpha, "normality": norm_entries,
        "homogeneity": {"applicable": False, "verdict": "not_applicable",
                        "reason": "No group comparison was requested."},
        "normality_status": norm_status, "homogeneity_status": "not_applicable",
        "normality_test_note": "D'Agostino-Pearson K2 (n>=8); reported for context, not used to select a test in describe-only mode.",
        "caveats": ["Distribution shape is reported for interpretation; no inferential test was run."],
    }
    hypothesis_tests = {
        "primary": {"test": "not_applicable", "applicable": False,
                    "reason": "Describe-only mode: no group comparison or association was requested."},
        "secondary": [], "alpha": alpha, "significant": None,
        "selection": {"rule_id": "D01", "reason": "No hypothesis requested; summary statistics only."},
    }
    effect_sizes = {"primary": None, "secondary": [],
                    "note": "No effect size without a comparison."}
    mean_ci = sk.mean_ci(vals, alpha)
    confidence_intervals = {
        "confidence_level": 0.95,
        "intervals": [_ci_entry("mean(%s)" % outcome_name, sk.mean(vals), mean_ci,
                                "t-based 95% CI of the mean", "primary_estimate")],
        "note": "This CI describes the uncertainty of the mean, not the spread of individuals. Median/quantiles are descriptive.",
    }
    multiple_comparison = {"applied": False, "family_size": 0,
                           "reason": "No hypothesis tests in describe-only mode."}
    summary = {
        "mode": "describe",
        "n": len(records), "outcome": outcome_name, "unit": unit,
        "direction": None, "primary_key": None,
        "primary_test": "not_applicable", "primary_rule": "D01",
        "statistic": None, "df": None, "p_value": None, "significant": None,
        "effect": None,
        "normality_status": norm_status,
        "multiplicity_applied": False,
        "descriptive": sk.describe(vals, alpha),
    }
    out = make_standard_fields(descriptive_stats, assumption_checks, hypothesis_tests,
                               effect_sizes, confidence_intervals, multiple_comparison)
    out["summary"] = summary
    return out


# ---------------------------------------------------------------------------
# interpretation: bind p, effect, CI, n and caveats
# ---------------------------------------------------------------------------
def fmt_ci(ci):
    if not ci or ci[0] is None or ci[1] is None:
        return "NA"
    return "[%s, %s]" % (fmt_num(ci[0]), fmt_num(ci[1]))


def _band_cn(band):
    return {"negligible": "可忽略", "small": "小", "medium": "中等", "large": "大"}.get(band, str(band))


def _effect_sentence(eff):
    if not eff or eff.get("value") is None:
        return "效应量不可计算"
    return "%s=%s（95%% CI %s；按约定阈值为%s）" % (
        eff["name"], fmt_num(eff["value"]), fmt_ci(eff.get("ci95")), _band_cn(eff.get("band")))


def _sensitivity_caveat(sensitivity):
    if not sensitivity or not sensitivity.get("performed"):
        return None
    s = sensitivity.get("summary", {}) or sensitivity
    txt = ("异常值敏感性分析：排除被标记的 %d 行后 n=%s，%s p=%s，%s。"
           % (len(sensitivity.get("excluded_rows", [])), sensitivity.get("n"),
              s.get("primary_test", "主检验"), fmt_p(s.get("p_value")),
              "仍达到显著" if s.get("significant") else "不再达到显著"))
    if sensitivity.get("changed_significance"):
        txt += " 结论对离群点敏感，必须在报告中说明，不能只报告其中一种结果。"
    else:
        txt += " 显著性结论未因排除离群点而改变，但效应量估计仍可能变化。"
    return txt


def _data_caveats(cleaning):
    out = []
    n = cleaning.get("n_accounting", {})
    steps = n.get("steps", [])
    if steps:
        out.append("n 对账：" + "；".join(
            "%s → n=%s（移除 %s）" % (st.get("step"), st.get("n"), st.get("removed"))
            for st in steps))
    missing = cleaning.get("missing", {})
    counts = missing.get("counts_by_column_after_dedup") or missing.get("counts_by_column_raw") or {}
    nonzero = {k: v for k, v in counts.items() if v}
    if nonzero:
        top = sorted(nonzero.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
        out.append("缺失值（去重后、必需字段处理前）：" +
                   "，".join("%s=%d" % (k, v) for k, v in top) +
                   " 个缺失单元；必需字段缺失或无效的 %s 行被整行排除（listwise），已计入 n 对账。"
                   % missing.get("rows_excluded_listwise", 0))
    inv = {k: v for k, v in (missing.get("invalid_numeric_by_column") or {}).items() if v}
    if inv:
        out.append("数值解析失败（未静默转为 0）：" +
                   "，".join("%s=%d" % (k, v) for k, v in inv.items()))
    dd = cleaning.get("duplicates", {})
    if dd.get("note"):
        out.append(dd["note"] + "（去重策略为 %s，移除 %d 条）。" % (dd.get("policy"), dd.get("rows_removed", 0)))
    elif dd.get("exact_duplicate_rows"):
        out.append("完全重复行 %d 条；去重策略为 %s，实际移除 %d 条（保留首次出现）。"
                   % (len(dd["exact_duplicate_rows"]), dd.get("policy"), dd.get("rows_removed", 0)))
    elif dd.get("policy") == "none":
        out.append("去重策略为 none：未删除重复行，但重复检测仍记录在 cleaning_summary 中。")
    outl = cleaning.get("outliers", {})
    if outl.get("total_flagged"):
        out.append("异常值：按组内 IQR/修正 z 标记 %d 行（%s）；策略为 %s。"
                   % (outl["total_flagged"], ", ".join(map(str, outl.get("flagged_rows", []))),
                      outl.get("policy")))
    else:
        out.append("异常值：未发现满足 IQR 或修正 z 判据的记录；这不等于数据中没有测量错误。")
    return out


def build_interpretation(core, ctx):
    s = core["summary"]
    mode = s["mode"]
    alpha = ctx["alpha"]
    outcome = ctx.get("outcome_name") or s.get("outcome") or "outcome"
    unit = ctx.get("unit")
    unit_s = "" if not unit or unit == "unspecified" else " " + unit
    outcome_u = outcome + (("（单位：%s）" % unit) if unit and unit != "unspecified" else "")
    cleaning = ctx["cleaning_summary"]
    ask = ctx.get("question") or "比较观察组间的差异，并报告差异大小与不确定性。"

    summary_texts = []
    can_say = []
    cannot_say = [
        "本结果证明处理有效/无效（'proves effective/ineffective'）。",
        "两组完全相同（no difference），仅因为 p >= alpha。",
        "差异必然真实存在（the difference is necessarily real）。",
        "95% CI 包含 95% 的个体观测值。",
        "统计显著就等于实际/临床意义重大。",
        "仅凭本统计结果即可作因果推断。",
    ]
    mode_caveats = []
    effect = s.get("effect")
    eff_sentence = _effect_sentence(effect)
    sig = s.get("significant")
    sig_phrase = "达到统计显著性" if sig else "未达到统计显著性"

    if mode == "two_group_independent":
        g1, g2 = s["groups"]
        p_text = fmt_p(s.get("p_value"))
        pmethod = "，p 方法=%s" % s["p_method"] if s.get("p_method") else ""
        summary_texts.append(
            "在 alpha=%s 下，%s 与 %s 的 %s 差异%s：%s（统计量=%s，df=%s，p=%s%s）。"
            % (alpha, g2, g1, outcome_u, sig_phrase, s["primary_test"],
               fmt_num(s.get("statistic")), fmt_df(s.get("df")), p_text, pmethod))
        if s["primary_key"] in ("student", "welch"):
            summary_texts.append(
                "估计的均值差（%s）= %s%s，95%% CI %s；%s。"
                % (s["direction"], fmt_num(s.get("mean_diff")), unit_s,
                   fmt_ci(s.get("ci95_mean_diff")), eff_sentence))
        else:
            summary_texts.append(
                "主检验为非参数方法；%s，均值差（%s）= %s%s（Welch 参考 95%% CI %s，仅作参数敏感性）。"
                % (eff_sentence, s["direction"], fmt_num(s.get("mean_diff")), unit_s,
                   fmt_ci(s.get("ci95_mean_diff"))))
        bigger = (s.get("mean_diff") is not None and s["mean_diff"] > 0)
        if sig:
            can_say.append(
                "在本样本中，%s 的 %s 均值%s于 %s，均值差 %s（95%% CI %s），%s p=%s，效应量为 %s。"
                % (g2, outcome_u, "高" if bigger else "低", g1,
                   fmt_num(s.get("mean_diff")) + unit_s, fmt_ci(s.get("ci95_mean_diff")),
                   s["primary_test"], p_text, eff_sentence))
        else:
            can_say.append(
                "在本样本中，未观察到 %s 与 %s 的 %s 差异达到统计显著性（%s p=%s）；估计的均值差为 %s（95%% CI %s），区间较宽，不能据此断言两者相同。"
                % (g2, g1, outcome_u, s["primary_test"], p_text,
                   fmt_num(s.get("mean_diff")) + unit_s, fmt_ci(s.get("ci95_mean_diff"))))
        cannot_say.append("Mann-Whitney U 显著时直接表述为'均值差异显著'（它检验的是分布位置/随机优势；均值差仅作描述）。"
                          if s["primary_key"] == "mw" else
                          "忽略方差齐性/正态性前提，直接用 Student t 的 p 值作为唯一结论。")
        mode_caveats.append("检验选择：%s（%s）。" % (
            s["primary_test"], core["hypothesis_tests"]["selection"].get("reason")))
        mode_caveats.append("正态性状态=%s；方差齐性状态=%s（alpha=%s）。" % (
            s.get("normality_status"), s.get("homogeneity_status"), alpha))

    elif mode == "multi_group_independent":
        pk = s.get("primary_key")
        if pk == "kruskal_wallis":
            stat_df = "χ²=%s，df=%s" % (fmt_num(s.get("statistic")), fmt_df(s.get("df")))
        else:
            stat_df = "F(%s, %s)=%s" % (fmt_df(s.get("df1")), fmt_df(s.get("df2")),
                                        fmt_num(s.get("statistic")))
        summary_texts.append(
            "在 alpha=%s 下，%d 个组的 %s 总体差异%s：%s（%s，p=%s）。"
            % (alpha, s.get("k", len(s.get("groups", []))), outcome_u,
               sig_phrase, s["primary_test"], stat_df, fmt_p(s.get("p_value"))))
        summary_texts.append("总体效应量：%s。" % eff_sentence)
        mc = core.get("multiple_comparison", {})
        sig_pairs = [t for t in mc.get("tests", []) if t.get("significant_holm")]
        if mc.get("tests"):
            if sig_pairs:
                pair_txt = "；".join(
                    "%s（p_holm=%s）" % (t["comparison"], fmt_p(t.get("p_holm")))
                    for t in sig_pairs)
                summary_texts.append("Holm 校正后的两两比较显示：%s。" % pair_txt)
            else:
                summary_texts.append(
                    "Holm 校正后的两两比较未发现显著差异（共 %d 对，p 值见 multiple_comparison）。"
                    % mc.get("family_size", 0))
            if not sig and sig_pairs:
                mode_caveats.append(
                    "总体检验未达显著而个别两两比较显著；此类事后比较只能作探索性参考，不应作为确证结论。")
        if sig_pairs:
            can_say.append(
                "在本样本中，%s 的组间总体差异有统计学意义（%s，p=%s）；Holm 校正后显著的组对为：%s；总体效应量为 %s。"
                % (outcome_u, s["primary_test"], fmt_p(s.get("p_value")),
                   "、".join(t["comparison"] for t in sig_pairs), eff_sentence))
        else:
            can_say.append(
                "在本样本中，%s 的组间总体差异%s（%s，p=%s），Holm 校正后未发现显著的两两差异；效应量为 %s。"
                % (outcome_u, sig_phrase, s["primary_test"], fmt_p(s.get("p_value")), eff_sentence))
        cannot_say.append("未做多重比较校正就把任一配对 p<0.05 当作显著。")
        mode_caveats.append("检验选择：%s（%s）。" % (
            s["primary_test"], core["hypothesis_tests"]["selection"].get("reason")))
        mode_caveats.append(
            "事前两两比较采用 %s，并同时报告 Holm、Bonferroni、BH-FDR 三种校正；主校正为 Holm。"
            % mc.get("pairwise_test", "pairwise test"))
        mode_caveats.append("正态性状态=%s；方差齐性状态=%s（alpha=%s）。" % (
            s.get("normality_status"), s.get("homogeneity_status"), alpha))

    elif mode == "paired":
        summary_texts.append(
            "配对设计（n=%d 对）：%s 与 %s 的配对差（%s）%s；%s（统计量=%s，df=%s，p=%s）。"
            % (s.get("n_pairs"), ctx.get("name_a", "A"), ctx.get("name_b", "B"),
               s["direction"], sig_phrase, s["primary_test"],
               fmt_num(s.get("statistic")), fmt_df(s.get("df")), fmt_p(s.get("p_value"))))
        summary_texts.append(
            "配对差均值=%s，95%% CI %s；%s。"
            % (fmt_num(s.get("mean_diff")), fmt_ci(s.get("ci95_mean_diff")), eff_sentence))
        if sig:
            can_say.append(
                "在本样本的配对观测中，%s 与 %s 的配对差（%s）达到统计显著性（%s p=%s），配对差均值 %s（95%% CI %s），%s。"
                % (ctx.get("name_a", "A"), ctx.get("name_b", "B"), s["direction"],
                   s["primary_test"], fmt_p(s.get("p_value")), fmt_num(s.get("mean_diff")),
                   fmt_ci(s.get("ci95_mean_diff")), eff_sentence))
        else:
            can_say.append(
                "在本样本的配对观测中，未检测到 %s 与 %s 的配对差有统计显著性（%s p=%s）；配对差均值 %s（95%% CI %s），不能据此证明无差异。"
                % (ctx.get("name_a", "A"), ctx.get("name_b", "B"), s["primary_test"],
                   fmt_p(s.get("p_value")), fmt_num(s.get("mean_diff")),
                   fmt_ci(s.get("ci95_mean_diff"))))
        cannot_say.append("把配对数据当成两组独立样本做两样本 t 检验。")
        mode_caveats.append("配对结构：分析单位是配对（pair），不是 2n 个独立观测；由于按配对删除，n 通常小于原始行数。")
        mode_caveats.append("正态性是在配对差上评估的；状态=%s（alpha=%s）。" % (
            s.get("normality_status"), alpha))

    elif mode == "correlation":
        rname = s.get("effect", {}).get("name", "correlation")
        rval = s.get("effect", {}).get("value")
        direction_txt = "正" if (rval is not None and rval > 0) else ("负" if (rval is not None and rval < 0) else "零")
        summary_texts.append(
            "在 alpha=%s 下，%s 与 %s 的相关（n=%d）%s：%s，%s，p=%s，%s。"
            % (alpha, ctx.get("x_name", "x"), ctx.get("y_name", "y"), s.get("n"),
               sig_phrase, rname, "方向为" + direction_txt, fmt_p(s.get("p_value")),
               eff_sentence))
        if sig:
            can_say.append(
                "在本样本中，%s 与 %s 存在%s相关（%s=%s，95%% CI %s，p=%s），方向为%s。"
                % (ctx.get("x_name", "x"), ctx.get("y_name", "y"), direction_txt,
                   rname, fmt_num(rval), fmt_ci(s.get("effect", {}).get("ci95")),
                   fmt_p(s.get("p_value")), direction_txt))
        else:
            can_say.append(
                "在本样本中，未检测到 %s 与 %s 的%s相关达到统计显著性（%s=%s，p=%s）；置信区间为 %s，不能据此断言无关联。"
                % (ctx.get("x_name", "x"), ctx.get("y_name", "y"), direction_txt,
                   rname, fmt_num(rval), fmt_p(s.get("p_value")),
                   fmt_ci(s.get("effect", {}).get("ci95"))))
        cannot_say.append("把相关关系写成因果关系。")
        mode_caveats.append("相关不等于因果；未测量的混杂、选择偏倚和范围限制都可能产生或掩盖相关。")
        mode_caveats.append("正态性状态=%s；线性/双变量正态性未做正式检验，需结合散点图判断。" % s.get("normality_status"))

    elif mode == "categorical_association":
        summary_texts.append(
            "在 alpha=%s 下，%s 与 %s 的列联表分析（n=%d）%s：%s，p=%s；关联强度 Cramer's V=%s（95%% CI %s）。"
            % (alpha, ctx.get("cat_a_name", "A"), ctx.get("cat_b_name", "B"),
               s.get("n"), sig_phrase, s["primary_test"], fmt_p(s.get("p_value")),
               fmt_num(effect.get("value") if effect else None),
               fmt_ci(effect.get("ci95") if effect else None)))
        if s.get("expected_lt_5_warning"):
            summary_texts.append("注意：部分单元格期望频数 < 5；若为 2x2 表已用 Fisher 精确检验作为主检验，更大列联表需谨慎或改用精确/蒙特卡洛方法。")
        if sig:
            can_say.append(
                "在本样本中，%s 与 %s 的关联有统计学意义（%s，p=%s），Cramer's V=%s（按约定阈值为%s）。"
                % (ctx.get("cat_a_name", "A"), ctx.get("cat_b_name", "B"),
                   s["primary_test"], fmt_p(s.get("p_value")),
                   fmt_num(effect.get("value") if effect else None),
                   _band_cn(effect.get("band") if effect else None)))
        else:
            can_say.append(
                "在本样本中，未检测到 %s 与 %s 的关联达到统计显著性（%s，p=%s）；不能据此断言两者独立。"
                % (ctx.get("cat_a_name", "A"), ctx.get("cat_b_name", "B"),
                   s["primary_test"], fmt_p(s.get("p_value"))))
        cannot_say.append("把列联表关联写成因果影响；或忽视期望频数过小。")
        mode_caveats.append("列联表要求观测独立；若为配对/重复分类数据，应改用 McNemar 等配对方法。")

    elif mode == "describe":
        d = s.get("descriptive", {})
        summary_texts.append(
            "描述性统计（n=%d）：%s%s 均值=%s，SD=%s，中位数=%s，IQR=%s，95%% CI of mean %s；"
            "偏度=%s，峰度（超额）=%s。"
            % (s.get("n", d.get("n", 0)), outcome, unit_s,
               fmt_num(d.get("mean")), fmt_num(d.get("sd")), fmt_num(d.get("median")),
               fmt_num(d.get("iqr")), fmt_ci(d.get("ci95_mean")),
               fmt_num(d.get("skewness")), fmt_num(d.get("kurtosis"))))
        summary_texts.append("本模式只做描述与分布检查，不做假设检验；不报告 p 值或效应量。")
        can_say.append(
            "在本样本中，%s 的均值为 %s，SD 为 %s，中位数为 %s，IQR 为 %s（n=%d）。"
            % (outcome, fmt_num(d.get("mean")), fmt_num(d.get("sd")),
               fmt_num(d.get("median")), fmt_num(d.get("iqr")), s.get("n", 0)))
        cannot_say.append("用描述统计声称组间差异显著。")
        mode_caveats.append("如要回答组间差异问题，请提供分组变量并改用 group 模式；本结果不包含推断检验。")

    caveats = []
    caveats.append("设计/前提：独立观测、配对结构或列联表独立性若不成立，上述 p 值和 CI 不可靠。")
    caveats.append("数据检查：" + "；".join(_data_caveats(cleaning)))
    if unit is None or unit == "unspecified":
        caveats.append("单位未在参数或数据字典中给出；上述数值按原始单位报告，写入报告前需人工确认单位。")
    else:
        caveats.append("单位：%s（来自参数/数据字典）。" % unit)
    if ctx.get("extra_caveats"):
        caveats.extend(ctx["extra_caveats"])
    caveats.extend(mode_caveats)
    caveats.append("统计显著不等于实际重要；p 值不是“差异为真的概率”，95% CI 也不是个体取值范围。")
    caveats.append("本分析未做样本量/功效计算、未校正未指定的多结局或多变量族；这些需要预先设计。")
    sens = _sensitivity_caveat(ctx.get("sensitivity"))
    if sens:
        caveats.append(sens)

    practical = "效应量不可计算，无法判断实际意义。"
    if effect and effect.get("value") is not None:
        practical = ("按常用约定阈值，%s=%s 属于“%s”量级；这些阈值只是约定，"
                     "是否具有实际/临床意义应结合领域最小重要差异、测量误差与代价判断。"
                     % (effect["name"], fmt_num(effect["value"]),
                        _band_cn(effect.get("band"))))
        if sig is False:
            practical += " 当前结果未达统计显著，置信区间宽，实际意义仍不确定。"

    p_reminder = ("p 值是在零假设（如两组分布位置相同或总体无关联）成立时，观察到当前或更极端数据的概率；"
                  "它不是“差异为真的概率”，也不能单独说明效应大小。")
    if sig is False:
        p_reminder += " 未达显著只表示证据不足以拒绝零假设，不等于证明了“无差异”或“无关联”。"
    ci_reminder = ("95% CI 表示在当前模型与抽样假设下，该估计量的一个区间；"
                   "它不代表 95% 的个体落在其中，也不能与 p 值分别解读为互相矛盾。")

    next_steps = [
        "核对数据字典中的字段语义、单位与分组定义，并确认没有把字符串/编码值误当数值。",
        "在报告中同时写清 n 对账、清洗规则、假设检验结果、所选检验及理由、效应量与 95% CI。",
        "若需因果结论，改用随机化干预或更强的设计；仅靠观察数据的差异/相关不能支持因果。",
        "若要提高精度，增加样本量或重复测量并预设主要终点与多重比较方案；不要反复换检验凑显著性。",
    ]
    if not sig:
        next_steps.append("当前结果不足以支持阴性结论；可报告估计值与 CI，或按功效分析扩大样本后复验。")

    result = {
        "question": ask,
        "summary": " ".join(summary_texts),
        "statistically_significant": sig,
        "effect_size_band": effect.get("band") if effect else None,
        "practical_significance": practical,
        "what_you_can_say": can_say,
        "what_you_cannot_say": cannot_say,
        "assumptions_and_caveats": caveats,
        "p_value_interpretation": p_reminder,
        "confidence_interval_interpretation": ci_reminder,
        "next_steps": next_steps,
        "mode": mode,
        "alpha": alpha,
        "primary_test": s.get("primary_test"),
    }

    def _fix_text(t):
        t = (t.replace("p=<", "p<")
              .replace("p 方法=exact_dp", "p 计算方法=精确分布（exact DP）")
              .replace("p 方法=permutation_tie_corrected", "p 计算方法=置换检验（tie-corrected）")
              .replace("p 方法=normal_approx_tie_corrected", "p 计算方法=正态近似（tie-corrected）"))
        return re.sub(r"\b(p_[a-z_]+)=<", r"\1<", t)

    for k, v in list(result.items()):
        if isinstance(v, str):
            result[k] = _fix_text(v)
        elif isinstance(v, list):
            result[k] = [_fix_text(x) if isinstance(x, str) else x for x in v]
    return result


# ---------------------------------------------------------------------------
# figure selection (text plan only; Skill files must stay text)
# ---------------------------------------------------------------------------
def build_figure_plan(mode, ctx):
    if mode in ("two_group_independent", "two_group"):
        return {
            "recommended": [{
                "id": "fig1", "type": "boxplot_with_jitter",
                "x": ctx.get("group_name"), "y": ctx.get("outcome_name"),
                "overlays": ["all individual points", "mean marker with 95% CI"],
                "annotations": ["n per group", "primary test name and p", "effect size with 95% CI"],
                "rationale": "Two groups: the boxplot shows center/spread while jittered points expose small-n structure; adding mean marks prevents over-reading the median.",
            }, {
                "id": "fig2", "type": "qq_plot_by_group",
                "x": "theoretical quantiles", "y": "observed quantiles",
                "rationale": "Show the normality assumption behind the selected test; pair with the assumption_checks table.",
            }],
            "avoid": ["bar chart of means with error bars only (hides distribution and n)",
                      "3-D anything", "pie chart"],
            "color_note": "Use color only as a redundant encoding (e.g., group color plus position); label n on the axis.",
            "selection_ref": _resource_path("resources/chart-selection.md"),
        }
    if mode in ("multi_group_independent", "multi_group"):
        return {
            "recommended": [{
                "id": "fig1", "type": "boxplot_with_jitter",
                "x": ctx.get("group_name"), "y": ctx.get("outcome_name"),
                "overlays": ["all points", "mean marker with 95% CI"],
                "annotations": ["n per group", "omnibus test p", "effect size (eta^2 or epsilon^2) with CI",
                                "only Holm-adjusted pairwise brackets"],
                "rationale": "Three or more groups: show the full distribution; annotate pairwise results only after correction.",
            }, {
                "id": "fig2", "type": "forest_plot_of_pairwise_mean_differences",
                "x": "mean difference (with 95% CI)", "y": "group pair",
                "rationale": "Forest plot displays all pairwise estimates and intervals without implying that any pair is 'significant' by visual overlap alone.",
            }],
            "avoid": ["multiple separate bar charts", "3-D bars", "sorting groups by mean without saying so"],
            "note": "Pairwise brackets must use Holm-adjusted p-values; overall test and effect size belong in the caption.",
            "selection_ref": _resource_path("resources/chart-selection.md"),
        }
    if mode == "paired":
        return {
            "recommended": [{
                "id": "fig1", "type": "slope_or_paired_dot_plot",
                "x": "condition (A vs B)", "y": ctx.get("outcome_name"),
                "lines": "one line per pair",
                "rationale": "Paired designs require showing within-pair change; a two-boxplot comparison hides pairing.",
            }, {
                "id": "fig2", "type": "histogram_and_qq_of_differences",
                "x": "paired difference", "y": "count / quantiles",
                "rationale": "The paired t assumption concerns differences, not the two marginals.",
            }],
            "avoid": ["independent two-group boxplots without pairing", "bar chart of group means"],
            "selection_ref": _resource_path("resources/chart-selection.md"),
        }
    if mode == "correlation":
        return {
            "recommended": [{
                "id": "fig1", "type": "scatter_with_fitted_line",
                "x": ctx.get("x_name"), "y": ctx.get("y_name"),
                "overlays": ["points", "fitted line", "95% CI band for the mean response"],
                "annotations": ["n", "r or rho with 95% CI", "association p"],
                "rationale": "Show whether the relationship is linear/monotone and whether outliers or subgroups drive it.",
            }],
            "avoid": ["two separate histograms as a substitute for a scatterplot", "dual y-axes"],
            "note": "Do not interpret a fitted line causally. If Spearman is primary, consider a rank-rank plot.",
            "selection_ref": _resource_path("resources/chart-selection.md"),
        }
    if mode == "categorical_association":
        return {
            "recommended": [{
                "id": "fig1", "type": "mosaic_or_stacked_bar_with_counts",
                "x": ctx.get("cat_a_name"), "fill": ctx.get("cat_b_name"),
                "annotations": ["cell counts and row percentages", "n", "test p", "Cramer's V"],
                "rationale": "Mosaic/stacked bars show the conditional distribution; always print counts so small cells are visible.",
            }],
            "avoid": ["pie charts", "3-D pie", "percentages without denominators"],
            "note": "If expected counts are small, show counts and mark the warning; a 2x2 Fisher result should be in the caption.",
            "selection_ref": _resource_path("resources/chart-selection.md"),
        }
    return {
        "recommended": [{
            "id": "fig1", "type": "histogram_with_density_and_qq",
            "x": ctx.get("outcome_name"), "y": "count / quantiles",
            "annotations": ["n", "mean and SD", "median and IQR"],
            "rationale": "Describe center, spread, shape and outliers without implying inference.",
        }],
        "avoid": ["pie chart", "bar chart of a single mean without spread"],
        "selection_ref": _resource_path("resources/chart-selection.md"),
    }


# ---------------------------------------------------------------------------
# report
# ---------------------------------------------------------------------------
def build_report(result, example_label=None):
    lines = []
    add = lines.append
    add("# 统计分析报告：%s" % result.get("case_id"))
    if example_label:
        add("")
        add("> **%s**" % example_label)
    add("")
    add("- 状态：`%s`" % result.get("status"))
    meta = result.get("analysis", {})
    add("- 分析模式：`%s`；设计：%s" % (meta.get("mode"), meta.get("design", "未声明")))
    add("- 问题：%s" % (meta.get("question") or "未提供"))
    add("- 显著性水平：%s；bootstrap 次数：%s；随机种子：%s" % (
        meta.get("alpha"), meta.get("bootstrap"), meta.get("seed")))
    src = result.get("sources", [])
    data_src = next((x for x in src if x.get("role") == "input_data"), None)
    if data_src:
        add("- 数据：`%s`（sha256 前 12 位 `%s`，%s 行，列：%s）" % (
            data_src.get("path"), (data_src.get("sha256") or "")[:12],
            data_src.get("rows"), ", ".join(data_src.get("columns", []))))
    add("")

    # 1 data cleaning
    add("## 1. 数据检查与 n 对账")
    add("")
    cs = result.get("cleaning_summary", {})
    n = cs.get("n_accounting", {})
    if n.get("steps"):
        add("| 步骤 | n | 移除 | 说明 |")
        add("|---|---:|---:|---|")
        for st in n["steps"]:
            add("| %s | %s | %s | %s |" % (st.get("step"), st.get("n"),
                                           st.get("removed"), st.get("detail", "")))
        add("")
    miss = cs.get("missing", {})
    counts = miss.get("counts_by_column_after_dedup", {})
    if counts:
        add("缺失值（去重后）：")
        add("")
        add("| 列 | 缺失数 |")
        add("|---|---:|")
        for c in data_src.get("columns", []) if data_src else list(counts.keys()):
            if c in counts:
                add("| %s | %d |" % (c, counts[c]))
        add("")
    inv = {k: v for k, v in (miss.get("invalid_numeric_by_column") or {}).items() if v}
    if inv:
        add("数值解析失败：" + "，".join("%s=%d" % kv for kv in inv.items()))
        add("")
    dd = cs.get("duplicates", {})
    add("- 重复行：完全重复 %d 条；策略 `%s`，移除 %d 条。" % (
        len(dd.get("exact_duplicate_rows", [])), dd.get("policy"), dd.get("rows_removed", 0)))
    outl = cs.get("outliers", {})
    add("- 异常值：%s；标记 %d 行。" % (outl.get("method"), outl.get("total_flagged", 0)))
    units = cs.get("units", {})
    if units:
        add("- 单位：%s" % "；".join("%s=%s" % (k, v if v else "未指定") for k, v in units.items()))
    add("- 字段类型（推断）：%s" % "；".join("%s=%s" % kv for kv in cs.get("field_types", {}).items()))
    add("")

    # 2 descriptives
    add("## 2. 描述统计")
    add("")
    desc = result.get("descriptive_stats", {})
    for var in desc.get("variables", []):
        if var.get("role") in ("numeric", "outcome"):
            add("### %s（单位：%s）" % (var.get("name"), var.get("unit") or "未指定"))
            add("")
            add("| 组别 | n | Mean | SD | Median | Q1 | Q3 | IQR | Min | Max | Skew | 95% CI of mean |")
            add("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|")
            groups = var.get("by_group") or [{"group": "总体", "n": var.get("overall", {}).get("n"),
                                              "stats": var.get("overall", {})}]
            for item in groups:
                st = item.get("stats", {})
                add("| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
                    item.get("group"), st.get("n"), fmt_num(st.get("mean")), fmt_num(st.get("sd")),
                    fmt_num(st.get("median")), fmt_num(st.get("q1")), fmt_num(st.get("q3")),
                    fmt_num(st.get("iqr")), fmt_num(st.get("min")), fmt_num(st.get("max")),
                    fmt_num(st.get("skewness")), fmt_ci(st.get("ci95_mean"))))
            add("")
        elif var.get("role") == "paired_difference":
            st = var.get("overall", {})
            add("配对差 %s：n=%s，Mean=%s，SD=%s，Median=%s，IQR=%s，95%% CI of mean %s。" % (
                var.get("name"), st.get("n"), fmt_num(st.get("mean")), fmt_num(st.get("sd")),
                fmt_num(st.get("median")), fmt_num(st.get("iqr")), fmt_ci(st.get("ci95_mean"))))
            add("")
        elif var.get("role") in ("x", "y"):
            st = var.get("overall", {})
            add("- %s：n=%s，Mean=%s，SD=%s，Median=%s，IQR=%s。" % (
                var.get("name"), st.get("n"), fmt_num(st.get("mean")), fmt_num(st.get("sd")),
                fmt_num(st.get("median")), fmt_num(st.get("iqr"))))
    if any(v.get("role") in ("condition_a", "condition_b") for v in desc.get("variables", [])):
        for var in desc.get("variables", []):
            if var.get("role") in ("condition_a", "condition_b"):
                st = var.get("overall", {})
                add("- %s：n=%s，Mean=%s，SD=%s，95%% CI %s。" % (
                    var.get("name"), st.get("n"), fmt_num(st.get("mean")),
                    fmt_num(st.get("sd")), fmt_ci(st.get("ci95_mean"))))
    if desc.get("contingency_table"):
        ct = desc["contingency_table"]
        add("| row \\ column | " + " | ".join(str(c) for c in ct["columns"]) + " |")
        add("|---|" + "---|" * len(ct["columns"]))
        for rname, row in zip(ct["rows"], ct["counts"]):
            add("| %s | " % rname + " | ".join(str(v) for v in row) + " |")
        add("")

    # 3 assumptions
    add("## 3. 统计假设检查")
    add("")
    ac = result.get("assumption_checks", {})
    norm = ac.get("normality", [])
    if norm:
        add("| 组/变量 | n | 检验 | 统计量 | p | 结论 |")
        add("|---|---:|---|---:|---:|---|")
        for e in norm:
            add("| %s | %s | %s | %s | %s | %s |" % (
                e.get("label"), e.get("n"), e.get("test"), fmt_num(e.get("statistic")),
                fmt_p(e.get("p_value")), e.get("verdict")))
        add("")
    hom = ac.get("homogeneity", {})
    if hom and hom.get("applicable"):
        add("- 方差齐性（%s）：统计量=%s，df1=%s，df2=%s，p=%s，结论=%s。" % (
            hom.get("test"), fmt_num(hom.get("statistic")), hom.get("df1"), hom.get("df2"),
            fmt_p(hom.get("p_value")), hom.get("verdict")))
    else:
        add("- 方差齐性：不适用（%s）。" % hom.get("reason", ""))
    add("- 正态性总体判定：%s；方差齐性判定：%s。" % (
        ac.get("normality_status"), ac.get("homogeneity_status")))
    add("")

    # 4 tests
    add("## 4. 推断检验")
    add("")
    ht = result.get("hypothesis_tests", {})
    prim = ht.get("primary", {})
    add("- **主检验**：%s（原因：%s）" % (prim.get("test"), prim.get("selection_rule")))
    add("- 统计量：%s；df：%s；p：%s；方向：%s" % (
        fmt_num(prim.get("statistic")), prim.get("df") if prim.get("df") is not None else
        ("%s, %s" % (fmt_df(prim.get("df1")), fmt_df(prim.get("df2"))) if prim.get("df1") is not None else "NA"),
        fmt_p(prim.get("p_value")), prim.get("direction", "NA")))
    sel = ht.get("selection", {})
    if sel.get("reason"):
        add("- 选择依据：%s" % sel.get("reason"))
    add("")
    sec = ht.get("secondary", [])
    if sec:
        add("| 检验 | 统计量 | df | p | 角色 |")
        add("|---|---:|---:|---:|---|")
        for t in [prim] + sec:
            add("| %s | %s | %s | %s | %s |" % (
                t.get("test"), fmt_num(t.get("statistic")),
                t.get("df") if t.get("df") is not None
                else ("%s / %s" % (fmt_df(t.get("df1")), fmt_df(t.get("df2")))
                      if t.get("df1") is not None else "NA"),
                fmt_p(t.get("p_value")), t.get("role")))
        add("")
    if "selection" in ht and ht["selection"].get("reason"):
        add("")

    # 5 effects + CI
    add("## 5. 效应量与 95% 置信区间")
    add("")
    eff = result.get("effect_sizes", {})
    if eff.get("primary"):
        ep = eff["primary"]
        add("- 主要效应量：**%s = %s**，95%% CI %s，方向：%s，量级（约定）：%s。" % (
            ep.get("name"), fmt_num(ep.get("value")), fmt_ci(ep.get("ci95")),
            ep.get("direction"), ep.get("band")))
        add("- 口径：%s" % ep.get("definition"))
        add("- CI 方法：%s" % ep.get("ci_method"))
    else:
        add("- 无主要效应量（%s）。" % eff.get("note", "不适用"))
    for ep in eff.get("secondary", []):
        add("- 次要/敏感性效应量：%s = %s，95%% CI %s；%s" % (
            ep.get("name"), fmt_num(ep.get("value")), fmt_ci(ep.get("ci95")),
            ep.get("definition")))
    add("")
    ci = result.get("confidence_intervals", {})
    if ci.get("intervals"):
        add("| 参数 | 估计 | 95% CI | 方法 | 角色 |")
        add("|---|---:|---|---|---|")
        for it in ci["intervals"]:
            add("| %s | %s | %s | %s | %s |" % (
                it.get("parameter"), fmt_num(it.get("estimate")), fmt_ci(it.get("ci95")),
                it.get("method"), it.get("role")))
        add("")
        add("> %s" % ci.get("note"))
        add("")

    # 6 multiplicity
    add("## 6. 多重比较校正")
    add("")
    mc = result.get("multiple_comparison", {})
    add("- 应用：%s；%s" % (mc.get("applied"), mc.get("reason") or mc.get("note", "")))
    if mc.get("tests"):
        add("")
        add("| 比较 | 检验 | 统计量 | p_raw | p_holm | p_bonferroni | p_fdr_bh | Holm 显著 |")
        add("|---|---|---:|---:|---:|---:|---:|---|")
        for t in mc["tests"]:
            add("| %s | %s | %s | %s | %s | %s | %s | %s |" % (
                t.get("comparison"), t.get("test"), fmt_num(t.get("statistic")),
                fmt_p(t.get("p_raw")), fmt_p(t.get("p_holm")),
                fmt_p(t.get("p_bonferroni")), fmt_p(t.get("p_fdr_bh")),
                t.get("significant_holm")))
        add("")
        add("> %s" % mc.get("note"))
        add("")

    # 7 interpretation
    add("## 7. 结果解读")
    add("")
    inter = result.get("interpretation", {})
    add(inter.get("summary", ""))
    add("")
    add("- 统计显著性：%s" % inter.get("statistically_significant"))
    add("- 实际意义：%s" % inter.get("practical_significance"))
    add("- p 值提醒：%s" % inter.get("p_value_interpretation"))
    add("- 置信区间提醒：%s" % inter.get("confidence_interval_interpretation"))
    add("")
    add("可以这样写：")
    for s in inter.get("what_you_can_say", []):
        add("- %s" % s)
    add("")
    add("不能这样写：")
    for s in inter.get("what_you_cannot_say", []):
        add("- %s" % s)
    add("")
    if inter.get("assumptions_and_caveats"):
        add("前提与限制：")
        for s in inter["assumptions_and_caveats"]:
            add("- %s" % s)
        add("")

    # 8 figure plan
    add("## 8. 图表建议")
    add("")
    fp = result.get("figure_plan", {})
    for f in fp.get("recommended", []):
        add("- **%s**：%s（%s）" % (f.get("id"), f.get("type"), f.get("rationale")))
        mapping = {k: v for k, v in f.items() if k in ("x", "y", "fill", "overlays", "lines", "annotations")}
        if mapping:
            add("  - 映射：%s" % json.dumps(mapping, ensure_ascii=False))
    add("- 避免：%s" % "；".join(fp.get("avoid", [])))
    if fp.get("note"):
        add("- 说明：%s" % fp.get("note"))
    add("")

    # 9 reproducibility
    add("## 9. 可复核信息")
    add("")
    rp = result.get("reproducibility", {})
    add("- 脚本：%s（版本 %s；statkit %s）" % (
        rp.get("script"), rp.get("script_version"), rp.get("statkit_version")))
    add("- 命令：`%s`" % rp.get("command"))
    add("- 随机种子：%s；bootstrap：%s；permutations：%s" % (
        rp.get("seed"), rp.get("bootstrap"), rp.get("permutations")))
    add("- Python：%s；平台：%s" % (rp.get("python"), rp.get("platform")))
    add("- 输入 sha256：`%s`" % rp.get("input_sha256"))
    add("")

    # 10 uncertainty/change log
    add("## 10. 不确定性与变更记录")
    add("")
    add("### 不确定性")
    for u in result.get("uncertainty", []):
        add("- [%s] %s" % (u.get("code", "info"), u.get("detail", "")))
    add("")
    add("### 变更记录")
    for c in result.get("change_log", []):
        add("- [%s] %s" % (c.get("action", "step"), c.get("detail", "")))
    add("")
    if result.get("example_note"):
        add("---")
        add("")
        add(result["example_note"])
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# contract mapping and uncertainty/change-log assembly
# ---------------------------------------------------------------------------
def _norm_field_name(name):
    return re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_")


def resolve_contract_field(name, result):
    raw = str(name).lower()
    key = _norm_field_name(name)
    aliases = {
        "descriptives": "descriptive_stats",
        "descriptive_statistics": "descriptive_stats",
        "descriptive_stats": "descriptive_stats",
        "summary_statistics": "descriptive_stats",
        "assumptions": "assumption_checks",
        "assumption_checks": "assumption_checks",
        "assumption_tests": "assumption_checks",
        "normality": "assumption_checks",
        "normality_tests": "assumption_checks",
        "normality_and_homogeneity": "assumption_checks",
        "tests": "hypothesis_tests",
        "test": "hypothesis_tests",
        "hypothesis_testing": "hypothesis_tests",
        "hypothesis_tests": "hypothesis_tests",
        "inference": "hypothesis_tests",
        "inferential_statistics": "hypothesis_tests",
        "statistical_tests": "hypothesis_tests",
        "effect_size": "effect_sizes",
        "effect_sizes": "effect_sizes",
        "confidence_interval": "confidence_intervals",
        "confidence_intervals": "confidence_intervals",
        "multiple_comparisons": "multiple_comparison",
        "multiple_comparison": "multiple_comparison",
        "multiple_testing": "multiple_comparison",
        "multiplicity": "multiple_comparison",
        "p_adjustment": "multiple_comparison",
        "p_adjustments": "multiple_comparison",
        "cleaning": "cleaning_summary",
        "data_cleaning": "cleaning_summary",
        "data_quality": "cleaning_summary",
        "quality_checks": "cleaning_summary",
        "cleaning_summary": "cleaning_summary",
        "sample_size": "n_accounting",
        "n_accounting": "n_accounting",
        "results_interpretation": "interpretation",
        "interpretation": "interpretation",
        "conclusion": "interpretation",
        "conclusions": "interpretation",
        "figure_recommendation": "figure_plan",
        "chart_selection": "figure_plan",
        "figures": "figure_plan",
        "charts": "figure_plan",
        "visualization": "figure_plan",
        "plots": "figure_plan",
        "repro": "reproducibility",
        "reproducibility": "reproducibility",
        "code": "reproducibility",
        "scripts": "reproducibility",
        "evidence": "sources",
        "source": "sources",
        "sources": "sources",
        "changes": "change_log",
        "change_log": "change_log",
        "uncertainties": "uncertainty",
        "uncertainty": "uncertainty",
        "limitations": "uncertainty",
    }
    if key in aliases:
        return result.get(aliases[key])
    if key in result:
        return result.get(key)
    if any(k in raw for k in ("描述统计", "描述")):
        return result.get("descriptive_stats")
    if any(k in raw for k in ("假设", "正态", "方差齐")):
        return result.get("assumption_checks")
    if any(k in raw for k in ("效应",)):
        return result.get("effect_sizes")
    if any(k in raw for k in ("置信", "区间")):
        return result.get("confidence_intervals")
    if any(k in raw for k in ("多重", "校正")):
        return result.get("multiple_comparison")
    if any(k in raw for k in ("清洗", "缺失", "重复", "异常")):
        return result.get("cleaning_summary")
    if any(k in raw for k in ("解读", "解释", "结论")):
        return result.get("interpretation")
    if any(k in raw for k in ("图",)):
        return result.get("figure_plan")
    if any(k in raw for k in ("来源", "证据")):
        return result.get("sources")
    if any(k in raw for k in ("不确定", "限制")):
        return result.get("uncertainty")
    if any(k in raw for k in ("复现", "代码", "脚本")):
        return result.get("reproducibility")
    if any(k in raw for k in ("变更", "修改记录")):
        return result.get("change_log")
    if any(k in key for k in ("descript", "stat_summary", "summary_stat")):
        return result.get("descriptive_stats")
    if any(k in key for k in ("assum", "normal", "homogen", "levene")):
        return result.get("assumption_checks")
    if "effect" in key:
        return result.get("effect_sizes")
    if "confidence" in key or key in ("ci", "cis"):
        return result.get("confidence_intervals")
    if any(k in key for k in ("multiple", "multiplicity", "fdr", "bonferroni", "holm", "adjust")):
        return result.get("multiple_comparison")
    if "test" in key or "hypoth" in key or "infer" in key:
        return result.get("hypothesis_tests")
    if any(k in key for k in ("clean", "missing", "duplicate", "outlier", "quality")):
        return result.get("cleaning_summary")
    if any(k in key for k in ("interpret", "conclus", "narrative")):
        return result.get("interpretation")
    if any(k in key for k in ("figure", "chart", "plot", "visual")):
        return result.get("figure_plan")
    if "uncertain" in key or "limitation" in key or "caveat" in key:
        return result.get("uncertainty")
    if "change" in key:
        return result.get("change_log")
    if any(k in key for k in ("source", "evidence", "reference")):
        return result.get("sources")
    if any(k in key for k in ("repro", "script", "code", "version")):
        return result.get("reproducibility")
    return None


def fill_contract(result, contract_fields):
    statuses = {}
    for f in contract_fields:
        if f in result:
            statuses[f] = "present"
            continue
        val = resolve_contract_field(f, result)
        empty = val is None or val == [] or val == {} or val == ""
        if not empty:
            result[f] = val
            statuses[f] = "mapped"
        else:
            result[f] = None
            statuses[f] = "unresolved"
    return statuses


def numeric_parse_fraction(rows, column):
    non = 0
    ok = 0
    for r in rows:
        v = r.get(column)
        if is_missing(v):
            continue
        non += 1
        x, why = parse_number(v)
        if why is None:
            ok += 1
    return (ok / non) if non else 0.0


def choose_mode(args, spec, columns, types, rows):
    mode_raw = str(_first(args.mode, spec.get("mode"), "auto")).lower()
    outcome = _first(args.outcome, spec.get("outcome"), spec.get("outcome_column"),
                     spec.get("response"), spec.get("response_column"), spec.get("target"),
                     spec.get("dependent_variable"), spec.get("dependent"), spec.get("measure"))
    group = _first(args.group, spec.get("group"), spec.get("group_column"),
                   spec.get("grouping"), spec.get("treatment"), spec.get("factor"),
                   spec.get("condition"), spec.get("independent_variable"))
    outcome_b = _first(args.outcome_b, spec.get("outcome_b"), spec.get("outcome_b_column"),
                       spec.get("second_outcome"), spec.get("outcome2"), spec.get("paired_b"))
    x = _first(args.x, spec.get("x"), spec.get("x_column"), spec.get("predictor"))
    y = _first(args.y, spec.get("y"), spec.get("y_column"))
    cat_a = _first(args.cat_a, spec.get("cat_a"), spec.get("cat_a_column"),
                   spec.get("row_variable"), spec.get("table_rows"))
    cat_b = _first(args.cat_b, spec.get("cat_b"), spec.get("cat_b_column"),
                   spec.get("column_variable"), spec.get("table_columns"))

    def check_col(name):
        if name is not None and name not in columns:
            raise DataProblem("column %r not found; available columns: %s" % (name, ", ".join(columns)))

    for c in (outcome, group, outcome_b, x, y, cat_a, cat_b):
        check_col(c)

    def numericish(col):
        if col is None:
            return False
        if types.get(col) == "numeric":
            return True
        return numeric_parse_fraction(rows, col) >= 0.5

    notes = []
    if mode_raw == "auto":
        if outcome_b:
            mode, note = "paired", "auto: two numeric columns with a pairing structure"
        elif cat_a and cat_b:
            mode, note = "categorical", "auto: two categorical columns"
        elif x and y:
            if numericish(x) and numericish(y):
                mode, note = "correlation", "auto: two numeric columns"
            elif not numericish(x) and not numericish(y):
                cat_a, cat_b = x, y
                mode, note = "categorical", "auto: x/y are non-numeric, treated as categorical association"
            else:
                if numericish(x):
                    outcome, group = x, y
                else:
                    outcome, group = y, x
                mode, note = "group", "auto: one numeric and one categorical column -> group comparison"
        elif outcome and group:
            mode, note = "group", "auto: numeric outcome plus grouping column"
        elif outcome:
            mode, note = "describe", "auto: single outcome, no grouping"
        elif group:
            numeric_cols = [c for c in columns if c != group and numericish(c)]
            if not numeric_cols:
                raise DataProblem("group given but no numeric outcome column found")
            outcome = numeric_cols[0]
            mode, note = "group", "auto: picked first numeric column as outcome"
        else:
            numeric_cols = [c for c in columns if numericish(c)]
            if numeric_cols:
                outcome = numeric_cols[0]
                mode, note = "describe", "auto: no roles given; described first numeric column"
            else:
                raise DataProblem(
                    "no numeric outcome found. Pass --mode categorical with --cat-a and --cat-b, "
                    "or --outcome/--group explicitly."
                )
    else:
        if mode_raw not in MODE_SYNONYMS:
            raise DataProblem(
                "unknown mode %r; use auto|describe|two_group|multi_group|paired|correlation|categorical"
                % mode_raw)
        mode = MODE_SYNONYMS[mode_raw]
        note = "mode=%s" % mode_raw
        if mode == "group" and (not outcome or not group):
            raise DataProblem("group comparison needs --outcome and --group")
        if mode == "paired" and (not outcome or not outcome_b):
            raise DataProblem("paired mode needs --outcome and --outcome-b")
        if mode == "correlation" and (not x or not y):
            raise DataProblem("correlation mode needs --x and --y")
        if mode == "categorical" and (not cat_a or not cat_b):
            raise DataProblem("categorical mode needs --cat-a and --cat-b")
        if mode == "describe" and not outcome:
            numeric_cols = [c for c in columns if numericish(c)]
            if not numeric_cols:
                raise DataProblem("describe mode needs a numeric --outcome")
            outcome = numeric_cols[0]
            notes.append("describe mode: no outcome given, used first numeric column %r" % outcome)
    if mode in ("paired", "correlation") and outcome_b is not None and outcome is None:
        raise DataProblem("paired mode needs a second numeric column")
    roles = {"outcome": outcome, "group": group, "outcome_b": outcome_b,
             "x": x, "y": y, "cat_a": cat_a, "cat_b": cat_b}
    # validate numeric roles
    numeric_map = {"group": ["outcome"], "paired": ["outcome", "outcome_b"],
                   "correlation": ["x", "y"], "describe": ["outcome"], "categorical": []}
    for role in numeric_map.get(mode, []):
        col = roles.get(role)
        if not col:
            raise DataProblem("mode %s needs role %s" % (mode, role))
        if not numericish(col):
            raise DataProblem(
                "column %r for role %s is not numeric (inferred type %s); "
                "choose a numeric column or use categorical mode" % (col, role, types.get(col)))
    if mode == "paired" and roles["outcome"] == roles["outcome_b"]:
        raise DataProblem("paired mode: outcome and outcome_b must be different columns")
    if mode == "correlation" and roles["x"] == roles["y"]:
        raise DataProblem("correlation mode: x and y must be different columns")
    if mode == "categorical" and roles["cat_a"] == roles["cat_b"]:
        raise DataProblem("categorical mode: cat_a and cat_b must be different columns")
    return {"mode": mode, "roles": roles, "mode_raw": mode_raw, "note": note, "notes": notes}


# ---------------------------------------------------------------------------
# failure path
# ---------------------------------------------------------------------------
def _base_repro(args, input_source):
    return {
        "script": "scripts/analyze.py",
        "script_version": TOOL_VERSION,
        "statkit_version": sk.__version__,
        "command": " ".join(sys.argv),
        "argv": list(sys.argv),
        "seed": None,
        "bootstrap": None,
        "permutations": None,
        "python": platform.python_version(),
        "platform": sys.platform,
        "input_sha256": (input_source or {}).get("sha256"),
    }


def write_failure(out_path, report_path, log_path, case_id, status, message, contract,
                  args, tb=None, input_source=None):
    result = {
        "case_id": case_id or "unknown-case",
        "status": status,
        "error": message,
        "tool": {"name": TOOL_NAME, "version": TOOL_VERSION, "statkit_version": sk.__version__},
        "analysis": {"mode": None, "question": getattr(args, "question", None)},
        "cleaning_summary": None,
        "descriptive_stats": None,
        "assumption_checks": None,
        "hypothesis_tests": None,
        "effect_sizes": None,
        "confidence_intervals": None,
        "multiple_comparison": None,
        "interpretation": None,
        "figure_plan": None,
        "sources": [],
        "uncertainty": [{"code": "fatal_error", "detail": message, "severity": "high"}],
        "change_log": [{"action": "abort", "detail": message}],
        "reproducibility": _base_repro(args, input_source),
        "output_contract": contract,
        "contract_field_status": {f: "unresolved" for f in contract},
    }
    for f in contract:
        result.setdefault(f, None)
    for p in (out_path,):
        p.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        "# 统计分析报告（未完成）\n\n- case_id：%s\n- status：%s\n- 原因：%s\n\n"
        "本文件是失败时的诚实留痕，未生成任何统计结果。请修正输入或参数后重跑 "
        "`scripts/analyze.py`；具体错误见 run log。\n" % (case_id, status, message),
        encoding="utf-8")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_lines = ["TOOL %s %s" % (TOOL_NAME, TOOL_VERSION),
                 "STATUS %s" % status, "ERROR %s" % message]
    if tb:
        log_lines.append(tb)
    log_path.write_text("\n".join(log_lines) + "\n", encoding="utf-8")
    print("[analyze] FAILED: %s" % message)
    print("[analyze] wrote honest partial result: %s" % out_path)
    return result


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def _load_case(args, warnings):
    case, case_path = {}, None
    if args.case:
        p = Path(args.case)
        case_path = p
        if p.exists():
            try:
                obj = json.loads(p.read_text(encoding="utf-8-sig"))
                case = obj if isinstance(obj, dict) else {}
            except Exception as exc:
                warnings.append("could not parse case.json (%s); continuing with CLI arguments" % exc)
        else:
            warnings.append("case file not found: %s" % p)
    return case, case_path


def _rule_sources(rule_id, primary_effect_name, mode):
    specs = [
        ("resources/test-selection.json", "rule %s" % (rule_id or "n/a")),
        ("resources/effect-sizes.json", primary_effect_name or "effect definitions"),
        ("resources/data-quality-rules.json", "missing/duplicates/outliers/n_accounting"),
        ("resources/chart-selection.md", "figure selection for %s" % mode),
        ("resources/report-template.md", "report skeleton"),
    ]
    out = []
    for rel, locator in specs:
        p = SKILL_ROOT / rel
        if p.exists():
            out.append({
                "role": "rule_resource", "path": rel.replace("\\", "/"),
                "locator": locator, "sha256": sha256_file(p),
            })
    return out


def main(argv=None):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    start = time.time()
    ap = build_parser()
    args = ap.parse_args(argv)
    out_path = Path(args.out)
    report_path = Path(args.report) if args.report else out_path.with_name("report.md")
    log_path = Path(args.log) if args.log else out_path.with_name("run.log")
    warnings = []
    case, case_path = _load_case(args, warnings)
    case_dir = case_path.resolve().parent if case_path else Path.cwd()
    contract = extract_contract(case)
    case_id = _first(args.case_id, case.get("case_id"), case.get("caseId"), case.get("id"),
                     case_path.stem if case_path else None) or "unknown-case"
    spec = case.get("analysis") if isinstance(case.get("analysis"), dict) else {}
    spec = dict(spec)
    for key in ("mode", "outcome", "group", "outcome_b", "x", "y", "cat_a", "cat_b",
                "units", "alpha", "seed", "bootstrap", "permutations", "dedup",
                "dedup_key", "outlier", "question", "design", "data", "sqlite",
                "table", "sql", "example", "example_note", "data_dictionary"):
        if key in case and key not in spec:
            spec[key] = case[key]
    spec_eff = dict(spec)
    if args.dedup:
        spec_eff["dedup"] = args.dedup
    if args.dedup_key:
        spec_eff["dedup_key"] = args.dedup_key
    if args.outlier:
        spec_eff["outlier"] = args.outlier

    input_source = None
    data_dictionary, dd_source = read_data_dictionary(case, case_dir, spec)
    try:
        # ---------------- load data ----------------
        data_path = None
        sqlite_path = None
        if args.data:
            data_path = Path(args.data)
        elif args.sqlite:
            sqlite_path = Path(args.sqlite)
        elif spec.get("sqlite"):
            sqlite_path = resolve_path(spec["sqlite"], case_dir)
        elif spec.get("data"):
            data_path = resolve_path(spec["data"], case_dir)
        elif case:
            found = find_case_data_path(case, case_dir)
            if found is not None:
                if found.suffix.lower() in (".db", ".sqlite", ".sqlite3"):
                    sqlite_path = found
                else:
                    data_path = found
        elif args.case:
            found = find_case_data_path(case, case_dir)
            if found is not None:
                if found.suffix.lower() in (".db", ".sqlite", ".sqlite3"):
                    sqlite_path = found
                else:
                    data_path = found
        if data_path is None and sqlite_path is None:
            raise DataProblem(
                "no data file found. Pass --data/--sqlite (or --case with a material path). "
                "case.json materials: %s" % (case.get("materials") if case else None)
            )
        if sqlite_path is not None:
            if not sqlite_path.exists():
                raise DataProblem("SQLite database not found: %s" % sqlite_path)
            table = _first(args.table, spec.get("table"))
            sql = _first(args.sql, spec.get("sql"))
            rows, columns, input_source, load_warnings = read_sqlite_file(sqlite_path, sql=sql, table=table)
            warnings.extend(load_warnings)
        else:
            if not data_path.exists():
                raise DataProblem("data file not found: %s" % data_path)
            suffix = data_path.suffix.lower()
            if suffix in (".csv", ".tsv"):
                rows, columns, input_source, load_warnings = read_csv_file(data_path)
            elif suffix == ".json":
                rows, columns, input_source, load_warnings = read_json_file(data_path)
            elif suffix in (".db", ".sqlite", ".sqlite3"):
                table = _first(args.table, spec.get("table"))
                sql = _first(args.sql, spec.get("sql"))
                rows, columns, input_source, load_warnings = read_sqlite_file(data_path, sql=sql, table=table)
            else:
                raise DataProblem("unsupported data extension %r (use CSV/TSV/JSON/SQLite)" % data_path.suffix)
            warnings.extend(load_warnings)
        if not rows:
            raise DataProblem("input has zero data rows")
        types = {c: infer_type([r.get(c) for r in rows]) for c in columns}

        # ---------------- resolve mode / roles ----------------
        chosen = choose_mode(args, spec, columns, types, rows)
        mode_prelim = chosen["mode"]
        roles = chosen["roles"]
        notes = list(chosen.get("notes", []))
        if chosen.get("note"):
            notes.append(chosen["note"])
        notes.extend(warnings)

        # ---------------- units / data dictionary ----------------
        units = {}
        if isinstance(data_dictionary, dict):
            dd_cols = data_dictionary.get("columns") if isinstance(data_dictionary.get("columns"), dict) else data_dictionary
            if isinstance(dd_cols, dict):
                for k, v in dd_cols.items():
                    if isinstance(v, dict) and v.get("unit"):
                        units[k] = v["unit"]
        if isinstance(spec.get("units"), dict):
            units.update({k: v for k, v in spec["units"].items() if v})
        for item in (args.units or []):
            if "=" in item:
                k, v = item.split("=", 1)
                units[k.strip()] = v.strip()

        # ---------------- alpha / seed / bootstrap / dedup / outlier ----------------
        alpha = _first(args.alpha, spec.get("alpha"), 0.05)
        alpha = float(alpha)
        if not (0.0 < alpha < 1.0):
            raise DataProblem("alpha must be between 0 and 1; got %r" % alpha)
        seed = int(_first(args.seed, spec.get("seed"), 20261214))
        B = int(_first(args.bootstrap, spec.get("bootstrap"), 2000))
        permutations = int(_first(args.permutations, spec.get("permutations"), 5000))
        spec_eff["alpha"] = alpha
        spec_eff["seed"] = seed
        spec_eff["bootstrap"] = B
        spec_eff["permutations"] = permutations

        # ---------------- prepare / cleaning ----------------
        # Categorical tables repeat exact row combinations by design; do not
        # silently delete those as "duplicates" unless the case asks for it.
        if mode_prelim == "categorical" and "dedup" not in spec_eff:
            spec_eff["dedup"] = "none"
            spec_eff["_suppress_exact_dedup"] = True
        prep = prepare_data(rows, columns, roles, mode_prelim, spec_eff)
        records = prep["records"]
        group_order = prep["group_order"]
        mode = mode_prelim
        if mode_prelim == "paired":
            for rec in records:
                rec["a"] = rec.pop("outcome")
                rec["b"] = rec.pop("outcome_b")
        if mode_prelim == "group":
            if len(group_order) < 2:
                raise DataProblem(
                    "group column %r has fewer than 2 levels after cleaning; cannot compare groups"
                    % roles.get("group"))
            mode = "two_group" if len(group_order) == 2 else "multi_group"
            asked_two = chosen["mode_raw"] in ("two_group", "two_group_independent")
            asked_multi = chosen["mode_raw"] in ("multi_group", "multi_group_independent")
            if asked_two and len(group_order) > 2:
                notes.append("requested two-group test but data have %d groups; switched to multi-group to avoid misuse"
                             % len(group_order))
            if asked_multi and len(group_order) == 2:
                notes.append("requested multi-group test but data have 2 groups; switched to two-group")
        if mode in ("two_group", "multi_group"):
            for g in group_order:
                n_g = sum(1 for r in records if r["group"] == g)
                if n_g < 2:
                    raise DataProblem("group %r has n=%d after cleaning; need at least 2 per group" % (g, n_g))
        if mode in ("two_group", "multi_group", "paired") and len(records) < 3:
            raise DataProblem("too few complete records after cleaning (n=%d)" % len(records))
        if mode == "correlation" and len(records) < 3:
            raise DataProblem("correlation needs at least 3 complete pairs; got %d" % len(records))
        if mode == "categorical" and len(records) < 2:
            raise DataProblem("categorical association needs at least 2 rows; got %d" % len(records))
        if mode == "describe" and not records:
            raise DataProblem("no complete records after cleaning")

        # ---------------- outlier policy and sensitivity records ----------------
        outlier_policy = str(spec_eff.get("outlier", "flag") or "flag").lower()
        if outlier_policy not in ("flag", "exclude", "off"):
            outlier_policy = "flag"
        outlier_mode = "group" if mode in ("two_group", "multi_group") else mode
        primary_records, sensitivity_records, outlier_info = outlier_analysis(
            records, outlier_mode, group_order, outlier_policy, alpha)
        outlier_info["policy"] = outlier_policy

        def valid_records(recs, m):
            if m in ("two_group", "multi_group"):
                return len(recs) >= 3 and all(
                    sum(1 for r in recs if r["group"] == g) >= 2 for g in group_order)
            if m == "paired":
                return len(recs) >= 3
            if m == "correlation":
                return len(recs) >= 3
            if m == "describe":
                return len(recs) >= 2
            return len(recs) >= 2

        if outlier_policy == "exclude" and not valid_records(primary_records, mode):
            primary_records = records
            outlier_info["note"] += " Exclusion would leave too few records; outliers retained."
        if outlier_policy == "flag" and sensitivity_records is not None and not valid_records(sensitivity_records, mode):
            sensitivity_records = None
            outlier_info["note"] += " Sensitivity set too small; sensitivity analysis skipped."

        # ---------------- core analysis ----------------
        outcome_name = roles.get("outcome")
        group_name = roles.get("group")
        unit = units.get(outcome_name) if outcome_name else None
        if mode in ("two_group", "multi_group"):
            if mode == "two_group":
                core = core_two_group(primary_records, group_order, alpha, seed, B, permutations,
                                      outcome_name, group_name, unit)
            else:
                core = core_multi_group(primary_records, group_order, alpha, seed, B, permutations,
                                        outcome_name, group_name, unit)
        elif mode == "paired":
            core = core_paired(primary_records, alpha, seed, B, roles.get("outcome"),
                               roles.get("outcome_b"), units.get(roles.get("outcome")),
                               units.get(roles.get("outcome_b")))
        elif mode == "correlation":
            core = core_correlation(primary_records, alpha, seed, B, roles.get("x"), roles.get("y"),
                                    units.get(roles.get("x")), units.get(roles.get("y")))
        elif mode == "categorical":
            core = core_categorical(primary_records, alpha, seed, B, roles.get("cat_a"), roles.get("cat_b"))
        else:
            core = core_describe(primary_records, alpha, seed, B, outcome_name, unit)

        # ---------------- sensitivity analysis (outliers flagged but retained) ----------------
        sensitivity = {"performed": False}
        if outlier_info.get("total_flagged"):
            sensitivity["flagged_rows"] = outlier_info.get("flagged_rows", [])
            if sensitivity_records is not None:
                try:
                    if mode == "two_group":
                        sc = core_two_group(sensitivity_records, group_order, alpha, seed, B, permutations,
                                            outcome_name, group_name, unit)
                    elif mode == "multi_group":
                        sc = core_multi_group(sensitivity_records, group_order, alpha, seed, B, permutations,
                                              outcome_name, group_name, unit)
                    elif mode == "paired":
                        sc = core_paired(sensitivity_records, alpha, seed, B, roles.get("outcome"),
                                         roles.get("outcome_b"), units.get(roles.get("outcome")),
                                         units.get(roles.get("outcome_b")))
                    elif mode == "correlation":
                        sc = core_correlation(sensitivity_records, alpha, seed, B, roles.get("x"), roles.get("y"),
                                              units.get(roles.get("x")), units.get(roles.get("y")))
                    elif mode == "describe":
                        sc = core_describe(sensitivity_records, alpha, seed, B, outcome_name, unit)
                    else:
                        sc = None
                    if sc is not None:
                        ss = sc["summary"]
                        sensitivity.update({
                            "performed": True,
                            "n": len(sensitivity_records),
                            "by_group": (count_by_group(sensitivity_records)
                                         if mode in ("two_group", "multi_group") else None),
                            "primary_test": ss.get("primary_test"),
                            "p_value": ss.get("p_value"),
                            "significant": ss.get("significant"),
                            "effect": ss.get("effect"),
                            "changed_significance": bool(ss.get("significant") != core["summary"].get("significant")),
                            "changed_effect_band": bool(
                                (ss.get("effect") or {}).get("band") !=
                                (core["summary"].get("effect") or {}).get("band")),
                        })
                        _sens_ids = {id(r) for r in sensitivity_records}
                        sensitivity["excluded_rows"] = [
                            records[i]["_row"] for i in range(len(records))
                            if id(records[i]) not in _sens_ids
                        ]
                except Exception as exc:
                    sensitivity = {"performed": False, "reason": "sensitivity analysis failed: %s" % exc,
                                   "flagged_rows": outlier_info.get("flagged_rows", [])}
            else:
                sensitivity = {"performed": False,
                               "reason": "no valid sensitivity set after excluding flagged rows",
                               "flagged_rows": outlier_info.get("flagged_rows", [])}
        else:
            sensitivity = {"performed": False, "reason": "no observations flagged as outliers"}
        if outlier_policy == "exclude":
            sensitivity = {"performed": False,
                           "reason": "outliers excluded from the primary analysis by policy",
                           "excluded_rows": outlier_info.get("flagged_rows", [])}

        # ---------------- n accounting ----------------
        n_raw = prep["n_raw"]
        n_after = prep["n_after_dedup"]
        n_complete = prep["n_complete"]
        n_analyzed = len(primary_records)
        dedup = prep["dedup"]
        n_accounting = {
            "n_raw": n_raw,
            "n_after_dedup": n_after,
            "n_complete": n_complete,
            "n_analyzed": n_analyzed,
            "steps": [
                {"step": "raw_rows", "n": n_raw, "removed": 0,
                 "detail": "rows read from %s" % ("SQLite" if input_source.get("kind") == "sqlite" else input_source.get("kind"))},
                {"step": "duplicates_removed", "n": n_after, "removed": n_raw - n_after,
                 "detail": "policy=%s; exact duplicate rows=%d" % (dedup.get("policy"), len(dedup.get("exact_duplicate_rows", [])))},
                {"step": "missing_required_listwise", "n": n_complete, "removed": n_after - n_complete,
                 "detail": "rows with missing/invalid required fields excluded and counted"},
                {"step": "outlier_policy", "n": n_analyzed, "removed": n_complete - n_analyzed,
                 "detail": "policy=%s; flagged=%d" % (outlier_policy, outlier_info.get("total_flagged", 0))},
            ],
            "by_group": (count_by_group(primary_records) if mode in ("two_group", "multi_group") else None),
            "n_pairs": (n_analyzed if mode == "paired" else None),
            "note": "n_analyzed is the number actually used by the primary test; sensitivity and descriptive tables may use different n as labelled.",
        }

        if mode in ("two_group", "multi_group"):
            unit_roles = {outcome_name: units.get(outcome_name)}
        elif mode == "paired":
            unit_roles = {roles.get("outcome"): units.get(roles.get("outcome")),
                          roles.get("outcome_b"): units.get(roles.get("outcome_b"))}
        elif mode == "correlation":
            unit_roles = {roles.get("x"): units.get(roles.get("x")),
                          roles.get("y"): units.get(roles.get("y"))}
        elif mode == "describe":
            unit_roles = {outcome_name: units.get(outcome_name)}
        else:
            unit_roles = {}

        cleaning_summary = {
            "input": {k: v for k, v in input_source.items() if k not in ("rows", "columns")},
            "rows": input_source.get("rows"),
            "columns": columns,
            "data_dictionary": data_dictionary,
            "field_types": prep["types"],
            "units": unit_roles,
            "missing": prep["missing"],
            "duplicates": prep["dedup"],
            "outliers": outlier_info,
            "n_accounting": n_accounting,
        }

        # ---------------- assumptions / selection for interpretation context ----------------
        selection = core["hypothesis_tests"].get("selection", {})
        rule_id = selection.get("rule_id")
        assumption_checks = core["assumption_checks"]
        if mode in ("two_group", "multi_group"):
            extra_caveats = [
                "检验选择依据：" + selection.get("reason", ""),
                "主检验对应的前提检查：正态性=%s，方差齐性=%s。" % (
                    assumption_checks.get("normality_status"),
                    assumption_checks.get("homogeneity_status")),
            ]
        else:
            extra_caveats = ["检验选择依据：" + selection.get("reason", "")] if selection.get("reason") else []

        design = spec.get("design") or (
            "independent groups (assumed)" if mode in ("two_group", "multi_group")
            else "paired" if mode == "paired"
            else "observational association" if mode in ("correlation", "categorical")
            else "descriptive")
        question = _first(args.question, spec.get("question"), case.get("question"),
                          case.get("title")) or "请结合数据字典填写研究问题；本结果仅作统计描述与检验。"

        # ---------------- interpretation ----------------
        inter_ctx = {
            "alpha": alpha,
            "unit": unit,
            "outcome_name": outcome_name,
            "group_name": group_name,
            "name_a": roles.get("outcome"),
            "name_b": roles.get("outcome_b"),
            "x_name": roles.get("x"),
            "y_name": roles.get("y"),
            "cat_a_name": roles.get("cat_a"),
            "cat_b_name": roles.get("cat_b"),
            "cleaning_summary": cleaning_summary,
            "sensitivity": sensitivity,
            "question": question,
            "spec": spec_eff,
        }
        interpretation = build_interpretation(core, inter_ctx)

        # ---------------- figure plan ----------------
        figure_plan = build_figure_plan(mode, inter_ctx)

        # ---------------- uncertainty ----------------
        uncertainty = []
        def add_unc(code, detail, severity="info"):
            if not any(u.get("code") == code and u.get("detail") == detail for u in uncertainty):
                uncertainty.append({"code": code, "detail": detail, "severity": severity})

        missing = prep["missing"]
        if missing["rows_excluded_listwise"]:
            add_unc("listwise_missing",
                    "%d row(s) were excluded because a required field was missing or invalid; n dropped from %d to %d. Counts by column: %s"
                    % (missing["rows_excluded_listwise"], n_after, n_complete,
                       json.dumps({k: v for k, v in missing["counts_by_column_after_dedup"].items() if v}, ensure_ascii=False)),
                    "medium")
        if dedup.get("rows_removed"):
            add_unc("duplicate_rows_removed",
                    "%d duplicate row(s) removed (policy=%s); removed row numbers: %s"
                    % (dedup["rows_removed"], dedup.get("policy"),
                       dedup.get("removed_row_numbers")), "medium")
        elif dedup.get("exact_duplicate_rows"):
            add_unc("duplicates_detected_not_removed",
                    "%d exact duplicate row(s) detected but policy=%s kept them"
                    % (len(dedup["exact_duplicate_rows"]), dedup.get("policy")), "medium")
        inv = {k: v for k, v in missing.get("invalid_numeric_by_column", {}).items() if v}
        if inv:
            add_unc("invalid_numeric_values",
                    "Non-numeric/NaN values were treated as missing (not as 0): %s"
                    % json.dumps(inv, ensure_ascii=False), "medium")
        if outlier_info.get("total_flagged"):
            add_unc("outliers_flagged",
                    "%d row(s) flagged by IQR/modified-z (rows: %s); policy=%s. Flagging is not proof of measurement error."
                    % (outlier_info["total_flagged"],
                       outlier_info.get("flagged_rows"), outlier_policy), "medium")
        for g in group_order:
            if sum(1 for r in primary_records if r.get("group") == g) < 8:
                add_unc("small_group_n",
                        "Group %r has n=%d (<8); normality is not testable and estimates are imprecise."
                        % (g, sum(1 for r in primary_records if r.get("group") == g)), "medium")
        if mode in ("paired", "correlation", "describe") and n_analyzed < 20:
            add_unc("small_sample", "Analyzed n=%d (<20); confidence intervals may be wide." % n_analyzed, "medium")
        for col, u in unit_roles.items():
            if not u:
                add_unc("unit_unspecified",
                        "No unit found for column %r; reported numbers are in raw units and must be confirmed."
                        % col, "medium")
        for e in assumption_checks.get("normality", []):
            if e.get("verdict") == "not_testable":
                add_unc("normality_not_testable",
                        "%s: %s" % (e.get("label"), e.get("reason")), "medium")
            elif e.get("verdict") == "violates_normality":
                add_unc("assumption_violated",
                        "Normality rejected for %s (p=%s); primary test is the conservative/nonparametric choice."
                        % (e.get("label"), fmt_p(e.get("p_value"))), "medium")
        hom = assumption_checks.get("homogeneity", {})
        if hom.get("applicable") and hom.get("verdict") == "violates_homogeneity":
            add_unc("assumption_violated",
                    "Variance homogeneity rejected (Levene p=%s); use Welch-type or nonparametric inference."
                    % fmt_p(hom.get("p_value")), "medium")
        if sensitivity.get("performed") and sensitivity.get("changed_significance"):
            add_unc("outlier_sensitivity_changes_conclusion",
                    "Excluding flagged outliers changes the significance conclusion (primary p=%s vs sensitivity p=%s); both versions must be reported."
                    % (fmt_p(core["summary"].get("p_value")), fmt_p(sensitivity.get("p_value"))),
                    "high")
        if mode == "categorical_association" and assumption_checks.get("categorical_assumptions", {}).get("expected_counts", {}).get("warning"):
            add_unc("sparse_contingency_table",
                    "At least one expected count is <5 (min=%s); chi-square approximation may be unreliable; 2x2 uses Fisher exact as primary."
                    % assumption_checks["categorical_assumptions"]["expected_counts"].get("min_expected"),
                    "medium")
        if B <= 0:
            add_unc("bootstrap_disabled", "Bootstrap CIs were disabled (--bootstrap 0); standardized effect CIs are null.", "medium")
        add_unc("normality_test_method",
                "Normality is tested with the pure-standard-library D'Agostino-Pearson K2 (n>=8). If SciPy is available, cross-check with Shapiro-Wilk; do not silently swap tests.",
                "info")
        if example_label := _first(args.example_label, (case.get("example_note") if case.get("example") else None)):
            add_unc("example_synthetic_data", example_label, "info")
        for note in notes:
            add_unc("processing_note", note, "info")

        # ---------------- sources ----------------
        sources = []
        if case_path and case_path.exists():
            sources.append({"role": "case", "path": str(args.case), "sha256": sha256_file(case_path),
                            "case_id": case_id})
        src = dict(input_source)
        src["role"] = "input_data"
        sources.append(src)
        if dd_source:
            dd_entry = dict(dd_source)
            dd_entry["role"] = "data_dictionary"
            sources.append(dd_entry)
        if selection.get("rule_id"):
            sources.extend(_rule_sources(selection.get("rule_id"),
                                         (core.get("effect_sizes", {}).get("primary") or {}).get("name"),
                                         mode))

        # ---------------- change log ----------------
        change_log = [
            {"action": "load_data", "detail": "read %s (%d rows, %d columns)" % (
                input_source.get("path"), input_source.get("rows"), len(columns))},
            {"action": "deduplicate", "detail": "policy=%s; exact duplicate rows=%d; removed=%d; row numbers=%s" % (
                dedup.get("policy"), len(dedup.get("exact_duplicate_rows", [])),
                dedup.get("rows_removed", 0), dedup.get("removed_row_numbers", []))},
            {"action": "missing_handling", "detail": "listwise deletion of missing/invalid required fields: %d row(s); n=%d -> %d" % (
                missing["rows_excluded_listwise"], n_after, n_complete)},
            {"action": "outlier_policy", "detail": "policy=%s; flagged=%d row(s); primary n=%d" % (
                outlier_policy, outlier_info.get("total_flagged", 0), n_analyzed)},
            {"action": "assumptions", "detail": "normality=%s; homogeneity=%s (alpha=%s)" % (
                assumption_checks.get("normality_status"), assumption_checks.get("homogeneity_status"), alpha)},
            {"action": "test_selection", "detail": "rule %s; primary=%s" % (
                selection.get("rule_id"), core["hypothesis_tests"].get("primary", {}).get("test"))},
            {"action": "effect_and_ci", "detail": "primary effect=%s with 95%% CI; standard-library D'Agostino-Pearson normality, bootstrap seed=%s B=%s" % (
                (core.get("effect_sizes", {}).get("primary") or {}).get("name"), seed, B)},
            {"action": "multiplicity", "detail": (
                "Holm over %d pairwise tests (Bonferroni and BH-FDR also reported)" % len(core["multiple_comparison"].get("tests", []))
                if core.get("multiple_comparison", {}).get("applied")
                else "not applied: single pre-specified test")},
            {"action": "interpretation", "detail": "p, effect size, 95% CI, n and assumptions reported together; no proof/causality wording; limitations listed"},
            {"action": "not_done", "detail": "no sample-size/power calculation, no causal design adjustment, no correction for unspecified secondary outcomes"},
        ]
        for note in notes:
            change_log.append({"action": "processing_note", "detail": note})

        # ---------------- reproducibility and result ----------------
        repro = _base_repro(args, input_source)
        repro.update({"seed": seed, "bootstrap": B, "permutations": permutations,
                      "alpha": alpha, "statkit_version": sk.__version__,
                      "command": " ".join(sys.argv)})
        result = {
            "case_id": case_id,
            "status": "ok",
            "tool": {"name": TOOL_NAME, "version": TOOL_VERSION, "statkit_version": sk.__version__},
            "analysis": {
                "mode": mode, "mode_requested": chosen["mode_raw"],
                "design": design, "question": question,
                "outcome": outcome_name, "group": group_name,
                "outcome_b": roles.get("outcome_b"), "x": roles.get("x"), "y": roles.get("y"),
                "cat_a": roles.get("cat_a"), "cat_b": roles.get("cat_b"),
                "unit": unit, "alpha": alpha, "seed": seed,
                "bootstrap": B, "permutations": permutations,
                "example": bool(_first(args.example_label, (case.get("example_note") if case.get("example") else None))),
            },
            "cleaning_summary": cleaning_summary,
            "descriptive_stats": core["descriptive_stats"],
            "assumption_checks": core["assumption_checks"],
            "hypothesis_tests": core["hypothesis_tests"],
            "effect_sizes": core["effect_sizes"],
            "confidence_intervals": core["confidence_intervals"],
            "multiple_comparison": core["multiple_comparison"],
            "interpretation": interpretation,
            "figure_plan": figure_plan,
            "sensitivity": sensitivity,
            "n_accounting": n_accounting,
            "analysis_summary": core["summary"],
            "sources": sources,
            "uncertainty": uncertainty,
            "change_log": change_log,
            "reproducibility": repro,
            "output_contract": contract,
        }
        example_label = _first(args.example_label, (case.get("example_note") if case.get("example") else None))
        if example_label:
            result["example"] = True
            result["example_note"] = example_label

        # ---------------- contract fields ----------------
        contract_status = fill_contract(result, contract)
        result["contract_field_status"] = contract_status
        unresolved = [f for f, st in contract_status.items() if st == "unresolved"]
        if unresolved:
            result["status"] = "partial"
            add_unc("contract_field_unresolved",
                    "output_contract field(s) could not be mapped automatically: %s. Set them manually from the analysis sections and record the change."
                    % ", ".join(unresolved), "high")
            change_log.append({"action": "contract", "detail": "unresolved contract fields: %s" % ", ".join(unresolved)})
            result["change_log"] = change_log
        else:
            change_log.append({"action": "contract", "detail": "all %d output_contract field(s) present/mapped" % len(contract)})
            result["change_log"] = change_log

        # ---------------- write ----------------
        out_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        report_path.write_text(build_report(result, example_label), encoding="utf-8")

        # ---------------- log ----------------
        s = core["summary"]
        log_lines = [
            "TOOL %s %s (statkit %s)" % (TOOL_NAME, TOOL_VERSION, sk.__version__),
            "COMMAND %s" % " ".join(sys.argv),
            "CASE %s" % case_id,
            "INPUT %s rows=%s sha256=%s" % (input_source.get("path"), input_source.get("rows"),
                                            input_source.get("sha256")),
            "MODE %s (requested=%s)" % (mode, chosen["mode_raw"]),
            "N raw=%s after_dedup=%s complete=%s analyzed=%s" % (n_raw, n_after, n_complete, n_analyzed),
            "DUPLICATES policy=%s removed=%s" % (dedup.get("policy"), dedup.get("rows_removed")),
            "MISSING excluded_listwise=%s" % missing["rows_excluded_listwise"],
            "OUTLIERS policy=%s flagged=%s" % (outlier_policy, outlier_info.get("total_flagged", 0)),
            "ASSUMPTIONS normality=%s homogeneity=%s" % (
                assumption_checks.get("normality_status"), assumption_checks.get("homogeneity_status")),
            "SELECTED %s (rule %s)" % (s.get("primary_test"), selection.get("rule_id")),
            "PRIMARY statistic=%s df=%s p=%s significant=%s" % (
                s.get("statistic"), s.get("df") if s.get("df") is not None else
                ("%s,%s" % (s.get("df1"), s.get("df2"))), s.get("p_value"), s.get("significant")),
            "EFFECT %s" % json.dumps(s.get("effect"), ensure_ascii=False),
            "RESULT status=%s contract_unresolved=%s" % (result["status"], unresolved),
            "OUTPUT result=%s report=%s" % (out_path, report_path),
        ]
        if sensitivity.get("performed"):
            log_lines.append("SENSITIVITY n=%s p=%s significant=%s changed=%s" % (
                sensitivity.get("n"), sensitivity.get("p_value"),
                sensitivity.get("significant"), sensitivity.get("changed_significance")))
        log_lines.append("ELAPSED_SEC %.3f" % (time.time() - start))
        log_path.write_text("\n".join(log_lines) + "\n", encoding="utf-8")

        # console summary (the "print statistics" requirement)
        if not args.quiet:
            print("[analyze] case=%s mode=%s n=%d (raw %d -> dedup %d -> complete %d -> analyzed %d)" % (
                case_id, mode, n_analyzed, n_raw, n_after, n_complete, n_analyzed))
            print("[analyze] groups=%s" % (json.dumps(s.get("n_by_group"), ensure_ascii=False)
                                           if s.get("n_by_group") else s.get("n")))
            print("[analyze] assumptions: normality=%s homogeneity=%s" % (
                assumption_checks.get("normality_status"), assumption_checks.get("homogeneity_status")))
            print("[analyze] selected: %s (rule %s) statistic=%s df=%s p=%s" % (
                s.get("primary_test"), selection.get("rule_id"), s.get("statistic"),
                s.get("df") if s.get("df") is not None else
                ("%s,%s" % (s.get("df1"), s.get("df2"))), s.get("p_value")))
            print("[analyze] effect: %s" % json.dumps(s.get("effect"), ensure_ascii=False))
            if sensitivity.get("performed"):
                print("[analyze] sensitivity excluding outliers: n=%s p=%s significant=%s" % (
                    sensitivity.get("n"), sensitivity.get("p_value"), sensitivity.get("significant")))
            print("[analyze] status=%s contract_unresolved=%s" % (result["status"], unresolved))
            print("[analyze] wrote %s, %s, %s" % (out_path, report_path, log_path))
        return 0

    except DataProblem as exc:
        input_source = input_source or {}
        write_failure(out_path, report_path, log_path, case_id, "partial", str(exc), contract,
                      args, input_source=input_source)
        return 2
    except Exception as exc:  # noqa: BLE001 - always leave an honest artifact
        input_source = input_source or {}
        write_failure(out_path, report_path, log_path, case_id, "unreadable",
                      "unexpected error: %s" % exc, contract, args,
                      tb=traceback.format_exc(), input_source=input_source)
        return 2


if __name__ == "__main__":
    sys.exit(main())



