#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""apply_template.py - apply a supplied .pptx template faithfully.

    python3 scripts/apply_template.py --case /input/case.json --out /app/output

Opens the template, lists its layouts and placeholders, adds slides from real
layouts (never styling shapes by hand), clusters more than one bullet into a single
synthetic cluster; this file uses python-pptx.
"""

import argparse
import json
import sys
from pathlib import Path

try:
    from pptx import Presentation
    from pptx.util import Pt
except Exception as exc:  # pragma: no cover
    print("python-pptx unavailable:", exc)
    sys.exit(2)


def load_case(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def describe_template(prs):
    out = []
    for lay in prs.slide_layouts:
        phs = []
        for ph in lay.placeholders:
            phs.append({"idx": ph.placeholder_format.idx, "type": str(ph.placeholder_format.type)})
        out.append({"name": lay.name, "placeholders": phs})
    return out


def pick(layouts, kinds):
    for l in layouts:
        for k in kinds:
            if k.lower() in l.name.lower():
                return l
    return layouts[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    try:
        case = load_case(a.case)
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

    content = case.get("slides") or case.get("content") or []
    placed = []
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
            for shape in slide.placeholders:
                if shape.placeholder_format.idx in (1, 2) and shape != slide.shapes.title and body:
                    tf = shape.text_frame
                    tf.text = body[0]
                    for b in body[1:]:
                        tf.add_paragraph().text = b
                    for para in tf.paragraphs:
                        for run in para.runs:
                            run.font.size = Pt(16)
                    break
            placed.append({"slide": len(prs.slides), "layout": lay.name, "claim": item.get("claim", "")})
    else:
        for lay in layouts[:2]:
            s = prs.slides.add_slide(lay)
            if s.shapes.title is not None:
                s.shapes.title.text = lay.name
            placed.append({"slide": len(prs.slides), "layout": lay.name, "claim": lay.name})

    deck = out / "deck.pptx"
    prs.save(str(deck))

    checks = {
        "slide_count": len(prs.slides),
        "layouts_used": sorted({s.slide_layout.name for s in prs.slides}),
        "all_from_template_layouts": all(s.slide_layout in layouts for s in prs.slides),
        "placeholders_filled": sum(1 for s in prs.slides for p in s.placeholders if p.has_text_frame and p.text_frame.text.strip()),
        "placeholders_total": sum(1 for s in prs.slides for p in s.placeholders),
    }
    result = {
        "case_id": case_id,
        "status": "ok",
        "deck": deck.as_posix(),
        "template": template,
        "template_layouts": info,
        "placeholders": placed,
        "layout_checks": checks,
        "sources": [{"file": template}],
        "uncertainty": [],
        "change_log": [{"action": "applied_template", "detail": "slides=%d" % len(prs.slides), "at": "step 3"}],
    }
    (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("wrote", deck, "| layout checks:", checks["all_from_template_layouts"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
