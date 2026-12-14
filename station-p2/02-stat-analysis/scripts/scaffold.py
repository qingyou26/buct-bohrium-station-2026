#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""scaffold.py — write a contract-shaped result before doing any work.

    python3 scripts/scaffold.py
    python3 scripts/scaffold.py --case /input/case.json --out /app/output/result.json

The runtime gives a hard request/time budget. If analysis fails half-way, an
existing honest skeleton beats a missing file. Run this first, then replace it
by running scripts/analyze.py (which writes the same path).

Always exits 0. Read the printed output.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

DEFAULT_CASE = "/input/case.json"
DEFAULT_OUT = "/app/output/result.json"

STANDARD_FIELDS = {
    "cleaning_summary": {},
    "descriptive_stats": {},
    "assumption_checks": {},
    "hypothesis_tests": {},
    "effect_sizes": {},
    "confidence_intervals": {},
    "multiple_comparison": {},
    "interpretation": {},
    "figure_plan": {},
    "sources": [],
    "uncertainty": [],
    "change_log": [],
    "reproducibility": {},
}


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
            names.extend(list(oc.keys()))
    return names


def main(argv=None):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default=os.environ.get("CASE_PATH", DEFAULT_CASE))
    ap.add_argument("--out", default=os.environ.get("OUT_PATH", DEFAULT_OUT))
    a = ap.parse_args(argv)

    case = None
    case_path = Path(a.case)
    if case_path.exists():
        try:
            obj = json.loads(case_path.read_text(encoding="utf-8-sig"))
            case = obj if isinstance(obj, dict) else None
        except Exception:
            case = None

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if case is None:
        result = {
            "case_id": None,
            "status": "unreadable",
            "reason": "case.json not found or not valid JSON at %s" % a.case,
            "tool": {"name": "p2-stat-analysis", "version": "1.0.0"},
            "output_contract": [],
            "contract_field_status": {},
            **{k: ([] if isinstance(v, list) else {}) for k, v in STANDARD_FIELDS.items()},
            "sources": [],
            "uncertainty": [{"code": "no_case_file",
                             "detail": "case.json not found; skeleton only", "severity": "high"}],
            "change_log": [{"action": "scaffold",
                            "detail": "skeleton written; case.json unreadable"}],
        }
        out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("wrote skeleton (case unreadable):", out)
        return 0

    contract = extract_contract(case)
    case_id = case.get("case_id") or case.get("caseId") or case.get("id")
    result = {
        "case_id": case_id,
        "status": "partial",
        "tool": {"name": "p2-stat-analysis", "version": "1.0.0"},
        "analysis": {},
        "cleaning_summary": {},
        "descriptive_stats": {},
        "assumption_checks": {},
        "hypothesis_tests": {},
        "effect_sizes": {},
        "confidence_intervals": {},
        "multiple_comparison": {},
        "interpretation": {},
        "figure_plan": {},
        "sensitivity": {},
        "n_accounting": {},
        "sources": [],
        "uncertainty": [{"code": "skeleton_only",
                         "detail": "valid skeleton; run scripts/analyze.py to fill it",
                         "severity": "info"}],
        "change_log": [{"action": "scaffold",
                        "detail": "skeleton written before analysis at %s" % a.case}],
        "reproducibility": {},
        "output_contract": contract,
        "contract_field_status": {f: "unresolved" for f in contract},
    }
    for f in contract:
        if f not in result:
            result[f] = None
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("wrote skeleton:", out)
    print("case_id:", case_id)
    print("status: partial (skeleton only)")
    if contract:
        print("contract fields (%d):" % len(contract), ", ".join(contract))
    print("next: python3 scripts/analyze.py --case %s --out %s" % (a.case, a.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
