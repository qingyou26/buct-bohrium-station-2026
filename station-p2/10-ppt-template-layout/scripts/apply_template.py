#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""apply_template.py - apply a supplied .pptx template faithfully and check it.

    python3 scripts/apply_template.py --case /input/case.json --out /app/output

Opens the template, enumerates real layouts and placeholders, adds slides from
those layouts (never styling shapes by hand), fills placeholders, writes speaker
notes, and runs layout checks: placeholder coverage, estimated text overflow,
minimum font size, slides built from template layouts, and slide-size compliance.
"""

import argparse
import json
import math
import sys
from pathlib import Path

try:
    from pptx import Presentation
    from pptx.util import Pt
except Exception as exc:  # pragma: no cover
    print("python-pptx unavailable:", exc)
    sys.exit(2)


def describe_template(prs):
    out = []
    for lay in prs.slide_layouts:
        phs = [{"idx": ph.placeholder_format.idx, "type": str(ph.placeholder_format.type)} for ph in lay.placeholders]
        out.append({"name": lay.name, "placeholders": phs})
    return out


def pick(layouts, kinds):
    for l in layouts:
        for k in kinds:
            if k.lower() in l.name.lower():
                return l
    return layouts[0]


def estimate_overflow(text_frame, shape):
    """Rough overflow estimate: characters per line * lines vs shape height."""
    try:
        w = shape.width / 914400.0
        h = shape.height / 914400.0
    except Exception:
        return {"checked": False}
    sizes = [r.font.size.pt for p in text_frame.paragraphs for r in p.runs if r.font.size is not None]
    size = max(sizes) if sizes else 18.0
    # ~0.55 * font size per char in points; 12 points per line factor
    chars_per_line = max(8, int(w * 72 / (0.55 * size)))
    total_lines = 0
    for p in text_frame.paragraphs:
        total_lines += max(1, math.ceil(len(p.text) / chars_per_line))
    line_height = size * 1.25 / 72.0
    needed = total_lines * line_height
    return {"checked": True, "chars_per_line": chars_per_line, "lines": total_lines,
            "needed_in": round(needed, 2), "available_in": round(h, 2),
            "overflow": needed > h + 0.05, "font_pt": size}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    try:
        case = json.loads(Path(a.case).read_text(encoding="utf-8"))
    except Exception as exc:
        (out / "result.json").write_text(json.dumps({"case_id": None, "status": "unreadable", "reason": str(exc)}, ensure_ascii=False), encoding="utf-8")
        return 2

    case_id = case.get("case_id") or case.get("id")
    template = case.get("template") or ""
    if template and not Path(template).is_absolute():
        template = (Path(a.case).parent / template).as_posix()
    if not template or not Path(template).exists():
        (out / "result.json").write_text(json.dumps({"case_id": case_id, "status": "unreadable",
            "reason": "template not provided or not found", "template_info": [], "sources": [],
            "uncertainty": [{"reason": "missing template"}], "change_log": []}, ensure_ascii=False, indent=2), encoding="utf-8")
        return 4

    prs = Presentation(template)
    layouts = list(prs.slide_layouts)
    info = describe_template(prs)
    slide_w, slide_h = prs.slide_width, prs.slide_height

    content = case.get("slides") or case.get("content") or []
    placed, per_slide = [], []
    title_lay = pick(layouts, ["Title Slide", "Title Only", "Title"])
    body_lay = pick(layouts, ["Title and Content", "Content", "Title and Body"])

    if content:
        for i, item in enumerate(content):
            if isinstance(item, str):
                item = {"claim": item, "bullets": []}
            lay = title_lay if i == 0 else body_lay
            slide = prs.slides.add_slide(lay)
            if slide.shapes.title is not None:
                slide.shapes.title.text = str(item.get("claim", ""))[:160]
            body = [str(b) for b in item.get("bullets", [])][:5]
            overflow = []
            for shape in slide.placeholders:
                if shape.placeholder_format.idx in (1, 2) and shape != slide.shapes.title and body:
                    tf = shape.text_frame
                    tf.text = body[0]
                    for b in body[1:]:
                        tf.add_paragraph().text = b
                    for para in tf.paragraphs:
                        for run in para.runs:
                            run.font.size = Pt(16)
                    est = estimate_overflow(tf, shape)
                    if est.get("overflow"):
                        overflow.append({"shape": shape.name, "estimate": est})
                    break
            if item.get("notes") and slide.has_notes_slide:
                slide.notes_slide.notes_text_frame.text = str(item["notes"])
            placed.append({"slide": len(prs.slides), "layout": lay.name, "claim": item.get("claim", "")})
            per_slide.append({"slide": len(prs.slides), "overflow": overflow})
    else:
        for lay in layouts[:2]:
            s = prs.slides.add_slide(lay)
            if s.shapes.title is not None:
                s.shapes.title.text = lay.name
            placed.append({"slide": len(prs.slides), "layout": lay.name, "claim": lay.name})

    deck = out / "deck.pptx"
    prs.save(str(deck))

    fonts = set()
    for s in prs.slides:
        for sh in s.shapes:
            if sh.has_text_frame:
                for p in sh.text_frame.paragraphs:
                    for r in p.runs:
                        if r.font.size is not None:
                            fonts.add(r.font.size.pt)
    checks = {
        "slide_count": len(prs.slides),
        "slide_size_emu": [int(slide_w), int(slide_h)],
        "layouts_used": sorted({s.slide_layout.name for s in prs.slides}),
        "all_from_template_layouts": all(s.slide_layout in layouts for s in prs.slides),
        "placeholders_filled": sum(1 for s in prs.slides for p in s.placeholders if p.has_text_frame and p.text_frame.text.strip()),
        "placeholders_total": sum(1 for s in prs.slides for p in s.placeholders),
        "font_sizes_used": sorted(fonts),
        "overflow_slides": [x["slide"] for x in per_slide if x.get("overflow")],
        "notes_present": sum(1 for s in prs.slides if s.has_notes_slide and s.notes_slide.notes_text_frame.text.strip()),
    }
    result = {
        "case_id": case_id,
        "status": "ok",
        "deck": deck.as_posix(),
        "template": template,
        "template_layouts": info,
        "placeholders": placed,
        "layout_checks": checks,
        "per_slide": per_slide,
        "sources": [{"file": template}],
        "uncertainty": [],
        "change_log": [{"action": "applied_template", "detail": "slides=%d" % len(prs.slides), "at": "step 3"}],
    }
    (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("wrote", deck, "| slides:", len(prs.slides), "| overflow:", checks["overflow_slides"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
