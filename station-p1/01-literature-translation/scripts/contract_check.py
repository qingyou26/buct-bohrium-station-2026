#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""contract_check.py — final gate: does /app/output/result.json satisfy the case?

    python3 scripts/contract_check.py
    python3 scripts/contract_check.py --case /input/case.json --out /app/output/result.json

It does not judge quality. It answers one question the grader also asks: are all
contract fields present, non-null and non-empty? Run it last, fix what it lists,
then run it again. Exit 0 = complete, 1 = gaps remain.
"""

import argparse
import json
import os
import sys
from pathlib import Path

EMPTY = (None, "", [], {}, 0)


def is_empty(v):
    if v is None:
        return True
    if isinstance(v, (str, list, dict)) and len(v) == 0:
        return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--out", default="/app/output/result.json")
    a = ap.parse_args()

    case = json.loads(Path(a.case).read_text(encoding="utf-8")) if Path(a.case).exists() else {}
    contract = case.get("output_contract") or []
    if not Path(a.out).exists():
        print("MISSING FILE:", a.out)
        print("run scripts/scaffold.py first")
        return 1
    result = json.loads(Path(a.out).read_text(encoding="utf-8"))

    missing = [k for k in contract if k not in result]
    empty = [k for k in contract if k in result and is_empty(result[k])]
    no_case_id = is_empty(result.get("case_id"))

    print("contract fields :", len(contract))
    print("missing         :", missing or "none")
    print("present but empty:", empty or "none")
    print("case_id         :", "MISSING" if no_case_id else result.get("case_id"))
    print("status          :", result.get("status"))

    ok = not missing and not empty and not no_case_id
    print("VERDICT:", "complete" if ok else "incomplete")
    if not ok:
        print("\nHow to fix: fill the fields listed above. If a field genuinely")
        print("cannot be produced, set it to null AND add a change_log entry")
        print("naming the reason plus an uncertainty entry — that is graded as an")
        print("honest gap, not as a missing field.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
