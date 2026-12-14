#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""discover.py — orient before touching anything.

    python3 scripts/discover.py
    python3 scripts/discover.py --case /input/case.json --plan /input/plan.json

Prints the real case_id, contract fields, materials (with existence, size and
hash), SQL queries, and what is already present in work/output. It never reads
file content by guessing from a file name; it only resolves paths the case or
plan names. Always exits 0; read the printed output.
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

from common import (  # noqa: E402
    PIPELINE_NAME, PIPELINE_VERSION, case_id_of, contract_keys, read_json,
    sha256_file,
)
from analyze import (  # noqa: E402
    collect_queries, extract_required_columns, load_plan_input, resolve_materials,
    STEPS, _unreadable_result,
)
from types import SimpleNamespace  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description="List case contract and material files")
    ap.add_argument("--case", default=os.environ.get("CASE_PATH", "/input/case.json"))
    ap.add_argument("--plan", default=os.environ.get("PLAN_PATH"))
    ap.add_argument("--work", default=os.environ.get("WORK_DIR", "/app/work"))
    ap.add_argument("--out", default=os.environ.get("OUT_DIR", "/app/output"))
    args = ap.parse_args(argv)

    case_path = Path(args.case)
    case = read_json(case_path) if case_path.exists() else None
    print(f"pipeline        : {PIPELINE_NAME} v{PIPELINE_VERSION}")
    print(f"case path       : {case_path.resolve() if case_path.exists() else case_path} (exists={case_path.exists()})")
    if not isinstance(case, dict):
        print("case.json        : MISSING or NOT VALID JSON")
        print("next             : fix /input/case.json; do not fabricate data")
        return 0
    print(f"case_id         : {case_id_of(case)}")
    print(f"case sha256     : {sha256_file(case_path)}")

    ns = SimpleNamespace(plan=args.plan)
    plan_input, plan_source, plan_errors = load_plan_input(ns, case)
    if plan_input is None and args.plan:
        print(f"plan            : {args.plan} (unreadable)")
    else:
        print(f"plan source     : {plan_source}")
    contract = case.get("output_contract") or []
    fields = contract_keys(contract)
    print(f"contract fields : {len(fields)} -> {', '.join(fields) if fields else '(none declared)'}")
    req = extract_required_columns(case, plan_input)
    print(f"required cols   : {', '.join(req) if req else '(none declared)'}")
    print(f"task excerpt    : {(case.get('task') or case.get('task_description') or '')[:300]!r}")

    materials, source, missing = resolve_materials(
        case, case_path, plan_input, extra_exclude=[args.plan] if args.plan else [])
    print(f"\nmaterials ({len(materials)}, source={source}):")
    for m in materials:
        print(f"  {m['id']}  {m['format']:<7} {m['size_bytes']:>9} B  sha={m['sha256'][:12]}  {m['path']}")
        if m["format"] == "json":
            try:
                data = json.loads(Path(m["path"]).read_text(encoding="utf-8-sig"))
                if isinstance(data, list):
                    print(f"        json list of {len(data)} item(s)")
                elif isinstance(data, dict):
                    print(f"        json object keys={list(data.keys())[:8]}")
            except Exception as exc:
                print(f"        json unreadable: {exc}")
    if missing:
        print("\nMISSING referenced files (declare partial, do not invent content):")
        for m in missing:
            print(f"  ! {m['reference']}  (context={m['context']})")
    queries = collect_queries(case, plan_input)
    if queries:
        print(f"\nSQL queries ({len(queries)}):")
        for q in queries:
            print(f"  {q['id']}  owner={q.get('owner_hint')}  {q['sql'][:160]}")
    else:
        print("\nSQL queries     : none")

    print("\nstep artifacts in work dir:")
    work = Path(args.work)
    for step in STEPS:
        p = work / step["artifact"]
        print(f"  {step['id']:<13} {step['artifact']:<18} exists={p.exists()}"
              + (f"  size={p.stat().st_size}" if p.exists() else ""))
    result_path = Path(args.out) / "result.json"
    if result_path.exists():
        r = read_json(result_path, {})
        print(f"\ncurrent result  : {result_path}  status={r.get('status')} "
              f"case_id={r.get('case_id')} gaps={[g.get('field') for g in r.get('contract_gaps', [])]}")
    else:
        print(f"\ncurrent result  : {result_path} not written yet (run scaffold.py first)")
    if plan_errors:
        print("\nplan errors:")
        for e in plan_errors:
            print(f"  - {e['kind']}: {e['message']}")
    print("\nnext: python3 scripts/scaffold.py ; then read the materials and write plan.json if the task specifies columns")
    return 0


if __name__ == "__main__":
    sys.exit(main())
