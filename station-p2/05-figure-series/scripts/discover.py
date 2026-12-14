#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""discover.py — orient before touching the figure series.

    python3 scripts/discover.py
    python3 scripts/discover.py --case /input/case.json

Prints the real case path, its top-level keys, the output_contract fields, the
files under /input (and their type, so a PNG is not mistaken for text), and the
head of task.md. Read-only. Use the printed paths; do not infer content from a
file name. This script exits 0 even when the case is missing, so read the JSON.
"""

import argparse
import json
import os
import sys
from pathlib import Path

CASE = Path(os.environ.get("CASE_PATH", "/input/case.json"))
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".svg", ".pdf", ".eps"}


def contract_fields(case):
    """Best-effort extraction: lists, dicts, camelCase and one nested level."""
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


def hint_list(case, keys):
    for key in keys:
        value = case.get(key) if isinstance(case, dict) else None
        if isinstance(value, list):
            return value
    return None


def read_head(path, n=40):
    try:
        return path.read_text(encoding="utf-8", errors="replace").splitlines()[:n]
    except Exception:
        return []


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", default=str(CASE))
    args = parser.parse_args(argv)
    case_path = Path(args.case)
    input_dir = case_path.parent
    out = {"case_path": str(case_path), "case_exists": case_path.exists()}
    case = None
    if case_path.exists():
        try:
            case = json.loads(case_path.read_text(encoding="utf-8-sig"))
        except Exception as exc:
            out["case_error"] = str(exc)
    if isinstance(case, dict):
        out["case_id"] = case.get("case_id") or case.get("caseId") or case.get("id")
        out["top_level_keys"] = sorted(case.keys())
        out["output_contract_fields"] = contract_fields(case)
        figures = hint_list(case, ["figures", "figure_list", "drawings", "items", "drafts"])
        assets = hint_list(case, ["assets", "materials", "available_assets", "asset_pool"])
        out["figures_hint"] = {
            "count": len(figures) if figures is not None else None,
            "keys": sorted(figures[0].keys()) if figures and isinstance(figures[0], dict) else [],
        }
        out["assets_hint"] = {
            "count": len(assets) if assets is not None else None,
            "keys": sorted(assets[0].keys()) if assets and isinstance(assets[0], dict) else [],
        }
        style = case.get("style") or case.get("style_config") or case.get("style_rules")
        out["style_hint_present"] = style is not None
        out["constraints_present"] = case.get("constraints") is not None
    else:
        out["output_contract_fields"] = []

    files = []
    if input_dir.exists():
        for path in sorted(input_dir.rglob("*")):
            if not path.is_file():
                continue
            suffix = path.suffix.lower()
            files.append(
                {
                    "path": str(path),
                    "bytes": path.stat().st_size,
                    "kind": "image_or_binary" if suffix in IMAGE_EXT else (suffix or "no_ext"),
                }
            )
    out["input_files"] = files[:200]
    out["input_file_count"] = len(files)
    task = input_dir / "task.md"
    out["task_head"] = read_head(task, 30) if task.exists() else None
    out["hint"] = (
        "Open case.json and each path it names; inspect image/PDF materials with the "
        "runtime's image/PDF reader. Never guess content from file names."
    )
    print(json.dumps(out, ensure_ascii=False, indent=2)[:9000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
