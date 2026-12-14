#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""common.py — deterministic JSON / hashing helpers shared by the pipeline.

Pure standard library. No timestamps are embedded in artifacts, so the same
input bytes always produce the same artifact bytes (run_id is a content hash).
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path

PIPELINE_NAME = "multistep-research-analysis"
PIPELINE_VERSION = "1.0.0"
SCHEMA_VERSION = "result/v1"

DATA_EXTS = (".csv", ".tsv", ".json", ".db", ".sqlite", ".sqlite3")

# Tokens treated as missing by the cleaning step (case-insensitive, stripped).
MISSING_TOKENS = {
    "", "na", "n/a", "n.a.", "nan", "null", "none", "missing", "?",
    "-", "--", "—", "not available", "not applicable", "未测", "缺失",
}

# Standard result fields always present, whether or not the case names them.
STANDARD_FIELDS = [
    "case_id", "status", "task_boundary", "plan", "data_summary", "field_check",
    "cleaning", "cleaned_data", "statistics", "figures", "queries", "findings",
    "main_results", "report_markdown", "sources", "evidence", "uncertainty",
    "change_log", "qc", "contract_gaps", "recovery", "code_evidence",
]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_json(obj) -> str:
    return sha256_text(json.dumps(obj, ensure_ascii=False, sort_keys=True,
                                  separators=(",", ":"), allow_nan=False))


def read_json(path, default=None):
    p = Path(path)
    try:
        return json.loads(p.read_text(encoding="utf-8-sig"))
    except Exception:
        return default


