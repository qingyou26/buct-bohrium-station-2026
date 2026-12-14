#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""scaffold.py — always produce a contract-shaped result before doing any work.

The evaluator gives a fixed case and a hard budget. If generation is cut off
half-way, a missing /app/output/result.json scores zero. This script writes a
valid skeleton in the first seconds, so partial work is never lost.

    python3 scripts/scaffold.py
    python3 scripts/scaffold.py --case path --out path

It exits 0 in every handled situation; read the printed contract fields.
"""

import argparse
import json
import os
import sys
from pathlib import Path

DEFAULT_CASE = "/input/case.json"
DEFAULT_OUT = "/app/output/result.json"
CORE_FIELDS = [
    "figures",
    "style_config",
    "asset_mapping",
    "qc",
    "sources",
    "uncertainty",
    "change_log",
]


def load_case(path):
    p = Path(path)
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8-sig"))
    except Exception:
        return None


def contract_fields(case):
    if not isinstance(case, dict):
        return []
    oc = case.get("output_contract")
    if oc is None:
        oc = case.get("outputContract")
    if oc is None and isinstance(case.get("case"), dict):
        oc = case["case"].get("output_contract")
    if isinstance(oc, list):
        return [str(x) for x in oc]
    if isinstance(oc, dict):
        for key in ("required", "fields", "required_fields"):
            if isinstance(oc.get(key), list):
                return [str(x) for x in oc[key]]
        return [str(k) for k in oc.keys()]
    return []


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", default=os.environ.get("CASE_PATH", DEFAULT_CASE))
    parser.add_argument("--out", default=os.environ.get("OUT_PATH", DEFAULT_OUT))
    args = parser.parse_args(argv)

    case = load_case(args.case)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)

    if case is None:
        result = {
            "case_id": None,
            "status": "unreadable",
            "reason": "case.json not found or not valid JSON at %s" % args.case,
            "figures": [],
            "style_config": None,
            "asset_mapping": None,
            "qc": {"failures": [{"code": "CASE_UNREADABLE", "detail": "case.json missing or unparsable"}]},
            "sources": [],
            "uncertainty": [{"reason": "case.json missing or unparsable", "needs": "check the input mount"}],
            "change_log": [{"action": "scaffold", "detail": "case unreadable", "at": "step 0"}],
        }
        out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("wrote skeleton (case unreadable):", out)
        return 0

    contract = contract_fields(case)
    result = {
        "case_id": case.get("case_id") or case.get("caseId") or case.get("id"),
        "status": "partial",
        "material": case.get("material") or case.get("materials") or case.get("input"),
        "figures": [],
        "style_config": None,
        "asset_mapping": None,
        "qc": {"failures": [], "verdict": "not_run"},
        "sources": [],
        "uncertainty": [{"reason": "skeleton only; fill the fields", "needs": "run the workflow"}],
        "change_log": [{"action": "scaffold", "detail": "skeleton written before work", "at": "step 0"}],
    }
    for key in contract:
        if key not in result:
            result[key] = None
    missing = [key for key in core_contract(contract) if key not in result]
    for key in missing:
        result[key] = None
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("wrote skeleton:", out)
    print("case_id:", result["case_id"])
    print("contract fields:", ", ".join(contract) if contract else "(none declared)")
    print("core fields to fill:", ", ".join(CORE_FIELDS))
    return 0


def core_contract(contract):
    """Keep the standard figure-series fields as fallback when a case lists none."""
    if contract:
        return []
    return ["figures", "style_config", "asset_mapping", "qc", "sources", "uncertainty", "change_log"]


if __name__ == "__main__":
    sys.exit(main())
