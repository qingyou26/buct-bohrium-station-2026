#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_deck.py - generate or edit an academic deck from /input/case.json.

    python3 scripts/build_deck.py --case /input/case.json --out /app/output
    python3 scripts/build_deck.py --case examples/input/case.example.json --out examples/output

Reads the case, builds a slide plan (one claim per slide), fills a supplied
template's real layouts with python-pptx, writes speaker notes and result.json.
An optional "edits" list applies targeted page edits and records them.
Requires python-pptx.
"""

import argparse
import json
import re
import sys
from pathlib import Path

try:
    from pptx import Presentation
    from pptx.util import Inches, Pt
except Exception as exc:  # pragma: no cover
    print("python-pptx unavailable:", exc)
    sys.exit(2)


def read_text(path):
    p = Path(path)
    if not p.exists():
        return ""
    if p.suffix.lower() == ".txt" or p.suffix.lower() == ".md":
        return p.read_text(encoding="utf-8", errors="replace")
    if p.suffix.lower() == ".pdf":
        try:
            from pypdf import PdfReader
        except Exception:
            return ""
        try:
            return "\n".join((pg.extract_text() or "") for pg in PdfReader(str(p)).pages)
        except Exception:
            return ""
    return ""


def split_sections(text):
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    title = lines[0] if lines else "Untitled"
    sections, cur = [], None
    for l in lines[1:]:
        m = re.match(r"^(?:\d+\.?\s*)?(Abstract|Introduction|Methods?|Results?|Discussion|Conclusion|Limitations?)\s*[:.]?\s*$", l, re.I)
        if m:
            cur = {"heading": m.group(1), "text": []}
            sections.append(cur)
        elif cur is not None:
            cur["text"].append(l)
    if not sections:
        sections = [{"heading": "Summary", "text": lines[1:12]}]
    return title, sections


def bullets(lines, limit=5):
    out = []
    for l in lines:
        l = l.lstrip("-•* ").strip()
        if l and len(l) > 3:
            out.append(l[:160])
        if len(out) >= limit:
            break
    return out


def fill_placeholders(slide, title, body):
    title_ph = slide.shapes.title
    if title_ph is not None:
        title_ph.text = title
    for shape in slide.placeholders:
        idx = shape.placeholder_format.idx
        if idx in (1, 2) and shape != title_ph and body:
            tf = shape.text_frame
            tf.text = body[0] if body else ""
            for b in body[1:]:
                p = tf.add_paragraph()
                p.text = b
            for para in tf.paragraphs:
                for run in para.runs:
                    run.font.size = Pt(16)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--template", default="")
    a = ap.parse_args()
    case_path = Path(a.case)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    try:
        case = json.loads(case_path.read_text(encoding="utf-8"))
    except Exception as exc:
        (out / "result.json").write_text(json.dumps({"case_id": None, "status": "unreadable", "reason": str(exc)}, ensure_ascii=False), encoding="utf-8")
        return 2

    case_id = case.get("case_id") or case.get("id")
    paper = case.get("paper") or case.get("material") or case.get("paper_path")
    if isinstance(paper, dict):
        paper = paper.get("path")
    if paper and not Path(paper).is_absolute():
        paper = (case_path.parent / paper).as_posix()
    template = a.template or case.get("template") or ""
    if template and not Path(template).is_absolute():
        template = (case_path.parent / template).as_posix()

    text = read_text(paper) if paper else ""
    if not text:
        result = {"case_id": case_id, "status": "unreadable",
                  "reason": "paper text unavailable", "slides": [],
                  "sources": [], "uncertainty": [{"reason": "no paper text"}], "change_log": []}
        (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        return 4

    title, sections = split_sections(text)
    prs = Presentation(template) if template and Path(template).exists() else Presentation()
    layouts = list(prs.slide_layouts)
    title_layout = next((l for l in layouts if "Title" in l.name and "Slide" in l.name), layouts[0])
    body_layout = next((l for l in layouts if "Content" in l.name or "Content" in l.name or "Title and Content" in l.name), layouts[-1] if layouts else layouts[0])

    # cover
    cover = prs.slides.add_slide(title_layout)
    if cover.shapes.title is not None:
        cover.shapes.title.text = title[:120]

    slides_meta = [{"index": 1, "role": "title", "claim": title, "bullets": [],
                    "notes": "Title slide. Open with the research question one sentence.",
                    "evidence": []}]
    for sec in sections[:8]:
        slide = prs.slides.add_slide(body_layout)
        claim = "%s" % sec["heading"]
        body = bullets(sec["text"])
        fill_placeholders(slide, claim, body)
        notes = "Talk through %s: %s" % (sec["heading"], (body[0] if body else ""))
        slide.notes_slide.notes_text_frame.text = notes
        slides_meta.append({"index": len(slides_meta) + 1, "role": sec["heading"], "claim": claim,
                            "bullets": body, "notes": notes,
                            "evidence": [{"source": "paper", "locator": sec["heading"]}]})

    edits = case.get("edits") or []
    edit_log = []
    for e in edits:
        idx = int(e.get("slide", 0)) - 1
        if 0 <= idx < len(prs.slides) and e.get("claim"):
            sl = prs.slides[idx]
            if sl.shapes.title is not None:
                sl.shapes.title.text = e["claim"]
            slides_meta[idx]["claim"] = e["claim"]
            edit_log.append({"slide": e.get("slide"), "change": "claim", "to": e["claim"]})

    deck = out / "deck.pptx"
    prs.save(str(deck))
    checks = {
        "slide_count": len(prs.slides),
        "all_slides_have_title": all(s.shapes.title is not None for s in prs.slides),
        "notes_present": all((s.has_notes_slide and s.notes_slide.notes_text_frame.text.strip()) for s in prs.slides),
        "layout_names": sorted({s.slide_layout.name for s in prs.slides}),
    }
    result = {
        "case_id": case_id,
        "status": "ok",
        "deck": deck.as_posix(),
        "template": template or "default python-pptx template",
        "slides": slides_meta,
        "edits": edit_log,
        "checks": checks,
        "sources": [{"file": paper, "chars": len(text)}],
        "uncertainty": [] if text else [{"reason": "paper unreadable"}],
        "change_log": [{"action": "built", "detail": "slides=%d" % len(prs.slides), "at": "step 2"}],
    }
    (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("wrote", deck, "slides:", len(prs.slides))
    return 0


if __name__ == "__main__":
    sys.exit(main())
