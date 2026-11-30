#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""discover.py — orient before working: show the case, the materials, the contract.

    python3 scripts/discover.py

Prints a compact, machine-readable summary of /input so the agent does not have
to guess file names or contract fields. Read-only; never writes outside /app/work.
"""

import json
import os
import sys
from pathlib import Path

CASE = Path(os.environ.get("CASE_PATH", "/input/case.json"))
INPUT = CASE.parent


def head(path, n=40):
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        return lines[:n]
    except Exception:
        return []


def main():
    out = {"case_path": str(CASE), "case_exists": CASE.exists()}
    if CASE.exists():
        try:
            out["case"] = json.loads(CASE.read_text(encoding="utf-8"))
        except Exception as e:
            out["case_error"] = str(e)
    out["contract"] = (out.get("case") or {}).get("output_contract") or []
    files = []
    if INPUT.exists():
        for p in sorted(INPUT.rglob("*")):
            if p.is_file():
                files.append({"path": str(p), "bytes": p.stat().st_size})
    out["input_files"] = files[:80]
    out["input_file_count"] = len(files)
    task = INPUT / "task.md"
    out["task_head"] = head(task, 30) if task.exists() else None
    print(json.dumps(out, ensure_ascii=False, indent=2)[:6000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
