#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""source_index.py — 把论文文本建成可寻址索引，并把证据片段回填成 locator。

子命令
------
build   建索引（页/段落/sentence/字符偏移）
    python3 scripts/source_index.py build --input paper.txt --out work/index.json
locate  把一个引文定位成 locator
    python3 scripts/source_index.py locate --index work/index.json --quote "verbatim text"
attach  把结果文件里每条 evidence 的 locator 回填/核对
    python3 scripts/source_index.py attach --index work/index.json \
        --result work/result.draft.json --out work/result.json

约定
----
- 偏移相对 `nanopub_lib.normalize()` 之后的归一化全文；build 会把该文本一并存进索引，
  因此 locate/attach 不需要重读原文件。
- PDF 需要可用的文本抽取后端（pdftotext 或 pypdf）。都没有时明确失败，不猜内容。
- 输出 JSON 可用 `--json` 打印到 stdout，便于 Agent 直接读。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nanopub_lib as lib  # noqa: E402

HEADING_NUM = re.compile(r"^(?:\d+(?:\.\d+)*)\.?\s+\S")
HEADING_MD = re.compile(r"^#{1,6}\s+\S")
SECTION_WORDS = {
    "abstract", "introduction", "background", "methods", "method", "materials and methods",
    "results", "discussion", "conclusions", "conclusion", "limitations", "references",
    "acknowledgements", "acknowledgments", "supplementary", "appendix",
    "摘要", "引言", "前言", "方法", "材料与方法", "结果", "讨论", "结论", "局限", "参考文献", "致谢",
}
REF_WORDS = {"references", "reference", "参考文献", "literature cited", "bibliography"}


def extract_text(path: str) -> tuple[str, dict]:
    """返回 (原始文本, 抽取信息)。PDF 需要文本后端；没有就报错而不是返回空。"""
    low = path.lower()
    info = {"path": path, "extractor": "plain-text", "warning": None}
    if low.endswith((".txt", ".md", ".markdown", ".text", ".csv", ".tsv", ".json")):
        return lib.read_text(path), info
    if low.endswith(".pdf"):
        if shutil.which("pdftotext"):
            out = subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8", path, "-"],
                                 capture_output=True, text=False)
            if out.returncode == 0 and out.stdout.strip():
                info["extractor"] = "pdftotext -layout"
                return out.stdout.decode("utf-8", errors="replace"), info
        try:
            from pypdf import PdfReader  # type: ignore
        except Exception:
            raise SystemExit(
                "no PDF text backend: install poppler(pdftotext) or `pip install pypdf`; "
                "do not guess the content")
        reader = PdfReader(path)
        pages = [(p.extract_text() or "") for p in reader.pages]
        if not "".join(pages).strip():
            raise SystemExit(
                "PDF has no text layer (scanned?). Report status=partial and do not invent text.")
        info["extractor"] = "pypdf"
        return "\f".join(pages), info
    raise SystemExit("unsupported input type: %s" % path)


def is_heading(text: str) -> bool:
    t = text.strip()
    if not t or len(t) > 90 or "\n" in t:
        return False
    low = t.lower().strip(" .:：")
    if low in SECTION_WORDS:
        return True
    if HEADING_MD.match(t) or HEADING_NUM.match(t):
        return True
    letters = [c for c in t if c.isalpha()]
    return bool(letters) and len(letters) >= 3 and all(c.isupper() for c in letters)


def split_paragraphs(raw: str):
    """按页 / 空行 / 标题行切段，返回 [(page_no, para_no_in_page, text)]。

    标题行单独成段，避免 "3 Results" 与紧随其后的正文粘成一个无法识别标题的块。
    """
    out = []
    pages = raw.split("\f")
    for pi, page in enumerate(pages, start=1):
        page = page.replace("\r\n", "\n").replace("\r", "\n")
        para = 0
        buf = []

        def flush():
            nonlocal para
            text = "\n".join(buf).strip()
            buf.clear()
            if text:
                para += 1
                out.append((pi, para, text))

        for line in page.split("\n"):
            if not line.strip():
                flush()
                continue
            if is_heading(line):
                flush()
                para += 1
                out.append((pi, para, line.strip()))
                continue
            buf.append(line)
        flush()
    return out


def build_index(path: str, source_id: str) -> dict:
    raw, info = extract_text(path)
    canonical = lib.normalize(raw)
    if len(canonical) < 200:
        info["warning"] = "normalized text shorter than 200 chars; check text layer"
    paras = split_paragraphs(raw)

    blocks, pages = [], {}
    cursor = 0
    section = None
    in_refs = False
    for page_no, para_no, raw_par in paras:
        text = lib.normalize(raw_par)
        if not text:
            continue
        start = canonical.find(text, cursor)
        if start < 0:  # 归一化后跨段拼接失败时退化为顺序游标，保证不丢段
            start = cursor
        end = start + len(text)
        cursor = max(cursor, end)
        # 参考文献之后不再把编号条目误判成新章节（"1. Placeholder R. ..." 不是标题）
        if is_heading(text) and not in_refs:
            section = text.strip("# ").strip()
            in_refs = section.lower().strip(" .:：") in REF_WORDS
        block_id = "p%03d-b%03d" % (page_no, para_no)
        sents = []
        for si, (s, e) in enumerate(lib.sentence_spans(text), start=1):
            sents.append({
                "sentence_id": "%s-s%03d" % (block_id, si),
                "index": si,
                "char_start": start + s,
                "char_end": start + e,
                "text": text[s:e],
            })
        blocks.append({
            "block_id": block_id,
            "page": page_no,
            "paragraph": para_no,
            "section": section,
            "char_start": start,
            "char_end": end,
            "in_references": in_refs,
            "text": text,
            "sentences": sents,
        })
        pg = pages.setdefault(page_no, {"page": page_no, "char_start": start,
                                        "char_end": end, "blocks": []})
        pg["char_start"] = min(pg["char_start"], start)
        pg["char_end"] = max(pg["char_end"], end)
        pg["blocks"].append(block_id)

    return {
        "tool": "source_index",
        "version": lib.VERSION,
        "source_id": source_id,
        "input": os.path.abspath(path),
        "sha256": lib.sha256_file(path),
        "extractor": info,
        "chars": len(canonical),
        "pages": [pages[k] for k in sorted(pages)],
        "blocks": blocks,
        "text": canonical,
    }


