#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""scaffold.py — 先落盘一个契约形状的 result.json 骨架，再去做图。

评测给固定案例与硬预算；没有 /app/output/result.json 会直接丢分。
本脚本在第一步就写出可解析的 result.json（status=partial），后续再逐项回填。

    python3 scripts/scaffold.py
    python3 scripts/scaffold.py --case /input/case.json --out /app/output/result.json

退出码：始终 0（把问题打印出来，不让骨架工具本身打断流程）。
"""

import argparse
import json
import os
import sys
from pathlib import Path

DEFAULT_CASE = "/input/case.json"
DEFAULT_OUT = "/app/output/result.json"


def load_case(path):
    p = Path(path)
    if not p.exists():
        return None, "case.json not found at {}".format(path)
    try:
        return json.loads(p.read_text(encoding="utf-8-sig")), None
    except Exception as e:  # noqa: BLE001 - CLI boundary
        return None, "case.json is not valid JSON: {}".format(e)


def contract_fields(contract):
    if isinstance(contract, str):
        return [contract]
    if isinstance(contract, list):
        out = []
        for item in contract:
            if isinstance(item, str):
                out.append(item)
            elif isinstance(item, dict):
                for k in ("name", "field", "key", "path"):
                    if isinstance(item.get(k), str):
                        out.append(item[k])
                        break
        return out
    if isinstance(contract, dict):
        for key in ("required_fields", "requiredFields", "fields", "outputs",
                    "expected_outputs"):
            v = contract.get(key)
            if isinstance(v, list):
                return [x if isinstance(x, str) else (x.get("name") or x.get("field") or "")
                        for x in v]
            if isinstance(v, dict):
                return list(v.keys())
        for key in ("required", "properties"):
            v = contract.get(key)
            if isinstance(v, list):
                return [x for x in v if isinstance(x, str)]
            if isinstance(v, dict):
                return list(v.keys())
        meta = {"type", "description", "version", "$schema", "title", "required",
                "properties", "additionalProperties", "items", "enum", "default"}
        return [k for k in contract if k not in meta]
    return []


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # pragma: no cover
            pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default=os.environ.get("CASE_PATH", DEFAULT_CASE))
    ap.add_argument("--out", default=os.environ.get("OUT_PATH", DEFAULT_OUT))
    a = ap.parse_args(argv)

    case, err = load_case(a.case)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)

    if case is None:
        result = {
            "case_id": None,
            "status": "unreadable",
            "reason": err,
            "task": "figure-text-bilingual",
            "language": None,
            "figures": [],
            "label_verification": None,
            "label_table_path": None,
            "label_plan_path": None,
            "sources": [],
            "evidence": [],
            "uncertainty": [{"reason": "input case unreadable; nothing could be verified"}],
            "change_log": [{"action": "scaffold", "detail": "case unreadable", "at": "step 0"}],
            "qc": {"label_audit": None, "contract_check": None},
        }
        out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("wrote skeleton (case unreadable):", out)
        print("reason:", err)
        return 0

    case_id = case.get("case_id") or case.get("caseId") or case.get("id")
    language = (case.get("language") or case.get("output_language")
                or case.get("target_language"))
    contract = case.get("output_contract")
    fields = contract_fields(contract)
    if not fields:
        for key in ("outputs", "output_schema", "expected_outputs"):
            if key in case:
                fields = contract_fields(case.get(key))
                if fields:
                    break

    result = {
        "case_id": case_id,
        "status": "partial",
        "task": "figure-text-bilingual",
        "language": language,
        "figures": [],
        "label_verification": None,
        "label_table_path": None,
        "label_plan_path": None,
        "sources": [],
        "evidence": [],
        "uncertainty": [{"reason": "skeleton only; figures and label verification not produced yet"}],
        "change_log": [{"action": "scaffold",
                        "detail": "skeleton written before any work", "at": "step 0"}],
        "qc": {"label_audit": None, "contract_check": None},
    }
    to_fill = []
    for k in fields:
        if k not in result:
            result[k] = None
            to_fill.append(k)

    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("wrote skeleton:", out)
    print("case_id:", result["case_id"])
    print("language:", result["language"])
    print("contract fields:", ", ".join(fields) if fields else "(none declared)")
    if to_fill:
        print("contract fields added as null (fill them):", ", ".join(to_fill))
    print("next: read task.md + materials, build work/label_plan.json, run scripts/label_audit.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
