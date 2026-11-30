#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""scaffold.py — always produce a contract-shaped result before doing any work.

The evaluator runs an agent with a fixed case and a hard budget. If the agent
runs out of time or a step fails, a submission with no /app/output/result.json
scores zero. This script writes a valid skeleton immediately, so partial work is
never lost, and then prints what still has to be filled in.

    python3 scripts/scaffold.py                 # /input/case.json -> /app/output/result.json
    python3 scripts/scaffold.py --case path --out path

Exit codes: 0 written, 2 case unreadable (a skeleton is still written).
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
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default=os.environ.get("CASE_PATH", DEFAULT_CASE))
    ap.add_argument("--out", default=os.environ.get("OUT_PATH", DEFAULT_OUT))
    a = ap.parse_args()

    case = load_case(a.case)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)

    if case is None:
        result = {
            "case_id": None,
            "status": "unreadable",
            "reason": "case.json not found or not valid JSON at %s" % a.case,
            "translation": [], "glossary": [], "qc": {},
            "sources": [], "uncertainty": [{"reason": "no case file"}],
            "change_log": [{"action": "scaffold", "detail": "case unreadable", "at": "step 0"}],
        }
        out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print("wrote skeleton (case unreadable):", out)
        return 2

    contract = case.get("output_contract") or []
    result = {
        "case_id": case.get("case_id") or case.get("caseId") or case.get("id"),
        "status": "partial",
        "material": case.get("material") or case.get("materials") or case.get("input"),
        "translation": [], "glossary": [], "qc": {"failures": []},
        "sources": [], "uncertainty": [{"reason": "skeleton only; fill the fields"}],
        "change_log": [{"action": "scaffold", "detail": "skeleton written before work", "at": "step 0"}],
    }
    missing = [k for k in contract if k not in result]
    for k in missing:
        result[k] = None
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("wrote skeleton:", out)
    print("case_id:", result["case_id"])
    if missing:
        print("contract fields to fill:", ", ".join(missing))
    return 0


if __name__ == "__main__":
    sys.exit(main())
