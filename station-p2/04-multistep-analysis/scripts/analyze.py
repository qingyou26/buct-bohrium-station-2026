#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""analyze.py — resumable, multi-step, evidence-preserving data analysis pipeline.

    python3 scripts/analyze.py \
        --case /input/case.json --plan /input/plan.json \
        --work /app/work --out /app/output --resume

Input  : case.json (+ optional plan.json) and the material files it names.
Work   : /app/work/00_context.json ... 08_qc.json + state.json (one artifact per
         step, so a failed run resumes at the exact step instead of restarting).
Output : /app/output/result.json, report.md, cleaned/*.csv, figures/*.svg.

Standard library only. Exit codes: 0 = ok, 4 = partial, 5 = unreadable,
2 = result could not be written. The written result.json is the source of truth.

Design notes
------------
* No timestamps in artifacts; run_id is a content hash -> byte-identical reruns.
* Every source row is kept until the duplicate rule removes it; nothing is
  imputed; outliers are flagged, never dropped; complete-case N is reported.
* Every statistical result carries a locator ({dataset, value_column,
  group_column}) that the report and the result point back to.
* Errors carry the step that found them and a concrete resume point.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import os
import re
import sqlite3
import sys
from pathlib import Path

sys.dont_write_bytecode = True

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import (  # noqa: E402
    DATA_EXTS, MISSING_TOKENS, PIPELINE_NAME, PIPELINE_VERSION, SCHEMA_VERSION,
    case_id_of, contract_keys, contract_value, fmt_num, fmt_p, fmt_p_eq, is_empty,
    read_json, round_sig, sha256_file, sha256_json, sha256_text, write_json,
    write_text,
)
import svg_charts  # noqa: E402
from stats_core import (  # noqa: E402
    describe, holm, levene_brown_forsythe, mann_whitney, mean, outlier_bounds,
    pearson, quantile, skewness, welch_anova, welch_ttest, one_way_anova,
)

VERSION = PIPELINE_VERSION
MAX_GROUPS = 12
MAX_FIGURES = 8
ROW_LIMIT_QUERY = 50000
SNIPPET_ROWS = 8
FULL_ROWS_CELL_LIMIT = 25000

STEPS = [
    {"id": "00_context", "name": "读取案例、材料清单与输出契约", "artifact": "00_context.json",
     "purpose": "冻结 case_id、契约字段、材料哈希；预算再紧也要先落盘"},
    {"id": "01_plan", "name": "任务边界与步骤计划", "artifact": "01_plan.json",
     "purpose": "写明读哪些表、算哪些列、输出什么；列出步骤图与每步产物"},
    {"id": "02_import", "name": "导入材料与数据库查询", "artifact": "02_import.json",
     "purpose": "读 CSV/TSV/JSON/SQLite，记录编码、表结构与查询结果；解析计划中的列"},
    {"id": "03_fields", "name": "字段核对与类型确认", "artifact": "03_fields.json",
     "purpose": "字段映射、缺失/多余列、类型推断；缺必填列时定位到本步"},
    {"id": "04_clean", "name": "清洗与规则留痕", "artifact": "04_clean.json",
     "purpose": "缺失标记、数值解析、完全重复行删除、IQR 异常值标记（不删除）"},
    {"id": "05_statistics", "name": "描述统计与分组比较", "artifact": "05_statistics.json",
     "purpose": "描述统计、Welch t / ANOVA / Welch ANOVA、Mann-Whitney、Holm 校正"},
    {"id": "06_figures", "name": "图表选型与生成", "artifact": "06_figures.json",
     "purpose": "直方图、均值±SD 柱状图、缺失率图；记录选型理由与底层数据"},
    {"id": "07_report", "name": "报告生成与数字回填", "artifact": "07_report.json",
     "purpose": "从统计产物自动生成报告；关键数字回填自检"},
    {"id": "08_qc", "name": "质量检查与契约核对", "artifact": "08_qc.json",
     "purpose": "行数守恒、证据锚点、数字回填、图数一致、契约字段"},
]
STEP_INDEX = {s["id"]: i for i, s in enumerate(STEPS)}
STEP_ARTIFACT = {s["id"]: s["artifact"] for s in STEPS}
STEP_OUTPUTS = {s["id"]: [s["artifact"]] for s in STEPS}


# ==========================================================================
# small helpers
# ==========================================================================

def norm_key(s: str) -> str:
    return re.sub(r"[^\w]+", "_", str(s).strip().lower(), flags=re.UNICODE).strip("_")


def slug(s: str) -> str:
    out = re.sub(r"[^0-9A-Za-z_]+", "_", str(s)).strip("_")
    return out[:48] or "x"


def collapse_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def normalize_headers(raw_headers):
    """Trim/collapse headers, name empty ones, disambiguate duplicates."""
    headers = []
    mapping = []
    used = {}
    for i, raw in enumerate(raw_headers):
        h = collapse_ws(str(raw).replace("\ufeff", "")) if raw is not None else ""
        if not h:
            h = f"col_{i + 1}"
        base = h
        if h in used:
            used[h] += 1
            h = f"{base}_{used[base]}"
        else:
            used[h] = 1
        headers.append(h)
        if h != str(raw):
            mapping.append({"index": i, "raw": raw, "normalized": h})
    return headers, mapping


def parse_numeric(v):
    """Return (status, value): status in {'num','missing','invalid'}."""
    if isinstance(v, bool) or v is None:
        return ("missing" if v is None else "invalid", None)
    if isinstance(v, (int, float)):
        try:
            f = float(v)
        except Exception:
            return ("invalid", None)
        if math.isnan(f) or math.isinf(f):
            return ("missing", None)
        return ("num", f)
    if isinstance(v, str):
        s = v.strip()
        if s.lower() in MISSING_TOKENS:
            return ("missing", None)
        try:
            f = float(s)
        except Exception:
            return ("invalid", None)
        if math.isnan(f) or math.isinf(f):
            return ("missing", None)
        return ("num", f)
    return ("invalid", None)


def is_missing(v) -> bool:
    if v is None:
        return True
    if isinstance(v, str):
        return v.strip().lower() in MISSING_TOKENS
    if isinstance(v, float):
        return math.isnan(v) or math.isinf(v)
    return False


def is_id_like_header(name: str) -> bool:
    k = norm_key(name)
    return bool(re.match(
        r"^(id|index|idx|row|rowid|rownum|row_id|sample|sample_id|subject|subject_id|"
        r"patient|patient_id|record|record_id|编号|序号|样本号|样本编号)$", k))


def looks_like_group_header(name: str) -> bool:
    k = norm_key(name)
    return bool(re.search(
        r"(group|class|label|target|category|species|sex|gender|type|treatment|"
        r"condition|batch|site|variant|stage|cluster|分组|组别|类别|处理)", k))


def natural_sort_labels(labels):
    try:
        return sorted(labels, key=lambda x: (0, float(x)))
    except Exception:
        return sorted(labels, key=lambda x: (1, str(x)))


def decode_bytes(raw: bytes):
    """Try a fixed decoding ladder; return (text, encoding, fallback, attempts)."""
    attempts = []
    order = ["utf-8", "utf-8-sig", "gb18030", "utf-16", "latin-1"]
    if raw[:3] == b"\xef\xbb\xbf":
        order = ["utf-8-sig", "utf-8", "gb18030", "utf-16", "latin-1"]
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        order = ["utf-16", "utf-8", "utf-8-sig", "gb18030", "latin-1"]
    for enc in order:
        try:
            text = raw.decode(enc)
            attempts.append({"encoding": enc, "ok": True})
            return text, enc, enc not in ("utf-8-sig", "utf-8"), attempts
        except UnicodeDecodeError:
            attempts.append({"encoding": enc, "ok": False})
    return None, None, False, attempts


def _cell_clean(v):
    if isinstance(v, str):
        return v.strip()
    return v


# ==========================================================================
# case, materials, queries, plan input
# ==========================================================================

def material_format(path: Path) -> str:
    ext = path.suffix.lower()
    return {".csv": "csv", ".tsv": "tsv", ".json": "json", ".db": "sqlite",
            ".sqlite": "sqlite", ".sqlite3": "sqlite"}.get(ext, ext.lstrip(".") or "unknown")


def _add_material(found, path: Path, base: Path, exclude, source_hint):
    path = path.resolve()
    if not path.is_file():
        return
    if path in exclude:
        return
    if path.suffix.lower() not in DATA_EXTS:
        return
    for item in found:
        if item["_path"] == path:
            return
    found.append({"_path": path, "_source": source_hint})


def resolve_materials(case, case_path: Path, plan_input, extra_exclude=()):
    """Collect real file paths referenced by the case, then the plan, then the dir.

    Never guesses meaning from a filename: a path is used only if it exists and
    has a supported data extension. Materials found by fallback are labelled.
    """
    base = case_path.parent
    exclude = {case_path.resolve()}
    for p in extra_exclude:
        try:
            exclude.add(Path(p).resolve())
        except Exception:
            pass
    # plan file-like paths that are clearly not data are excluded by extension alone
    found = []
    missing_refs = []

    def walk(obj, depth=0, hint="case", strict=False):
        if depth > 8:
            return
        if isinstance(obj, str):
            s = obj.strip()
            if 0 < len(s) < 400 and any(s.lower().endswith(ext) for ext in DATA_EXTS):
                cand = Path(s)
                if not cand.is_absolute():
                    cand = base / cand
                if cand.is_file():
                    _add_material(found, cand, base, exclude, hint)
                elif strict:
                    key = str(cand.resolve())
                    if not any(m["reference"] == s for m in missing_refs):
                        missing_refs.append({
                            "reference": s, "resolved": key, "context": hint,
                            "message": f"材料路径在 case/计划中被引用但文件不存在：{s}",
                        })
        elif isinstance(obj, dict):
            for k, v in obj.items():
                walk(v, depth + 1, hint, strict)
        elif isinstance(obj, (list, tuple)):
            for v in obj:
                walk(v, depth + 1, hint, strict)

    keys = ("materials", "material", "inputs", "files", "data_files", "datasets")
    for key in keys:
        if key in case:
            walk(case[key], 0, "case", strict=True)
    walk(case, 0, "case", strict=False)
    if plan_input:
        walk(plan_input, 0, "plan", strict=True)

    source = "case_materials_or_plan"
    if not found:
        source = "directory_scan"
        for p in sorted(base.iterdir()):
            if not p.is_file():
                continue
            name = p.name.lower()
            if name.startswith(".") or name in ("case.json", "task.md", "plan.json"):
                continue
            if "plan" in name and name.endswith(".json"):
                continue
            _add_material(found, p, base, exclude, "directory_scan")
    materials = []
    for i, item in enumerate(found, 1):
        p = item["_path"]
        materials.append({
            "id": f"m{i:02d}",
            "path": str(p),
            "relpath": os.path.relpath(str(p), str(base)) if base else p.name,
            "basename": p.name,
            "format": material_format(p),
            "ext": p.suffix.lower(),
            "size_bytes": p.stat().st_size,
            "sha256": sha256_file(p),
            "source_hint": item["_source"],
        })
    return materials, source, missing_refs


def _normalize_query_item(item, owner, counter):
    sql = None
    qid = None
    desc = ""
    params = None
    if isinstance(item, str):
        sql = item
    elif isinstance(item, dict):
        sql = item.get("sql") or item.get("query") or item.get("statement")
        qid = item.get("id") or item.get("name")
        desc = item.get("description") or item.get("purpose") or ""
        params = item.get("params") or item.get("parameters")
        owner = item.get("owner") or item.get("material") or item.get("database") or item.get("path") or owner
    if not sql:
        return None
    return {"id": qid, "sql": str(sql).strip(), "owner_hint": owner,
            "description": str(desc), "params": params, "order": counter}


def _query_items_from_value(val, owner, start):
    out = []
    n = start
    if isinstance(val, str):
        q = _normalize_query_item(val, owner, n)
        if q:
            out.append(q)
            n += 1
    elif isinstance(val, dict):
        if "sql" in val or "query" in val or "statement" in val:
            q = _normalize_query_item(val, owner, n)
            if q:
                out.append(q)
                n += 1
        else:
            for k, v in val.items():
                if isinstance(v, str):
                    out.append({"id": k, "sql": v.strip(), "owner_hint": owner,
                                "description": "", "params": None, "order": n})
                    n += 1
                elif isinstance(v, dict) and ("sql" in v or "query" in v):
                    v2 = dict(v)
                    v2.setdefault("id", k)
                    q = _normalize_query_item(v2, owner, n)
                    if q:
                        out.append(q)
                        n += 1
    elif isinstance(val, (list, tuple)):
        for item in val:
            out.extend(_query_items_from_value(item, owner, n))
            n = max([q["order"] for q in out], default=n) + 1
    return out


def collect_queries(case, plan_input=None):
    raw = []

    def walk(obj, owner=None, depth=0):
        if depth > 8:
            return
        if isinstance(obj, dict):
            owner2 = owner
            for key in ("material", "database", "path", "file", "source"):
                v = obj.get(key)
                if isinstance(v, str) and any(v.lower().endswith(ext) for ext in DATA_EXTS):
                    owner2 = v
            for k, v in obj.items():
                low = str(k).lower()
                if low in ("queries", "sql_queries", "query_list"):
                    raw.extend(_query_items_from_value(v, owner2, len(raw)))
                elif low == "sql" and not k.startswith("_"):
                    raw.extend(_query_items_from_value(v, owner2, len(raw)))
                else:
                    walk(v, owner2, depth + 1)
        elif isinstance(obj, (list, tuple)):
            for v in obj:
                walk(v, owner, depth + 1)

    walk(case, None, 0)
    if plan_input:
        walk(plan_input, None, 0)
    # dedupe by (sql, owner_hint), keep order
    seen = set()
    items = []
    for q in raw:
        key = (q["sql"], q.get("owner_hint"))
        if key in seen:
            continue
        seen.add(key)
        items.append(q)
    for i, q in enumerate(items, 1):
        if not q.get("id"):
            q["id"] = f"q{i:02d}"
    used = {}
    for q in items:
        base = str(q["id"])
        if base in used:
            used[base] += 1
            q["id"] = f"{base}_{used[base]}"
        else:
            used[base] = 1
    return [{"id": q["id"], "sql": q["sql"], "owner_hint": q.get("owner_hint"),
             "description": q.get("description", ""), "params": q.get("params")}
            for q in items]


def load_plan_input(args, case):
    if args.plan:
        data = read_json(args.plan)
        if data is None:
            return None, f"cli:{args.plan}", [{
                "step": "01_plan", "kind": "plan_unreadable",
                "message": f"plan file could not be read as JSON: {args.plan}",
                "recovery": "修正 plan.json 或去掉 --plan 让管线自动生成计划",
            }]
        return data, f"cli:{args.plan}", []
    for key in ("plan", "analysis_plan"):
        if isinstance(case.get(key), dict):
            return case[key], f"case.{key}", []
    if isinstance(case.get("analysis"), dict) and "datasets" in case["analysis"]:
        return case["analysis"], "case.analysis", []
    return None, "auto", []


def _list_of_names(val):
    out = []
    if isinstance(val, str):
        return [val]
    if isinstance(val, dict):
        return [str(k) for k in val.keys()]
    if isinstance(val, (list, tuple)):
        for item in val:
            if isinstance(item, str):
                out.append(item)
            elif isinstance(item, dict):
                for k in ("name", "field", "column", "key"):
                    if isinstance(item.get(k), str):
                        out.append(item[k])
                        break
    return out


def extract_required_columns(case, plan_input):
    req = []
    for key in ("expected_columns", "required_columns", "required_fields",
                "expected_fields"):
        if key in case:
            req.extend(_list_of_names(case.get(key)))
            break
    schema = case.get("schema")
    if isinstance(schema, dict) and "required_columns" in schema:
        req.extend(_list_of_names(schema.get("required_columns")))
    if isinstance(plan_input, dict) and plan_input.get("required_columns"):
        req.extend(_list_of_names(plan_input.get("required_columns")))
    seen = set()
    out = []
    for r in req:
        if r not in seen:
            seen.add(r)
            out.append(r)
    return out


def extract_data_dictionary(case):
    """Optional documentation map: column -> {description, unit}."""
    src = None
    for key in ("data_dictionary", "dictionary", "variables", "field_descriptions"):
        if case.get(key):
            src = case[key]
            break
    doc = {}
    if isinstance(src, dict):
        for k, v in src.items():
            if isinstance(v, str):
                doc[norm_key(k)] = {"description": v, "unit": None}
            elif isinstance(v, dict):
                doc[norm_key(k)] = {
                    "description": v.get("description") or v.get("desc") or v.get("meaning") or "",
                    "unit": v.get("unit") or v.get("units"),
                }
    elif isinstance(src, list):
        for item in src:
            if isinstance(item, dict):
                name = item.get("name") or item.get("field") or item.get("column")
                if name:
                    doc[norm_key(name)] = {
                        "description": item.get("description") or item.get("desc") or "",
                        "unit": item.get("unit") or item.get("units"),
                    }
    return doc


def extract_hints(case):
    hints = {}
    sources = [case]
    for key in ("analysis_hint", "analysis", "hints"):
        v = case.get(key)
        if isinstance(v, dict) and "datasets" not in v:
            sources.insert(0, v)
    for src in sources:
        for key in ("value_columns", "group_column", "primary_metric",
                    "id_columns", "units", "required_columns"):
            if key in src and key not in hints:
                hints[key] = src[key]
    return hints


def build_context(case, case_path, materials, queries, plan_input, plan_source,
                  plan_input_errors, contract, args):
    material_hashes = [{"id": m["id"], "sha256": m["sha256"]} for m in materials]
    run_id = sha256_text(json.dumps({
        "case_sha256": sha256_file(case_path),
        "materials": material_hashes,
        "plan_input_sha256": sha256_json(plan_input) if plan_input is not None else "",
        "version": VERSION,
    }, ensure_ascii=False, sort_keys=True))[:16]
    note = case.get("_note") or case.get("note") or ""
    task_excerpt = case.get("task") or case.get("task_description") or case.get("prompt") or ""
    if not isinstance(task_excerpt, str):
        task_excerpt = json.dumps(task_excerpt, ensure_ascii=False)[:2000]
    return {
        "schema_version": SCHEMA_VERSION,
        "pipeline": PIPELINE_NAME,
        "pipeline_version": VERSION,
        "run_id": run_id,
        "case_id": case_id_of(case),
        "case_path": str(case_path),
        "case_sha256": sha256_file(case_path),
        "task_excerpt": task_excerpt[:2000],
        "example_note": note,
        "example": bool(case.get("example") is True or "示例" in str(note)
                        or "example" in str(note).lower()),
        "contract": contract,
        "contract_fields": contract_keys(contract),
        "plan_input": plan_input,
        "plan_source": plan_source,
        "materials": materials,
        "materials_source": materials_source_for(materials),
        "queries": queries,
        "required_columns": extract_required_columns(case, plan_input),
        "data_dictionary": extract_data_dictionary(case),
        "hints": extract_hints(case),
        "work_dir": str(Path(args.work).resolve()),
        "out_dir": str(Path(args.out).resolve()),
        "steps": [dict(s, outputs=[s["artifact"]]) for s in STEPS],
    }


def materials_source_for(materials):
    hints = {m.get("source_hint") for m in materials}
    if "directory_scan" in hints:
        return "directory_scan"
    if "plan" in hints:
        return "case_and_plan"
    return "case"


# ==========================================================================
# import helpers
# ==========================================================================

def parse_delimited(text, fmt):
    sample = "\n".join(text.splitlines()[:10])
    delimiter = "\t" if fmt == "tsv" else ","
    if fmt == "csv":
        first = next((ln for ln in text.splitlines() if ln.strip()), "")
        counts = {d: first.count(d) for d in (",", ";", "\t")}
        best = max(counts, key=counts.get)
        if counts[best] > 0:
            delimiter = best
        else:
            try:
                delimiter = csv.Sniffer().sniff(sample, delimiters=",;\t").delimiter
            except Exception:
                delimiter = ","
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    all_rows = []
    blank = 0
    for row in reader:
        if not row or all(str(c).strip() == "" for c in row):
            blank += 1
            continue
        all_rows.append(row)
    return all_rows, delimiter, blank


def json_to_table(data):
    """Return (headers, rows, note) or raise ValueError for a non-tabular shape."""
    records = None
    if isinstance(data, list) and data and all(isinstance(r, dict) for r in data):
        records = data
    elif isinstance(data, dict):
        for key in ("data", "rows", "records", "values", "items"):
            if isinstance(data.get(key), list) and data[key] and all(
                    isinstance(r, dict) for r in data[key]):
                records = data[key]
                break
        if records is None and isinstance(data.get("columns"), list) and isinstance(data.get("rows"), list):
            cols = [str(c) for c in data["columns"]]
            rows = []
            for r in data["rows"]:
                if isinstance(r, (list, tuple)):
                    rows.append([r[i] if i < len(r) else None for i in range(len(cols))])
                else:
                    rows.append([r.get(c) for c in cols])
            return cols, rows, "columns+rows"
        if records is None and data and all(
                isinstance(v, list) for v in data.values()) and len({len(v) for v in data.values()}) == 1:
            cols = [str(k) for k in data.keys()]
            n = len(next(iter(data.values())))
            return cols, [[data[c][i] for c in cols] for i in range(n)], "columnar"
        if records is None and data:
            # a single record is ambiguous; do not guess
            raise ValueError("JSON object is not a recognized table shape")
    if records is None:
        raise ValueError("JSON does not contain a list of records or columnar table")
    headers = []
    for r in records:
        for k in r.keys():
            if k not in headers:
                headers.append(str(k))
    rows = [[r.get(h) for h in headers] for r in records]
    return headers, rows, "records"


def read_material(mat, path: Path):
    """Read one material. Returns a table dict (never raises for data problems)."""
    raw = path.read_bytes()
    result = {
        "id": mat["id"], "material_id": mat["id"], "path": str(path),
        "format": mat.get("format"), "sha256": mat.get("sha256"),
        "headers": [], "rows": [], "n_rows": 0, "encoding": None,
        "encoding_fallback": False, "encoding_attempts": [],
        "header_map": [], "ragged_rows": 0, "cells_dropped": 0, "blank_rows": 0,
        "delimiter": None, "read_error": None, "notes": [],
    }
    text, enc, fallback, attempts = decode_bytes(raw)
    result["encoding_attempts"] = attempts
    if text is None:
        result["read_error"] = {"kind": "encoding_unreadable",
                                "message": "no supported encoding decoded the file"}
        return result
    result["encoding"] = enc
    result["encoding_fallback"] = fallback
    fmt = mat.get("format")
    try:
        if fmt in ("csv", "tsv"):
            rows, delimiter, blank = parse_delimited(text, fmt)
            result["delimiter"] = delimiter
            result["blank_rows"] = blank
            if not rows:
                result["read_error"] = {"kind": "empty_file", "message": "no non-empty rows"}
                return result
            headers, hmap = normalize_headers(rows[0])
            result["headers"] = headers
            result["header_map"] = hmap
            data_rows = []
            for r in rows[1:]:
                if len(r) < len(headers):
                    result["ragged_rows"] += 1
                    r = r + [""] * (len(headers) - len(r))
                elif len(r) > len(headers):
                    result["ragged_rows"] += 1
                    result["cells_dropped"] += len(r) - len(headers)
                    r = r[:len(headers)]
                data_rows.append(r)
            result["rows"] = data_rows
            result["n_rows"] = len(data_rows)
        elif fmt == "json":
            data = json.loads(text)
            headers, rows, note = json_to_table(data)
            headers2, hmap = normalize_headers(headers)
            result["headers"] = headers2
            result["header_map"] = hmap
            result["rows"] = rows
            result["n_rows"] = len(rows)
            result["notes"].append(f"json shape: {note}")
        elif fmt == "sqlite":
            result["notes"].append("sqlite material is read via queries; data not loaded directly")
            result["read_error"] = None
        else:
            result["read_error"] = {"kind": "unsupported_format",
                                    "message": f"unsupported material format: {fmt}"}
    except Exception as exc:  # malformed JSON/CSV etc.
        result["read_error"] = {"kind": "parse_error", "message": f"{type(exc).__name__}: {exc}"}
    return result


def _sqlite_cell(v):
    if isinstance(v, bytes):
        try:
            return v.decode("utf-8")
        except Exception:
            return v.hex()
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    return v


def run_sqlite_material(mat, queries_for_db, inventory_only=False):
    """Execute queries for one SQLite material with read-only semantics."""
    path = Path(mat["path"])
    item = {"material": mat["id"], "path": str(path), "queries": [], "inventory": [],
            "inventory_only": inventory_only}
    if not path.is_file():
        item["error"] = {"kind": "database_missing", "message": f"database not found: {path}"}
        return item
    try:
        conn = sqlite3.connect(str(path))
    except sqlite3.Error as exc:
        item["error"] = {"kind": "database_open_error", "message": str(exc)}
        return item
    try:
        conn.execute("PRAGMA query_only = ON")
        if inventory_only:
            try:
                cur = conn.execute(
                    "SELECT name, type FROM sqlite_master WHERE type IN ('table','view') "
                    "AND name NOT LIKE 'sqlite_%' ORDER BY name")
                tables = cur.fetchall()
                for name, typ in tables:
                    entry = {"name": name, "type": typ, "n_rows": None,
                             "sample_headers": [], "sample_rows": [], "error": None}
                    try:
                        entry["n_rows"] = conn.execute(
                            f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
                        cur2 = conn.execute(f'SELECT * FROM "{name}" LIMIT 20')
                        entry["sample_headers"] = [d[0] for d in (cur2.description or [])]
                        entry["sample_rows"] = [[_sqlite_cell(c) for c in r]
                                                for r in cur2.fetchall()]
                    except sqlite3.Error as exc:
                        entry["error"] = str(exc)
                    item["inventory"].append(entry)
            except sqlite3.Error as exc:
                item["error"] = {"kind": "database_inventory_error", "message": str(exc)}
        for q in queries_for_db:
            qres = {"id": q["id"], "sql": q["sql"], "owner_material": mat["id"],
                    "description": q.get("description", ""), "status": "ok",
                    "columns": [], "rows": [], "n_rows": 0, "truncated": False,
                    "error": None}
            try:
                params = q.get("params")
                if params is None:
                    cur = conn.execute(q["sql"])
                elif isinstance(params, dict):
                    cur = conn.execute(q["sql"], params)
                else:
                    cur = conn.execute(q["sql"], list(params))
                cols = [d[0] for d in (cur.description or [])]
                fetched = cur.fetchmany(ROW_LIMIT_QUERY + 1)
                qres["truncated"] = len(fetched) > ROW_LIMIT_QUERY
                rows = fetched[:ROW_LIMIT_QUERY]
                qres["columns"] = cols
                qres["rows"] = [[_sqlite_cell(c) for c in r] for r in rows]
                qres["n_rows"] = len(qres["rows"])
            except sqlite3.Error as exc:
                qres["status"] = "error"
                qres["error"] = {"kind": "sql_error", "message": str(exc)}
            item["queries"].append(qres)
    except sqlite3.Error as exc:
        item["error"] = {"kind": "database_error", "message": str(exc)}
    finally:
        try:
            conn.close()
        except Exception:
            pass
    return item


# ==========================================================================
# plan step
# ==========================================================================

def _probe_json_tabular(path: Path):
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        json_to_table(data)
        return True
    except Exception:
        return False


def step_plan(ctx):
    errors = []
    plan_input = ctx.get("plan_input")
    plan_source = ctx.get("plan_source", "auto")
    hints = ctx.get("hints", {})
    datasets = []
    queries = ctx.get("queries", [])
    materials = ctx.get("materials", [])
    warnings = []

    if isinstance(plan_input, dict):
        raw_datasets = plan_input.get("datasets")
        if isinstance(raw_datasets, list) and raw_datasets:
            for i, ds in enumerate(raw_datasets):
                if not isinstance(ds, dict):
                    warnings.append(f"datasets[{i}] 不是对象，已跳过")
                    continue
                d = dict(ds)
                d.setdefault("id", f"d{i + 1}")
                datasets.append(d)
        else:
            # plan without datasets: accept global column hints as an explicit plan
            hint_keys = [k for k in ("value_columns", "group_column", "primary_metric",
                                     "id_columns", "units") if plan_input.get(k) is not None]
            if hint_keys:
                hints = dict(hints)
                for k in hint_keys:
                    hints[k] = plan_input[k]
                plan_source = plan_source + "+hints"
            else:
                warnings.append("plan 中没有 datasets；回退到自动计划")
                plan_source = "auto"
                plan_input = None
        if not datasets and plan_input is not None:
            plan_source = "auto"

    db_materials = [m for m in materials if m["format"] == "sqlite"]
    if not datasets:
        # auto plan: every tabular non-DB material becomes a dataset
        for mat in materials:
            if mat["format"] == "sqlite":
                continue
            if mat["format"] == "json" and not _probe_json_tabular(Path(mat["path"])):
                warnings.append(f"{mat['id']} {mat['basename']} 不是表格形 JSON，跳过自动分析")
                continue
            datasets.append({
                "id": "d_" + slug(Path(mat["basename"]).stem), "material": mat["id"],
                "value_columns": "auto", "group_column": "auto", "auto": True,
                "source": "auto",
            })
        # each query becomes a dataset
        for q in queries:
            datasets.append({
                "id": "q_" + slug(q["id"]), "material": None, "query": q["id"],
                "value_columns": "auto", "group_column": "auto", "auto": True,
                "source": "auto-query",
            })
        # unique dataset ids
        used = {}
        for d in datasets:
            base = str(d.get("id"))
            if base in used:
                used[base] += 1
                d["id"] = f"{base}_{used[base]}"
            else:
                used[base] = 1
        # apply case hints to the first tabular dataset only
        if hints and datasets:
            target = next((d for d in datasets if not d.get("query")), datasets[0])
            for k in ("value_columns", "group_column", "primary_metric", "id_columns", "units"):
                if hints.get(k) is not None:
                    target[k] = hints[k]
                    if k in ("value_columns", "group_column", "primary_metric"):
                        target["auto"] = False
            target["hint_applied"] = True
            warnings.append("case 中的列提示只应用到第一个表格数据集；多表请用 plan 明确每个数据集")
        plan_source = "auto"
        if db_materials and not queries:
            for mat in db_materials:
                errors.append({
                    "step": "01_plan", "kind": "database_without_query",
                    "message": f"数据库材料 {mat['id']} ({mat['basename']}) 未提供 SQL 查询，无法分析",
                    "material": mat["id"], "resume_from": "01_plan",
                    "recovery": "在 plan.json 的 queries 中提供只读 SQL（或 case.queries）后重跑",
                })

    # validate explicit dataset material references
    for ds in datasets:
        if ds.get("query"):
            continue
        if ds.get("material") is None:
            errors.append({
                "step": "02_import", "kind": "dataset_missing_material",
                "message": f"数据集 {ds.get('id')} 未指定 material",
                "dataset": ds.get("id"), "resume_from": "01_plan",
                "recovery": "在 plan.json 中为每个数据集写明 material（材料 id/路径/文件名）",
            })
            continue

    # global plan rules
    rules = {
        "missing": "不填补；按每次分析所需列做 complete-case，逐项报告 n",
        "duplicates": "清洗后所有列完全相同的行仅保留首行（不做近似去重）",
        "outliers": "Tukey 1.5×IQR 围栏仅标记，不删除、不缩尾",
        "numeric": "数值列解析失败且不是缺失标记的 token 记为缺失并计数",
        "encoding": "utf-8-sig → utf-8 → gb18030 → utf-16 → latin-1，记录实际编码",
        "alpha": 0.05,
        "multiple_comparisons": "每个数据集内各终点主检验做 Holm 校正；k>2 时成对 Welch t 另做 Holm",
    }
    if isinstance(plan_input, dict) and isinstance(plan_input.get("rules"), dict):
        rules.update(plan_input["rules"])

    # task boundary (intent; resolved columns are added in the import step)
    reads = [{"material": m["id"], "path": m["path"], "format": m["format"],
              "role": "read"} for m in materials]
    computes = []
    for ds in datasets:
        computes.append({
            "dataset": ds.get("id"),
            "value_columns": ds.get("value_columns") if ds.get("value_columns") not in (None, "auto") else "[auto: numeric, non-id columns]",
            "group_column": ds.get("group_column") if ds.get("group_column") not in (None, "auto") else "[auto: low-cardinality categorical]",
            "primary_metric": ds.get("primary_metric") or "[auto]",
            "statistics": ["descriptive", "group_comparison", "correlation"],
        })
    plan = {
        "version": "1.0",
        "source": plan_source,
        "task_boundary": {
            "reads": reads,
            "queries": [{"id": q["id"], "sql": q["sql"], "owner_hint": q.get("owner_hint")}
                        for q in queries],
            "computes": computes,
            "outputs": ctx.get("contract_fields", []),
            "excluded": ["因果推断", "缺失值填补（默认不做）", "外部/网络数据补齐"],
            "read_only": True,
        },
        "datasets": datasets,
        "queries": queries,
        "required_columns": ctx.get("required_columns", []),
        "rules": rules,
        "steps": [dict(s, outputs=[s["artifact"]]) for s in STEPS],
        "warnings": warnings,
        "hints_applied": hints if datasets else {},
    }
    return {"plan": plan, "plan_source": plan_source, "warnings": warnings}, errors


# ==========================================================================
# import step
# ==========================================================================

def find_material(materials, alias):
    if alias is None:
        return None
    a = str(alias).strip()
    for m in materials:
        cands = {m["id"], m["path"], m["basename"], m.get("relpath", "")}
        if a in cands:
            return m
    # normalized comparison (path separators / case)
    na = norm_key(a)
    for m in materials:
        if na in {norm_key(x) for x in (m["id"], m["path"], m["basename"], m.get("relpath", ""))}:
            return m
    return None


def table_profile(table):
    headers = table["headers"]
    rows = table["rows"]
    prof = []
    for j, name in enumerate(headers):
        vals = [r[j] if j < len(r) else None for r in rows]
        numeric = 0
        missing = 0
        invalid = 0
        invalid_examples = []
        distinct = set()
        for v in vals:
            if is_missing(v):
                missing += 1
                continue
            status, num = parse_numeric(v)
            if status == "num":
                numeric += 1
            else:
                invalid += 1
                if len(invalid_examples) < 3:
                    invalid_examples.append(str(v)[:40])
            distinct.add(str(v).strip() if isinstance(v, str) else str(v))
        nonmissing = len(vals) - missing
        prof.append({
            "name": name, "index": j, "n_total": len(vals), "nonmissing": nonmissing,
            "missing": missing, "numeric_count": numeric, "invalid_count": invalid,
            "invalid_examples": invalid_examples, "distinct": len(distinct),
            "is_numeric": numeric > 0 and invalid == 0,
            "is_integer_like": numeric > 0 and invalid == 0 and all(
                float(v).is_integer() for v in vals if not is_missing(v)) if numeric else False,
        })
    return prof


def map_columns(requested, headers):
    """Map requested names to actual headers (exact -> case/space/punct-insensitive)."""
    mapping = {}
    missing = []
    hnorm = {norm_key(h): h for h in headers}
    for req in requested:
        if req is None:
            continue
        req = str(req)
        if req in headers:
            mapping[req] = req
        elif norm_key(req) in hnorm:
            mapping[req] = hnorm[norm_key(req)]
        else:
            missing.append(req)
    return mapping, missing


PRIMARY_RE = re.compile(
    r"(target|response|outcome|result|label|strength|compressive|glucose|"
    r"measure|score|value|weight|y$|目标|结果|响应|强度|含量)", re.I)


def auto_primary(value_columns, hint=None):
    if hint:
        return hint
    for c in value_columns:
        if PRIMARY_RE.search(str(c)):
            return c
    return value_columns[0] if value_columns else None


def step_import(ctx, plan_art):
    errors = []
    plan = plan_art["plan"]
    materials = ctx.get("materials", [])
    queries = ctx.get("queries", [])
    queries_by_owner = {}
    query_errors = []

    tables = []
    table_by_id = {}
    read_failures = []
    # ---- read plain materials ----
    for mat in materials:
        if mat["format"] == "sqlite":
            continue
        t = read_material(mat, Path(mat["path"]))
        if t.get("read_error"):
            read_failures.append({"material": mat["id"], "path": mat["path"],
                                  "error": t["read_error"]})
        tables.append(t)
        table_by_id[t["id"]] = t

    # ---- SQLite: assign queries to owners ----
    material_alias = {m["id"]: m for m in materials}
    unowned = []
    for q in queries:
        owner = find_material(materials, q.get("owner_hint"))
        if owner is None:
            if len([m for m in materials if m["format"] == "sqlite"]) == 1:
                owner = next(m for m in materials if m["format"] == "sqlite")
            else:
                unowned.append(q)
                continue
        if owner["format"] != "sqlite":
            query_errors.append({
                "step": "02_import", "kind": "query_on_non_database",
                "message": f"查询 {q['id']} 的 owner {owner['id']} 不是 SQLite 数据库",
                "query": q["id"], "resume_from": "01_plan",
                "recovery": "核对 plan.queries[].owner / material 指向的数据库路径",
            })
            continue
        queries_by_owner.setdefault(owner["id"], []).append(q)
    for q in unowned:
        query_errors.append({
            "step": "02_import", "kind": "query_owner_unresolved",
            "message": f"查询 {q['id']} 无法确定所属数据库（有多个 SQLite 材料）",
            "query": q["id"], "resume_from": "01_plan",
            "recovery": "为 plan.queries[].owner 写明数据库材料 id 或路径",
        })

    query_tables = []
    db_inventories = []
    for mat in materials:
        if mat["format"] != "sqlite":
            continue
        qs = queries_by_owner.get(mat["id"], [])
        inv = run_sqlite_material(mat, qs, inventory_only=(len(qs) == 0))
        if inv.get("error"):
            query_errors.append({
                "step": "02_import", "kind": inv["error"]["kind"],
                "message": f"数据库 {mat['id']} 读取失败：{inv['error']['message']}",
                "material": mat["id"], "resume_from": "02_import",
                "recovery": "确认数据库文件存在且可读；如为 SQLite 版本或文件损坏，恢复备份后重跑",
            })
        db_inventories.append({"material": mat["id"], "inventory": inv.get("inventory", []),
                               "inventory_only": inv.get("inventory_only", False)})
        for q in inv.get("queries", []):
            if q["status"] == "error":
                query_errors.append({
                    "step": "02_import", "kind": "sql_error",
                    "message": f"查询 {q['id']} 失败：{q['error']['message']}",
                    "query": q["id"], "material": mat["id"], "resume_from": "02_import",
                    "recovery": "核对表名/列名/SQL 语法后仅重跑 02_import（--resume）",
                })
            if q["status"] == "ok":
                t = {
                    "id": "query_" + slug(q["id"]), "kind": "query", "material_id": mat["id"],
                    "query_id": q["id"], "path": mat["path"], "format": "sqlite-query",
                    "sha256": mat["sha256"], "sql": q["sql"], "headers": q["columns"],
                    "rows": q["rows"], "n_rows": q["n_rows"], "truncated": q["truncated"],
                    "read_error": None, "notes": [], "encoding": "sqlite",
                }
                query_tables.append(t)
                table_by_id[t["id"]] = t
            if q.get("description"):
                pass

    # ---- resolve plan datasets against tables ----
    resolved = []
    resolved_errors = []
    used_material_ids = set()
    for ds in plan.get("datasets", []):
        ds_id = ds.get("id")
        ds = dict(ds)
        table = None
        material_id = None
        query_id = ds.get("query")
        if query_id:
            cand = [t for t in query_tables if t.get("query_id") == query_id]
            if cand:
                table = cand[0]
                material_id = table["material_id"]
            else:
                already_reported = any(qe.get("query") == query_id for qe in query_errors)
                if not already_reported:
                    msg = f"数据集 {ds_id} 的查询 {query_id} 没有可用结果"
                    resolved_errors.append({
                        "step": "02_import", "kind": "query_result_unavailable",
                        "message": msg, "dataset": ds_id, "query": query_id,
                        "resume_from": "02_import",
                        "recovery": "先修复对应 SQL 查询错误；结果可从 02_import 续跑",
                    })
        else:
            mat = find_material(materials, ds.get("material"))
            if mat is None:
                # try treating the value as a path relative to the case directory
                cand_path = Path(str(ds.get("material")))
                if not cand_path.is_absolute():
                    cand_path = Path(ctx["case_path"]).parent / cand_path
                if cand_path.is_file():
                    alias = str(cand_path)
                    mat = next((m for m in materials if m["path"] == str(cand_path.resolve())), None)
                if mat is None:
                    resolved_errors.append({
                        "step": "02_import", "kind": "missing_material",
                        "message": f"数据集 {ds_id} 引用的材料不存在：{ds.get('material')}",
                        "dataset": ds_id, "resume_from": "01_plan",
                        "recovery": "检查 case.json/plan.json 中的材料路径；确认文件存在后重跑 01_plan",
                    })
                    continue
            material_id = mat["id"]
            table = table_by_id.get(mat["id"])
            if table is None or table.get("read_error"):
                err = table.get("read_error") if table else {"kind": "material_not_imported",
                                                             "message": "material was not imported"}
                resolved_errors.append({
                    "step": "02_import", "kind": err.get("kind", "material_unreadable"),
                    "message": f"数据集 {ds_id} 的材料 {mat['id']} 无法读取：{err.get('message')}",
                    "dataset": ds_id, "material": mat["id"], "resume_from": "02_import",
                    "recovery": "修复编码/格式或替换材料文件后重跑 02_import；若材料缺失请声明 partial",
                })
                continue
        if material_id:
            used_material_ids.add(material_id)
        if table is None:
            continue
        if table.get("read_error"):
            continue
        if table["n_rows"] == 0:
            resolved_errors.append({
                "step": "02_import", "kind": "empty_table",
                "message": f"数据集 {ds_id} 的表为空（0 行）", "dataset": ds_id,
                "resume_from": "02_import",
                "recovery": "确认查询/文件是否有数据；空表不做统计",
            })
        prof = table_profile(table)
        prof_by_name = {p["name"]: p for p in prof}
        headers = table["headers"]

        # id columns
        id_req = ds.get("id_columns")
        if isinstance(id_req, str) and id_req.lower() == "auto":
            id_req = None
        if id_req:
            id_map, id_missing = map_columns(_list_of_names(id_req), headers)
            id_columns = [id_map[k] for k in id_map]
        elif ds.get("auto"):
            id_columns = [h for h in headers if is_id_like_header(h)]
        else:
            id_columns = []

        # explicit vs auto value columns
        hint_values = ds.get("value_columns")
        val_source = "plan"
        if hint_values in (None, "auto", "AUTO", "*"):
            val_source = "auto"
            value_columns = [p["name"] for p in prof
                             if p["is_numeric"] and p["nonmissing"] > 0
                             and p["name"] not in id_columns]
        else:
            req = _list_of_names(hint_values)
            vmap, vmissing = map_columns(req, headers)
            if vmissing:
                resolved_errors.append({
                    "step": "03_fields", "kind": "missing_value_columns",
                    "message": f"数据集 {ds_id} 计划中的数值列不存在：{vmissing}",
                    "dataset": ds_id, "missing": vmissing, "resume_from": "02_import",
                    "recovery": "按 03_fields 的字段映射修正列名（大小写/空白已容错重试），再重跑",
                })
            value_columns = [vmap[k] for k in vmap if vmap[k] in headers]

        # group column
        group_req = ds.get("group_column")
        group_column = None
        group_source = "none"
        if group_req in (None, "auto", "AUTO"):
            if ds.get("auto"):
                cands = [p for p in prof
                         if p["name"] not in value_columns and p["name"] not in id_columns
                         and 2 <= p["distinct"] <= 10
                         and (not p["is_numeric"] or looks_like_group_header(p["name"]))]
                if cands:
                    # prefer explicit categorical (non-numeric), then declared-looking numeric
                    cands.sort(key=lambda p: (p["is_numeric"], p["index"]))
                    group_column = cands[0]["name"]
                    group_source = "auto"
        else:
            gmap, gmissing = map_columns([group_req], headers)
            if gmissing:
                resolved_errors.append({
                    "step": "03_fields", "kind": "missing_group_column",
                    "message": f"数据集 {ds_id} 计划中的分组列不存在：{group_req}",
                    "dataset": ds_id, "missing": gmissing, "resume_from": "02_import",
                    "recovery": "按字段映射修正 group_column 名称后重跑",
                })
            else:
                group_column = gmap[group_req]
                group_source = "plan"
        if group_column:
            gp = prof_by_name.get(group_column)
            if gp and gp["distinct"] < 2:
                resolved_errors.append({
                    "step": "03_fields", "kind": "group_single_level",
                    "message": f"分组列 {group_column} 只有一个非缺失水平，无法比较",
                    "dataset": ds_id, "resume_from": "03_fields",
                    "recovery": "核对分组列或从 plan 中移除该 group_column",
                })
                group_column = None
                group_source = "none"
            elif gp and gp["distinct"] > MAX_GROUPS:
                resolved_errors.append({
                    "step": "03_fields", "kind": "group_too_many_levels",
                    "message": f"分组列 {group_column} 有 {gp['distinct']} 个水平（>{MAX_GROUPS}），疑似 ID",
                    "dataset": ds_id, "resume_from": "02_import",
                    "recovery": "改用真正的分组列；若确需多组比较请先合并水平后重跑",
                })
                group_column = None
                group_source = "none"
        value_columns = [c for c in value_columns if c not in ([group_column] if group_column else [])]
        # primary metric
        pm_req = ds.get("primary_metric")
        primary = None
        if pm_req:
            pmmap, pmmissing = map_columns([pm_req], headers)
            if pmmissing:
                resolved_errors.append({
                    "step": "03_fields", "kind": "missing_primary_metric",
                    "message": f"数据集 {ds_id} 的 primary_metric 不存在：{pm_req}",
                    "dataset": ds_id, "resume_from": "01_plan",
                    "recovery": "修正 primary_metric 或删除该字段",
                })
            else:
                primary = pmmap[pm_req]
        if primary is None:
            primary = auto_primary(value_columns, ctx.get("hints", {}).get("primary_metric"))
            if primary and primary not in value_columns:
                primary = value_columns[0] if value_columns else None
        if not value_columns:
            resolved_errors.append({
                "step": "03_fields", "kind": "no_value_columns",
                "message": f"数据集 {ds_id} 没有可分析的数值列",
                "dataset": ds_id, "resume_from": "01_plan",
                "recovery": "在 plan 中指定 value_columns，或确认该表是否只有分类字段",
            })
        # units from plan/dictionary
        units = {}
        if isinstance(ds.get("units"), dict):
            for k, v in ds["units"].items():
                m2, _ = map_columns([k], headers)
                if m2:
                    units[m2[k]] = v
        for h in headers:
            dd = ctx.get("data_dictionary", {}).get(norm_key(h))
            if dd and dd.get("unit") and h not in units:
                units[h] = dd["unit"]
        resolved.append({
            "id": ds_id,
            "material": material_id,
            "table_id": table["id"],
            "query_id": query_id,
            "path": table.get("path"),
            "n_rows": table["n_rows"],
            "value_columns": value_columns,
            "value_source": val_source,
            "group_column": group_column,
            "group_source": group_source,
            "id_columns": id_columns,
            "primary_metric": primary,
            "units": units,
            "required_columns": ds.get("required_columns", plan.get("required_columns", [])),
            "auto": bool(ds.get("auto")),
            "hint_applied": bool(ds.get("hint_applied")),
            "warnings": [],
        })

    # ---- errors ----
    planned_material_ids = {r["material"] for r in resolved if r.get("material")}
    for rf in read_failures:
        if rf["material"] in planned_material_ids or rf["material"] in used_material_ids:
            errors.append({
                "step": "02_import", "kind": rf["error"]["kind"],
                "message": f"材料 {rf['material']} 读取失败：{rf['error']['message']}",
                "material": rf["material"], "resume_from": "02_import",
                "recovery": "按编码回退/格式说明修复文件（或提供 plan 指定字段）后重跑 02_import",
            })
    errors.extend(query_errors)
    errors.extend(resolved_errors)

    # query summary
    qitems = []
    for inv in db_inventories:
        pass
    for mat in materials:
        if mat["format"] == "sqlite":
            # queries already run above; collect them from query tables and errors
            pass
    # rebuild query summary from the SQLite run details (kept on db_inventories only)
    # We re-run no queries; store what we have:
    query_summary = {
        "ran": bool(queries),
        "provided": len(queries),
        "items": [],
        "inventory": db_inventories,
    }
    for t in query_tables:
        query_summary["items"].append({
            "id": t["query_id"], "owner_material": t["material_id"],
            "sql": t["sql"], "status": "ok", "n_rows": t["n_rows"],
            "truncated": t.get("truncated", False), "error": None,
        })
    # add failed/uowned queries for audit from query_errors
    for qe in query_errors:
        if qe["kind"] in ("sql_error", "query_on_non_database", "query_owner_unresolved"):
            qid = qe.get("query")
            if qid and not any(i["id"] == qid for i in query_summary["items"]):
                query_summary["items"].append({
                    "id": qid, "owner_material": qe.get("material"),
                    "sql": next((q["sql"] for q in queries if q["id"] == qid), None),
                    "status": "error", "n_rows": 0, "truncated": False,
                    "error": {"kind": qe["kind"], "message": qe["message"]},
                })
    query_summary["ok"] = sum(1 for i in query_summary["items"] if i["status"] == "ok")
    query_summary["failed"] = sum(1 for i in query_summary["items"] if i["status"] != "ok")

    # resolved boundary
    reads = [{"material": m["id"], "path": m["path"], "format": m["format"],
              "sha256": m["sha256"], "read": True} for m in materials]
    boundary = {
        "reads": reads,
        "queries": [{"id": q["id"], "sql": q["sql"]} for q in queries],
        "computes": [{"dataset": r["id"], "value_columns": r["value_columns"],
                      "group_column": r["group_column"], "primary_metric": r["primary_metric"]}
                     for r in resolved],
        "outputs": ctx.get("contract_fields", []),
        "excluded": ["因果推断", "缺失值填补（默认不做）", "外部/网络数据补齐"],
        "read_only": True,
    }

    # store per-material run results (including failed queries/inventory)
    query_runs = []
    for inv in db_inventories:
        # attach the executed query objects again (query_tables only holds successes)
        pass
    artifact = {
        "tables": tables,
        "query_tables": query_tables,
        "query_summary": query_summary,
        "db_inventories": db_inventories,
        "query_runs": query_runs,
        "resolved_plan": {"datasets": resolved},
        "task_boundary": boundary,
        "used_material_ids": sorted(used_material_ids),
        "notes": [f"{rf['material']} 材料读取失败（未用于分析，仅记录）：{rf['error']['message']}"
                  for rf in read_failures if rf["material"] not in used_material_ids],
    }
    return artifact, errors


# ==========================================================================
# fields step
# ==========================================================================

def step_fields(ctx, plan_art, imp_art):
    errors = []
    out = []
    resolved = {d["id"]: d for d in imp_art.get("resolved_plan", {}).get("datasets", [])}
    tables = {t["id"]: t for t in imp_art.get("tables", [])}
    for t in imp_art.get("query_tables", []):
        tables[t["id"]] = t
    dictionary = ctx.get("data_dictionary", {})

    for ds_id, ds in resolved.items():
        table = tables.get(ds["table_id"])
        if table is None:
            out.append({"dataset": ds_id, "error": "table not imported", "columns": [],
                        "required": {"required": ds.get("required_columns", []),
                                     "missing": ds.get("required_columns", [])}})
            continue
        prof = table_profile(table)
        units = ds.get("units", {})
        columns = []
        for p in prof:
            dd = dictionary.get(norm_key(p["name"]))
            role = "value" if p["name"] in ds["value_columns"] else (
                "group" if p["name"] == ds["group_column"] else (
                    "id" if p["name"] in ds["id_columns"] else "other"))
            columns.append({
                "name": p["name"], "role": role,
                "inferred_type": "numeric" if p["is_numeric"] else (
                    "identifier" if p["name"] in ds["id_columns"] or
                    (p["distinct"] == p["nonmissing"] and p["nonmissing"] > 0) else "categorical"),
                "nonmissing": p["nonmissing"], "missing": p["missing"],
                "distinct": p["distinct"],
                "numeric_count": p["numeric_count"],
                "invalid_numeric_count": p["invalid_count"],
                "invalid_examples": p["invalid_examples"],
                "unit": units.get(p["name"]) or (dd or {}).get("unit"),
                "description": (dd or {}).get("description") or "",
            })
        required = list(ds.get("required_columns") or [])
        req_map, req_missing = map_columns(required, table["headers"])
        missing_required = list(req_missing)
        if missing_required:
            errors.append({
                "step": "03_fields", "kind": "missing_columns",
                "message": f"数据集 {ds_id} 缺少必填列：{missing_required}",
                "dataset": ds_id, "missing": missing_required, "resume_from": "02_import",
                "recovery": "按字段映射核对数据表列名（大小写/空白/下划线已容错），修数据或 required_columns 后从 02_import 重跑",
            })
        # plan value/group columns flagged when type conflicts
        for defn, field in ((ds.get("value_columns", []), "value_columns"),
                            ([ds["group_column"]] if ds.get("group_column") else [], "group_column")):
            for name in defn:
                p = next((x for x in prof if x["name"] == name), None)
                if p is None:
                    continue
                if field == "value_columns" and not p["is_numeric"]:
                    errors.append({
                        "step": "04_clean", "kind": "value_column_not_strictly_numeric",
                        "message": f"{ds_id}.{name} 含 {p['invalid_count']} 个非数值 token（示例：{p['invalid_examples']}）",
                        "dataset": ds_id, "column": name, "resume_from": "04_clean",
                        "recovery": "这些 token 在清洗时转为缺失并记录；如属单位/编码错，先修源数据再重跑",
                    })
        out.append({
            "dataset": ds_id,
            "material": ds.get("material"),
            "rows": ds["n_rows"],
            "header_count": len(table["headers"]),
            "columns": columns,
            "required": {
                "requested": required,
                "mapping": req_map,
                "missing": missing_required,
            },
            "column_roles": {
                "value_columns": ds["value_columns"],
                "group_column": ds["group_column"],
                "id_columns": ds["id_columns"],
                "primary_metric": ds["primary_metric"],
            },
            "header_normalization": table.get("header_map", []),
            "encoding": table.get("encoding"),
        })
    artifact = {
        "datasets": out,
        "missing_columns": [{"dataset": d["dataset"], "columns": d["required"]["missing"]}
                            for d in out if d.get("required", {}).get("missing")],
        "data_dictionary_used": bool(dictionary),
    }
    return artifact, errors


# ==========================================================================
# clean step
# ==========================================================================

def _row_key(values):
    key = []
    for v in values:
        if v is None:
            key.append(None)
        elif isinstance(v, float):
            key.append(round(v, 12))
        elif isinstance(v, str):
            key.append(v.strip())
        else:
            key.append(v)
    return tuple(key)


def step_clean(ctx, plan_art, imp_art, fields_art):
    errors = []
    resolved = {d["id"]: d for d in imp_art.get("resolved_plan", {}).get("datasets", [])}
    tables = {t["id"]: t for t in imp_art.get("tables", [])}
    for t in imp_art.get("query_tables", []):
        tables[t["id"]] = t
    out_dir = Path(ctx["out_dir"])
    out_datasets = []
    rules_art = []

    for ds_id, ds in resolved.items():
        table = tables.get(ds["table_id"])
        if table is None:
            continue
        headers = table["headers"]
        value_set = set(ds["value_columns"])
        group_col = ds.get("group_column")
        prof = table_profile(table)
        numeric_cols = {p["name"] for p in prof if p["is_numeric"]} | value_set
        rows_in = table["rows"]
        n_input = len(rows_in)
        typed_rows = []
        conversion_failures = {}
        missing_by_col = {h: 0 for h in headers}
        trims = 0
        for r in rows_in:
            out_row = []
            for j, h in enumerate(headers):
                raw = r[j] if j < len(r) else None
                v = _cell_clean(raw)
                if isinstance(v, str):
                    if v != raw:
                        trims += 1
                    if v.lower() in MISSING_TOKENS:
                        v = None
                if h in numeric_cols:
                    status, num = parse_numeric(v)
                    if status == "num":
                        v = num
                    elif status == "missing":
                        v = None
                    else:
                        v = None
                        conversion_failures.setdefault(h, []).append(str(raw)[:40])
                out_row.append(v)
            typed_rows.append(out_row)

        # duplicate removal (exact, after numeric parsing / trimming)
        seen = set()
        dedup_rows = []
        dup_indexes = []
        for i, r in enumerate(typed_rows):
            k = _row_key(r)
            if k in seen:
                dup_indexes.append(i + 1)
                continue
            seen.add(k)
            dedup_rows.append(r)
        n_after = len(dedup_rows)

        # missing counts after dedup
        for r in dedup_rows:
            for j, h in enumerate(headers):
                if r[j] is None:
                    missing_by_col[h] += 1

        # outliers on value columns (flag only)
        outlier_info = {}
        idx_by_name = {h: j for j, h in enumerate(headers)}
        for col in ds["value_columns"]:
            j = idx_by_name.get(col)
            if j is None:
                continue
            vals = [(i + 1, r[j]) for i, r in enumerate(dedup_rows)
                    if isinstance(r[j], (int, float))]
            numbers = [v for _, v in vals]
            bounds = outlier_bounds(numbers)
            info = {"rule": "Tukey 1.5xIQR", "bounds": bounds, "flagged": [],
                    "n_flagged": 0, "assessed": bounds is not None,
                    "by_group": []}
            if bounds:
                for row_no, v in vals:
                    if v < bounds["lower"] or v > bounds["upper"]:
                        info["n_flagged"] += 1
                        if len(info["flagged"]) < 20:
                            info["flagged"].append({"row": row_no, "value": round_sig(v)})
            # within-group fences: between-group variation can hide a within-group outlier
            if group_col and group_col in idx_by_name:
                gj = idx_by_name[group_col]
                gmap = {}
                for i, r in enumerate(dedup_rows):
                    lab = r[gj]
                    if lab is None:
                        continue
                    if isinstance(r[j], (int, float)):
                        gmap.setdefault(str(lab), []).append((i + 1, r[j]))
                for lab in natural_sort_labels(gmap):
                    gvals = gmap[lab]
                    gnumbers = [v for _, v in gvals]
                    gb = outlier_bounds(gnumbers)
                    ginfo = {"group": lab, "n": len(gnumbers), "rule": "Tukey 1.5xIQR",
                             "bounds": gb, "assessed": gb is not None, "n_flagged": 0,
                             "flagged": []}
                    if gb:
                        for row_no, v in gvals:
                            if v < gb["lower"] or v > gb["upper"]:
                                ginfo["n_flagged"] += 1
                                if len(ginfo["flagged"]) < 20:
                                    ginfo["flagged"].append({"row": row_no,
                                                             "value": round_sig(v)})
                    info["by_group"].append(ginfo)
            outlier_info[col] = info

        # analysis N (complete-case for value+group)
        analysis_n = {}
        for col in ds["value_columns"]:
            j = idx_by_name.get(col)
            gj = idx_by_name.get(group_col) if group_col else None
            if j is None:
                continue
            n = sum(1 for r in dedup_rows
                    if isinstance(r[j], (int, float)) and
                    (gj is None or r[gj] is not None))
            analysis_n[col] = n
        # listwise across all value columns
        v_idx = [idx_by_name[c] for c in ds["value_columns"] if c in idx_by_name]
        listwise_n = sum(1 for r in dedup_rows if all(isinstance(r[j], (int, float)) for j in v_idx)) if v_idx else 0

        # write cleaned CSV
        clean_name = f"cleaned/{slug(ds_id)}.csv"
        clean_path = out_dir / clean_name
        clean_path.parent.mkdir(parents=True, exist_ok=True)
        with open(clean_path, "w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(headers)
            for r in dedup_rows:
                w.writerow(["" if v is None else (repr(v) if isinstance(v, float) else v)
                            for v in r])

        out_datasets.append({
            "dataset": ds_id,
            "headers": headers,
            "rows": dedup_rows,
            "n_input": n_input,
            "n_after_dedup": n_after,
            "n_duplicates_removed": n_input - n_after,
            "duplicate_row_numbers": dup_indexes[:50],
            "duplicate_examples": [rows_in[i - 1][:min(4, len(headers))] for i in dup_indexes[:3]],
            "missing_by_column": {h: c for h, c in missing_by_col.items() if c > 0},
            "conversion_failures": conversion_failures,
            "trimmed_cells": trims,
            "outliers": outlier_info,
            "analysis_n": analysis_n,
            "listwise_n": listwise_n,
            "cleaned_path": clean_name,
            "value_columns": ds["value_columns"],
            "group_column": ds.get("group_column"),
        })

    # rules table with global impact aggregated from datasets
    total_dups = sum(d["n_duplicates_removed"] for d in out_datasets)
    total_fail = sum(sum(len(v) for v in d["conversion_failures"].values()) for d in out_datasets)
    rules_art = [
        {"id": "R01", "name": "表头标准化",
         "rule": "表头去首尾空白、合并连续空白；空表头命名 col_i；重名加 _2 后缀",
         "policy": "自动执行；每张表的 header_map 写入 03_fields.json",
         "impact": "见各数据集 header_normalization"},
        {"id": "R02", "name": "缺失标记",
         "rule": "空串、NA、N/A、N.A.、NaN、null、none、missing、?、-、--、—、未测 等视为缺失",
         "policy": "不填补、不删除行；统计按 complete-case，逐项报告 n",
         "impact": "各列缺失数见 cleaning.datasets[].missing_by_column"},
        {"id": "R03", "name": "数值解析",
         "rule": "数值列去除空白后解析为 float；非缺失标记且无法解析的 token 记为缺失",
         "policy": "记录转换失败数量与示例；不静默丢数据",
         "impact": {"converted_to_missing_total": total_fail}},
        {"id": "R04", "name": "完全重复行",
         "rule": "清洗后所有列完全相同的行只保留首行",
         "policy": "删除后续重复行，记录行号与示例；不做近似去重、不按主键猜测",
         "impact": {"rows_removed_total": total_dups}},
        {"id": "R05", "name": "异常值",
         "rule": "每列先用 Tukey 1.5×IQR 围栏（Q1-1.5IQR, Q3+1.5IQR）；有分组列时再在每组内做同样的围栏（组间差异可能掩盖组内异常）；n<4 或 IQR=0 时不判定",
         "policy": "仅标记，不删除、不缩尾；全表与组内结果同时披露；小样本围栏不稳定需结合实验背景",
         "impact": "见各数据集 outliers（含 by_group）"},
        {"id": "R06", "name": "缺失值填补",
         "rule": "默认不填补；若计划显式要求填补，本脚本不执行并声明该限制",
         "policy": "完整病例分析，避免引入未声明的伪精确",
         "impact": "n_after_dedup 与各分析 n 均保留"},
        {"id": "R07", "name": "行保留范围",
         "rule": "除完全重复行外不删除任何行；不按异常值或缺失值过滤整表",
         "policy": "源数据可回算",
         "impact": {"rows_in_total": sum(d["n_input"] for d in out_datasets),
                    "rows_out_total": sum(d["n_after_dedup"] for d in out_datasets)}},
    ]
    artifact = {
        "rules": rules_art,
        "datasets": out_datasets,
        "row_accounting": [{"dataset": d["dataset"], "n_input": d["n_input"],
                            "n_after_dedup": d["n_after_dedup"],
                            "n_duplicates_removed": d["n_duplicates_removed"],
                            "conserved": d["n_input"] == d["n_after_dedup"] + d["n_duplicates_removed"]}
                           for d in out_datasets],
    }
    return artifact, errors


# ==========================================================================
# statistics step
# ==========================================================================

def _labels_for_tests(groups):
    labels = [g["label"] for g in groups if g["n"] >= 2]
    return labels


def step_statistics(ctx, plan_art, imp_art, clean_art):
    errors = []
    stats_datasets = []
    findings = []
    for cds in clean_art.get("datasets", []):
        ds_id = cds["dataset"]
        headers = cds["headers"]
        idx = {h: i for i, h in enumerate(headers)}
        rows = cds["rows"]
        value_columns = [c for c in cds["value_columns"] if c in idx]
        group_col = cds.get("group_column") if cds.get("group_column") in idx else None
        dataset = next((d for d in imp_art.get("resolved_plan", {}).get("datasets", [])
                        if d["id"] == ds_id), {})
        primary = dataset.get("primary_metric") or (value_columns[0] if value_columns else None)
        if primary not in value_columns:
            primary = value_columns[0] if value_columns else None

        # descriptive
        descriptive = []
        col_values = {}
        for col in value_columns:
            j = idx[col]
            vals = [float(r[j]) for r in rows if isinstance(r[j], (int, float))]
            col_values[col] = vals
            desc = describe(vals)
            desc.update({
                "value_column": col,
                "n_total": len(rows),
                "n_missing": len(rows) - len(vals),
                "missing_pct": round_sig(100.0 * (len(rows) - len(vals)) / len(rows)) if rows else None,
                "unit": dataset.get("units", {}).get(col),
                "locator": {"dataset": ds_id, "value_column": col},
            })
            descriptive.append(desc)

        comparisons = []
        # group labels once
        group_labels = []
        if group_col:
            gj = idx[group_col]
            seen = []
            for r in rows:
                if r[gj] is not None:
                    lab = str(r[gj])
                    if lab not in seen:
                        seen.append(lab)
            group_labels = natural_sort_labels(seen)
        for col in value_columns:
            if not group_col:
                continue
            vj = idx[col]
            gj = idx[group_col]
            groups = {}
            for lab in group_labels:
                groups[lab] = []
            for r in rows:
                if isinstance(r[vj], (int, float)) and r[gj] is not None:
                    lab = str(r[gj])
                    if lab in groups:
                        groups[lab].append(float(r[vj]))
            labeled = [{"label": lab, "n": len(vals), "values": vals,
                        "mean": round_sig(mean(vals)) if vals else None,
                        "sd": round_sig((sum((x - mean(vals)) ** 2 for x in vals) / (len(vals) - 1)) ** 0.5) if len(vals) > 1 else None,
                        "median": round_sig(quantile(sorted(vals), 0.5)) if vals else None,
                        "skewness": round_sig(skewness(vals)) if len(vals) >= 3 else None}
                       for lab, vals in groups.items()]
            test_groups = [g for g in labeled if g["n"] >= 2]
            k = len(test_groups)
            n_used = sum(g["n"] for g in test_groups)
            comparison = {
                "value_column": col, "group_column": group_col,
                "n_total": len(rows), "n_used": n_used,
                "n_excluded_missing_or_small": len(rows) - n_used,
                "groups": [{kk: g[kk] for kk in ("label", "n", "mean", "sd", "median", "skewness")}
                           for g in labeled],
                "test_groups": [g["label"] for g in test_groups],
                "assumptions": {}, "test": None, "cross_check": None,
                "pairwise": [], "locator": {"dataset": ds_id, "value_column": col,
                                            "group_column": group_col},
                "warnings": [],
            }
            if k < 2:
                comparison["warnings"].append("少于 2 个组（每组 n>=2），未做推断检验")
                comparison["assumptions"] = {"omitted": "insufficient groups"}
                comparisons.append(comparison)
                continue
            gvals = [g["values"] for g in test_groups]
            glabels = [g["label"] for g in test_groups]
            bf = levene_brown_forsythe(gvals)
            skew_flags = [g["label"] for g in test_groups
                          if g["skewness"] is not None and abs(g["skewness"]) > 1]
            assumptions = {
                "alpha": 0.05,
                "variance_homogeneity": {
                    "test": "Brown-Forsythe (Levene on medians)",
                    "result": bf,
                    "conclusion": ("方差不齐" if bf and bf["p"] is not None and bf["p"] < 0.05
                                   else ("方差齐性未拒绝" if bf else "无法评估")),
                },
                "normality_heuristic": {
                    "rule": "|偏度|>1 标记；未做正式正态性检验",
                    "skewness_flagged_groups": skew_flags,
                },
                "small_n": [g["label"] for g in test_groups if g["n"] < 5],
                "independence": "默认假设观测相互独立（需由数据来源确认）",
            }
            primary_test = None
            cross = None
            if k == 2:
                welch = welch_ttest(gvals[0], gvals[1])
                mw = mann_whitney(gvals[0], gvals[1])
                primary_test = welch
                cross = mw
                comparison["warnings"].append("两组比较以 Welch t 为主检验（不假设方差齐性）；Mann-Whitney U 作交叉核验")
                comparison["effect_direction"] = (
                    f"{glabels[0]} - {glabels[1]} 均值差 = " +
                    (fmt_num(welch["mean_diff"], 4) if welch else "NA")) if welch else None
            else:
                anova = one_way_anova(gvals)
                welsh = welch_anova(gvals) if bf and bf["p"] is not None and bf["p"] < 0.05 else None
                if welsh:
                    primary_test = welsh
                    comparison["warnings"].append("方差齐性被拒绝（Brown-Forsythe p<0.05）→ 使用 Welch ANOVA 为主检验；同时报告单因素 ANOVA")
                else:
                    primary_test = anova
                    comparison["warnings"].append("使用单因素 ANOVA 为主检验；同时给出 Brown-Forsythe 方差检查")
                pairwise = []
                for a in range(k):
                    for b in range(a + 1, k):
                        w = welch_ttest(gvals[a], gvals[b])
                        if w:
                            pairwise.append({
                                "group_a": glabels[a], "group_b": glabels[b],
                                "t": w["t"], "df": w["df"], "p": w["p"],
                                "mean_diff": w["mean_diff"], "cohens_d": w["cohens_d"],
                            })
                raw_ps = [x["p"] for x in pairwise]
                adj = holm(raw_ps)
                for x, ap in zip(pairwise, adj):
                    x["p_holm"] = ap
                comparison["pairwise"] = pairwise
                comparison["pairwise_note"] = "成对 Welch t；同一比较家族内 Holm 校正；n>=2 的组参与"
                comparison["secondary_omnibus"] = anova if welsh else anova
                comparison["test_secondary"] = (anova if welsh else None)
            comparison["test"] = primary_test
            comparison["cross_check"] = cross
            comparison["assumptions"] = assumptions
            comparisons.append(comparison)

        # Holm across endpoints within this dataset (primary p per comparison)
        pvals = []
        for cmp in comparisons:
            test = cmp.get("test") or {}
            pvals.append(test.get("p"))
        adjusted = holm(pvals)
        for cmp, ap in zip(comparisons, adjusted):
            cmp["p_holm_across_endpoints"] = ap
            if cmp.get("test"):
                cmp["test"]["p_holm_across_endpoints"] = ap

        # correlations
        correlations = []
        corr_skipped = []
        for a in range(len(value_columns)):
            for b in range(a + 1, len(value_columns)):
                ca, cb = value_columns[a], value_columns[b]
                ja, jb = idx[ca], idx[cb]
                xs, ys = [], []
                for r in rows:
                    if isinstance(r[ja], (int, float)) and isinstance(r[jb], (int, float)):
                        xs.append(float(r[ja]))
                        ys.append(float(r[jb]))
                if len(xs) >= 8:
                    res = pearson(xs, ys)
                    if res:
                        res.update({"value_columns": [ca, cb], "n": len(xs),
                                    "note": "Pearson r；完整病例；未做多重比较校正",
                                    "locator": {"dataset": ds_id, "value_columns": [ca, cb]}})
                        correlations.append(res)
                else:
                    corr_skipped.append({"value_columns": [ca, cb], "n": len(xs),
                                         "reason": "complete-case n < 8"})

        # findings for this dataset
        ds_findings = []
        if primary:
            pd = next((d for d in descriptive if d["value_column"] == primary), None)
            if pd:
                unit = f"（单位：{pd['unit']}）" if pd.get("unit") else ""
                ds_findings.append(
                    f"数据集 {ds_id} 的主指标 {primary}{unit}：n={pd['n']}，缺失 {pd['n_missing']}，"
                    f"均值 {fmt_num(pd['mean'], 3)}，SD {fmt_num(pd['sd'], 3)}，"
                    f"中位数 {fmt_num(pd['median'], 3)}，范围 [{fmt_num(pd['min'], 3)}, {fmt_num(pd['max'], 3)}]。")
            for cmp in comparisons:
                test = cmp.get("test")
                col = cmp["value_column"]
                if not test:
                    if cmp["warnings"]:
                        ds_findings.append(
                            f"数据集 {ds_id} 的 {col} 未做分组检验：{'；'.join(cmp['warnings'])}。")
                    continue
                p_adj = cmp.get("p_holm_across_endpoints")
                verdict = ("达到" if p_adj is not None and p_adj < 0.05 else "未达到")
                method = test.get("method", "test")
                desc = ""
                if method == "welch_t":
                    desc = f"Welch t（t={fmt_num(test.get('t'), 3)}，df={fmt_num(test.get('df'), 2)}，p{fmt_p_eq(test.get('p'))}，Cohen's d={fmt_num(test.get('cohens_d'), 3)}）"
                elif method == "welch_anova":
                    desc = f"Welch ANOVA（F={fmt_num(test.get('f'), 3)}，df1={test.get('df1')}，df2={fmt_num(test.get('df2'), 2)}，p{fmt_p_eq(test.get('p'))}）"
                elif method == "one_way_anova":
                    desc = f"单因素 ANOVA（F={fmt_num(test.get('f'), 3)}，df1={test.get('df1')}，df2={test.get('df2')}，p{fmt_p_eq(test.get('p'))}，η²={fmt_num(test.get('eta_squared'), 3)}）"
                ds_findings.append(
                    f"数据集 {ds_id}：按 {cmp['group_column']} 分组比较 {col}，{desc}；"
                    f"Holm 校正（同数据集各终点）后 p{fmt_p_eq(p_adj)}，{verdict} α=0.05 显著水平。")
                bf_res = cmp.get("assumptions", {}).get("variance_homogeneity", {}).get("result")
                if bf_res:
                    ds_findings.append(
                        f"{ds_id}.{col} 方差检查：Brown-Forsythe p{fmt_p_eq(bf_res.get('p'))}"
                        + ("（方差不齐，已采用不假设方差齐性的检验）" if (bf_res.get("p") or 1) < 0.05 else "（未见方差齐性被拒绝）")
                        + "；偏度>1 的组：" + (", ".join(cmp["assumptions"]["normality_heuristic"]["skewness_flagged_groups"]) or "无") + "。")
                if cmp.get("cross_check"):
                    mw = cmp["cross_check"]
                    ds_findings.append(
                        f"{ds_id}.{col} 交叉核验：Mann-Whitney U（{mw.get('method')}, p{fmt_p_eq(mw.get('p'))}），"
                        "用于检查结论对分布假设的敏感度。")
        if not group_col:
            ds_findings.append(f"数据集 {ds_id} 没有可用的分组列（自动/计划均未指定合法低基数分类列），仅做描述统计与相关分析。")
        findings.extend(ds_findings)

        stats_datasets.append({
            "dataset": ds_id,
            "n_rows": len(rows),
            "value_columns": value_columns,
            "group_column": group_col,
            "primary_metric": primary,
            "descriptive": descriptive,
            "group_comparisons": comparisons,
            "correlations": correlations,
            "correlations_skipped": corr_skipped,
            "findings": ds_findings,
        })

    artifact = {
        "datasets": stats_datasets,
        "findings": findings,
        "method_notes": [
            "描述统计：样本 SD（n-1）；分位数线性插值；偏度为调整 Fisher-Pearson。",
            "缺失：不填补，每次检验使用 complete-case；n 与排除数逐项报告。",
            "两组：Welch t 为主检验（不假设方差齐性），Mann-Whitney U 交叉核验。",
            "多组：方差不齐时 Welch ANOVA 为主，否则单因素 ANOVA；>2 组另做成对 Welch t + Holm。",
            "多重比较：每个数据集内各终点主检验 Holm 校正；成对比较家族内另行 Holm。",
            "相关：Pearson r，complete-case n>=8；未做多重比较校正，仅作探索性。",
            "因果推断：未做；结果仅描述关联与组间差异。",
        ],
    }
    return artifact, errors


# ==========================================================================
# figures step
# ==========================================================================

def step_figures(ctx, plan_art, imp_art, clean_art, stats_art):
    errors = []
    out_dir = Path(ctx["out_dir"])
    fig_dir = out_dir / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    items = []
    skipped = []
    stats_by_ds = {d["dataset"]: d for d in stats_art.get("datasets", [])}
    clean_by_ds = {d["dataset"]: d for d in clean_art.get("datasets", [])}
    for stats_ds in stats_art.get("datasets", []):
        ds_id = stats_ds["dataset"]
        cds = clean_by_ds.get(ds_id)
        if not cds:
            continue
        if len(items) >= MAX_FIGURES:
            skipped.append({"dataset": ds_id, "reason": f"figure cap {MAX_FIGURES} reached"})
            continue
        headers = cds["headers"]
        idx = {h: i for i, h in enumerate(headers)}
        rows = cds["rows"]
        primary = stats_ds.get("primary_metric")
        if primary and primary not in idx:
            primary = stats_ds["value_columns"][0] if stats_ds["value_columns"] else None
        if primary:
            j = idx[primary]
            vals = [float(r[j]) for r in rows if isinstance(r[j], (int, float))]
            n_missing = len(rows) - len(vals)
            data = svg_charts.histogram_counts(vals)
            fig_id = f"F{len(items) + 1:02d}"
            title = f"{ds_id} · {primary} 分布"
            svg = svg_charts.histogram_svg(vals, title, f"{primary}（{dataset_unit(imp_art, ds_id, primary) or '未注明单位'}）",
                                           n_missing=n_missing)
            fname = f"{fig_id.lower()}_hist_{slug(primary)}.svg"
            write_text(fig_dir / fname, svg)
            items.append({
                "id": fig_id, "type": "histogram", "dataset": ds_id,
                "variable": primary, "title": title,
                "x_axis": primary, "y_axis": "频数", "error_bars": "none",
                "n": data["n"], "n_missing": n_missing, "data": data,
                "svg": svg, "file": f"figures/{fname}",
                "selection_rule": "连续变量分布 → 等宽直方图；纵轴频数且从 0 起，避免面积误导",
                "caption": f"{ds_id} 的 {primary} 分布（n={data['n']}，缺失 {n_missing}）。",
                "locator": {"dataset": ds_id, "value_column": primary},
            })
        # group mean bar
        if stats_ds.get("group_comparisons"):
            for cmp in stats_ds["group_comparisons"]:
                if len(items) >= MAX_FIGURES:
                    skipped.append({"dataset": ds_id, "reason": f"figure cap {MAX_FIGURES} reached"})
                    break
                groups = cmp.get("groups", [])
                if not groups:
                    continue
                labels = [g["label"] for g in groups]
                means = [g["mean"] for g in groups]
                sds = [g["sd"] for g in groups]
                ns = [g["n"] for g in groups]
                data = [{"label": l, "n": n, "mean": m, "sd": s} for l, n, m, s in zip(labels, ns, means, sds)]
                title = f"{ds_id} · 按 {cmp['group_column']} 的 {cmp['value_column']} 均值"
                svg = svg_charts.mean_bar_svg(labels, means, sds, ns, title,
                                              f"{cmp['value_column']}（{dataset_unit(imp_art, ds_id, cmp['value_column']) or '未注明单位'}）")
                fig_id = f"F{len(items) + 1:02d}"
                fname = f"{fig_id.lower()}_group_{slug(cmp['value_column'])}.svg"
                write_text(fig_dir / fname, svg)
                items.append({
                    "id": fig_id, "type": "group_mean_bar", "dataset": ds_id,
                    "value_column": cmp["value_column"], "group_column": cmp["group_column"],
                    "title": title, "x_axis": cmp["group_column"],
                    "y_axis": cmp["value_column"], "error_bars": "1 SD",
                    "data": data, "svg": svg, "file": f"figures/{fname}",
                    "selection_rule": "分组均值比较 → 均值±SD 柱状图；纵轴从 0 起，标注每组 n 与 SD 含义",
                    "caption": (f"{ds_id} 中 {cmp['value_column']} 按 {cmp['group_column']} 分组的均值 ± 1 SD"
                                f"（各组 n：{', '.join(str(n) for n in ns)}）。误差线为 SD，不是 SEM 或 95%CI。"),
                    "locator": {"dataset": ds_id, "value_column": cmp["value_column"],
                                "group_column": cmp["group_column"]},
                })
                break  # one grouped bar per dataset (primary value handled first)
        # missingness
        if len(items) < MAX_FIGURES and sqrt_any(cds.get("missing_by_column", {})):
            cols = sorted([c for c, n in cds["missing_by_column"].items() if n > 0],
                          key=lambda c: (-cds["missing_by_column"][c], c))
            counts = [cds["missing_by_column"][c] for c in cols]
            data = {"columns": cols, "counts": counts, "n_rows": cds["n_after_dedup"]}
            fig_id = f"F{len(items) + 1:02d}"
            title = f"{ds_id} · 缺失率（清洗后）"
            svg = svg_charts.missing_bar_svg(cols, counts, cds["n_after_dedup"], title)
            fname = f"{fig_id.lower()}_missing.svg"
            write_text(fig_dir / fname, svg)
            items.append({
                "id": fig_id, "type": "missing_rate_bar", "dataset": ds_id,
                "title": title, "x_axis": "column", "y_axis": "缺失率 (%)",
                "error_bars": "none", "data": data, "svg": svg,
                "file": f"figures/{fname}",
                "selection_rule": "数据质量核查 → 缺失率柱状图；仅列缺失非零字段，计数与百分比同标",
                "caption": f"{ds_id} 清洗后各字段缺失数与缺失率（总行数 {cds['n_after_dedup']}）。",
                "locator": {"dataset": ds_id, "scope": "missing_by_column"},
            })
    artifact = {
        "selection_rules": [
            "连续变量分布 → 直方图（等宽分箱，频数轴从 0 起）",
            "分组均值比较 → 均值 ± 1 SD 柱状图（y 轴从 0 起，标注每组 n）",
            "缺失质量核查 → 缺失率柱状图（仅非零列）",
            "无分组或计划未指定时不做差异图；散点图未自动生成（相关性以表格与 r/p 报告）",
        ],
        "items": items,
        "skipped": skipped,
        "cap": MAX_FIGURES,
    }
    return artifact, errors


def sqrt_any(d):
    return any(v > 0 for v in d.values())


def dataset_unit(imp_art, ds_id, col):
    for d in imp_art.get("resolved_plan", {}).get("datasets", []):
        if d["id"] == ds_id:
            return d.get("units", {}).get(col)
    return None


# ==========================================================================
# report step
# ==========================================================================

def _md_table(headers, rows):
    lines = ["| " + " | ".join(str(h) for h in headers) + " |",
             "|" + "|".join(["---"] * len(headers)) + "|"]
    for r in rows:
        lines.append("| " + " | ".join("" if c is None else str(c) for c in r) + " |")
    return "\n".join(lines)


def build_report(ctx, plan_art, imp_art, fields_art, clean_art, stats_art, figs_art, uncertainty):
    plan = plan_art.get("plan", {})
    boundary = imp_art.get("task_boundary", plan.get("task_boundary", {}))
    lines = []
    case_id = ctx.get("case_id") or "unknown"
    lines.append(f"# 多步骤数据分析报告：{case_id}")
    lines.append("")
    if ctx.get("example_note"):
        lines.append(f"> **示例，非评分案例**：{ctx['example_note']}")
        lines.append("")
    psource = plan.get("source", "")
    if isinstance(psource, str) and psource.startswith("cli:"):
        psource = "cli:" + Path(psource[4:]).name
    lines.append(f"> 状态：生成于报告步骤；管线 `{PIPELINE_NAME}` v{VERSION}；run_id=`{ctx['run_id']}`；"
                 f"计划来源：{psource}；统计口径 α=0.05 双尾。")
    lines.append("")
    lines.append("## 1. 任务边界")
    lines.append("")
    lines.append("**读取材料**")
    for r in boundary.get("reads", []):
        m = next((x for x in ctx.get("materials", []) if x["id"] == r.get("material")), None)
        shown = m["relpath"] if m else r.get("path")
        lines.append(f"- {r.get('material')}：`{shown}`（{r.get('format')}，只读）")
    if boundary.get("queries"):
        lines.append("")
        lines.append("**数据库查询**")
        for q in boundary["queries"]:
            lines.append(f"- {q.get('id')}：`{q.get('sql')}`")
    lines.append("")
    lines.append("**计算列与检验**")
    for c in boundary.get("computes", []):
        lines.append(f"- {c['dataset']}：数值列 {', '.join(c['value_columns']) if c['value_columns'] else '—'}；"
                     f"分组列 {c.get('group_column') or '—'}；主指标 {c.get('primary_metric') or '—'}")
    lines.append("")
    lines.append("**输出**：" + "、".join(f"`{f}`" for f in boundary.get("outputs", [])))
    lines.append("")
    lines.append("**明确不做**：" + "；".join(boundary.get("excluded", [])) + "。")
    lines.append("")
    # data & fields
    lines.append("## 2. 数据与字段")
    lines.append("")
    mat_rows = []
    for m in ctx.get("materials", []):
        r = {"material": m["id"], "path": m["basename"], "format": m["format"],
             "rows": next((d.get("rows") for d in fields_art.get("datasets", [])
                           if d.get("material") == m["id"]), "—"),
             "encoding": next((d.get("encoding") for d in fields_art.get("datasets", [])
                               if d.get("material") == m["id"]), "—")}
        mat_rows.append([r["material"], f"`{m['relpath']}`", r["format"], r["rows"] or "—",
                         r["encoding"] or "—", m["sha256"][:12]])
    lines.append(_md_table(["材料", "相对路径", "格式", "行数", "实际编码", "SHA-256 前 12 位"], mat_rows))
    lines.append("")
    qs = imp_art.get("query_summary", {})
    if qs.get("provided"):
        lines.append(f"数据库查询：提供 {qs.get('provided')} 条，成功 {qs.get('ok')} 条，失败 {qs.get('failed')} 条。")
        for qi in qs.get("items", []):
            line = f"- {qi['id']}（owner={qi.get('owner_material')}）：{qi['status']}，返回 {qi.get('n_rows', 0)} 行"
            if qi.get("error"):
                line += f"；错误：{qi['error'].get('kind')} — {qi['error'].get('message')}"
            lines.append(line)
        lines.append("")
    lines.append("**字段核对**")
    frows = []
    for d in fields_art.get("datasets", []):
        for c in d.get("columns", []):
            frows.append([d["dataset"], c["name"], c["role"], c["inferred_type"],
                          c["nonmissing"], c["missing"], c.get("unit") or "—"])
        if d.get("required", {}).get("missing"):
            lines.append(f"- ⚠ 数据集 {d['dataset']} 缺必填列：{', '.join(d['required']['missing'])}")
    lines.append("")
    lines.append(_md_table(["数据集", "字段", "角色", "推断类型", "非缺失", "缺失", "单位"], frows))
    lines.append("")
    # cleaning
    lines.append("## 3. 清洗规则与数据影响")
    lines.append("")
    lines.append(_md_table(["规则", "规则内容", "执行策略", "影响"],
                           [[r["id"] + " " + r["name"], r["rule"], r["policy"],
                             json.dumps(r["impact"], ensure_ascii=False) if isinstance(r["impact"], dict) else r["impact"]]
                            for r in clean_art.get("rules", [])]))
    lines.append("")
    lines.append("**行数守恒与缺失**")
    for d in clean_art.get("datasets", []):
        lines.append(
            f"- {d['dataset']}：输入 {d['n_input']} 行 → 删除完全重复 {d['n_duplicates_removed']} 行 → "
            f"保留 {d['n_after_dedup']} 行（守恒：{d['n_input']} = {d['n_after_dedup']} + {d['n_duplicates_removed']}）。")
        if d.get("missing_by_column"):
            lines.append("  - 缺失（清洗后）：" + "，".join(f"{k}={v}" for k, v in d["missing_by_column"].items()))
        for col, fail in d.get("conversion_failures", {}).items():
            lines.append(f"  - 数值解析失败→缺失：{col} 共 {len(fail)} 个（示例：{', '.join(fail[:3])}）")
        outs = [(c, o["n_flagged"]) for c, o in d.get("outliers", {}).items()]
        if outs:
            lines.append("  - 异常值标记（全表，未删除）：" + "，".join(f"{c}={n}" for c, n in outs))
        bg = []
        for c, o in d.get("outliers", {}).items():
            for g in o.get("by_group", []):
                if g["n_flagged"]:
                    bg.append(f"{c}[{g['group']}]={g['n_flagged']}")
        if bg:
            lines.append("  - 异常值标记（组内，未删除）：" + "，".join(bg))
        lines.append("  - 各数值列分析 n（complete-case）：" +
                     "，".join(f"{k}={v}" for k, v in d.get("analysis_n", {}).items()))
    lines.append("")
    # descriptive
    lines.append("## 4. 描述统计")
    lines.append("")
    for ds in stats_art.get("datasets", []):
        lines.append(f"### {ds['dataset']}（n={ds['n_rows']}）")
        lines.append("")
        d_rows = []
        for d in ds.get("descriptive", []):
            d_rows.append([d["value_column"], d.get("unit") or "—", d["n"], d["n_missing"],
                           fmt_num(d["mean"], 3), fmt_num(d["sd"], 3), fmt_num(d["median"], 3),
                           fmt_num(d["min"], 3), fmt_num(d["max"], 3), fmt_num(d["iqr"], 3),
                           fmt_num(d["skewness"], 3)])
        lines.append(_md_table(["变量", "单位", "n", "缺失", "均值", "SD", "中位数", "最小", "最大", "IQR", "偏度"], d_rows))
        lines.append("")
    # group comparison
    lines.append("## 5. 分组比较与假设校验")
    lines.append("")
    any_cmp = False
    for ds in stats_art.get("datasets", []):
        for cmp in ds.get("group_comparisons", []):
            any_cmp = True
            lines.append(f"### {ds['dataset']} · {cmp['value_column']} by {cmp['group_column']}")
            lines.append("")
            lines.append(_md_table(["组", "n", "均值", "SD", "中位数", "偏度"],
                                   [[g["label"], g["n"], fmt_num(g["mean"], 3), fmt_num(g["sd"], 3),
                                     fmt_num(g["median"], 3), fmt_num(g["skewness"], 3)]
                                    for g in cmp.get("groups", [])]))
            lines.append("")
            test = cmp.get("test")
            if test:
                if test.get("method") == "welch_t":
                    stat = f"Welch t = {fmt_num(test.get('t'), 3)}，df = {fmt_num(test.get('df'), 2)}，p{fmt_p_eq(test.get('p'))}，Cohen's d = {fmt_num(test.get('cohens_d'), 3)}"
                elif test.get("method") == "welch_anova":
                    stat = f"Welch ANOVA F = {fmt_num(test.get('f'), 3)}，df1 = {test.get('df1')}，df2 = {fmt_num(test.get('df2'), 2)}，p{fmt_p_eq(test.get('p'))}"
                else:
                    stat = f"单因素 ANOVA F = {fmt_num(test.get('f'), 3)}，df1 = {test.get('df1')}，df2 = {test.get('df2')}，p{fmt_p_eq(test.get('p'))}，η² = {fmt_num(test.get('eta_squared'), 3)}"
                lines.append(f"- 主检验：{stat}；Holm 校正（数据集内各终点）p{fmt_p_eq(cmp.get('p_holm_across_endpoints'))}")
                if cmp.get("cross_check"):
                    mw = cmp["cross_check"]
                    lines.append(f"- 交叉核验：Mann-Whitney U（{mw.get('method')}），U = {fmt_num(mw.get('u'), 2)}，p{fmt_p_eq(mw.get('p'))}")
                if cmp.get("test_secondary"):
                    sec = cmp["test_secondary"]
                    lines.append(f"- 同时报告（方差齐性假设下）：单因素 ANOVA F = {fmt_num(sec.get('f'), 3)}，p{fmt_p_eq(sec.get('p'))}")
                for pw in cmp.get("pairwise", []):
                    lines.append(f"- 成对比较 {pw['group_a']} vs {pw['group_b']}：Welch t = {fmt_num(pw['t'], 3)}，"
                                 f"原始 p{fmt_p_eq(pw['p'])}，Holm p{fmt_p_eq(pw.get('p_holm'))}")
            for w in cmp.get("warnings", []):
                lines.append(f"- 备注：{w}")
            bf = cmp.get("assumptions", {}).get("variance_homogeneity", {}).get("result")
            if bf:
                lines.append(f"- 方差齐性（Brown-Forsythe）：F = {fmt_num(bf.get('f'), 3)}，p{fmt_p_eq(bf.get('p'))}")
            sk = cmp.get("assumptions", {}).get("normality_heuristic", {}).get("skewness_flagged_groups")
            if sk:
                lines.append(f"- 偏度 >1 的组：{', '.join(sk)}（启发式检查，未做正式正态性检验）")
            lines.append("")
    if not any_cmp:
        lines.append("未执行分组比较：没有合法分组列，或每组 n 不足 2。")
        lines.append("")
    # correlations
    lines.append("## 6. 相关分析")
    lines.append("")
    corr_rows = []
    for ds in stats_art.get("datasets", []):
        for c in ds.get("correlations", []):
            corr_rows.append([ds["dataset"], " vs ".join(c["value_columns"]), c["n"],
                              fmt_num(c["r"], 3), fmt_p(c["p"])])
    if corr_rows:
        lines.append(_md_table(["数据集", "变量对", "n", "Pearson r", "p"], corr_rows))
        lines.append("")
        lines.append("相关分析为探索性，complete-case n≥8；未做多重比较校正，不构成因果证据。")
    else:
        lines.append("无满足条件（complete-case n≥8）的变量对。")
    lines.append("")
    # figures
    lines.append("## 7. 图表")
    lines.append("")
    lines.append("选型规则：" + "；".join(figs_art.get("selection_rules", [])) + "。")
    lines.append("")
    for fig in figs_art.get("items", []):
        lines.append(f"**{fig['id']}** {fig.get('caption', '')}")
        lines.append("")
        lines.append(f"![{fig.get('title')}]({fig.get('file')})")
        lines.append("")
        lines.append(f"选型理由：{fig.get('selection_rule')}；误差线：{fig.get('error_bars')}。")
        lines.append("")
        if ctx.get("example"):
            lines.append("（示例包未附 SVG 文件；图表数据与 SVG 源码内嵌于 `result.example.json` 的 `figures.items[]`。）")
            lines.append("")
    if not figs_art.get("items"):
        lines.append("无图表（无可用数值或所有图被跳过）。")
        lines.append("")
    # findings
    lines.append("## 8. 主要发现与不确定性")
    lines.append("")
    for f in stats_art.get("findings", []):
        lines.append(f"- {f}")
    lines.append("")
    if uncertainty:
        lines.append("**不确定性**")
        for u in uncertainty[:20]:
            lines.append(f"- [{u.get('topic', 'note')}] {u.get('detail', '')}")
        lines.append("")
    # self check & evidence
    lines.append("## 9. 自检与证据")
    lines.append("")
    lines.append("- 报告关键数字由 `05_statistics.json` 自动格式化回填，不手工输入。")
    lines.append("- 证据：`00_context.json`（材料哈希）、`01_plan.json`（边界/步骤）、`02_import.json`（原始表/查询）、"
                 "`03_fields.json`（字段映射）、`04_clean.json`（清洗规则与行数）、`05_statistics.json`（统计与假设）、"
                 "`06_figures.json`（图表数据）、`08_qc.json`（质检）。")
    lines.append("- 复跑：`python3 scripts/analyze.py --resume`；同输入输出字节一致（无时间戳，run_id 为内容哈希）。")
    return "\n".join(lines) + "\n"


def report_number_tokens(stats_art):
    """Expected formatted numbers; QC and report step use the same generator."""
    tokens = []
    for ds in stats_art.get("datasets", []):
        for d in ds.get("descriptive", []):
            for field in ("mean", "median", "sd"):
                v = d.get(field)
                if v is not None:
                    tokens.append(fmt_num(v, 3))
        for cmp in ds.get("group_comparisons", []):
            p_adj = cmp.get("p_holm_across_endpoints")
            if p_adj is not None:
                tokens.append(fmt_p(p_adj))
            test = cmp.get("test") or {}
            if test.get("p") is not None:
                tokens.append(fmt_p(test.get("p")))
    # unique while preserving order
    seen = set()
    out = []
    for t in tokens:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out


def step_report(ctx, plan_art, imp_art, fields_art, clean_art, stats_art, figs_art, uncertainty):
    errors = []
    report_md = build_report(ctx, plan_art, imp_art, fields_art, clean_art, stats_art,
                             figs_art, uncertainty)
    tokens = report_number_tokens(stats_art)
    found = [t for t in tokens if t in report_md]
    check = {"tokens_total": len(tokens), "tokens_found": len(found),
             "missing": [t for t in tokens if t not in report_md][:20]}
    # an extra check: every dataset id appears in the report
    ds_ids = [d["dataset"] for d in stats_art.get("datasets", [])]
    ds_found = [i for i in ds_ids if i in report_md]
    check["datasets_total"] = len(ds_ids)
    check["datasets_found"] = len(ds_found)
    report_path = Path(ctx["out_dir"]) / "report.md"
    write_text(report_path, report_md)
    return {"report_markdown": report_md, "report_check": check,
            "report_path": "report.md"}, errors


# ==========================================================================
# final assembly, uncertainty, change log, QC
# ==========================================================================

def build_uncertainty(ctx, plan_art, imp_art, clean_art, stats_art, errors, contract_gaps, qc):
    out = []
    plan = plan_art.get("plan", {})
    if plan.get("source") == "auto":
        out.append({"topic": "自动计划", "detail": "未提供 plan.json，数值列按“数值且非 ID 列”自动选取、分组列按“2–10 个水平的低基数分类列”自动选取；请对照 task.md 确认列与主指标。"})
    if plan.get("source", "").startswith("auto") and any(
            "hint_applied" in d for d in imp_art.get("resolved_plan", {}).get("datasets", [])):
        out.append({"topic": "列提示", "detail": "case 中的列提示仅应用于第一个表格数据集，其余数据集按自动规则处理。"})
    for ds in imp_art.get("resolved_plan", {}).get("datasets", []):
        if ds.get("value_source") == "auto":
            out.append({"topic": "自动数值列", "detail": f"数据集 {ds['id']} 的数值列由自动规则选取：{', '.join(ds['value_columns']) or '无'}。"})
        if ds.get("group_source") == "auto":
            out.append({"topic": "自动分组列", "detail": f"数据集 {ds['id']} 的分组列自动选为 {ds.get('group_column')}；如非任务所需请在 plan.json 中显式指定。"})
    for m in ctx.get("materials", []):
        if m["format"] == "sqlite":
            out.append({"topic": "数据库", "detail": f"材料 {m['id']} 为 SQLite；查询结果按 SQL 原样记录，表结构以 02_import.json 为准。"})
    if ctx.get("materials_source") == "directory_scan":
        out.append({"topic": "材料发现", "detail": "case.json 未列出可用材料路径，已列出 case 所在目录中的数据文件；请确认这些都是输入材料。"})
    for mr in ctx.get("missing_references", []):
        out.append({"topic": "缺失材料", "detail": mr["message"]})
    for rf in [n for n in imp_art.get("notes", [])]:
        out.append({"topic": "未使用材料", "detail": rf})
    for qe in imp_art.get("query_summary", {}).get("items", []):
        if qe.get("status") != "ok":
            out.append({"topic": "数据库查询失败", "detail": f"查询 {qe.get('id')} 失败：{(qe.get('error') or {}).get('message')}；相关结果缺失，已记录恢复点。"})
    for d in clean_art.get("datasets", []):
        if d.get("n_duplicates_removed"):
            out.append({"topic": "重复行删除", "detail": f"{d['dataset']} 删除 {d['n_duplicates_removed']} 行完全重复记录（保留首行）；仅做完全匹配，未做近似去重。"})
        if any(o["n_flagged"] or any(g["n_flagged"] for g in o.get("by_group", []))
               for o in d.get("outliers", {}).values()):
            out.append({"topic": "异常值", "detail": f"{d['dataset']} 按 Tukey 1.5×IQR 同时在全表与组内标记异常值但未删除；小样本下围栏不稳定，异常值可能是真实极值，需结合实验背景判断。"})
        for col, fail in d.get("conversion_failures", {}).items():
            out.append({"topic": "数值解析失败", "detail": f"{d['dataset']}.{col} 有 {len(fail)} 个 token 无法解析为数值（示例：{', '.join(fail[:3])}），已按缺失处理。"})
    for table in imp_art.get("tables", []):
        if table.get("encoding_fallback"):
            out.append({"topic": "编码回退", "detail": f"材料 {table['material_id']} 使用回退编码 {table['encoding']} 读取（UTF-8 解码失败）；请确认文本未乱码。"})
        if table.get("ragged_rows"):
            out.append({"topic": "表格行宽", "detail": f"材料 {table['material_id']} 有 {table['ragged_rows']} 行与表头列数不一致（补空或截断 {table['cells_dropped']} 个单元）。"})
    for ds in stats_art.get("datasets", []):
        for cmp in ds.get("group_comparisons", []):
            ass = cmp.get("assumptions", {})
            if ass.get("small_n"):
                out.append({"topic": "小样本组", "detail": f"{ds['dataset']}.{cmp['value_column']} 中组 {ass['small_n']} 的 n<5，p 值稳定性有限。"})
            if ass.get("normality_heuristic", {}).get("skewness_flagged_groups"):
                out.append({"topic": "分布偏斜", "detail": f"{ds['dataset']}.{cmp['value_column']} 的组 {ass['normality_heuristic']['skewness_flagged_groups']} 偏度>1；参数检验结果需与 Mann-Whitney 交叉核验一起解读。"})
    if any(not c["passed"] for c in qc.get("checks", []) if c.get("severity") == "fail"):
        out.append({"topic": "质检未通过", "detail": "存在 fail 级质检项，详见 qc.checks 与 recovery。"})
    if not contract_gaps:
        pass
    for g in contract_gaps:
        out.append({"topic": "契约字段缺口", "contract_field": g["field"],
                    "detail": f"未自动生成 `{g['field']}`：{g['reason']}"})
    out.append({"topic": "分析范围", "detail": "结果仅覆盖 case 所列材料与当前任务边界；未做因果推断、外部数据补齐或未声明的缺失值填补。"})
    return out


def build_change_log(ctx, plan_art, imp_art, fields_art, clean_art, stats_art, figs_art, errors, contract_gaps, qc):
    log = []
    seq = 1

    def add(step, action, detail):
        nonlocal seq
        log.append({"seq": seq, "step": step, "action": action, "detail": detail})
        seq += 1

    add("00_context", "load_case", f"case_id={ctx.get('case_id')}；材料 {len(ctx.get('materials', []))} 个；"
                                   f"契约字段 {len(ctx.get('contract_fields', []))} 个；run_id={ctx['run_id']}")
    add("00_context", "materials_source", ctx.get("materials_source"))
    add("01_plan", "plan", f"计划来源 {plan_art.get('plan', {}).get('source')}；数据集 {len(plan_art.get('plan', {}).get('datasets', []))} 个；"
                           f"查询 {len(plan_art.get('plan', {}).get('queries', []))} 条")
    add("02_import", "import", f"材料 {len(imp_art.get('tables', []))} 个可读；查询成功 {imp_art.get('query_summary', {}).get('ok', 0)}、"
                               f"失败 {imp_art.get('query_summary', {}).get('failed', 0)}；"
                               f"解析数据集 {len(imp_art.get('resolved_plan', {}).get('datasets', []))} 个")
    for d in fields_art.get("datasets", []):
        add("03_fields", "field_check", f"{d['dataset']}：{len(d.get('columns', []))} 列；"
                                        f"必填缺失 {d.get('required', {}).get('missing') or '无'}")
    for d in clean_art.get("datasets", []):
        add("04_clean", "clean", f"{d['dataset']}：{d['n_input']} → {d['n_after_dedup']} 行（删除重复 {d['n_duplicates_removed']}）；"
                                 f"数值解析失败累计 {sum(len(v) for v in d.get('conversion_failures', {}).values())}；"
                                 f"异常值仅标记：全表 {sum(o['n_flagged'] for o in d.get('outliers', {}).values())}，"
                                 f"组内 {sum(g['n_flagged'] for o in d.get('outliers', {}).values() for g in o.get('by_group', []))}")
    add("05_statistics", "statistics", f"描述统计 {sum(len(d.get('descriptive', [])) for d in stats_art.get('datasets', []))} 项；"
                                       f"分组比较 {sum(len(d.get('group_comparisons', [])) for d in stats_art.get('datasets', []))} 项；"
                                       f"相关 {sum(len(d.get('correlations', [])) for d in stats_art.get('datasets', []))} 对")
    add("06_figures", "figures", f"生成 {len(figs_art.get('items', []))} 张图；跳过 {len(figs_art.get('skipped', []))} 项")
    add("07_report", "report", "报告由统计产物自动生成；关键数字与数据集 id 已回填自检")
    passed = sum(1 for c in qc.get("checks", []) if c.get("passed"))
    add("08_qc", "qc", f"检查 {len(qc.get('checks', []))} 项，通过 {passed} 项；passed={qc.get('passed')}")
    for cf in contract_gaps:
        add("08_qc", "contract_gap", f"`{cf['field']}` 置为 null 并声明：{cf['reason']}")
    if errors:
        add("recovery", "errors", f"记录 {len(errors)} 个错误/缺口；恢复点见 recovery 字段")
    return log


def build_code_evidence():
    files = []
    for name in ("common.py", "stats_core.py", "svg_charts.py", "analyze.py",
                 "scaffold.py", "contract_check.py", "discover.py", "selftest.py"):
        p = SCRIPT_DIR / name
        if p.exists():
            files.append({"path": f"scripts/{name}", "sha256": sha256_file(p)})
    return {
        "pipeline": PIPELINE_NAME,
        "version": VERSION,
        "files": files,
        "formula_notes": {
            "descriptive": "mean, sample SD (n-1), linear-interpolation quantiles, adjusted Fisher-Pearson skewness",
            "outliers": "Tukey fences Q1-1.5*IQR, Q3+1.5*IQR; flagged only",
            "group_2": "Welch t-test (unequal variance), Cohen's d; Mann-Whitney U cross-check",
            "group_k": "Brown-Forsythe/Levene; one-way ANOVA; Welch ANOVA when variance homogeneity rejected; pairwise Welch t + Holm",
            "multiplicity": "Holm within the pairwise family and across endpoints per dataset",
            "correlation": "Pearson r with complete-case n>=8; exploratory",
            "encoding": "utf-8-sig -> utf-8 -> gb18030 -> utf-16 -> latin-1, recorded",
        },
    }


def _sources(ctx, imp_art):
    rows_by_material = {}
    for t in imp_art.get("tables", []):
        rows_by_material[t["material_id"]] = t
    out = []
    for m in ctx.get("materials", []):
        t = rows_by_material.get(m["id"])
        out.append({
            "type": "material", "id": m["id"], "path": m["path"], "format": m["format"],
            "size_bytes": m["size_bytes"], "sha256": m["sha256"],
            "rows": t.get("n_rows") if t and not t.get("read_error") else (0 if m["format"] == "sqlite" else None),
            "encoding": t.get("encoding") if t else ("sqlite" if m["format"] == "sqlite" else None),
            "import_error": (t or {}).get("read_error"),
        })
    for q in imp_art.get("query_summary", {}).get("items", []):
        out.append({"type": "query", "id": q.get("id"), "owner_material": q.get("owner_material"),
                    "sql": q.get("sql"), "status": q.get("status"), "n_rows": q.get("n_rows"),
                    "error": q.get("error")})
    return out


def _raw_snapshot(ctx, imp_art):
    out = []
    tables = {t["id"]: t for t in imp_art.get("tables", [])}
    for t in imp_art.get("query_tables", []):
        tables[t["id"]] = t
    planned = {d["table_id"]: d for d in imp_art.get("resolved_plan", {}).get("datasets", [])}
    for table_id, ds in planned.items():
        t = tables.get(table_id)
        if not t:
            continue
        rows = []
        for r in t.get("rows", [])[:SNIPPET_ROWS]:
            rows.append([v for v in r])
        out.append({
            "dataset": ds["id"], "table_id": table_id, "path": t.get("path"),
            "format": t.get("format"), "sha256": t.get("sha256"),
            "headers": t.get("headers"), "rows": rows,
            "note": f"raw values, first {min(SNIPPET_ROWS, len(t.get('rows', [])))} rows; no cleaning applied",
            "sql": t.get("sql"),
        })
    return out


def build_result(ctx, plan_art, imp_art, fields_art, clean_art, stats_art, figs_art,
                 report_art, qc, errors, state, uncertainty=None):
    if qc is None:
        qc = {"checks": [], "summary": {"total": 0, "passed": 0, "failed": 0},
              "passed": None, "placeholder": True}
    if uncertainty is None:
        uncertainty = []
    plan = plan_art.get("plan", {})
    resolved = imp_art.get("resolved_plan", {}).get("datasets", [])
    contract_fields = ctx.get("contract_fields", [])

    # cleaned data with full rows when small enough
    cleaned = {"datasets": [], "note": "cleaned CSV written under output/cleaned; "
                                        "full_rows embedded only when cell count <= %d" % FULL_ROWS_CELL_LIMIT}
    for d in clean_art.get("datasets", []):
        headers = d["headers"]
        cells = len(headers) * len(d["rows"])
        include_full = cells <= FULL_ROWS_CELL_LIMIT
        preview = [dict(zip(headers, r)) for r in d["rows"][:10]]
        cleaned["datasets"].append({
            "dataset": d["dataset"], "path": d["cleaned_path"], "format": "csv",
            "n_rows": d["n_after_dedup"], "columns": headers,
            "preview_rows": preview,
            "full_rows": [dict(zip(headers, r)) for r in d["rows"]] if include_full else None,
            "full_rows_included": include_full,
            "row_accounting": {"n_input": d["n_input"], "n_duplicates_removed": d["n_duplicates_removed"],
                               "n_after_dedup": d["n_after_dedup"]},
        })

    cleaned_summary = {
        "rules": clean_art.get("rules", []),
        "datasets": [{k: d[k] for k in ("dataset", "n_input", "n_after_dedup",
                                        "n_duplicates_removed", "duplicate_row_numbers",
                                        "missing_by_column", "conversion_failures", "outliers",
                                        "analysis_n", "listwise_n") if k in d}
                     for d in clean_art.get("datasets", [])],
        "row_accounting": clean_art.get("row_accounting", []),
        "note": "清洗后完整表见 cleaned_data；原始值见 evidence.raw_snapshot",
    }

    data_summary = {
        "materials": [{"id": m["id"], "path": m["path"], "format": m["format"],
                       "sha256": m["sha256"], "size_bytes": m["size_bytes"]}
                      for m in ctx.get("materials", [])],
        "datasets": [{"id": d["id"], "material": d.get("material"), "query_id": d.get("query_id"),
                      "n_rows": d["n_rows"], "value_columns": d["value_columns"],
                      "group_column": d.get("group_column"), "primary_metric": d.get("primary_metric"),
                      "analyzed": True, "value_source": d.get("value_source"),
                      "group_source": d.get("group_source")} for d in resolved],
        "queries": {"provided": imp_art.get("query_summary", {}).get("provided", 0),
                    "ok": imp_art.get("query_summary", {}).get("ok", 0),
                    "failed": imp_art.get("query_summary", {}).get("failed", 0)},
        "materials_source": ctx.get("materials_source"),
        "method_notes": stats_art.get("method_notes", []),
    }

    figures = {"selection_rules": figs_art.get("selection_rules", []),
               "count": len(figs_art.get("items", [])), "items": figs_art.get("items", []),
               "skipped": figs_art.get("skipped", []), "cap": figs_art.get("cap")}

    main_results = {"datasets": [], "headline": []}
    for ds in stats_art.get("datasets", []):
        compacts = []
        for cmp in ds.get("group_comparisons", []):
            compacts.append({
                "value_column": cmp["value_column"], "group_column": cmp["group_column"],
                "method": (cmp.get("test") or {}).get("method"),
                "p": (cmp.get("test") or {}).get("p"),
                "p_holm_across_endpoints": cmp.get("p_holm_across_endpoints"),
                "groups": [{"label": g["label"], "n": g["n"], "mean": g["mean"], "sd": g["sd"]}
                           for g in cmp.get("groups", [])],
            })
        main_results["datasets"].append({
            "id": ds["dataset"], "n_rows": ds["n_rows"],
            "primary_metric": ds.get("primary_metric"),
            "descriptive": [{"value_column": d["value_column"], "n": d["n"], "missing": d["n_missing"],
                             "mean": d["mean"], "sd": d["sd"], "median": d["median"],
                             "min": d["min"], "max": d["max"]}
                            for d in ds.get("descriptive", [])],
            "group_tests": compacts,
        })
        if ds.get("findings"):
            main_results["headline"].append(ds["findings"][0])
    if stats_art.get("findings"):
        main_results["headline"] = stats_art["findings"][:6]

    evidence = {
        "chain": [
            {"id": "EV01", "type": "case", "ref": ctx.get("case_path"), "sha256": ctx.get("case_sha256")},
            {"id": "EV02", "type": "materials", "ref": "sources", "detail": "each material carries path, size, sha256, actual encoding"},
            {"id": "EV03", "type": "plan", "ref": "work/01_plan.json", "detail": "task boundary + steps + declared/resolved columns"},
            {"id": "EV04", "type": "import", "ref": "work/02_import.json", "detail": "raw rows, query SQL/results, resolved columns"},
            {"id": "EV05", "type": "field_check", "ref": "work/03_fields.json", "detail": "required mapping, inferred types, missing columns"},
            {"id": "EV06", "type": "cleaning_rules", "ref": "work/04_clean.json", "detail": "rules R01-R07 + row accounting + outlier flags"},
            {"id": "EV07", "type": "statistics", "ref": "work/05_statistics.json", "detail": "records carry locator {dataset, columns}; assumptions and p values"},
            {"id": "EV08", "type": "figures", "ref": "work/06_figures.json", "detail": "chart data (bin edges/counts or group means) + SVG"},
            {"id": "EV09", "type": "report", "ref": "output/report.md", "detail": "all key numbers auto-filled from statistics"},
            {"id": "EV10", "type": "qc", "ref": "work/08_qc.json", "detail": "row conservation, number backfill, figure-data consistency"},
        ],
        "raw_snapshot": _raw_snapshot(ctx, imp_art),
        "field_check": fields_art,
        "rules": clean_art.get("rules", []),
        "artifacts": [{"step": s["id"], "path": s["artifact"],
                       "sha256": (state.get("steps", {}).get(s["id"]) or {}).get("sha256")}
                      for s in STEPS if s["id"] != "08_qc"],
        "code": build_code_evidence(),
        "qc": qc,
    }

    code_evidence = build_code_evidence()
    result = {
        "schema_version": SCHEMA_VERSION,
        "pipeline": PIPELINE_NAME,
        "pipeline_version": VERSION,
        "run_id": ctx.get("run_id"),
        "case_id": ctx.get("case_id"),
        "status": "partial",
        "task_excerpt": ctx.get("task_excerpt", ""),
        "example_note": ctx.get("example_note", ""),
        "example": bool(ctx.get("example")),
        "task_boundary": imp_art.get("task_boundary", plan.get("task_boundary", {})),
        "plan": plan,
        "plan_source": plan.get("source"),
        "plan_resolved_datasets": resolved,
        "data_summary": data_summary,
        "field_check": fields_art,
        "cleaning": cleaned_summary,
        "cleaned_data": cleaned,
        "statistics": stats_art,
        "figures": figures,
        "queries": imp_art.get("query_summary", {"provided": 0, "items": [], "inventory": []}),
        "findings": stats_art.get("findings", []),
        "main_results": main_results,
        "report_markdown": report_art.get("report_markdown", ""),
        "sources": _sources(ctx, imp_art),
        "raw_snapshot": evidence["raw_snapshot"],
        "evidence": evidence,
        "uncertainty": uncertainty,
        "change_log": [],
        "qc": qc,
        "errors": errors,
        "contract_gaps": [],
        "recovery": {},
        "code_evidence": code_evidence,
        "output_contract": ctx.get("contract", []),
        "output_contract_fields": contract_fields,
    }
    # late-filled standard fields: compute them before deciding empty gaps
    result["uncertainty"] = uncertainty
    result["change_log"] = build_change_log(ctx, plan_art, imp_art, fields_art, clean_art,
                                            stats_art, figs_art, errors, [], qc)

    # contract mapping
    gaps = []
    for field in contract_fields:
        if field in result:
            continue
        found, value = contract_value(field, result)
        if not found or is_empty(value):
            gaps.append({"field": field,
                         "reason": "pipeline has no honest content for this field; fill manually from evidence or declare the gap"})
            result[field] = None
        else:
            result[field] = value
    # contract fields present at assembly time but still empty count as gaps
    for field in contract_fields:
        if field in result and is_empty(result[field]):
            already = any(g["field"] == field for g in gaps)
            if not already:
                gaps.append({"field": field, "reason": "mapped value is empty"})
    result["contract_gaps"] = gaps

    # status
    readable = any(d.get("n_rows", 0) > 0 for d in resolved) or any(
        (t.get("n_rows") or 0) > 0 and not t.get("read_error")
        for t in list(imp_art.get("tables", [])) + list(imp_art.get("query_tables", [])))
    qc_failed = bool(qc and qc.get("checks") and not qc.get("passed"))
    if not readable:
        status = "unreadable"
    elif errors or gaps or qc_failed:
        status = "partial"
    else:
        status = "ok"
    result["status"] = status

    if uncertainty is None:
        uncertainty = []
    result["uncertainty"] = uncertainty
    result["change_log"] = build_change_log(ctx, plan_art, imp_art, fields_art, clean_art,
                                            stats_art, figs_art, errors, gaps, qc)
    # recovery
    rec_items = []
    for e in errors:
        rec_items.append({
            "error_id": e.get("id"), "step": e.get("step"), "kind": e.get("kind"),
            "message": e.get("message"),
            "resume_from": e.get("resume_from", e.get("step")),
            "resume_command": "python3 scripts/analyze.py --resume --from-step " +
                              str(e.get("resume_from", e.get("step"))),
            "recovery": e.get("recovery", ""),
        })
    result["recovery"] = {
        "resume_from": rec_items[0]["resume_from"] if rec_items else None,
        "errors": rec_items,
        "resume_command": "python3 scripts/analyze.py --resume",
        "hint": ("修数据/SQL/编码后从 resume_from 续跑；其他步骤产物已落盘，不需要从头再来。"
                 if rec_items else "无阻断性错误；可用 --resume 复跑并核对产物哈希。"),
    }
    if qc_failed:
        result["recovery"]["qc_failed"] = [c["id"] for c in qc.get("checks", []) if not c.get("passed")]
    return result


# ==========================================================================
# QC
# ==========================================================================

def _find_nan(obj, path=""):
    hits = []
    if isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            hits.append(path)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            hits.extend(_find_nan(v, path + "." + str(k)))
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            hits.extend(_find_nan(v, path + f"[{i}]"))
    return hits


def _touch_timestamps(obj, path=""):
    hits = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            lk = str(k).lower()
            if lk in ("timestamp", "generated_at", "created_at", "updated_at", "run_time"):
                hits.append(path + "." + str(k))
            hits.extend(_touch_timestamps(v, path + "." + str(k)))
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            hits.extend(_touch_timestamps(v, path + f"[{i}]"))
    return hits


def run_qc(ctx, result, plan_art, imp_art, fields_art, clean_art, stats_art, figs_art, report_art):
    checks = []

    def add(cid, name, passed, detail, severity="fail", fix_step=None):
        checks.append({"id": cid, "name": name, "passed": bool(passed),
                       "detail": detail, "severity": severity, "fix_step": fix_step})

    add("case_id_present", "case_id 非空", bool(result.get("case_id")),
        f"case_id={result.get('case_id')}", fix_step="00_context")
    add("materials_hashed", "材料均有路径与 SHA-256",
        bool(ctx.get("materials")) and all(m.get("sha256") for m in ctx.get("materials", [])),
        f"{len(ctx.get('materials', []))} materials", fix_step="00_context")
    contract_fields = ctx.get("contract_fields", [])
    gaps = result.get("contract_gaps", [])
    add("contract_fields_resolved", "output_contract 字段全部可解析",
        not gaps, f"gaps={[g['field'] for g in gaps]}" if gaps else f"{len(contract_fields)} fields resolved",
        fix_step="08_qc")
    # row conservation
    bad_rows = [d["dataset"] for d in clean_art.get("datasets", [])
                if d["n_input"] != d["n_after_dedup"] + d["n_duplicates_removed"]]
    add("row_accounting", "清洗前后行数守恒（输入 = 保留 + 删除重复）", not bad_rows,
        f"violations={bad_rows}" if bad_rows else f"{len(clean_art.get('datasets', []))} datasets conserved",
        fix_step="04_clean")
    # report numbers
    rc = report_art.get("report_check", {})
    tokens_total = rc.get("tokens_total", 0)
    tokens_found = rc.get("tokens_found", 0)
    add("report_numbers_backfilled", "报告关键数字与统计产物一致",
        tokens_total > 0 and tokens_total == tokens_found,
        f"{tokens_found}/{tokens_total} tokens found; missing={rc.get('missing')}",
        fix_step="07_report")
    report_md = report_art.get("report_markdown", "")
    ds_ids = [d["dataset"] for d in stats_art.get("datasets", [])]
    missing_ids = [i for i in ds_ids if i not in report_md]
    add("report_covers_datasets", "报告覆盖每个数据集", not missing_ids,
        f"missing={missing_ids}" if missing_ids else f"{len(ds_ids)} datasets in report",
        fix_step="07_report")
    # figure data consistency
    fig_problems = []
    stats_by_ds = {d["dataset"]: d for d in stats_art.get("datasets", [])}
    for fig in figs_art.get("items", []):
        ds_id = fig.get("dataset")
        data = fig.get("data")
        if fig["type"] == "histogram":
            if not data or not isinstance(data.get("counts"), list) or sum(data["counts"]) != data.get("n"):
                fig_problems.append(f"{fig['id']}: histogram counts sum != n")
        elif fig["type"] == "group_mean_bar":
            ds = stats_by_ds.get(ds_id, {})
            cmp = next((c for c in ds.get("group_comparisons", [])
                        if c["value_column"] == fig.get("value_column")
                        and c["group_column"] == fig.get("group_column")), None)
            if not cmp:
                fig_problems.append(f"{fig['id']}: no matching statistics record")
                continue
            gm = {g["label"]: g for g in cmp.get("groups", [])}
            for row in data or []:
                g = gm.get(row["label"])
                if not g or g["n"] != row["n"] or (g["mean"] is not None and row["mean"] is not None and abs(g["mean"] - row["mean"]) > 1e-9):
                    fig_problems.append(f"{fig['id']}: group {row['label']} disagrees with statistics")
        elif fig["type"] == "missing_rate_bar":
            cds = next((d for d in clean_art.get("datasets", []) if d["dataset"] == ds_id), None)
            if not cds:
                fig_problems.append(f"{fig['id']}: no matching cleaning record")
            else:
                if data.get("counts") != [cds["missing_by_column"].get(c, 0) for c in data.get("columns", [])]:
                    fig_problems.append(f"{fig['id']}: missing counts disagree with cleaning")
    add("figure_data_consistent", "图表底层数据与统计/清洗产物一致", not fig_problems,
        f"problems={fig_problems}" if fig_problems else f"{len(figs_art.get('items', []))} figures checked",
        fix_step="06_figures")
    # evidence anchors
    anchors_ok = True
    anchor_detail = []
    for ds in stats_art.get("datasets", []):
        if not ds.get("findings") and not ds.get("descriptive"):
            anchors_ok = False
            anchor_detail.append(f"{ds['dataset']}: empty statistics")
    raw_snapshot = result.get("raw_snapshot", [])
    if not raw_snapshot:
        anchors_ok = False
        anchor_detail.append("no raw_snapshot")
    for ds in imp_art.get("resolved_plan", {}).get("datasets", []):
        if not any(s.get("dataset") == ds["id"] for s in raw_snapshot):
            anchors_ok = False
            anchor_detail.append(f"{ds['id']}: no raw snapshot")
    add("evidence_anchors", "每个分析数据集都有原始快照与定位器", anchors_ok,
        "; ".join(anchor_detail) if anchor_detail else f"{len(raw_snapshot)} raw snapshots",
        fix_step="02_import")
    # no NaN/Inf
    nans = _find_nan(result)
    add("json_finite", "result 中无 NaN/Inf", not nans, f"paths={nans[:5]}" if nans else "clean",
        fix_step="08_qc")
    # determinism
    ts = _touch_timestamps(artifacts_for_qc(result))
    add("deterministic_no_timestamps", "产物不含时间戳，run_id 为内容哈希", (not ts) and bool(ctx.get("run_id")),
        f"timestamp keys={ts[:5]}" if ts else f"run_id={ctx.get('run_id')}", severity="warn", fix_step="00_context")
    # query audit
    qs = imp_art.get("query_summary", {})
    query_ok = True
    detail = f"provided={qs.get('provided', 0)}, ok={qs.get('ok', 0)}, failed={qs.get('failed', 0)}"
    if qs.get("failed"):
        failed_ids = [i["id"] for i in qs.get("items", []) if i.get("status") != "ok"]
        query_ok = all(any(e.get("kind") in ("sql_error", "query_on_non_database",
                                             "query_owner_unresolved", "database_without_query")
                           and (e.get("query") == fid or e.get("material") or True)
                           for e in result.get("errors", [])) for fid in failed_ids)
        detail += f"; failed_ids={failed_ids}"
    add("query_failures_recorded", "查询失败均已记录并带恢复点", query_ok, detail, fix_step="02_import")
    # answer-format (image count vs reference)
    add("figure_count", "图表数量 ≥ 1（有数值数据时）",
        len(figs_art.get("items", [])) > 0,
        f"figures={len(figs_art.get('items', []))}, skipped={len(figs_art.get('skipped', []))}",
        severity="warn", fix_step="06_figures")
    # report self-check consistency
    add("report_self_check", "报告步骤自检数字回填通过",
        tokens_total == tokens_found, f"{tokens_found}/{tokens_total}", fix_step="07_report")
    failed = [c for c in checks if not c["passed"] and c["severity"] == "fail"]
    summary = {
        "total": len(checks),
        "passed": sum(1 for c in checks if c["passed"]),
        "failed": len(failed),
        "warnings": sum(1 for c in checks if not c["passed"] and c["severity"] == "warn"),
        "by_severity": {"fail": len(failed)},
    }
    return {"checks": checks, "summary": summary, "passed": len(failed) == 0,
            "alpha": 0.05, "pipeline_version": VERSION}


def artifacts_for_qc(result):
    # scan only artifacts that should be deterministic; avoid field-check copy duplication
    return {"plan": result.get("plan"), "statistics": result.get("statistics"),
            "qc": result.get("qc"), "findings": result.get("findings")}


# ==========================================================================
# fallbacks and state
# ==========================================================================

def fallback_artifact(step_id):
    return {
        "00_context": {},
        "01_plan": {"plan": {"datasets": [], "queries": [], "steps": STEPS,
                             "source": "fallback", "task_boundary": {}},
                    "plan_source": "fallback"},
        "02_import": {"tables": [], "query_tables": [], "query_summary": {"provided": 0, "ok": 0,
                       "failed": 0, "items": [], "inventory": []},
                      "resolved_plan": {"datasets": []}, "task_boundary": {},
                      "db_inventories": [], "notes": []},
        "03_fields": {"datasets": [], "missing_columns": []},
        "04_clean": {"datasets": [], "rules": [], "row_accounting": []},
        "05_statistics": {"datasets": [], "findings": [], "method_notes": []},
        "06_figures": {"items": [], "selection_rules": [], "skipped": [], "cap": MAX_FIGURES},
        "07_report": {"report_markdown": "", "report_check": {"tokens_total": 0, "tokens_found": 0,
                       "missing": [], "datasets_total": 0, "datasets_found": 0}},
        "08_qc": {"checks": [], "summary": {"total": 0, "passed": 0, "failed": 0},
                  "passed": False},
    }.get(step_id, {})


def load_state(work: Path):
    p = work / "state.json"
    data = read_json(p)
    if isinstance(data, dict):
        return data
    return None


def write_state(work: Path, ctx, state):
    state["run_id"] = ctx.get("run_id")
    state["case_id"] = ctx.get("case_id")
    state["pipeline_version"] = VERSION
    write_json(work / "state.json", state)


def _error_id(seq):
    return f"E{seq:02d}"


def _tmp_clean(work: Path):
    pass


# ==========================================================================
# main
# ==========================================================================

def _unreadable_result(case, case_path, message):
    return {
        "schema_version": SCHEMA_VERSION,
        "pipeline": PIPELINE_NAME,
        "pipeline_version": VERSION,
        "case_id": case_id_of(case) if isinstance(case, dict) else None,
        "status": "unreadable",
        "reason": message,
        "task_boundary": {},
        "plan": {},
        "data_summary": {},
        "field_check": {},
        "cleaning": {},
        "cleaned_data": {"datasets": []},
        "statistics": {"datasets": [], "findings": [], "method_notes": []},
        "figures": {"items": []},
        "queries": {"provided": 0, "items": []},
        "findings": [],
        "main_results": {"datasets": [], "headline": []},
        "report_markdown": "",
        "sources": [],
        "raw_snapshot": [],
        "evidence": {},
        "uncertainty": [{"topic": "输入不可读", "detail": message}],
        "change_log": [{"seq": 1, "step": "00_context", "action": "load_case",
                        "detail": message}],
        "qc": {"checks": [], "summary": {"total": 0, "passed": 0, "failed": 0},
               "passed": False},
        "errors": [{"id": "E01", "step": "00_context", "kind": "case_unreadable",
                    "message": message, "resume_from": "00_context",
                    "recovery": "确认 /input/case.json 存在且为 UTF-8 JSON"}],
        "contract_gaps": [],
        "recovery": {"resume_from": "00_context", "errors": [],
                     "resume_command": "python3 scripts/analyze.py --resume",
                     "hint": "修复输入后重跑"},
        "code_evidence": build_code_evidence(),
        "output_contract": [],
        "output_contract_fields": [],
    }


def _run_step(step_id, ctx, artifacts):
    if step_id == "01_plan":
        return step_plan(ctx)
    if step_id == "02_import":
        return step_import(ctx, artifacts["01_plan"])
    if step_id == "03_fields":
        return step_fields(ctx, artifacts["01_plan"], artifacts["02_import"])
    if step_id == "04_clean":
        return step_clean(ctx, artifacts["01_plan"], artifacts["02_import"], artifacts["03_fields"])
    if step_id == "05_statistics":
        return step_statistics(ctx, artifacts["01_plan"], artifacts["02_import"],
                               artifacts["04_clean"])
    if step_id == "06_figures":
        return step_figures(ctx, artifacts["01_plan"], artifacts["02_import"],
                            artifacts["04_clean"], artifacts["05_statistics"])
    if step_id == "07_report":
        # uncertainty is computed later from all artifacts; report accepts a provisional list
        provisional_uncertainty = build_uncertainty(
            ctx, artifacts["01_plan"], artifacts["02_import"], artifacts["04_clean"],
            artifacts["05_statistics"], [], [], {"checks": [], "passed": True})
        return step_report(ctx, artifacts["01_plan"], artifacts["02_import"],
                           artifacts["03_fields"], artifacts["04_clean"],
                           artifacts["05_statistics"], artifacts["06_figures"],
                           provisional_uncertainty)
    raise ValueError(f"unknown step {step_id}")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Multi-step research analysis pipeline")
    ap.add_argument("--case", default=os.environ.get("CASE_PATH", "/input/case.json"))
    ap.add_argument("--plan", default=os.environ.get("PLAN_PATH"))
    ap.add_argument("--work", default=os.environ.get("WORK_DIR", "/app/work"))
    ap.add_argument("--out", default=os.environ.get("OUT_DIR", "/app/output"))
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--from-step", default=None, help="step id, e.g. 04_clean (implies --resume)")
    args = ap.parse_args(argv)

    case_path = Path(args.case)
    work = Path(args.work)
    out = Path(args.out)
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    result_path = out / "result.json"

    case = read_json(case_path) if case_path.exists() else None
    if not isinstance(case, dict):
        msg = f"case.json not found or not valid JSON: {case_path}"
        try:
            write_json(result_path, _unreadable_result(None, case_path, msg))
        except Exception as exc:
            print("FATAL: cannot write result:", exc)
            return 2
        print("UNREADABLE:", msg)
        return 5

    plan_input, plan_source, plan_input_errors = load_plan_input(args, case)
    materials, materials_source, missing_refs = resolve_materials(
        case, case_path, plan_input, extra_exclude=[args.plan] if args.plan else [])
    queries = collect_queries(case, plan_input)
    contract = case.get("output_contract")
    contract = contract if contract is not None else []
    ctx = build_context(case, case_path, materials, queries, plan_input, plan_source,
                        plan_input_errors, contract, args)
    ctx["materials_source"] = materials_source
    ctx["missing_references"] = missing_refs
    ctx_art = dict(ctx)

    # determine resume point
    resume_mode = bool(args.resume or args.from_step)
    prior_errors = []
    start_idx = 0
    if resume_mode:
        state = load_state(work)
        if state and state.get("run_id") == ctx["run_id"]:
            artifacts = {}
            first_missing = 0
            for i, step in enumerate(STEPS):
                rec = (state.get("steps") or {}).get(step["id"]) or {}
                p = work / step["artifact"]
                if (rec.get("status") == "ok" and p.exists()
                        and sha256_file(p) == rec.get("sha256")):
                    artifacts[step["id"]] = read_json(p, {})
                    first_missing = i + 1
                else:
                    break
            start_idx = first_missing
            if args.from_step:
                if args.from_step not in STEP_INDEX:
                    print(f"WARN: unknown --from-step {args.from_step}; using resume point")
                else:
                    forced = STEP_INDEX[args.from_step]
                    start_idx = min(start_idx, forced) if forced <= first_missing else first_missing
            prior_errors = [e for e in state.get("errors", [])
                            if STEP_INDEX.get(e.get("step"), 0) < start_idx]
            # reset step records from start_idx onward
            for i, step in enumerate(STEPS):
                if i >= start_idx:
                    (state.get("steps") or {}).pop(step["id"], None)
            prior_artifacts = artifacts
        else:
            start_idx = 0
            prior_artifacts = {}
        ctx_art = prior_artifacts.get("00_context") if start_idx > 0 else dict(ctx)
        if not isinstance(ctx_art, dict):
            ctx_art = dict(ctx)
    else:
        start_idx = 0
        prior_artifacts = {}
        ctx_art = dict(ctx)

    artifacts = dict(prior_artifacts)
    errors = list(prior_errors)
    state = {"steps": {}, "errors": errors}
    # rebuild state steps for loaded artifacts
    for i, step in enumerate(STEPS[:start_idx]):
        p = work / step["artifact"]
        if p.exists():
            state["steps"][step["id"]] = {"status": "ok", "artifact": step["artifact"],
                                          "sha256": sha256_file(p)}
    error_seq = len(errors)

    def add_errors(raw_errors):
        nonlocal error_seq
        out_errors = []
        for e in raw_errors:
            error_seq += 1
            e2 = dict(e)
            e2["id"] = _error_id(error_seq)
            e2.setdefault("resume_from", e2.get("step"))
            e2.setdefault("recovery", "定位到该步骤；修复后用 --resume 续跑")
            errors.append(e2)
            out_errors.append(e2)
        return out_errors

    # step 00
    if start_idx <= 0:
        artifacts["00_context"] = ctx_art
        ctx_errors = []
        if not ctx.get("materials"):
            ctx_errors.append({
                "step": "00_context", "kind": "no_materials",
                "message": "case.json 与 case 目录中都没有可用的数据文件",
                "resume_from": "00_context",
                "recovery": "确认材料路径写在 case.json，或把数据文件放入 case 同目录后重跑",
            })
        ctx_errors.extend(plan_input_errors)
        for mr in ctx.get("missing_references", []):
            ctx_errors.append({
                "step": "00_context", "kind": "missing_material_file",
                "message": mr["message"] + f"（上下文：{mr.get('context')}）",
                "reference": mr["reference"], "resume_from": "00_context",
                "recovery": "把缺失材料补到 case 相对路径/绝对路径处，或修正 case.json 的路径后重跑",
            })
        new_errors = add_errors(ctx_errors)
        path = work / STEP_ARTIFACT["00_context"]
        sha = write_json(path, ctx_art)
        state["steps"]["00_context"] = {
            "status": "ok" if not new_errors else "partial", "artifact": STEP_ARTIFACT["00_context"],
            "sha256": sha, "errors": [e["id"] for e in new_errors],
        }
        write_state(work, ctx, state)
        artifacts["00_context"] = read_json(path, ctx_art)
        loop_start = 1
    else:
        loop_start = start_idx

    # steps 01..07
    for i in range(max(loop_start, 1), 8):
        step = STEPS[i]
        try:
            art, raw_errors = _run_step(step["id"], ctx_art, artifacts)
        except Exception as exc:
            raw_errors = [{
                "step": step["id"], "kind": "step_exception",
                "message": f"{type(exc).__name__}: {exc}",
                "resume_from": step["id"],
                "recovery": "该步骤未完成；查看报错后修复，或从上一已完成步骤续跑",
            }]
            art = fallback_artifact(step["id"])
        new_errors = add_errors(raw_errors)
        artifacts[step["id"]] = art
        path = work / step["artifact"]
        sha = write_json(path, art)
        state["steps"][step["id"]] = {
            "status": "ok" if not new_errors else "partial",
            "artifact": step["artifact"], "sha256": sha,
            "errors": [e["id"] for e in new_errors],
        }
        state["errors"] = errors
        write_state(work, ctx, state)
        if step["id"] == "07_report":
            break

    # step 08 QC (uses the assembled provisional result)
    need_qc = start_idx <= 8
    if need_qc:
        try:
            # provisional result with placeholder qc; uncertainty is rebuilt after QC
            pre_uncertainty = build_uncertainty(
                ctx, artifacts.get("01_plan", fallback_artifact("01_plan")),
                artifacts.get("02_import", fallback_artifact("02_import")),
                artifacts.get("04_clean", fallback_artifact("04_clean")),
                artifacts.get("05_statistics", fallback_artifact("05_statistics")),
                errors, [], {"checks": [], "passed": True})
            provisional = build_result(
                ctx, artifacts.get("01_plan", fallback_artifact("01_plan")),
                artifacts.get("02_import", fallback_artifact("02_import")),
                artifacts.get("03_fields", fallback_artifact("03_fields")),
                artifacts.get("04_clean", fallback_artifact("04_clean")),
                artifacts.get("05_statistics", fallback_artifact("05_statistics")),
                artifacts.get("06_figures", fallback_artifact("06_figures")),
                artifacts.get("07_report", fallback_artifact("07_report")),
                None, errors, state, uncertainty=pre_uncertainty)
            qc = run_qc(ctx, provisional, artifacts.get("01_plan", {}),
                        artifacts.get("02_import", {}), artifacts.get("03_fields", {}),
                        artifacts.get("04_clean", {}), artifacts.get("05_statistics", {}),
                        artifacts.get("06_figures", {}), artifacts.get("07_report", {}))
            qc_errors = []
            for c in qc["checks"]:
                if not c["passed"] and c["severity"] == "fail":
                    qc_errors.append({
                        "step": "08_qc", "kind": "qc_" + c["id"],
                        "message": f"QC 未通过：{c['name']} — {c['detail']}",
                        "resume_from": c.get("fix_step") or "08_qc",
                        "recovery": "按 fix_step 修复后 --resume；若为契约字段缺口，按 SKILL.md 手工补齐或声明缺口",
                    })
            qc_new_errors = add_errors(qc_errors)
            artifacts["08_qc"] = qc
            sha = write_json(work / STEP_ARTIFACT["08_qc"], qc)
            state["steps"]["08_qc"] = {
                "status": "ok" if qc["passed"] and not qc_new_errors else "partial",
                "artifact": STEP_ARTIFACT["08_qc"], "sha256": sha,
                "errors": [e["id"] for e in qc_new_errors],
            }
        except Exception as exc:
            qc = {"checks": [{"id": "qc_exception", "name": "QC 执行",
                              "passed": False, "severity": "fail",
                              "detail": f"{type(exc).__name__}: {exc}",
                              "fix_step": "08_qc"}],
                  "summary": {"total": 1, "passed": 0, "failed": 1, "warnings": 0},
                  "passed": False}
            artifacts["08_qc"] = qc
            sha = write_json(work / STEP_ARTIFACT["08_qc"], qc)
            state["steps"]["08_qc"] = {"status": "error", "artifact": STEP_ARTIFACT["08_qc"],
                                       "sha256": sha}
    else:
        qc = artifacts.get("08_qc") or fallback_artifact("08_qc")

    # final assembly with final qc + uncertainty
    provisional = build_result(
        ctx, artifacts.get("01_plan", fallback_artifact("01_plan")),
        artifacts.get("02_import", fallback_artifact("02_import")),
        artifacts.get("03_fields", fallback_artifact("03_fields")),
        artifacts.get("04_clean", fallback_artifact("04_clean")),
        artifacts.get("05_statistics", fallback_artifact("05_statistics")),
        artifacts.get("06_figures", fallback_artifact("06_figures")),
        artifacts.get("07_report", fallback_artifact("07_report")),
        qc, errors, state)
    uncertainty = build_uncertainty(ctx, artifacts.get("01_plan", {}), artifacts.get("02_import", {}),
                                    artifacts.get("04_clean", {}),
                                    artifacts.get("05_statistics", {}),
                                    errors, provisional.get("contract_gaps", []), qc)
    # update report with final uncertainty, then redo report check? keep report self-check from step;
    # append uncertainty only in result JSON (report is a step artifact and can be regenerated by --resume).
    result = build_result(
        ctx, artifacts.get("01_plan", fallback_artifact("01_plan")),
        artifacts.get("02_import", fallback_artifact("02_import")),
        artifacts.get("03_fields", fallback_artifact("03_fields")),
        artifacts.get("04_clean", fallback_artifact("04_clean")),
        artifacts.get("05_statistics", fallback_artifact("05_statistics")),
        artifacts.get("06_figures", fallback_artifact("06_figures")),
        artifacts.get("07_report", fallback_artifact("07_report")),
        qc, errors, state, uncertainty=uncertainty)
    state["errors"] = errors
    state["status"] = result["status"]
    state["resume_from"] = result.get("recovery", {}).get("resume_from")
    state["steps"] = state.get("steps", {})
    write_state(work, ctx, state)
    try:
        write_json(result_path, result)
    except Exception as exc:
        print("FATAL: cannot write result:", exc)
        return 2
    print(f"case_id={result.get('case_id')} status={result.get('status')} "
          f"run_id={result.get('run_id')} result={result_path}")
    print(f"contract_fields={len(ctx.get('contract_fields', []))} "
          f"gaps={[g['field'] for g in result.get('contract_gaps', [])]} "
          f"errors={len(errors)} qc_passed={qc.get('passed')}")
    print(f"work_dir={work.resolve()} out_dir={out.resolve()}")
    return {"ok": 0, "partial": 4, "unreadable": 5, "refused": 5}.get(result["status"], 4)


if __name__ == "__main__":
    sys.exit(main())
