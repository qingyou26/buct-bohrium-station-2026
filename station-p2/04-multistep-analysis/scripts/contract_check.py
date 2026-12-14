#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""contract_check.py — final gate for /app/output/result.json.

    python3 scripts/contract_check.py
    python3 scripts/contract_check.py --case /input/case.json --result /app/output/result.json

Checks:
  * every output_contract field exists at top level;
  * each field is non-empty, OR is explicitly declared as an honest gap
    (present in result.contract_gaps with a reason, and mentioned in
    change_log and uncertainty);
  * case_id is present and matches case.json when the case supplies one;
  * status is one of ok / partial / unreadable / refused;
  * partial/unreadable results carry uncertainty and change_log.

Exit codes: 0 = complete (possibly with declared gaps), 1 = gaps remain,
2 = case/result unreadable. A declared gap is honest; an absent field is not.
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

from common import case_id_of, contract_keys, is_empty, read_json  # noqa: E402

VALID_STATUS = {"ok", "partial", "unreadable", "refused"}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check result.json against the case output_contract")
    ap.add_argument("--case", default=os.environ.get("CASE_PATH", "/input/case.json"))
    ap.add_argument("--result", default=os.environ.get("RESULT_PATH", "/app/output/result.json"))
    args = ap.parse_args(argv)

    case = read_json(args.case) if Path(args.case).exists() else None
    if not isinstance(case, dict):
        print(f"CASE UNREADABLE: {args.case}")
        print("VERDICT: unreadable-case")
        return 2
    result_path = Path(args.result)
    if not result_path.exists():
        print(f"MISSING RESULT: {result_path}")
        print("run scripts/scaffold.py first, then scripts/analyze.py")
        print("VERDICT: incomplete")
        return 1
    result = read_json(result_path)
    if not isinstance(result, dict):
        print(f"RESULT UNREADABLE: {result_path} is not valid JSON")
        print("VERDICT: unreadable-result")
        return 2

    fields = contract_keys(case.get("output_contract"))
    gaps_raw = result.get("contract_gaps") or []
    gaps = {}
    if isinstance(gaps_raw, list):
        for g in gaps_raw:
            if isinstance(g, dict) and g.get("field"):
                gaps[str(g["field"])] = g.get("reason") or ""
    uncertainty = result.get("uncertainty") if isinstance(result.get("uncertainty"), list) else []
    change_log = result.get("change_log") if isinstance(result.get("change_log"), list) else []

    def declared_in_uncertainty(field):
        for u in uncertainty:
            if isinstance(u, dict):
                if u.get("contract_field") == field:
                    return True
                if field in str(u.get("detail", "")) or field in str(u.get("topic", "")):
                    return True
            elif field in str(u):
                return True
        return False

    def declared_in_changelog(field):
        return any(field in json.dumps(c, ensure_ascii=False) for c in change_log)

    rows = []
    hard_failures = []
    declared_gaps = []
    for f in fields:
        present = f in result
        value = result.get(f)
        empty = is_empty(value)
        declared = f in gaps
        if present and not empty:
            rows.append((f, "OK", ""))
        elif present and empty and declared:
            reason = gaps[f] or "(no reason)"
            missing_parts = []
            if not declared_in_uncertainty(f):
                missing_parts.append("uncertainty")
            if not declared_in_changelog(f):
                missing_parts.append("change_log")
            if missing_parts:
                rows.append((f, "GAP-INCOMPLETE", f"gap declared but missing from {missing_parts}"))
                hard_failures.append(f"{f}: declared gap missing from {'/'.join(missing_parts)}")
            else:
                rows.append((f, "GAP-DECLARED", reason[:100]))
                declared_gaps.append(f)
        elif present and empty and not declared:
            rows.append((f, "EMPTY", "present but empty and not declared in contract_gaps"))
            hard_failures.append(f"{f}: present but empty (declare a gap or fill it)")
        elif not present and declared:
            rows.append((f, "MISSING-DECLARED", "field absent; declare it as null plus a gap"))
            hard_failures.append(f"{f}: absent; add it as null and declare the gap")
        else:
            rows.append((f, "MISSING", "field absent"))
            hard_failures.append(f"{f}: missing")

    status = result.get("status")
    if status not in VALID_STATUS:
        hard_failures.append(f"status: invalid or missing ({status!r})")
    if is_empty(result.get("case_id")):
        hard_failures.append("case_id: missing")
    elif case_id_of(case) is not None and str(result.get("case_id")) != str(case_id_of(case)):
        hard_failures.append(f"case_id: result={result.get('case_id')!r} != case={case_id_of(case)!r}")
    if status in ("partial", "unreadable"):
        if not uncertainty:
            hard_failures.append("partial/unreadable result has no uncertainty entries")
        if not change_log:
            hard_failures.append("partial/unreadable result has no change_log entries")

    print(f"case            : {args.case}")
    print(f"result          : {result_path}")
    print(f"contract fields : {len(fields)}")
    print(f"status          : {status}")
    print(f"declared gaps   : {declared_gaps or 'none'}")
    print("-" * 78)
    for f, state, detail in rows:
        print(f"  {f:<24} {state:<16} {detail}")
    print("-" * 78)
    qc = result.get("qc")
    if isinstance(qc, dict):
        print(f"qc passed       : {qc.get('passed')} summary={qc.get('summary')}")
    print(f"errors recorded : {len(result.get('errors') or [])}")
    if hard_failures:
        print("\nFAILURES:")
        for f in hard_failures:
            print(f"  - {f}")
        print("\nHow to fix: fill the fields listed above. If a field genuinely cannot be")
        print("produced, set it to null, add {field, reason} to contract_gaps, and cite")
        print("it in both uncertainty (contract_field) and change_log. That is an honest gap.")
        print("VERDICT: incomplete")
        return 1
    if declared_gaps:
        print("\nVERDICT: complete-with-declared-gaps")
        print("Declared gaps are honest limitations, not missing fields. Keep them visible to reviewers.")
        return 0
    print("\nVERDICT: complete")
    return 0


if __name__ == "__main__":
    sys.exit(main())
