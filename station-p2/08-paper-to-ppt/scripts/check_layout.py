#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_layout.py - pure-standard-library inspect of the actual .pptx package.

Checks:
- slide count vs plan constraints; every slide has a title and speaker notes;
- notes are substantial and are not a copy of the slide text;
- bullet count and body density heuristics;
- estimated text overflow (resolving placeholder geometry and type styles from
  the slide layout/master, with inherited font sizes);
- minimum title/body font sizes; shapes staying on the slide;
- plan-to-deck consistency: order, titles, bullets, notes, table cells, visual;
- template fidelity when --template is given: masters, layouts, themes, size;
- editability: real text shapes survive; full-slide flattened pictures warn.

    python3 scripts/check_layout.py --pptx /app/output/deck.pptx \
        --plan /app/work/deck_plan.json --template /input/template.pptx \
        --result /app/output/result.json \
        --json-out /app/work/layout_report.json

Exit codes: 0 = pass, 1 = input/tool error, 2 = QC failures.
If --result is supplied, the summary is written into qc.layout.
"""

import argparse
import hashlib
import json
import math
import posixpath
import re
import sys
import unicodedata
import zipfile
from pathlib import Path
import xml.etree.ElementTree as ET

P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"

TITLE_PH = {"title", "ctrTitle"}
SUBTITLE_PH = {"subTitle"}
BODY_PH = {"body", "obj", "tbl", "chart", "media", "pic"}
IGNORE_PH = {"dt", "ftr", "sldNum", "hdr"}

P2P_EXEMPT_FROM_BULLETS = {
    "P2P_TITLE", "P2P_SUBTITLE", "P2P_SOURCE_LINE", "P2P_CAPTION",
    "P2P_VISUAL_PLACEHOLDER",
}
P2P_TEXT_SHAPES = {"P2P_BODY", "P2P_TITLE", "P2P_SUBTITLE", "P2P_SOURCE_LINE",
                   "P2P_CAPTION", "P2P_VISUAL_PLACEHOLDER"}
P2P_PICTURE = "P2P_VISUAL"


def qn(ns, tag):
    return "{%s}%s" % (ns, tag)


def local(tag):
    return str(tag).split("}")[-1]


def p(tag):
    return qn(P_NS, tag)


def a(tag):
    return qn(A_NS, tag)


def compact(text):
    s = unicodedata.normalize("NFKC", str(text or "")).lower()
    return re.sub(r"[\s\W_]+", "", s, flags=re.UNICODE)


def norm_space(text):
    return " ".join(str(text or "").split())


def read_json(path):
    pth = Path(path)
    if not pth.exists():
        return None, "missing file"
    last = None
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return json.loads(pth.read_text(encoding=enc)), None
        except Exception as exc:
            last = exc
    return None, "not valid JSON: %s" % last


def resolve_target(part, target):
    if target is None:
        return None
    if target.startswith("/"):
        return target.lstrip("/")
    return posixpath.normpath(posixpath.join(posixpath.dirname(part), target)).lstrip("/")


def read_rels(zf, part):
    rels_path = posixpath.join(posixpath.dirname(part), "_rels", posixpath.basename(part) + ".rels")
    if rels_path not in zf.namelist():
        return {}
    try:
        root = ET.fromstring(zf.read(rels_path))
    except Exception:
        return {}
    out = {}
    for rel in root:
        if local(rel.tag) != "Relationship":
            continue
        rid = rel.get("Id")
        typ = rel.get("Type") or ""
        target = rel.get("Target")
        mode = rel.get("TargetMode") or ""
        out[rid] = {
            "id": rid,
            "type": typ.rsplit("/", 1)[-1],
            "type_uri": typ,
            "target": None if mode == "External" else resolve_target(part, target),
            "external": mode == "External",
        }
    return out


# ---------------------------------------------------------------------------
# geometry / style extraction
# ---------------------------------------------------------------------------


def xfrm_geometry(xfrm):
    if xfrm is None:
        return None
    off = xfrm.find(a("off"))
    ext = xfrm.find(a("ext"))
    if off is None or ext is None:
        return None
    try:
        return (int(off.get("x")), int(off.get("y")), int(ext.get("cx")), int(ext.get("cy")))
    except Exception:
        return None


def shape_geometry_from_sp(el):
    spPr = el.find(p("spPr"))
    if spPr is None:
        return None
    return xfrm_geometry(spPr.find(a("xfrm")))


def shape_geometry_from_pic(el):
    spPr = el.find(p("spPr"))
    if spPr is None:
        return None
    return xfrm_geometry(spPr.find(a("xfrm")))


def parse_style_sizes_from_lst(lst):
    out = {}
    if lst is None:
        return out
    for lvl in lst:
        name = local(lvl.tag)
        m = re.match(r"lvl(\d+)pPr$", name)
        if not m:
            continue
        level = int(m.group(1))
        defr = lvl.find(a("defRPr"))
        if defr is not None and defr.get("sz"):
            try:
                out[level] = float(defr.get("sz")) / 100.0
            except Exception:
                pass
    return out


def parse_txbody(txBody):
    """Extract paragraphs and style info from a p:txBody element."""
    info = {
        "paragraphs": [],
        "lst_style": {},
        "bodyPr": {},
    }
    if txBody is None:
        return info
    lst = txBody.find(a("lstStyle"))
    info["lst_style"] = parse_style_sizes_from_lst(lst)
    bodyPr = txBody.find(a("bodyPr"))
    if bodyPr is not None:
        info["bodyPr"] = dict(bodyPr.attrib)
        norm = bodyPr.find(a("normAutofit"))
        if norm is not None and norm.get("fontScale"):
            try:
                info["bodyPr"]["fontScale"] = int(norm.get("fontScale")) / 100000.0
            except Exception:
                pass
        if norm is not None and "fontScale" not in info["bodyPr"]:
            info["bodyPr"]["fontScale"] = None
    for p_el in txBody.findall(a("p")):
        pPr = p_el.find(a("pPr"))
        level = 0
        if pPr is not None and pPr.get("lvl"):
            try:
                level = int(pPr.get("lvl"))
            except Exception:
                level = 0
        def_size = None
        if pPr is not None:
            defr = pPr.find(a("defRPr"))
            if defr is not None and defr.get("sz"):
                try:
                    def_size = float(defr.get("sz")) / 100.0
                except Exception:
                    pass
        runs = []
        for child in list(p_el):
            tag = local(child.tag)
            if tag == "r":
                texts = "".join((t.text or "") for t in child.findall(".//" + a("t")))
                rPr = child.find(a("rPr"))
                size = None
                if rPr is not None and rPr.get("sz"):
                    try:
                        size = float(rPr.get("sz")) / 100.0
                    except Exception:
                        size = None
                runs.append({"text": texts, "size": size, "direct": size is not None})
            elif tag == "br":
                runs.append({"text": "\n", "size": None, "direct": False})
            elif tag == "fld":
                texts = "".join((t.text or "") for t in child.findall(".//" + a("t")))
                rPr = child.find(a("rPr"))
                size = None
                if rPr is not None and rPr.get("sz"):
                    try:
                        size = float(rPr.get("sz")) / 100.0
                    except Exception:
                        size = None
                runs.append({"text": texts, "size": size, "direct": size is not None})
        text = "".join(r["text"] for r in runs)
        info["paragraphs"].append({
            "level": level,
            "text": text,
            "runs": runs,
            "def_size": def_size,
        })
    return info


def parse_master_styles(master_root):
    out = {"title": {}, "body": {}, "other": {}}
    txStyles = master_root.find(p("txStyles"))
    if txStyles is None:
        return out
    for key, tag in (("title", "titleStyle"), ("body", "bodyStyle"), ("other", "otherStyle")):
        el = txStyles.find(p(tag))
        if el is not None:
            out[key] = parse_style_sizes_from_lst(el)
    return out


def parse_placeholders_from_tree(root):
    """Map idx and type to geometry/style for placeholders in a layout/master."""
    by_idx, by_type = {}, {}
    spTree = root.find(".//" + p("spTree"))
    if spTree is None:
        return by_idx, by_type
    for el in spTree.findall(p("sp")):
        ph = el.find(".//" + p("ph"))
        if ph is None:
            continue
        ph_type = ph.get("type") or "obj"
        idx = ph.get("idx") or "0"
        txBody = el.find(p("txBody"))
        tx = parse_txbody(txBody)
        rec = {
            "type": ph_type,
            "idx": idx,
            "geom": shape_geometry_from_sp(el),
            "lst_style": tx["lst_style"],
            "bodyPr": tx["bodyPr"],
        }
        by_idx[idx] = rec
        by_type.setdefault(ph_type, rec)
    return by_idx, by_type


def parse_layout(zf, path):
    root = ET.fromstring(zf.read(path))
    title = root.find(".//" + p("cSld"))
    name = title.get("name") if title is not None else path.rsplit("/", 1)[-1]
    by_idx, by_type = parse_placeholders_from_tree(root)
    rels = read_rels(zf, path)
    master = None
    for r in rels.values():
        if r["type"] == "slideMaster":
            master = r["target"]
            break
    return {
        "part": path,
        "name": name,
        "by_idx": by_idx,
        "by_type": by_type,
        "master": master,
        "root": root,
    }


def parse_master(zf, path):
    root = ET.fromstring(zf.read(path))
    by_idx, by_type = parse_placeholders_from_tree(root)
    rels = read_rels(zf, path)
    themes = []
    for r in rels.values():
        if r["type"] == "theme" and r["target"]:
            themes.append(r["target"])
    return {
        "part": path,
        "by_idx": by_idx,
        "by_type": by_type,
        "styles": parse_master_styles(root),
        "themes": themes,
        "root": root,
    }


def master_layout_order(zf, master_part):
    root = ET.fromstring(zf.read(master_part))
    id_list = root.find(p("sldLayoutIdLst"))
    rels = read_rels(zf, master_part)
    names = []
    if id_list is not None:
        for entry in id_list:
            rid = entry.get(qn(R_NS, "id"))
            rel = rels.get(rid)
            if not rel or not rel.get("target"):
                continue
            try:
                layout_root = ET.fromstring(zf.read(rel["target"]))
                cSld = layout_root.find(".//" + p("cSld"))
                names.append(cSld.get("name") if cSld is not None else rel["target"])
            except Exception:
                names.append(rel["target"])
    return names


def template_snapshot(zf):
    """Masters, layout order/names, master themes and slide size."""
    pres = ET.fromstring(zf.read("ppt/presentation.xml"))
    sldSz = pres.find(p("sldSz"))
    slide_size = None
    if sldSz is not None:
        slide_size = (int(sldSz.get("cx")), int(sldSz.get("cy")))
    master_parts = sorted(
        n for n in zf.namelist()
        if re.match(r"ppt/slideMasters/slideMaster\d+\.xml$", n)
    )
    masters = []
    for mp in master_parts:
        names = master_layout_order(zf, mp)
        mroot = ET.fromstring(zf.read(mp))
        rels = read_rels(zf, mp)
        theme_hashes = []
        for r in rels.values():
            if r["type"] == "theme" and r["target"]:
                try:
                    theme_hashes.append(hashlib.sha256(zf.read(r["target"])).hexdigest())
                except Exception:
                    theme_hashes.append(None)
        masters.append({"layouts": names, "theme_hashes": theme_hashes})
    return {"master_count": len(masters), "masters": masters, "slide_size": slide_size}


# ---------------------------------------------------------------------------
# slide extraction
# ---------------------------------------------------------------------------


def resolve_placeholder_geom(shape, layout, master):
    ph_type = shape.get("ph_type")
    idx = shape.get("ph_idx")
    if idx is not None and layout and idx in layout["by_idx"] and layout["by_idx"][idx]["geom"]:
        return layout["by_idx"][idx]["geom"]
    if ph_type and layout and ph_type in layout["by_type"] and layout["by_type"][ph_type]["geom"]:
        return layout["by_type"][ph_type]["geom"]
    if ph_type and master and ph_type in master["by_type"] and master["by_type"][ph_type]["geom"]:
        return master["by_type"][ph_type]["geom"]
    return None


def resolve_placeholder_style(shape, layout, master):
    """Return (layout_lst_style, layout_bodyPr, master_style_sizes)."""
    ph_type = shape.get("ph_type")
    idx = shape.get("ph_idx")
    layout_lst, layout_body = {}, {}
    lrec = None
    if layout:
        lrec = layout["by_idx"].get(idx) or layout["by_type"].get(ph_type)
        if lrec:
            layout_lst = lrec.get("lst_style") or {}
            layout_body = lrec.get("bodyPr") or {}
    style_key = "title" if ph_type in TITLE_PH else "body"
    master_style = {}
    if master:
        master_style = master["styles"].get(style_key) or master["styles"].get("other") or {}
    return layout_lst, layout_body, master_style


def parse_shape_text_info(shape, layout, master, slide_size):
    tx = shape["tx"]
    ph_type = shape.get("ph_type")
    is_fallback_title = shape["name"] == "P2P_TITLE"
    if ph_type in TITLE_PH or is_fallback_title:
        default_pt = 32.0
    elif ph_type in SUBTITLE_PH:
        default_pt = 18.0
    elif ph_type in BODY_PH:
        default_pt = 18.0
    else:
        default_pt = 18.0

    layout_lst, layout_body, master_style = resolve_placeholder_style(shape, layout, master)
    font_scale = tx["bodyPr"].get("fontScale")
    if font_scale is None:
        font_scale = layout_body.get("fontScale")
    if font_scale is None:
        font_scale = 1.0
    if tx["bodyPr"].get("fontScale") is None and font_scale is None:
        font_scale = 1.0

    # paragraph-level effective sizes
    paragraphs = []
    for para in tx["paragraphs"]:
        level = para["level"]
        lvl1 = level + 1
        size = para["def_size"]
        if size is None:
            size = tx["lst_style"].get(lvl1)
        if size is None:
            size = layout_lst.get(lvl1)
        if size is None:
            size = master_style.get(lvl1)
        if size is None:
            size = default_pt
        runs = []
        for run in para["runs"]:
            rsize = run["size"] if run["size"] is not None else size
            rsize = float(rsize) * float(font_scale)
            runs.append({"text": run["text"], "size": rsize})
        parasize = max([r["size"] for r in runs if r["text"].strip()] or [size * font_scale])
        paragraphs.append({
            "level": level,
            "text": para["text"],
            "runs": runs,
            "size": parasize,
            "bullet": bool(para["text"].strip()),
        })
    return {
        "paragraphs": paragraphs,
        "font_scale": font_scale,
        "layout_bodyPr": layout_body,
        "master_style": master_style,
        "default_pt": default_pt,
    }


def parse_slide(zf, slide_part, layout_ctx, master_ctx, note_ctx_by_part):
    root = ET.fromstring(zf.read(slide_part))
    rels = read_rels(zf, slide_part)
    layout_part = None
    notes_part = None
    for r in rels.values():
        if r["type"] == "slideLayout" and r["target"]:
            layout_part = r["target"]
        elif r["type"] == "notesSlide" and r["target"]:
            notes_part = r["target"]
    layout = layout_ctx.get(layout_part)
    master = master_ctx.get(layout.get("master")) if layout and layout.get("master") else None

    spTree = root.find(".//" + p("spTree"))
    shapes = []
    if spTree is not None:
        for el in list(spTree):
            tag = local(el.tag)
            if tag == "sp":
                name_el = el.find(".//" + p("cNvPr"))
                name = name_el.get("name") if name_el is not None else ""
                ph_el = el.find(".//" + p("ph"))
                ph_type = ph_el.get("type") if ph_el is not None else None
                ph_idx = ph_el.get("idx") if ph_el is not None else None
                if ph_type is None and ph_el is not None:
                    ph_type = "obj"
                is_placeholder = ph_el is not None
                txBody = el.find(p("txBody"))
                rec = {
                    "tag": "sp",
                    "name": name or "",
                    "ph_type": ph_type,
                    "ph_idx": ph_idx,
                    "x": None, "y": None, "cx": None, "cy": None,
                    "tx": parse_txbody(txBody),
                    "hidden": name_el is not None and name_el.get("hidden") == "1",
                }
                own_geom = shape_geometry_from_sp(el)
            elif tag == "pic":
                name_el = el.find(".//" + p("cNvPr"))
                rec = {
                    "tag": "pic",
                    "name": (name_el.get("name") if name_el is not None else "") or "",
                    "ph_type": None, "ph_idx": None,
                    "x": None, "y": None, "cx": None, "cy": None,
                    "tx": {"paragraphs": [], "lst_style": {}, "bodyPr": {}},
                    "hidden": name_el is not None and name_el.get("hidden") == "1",
                }
                own_geom = shape_geometry_from_pic(el)
            elif tag == "graphicFrame":
                name_el = el.find(".//" + p("cNvPr"))
                rec = {
                    "tag": "table" if el.find(".//" + a("tbl")) is not None else "graphic",
                    "name": (name_el.get("name") if name_el is not None else "") or "",
                    "ph_type": None, "ph_idx": None,
                    "x": None, "y": None, "cx": None, "cy": None,
                    "tx": {"paragraphs": [], "lst_style": {}, "bodyPr": {}},
                    "hidden": name_el is not None and name_el.get("hidden") == "1",
                    "table_text": [],
                    "tbl": el.find(".//" + a("tbl")),
                }
                own_geom = xfrm_geometry(el.find(p("xfrm")))
            else:
                # group shapes are not flattened (rare in template decoration)
                continue
            geom = own_geom or resolve_placeholder_geom(rec, layout, master)
            if geom:
                rec["x"], rec["y"], rec["cx"], rec["cy"] = geom
            if rec["tag"] == "table":
                tbl = rec.get("tbl")
                if tbl is not None:
                    texts = []
                    for cell in tbl.findall(".//" + a("tc")):
                        cell_txt = " ".join(
                            (t.text or "") for t in cell.findall(".//" + a("t"))
                        ).strip()
                        if cell_txt:
                            texts.append(cell_txt)
                    rec["table_text"] = texts
            rec.update(parse_shape_text_info(rec, layout, master, None))
            shapes.append(rec)

    # notes
    notes_text = None
    if notes_part:
        try:
            nroot = ET.fromstring(zf.read(notes_part))
            ntexts = []
            for sp in nroot.findall(".//" + p("sp")):
                txBody = sp.find(p("txBody"))
                if txBody is None:
                    continue
                ph_el = sp.find(".//" + p("ph"))
                pht = ph_el.get("type") if ph_el is not None else None
                if pht in ("sldImg", "hdr", "ftr", "dt", "sldNum"):
                    continue
                for t in txBody.findall(".//" + a("t")):
                    if t.text:
                        ntexts.append(t.text)
            notes_text = " ".join(ntexts).strip()
        except Exception:
            notes_text = None

    return {
        "part": slide_part,
        "layout_part": layout_part,
        "layout_name": layout["name"] if layout else None,
        "layout": layout,
        "master": master,
        "shapes": shapes,
        "notes": notes_text,
        "notes_part": notes_part,
        "root": root,
    }


# ---------------------------------------------------------------------------
# checks and measurements
# ---------------------------------------------------------------------------

CHAR_WIDTH_FACTORS = {
    "cjk": 1.0,
    "wide": 1.0,
    "upper": 0.62,
    "lower": 0.50,
    "digit": 0.52,
    "space": 0.28,
    "punct": 0.42,
    "other": 0.58,
}


def char_factor(ch):
    code = ord(ch)
    if ch.isspace():
        return CHAR_WIDTH_FACTORS["space"]
    if (0x4E00 <= code <= 0x9FFF or 0x3400 <= code <= 0x4DBF or
            0x3000 <= code <= 0x30FF or 0xAC00 <= code <= 0xD7AF or
            0xFF00 <= code <= 0xFFEF or 0x2E80 <= code <= 0x2EFF):
        return CHAR_WIDTH_FACTORS["cjk"]
    if ch.isupper():
        return CHAR_WIDTH_FACTORS["upper"]
    if ch.islower():
        return CHAR_WIDTH_FACTORS["lower"]
    if ch.isdigit():
        return CHAR_WIDTH_FACTORS["digit"]
    if ch in ".,;:!?()[]{}'\"%-+/":
        return CHAR_WIDTH_FACTORS["punct"]
    return CHAR_WIDTH_FACTORS["other"]


def estimate_text_height(shape, usable_w, usable_h):
    total_h = 0.0
    for para in shape["paragraphs"]:
        if not para["text"].strip():
            continue
        # split on explicit line breaks and sum line counts per segment
        segments = []
        current = []
        for run in para["runs"]:
            parts = run["text"].split("\n")
            for i, part in enumerate(parts):
                if part:
                    current.append((part, run["size"]))
                if i < len(parts) - 1:
                    segments.append(current)
                    current = []
        segments.append(current)
        para_lines = 0
        for seg in segments:
            if not seg:
                para_lines += 1
                continue
            width = 0.0
            for text, size in seg:
                pt_emu = float(size) * 12700.0
                for ch in text:
                    width += char_factor(ch) * pt_emu
            lines = max(1, int(math.ceil(width / max(usable_w * 0.94, 1.0))))
            para_lines += lines
        total_h += para_lines * float(para["size"]) * 12700.0 * 1.20
    return total_h


def get_body_insets(shape):
    bodyPr = shape.get("tx", {}).get("bodyPr", {})
    l = float(bodyPr.get("lIns", 91440))
    r = float(bodyPr.get("rIns", 91440))
    t = float(bodyPr.get("tIns", 45720))
    b = float(bodyPr.get("bIns", 45720))
    return l, r, t, b


def slide_visible_text(slide):
    parts = []
    for shape in slide["shapes"]:
        if shape.get("hidden"):
            continue
        if shape["tag"] == "sp":
            text = " ".join(p["text"] for p in shape["paragraphs"] if p["text"].strip())
            if text.strip():
                parts.append(text)
        elif shape["tag"] == "table":
            parts.extend(shape.get("table_text") or [])
    return " ".join(parts)


def shape_kind_for_checks(shape, slide):
    if shape["tag"] == "pic":
        return "picture"
    if shape["tag"] == "table":
        return "table"
    name = shape["name"]
    ph_type = shape.get("ph_type")
    if ph_type in TITLE_PH or name == "P2P_TITLE":
        return "title"
    if ph_type in IGNORE_PH:
        return "ignored"
    if ph_type in SUBTITLE_PH or name == "P2P_SUBTITLE":
        return "subtitle"
    if name in P2P_EXEMPT_FROM_BULLETS:
        return "exempt"
    if ph_type in BODY_PH or name == "P2P_BODY":
        return "body"
    # any other non-empty text box is treated as body content for density checks
    if ph_type is None and shape["tag"] == "sp":
        return "body"
    return "other"


def body_paragraph_count(slide):
    count = 0
    for shape in slide["shapes"]:
        if shape.get("hidden") or shape["tag"] != "sp":
            continue
        if shape_kind_for_checks(shape, slide) != "body":
            continue
        for para in shape["paragraphs"]:
            if para["text"].strip():
                count += 1
    return count


def shape_text(shape):
    return " ".join(p["text"] for p in shape.get("paragraphs", []) if p["text"].strip())


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------


def main():
    ap = argparse.ArgumentParser(description="Layout / plan / template QC for the built .pptx")
    ap.add_argument("--pptx", required=True)
    ap.add_argument("--plan", default=None)
    ap.add_argument("--template", default=None)
    ap.add_argument("--result", default=None, help="result.json to update qc.layout")
    ap.add_argument("--json-out", default=None)
    ap.add_argument("--min-slides", type=int, default=None)
    ap.add_argument("--max-slides", type=int, default=None)
    ap.add_argument("--max-bullets", type=int, default=5)
    ap.add_argument("--min-body-pt", type=float, default=12.0)
    ap.add_argument("--min-title-pt", type=float, default=20.0)
    ap.add_argument("--min-notes-chars", type=int, default=30)
    ap.add_argument("--overflow-warn-ratio", type=float, default=1.0)
    ap.add_argument("--overflow-fail-ratio", type=float, default=1.2)
    ap.add_argument("--notes-overlap-fail", type=float, default=0.65)
    args = ap.parse_args()

    pptx_path = Path(args.pptx)
    if not pptx_path.exists():
        print("ERROR: pptx not found:", pptx_path)
        return 1
    try:
        zf = zipfile.ZipFile(pptx_path)
    except Exception as exc:
        print("ERROR: cannot open pptx:", exc)
        return 1

    failures, warnings = [], []

    def fail(code, detail, slide_no=None):
        item = {"code": code, "detail": detail}
        if slide_no is not None:
            item["slide"] = slide_no
        failures.append(item)

    def warn(code, detail, slide_no=None):
        item = {"code": code, "detail": detail}
        if slide_no is not None:
            item["slide"] = slide_no
        warnings.append(item)

    try:
        pres = ET.fromstring(zf.read("ppt/presentation.xml"))
    except Exception as exc:
        print("ERROR: unreadable presentation.xml:", exc)
        return 1
    sldSz = pres.find(p("sldSz"))
    if sldSz is not None:
        slide_w, slide_h = int(sldSz.get("cx")), int(sldSz.get("cy"))
    else:
        slide_w, slide_h = 9144000, 6858000
    slide_area = float(slide_w * slide_h)

    pres_rels = read_rels(zf, "ppt/presentation.xml")
    slide_parts = []
    id_list = pres.find(p("sldIdLst"))
    if id_list is not None:
        for entry in id_list:
            rid = entry.get(qn(R_NS, "id"))
            rel = pres_rels.get(rid)
            if rel and rel.get("target"):
                slide_parts.append(rel["target"])

    layout_ctx, master_ctx = {}, {}
    for slide_part in slide_parts:
        rels = read_rels(zf, slide_part)
        for r in rels.values():
            if r["type"] == "slideLayout" and r["target"] and r["target"] not in layout_ctx:
                layout_ctx[r["target"]] = parse_layout(zf, r["target"])
    for lay in layout_ctx.values():
        mp = lay.get("master")
        if mp and mp not in master_ctx:
            master_ctx[mp] = parse_master(zf, mp)

    slides = []
    for slide_part in slide_parts:
        slides.append(parse_slide(zf, slide_part, layout_ctx, master_ctx, {}))

    # --- plan -----------------------------------------------------------------
    plan = None
    if args.plan:
        plan, perr = read_json(args.plan)
        if plan is None:
            print("ERROR: cannot read plan:", args.plan, "-", perr)
            return 1
    meta_from_plan = {}
    if plan:
        meta_from_plan = (plan.get("meta") or {}) if isinstance(plan, dict) else {}
    slide_count_cfg = meta_from_plan.get("slide_count") or {}
    min_slides = args.min_slides if args.min_slides is not None else slide_count_cfg.get("min")
    max_slides = args.max_slides if args.max_slides is not None else slide_count_cfg.get("max")

    n_slides = len(slides)
    if min_slides is not None and n_slides < int(min_slides):
        fail("slide_count_out_of_range", "deck has %d slides, plan minimum is %s" % (n_slides, min_slides))
    if max_slides is not None and n_slides > int(max_slides):
        fail("slide_count_out_of_range", "deck has %d slides, plan maximum is %s" % (n_slides, max_slides))

    if n_slides == 0:
        fail("empty_deck", "deck contains zero slides")

    # --- per-slide checks -----------------------------------------------------
    notes_checked = 0
    overflow_count = 0
    all_fonts = set()
    total_text_shapes = 0

    for i, slide in enumerate(slides, start=1):
        visible = slide_visible_text(slide)
        notes = slide.get("notes") or ""
        notes_compact = compact(notes)
        visible_compact = compact(visible)

        # title
        title_shapes = [s for s in slide["shapes"] if shape_kind_for_checks(s, slide) == "title"]
        title_text = " ".join(shape_text(s) for s in title_shapes if shape_text(s).strip()).strip()
        has_title = bool(title_text)
        if not has_title:
            fail("missing_title", "slide has no non-empty title placeholder/text", i)

        # empty slide
        if not visible.strip() and not any(s["tag"] in ("pic", "table") for s in slide["shapes"]):
            fail("empty_slide", "slide has no text, picture or table", i)

        # editable text
        text_shapes = [s for s in slide["shapes"] if s["tag"] == "sp" and shape_text(s).strip()]
        total_text_shapes += len(text_shapes)
        if not text_shapes:
            fail("no_editable_text", "slide has no editable text shape", i)

        # bullets
        bcount = body_paragraph_count(slide)
        if bcount > args.max_bullets:
            fail("bullet_count_exceeded",
                 "body has %d bullet paragraphs; limit is %d" % (bcount, args.max_bullets), i)

        # notes
        if notes is None or not notes.strip():
            fail("missing_notes", "slide has no speaker notes", i)
        else:
            notes_checked += 1
            if len(notes_compact) < args.min_notes_chars:
                fail("notes_too_short",
                     "notes have %d compact characters; minimum is %d" %
                     (len(notes_compact), args.min_notes_chars), i)
            else:
                grams = [notes_compact[k:k + 8] for k in range(max(0, len(notes_compact) - 7))]
                if grams:
                    per = sum(1 for g in grams if g in visible_compact)
                    ratio = per / float(len(grams))
                    if ratio > args.notes_overlap_fail:
                        fail("notes_repeat_slide_text",
                             "%.0f%% of the notes' 8-grams are copied from the slide text" %
                             (ratio * 100), i)
                    elif ratio > 0.45:
                        warn("notes_overlap_high",
                             "%.0f%% of the notes' 8-grams also appear on the slide" %
                             (ratio * 100), i)

        # font sizes / overflow / off-slide / pictures
        pictures = [s for s in slide["shapes"] if s["tag"] == "pic" and not s.get("hidden")]
        tables = [s for s in slide["shapes"] if s["tag"] == "table" and not s.get("hidden")]
        for shape in slide["shapes"]:
            if shape.get("hidden"):
                continue
            if shape["tag"] in ("pic", "table") and shape.get("cx") and shape.get("cy"):
                if (shape["x"] < -6350 or shape["y"] < -6350 or
                        shape["x"] + shape["cx"] > slide_w + 6350 or
                        shape["y"] + shape["cy"] > slide_h + 6350):
                    fail("shape_off_slide", "%s extends outside the slide" % shape["name"], i)
            if shape["tag"] != "sp":
                continue
            if shape.get("x") is not None and shape.get("cx") is not None:
                if (shape["x"] < -6350 or shape["y"] < -6350 or
                        shape["x"] + shape["cx"] > slide_w + 6350 or
                        shape["y"] + shape["cy"] > slide_h + 6350):
                    fail("shape_off_slide", "%s %r extends outside the slide" %
                         (shape["name"], shape_text(shape)[:30]), i)
            # font minimum checks
            kind = shape_kind_for_checks(shape, slide)
            name = shape["name"]
            if name in ("P2P_SOURCE_LINE", "P2P_CAPTION"):
                exempt_font = True
            else:
                exempt_font = kind in ("ignored", "subtitle", "exempt") or shape.get("ph_type") in IGNORE_PH
            if not exempt_font:
                min_pt = args.min_title_pt if kind == "title" else args.min_body_pt
                for para in shape["paragraphs"]:
                    for run in para["runs"]:
                        if run["text"].strip():
                            if run["size"] + 1e-6 < min_pt:
                                fail("small_font",
                                     "%s run is %.1fpt, below the %.1fpt minimum for %s text" %
                                     (shape["name"], run["size"], min_pt, kind), i)
                                break
                    else:
                        continue
                    break
            # collect fonts
            # (typefaces are read from the XML tree below, not from run props)
            # overflow estimation
            if shape.get("cx") and shape.get("cy") and shape_text(shape).strip():
                l_ins, r_ins, t_ins, b_ins = get_body_insets(shape)
                usew = shape["cx"] - l_ins - r_ins
                useh = shape["cy"] - t_ins - b_ins
                if usew > 0 and useh > 0:
                    needed = estimate_text_height(shape, usew, useh)
                    ratio = needed / useh if useh else 0
                    if ratio > args.overflow_fail_ratio:
                        fail("text_overflow_risk",
                             "%s text needs about %.0f%% of its box height (estimated)" %
                             (shape["name"] or shape["ph_type"] or "shape", ratio * 100), i)
                    elif ratio > args.overflow_warn_ratio:
                        warn("text_overflow_warning",
                             "%s text fills about %.0f%% of its box height (estimated)" %
                             (shape["name"] or shape["ph_type"] or "shape", ratio * 100), i)
                    overflow_count += 1 if ratio > args.overflow_warn_ratio else 0

        # full-slide flattened picture warning
        for pic in pictures:
            if not (pic.get("cx") and pic.get("cy")):
                continue
            if pic["cx"] * pic["cy"] >= 0.80 * slide_area:
                if len(visible_compact) < 20:
                    fail("flattened_slide", "slide is dominated by a full-bleed picture with almost no editable text", i)
                else:
                    warn("full_bleed_picture", "a picture covers at least 80% of the slide", i)

        # template font types (read directly from slide XML later)

    if total_text_shapes == 0:
        fail("no_editable_text", "the whole deck has no editable text shapes")

    # --- fonts used -----------------------------------------------------------
    fonts = set()
    for slide in slides:
        for el in slide["root"].iter():
            tag = local(el.tag)
            if tag in ("latin", "ea", "cs", "sym") and el.get("typeface"):
                tf = el.get("typeface")
                if not tf.startswith("+"):
                    fonts.add(tf)
    all_fonts = sorted(fonts)

    # --- plan consistency -----------------------------------------------------
    plan_slide_count = None
    if plan:
        plan_slides = plan.get("slides") or []
        plan_slide_count = len(plan_slides)
        matched = []
        search_start = 0
        for pi, ps in enumerate(plan_slides, start=1):
            ptitle = compact(ps.get("title") or "")
            if not ptitle:
                continue
            found = None
            for di in range(search_start, len(slides)):
                if ptitle and ptitle in compact(slide_visible_text(slides[di])):
                    found = di
                    break
            if found is None:
                fail("plan_title_missing",
                     "plan slide %s title %r not found in deck order" %
                     (ps.get("slide_id") or pi, ps.get("title")), None)
                continue
            matched.append((pi, ps, found))
            search_start = found + 1
        matched_deck = {x[2] for x in matched}
        for di in range(len(slides)):
            if di not in matched_deck:
                warn("unplanned_deck_slide", "deck slide %d does not match a plan slide title" % (di + 1), di + 1)

        for pi, ps, di in matched:
            slide = slides[di]
            sid = ps.get("slide_id") or ("S%02d" % pi)
            visible_compact = compact(slide_visible_text(slide))
            stype = str(ps.get("type") or "content").lower()

            # planned bullets must be present
            planned_bullets = []
            for b in ps.get("bullets") or []:
                if isinstance(b, str):
                    planned_bullets.append(b)
                elif isinstance(b, dict):
                    planned_bullets.append(str(b.get("text") or ""))
            for b in planned_bullets:
                if b and compact(b) not in visible_compact:
                    fail("plan_bullet_missing",
                         "planned bullet %r is not present on the rendered slide" % b[:60], di + 1)
            if stype not in (set(),) and planned_bullets:
                actual = body_paragraph_count(slide)
                if actual != len(planned_bullets):
                    fail("bullet_count_mismatch",
                         "planned %d bullets, deck has %d body paragraphs" %
                         (len(planned_bullets), actual), di + 1)
            elif planned_bullets == [] and stype not in ("title", "cover", "opening", "cover_page",
                                                         "section", "divider", "qa", "closing") and body_paragraph_count(slide) > 0:
                warn("extra_body_text",
                     "plan has no bullets on this slide but the deck has %d body paragraphs" %
                     body_paragraph_count(slide), di + 1)

            # table cells and visual caption
            table = ps.get("table")
            if isinstance(table, dict):
                cells = []
                if isinstance(table.get("headers"), list):
                    cells.extend(str(x) for x in table["headers"])
                for row in table.get("rows") or []:
                    if isinstance(row, list):
                        cells.extend(str(x) for x in row)
                for cell in cells:
                    if cell and compact(cell) and compact(cell) not in visible_compact:
                        fail("plan_table_cell_missing",
                             "table cell %r is not present on the rendered slide" % cell[:60], di + 1)
            visual = ps.get("visual")
            if isinstance(visual, dict):
                cap = visual.get("caption")
                if cap and compact(cap) not in visible_compact:
                    fail("plan_visual_caption_missing",
                         "visual caption %r is not on the slide" % str(cap)[:60], di + 1)
                raw_path = visual.get("path")
                if raw_path:
                    # A missing source image is already an honest build warning; an
                    # existing source image that did not reach the slide is a failure.
                    path = Path(raw_path)
                    if not path.is_absolute():
                        path = Path(args.plan).resolve().parent / path
                    if path.exists() and not any(s["tag"] == "pic" for s in slide["shapes"]):
                        fail("plan_visual_missing",
                             "plan visual %s is not present as a picture on the slide" % raw_path, di + 1)

            # notes must match the plan (whitespace-insensitive)
            planned_notes = ps.get("notes") or ""
            if planned_notes:
                actual_notes = slide.get("notes") or ""
                if norm_space(planned_notes) != norm_space(actual_notes):
                    fail("plan_notes_mismatch",
                         "speaker notes in the deck differ from the plan", di + 1)

            # visible source line with evidence
            evidence = ps.get("evidence") or []
            meta = {**(meta_from_plan or {}), **(ps.get("meta") or {})}
            if evidence and meta.get("show_source_line", True) is not False and \
                    str(meta.get("source_line_mode") or "footer").lower() != "off":
                source_texts = []
                for s in slide["shapes"]:
                    if s["tag"] != "sp":
                        continue
                    if s["name"] == "P2P_SOURCE_LINE" or s.get("ph_type") == "ftr":
                        source_texts.append(shape_text(s))
                if not any(t.strip() for t in source_texts):
                    fail("source_line_missing",
                         "slide has evidence anchors but no visible source line", di + 1)

    # --- template fidelity ----------------------------------------------------
    template_check = None
    if args.template:
        tp = Path(args.template)
        if not tp.exists():
            print("ERROR: template not found:", tp)
            return 1
        try:
            with zipfile.ZipFile(tp) as tzf:
                before = template_snapshot(tzf)
            after = template_snapshot(zf)
            template_check = {
                "template": str(tp.resolve()),
                "preserved": {
                    "masters": before["master_count"] == after["master_count"],
                    "layouts": [m["layouts"] for m in before["masters"]] ==
                               [m["layouts"] for m in after["masters"]],
                    "themes": [m["theme_hashes"] for m in before["masters"]] ==
                              [m["theme_hashes"] for m in after["masters"]],
                    "slide_size": before["slide_size"] == after["slide_size"],
                },
                "before": before,
                "after": after,
            }
            labels = {
                "masters": "slide master count",
                "layouts": "layout names/order",
                "themes": "theme parts linked to slide masters",
                "slide_size": "slide size",
            }
            for key, ok in template_check["preserved"].items():
                if not ok:
                    fail("template_changed", "%s changed relative to the supplied template" % labels[key])
        except Exception as exc:
            warn("template_check_unavailable", "could not compare template: %s" % exc)

    # --- report ---------------------------------------------------------------
    failures.sort(key=lambda x: (x.get("slide") or 0, x["code"], x["detail"]))
    report = {
        "schema": "paper2ppt-layout-report/1",
        "pptx": str(pptx_path),
        "slide_count": n_slides,
        "slide_size": {"width_emu": slide_w, "height_emu": slide_h},
        "plan_used": bool(plan),
        "plan_slide_count": plan_slide_count,
        "template_check": template_check,
        "fonts_used": all_fonts,
        "image_count": sum(1 for s in slides for sh in s["shapes"] if sh["tag"] == "pic"),
        "table_count": sum(1 for s in slides for sh in s["shapes"] if sh["tag"] == "table"),
        "text_shape_count": total_text_shapes,
        "notes_checked": notes_checked,
        "overflow_estimates_above_warn": overflow_count,
        "failures": failures,
        "warnings": warnings,
        "limits": [
            "Text overflow is an estimate from box geometry and resolved type styles; "
            "word wrapping/bullet indentation can differ slightly from PowerPoint.",
            "Grouped shapes and table row auto-growth are not fully measured.",
            "Font availability in the final rendering environment is checked by render_deck.py, not here.",
        ],
        "verdict": "fail" if failures else "pass",
    }

    if args.json_out:
        pth = Path(args.json_out)
        pth.parent.mkdir(parents=True, exist_ok=True)
        pth.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if args.result:
        rp = Path(args.result)
        if rp.exists():
            result, rerr = read_json(rp)
            if isinstance(result, dict):
                qc = result.get("qc")
                if not isinstance(qc, dict):
                    qc = {}
                    result["qc"] = qc
                qc["layout"] = {
                    "verdict": report["verdict"],
                    "slide_count": n_slides,
                    "failure_count": len(failures),
                    "warning_count": len(warnings),
                    "failure_codes": sorted({f["code"] for f in failures}),
                    "template_check": template_check.get("preserved") if template_check else None,
                }
                rp.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print("pptx:", pptx_path)
    print("slides:", n_slides, "| pictures:", report["image_count"], "| tables:", report["table_count"],
          "| text shapes:", total_text_shapes)
    if template_check:
        print("template preserved:", template_check["preserved"])
    if failures:
        print("FAILURES (%d):" % len(failures))
        for f in failures:
            print("  [%s]%s %s" % (f["code"],
                                   (" slide %s:" % f["slide"]) if f.get("slide") else "",
                                   f["detail"]))
    if warnings:
        print("warnings (%d):" % len(warnings))
        for w in warnings[:30]:
            print("  [%s]%s %s" % (w["code"],
                                   (" slide %s:" % w["slide"]) if w.get("slide") else "",
                                   w["detail"]))
        if len(warnings) > 30:
            print("  ... %d more warnings" % (len(warnings) - 30))
    print("VERDICT:", report["verdict"])
    if report["verdict"] == "fail":
        print("Fix the plan or the template mapping; do not hide text by flattening slides.")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
