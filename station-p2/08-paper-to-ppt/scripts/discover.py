#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""discover.py - orient before reading: case paths, materials, contract, PPTX shape.

    python3 scripts/discover.py
    python3 scripts/discover.py --case /input/case.json --out /app/work/discover.json

Read-only except for the optional --out file. Prints a compact JSON summary so
the agent reads the real material paths and template metadata instead of
guessing from file names. Never assumes a paper name or a template schema.
"""

import argparse
import json
import os
import re
import sys
import zipfile
from pathlib import Path

CASE = Path(os.environ.get("CASE_PATH", "/input/case.json"))
FILE_EXTS = {
    ".pdf", ".md", ".txt", ".json", ".pptx", ".ppt", ".potx", ".docx", ".doc",
    ".csv", ".tsv", ".xlsx", ".png", ".jpg", ".jpeg", ".svg", ".tex", ".bib",
}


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


def looks_like_path(s):
    if not isinstance(s, str) or not s.strip() or "://" in s:
        return False
    try:
        suffix = Path(s.strip()).suffix.lower()
    except Exception:
        return False
    if suffix in FILE_EXTS:
        return True
    return ("/" in s or "\\" in s) and len(s) < 600


def resolve_path(raw, base):
    p = Path(raw)
    if p.is_absolute():
        return p
    return base / p


def walk_case_strings(node, keypath=""):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from walk_case_strings(v, "%s.%s" % (keypath, k) if keypath else str(k))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from walk_case_strings(v, "%s[%d]" % (keypath, i))
    elif isinstance(node, str):
        yield keypath, node


def inspect_pptx(path):
    """Read-only template census using the zip container (stdlib only)."""
    info = {"path": str(path), "bytes": path.stat().st_size, "kind": "pptx"}
    try:
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
            slides = sorted(n for n in names if re.match(r"ppt/slides/slide\d+\.xml$", n))
            layouts = sorted(n for n in names if re.match(r"ppt/slideLayouts/slideLayout\d+\.xml$", n))
            masters = sorted(n for n in names if re.match(r"ppt/slideMasters/slideMaster\d+\.xml$", n))
            themes = sorted(n for n in names if re.match(r"ppt/theme/theme\d+\.xml$", n))
            layout_names = []
            for n in layouts:
                try:
                    xml = zf.read(n).decode("utf-8", "replace")
                    m = re.search(r'<p:cSld[^>]*\bname="([^"]*)"', xml)
                    layout_names.append(m.group(1) if m else n.rsplit("/", 1)[-1])
                except Exception:
                    layout_names.append(n.rsplit("/", 1)[-1])
            slide_size = None
            try:
                pres = zf.read("ppt/presentation.xml").decode("utf-8", "replace")
                m = re.search(r'<p:sldSz\b[^>]*\bcx="(\d+)"[^>]*\bcy="(\d+)"', pres)
                if m:
                    cx, cy = int(m.group(1)), int(m.group(2))
                    slide_size = {
                        "cx_emu": cx, "cy_emu": cy,
                        "width_in": round(cx / 914400, 3),
                        "height_in": round(cy / 914400, 3),
                    }
            except Exception:
                pass
            theme_fonts = {}
            if themes:
                try:
                    xml = zf.read(themes[0]).decode("utf-8", "replace")
                    for which in ("majorFont", "minorFont"):
                        m = re.search(r"<a:%s>.*?<a:latin\s+typeface=\"([^\"]*)\"" % which, xml, re.S)
                        if m:
                            theme_fonts[which] = m.group(1)
                except Exception:
                    pass
            info.update({
                "slide_count": len(slides),
                "layout_count": len(layouts),
                "master_count": len(masters),
                "theme_count": len(themes),
                "layout_names": layout_names,
                "theme_fonts": theme_fonts,
                "slide_size": slide_size,
                "has_notes": any(n.startswith("ppt/notesSlides/") for n in names),
            })
    except Exception as exc:
        info["error"] = "%s: %s" % (type(exc).__name__, exc)
    return info


def scalar_summary(case, limit=40):
    if not isinstance(case, dict):
        return {}
    out = {}
    for k, v in case.items():
        if isinstance(v, (str, int, float, bool)) or v is None:
            if isinstance(v, str) and len(v) > 400:
                v = v[:400] + "..."
            out[k] = v
        elif isinstance(v, (list, dict)):
            out[k] = {"type": type(v).__name__, "len": len(v)}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default=os.environ.get("CASE_PATH", str(CASE)))
    ap.add_argument("--out", default=None, help="also write the summary as UTF-8 JSON")
    args = ap.parse_args()

    case_path = Path(args.case)
    base = case_path.parent
    case = read_json(case_path)

    out = {
        "case_path": str(case_path),
        "case_exists": case_path.exists(),
        "case_readable": case is not None,
        "input_dir": str(base),
        "case_scalars": scalar_summary(case) if case is not None else {},
    }

    contract = []
    if isinstance(case, dict):
        v = case.get("output_contract") or case.get("outputContract")
        if isinstance(v, list):
            contract = [x for x in v if isinstance(x, str)]
        elif isinstance(v, dict):
            contract = list(v.keys())
    out["output_contract"] = contract

    materials = []
    seen = set()
    if case is not None:
        for keypath, value in walk_case_strings(case):
            if not looks_like_path(value):
                continue
            p = resolve_path(value.strip(), base)
            if p.exists() and p.is_file():
                sp = str(p.resolve())
                if sp not in seen:
                    seen.add(sp)
                    item = {
                        "field": keypath,
                        "raw_value": value.strip(),
                        "path": sp,
                        "bytes": p.stat().st_size,
                        "suffix": p.suffix.lower(),
                    }
                    if p.suffix.lower() in (".pptx", ".potx"):
                        item.update(inspect_pptx(p))
                    materials.append(item)
    out["materials"] = materials
    out["material_notes"] = (
        "Paths above were found by walking string values in case.json; "
        "verify them by reading the actual files. Files not present here may "
        "still be in the input directory."
    )

    files = []
    if base.exists():
        for p in sorted(base.rglob("*")):
            if p.is_file():
                item = {
                    "path": str(p),
                    "bytes": p.stat().st_size,
                    "suffix": p.suffix.lower(),
                }
                if p.suffix.lower() in (".pptx", ".potx") and item["bytes"] < 50 * 1024 * 1024:
                    item["pptx"] = inspect_pptx(p)
                files.append(item)
    out["input_files"] = files[:120]
    out["input_file_count"] = len(files)

    task = base / "task.md"
    if task.exists():
        text = task.read_text(encoding="utf-8", errors="replace")
        out["task"] = {
            "path": str(task),
            "chars": len(text),
            "head": text.splitlines()[:50],
        }
    else:
        out["task"] = None

    printed = json.dumps(out, ensure_ascii=False, indent=2)
    print(printed[:14000])
    if len(printed) > 14000:
        print("... [truncated; write with --out for the full summary]")

    if args.out:
        outp = Path(args.out)
        outp.parent.mkdir(parents=True, exist_ok=True)
        outp.write_text(printed + "\n", encoding="utf-8")
        print("wrote:", outp)
    return 0


if __name__ == "__main__":
    sys.exit(main())
