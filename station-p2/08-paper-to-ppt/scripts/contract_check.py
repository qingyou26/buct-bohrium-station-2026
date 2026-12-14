#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""contract_check.py - final gate for /app/output/result.json.

    python3 scripts/contract_check.py
    python3 scripts/contract_check.py --case /input/case.json --out /app/output/result.json --strict

Answers only one question: are all fields named by the case's output_contract
present, non-null and non-empty? It does not judge slide quality; use
check_evidence.py, check_layout.py and render_deck.py for that.

By convention this helper exits 0 even when the verdict is incomplete, like the
P1 helpers. Pass --strict to get exit code 2 on an incomplete contract.
"""

import argparse
import json
import os
import sys
from pathlib import Path

DEFAULT_CASE = "/input/case.json"
DEFAULT_OUT = "/app/output/result.json"
FALLBACK_FIELDS = [
    "case_id", "status", "slides", "evidence_map", "sources", "uncertainty",
    "change_log",
]
ALLOWED_STATUS = {"ok", "partial", "unreadable", "refused"}


def read_json(path):
    p = Path(path)
    if not p.exists():
        return None
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return json.loads(p.read_text(encoding=enc))
        except Exception:
            continue
    return None


def is_empty(value):
    if value is None:
        return True
    if isinstance(value, (str, list, dict)) and len(value) == 0:
        return True
    return False


def _strings_in_list(v):
    return [x for x in v if isinstance(x, str) and x.strip()] if isinstance(v, list) else []


def find_contract(case, depth=0):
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


def _documented_gap(result, field):
    """Is an empty field explained in uncertainty or change_log?"""
    f = str(field).lower()
    for key in ("uncertainty", "change_log"):
        entries = result.get(key)
        if isinstance(entries, list):
            for e in entries:
                blob = json.dumps(e, ensure_ascii=False).lower()
                if f in blob:
                    return True
    return False


def artifact_summary(result):
    problems, notes = [], []
    deck = result.get("deck")
    deck_path = None
    if isinstance(deck, dict):
        deck_path = deck.get("path")
        if deck_path and not Path(str(deck_path)).exists():
            problems.append("deck.path does not exist: %s" % deck_path)
    elif isinstance(deck, str):
        deck_path = deck
        if not Path(deck_path).exists():
            problems.append("deck path does not exist: %s" % deck_path)
    else:
        notes.append("deck field is absent or empty; the editable .pptx is the main deliverable")

    previews = result.get("previews")
    if isinstance(previews, list):
        if not previews:
            notes.append("previews is empty; no rendered PDF/PNG pair is offered for inspection")
        for item in previews:
            path = item.get("path") if isinstance(item, dict) else item
            if path and not Path(str(path)).exists():
                problems.append("preview path does not exist: %s" % path)
    else:
        notes.append("previews field is absent or not a list")

    slides = result.get("slides")
    emap = result.get("evidence_map")
    if isinstance(slides, list) and slides and not emap:
        notes.append("slides exist but evidence_map is empty, so page-level anchoring is incomplete")
    if isinstance(slides, list):
        ids = [s.get("slide_id") for s in slides if isinstance(s, dict) and s.get("slide_id")]
        if len(ids) != len(set(ids)):
            problems.append("slide_id values are not unique")
    if isinstance(emap, list) and isinstance(slides, list) and emap:
        if len(emap) != len(slides):
            notes.append("evidence_map has %d entries for %d slides" % (len(emap), len(slides)))

    render = result.get("render_check")
    if not isinstance(render, dict) or render.get("status") in (None, "not_run"):
        notes.append("render_check has not been run")
    elif render.get("status") not in ("ok", "rendered", "fallback", "failed", "skipped"):
        notes.append("render_check.status is unusual: %r" % (render.get("status"),))
    return problems, notes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default=os.environ.get("CASE_PATH", DEFAULT_CASE))
    ap.add_argument("--out", default=os.environ.get("OUT_PATH", DEFAULT_OUT))
    ap.add_argument("--strict", action="store_true", help="exit 2 when the verdict is incomplete")
    args = ap.parse_args()

    case = read_json(args.case) or {}
    contract = find_contract(case)
    contract_source = "case.json"
    if not contract:
        contract = list(FALLBACK_FIELDS)
        contract_source = "built-in task contract (case.json named none)"

    out_path = Path(args.out)
    if not out_path.exists():
        print("MISSING FILE:", out_path)
        print("run scripts/scaffold.py first")
        return 2 if args.strict else 0
    result = read_json(out_path)
    if result is None:
        print("UNREADABLE JSON:", out_path)
        return 2 if args.strict else 0

    missing = [k for k in contract if k not in result]
    empty = [k for k in contract if k in result and is_empty(result[k])]
    case_id = result.get("case_id")
    status = result.get("status")
    no_case_id = is_empty(case_id)

    print("result file      :", out_path)
    print("contract source  :", contract_source)
    print("contract fields  :", len(contract))
    print("fields           :", ", ".join(contract))
    print("missing          :", missing or "none")
    print("present but empty:", empty or "none")
    print("case_id          :", "MISSING" if no_case_id else case_id)
    print("status           :", status, "" if status in ALLOWED_STATUS else "(unexpected; allowed: ok/partial/unreadable/refused)")

    if empty:
        undocumented = [f for f in empty if not _documented_gap(result, f)]
        print("empty but not explained in uncertainty/change_log:", undocumented or "none")
        for f in empty:
            print("  - %s: %s" % (f, "explained" if _documented_gap(result, f) else "UNDOCUMENTED"))

    problems, notes = artifact_summary(result)
    print("artifact problems:", problems or "none")
    for n in notes:
        print("artifact note    :", n)

    ok = not missing and not empty and not no_case_id
    print("VERDICT:", "complete" if ok else "incomplete")
    if not ok:
        print("\nHow to fix: fill the fields listed above. If a field genuinely")
        print("cannot be produced, set it to null, add an uncertainty entry and a")
        print("change_log entry naming the reason. Never drop a contract field.")
    print("Quality gates are separate: check_evidence.py, check_layout.py, render_deck.py.")
    return 0 if (ok or not args.strict) else 2


if __name__ == "__main__":
    sys.exit(main())
