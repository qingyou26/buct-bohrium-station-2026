#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""discover.py — 先看案子：case.json、材料、output_contract，再动手。

    python3 scripts/discover.py
    python3 scripts/discover.py --case /input/case.json

只读，不猜测文件名：把真实路径、契约字段、labels 摘要打印出来。
"""

import argparse
import json
import os
import sys
from pathlib import Path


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
    return []


def head(path, n=30):
    try:
        return path.read_text(encoding="utf-8", errors="replace").splitlines()[:n]
    except Exception:  # noqa: BLE001
        return []


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # pragma: no cover
            pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default=os.environ.get("CASE_PATH", "/input/case.json"))
    a = ap.parse_args(argv)
    case_path = Path(a.case)
    input_dir = case_path.parent

    out = {"case_path": str(case_path), "case_exists": case_path.exists()}
    case = None
    if case_path.exists():
        try:
            case = json.loads(case_path.read_text(encoding="utf-8-sig"))
            out["case"] = case
            out["case_keys"] = sorted(case.keys()) if isinstance(case, dict) else None
        except Exception as e:  # noqa: BLE001
            out["case_error"] = str(e)
    contract = (case or {}).get("output_contract") if isinstance(case, dict) else None
    out["output_contract_raw"] = contract
    out["contract_fields"] = contract_fields(contract)
    if isinstance(case, dict):
        out["case_id"] = case.get("case_id") or case.get("caseId") or case.get("id")
        out["language"] = (case.get("language") or case.get("output_language")
                           or case.get("target_language"))
        labels = case.get("labels") or case.get("target_labels") or case.get("items")
        if isinstance(labels, list):
            out["labels_count"] = len(labels)
            summary = []
            for lab in labels[:10]:
                if isinstance(lab, dict):
                    summary.append({
                        "label_id": lab.get("label_id") or lab.get("id"),
                        "locator": lab.get("locator") or lab.get("position"),
                        "role": lab.get("role"),
                        "keys": sorted(lab.keys()),
                    })
            out["labels_preview"] = summary

    files = []
    if input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file():
                files.append({"path": str(p), "bytes": p.stat().st_size})
    out["input_files"] = files[:120]
    out["input_file_count"] = len(files)
    task = input_dir / "task.md"
    out["task_head"] = head(task, 40) if task.exists() else None
    out["hint"] = {
        "next": "python3 scripts/scaffold.py  ->  read materials  ->  write work/label_plan.json",
        "image_tools": "figure editing needs the runtime's image generation/editing tool; "
                       "scripts only verify text, symbols, layout, and invariants",
    }
    print(json.dumps(out, ensure_ascii=False, indent=2)[:12000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
