#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""discover.py — orient before analysing: case, contract, task, data fields.

    python3 scripts/discover.py
    python3 scripts/discover.py --case /input/case.json

Read-only. Prints a compact JSON summary so the agent never guesses file names,
contract fields, column types or table names. Always exits 0.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import sqlite3
import sys
from pathlib import Path

DEFAULT_CASE = Path(os.environ.get("CASE_PATH", "/input/case.json"))


def read_text(path: Path, limit=6000):
    try:
        return path.read_text(encoding="utf-8", errors="replace")[:limit]
    except Exception:
        return None


def peek_csv(path: Path, max_rows=4):
    info = {"path": str(path), "bytes": path.stat().st_size}
    try:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        first = text.splitlines()[0] if text.splitlines() else ""
        if path.suffix.lower() == ".tsv":
            delim = "\t"
        else:
            try:
                delim = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|").delimiter
            except csv.Error:
                delim = ","
        rows = list(csv.reader(io.StringIO(text), delimiter=delim))
        header = rows[0] if rows else []
        data = rows[1:]
        info.update({
            "delimiter": "tab" if delim == "\t" else delim,
            "header": header,
            "rows": len([r for r in data if any((c or "").strip() for c in r)]),
            "missing_per_column": {
                h: sum(1 for r in data if (i >= len(r)) or (r[i] or "").strip() == ""
                       or (r[i] or "").strip().lower() in ("na", "n/a", "nan", "null", "none", "missing"))
                for i, h in enumerate(header)
            },
            "sample_rows": data[:max_rows],
        })
    except Exception as exc:
        info["error"] = str(exc)
    return info


def peek_sqlite(path: Path):
    info = {"path": str(path), "bytes": path.stat().st_size}
    try:
        con = sqlite3.connect("file:%s?mode=ro" % path.as_posix(), uri=True)
        tables = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()]
        info["tables"] = {}
        for t in tables:
            safe = t.replace('"', '""')
            try:
                count = con.execute('SELECT COUNT(*) FROM "%s"' % safe).fetchone()[0]
                cols = [{"name": r[1], "declared_type": r[2]}
                        for r in con.execute('PRAGMA table_info("%s")' % safe).fetchall()]
                info["tables"][t] = {"rows": count, "columns": cols}
            except sqlite3.Error as exc:
                info["tables"][t] = {"error": str(exc)}
        con.close()
    except Exception as exc:
        info["error"] = str(exc)
    return info


def main(argv=None):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default=str(DEFAULT_CASE))
    a = ap.parse_args(argv)
    case_path = Path(a.case)
    base = case_path.parent if case_path.exists() else Path("/input")
    out = {"case_path": str(case_path), "case_exists": case_path.exists()}
    case = {}
    if case_path.exists():
        try:
            case = json.loads(case_path.read_text(encoding="utf-8-sig"))
            out["case_keys"] = sorted(case.keys()) if isinstance(case, dict) else []
            out["case"] = case
        except Exception as exc:
            out["case_error"] = str(exc)
    out["contract"] = (case.get("output_contract") if isinstance(case, dict) else None)
    out["analysis_spec"] = (case.get("analysis") if isinstance(case, dict) else None)
    out["data_dictionary_keys"] = (sorted(case.get("data_dictionary", {}).keys())
                                   if isinstance(case, dict) and isinstance(case.get("data_dictionary"), dict)
                                   else None)
    task = base / "task.md"
    out["task_head"] = read_text(task, 2500) if task.exists() else None

    files = []
    if base.exists():
        for p in sorted(base.rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts:
                files.append({"path": str(p), "bytes": p.stat().st_size,
                              "suffix": p.suffix.lower()})
    out["input_files"] = files[:100]
    out["input_file_count"] = len(files)

    table_files = []
    if base.exists():
        for p in base.rglob("*"):
            if not p.is_file():
                continue
            suf = p.suffix.lower()
            if suf in (".csv", ".tsv"):
                table_files.append(peek_csv(p))
            elif suf in (".db", ".sqlite", ".sqlite3"):
                table_files.append(peek_sqlite(p))
    out["table_peeks"] = table_files[:20]

    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
