#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""contract_check.py — final gate: is result.json complete and honest?

    python3 scripts/contract_check.py
    python3 scripts/contract_check.py --case /input/case.json --out /app/output/result.json

It does not judge statistical correctness. It answers the questions a grader
also asks: are all contract fields present and non-empty, is the case id there,
does status use the allowed vocabulary, are unresolved contract fields labelled,
and does the generated interpretation avoid prohibited 'proof' wording?

Always exits 0; read the printed output. (Exit 0 means "the gate ran", not
"the result passed"; the VERDICT line says that.)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BASE_REQUIRED = ["case_id", "status", "sources", "uncertainty", "change_log"]
STATUS_ALLOWED = {"ok", "partial", "unreadable", "refused"}
FORBIDDEN = [
    "证明有效", "证明无效", "proves effective", "prove effective", "proves that",
    "证明了", "proves the treatment",
]


def is_empty(v):
    if v is None:
        return True
    if isinstance(v, (str, list, dict)) and len(v) == 0:
        return True
    return False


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
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--out", default="/app/output/result.json")
    a = ap.parse_args(argv)

    case = {}
    cp = Path(a.case)
    if cp.exists():
        try:
            case = json.loads(cp.read_text(encoding="utf-8-sig"))
        except Exception as exc:
            print("case.json parse error:", exc)
    contract = extract_contract(case)
    op = Path(a.out)
    if not op.exists():
        print("MISSING FILE:", op)
        print("run scripts/scaffold.py first, then scripts/analyze.py")
        return 0
    try:
        result = json.loads(op.read_text(encoding="utf-8"))
    except Exception as exc:
        print("RESULT JSON PARSE ERROR:", exc)
        print("VERDICT: incomplete")
        return 0

    fields = []
    for f in BASE_REQUIRED + contract:
        if f not in fields:
            fields.append(f)
    # If the case gives no contract, still check the standard analytical fields.
    if not contract:
        for f in ("cleaning_summary", "descriptive_stats", "assumption_checks",
                  "hypothesis_tests", "effect_sizes", "confidence_intervals",
                  "multiple_comparison", "interpretation", "figure_plan",
                  "reproducibility"):
            if f not in fields:
                fields.append(f)

    missing = [f for f in fields if f not in result]
    empty = [f for f in fields if f in result and is_empty(result[f])]
    unresolved = []
    cfs = result.get("contract_field_status")
    if isinstance(cfs, dict):
        unresolved = [k for k, v in cfs.items() if v == "unresolved"]
    elif contract and isinstance(result.get("output_contract"), list):
        unresolved = [f for f in result["output_contract"] if f in result and is_empty(result[f])]

    status = result.get("status")
    status_ok = status in STATUS_ALLOWED
    case_id = result.get("case_id")
    warnings = []

    # interpretation wording check (only what the Skill recommends writing)
    interp = result.get("interpretation")
    if isinstance(interp, dict):
        texts = []
        for k in ("summary", "practical_significance", "p_value_interpretation"):
            if isinstance(interp.get(k), str):
                texts.append(interp[k])
        for k in ("what_you_can_say",):
            for t in interp.get(k, []) if isinstance(interp.get(k), list) else []:
                if isinstance(t, str):
                    texts.append(t)
        low = " \n".join(texts).lower()
        for phrase in FORBIDDEN:
            if phrase.lower() in low:
                warnings.append("prohibited over-claim phrase in interpretation: %r" % phrase)
    analysis = result.get("analysis")
    if isinstance(analysis, dict) and analysis.get("mode"):
        pass

    if status == "partial" and not unresolved:
        warnings.append("status is partial but no unresolved contract field is recorded; check change_log/uncertainty")
    if status == "ok" and unresolved:
        warnings.append("status is ok but unresolved contract fields exist")
    if not case_id:
        warnings.append("case_id is empty")

    print("result file         :", op)
    print("case                :", a.case, "| case_id:", case_id)
    print("status              :", status, "| allowed:", status_ok)
    print("contract fields     :", len(contract))
    print("checked fields      :", len(fields))
    print("missing             :", missing or "none")
    print("present but empty   :", empty or "none")
    print("unresolved (status) :", unresolved or "none")
    print("warnings            :", len(warnings))
    for w in warnings:
        print("  -", w)

    ok = (not missing) and (not empty) and (not unresolved) and bool(case_id) and status_ok
    if not ok and status in ("ok", "partial"):
        print("\nHow to fix: fill the fields listed above. If a field genuinely")
        print("cannot be produced, set it to null AND keep an uncertainty entry")
        print("plus a change_log entry naming the reason; then set status=partial.")
        print("Do not remove contract fields and do not relabel a gap as 'ok'.")
    print("VERDICT:", "complete" if ok else "incomplete")
    return 0


if __name__ == "__main__":
    sys.exit(main())
