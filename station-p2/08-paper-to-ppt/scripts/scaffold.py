#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""scaffold.py - write a contract-shaped /app/output/result.json immediately.

The evaluator runs this skill with a fixed case and a hard budget. If the agent
runs out of time, a result file still has to exist. This script creates it in
under a second, before any paper is read.

    python3 scripts/scaffold.py
    python3 scripts/scaffold.py --case /input/case.json --out /app/output/result.json

Exit code is always 0 (a missing case is reported, but the skeleton is written),
matching the shared P1 helper convention: read the printed output, not the exit
code.
"""

import argparse
import json
import os
import sys
from pathlib import Path

DEFAULT_CASE = "/input/case.json"
DEFAULT_OUT = "/app/output/result.json"

BASE_RESULT = {
    "case_id": None,
    "status": "partial",
    "task": "paper_to_academic_ppt",
    "reason": "skeleton only; fill from the actual materials",
    "storyline": {
        "problem": None,
        "gap": None,
        "method": None,
        "key_evidence": [],
        "conclusion": None,
        "limitations": [],
        "main_claim": None,
    },
    "constraints": {},
    "sources": [],
    "slides": [],
    "evidence_map": [],
    "speaker_notes": [],
    "deck": {
        "path": None,
        "format": "pptx",
        "editable": None,
        "slide_count": 0,
    },
    "previews": [],
    "render_check": {"status": "not_run"},
    "qc": {"contract": None, "evidence": None, "layout": None},
    "uncertainty": [{"reason": "skeleton only; fill the fields from the case"}],
    "change_log": [
        {
            "at": "step 0",
            "action": "scaffold",
            "detail": "skeleton written before reading the case",
        }
    ],
}


def read_json(path):
    """Read UTF-8 JSON. Returns None when the file is absent or malformed."""
    p = Path(path)
    if not p.exists():
        return None
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return json.loads(p.read_text(encoding=enc))
        except Exception:
            continue
    return None


def find_case_id(case):
    if not isinstance(case, dict):
        return None
    for key in ("case_id", "caseId", "id", "challenge_id", "challengeId"):
        v = case.get(key)
        if isinstance(v, (str, int)) and str(v).strip():
            return str(v)
    return None


def _strings_in_list(v):
    return [x for x in v if isinstance(x, str) and x.strip()] if isinstance(v, list) else []


def find_contract(case, depth=0):
    """Collect output_contract field names without assuming one exact shape.

    Handles a list, a dict with fields/required, a dict of field definitions,
    and nested objects up to a small depth. Order is preserved, duplicates are
    removed.
    """
    found = []

    def add(x):
        if isinstance(x, str) and x.strip() and x not in found:
            found.append(x)

    if not isinstance(case, dict):
        return found

    for key, value in case.items():
        kl = key.lower()
        if "contract" in kl or kl in ("required_fields", "required_outputs"):
            if isinstance(value, list):
                for x in _strings_in_list(value):
                    add(x)
            elif isinstance(value, dict):
                for subkey in ("fields", "required", "items", "keys"):
                    if subkey in value:
                        for x in _strings_in_list(value.get(subkey)):
                            add(x)
                if not any(isinstance(v, (list, str)) for v in value.values()):
                    for x in value.keys():
                        add(x)
        elif depth < 2 and isinstance(value, dict):
            for x in find_contract(value, depth + 1):
                add(x)
    return found


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default=os.environ.get("CASE_PATH", DEFAULT_CASE))
    ap.add_argument("--out", default=os.environ.get("OUT_PATH", DEFAULT_OUT))
    args = ap.parse_args()

    case = read_json(args.case)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)

    if case is None:
        result = json.loads(json.dumps(BASE_RESULT, ensure_ascii=False))
        result["status"] = "unreadable"
        result["reason"] = "case.json not found or not valid JSON at %s" % args.case
        result["uncertainty"] = [{"reason": "case file unreadable; nothing extracted"}]
        result["change_log"] = [
            {"at": "step 0", "action": "scaffold", "detail": "case unreadable"}
        ]
        out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("wrote skeleton (case unreadable):", out)
        return 0

    contract = find_contract(case)
    result = json.loads(json.dumps(BASE_RESULT, ensure_ascii=False))
    result["case_id"] = find_case_id(case)
    for field in contract:
        if field not in result:
            result[field] = None

    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("wrote skeleton:", out)
    print("case_id:", result["case_id"])
    print("contract fields (%d): %s" % (len(contract), ", ".join(contract) or "none named"))
    extra = [f for f in contract if f not in BASE_RESULT]
    if extra:
        print("contract fields beyond the standard skeleton (currently null):", ", ".join(extra))
    print("next: python3 scripts/discover.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
