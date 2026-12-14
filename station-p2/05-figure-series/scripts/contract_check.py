#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""contract_check.py — final gate: does result.json satisfy the case contract?

    python3 scripts/contract_check.py
    python3 scripts/contract_check.py --case /input/case.json --out /app/output/result.json

It does not judge image quality. It answers the question the grader also asks:
are all output_contract fields present, non-null and non-empty? Run it last, fill
what it lists, run it again. It exits 0 after a completed check; read VERDICT.
"""

import argparse
import json
import sys
from pathlib import Path

FALLBACK_FIELDS = [
    "case_id",
    "status",
    "figures",
    "style_config",
    "asset_mapping",
    "sources",
    "uncertainty",
    "change_log",
]
# A legitimately empty list is a truthful answer for these fields ("nothing to
# report"), so they are not failures when present and empty.
MAY_BE_EMPTY = {"uncertainty", "waivers", "limitations"}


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


def is_empty(value):
    if value is None:
        return True
    if isinstance(value, (str, list, dict)) and len(value) == 0:
        return True
    return False


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", default="/input/case.json")
    parser.add_argument("--out", default="/app/output/result.json")
    args = parser.parse_args(argv)

    case_path = Path(args.case)
    case = {}
    if case_path.exists():
        try:
            case = json.loads(case_path.read_text(encoding="utf-8-sig"))
        except Exception:
            case = {}
    fields = contract_fields(case)
    source = "case.output_contract"
    if not fields:
        fields = FALLBACK_FIELDS
        source = "fallback (case declares no output_contract)"
    if not Path(args.out).exists():
        print("MISSING FILE:", args.out)
        print("run scripts/scaffold.py first")
        print("VERDICT: incomplete")
        return 0
    try:
        result = json.loads(Path(args.out).read_text(encoding="utf-8-sig"))
    except Exception as exc:
        print("UNREADABLE RESULT:", exc)
        print("VERDICT: incomplete")
        return 0

    missing = [field for field in fields if field not in result]
    empty = [
        field
        for field in fields
        if field in result and is_empty(result[field]) and field not in MAY_BE_EMPTY
    ]
    no_case_id = is_empty(result.get("case_id"))

    print("contract source :", source)
    print("contract fields :", len(fields), fields)
    print("missing         :", missing or "none")
    print("present but empty:", empty or "none")
    print("case_id         :", "MISSING" if no_case_id else result.get("case_id"))
    print("status          :", result.get("status"))

    ok = not missing and not empty and not no_case_id
    print("VERDICT:", "complete" if ok else "incomplete")
    if not ok:
        print("\nFill the fields above. If a field cannot be produced, set it to null AND")
        print("add a change_log entry naming the reason plus an uncertainty entry; that")
        print("is an honest gap. A field that is simply absent counts as a failure.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