def block_at(index: dict, pos: int):
    for b in index.get("blocks", []):
        if b["char_start"] <= pos < b["char_end"]:
            return b
    return None


def locator_for(index: dict, start: int, end: int) -> dict:
    b = block_at(index, start)
    if b is None:
        return {"page": None, "section": None, "block_id": None, "paragraph": None,
                "sentence": None, "char_start": start, "char_end": end}
    sent = None
    for s in b.get("sentences", []):
        if s["char_start"] <= start < s["char_end"]:
            sent = s["index"]
            break
    return {
        "page": b["page"],
        "section": b.get("section"),
        "block_id": b["block_id"],
        "paragraph": b.get("paragraph"),
        "sentence": sent,
        "char_start": start,
        "char_end": end,
    }


def cmd_build(a) -> int:
    if not os.path.isfile(a.input):
        print("input not found: %s" % a.input, file=sys.stderr)
        return 2
    idx = build_index(a.input, a.source_id or os.path.splitext(os.path.basename(a.input))[0])
    lib.write_json(a.out, idx)
    msg = {
        "out": a.out,
        "source_id": idx["source_id"],
        "sha256": idx["sha256"],
        "chars": idx["chars"],
        "pages": len(idx["pages"]),
        "blocks": len(idx["blocks"]),
        "sentences": sum(len(b["sentences"]) for b in idx["blocks"]),
        "extractor": idx["extractor"],
    }
    print(json.dumps(msg, ensure_ascii=False, indent=2) if a.json else
          "indexed %s -> %s (%d chars, %d pages, %d blocks, %d sentences)"
          % (a.input, a.out, idx["chars"], len(idx["pages"]), len(idx["blocks"]), msg["sentences"]))
    return 0


def cmd_locate(a) -> int:
    idx = lib.load_json(a.index)
    res = lib.anchor(a.quote, idx["text"])
    if not res["found"]:
        hint = lib.nearest_block(a.quote, idx.get("blocks"))
        out = {"found": False, "reason": res["reason"], "hint": hint}
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 1
    out = {"found": True, "match": res["mode"],
           "locator": locator_for(idx, res["start"], res["end"]),
           "quote": idx["text"][res["start"]:res["end"]]}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def cmd_attach(a) -> int:
    idx = lib.load_json(a.index)
    result = lib.load_json(a.result)
    unresolved, conflicts, filled = [], [], 0
    for np_row in result.get("nanopublications", []):
        for ev in np_row.get("evidence", []):
            snip = ev.get("snippet") or ""
            res = lib.anchor(snip, idx["text"])
            if not res["found"]:
                unresolved.append({
                    "assertion_id": (np_row.get("assertion") or {}).get("assertion_id"),
                    "evidence_id": ev.get("evidence_id"),
                    "snippet": snip[:80],
                    "hint": lib.nearest_block(snip, idx.get("blocks")),
                })
                continue
            new = locator_for(idx, res["start"], res["end"])
            old = ev.get("locator") or {}
            if old.get("char_start") is not None and not a.force:
                if (old.get("char_start"), old.get("char_end")) != (new["char_start"], new["char_end"]):
                    conflicts.append({
                        "evidence_id": ev.get("evidence_id"),
                        "declared": [old.get("char_start"), old.get("char_end")],
                        "computed": [new["char_start"], new["char_end"]],
                    })
                    continue
            merged = dict(old)
            for k, v in new.items():
                if v is not None and (a.force or merged.get(k) in (None, "", [])):
                    merged[k] = v
            ev["locator"] = merged
            filled += 1
    out_path = a.out or (os.path.splitext(a.result)[0] + ".located.json")
    lib.write_json(out_path, result)
    report = {"out": out_path, "filled": filled, "unresolved": unresolved,
              "conflicts": conflicts, "ok": not unresolved and not conflicts}
    print(json.dumps(report, ensure_ascii=False, indent=2) if a.json else
          "filled %d evidence locators -> %s\nunresolved=%d conflicts=%d"
          % (filled, out_path, len(unresolved), len(conflicts)))
    return 0 if report["ok"] else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="build/locate/attach evidence locators")
    sub = ap.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("build", help="build a page/paragraph/sentence index")
    b.add_argument("--input", required=True)
    b.add_argument("--out", required=True)
    b.add_argument("--source-id", default=None)
    b.add_argument("--json", action="store_true")
    b.set_defaults(func=cmd_build)

    lo = sub.add_parser("locate", help="locate a verbatim quote")
    lo.add_argument("--index", required=True)
    lo.add_argument("--quote", required=True)
    lo.set_defaults(func=cmd_locate)

    at = sub.add_parser("attach", help="fill evidence locators from the index")
    at.add_argument("--index", required=True)
    at.add_argument("--result", required=True)
    at.add_argument("--out", default=None)
    at.add_argument("--force", action="store_true",
                    help="overwrite existing char offsets with computed ones")
    at.add_argument("--json", action="store_true")
    at.set_defaults(func=cmd_attach)

    a = ap.parse_args()
    return a.func(a)


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    sys.exit(main())