def _sanitize(obj):
    """Make an object strictly JSON-safe: no NaN/Inf, no Path/tuple objects."""
    if obj is None or isinstance(obj, (bool, str)):
        return obj
    if isinstance(obj, int):
        return int(obj)
    if isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            return None
        return obj
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, dict):
        return {str(k): _sanitize(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [_sanitize(v) for v in obj]
    return str(obj)


def write_json(path, obj, indent: int = 2):
    """Write strict UTF-8 JSON (no BOM, no NaN). Returns the sha256 of the file."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(_sanitize(obj), ensure_ascii=False, indent=indent,
                      allow_nan=False) + "\n"
    p.write_text(text, encoding="utf-8", newline="\n")
    return sha256_file(p)


def write_text(path, text: str):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")
    return sha256_file(p)


def round_sig(x, sig: int = 6):
    """Round a float to `sig` significant digits; pass None/non-finite through."""
    if x is None:
        return None
    try:
        x = float(x)
    except Exception:
        return None
    if math.isnan(x) or math.isinf(x):
        return None
    if x == 0:
        return 0.0
    return float(f"{x:.{sig}g}")


def fmt_num(x, nd: int = 3) -> str:
    """Fixed-decimal formatting used by the report AND by the report QC check."""
    if x is None:
        return "NA"
    try:
        x = float(x)
    except Exception:
        return "NA"
    if math.isnan(x) or math.isinf(x):
        return "NA"
    s = f"{x:.{nd}f}"
    if s.startswith("-") and float(s) == 0:
        s = s[1:]
    return s


def fmt_p(p) -> str:
    if p is None:
        return "NA"
    try:
        p = float(p)
    except Exception:
        return "NA"
    if math.isnan(p):
        return "NA"
    if p < 0.001:
        return "<0.001"
    return f"{p:.4f}"


def fmt_p_eq(p) -> str:
    """Prose form: '=0.0232' or '<0.001' (used after the letter p)."""
    s = fmt_p(p)
    if s in ("NA",):
        return s
    if s.startswith("<"):
        return s
    return "=" + s


def contract_keys(contract):
    """Normalize output_contract (str / list / dict) to an ordered key list."""
    if not contract:
        return []
    keys = []
    if isinstance(contract, str):
        return [contract]
    if isinstance(contract, dict):
        return [str(k) for k in contract.keys()]
    if isinstance(contract, (list, tuple)):
        for item in contract:
            if isinstance(item, str):
                keys.append(item)
            elif isinstance(item, dict):
                for field in ("field", "name", "key", "id", "output"):
                    if isinstance(item.get(field), str):
                        keys.append(item[field])
                        break
    seen = set()
    out = []
    for k in keys:
        if k not in seen:
            seen.add(k)
            out.append(k)
    return out


def case_id_of(case) -> str | None:
    if not isinstance(case, dict):
        return None
    for key in ("case_id", "caseId", "id", "case", "name"):
        val = case.get(key)
        if isinstance(val, (str, int)) and str(val).strip():
            return str(val)
    return None


def contract_value(key: str, result: dict):
    """Map a contract field name to the corresponding result value.

    Returns (found, value). `found=False` means the pipeline has no honest
    content for this field and must declare it as a gap.
    """
    aliases = {
        "case_id": "case_id",
        "status": "status",
        "cleaned_data": "cleaned_data",
        "cleaned_table": "cleaned_data",
        "clean_data": "cleaned_data",
        "clean_table": "cleaned_data",
        "cleaned_dataset": "cleaned_data",
        "statistics": "statistics",
        "stats": "statistics",
        "statistical_results": "statistics",
        "statistical_analysis": "statistics",
        "analysis_results": "statistics",
        "results": "statistics",
        "figures": "figures",
        "charts": "figures",
        "plots": "figures",
        "visualizations": "figures",
        "report": "report_markdown",
        "report_text": "report_markdown",
        "report_markdown": "report_markdown",
        "report_file": "report_markdown",
        "sources": "sources",
        "source_files": "sources",
        "evidence": "evidence",
        "evidence_chain": "evidence",
        "uncertainty": "uncertainty",
        "uncertainties": "uncertainty",
        "limitations": "uncertainty",
        "change_log": "change_log",
        "changelog": "change_log",
        "changes": "change_log",
        "quality_checks": "qc",
        "quality_check": "qc",
        "qc": "qc",
        "field_mapping": "field_check",
        "field_check": "field_check",
        "field_alignment": "field_check",
        "schema": "field_check",
        "queries": "queries",
        "query_results": "queries",
        "sql_results": "queries",
        "sql": "queries",
        "code": "code_evidence",
        "code_evidence": "code_evidence",
        "scripts": "code_evidence",
        "plan": "plan",
        "steps": "plan",
        "task_boundary": "task_boundary",
        "boundary": "task_boundary",
        "data_summary": "data_summary",
        "data_profile": "data_summary",
        "cleaning": "cleaning",
        "cleaning_log": "cleaning",
        "cleaning_rules": "cleaning",
        "findings": "findings",
        "key_findings": "findings",
        "conclusion": "findings",
        "conclusions": "findings",
        "main_results": "main_results",
        "answer": "main_results",
        "raw_snapshot": "raw_snapshot",
        "raw_values": "raw_snapshot",
        "analysis_report": "report_markdown",
        "visualization": "figures",
        "cleaned_数据": "cleaned_data",
        # Chinese contract field names (a case may name fields in Chinese)
        "案例id": "case_id", "案例_id": "case_id", "状态": "status",
        "清洗表": "cleaned_data", "清洗数据": "cleaned_data", "清洗后数据": "cleaned_data",
        "清洗后表": "cleaned_data", "统计结果": "statistics", "统计分析": "statistics",
        "统计": "statistics", "图表": "figures", "图": "figures", "可视化": "figures",
        "报告": "report_markdown", "分析报告": "report_markdown",
        "字段映射": "field_check", "字段对齐": "field_check", "字段核对": "field_check",
        "证据": "evidence", "证据链": "evidence", "来源": "sources",
        "不确定性": "uncertainty", "限制": "uncertainty", "变更记录": "change_log",
        "修改记录": "change_log", "质量检查": "qc", "质检": "qc",
        "查询": "queries", "查询结果": "queries", "sql结果": "queries",
        "代码": "code_evidence", "代码证据": "code_evidence", "计划": "plan",
        "步骤": "plan", "任务边界": "task_boundary", "数据摘要": "data_summary",
        "数据概况": "data_summary", "清洗": "cleaning", "清洗规则": "cleaning",
        "发现": "findings", "主要发现": "findings", "结论": "findings",
        "结论与发现": "findings", "主结果": "main_results", "主要结果": "main_results",
        "原始值": "raw_snapshot", "原始快照": "raw_snapshot",
    }
    low = re.sub(r"[\s\-]+", "_", key.strip().lower())
    if low in aliases:
        target = aliases[low]
        if target == "raw_snapshot":
            ev = result.get("evidence")
            if isinstance(ev, dict) and "raw_snapshot" in ev:
                return True, ev["raw_snapshot"]
            return False, None
        return (target in result), result.get(target)
    # case-insensitive direct hit
    for k, v in result.items():
        if k.lower() == low:
            return True, v
    return False, None


def is_empty(value) -> bool:
    if value is None:
        return True
    if isinstance(value, (str, list, dict, tuple)) and len(value) == 0:
        return True
    return False
