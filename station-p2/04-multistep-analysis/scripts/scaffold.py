#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""scaffold.py — write a contract-shaped skeleton before doing any work.

    python3 scripts/scaffold.py
    python3 scripts/scaffold.py --case /input/case.json --work /app/work --out /app/output
    python3 scripts/scaffold.py --out /app/output --force

If result.json already exists and --force is not given, the existing (possibly
real) result is left untouched. The skeleton marks every contract field it
cannot fill as a declared gap (null + reason) and is always valid UTF-8 JSON.

Exit codes: 0 skeleton/existing result is in place, 2 cannot write.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import (  # noqa: E402
    PIPELINE_NAME, PIPELINE_VERSION, SCHEMA_VERSION, case_id_of, contract_keys,
    read_json, write_json,
)


def build_skeleton(case, case_path: str):
    contract = case.get("output_contract") if isinstance(case, dict) else []
    contract = contract if contract is not None else []
    fields = contract_keys(contract)
    case_id = case_id_of(case) if isinstance(case, dict) else None
    gaps = []
    result = {
        "schema_version": SCHEMA_VERSION,
        "pipeline": PIPELINE_NAME,
        "pipeline_version": PIPELINE_VERSION,
        "case_id": case_id,
        "status": "partial",
        "reason": "skeleton only; run scripts/analyze.py to fill",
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
        "uncertainty": [{"topic": "骨架", "detail": "仅写出契约骨架，尚未执行分析；不可当作最终结果。"}],
        "change_log": [{"seq": 1, "step": "00_scaffold", "action": "skeleton",
                        "detail": "scaffold written before work"}],
        "qc": {"checks": [], "summary": {"total": 0, "passed": 0, "failed": 0},
               "passed": False},
        "errors": [],
        "contract_gaps": gaps,
        "recovery": {"resume_from": None, "errors": [],
                     "resume_command": "python3 scripts/analyze.py --resume",
                     "hint": "运行 analyze.py 生成真实结果"},
        "code_evidence": {"pipeline": PIPELINE_NAME, "version": PIPELINE_VERSION,
                          "files": []},
        "output_contract": contract,
        "output_contract_fields": fields,
    }
    for f in fields:
        if f in ("case_id", "status"):
            continue
        if f not in result:
            result[f] = None
        gaps.append({"field": f, "reason": "skeleton: pipeline has not run yet",
                     "declared_at": "scaffold"})
    if gaps:
        gap_fields = ", ".join(g["field"] for g in gaps)
        result["uncertainty"].append({
            "topic": "骨架缺口",
            "detail": f"以下契约字段仅为骨架、尚未生成：{gap_fields}。运行 analyze.py 后会覆写。",
        })
        result["change_log"].append({
            "seq": 2, "step": "00_scaffold", "action": "declare_gaps",
            "detail": f"骨架缺口（null + reason）字段：{gap_fields}",
        })
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description="Write a result.json skeleton immediately")
    ap.add_argument("--case", default=os.environ.get("CASE_PATH", "/input/case.json"))
    ap.add_argument("--work", default=os.environ.get("WORK_DIR", "/app/work"))
    ap.add_argument("--out", default=os.environ.get("OUT_DIR", "/app/output"))
    ap.add_argument("--force", action="store_true", help="overwrite an existing result.json")
    args = ap.parse_args(argv)

    work = Path(args.work)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    result_path = out / "result.json"
    if result_path.exists() and not args.force:
        print(f"result exists, kept untouched: {result_path}")
        print("use --force only if you intentionally want to replace it with a skeleton")
        return 0

    case_path = Path(args.case)
    case = read_json(case_path) if case_path.exists() else None
    if not isinstance(case, dict):
        result = {
            "schema_version": SCHEMA_VERSION,
            "pipeline": PIPELINE_NAME,
            "pipeline_version": PIPELINE_VERSION,
            "case_id": None,
            "status": "unreadable",
            "reason": f"case.json not found or not valid JSON: {args.case}",
            "uncertainty": [{"topic": "输入不可读", "detail": "case.json missing or invalid"}],
            "change_log": [{"seq": 1, "step": "00_scaffold", "action": "skeleton",
                            "detail": "case unreadable; skeleton only"}],
            "contract_gaps": [],
            "output_contract": [],
            "output_contract_fields": [],
        }
    else:
        result = build_skeleton(case, str(case_path))
    try:
        write_json(result_path, result)
    except Exception as exc:
        print(f"FATAL: cannot write skeleton: {exc}")
        return 2
    print(f"wrote skeleton: {result_path}")
    print(f"case_id={result.get('case_id')} status={result.get('status')}")
    if result.get("output_contract_fields"):
        print("contract fields:", ", ".join(result["output_contract_fields"]))
    print("next: python3 scripts/analyze.py --resume")
    return 0


if __name__ == "__main__":
    sys.exit(main())
