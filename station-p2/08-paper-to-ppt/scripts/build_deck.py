#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_deck.py - build an editable academic deck from a locked deck plan.

The plan (resources/deck-plan.schema.json) is the single source of truth:
- one slide = one claim + bullets/visual/table + evidence anchors + notes;
- every slide is created from a real slide layout of the supplied template, so
  the master, theme, fonts, footers and placeholders stay editable;
- the source line in the footer comes from the evidence locators;
- numeric evidence is not rewritten: the text goes on the slide exactly as the
  plan author wrote it, and check_evidence.py verifies it against the paper.

Usage:
    python3 scripts/build_deck.py --plan /app/work/deck_plan.json \
        --out /app/output/deck.pptx --result /app/output/result.json
    python3 scripts/build_deck.py --list-layouts /input/template.pptx

Exit codes: 0 = built, 1 = input/tool error. QC is done by check_*.py.
"""

import argparse
import copy
import datetime
import hashlib
import json
import os
import sys
from pathlib import Path

try:
    from pptx import Presentation
    from pptx.enum.shapes import PP_PLACEHOLDER, MSO_SHAPE_TYPE
    from pptx.enum.text import MSO_ANCHOR
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    from pptx.util import Emu, Inches, Pt
except Exception as exc:  # pragma: no cover - reported to the user
    print("ERROR: python-pptx is required for build_deck.py:", exc)
    sys.exit(1)

try:
    from PIL import Image
except Exception as exc:  # pragma: no cover
    print("ERROR: Pillow is required by python-pptx/build_deck.py:", exc)
    sys.exit(1)


TITLE_TYPES = {PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE}
SUBTITLE_TYPES = {PP_PLACEHOLDER.SUBTITLE}
TEXT_SLOT_TYPES = {PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT, PP_PLACEHOLDER.TABLE,
                   PP_PLACEHOLDER.VERTICAL_BODY, PP_PLACEHOLDER.VERTICAL_OBJECT}
PICTURE_TYPES = {PP_PLACEHOLDER.PICTURE}
IGNORE_TYPES = {PP_PLACEHOLDER.DATE, PP_PLACEHOLDER.FOOTER, PP_PLACEHOLDER.SLIDE_NUMBER,
                PP_PLACEHOLDER.HEADER}
SECTION_TYPES = {"section", "divider", "qa", "closing", "end", "thankyou", "backup"}
TITLE_PAGE_TYPES = {"title", "cover", "opening", "cover_page"}

TITLE_FALLBACK_NAME = "P2P_TITLE"
SUBTITLE_FALLBACK_NAME = "P2P_SUBTITLE"
BODY_FALLBACK_NAME = "P2P_BODY"
SOURCE_LINE_NAME = "P2P_SOURCE_LINE"
CAPTION_NAME = "P2P_CAPTION"
VISUAL_NAME = "P2P_VISUAL"
VISUAL_PLACEHOLDER_NAME = "P2P_VISUAL_PLACEHOLDER"
TABLE_NAME = "P2P_TABLE"


# ---------------------------------------------------------------------------
# generic helpers
# ---------------------------------------------------------------------------


def read_json(path):
    p = Path(path)
    if not p.exists():
        return None, "missing file"
    last = None
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return json.loads(p.read_text(encoding=enc)), None
        except Exception as exc:
            last = exc
    return None, "not valid JSON: %s" % last


def write_json(path, data):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def resolve_asset(raw, plan_path):
    p = Path(raw)
    if p.is_absolute():
        return p
    return (Path(plan_path).parent / p).resolve()


def norm_space(s):
    return " ".join(str(s or "").split())


# ---------------------------------------------------------------------------
# inspection helpers
# ---------------------------------------------------------------------------


def ph_type(shape):
    try:
        return shape.placeholder_format.type
    except Exception:
        return None


def is_title_shape(shape):
    return ph_type(shape) in TITLE_TYPES or getattr(shape, "name", "") == TITLE_FALLBACK_NAME


def is_content_shape(shape):
    return ph_type(shape) in TEXT_SLOT_TYPES


def shape_kind(shape):
    t = ph_type(shape)
    if t in TITLE_TYPES:
        return "title"
    if t in SUBTITLE_TYPES:
        return "subtitle"
    if t == PP_PLACEHOLDER.PICTURE:
        return "picture"
    if t in TEXT_SLOT_TYPES:
        return "content"
    if t == PP_PLACEHOLDER.FOOTER:
        return "footer"
    if t in IGNORE_TYPES:
        return "ignored"
    return "other"


def layout_profile(layout):
    types = []
    for ph in layout.placeholders:
        try:
            types.append(ph.placeholder_format.type)
        except Exception:
            continue
    visible = [t for t in types if t not in IGNORE_TYPES]
    return {
        "name": layout.name,
        "types": visible,
        "has_title": any(t in TITLE_TYPES for t in visible),
        "has_subtitle": any(t in SUBTITLE_TYPES for t in visible),
        "text_slots": sum(1 for t in visible if t in TEXT_SLOT_TYPES),
        "picture_slots": sum(1 for t in visible if t in PICTURE_TYPES),
        "slots": sum(1 for t in visible if t in TEXT_SLOT_TYPES or t in PICTURE_TYPES),
        "has_table_slot": any(t == PP_PLACEHOLDER.TABLE for t in visible),
    }


def list_layouts(prs):
    out = []
    for i, layout in enumerate(prs.slide_layouts):
        prof = layout_profile(layout)
        out.append({
            "index": i,
            "name": layout.name,
            "has_title": prof["has_title"],
            "has_subtitle": prof["has_subtitle"],
            "text_slots": prof["text_slots"],
            "picture_slots": prof["picture_slots"],
            "slots": prof["slots"],
            "placeholders": [
                {
                    "idx": ph.placeholder_format.idx,
                    "type": str(ph.placeholder_format.type),
                    "name": ph.name,
                    "x_in": round(ph.left / 914400, 2) if ph.left is not None else None,
                    "y_in": round(ph.top / 914400, 2) if ph.top is not None else None,
                    "w_in": round(ph.width / 914400, 2) if ph.width is not None else None,
                    "h_in": round(ph.height / 914400, 2) if ph.height is not None else None,
                }
                for ph in layout.placeholders
            ],
        })
    return out


def theme_fingerprint(prs):
    theme_hashes = []
    layout_names = []
    for master in prs.slide_masters:
        names = [layout.name for layout in master.slide_layouts]
        layout_names.append(names)
        try:
            theme = master.part.part_related_by(RT.THEME)
            theme_hashes.append(hashlib.sha256(theme.blob).hexdigest())
        except Exception:
            theme_hashes.append(None)
    return {
        "master_count": len(prs.slide_masters),
        "layout_count": sum(len(x) for x in layout_names),
        "layout_names": layout_names,
        "theme_hashes": theme_hashes,
        "slide_width": int(prs.slide_width),
        "slide_height": int(prs.slide_height),
    }


# ---------------------------------------------------------------------------
# plan validation / layout selection
# ---------------------------------------------------------------------------


def validate_plan(plan):
    """Return (hard_errors, warnings). Content gaps are warnings; the QC scripts
    turn them into failures later. Hard errors would make the build ambiguous."""
    errors, warnings = [], []
    if not isinstance(plan, dict):
        return ["plan is not a JSON object"], warnings
    slides = plan.get("slides")
    if not isinstance(slides, list) or not slides:
        return ["plan.slides must be a non-empty list"], warnings

    seen_ids = set()
    for i, slide in enumerate(slides):
        if not isinstance(slide, dict):
            errors.append("slides[%d] is not an object" % i)
            continue
        sid = slide.get("slide_id")
        if not sid:
            sid = "S%02d" % (i + 1)
            warnings.append("slides[%d] has no slide_id; using %s" % (i, sid))
        if sid in seen_ids:
            errors.append("duplicate slide_id: %s" % sid)
        seen_ids.add(sid)
        if not slide.get("title"):
            warnings.append("slide %s has no title" % sid)
        if not slide.get("claim"):
            warnings.append("slide %s has no page-level claim" % sid)
        if not slide.get("notes"):
            warnings.append("slide %s has no speaker notes" % sid)
        if not slide.get("evidence"):
            warnings.append("slide %s has no evidence anchors" % sid)
        if slide.get("visual") and slide.get("table"):
            errors.append("slide %s has both visual and table; use one data block per slide" % sid)
        if isinstance(slide.get("bullets"), list) and len(slide["bullets"]) > 5:
            warnings.append("slide %s has %d bullets; the default density limit is 5" %
                            (sid, len(slide["bullets"])))
        if slide.get("reuse_slide") is not None:
            try:
                n = int(slide["reuse_slide"])
                if n < 1:
                    errors.append("slide %s reuse_slide must be >= 1" % sid)
            except Exception:
                errors.append("slide %s reuse_slide must be an integer" % sid)
    return errors, warnings


def choose_layout(prs, slide):
    spec = slide.get("layout")
    layouts = list(prs.slide_layouts)
    if spec is not None:
        chosen = None
        if isinstance(spec, int):
            if 0 <= spec < len(layouts):
                chosen = layouts[spec]
        elif isinstance(spec, str):
            for layout in layouts:
                if layout.name.casefold() == spec.strip().casefold():
                    chosen = layout
                    break
            if chosen is None:
                for layout in layouts:
                    if spec.strip().casefold() in layout.name.casefold():
                        chosen = layout
                        break
        if chosen is None:
            raise ValueError(
                "layout %r not found; available layouts: %s" %
                (spec, ", ".join("%d:%s" % (i, l.name) for i, l in enumerate(layouts)))
            )
        return chosen

    stype = str(slide.get("type") or "content").lower()
    has_subtitle = bool(slide.get("subtitle"))
    bullets = slide.get("bullets") or []
    want_blocks = (1 if bullets or has_subtitle else 0) + \
                  (1 if (slide.get("visual") or slide.get("table")) else 0)

    best, best_score = None, -10 ** 9
    for layout in layouts:
        prof = layout_profile(layout)
        score = 0
        if prof["has_title"]:
            score += 100
        else:
            score -= 1000

        if stype in TITLE_PAGE_TYPES:
            score += 30 if (prof["has_subtitle"] and has_subtitle) else 0
            score += 20 if prof["slots"] == 0 else 0
            # avoid content layouts for a pure title slide
            if prof["text_slots"] > 0:
                score -= 10
        elif stype in SECTION_TYPES:
            score += 20 if (prof["text_slots"] == 1 and prof["picture_slots"] == 0) else 0
            score -= 15 if prof["has_subtitle"] else 0
            score += 10 if prof["picture_slots"] == 0 else 0
        else:
            if prof["slots"] >= want_blocks:
                score += 50
            else:
                score -= 200
            if prof["text_slots"] >= want_blocks:
                score += 10
            if prof["slots"] == want_blocks:
                score += 10
            if slide.get("table") and prof["has_table_slot"]:
                score += 30
            if prof["name"].casefold().find("content") >= 0:
                score += 2

        if score > best_score:
            best, best_score = layout, score
    return best


# ---------------------------------------------------------------------------
# slide mutation helpers
# ---------------------------------------------------------------------------


def delete_slide(prs, slide):
    slide_id = slide.slide_id
    sldIdLst = prs.slides._sldIdLst
    for sldId in list(sldIdLst):
        try:
            sid = sldId.id
        except Exception:
            sid = None
        if sid == slide_id:
            rId = sldId.rId
            prs.part.drop_rel(rId)
            sldIdLst.remove(sldId)
            return True
    return False


def reorder_slides(prs, ordered_slides):
    sldIdLst = prs.slides._sldIdLst
    # Capture the ids while every slide is still referenced. Slide.slide_id uses
    # the sldIdLst lookup internally, so it must be read before clearing the list.
    order_ids = [slide.slide_id for slide in ordered_slides]
    by_id = {}
    for sldId in list(sldIdLst):
        by_id[sldId.id] = sldId
    for sldId in list(sldIdLst):
        sldIdLst.remove(sldId)
    for sid in order_ids:
        sldIdLst.append(by_id[sid])


def remove_shape(shape):
    element = shape._element
    element.getparent().remove(element)


def clear_placeholders(slide):
    for ph in list(slide.placeholders):
        if ph.placeholder_format.type in IGNORE_TYPES:
            continue
        try:
            if ph.has_text_frame:
                ph.text_frame.clear()
        except Exception:
            pass


def set_title(slide, text, meta, spec, warnings, sid):
    title_shape = slide.shapes.title
    if title_shape is None:
        for shape in slide.shapes:
            if is_title_shape(shape):
                title_shape = shape
                break
    if title_shape is None:
        warnings.append("slide %s: selected layout has no title placeholder; added a text box" % sid)
        width = int(slide.part.package.presentation_part.presentation.slide_width) if False else None
        prs = slide.part.package.presentation_part.presentation if hasattr(slide.part.package, "presentation_part") else None
        # Fall back to the slide dimensions exposed by python-pptx through the slide's part package.
        slide_w = getattr(slide, "part", None)
        # Avoid private geometry magic: use title placeholder-like geometry from the slide size.
        try:
            sw = slide.part.package.presentation_part.presentation.slide_width
            sh = slide.part.package.presentation_part.presentation.slide_height
        except Exception:
            sw, sh = Inches(10), Inches(7.5)
        box = slide.shapes.add_textbox(Inches(0.5), Inches(0.25), sw - Inches(1.0), Inches(0.95))
        box.name = TITLE_FALLBACK_NAME
        title_shape = box
    tf = title_shape.text_frame
    tf.text = text or ""
    tf.word_wrap = True
    title_size = (spec.get("font_size") or {}).get("title")
    if title_size:
        for p in tf.paragraphs:
            for r in p.runs:
                r.font.size = Pt(float(title_size))
    return title_shape


def fill_bullets(shape, bullets, font_size=None):
    tf = shape.text_frame
    tf.word_wrap = True
    tf.clear()
    first = True
    for item in bullets:
        if isinstance(item, str):
            text, level = item, 0
        elif isinstance(item, dict):
            text, level = str(item.get("text") or ""), int(item.get("level") or 0)
        else:
            text, level = str(item), 0
        text = text.replace("\n", " ").strip()
        if not text:
            continue
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        p.text = text
        p.level = max(0, min(8, level))
        if font_size:
            for r in p.runs:
                r.font.size = Pt(float(font_size))
    if first:
        # keep exactly one empty paragraph (no typed bullet text)
        tf.paragraphs[0].text = ""


def find_placeholder(slide, kind):
    for ph in slide.placeholders:
        t = ph.placeholder_format.type
        if kind == "content" and t in TEXT_SLOT_TYPES:
            return ph
        if kind == "picture" and t == PP_PLACEHOLDER.PICTURE:
            return ph
        if kind == "subtitle" and t in SUBTITLE_TYPES:
            return ph
        if kind == "footer" and t == PP_PLACEHOLDER.FOOTER:
            return ph
    return None


def content_placeholders(slide):
    return [ph for ph in slide.placeholders if ph.placeholder_format.type in TEXT_SLOT_TYPES]


def picture_placeholders(slide):
    return [ph for ph in slide.placeholders if ph.placeholder_format.type == PP_PLACEHOLDER.PICTURE]


def box_tuple(shape):
    return int(shape.left or 0), int(shape.top or 0), int(shape.width or 0), int(shape.height or 0)


def default_content_box(slide):
    """Fallback geometry below the title for templates with no content placeholder."""
    try:
        prs = slide.part.package.presentation_part.presentation
        sw, sh = int(prs.slide_width), int(prs.slide_height)
    except Exception:
        sw, sh = Inches(10), Inches(7.5)
    title = slide.shapes.title
    top = Inches(1.35)
    if title is not None and title.top is not None and title.height is not None:
        top = int(title.top + title.height + Inches(0.1))
    left = int(Inches(0.5))
    width = sw - int(Inches(1.0))
    height = sh - top - int(Inches(0.6))
    if height < Inches(1.5):
        height = Inches(1.5)
    return left, top, width, height


def fit_image(path, box):
    left, top, width, height = box
    with Image.open(path) as im:
        iw, ih = im.size
    if iw <= 0 or ih <= 0:
        return left, top, width, height
    scale = min(width / float(iw), height / float(ih))
    w = int(iw * scale)
    h = int(ih * scale)
    return int(left + (width - w) / 2), int(top + (height - h) / 2), w, h


def add_picture_fit(slide, path, box, alt_text=None):
    left, top, width, height = fit_image(path, box)
    pic = slide.shapes.add_picture(str(path), left, top, width, height)
    pic.name = VISUAL_NAME
    if alt_text:
        try:
            pic._element.nvPicPr.cNvPr.set("descr", str(alt_text))
        except Exception:
            pass
    return pic


def add_caption(slide, text, box, font_pt=9.0, align_bottom=True):
    left, top, width, height = box
    cap_h = int(Inches(0.28))
    if align_bottom:
        cap_top = top + height - cap_h
    else:
        cap_top = top
    tb = slide.shapes.add_textbox(left, cap_top, width, cap_h)
    tb.name = CAPTION_NAME
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = Inches(0.02)
    tf.margin_right = Inches(0.02)
    tf.margin_top = Inches(0.0)
    tf.margin_bottom = Inches(0.0)
    tf.text = str(text)
    for p in tf.paragraphs:
        for r in p.runs:
            r.font.size = Pt(font_pt)
    return tb


def add_source_line(slide, text, meta, template_has_footer, spec):
    mode = spec.get("_source_line_mode") or meta.get("source_line_mode") or "footer"
    if mode == "off" or not text:
        return None
    footer_text = meta.get("footer_text")
    combined = text
    if footer_text:
        combined = "%s ｜ %s" % (footer_text, text)
    font_pt = float(meta.get("source_line_font_pt") or 9)

    if mode in ("footer", "auto"):
        footer = find_placeholder(slide, "footer")
        if footer is not None:
            tf = footer.text_frame
            tf.text = combined
            for p in tf.paragraphs:
                for r in p.runs:
                    r.font.size = Pt(font_pt)
            return footer

    # textbox fallback
    try:
        prs = slide.part.package.presentation_part.presentation
        sw, sh = int(prs.slide_width), int(prs.slide_height)
    except Exception:
        sw, sh = Inches(10), Inches(7.5)
    bottom_guard = sh - int(Inches(0.18))
    for ph in slide.placeholders:
        t = ph.placeholder_format.type
        if t in (PP_PLACEHOLDER.FOOTER, PP_PLACEHOLDER.SLIDE_NUMBER, PP_PLACEHOLDER.DATE):
            if ph.top is not None and ph.top < bottom_guard:
                bottom_guard = int(ph.top)
    h = int(Inches(0.24))
    top = max(int(Inches(0.4)), bottom_guard - h - int(Inches(0.02)))
    tb = slide.shapes.add_textbox(int(Inches(0.5)), top, sw - int(Inches(1.0)), h)
    tb.name = SOURCE_LINE_NAME
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_top = Inches(0.0)
    tf.margin_bottom = Inches(0.0)
    tf.margin_left = Inches(0.02)
    tf.margin_right = Inches(0.02)
    tf.text = combined
    if footer_text:
        tf.paragraphs[0].text = combined
    for p in tf.paragraphs:
        for r in p.runs:
            r.font.size = Pt(font_pt)
    return tb


def readable_locator(loc):
    if not isinstance(loc, dict):
        return ""
    bits = []
    if loc.get("figure"):
        bits.append(str(loc["figure"]))
    if loc.get("table"):
        bits.append(str(loc["table"]))
    if loc.get("equation"):
        bits.append(str(loc["equation"]))
    if not bits:
        if loc.get("section"):
            bits.append("§%s" % loc["section"])
        if loc.get("slide") is not None:
            bits.append("slide %s" % loc["slide"])
        if loc.get("page") is not None:
            bits.append("p.%s" % loc["page"])
        elif loc.get("section"):
            pass
        elif loc.get("paragraph") is not None:
            bits.append("¶%s" % loc["paragraph"])
        elif loc.get("block"):
            bits.append("block %s" % loc["block"])
    else:
        try:
            if loc.get("page") is not None:
                bits.append("p.%s" % loc["page"])
        except Exception:
            pass
    return "，".join(bits)


def readable_evidence(evidence):
    refs = []
    for a in evidence or []:
        if not isinstance(a, dict):
            continue
        ref = readable_locator(a.get("locator") or {})
        if a.get("attribution") == "cited" and ref:
            ref = "引自 " + ref
        if ref and ref not in refs:
            refs.append(ref)
    return refs


def auto_source_line(slide, meta):
    anchors = slide.get("evidence") or []
    refs = []
    for a in anchors:
        if not isinstance(a, dict):
            continue
        ref = readable_locator(a.get("locator") or {})
        if not ref:
            continue
        if str(a.get("attribution") or "").lower() == "cited":
            ref = "引自 " + ref
        if ref not in refs:
            refs.append(ref)
    if not refs:
        return ""
    shown = refs[:2]
    if len(refs) > 2:
        shown.append("等")
    lang = str(meta.get("language") or "zh").lower()
    if lang.startswith("en"):
        return "Source: " + "; ".join(shown)
    return "来源：" + "；".join(shown)


# ---------------------------------------------------------------------------
# table helpers
# ---------------------------------------------------------------------------


def add_table_block(slide, table_spec, box, warnings, sid, meta):
    left, top, width, height = box
    headers = table_spec.get("headers") or []
    rows = table_spec.get("rows") or []
    header_row = [str(x) for x in headers] if headers else []
    body_rows = [[str(c) for c in row] if isinstance(row, list) else [str(row)] for row in rows]
    all_rows = ([header_row] if header_row else []) + body_rows
    n_rows = len(all_rows)
    n_cols = max([len(r) for r in all_rows] or [0])
    if n_rows == 0 or n_cols == 0:
        warnings.append("slide %s: table has no rows/cells; skipped" % sid)
        return None
    if n_rows > 8 or n_cols > 6 or n_rows * n_cols > 36:
        warnings.append(
            "slide %s: table is %d x %d; split it or move the full table to backup" %
            (sid, n_rows, n_cols)
        )
    font_size = table_spec.get("font_size")
    if font_size is None:
        font_size = 12 if n_rows <= 6 else (10 if n_rows <= 9 else 9)
    caption = table_spec.get("caption")
    if caption:
        cap_h = int(Inches(0.28))
        add_caption(slide, caption, (left, top, width, height), font_pt=9, align_bottom=False)
        top = top + cap_h
        height = max(int(Inches(0.3)), height - cap_h)
    shape = slide.shapes.add_table(n_rows, n_cols, left, top, width, height)
    shape.name = TABLE_NAME
    table = shape.table
    try:
        table.first_row = bool(header_row)
        table.horz_banding = True
    except Exception:
        pass
    for r, row in enumerate(all_rows):
        for c in range(n_cols):
            value = row[c] if c < len(row) else ""
            cell = table.cell(r, c)
            cell.text = value
            try:
                cell.margin_left = Inches(0.05)
                cell.margin_right = Inches(0.05)
                cell.margin_top = Inches(0.03)
                cell.margin_bottom = Inches(0.03)
                cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            except Exception:
                pass
            is_header = bool(header_row) and r == 0
            for p in cell.text_frame.paragraphs:
                for run in p.runs:
                    run.font.size = Pt(float(font_size))
                    if is_header:
                        run.font.bold = True
    # column widths: explicit fractions, else proportional to the longest cell
    widths = table_spec.get("col_widths")
    if isinstance(widths, list) and len(widths) == n_cols and all(isinstance(x, (int, float)) for x in widths):
        total = float(sum(widths))
        if total > 0:
            for c, frac in enumerate(widths):
                table.columns[c].width = int(width * (float(frac) / total))
    else:
        weights = []
        for c in range(n_cols):
            longest = 0
            for row in all_rows:
                if c < len(row):
                    longest = max(longest, len(str(row[c])))
            weights.append(max(3, longest))
        total = float(sum(weights))
        for c, w in enumerate(weights):
            table.columns[c].width = max(int(Inches(0.5)), int(width * (w / total)))
    # Keep the table on the slide; PowerPoint can grow rows, so flag big tables above.
    return shape


# ---------------------------------------------------------------------------
# build one slide
# ---------------------------------------------------------------------------


def fill_slide(prs, slide, spec, idx, plan, plan_path, base_slides, warnings, template_has_footer,
               is_reuse=False):
    meta = plan.get("meta") or {}
    sid = str(spec.get("slide_id") or ("S%02d" % idx))
    stype = str(spec.get("type") or "content").lower()

    # Clear old placeholder text before inserting new content.
    clear_placeholders(slide)

    if meta.get("template", {}).get("clear_non_placeholder_on_reuse") and is_reuse:
        for shape in list(slide.shapes):
            if ph_type(shape) is None:
                remove_shape(shape)

    # Title
    set_title(slide, spec.get("title") or "", meta, spec, warnings, sid)
    title_shape = slide.shapes.title
    if title_shape is None:
        for shape in slide.shapes:
            if is_title_shape(shape):
                title_shape = shape
                break
    title_box = box_tuple(title_shape) if title_shape is not None else (0, 0, 0, 0)

    # Subtitle
    subtitle = spec.get("subtitle")
    subtitle_done = False
    if subtitle:
        sub_ph = find_placeholder(slide, "subtitle")
        if sub_ph is not None:
            tf = sub_ph.text_frame
            tf.word_wrap = True
            tf.text = str(subtitle)
            subtitle_done = True
            # Render-level style comes from the template; optional size override
            fs = (spec.get("font_size") or {}).get("subtitle")
            if fs:
                for p in tf.paragraphs:
                    for r in p.runs:
                        r.font.size = Pt(float(fs))
        else:
            # A section style layout may use a body placeholder as its subtitle.
            bodies = content_placeholders(slide)
            if stype in SECTION_TYPES and bodies and not spec.get("bullets") and \
                    not spec.get("visual") and not spec.get("table"):
                fill_bullets(bodies[0], [str(subtitle)], (spec.get("font_size") or {}).get("body"))
                subtitle_done = True
            else:
                # Preserve the text with a clearly labelled fallback box.
                try:
                    prs_obj = slide.part.package.presentation_part.presentation
                    sw = int(prs_obj.slide_width)
                except Exception:
                    sw = Inches(10)
                top = title_box[1] + title_box[3] + int(Inches(0.05))
                tb = slide.shapes.add_textbox(int(Inches(0.5)), top, sw - int(Inches(1.0)), int(Inches(0.75)))
                tb.name = SUBTITLE_FALLBACK_NAME
                tb.text_frame.word_wrap = True
                tb.text_frame.text = str(subtitle)
                warnings.append("slide %s: selected layout has no subtitle placeholder; added a fallback text box" % sid)
                subtitle_done = True

    # Bullets
    bullets = spec.get("bullets") or []
    bodies = content_placeholders(slide)
    bullet_shape = None
    if bullets:
        if bodies:
            bullet_shape = bodies[0]
            fill_bullets(bullet_shape, bullets, (spec.get("font_size") or {}).get("body"))
        else:
            # Add a fallback body text box in the content area.
            try:
                prs_obj = slide.part.package.presentation_part.presentation
                sw, sh = int(prs_obj.slide_width), int(prs_obj.slide_height)
            except Exception:
                sw, sh = Inches(10), Inches(7.5)
            box = default_content_box(slide)
            tb = slide.shapes.add_textbox(*box)
            tb.name = BODY_FALLBACK_NAME
            tb.text_frame.word_wrap = True
            fill_bullets(tb, bullets, (spec.get("font_size") or {}).get("body"))
            bullet_shape = tb
            warnings.append("slide %s: selected layout has no content placeholder; added a fallback body text box" % sid)

    # Data block: visual or table (at most one, validated before build)
    data_block = spec.get("visual") or spec.get("table")
    data_kind = "visual" if spec.get("visual") else ("table" if spec.get("table") else None)
    visual_status = "none"
    target = None
    if data_block:
        # Picture placeholders are ideal for images; table placeholders for tables.
        if data_kind == "visual":
            pics = picture_placeholders(slide)
            if pics:
                target = pics[0]
            else:
                others = [ph for ph in content_placeholders(slide) if ph is not bullet_shape]
                if bullet_shape is not None and len(bodies) > 1:
                    target = others[0] if others else None
                elif bullet_shape is None and bodies:
                    target = bodies[0]
        else:
            tables = [ph for ph in slide.placeholders
                      if ph.placeholder_format.type == PP_PLACEHOLDER.TABLE]
            if tables:
                target = tables[0]
            else:
                others = [ph for ph in content_placeholders(slide) if ph is not bullet_shape]
                if bullet_shape is not None and len(bodies) > 1:
                    target = others[0] if others else None
                elif bullet_shape is None and bodies:
                    target = bodies[0]

        split_needed = False
        if target is None and data_kind in ("visual", "table") and bullet_shape is not None:
            split_needed = True  # one body placeholder: shrink it and float the data block

        if target is not None:
            tbox = box_tuple(target)
            remove_shape(target)
        elif split_needed:
            full = box_tuple(bullet_shape)
            gap = int(Inches(0.18))
            left_w = int((full[2] - gap) / 2)
            bullet_shape.width = left_w
            tbox = (full[0] + left_w + gap, full[1], full[2] - left_w - gap, full[3])
            warnings.append("slide %s: only one content placeholder; narrowed it and split the data block to the right" % sid)
        else:
            tbox = default_content_box(slide)

        # Caption reservation for visuals.
        if data_kind == "visual":
            v = spec.get("visual") or {}
            path = None
            raw_path = v.get("path")
            if raw_path:
                path = resolve_asset(raw_path, plan_path)
            caption = v.get("caption")
            work_box = tbox
            if caption:
                cap_h = int(Inches(0.30))
                work_box = (tbox[0], tbox[1], tbox[2], max(int(Inches(0.5)), tbox[3] - cap_h))
            if path and Path(path).exists():
                try:
                    add_picture_fit(slide, path, work_box, v.get("alt_text") or v.get("caption"))
                    if caption:
                        add_caption(slide, caption, tbox, font_pt=9, align_bottom=True)
                    visual_status = "inserted"
                except Exception as exc:
                    warnings.append("slide %s: visual insert failed (%s); placeholder text retained" % (sid, exc))
                    visual_status = "missing"
            else:
                visual_status = "missing"
                detail = "【图未取到】%s；%s" % (
                    caption or (raw_path or "未指定图片路径"),
                    readable_locator((spec.get("evidence") or [{}])[0].get("locator") or {}),
                )
                warnings.append(
                    "slide %s: visual file not found %r; a placeholder text box was placed instead" %
                    (sid, str(path) if path else raw_path)
                )
                tb = slide.shapes.add_textbox(*tbox)
                tb.name = VISUAL_PLACEHOLDER_NAME
                tb.text_frame.word_wrap = True
                tb.text_frame.text = detail
                try:
                    tb.text_frame.paragraphs[0].runs[0].font.size = Pt(12)
                except Exception:
                    pass
        else:
            t = spec.get("table") or {}
            try:
                add_table_block(slide, t, tbox, warnings, sid, meta)
                visual_status = "table_inserted"
            except Exception as exc:
                warnings.append("slide %s: table insert failed: %s" % (sid, exc))

        # If a fallback box was created for a missing visual, the slide may have no
        # content placeholder left. Nothing else to fill.

    # Use the subtitle placeholder as a body if the plan asked for it via
    # "subtitle" on a section slide with no body; already handled above.

    # Source line / evidence footer
    explicit_source_line = spec.get("source_line") if "source_line" in spec else None
    source_line = explicit_source_line if explicit_source_line is not None else auto_source_line(spec, meta)
    if not meta.get("show_source_line", True):
        source_line = ""
    add_source_line(slide, source_line, meta, template_has_footer, spec)

    # Notes
    notes = spec.get("notes")
    if notes:
        try:
            slide.notes_slide.notes_text_frame.text = str(notes)
        except Exception as exc:
            warnings.append("slide %s: could not write speaker notes: %s" % (sid, exc))

    # Record what happened
    used_layout = slide.slide_layout
    return {
        "layout_name": used_layout.name,
        "layout_index": list(prs.slide_layouts).index(used_layout) if used_layout in list(prs.slide_layouts) else None,
        "bullet_count": len([b for b in bullets if (b if isinstance(b, str) else b.get("text"))]),
        "data_kind": data_kind,
        "visual_status": visual_status,
        "source_line": source_line,
        "subtitle_rendered": bool(subtitle_done),
        "has_title_placeholder": slide.shapes.title is not None,
    }


# ---------------------------------------------------------------------------
# result assembly
# ---------------------------------------------------------------------------


def speaker_notes_markdown(result):
    lines = ["# Speaker notes", ""]
    lines.append("Generated from the deck plan; the same text is stored in each slide's notes.")
    lines.append("")
    for s in result.get("slides") or []:
        sid = s.get("slide_id")
        title = s.get("title") or ""
        lines.append("## %s · %s" % (sid, title))
        if s.get("claim"):
            lines.append("")
            lines.append("**Claim:** %s" % s["claim"])
        refs = readable_evidence(s.get("evidence"))
        if refs:
            lines.append("")
            lines.append("**Evidence:** " + "；".join(refs))
        lines.append("")
        notes = s.get("notes") or s.get("speaker_notes") or ""
        lines.append(notes if notes else "_(no notes)_")
        lines.append("")
    return "\n".join(lines).strip() + "\n"


def result_slide(spec, index, build_info):
    out = copy.deepcopy(spec)
    out["slide_index"] = index
    out["slide_id"] = str(spec.get("slide_id") or ("S%02d" % index))
    out["build"] = build_info
    return out


def update_result(result_path, plan, plan_path, deck_path, template_info, build_warnings,
                  notes_md_path, deck_meta, case_id, layout_names):
    existing = {}
    if Path(result_path).exists():
        loaded, _ = read_json(result_path)
        if isinstance(loaded, dict):
            existing = loaded

    slides = []
    evidence_map = []
    speaker_notes = []
    for i, (spec, build) in enumerate(zip(plan.get("slides") or [], deck_meta.get("slide_builds") or []), start=1):
        rec = result_slide(spec, i, build)
        slides.append(rec)
        anchors = copy.deepcopy(spec.get("evidence") or [])
        evidence_map.append({
            "slide_id": rec["slide_id"],
            "slide_index": i,
            "claim": spec.get("claim"),
            "title": spec.get("title"),
            "locators": anchors,
        })
        speaker_notes.append({
            "slide_id": rec["slide_id"],
            "slide_index": i,
            "title": spec.get("title"),
            "notes": spec.get("notes") or "",
            "evidence_refs": readable_evidence(anchors),
        })

    result = dict(existing)
    result["case_id"] = (plan.get("case_id") or existing.get("case_id") or case_id)
    result["task"] = existing.get("task") or "paper_to_academic_ppt"
    result["status"] = "partial"
    result["reason"] = "deck built; evidence/layout/render checks still pending"
    if plan.get("storyline") is not None:
        result["storyline"] = copy.deepcopy(plan.get("storyline"))
    if plan.get("sources") is not None:
        result["sources"] = copy.deepcopy(plan.get("sources"))
    result["constraints"] = copy.deepcopy(plan.get("meta") or {})
    result["slides"] = slides
    result["evidence_map"] = evidence_map
    result["speaker_notes"] = speaker_notes
    result["speaker_notes_path"] = str(notes_md_path) if notes_md_path else None
    result["plan_path"] = str(plan_path)
    result["deck"] = {
        "path": str(deck_path),
        "format": "pptx",
        "editable": True,
        "slide_count": len(slides),
        "sha256": sha256_file(deck_path),
        "slide_size_in": deck_meta.get("slide_size_in"),
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
    }
    result["template"] = template_info
    result["previews"] = []
    result["render_check"] = {"status": "not_run"}
    result["qc"] = {"contract": None, "evidence": None, "layout": None}
    result["build_info"] = {
        "skill": "paper-to-academic-ppt",
        "skill_version": "1.0.0",
        "generator": "scripts/build_deck.py",
        "python_pptx": getattr(__import__("pptx"), "__version__", None),
        "layout_names": layout_names,
    }
    # Remove skeleton-only notes now that real work has started; keep honest gaps.
    uncertainty = existing.get("uncertainty")
    if not isinstance(uncertainty, list):
        uncertainty = []
    uncertainty = [u for u in uncertainty
                   if not (isinstance(u, dict) and "skeleton only" in str(u.get("reason", "")))]
    for w in build_warnings:
        uncertainty.append({"stage": "build_deck", "reason": w, "needs": "inspect the deck and plan"})
    result["uncertainty"] = uncertainty

    change_log = existing.get("change_log")
    if not isinstance(change_log, list):
        change_log = []
    change_log = [c for c in change_log
                  if not (isinstance(c, dict) and c.get("action") == "build_deck" and
                          c.get("detail") == "skeleton only")]
    change_log.append({
        "at": "build_deck",
        "action": "build_deck",
        "detail": "built %d editable slides from plan; template %s" %
                  (len(slides), template_info.get("mode") if template_info else "none"),
    })
    result["change_log"] = change_log

    write_json(result_path, result)
    return result


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------


def main():
    ap = argparse.ArgumentParser(description="Build an editable academic PPT from a deck plan.")
    ap.add_argument("--plan", help="deck_plan.json")
    ap.add_argument("--out", default="/app/output/deck.pptx", help="output .pptx path")
    ap.add_argument("--result", default=None, help="result.json to create/update")
    ap.add_argument("--case", default=os.environ.get("CASE_PATH", "/input/case.json"))
    ap.add_argument("--template", default=None, help="override meta.template.path")
    ap.add_argument("--notes-md", default=None, help="speaker notes markdown path")
    ap.add_argument("--no-notes-md", action="store_true")
    ap.add_argument("--no-source-line", action="store_true", help="disable visible source line")
    ap.add_argument("--list-layouts", default=None, metavar="PPTX",
                    help="print the layouts and placeholders of a template, then exit")
    args = ap.parse_args()

    if args.list_layouts:
        path = Path(args.list_layouts)
        if not path.exists():
            print("ERROR: template not found:", path)
            return 1
        try:
            prs = Presentation(str(path))
        except Exception as exc:
            print("ERROR: cannot open template: %s" % exc)
            return 1
        info = {
            "template": str(path.resolve()),
            "slide_width_in": round(prs.slide_width / 914400, 3),
            "slide_height_in": round(prs.slide_height / 914400, 3),
            "existing_slide_count": len(prs.slides),
            "theme_fonts": theme_fingerprint(prs).get("theme_hashes"),
            "layouts": list_layouts(prs),
        }
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0

    if not args.plan:
        ap.error("--plan is required (or use --list-layouts PPTX)")

    plan, perr = read_json(args.plan)
    if plan is None:
        print("ERROR: cannot read plan:", args.plan, "-", perr)
        return 1
    if not isinstance(plan, dict):
        print("ERROR: plan must be a JSON object")
        return 1

    plan_path = Path(args.plan).resolve()
    errors, warnings = validate_plan(plan)
    if errors:
        print("PLAN ERRORS:")
        for e in errors:
            print("  -", e)
        return 1

    meta = plan.get("meta") or {}
    template_meta = meta.get("template") or {}
    template_path = args.template or template_meta.get("path")
    if template_path:
        template_path = resolve_asset(template_path, plan_path)
    mode = str(template_meta.get("mode") or ("template" if template_path else "none")).lower()
    if mode in ("template", "starting_deck") and not template_path:
        print("ERROR: template mode %s requires meta.template.path or --template" % mode)
        return 1
    if template_path and not Path(template_path).exists():
        print("ERROR: template not found:", template_path)
        return 1
    if not template_path:
        mode = "none"

    # Open the base presentation.
    try:
        prs = Presentation(str(template_path)) if template_path else Presentation()
    except Exception as exc:
        print("ERROR: cannot open template/base deck: %s" % exc)
        return 1

    base_fp = theme_fingerprint(prs) if template_path else None
    base_sha = sha256_file(template_path) if template_path else None
    base_slides = list(prs.slides)
    template_has_footer = any(
        ph.placeholder_format.type == PP_PLACEHOLDER.FOOTER
        for layout in prs.slide_layouts for ph in layout.placeholders
    )
    layout_before = {r["index"]: r["name"] for r in list_layouts(prs)}

    remove_existing = bool(template_meta.get("remove_existing_slides", mode == "template"))
    remove_unused = bool(template_meta.get("remove_unused_base_slides", remove_existing))
    reuse_requested = any(s.get("reuse_slide") is not None for s in plan.get("slides") or [])

    # Validate reuse indices against the base before touching anything.
    if reuse_requested:
        if not template_path:
            print("ERROR: reuse_slide requires a starting deck/template")
            return 1
        used_reuse = set()
        for s in plan.get("slides") or []:
            n = s.get("reuse_slide")
            if n is None:
                continue
            try:
                n = int(n)
            except Exception:
                print("ERROR: reuse_slide must be an integer:", s.get("slide_id"))
                return 1
            if n < 1 or n > len(base_slides):
                print("ERROR: slide %s reuse_slide=%s outside base deck (1..%d)" %
                      (s.get("slide_id"), n, len(base_slides)))
                return 1
            if n in used_reuse:
                print("ERROR: multiple plan slides reuse base slide %d" % n)
                return 1
            used_reuse.add(n)

    # Delete every base slide when we are building a fresh deck from layouts.
    if remove_existing and not reuse_requested:
        for slide in list(base_slides):
            delete_slide(prs, slide)

    slide_builds = []
    ordered_slides = []
    for idx, spec in enumerate(plan.get("slides") or [], start=1):
        sid = str(spec.get("slide_id") or ("S%02d" % idx))
        if spec.get("reuse_slide") is not None:
            slide = base_slides[int(spec["reuse_slide"]) - 1]
            is_reuse = True
        else:
            try:
                layout = choose_layout(prs, spec)
            except Exception as exc:
                print("ERROR: slide %s: %s" % (sid, exc))
                return 1
            slide = prs.slides.add_slide(layout)
            is_reuse = False
        # per-slide source line mode override
        spec = copy.deepcopy(spec)
        spec["_source_line_mode"] = "off" if args.no_source_line else spec.get("_source_line_mode")
        build = fill_slide(prs, slide, spec, idx, plan, plan_path, base_slides, warnings,
                           template_has_footer, is_reuse=is_reuse)
        slide_builds.append(build)
        ordered_slides.append(slide)

    # Remove base slides that the plan did not reuse.
    used_base_ids = {base_slides[int(s["reuse_slide"]) - 1].slide_id
                     for s in plan.get("slides") or [] if s.get("reuse_slide") is not None}
    slides_to_delete = []
    if remove_existing or remove_unused:
        for slide in base_slides:
            if slide.slide_id not in used_base_ids:
                slides_to_delete.append(slide)
    for slide in slides_to_delete:
        delete_slide(prs, slide)

    # When the final slide set is exactly the plan slides, enforce the plan order.
    remaining_base = [s for s in base_slides if s.slide_id not in {x.slide_id for x in slides_to_delete}]
    if not remaining_base:
        try:
            reorder_slides(prs, ordered_slides)
        except Exception as exc:
            warnings.append("could not reorder slides to plan order: %s" % exc)

    if args.no_source_line:
        # Source lines may already have been written in fill_slide; this is only a
        # guard for plans that use the per-slide key. --no-source-line is handled
        # through _source_line_mode before filling.
        pass

    # Verify template preservation before saving.
    template_info = None
    if template_path:
        after_fp = theme_fingerprint(prs)
        preserved = {
            "theme": base_fp["theme_hashes"] == after_fp["theme_hashes"],
            "layouts": base_fp["layout_names"] == after_fp["layout_names"],
            "masters": base_fp["master_count"] == after_fp["master_count"],
            "slide_size": (base_fp["slide_width"], base_fp["slide_height"]) ==
                          (after_fp["slide_width"], after_fp["slide_height"]),
        }
        template_info = {
            "path": str(Path(template_path).resolve()),
            "mode": mode,
            "sha256": base_sha,
            "existing_slides_before": len(base_slides),
            "master_count": after_fp["master_count"],
            "layout_count": after_fp["layout_count"],
            "theme_hashes": after_fp["theme_hashes"],
            "preserved": preserved,
        }
        if not all(preserved.values()):
            warnings.append("template preservation check failed: %s" % preserved)

    # Presentation properties / save
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    title = meta.get("title") or plan.get("case_id")
    if title:
        try:
            prs.core_properties.title = str(title)
        except Exception:
            pass
    try:
        prs.save(str(out_path))
    except Exception as exc:
        print("ERROR: could not save deck:", exc)
        return 1

    slide_size_in = {
        "width_in": round(prs.slide_width / 914400, 3),
        "height_in": round(prs.slide_height / 914400, 3),
    }

    # Build the slide records and update result.json if requested.
    notes_md_path = None
    if args.result:
        if not args.no_notes_md:
            notes_md_path = Path(args.notes_md) if args.notes_md else Path(args.result).resolve().parent / "speaker_notes.md"
            notes_md_path.parent.mkdir(parents=True, exist_ok=True)
        case_id = None
        if Path(args.case).exists():
            case_doc, _ = read_json(args.case)
            if isinstance(case_doc, dict):
                case_id = case_doc.get("case_id") or case_doc.get("caseId") or case_doc.get("id")
        case_id = plan.get("case_id") or case_id

        # Build slide records now; the result writer also needs the notes markdown.
        slides = []
        evidence_map = []
        speaker_notes = []
        for i, (spec, build) in enumerate(zip(plan.get("slides") or [], slide_builds), start=1):
            rec = result_slide(spec, i, build)
            slides.append(rec)
            evidence_map.append({
                "slide_id": rec["slide_id"], "slide_index": i,
                "claim": spec.get("claim"), "title": spec.get("title"),
                "locators": copy.deepcopy(spec.get("evidence") or []),
            })
            speaker_notes.append({
                "slide_id": rec["slide_id"], "slide_index": i,
                "title": spec.get("title"),
                "notes": spec.get("notes") or "",
                "evidence_refs": readable_evidence(spec.get("evidence") or []),
            })

        existing = {}
        if Path(args.result).exists():
            loaded, _ = read_json(args.result)
            if isinstance(loaded, dict):
                existing = loaded
        result = dict(existing)
        result["case_id"] = (plan.get("case_id") or existing.get("case_id") or case_id)
        result["task"] = existing.get("task") or "paper_to_academic_ppt"
        result["status"] = "partial"
        result["reason"] = "deck built; evidence/layout/render checks still pending"
        if plan.get("storyline") is not None:
            result["storyline"] = copy.deepcopy(plan.get("storyline"))
        if plan.get("sources") is not None:
            result["sources"] = copy.deepcopy(plan.get("sources"))
        result["constraints"] = copy.deepcopy(meta)
        result["slides"] = slides
        result["evidence_map"] = evidence_map
        result["speaker_notes"] = speaker_notes
        result["speaker_notes_path"] = str(notes_md_path) if notes_md_path else None
        result["plan_path"] = str(plan_path)
        result["deck"] = {
            "path": str(out_path.resolve()),
            "format": "pptx",
            "editable": True,
            "slide_count": len(slides),
            "sha256": sha256_file(out_path),
            "slide_size_in": slide_size_in,
            "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        }
        result["template"] = template_info
        result["previews"] = []
        result["render_check"] = {"status": "not_run"}
        result["qc"] = {"contract": None, "evidence": None, "layout": None}
        result["build_info"] = {
            "skill": "paper-to-academic-ppt",
            "skill_version": "1.0.0",
            "generator": "scripts/build_deck.py",
            "python_pptx": getattr(__import__("pptx"), "__version__", None),
            "layout_names": layout_before,
        }
        uncertainty = existing.get("uncertainty")
        if not isinstance(uncertainty, list):
            uncertainty = []
        uncertainty = [u for u in uncertainty
                       if not (isinstance(u, dict) and "skeleton only" in str(u.get("reason", "")))]
        for w in warnings:
            uncertainty.append({"stage": "build_deck", "reason": w, "needs": "inspect the deck and plan"})
        result["uncertainty"] = uncertainty
        change_log = existing.get("change_log")
        if not isinstance(change_log, list):
            change_log = []
        change_log.append({
            "at": "build_deck",
            "action": "build_deck",
            "detail": "built %d editable slides from plan; template %s" %
                      (len(slides), (template_info or {}).get("mode", "none")),
        })
        result["change_log"] = change_log

        if notes_md_path:
            notes_md_path.write_text(speaker_notes_markdown(result), encoding="utf-8")
        write_json(args.result, result)

    # Console report
    print("built:", out_path, "slides:", len(slide_builds))
    if template_path:
        print("template:", mode, template_path)
        print("template preserved:", template_info.get("preserved"))
    else:
        print("template: none (python-pptx default 4:3 theme)")
    if warnings:
        print("warnings (%d):" % len(warnings))
        for w in warnings:
            print("  -", w)
    print("next: check_evidence.py, check_layout.py, render_deck.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
