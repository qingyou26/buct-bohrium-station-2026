#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Minimal PDF text/rule extractor (standard library only).

Supports what a text-layer PDF written by ordinary office tools looks like:
uncompressed or FlateDecode content streams, one text matrix per line, Tj/TJ
strings in a single-byte standard font.  It does not OCR and it does not run
font programs; a page whose content is a raster image yields no spans, which is
exactly the signal the missing-content rule needs.

Two fields were added for the scan-coverage and equation-audit tasks:

  * every span records the font resource name it was set in (``font``) and the
    raw string bytes (``hex``).  A span set in a font that carries no ToUnicode
    CMap cannot be decoded safely, and the byte string is the only honest
    evidence about it.
  * every page records the page-level ``cm`` transform (``transform``), i.e. the
    first concatenation in the content stream.  A scanned page that was deskewed
    keeps its text at unrotated text-matrix coordinates under a rotated CTM, so
    the angle is recoverable from the stream even though Tm itself is straight.
"""

import math
import re
import zlib

OBJ_RE = re.compile(rb"(\d+)\s+0\s+obj(.*?)endobj", re.S)
PAGE_RE = re.compile(rb"/Type\s*/Page[^s]")
CONTENT_RE = re.compile(rb"/Contents\s+(\d+)\s+0\s+R")
BOX_RE = re.compile(rb"/MediaBox\s*\[\s*([\d.\-]+)\s+([\d.\-]+)\s+([\d.\-]+)\s+([\d.\-]+)")
BT_RE = re.compile(rb"BT(.*?)ET", re.S)
TM_RE = re.compile(rb"([\d.\-]+)\s+([\d.\-]+)\s+([\d.\-]+)\s+([\d.\-]+)\s+([\d.\-]+)\s+([\d.\-]+)\s+Tm")
TF_RE = re.compile(rb"/([A-Za-z0-9]+)\s+([\d.]+)\s+Tf")
TJ_RE = re.compile(rb"\(((?:\\.|[^\\)])*)\)\s*Tj", re.S)
LINE_RE = re.compile(rb"([\d.]+)\s+w\s+([\d.\-]+)\s+([\d.\-]+)\s+m\s+([\d.\-]+)\s+([\d.\-]+)\s+l\s+S")
RECT_RE = re.compile(rb"([\d.]+)\s+g\s+([\d.\-]+)\s+([\d.\-]+)\s+([\d.]+)\s+([\d.]+)\s+re\s+f")
CM_RE = re.compile(rb"([\d.\-]+)\s+([\d.\-]+)\s+([\d.\-]+)\s+([\d.\-]+)\s+([\d.\-]+)\s+([\d.\-]+)\s+cm")


def _unescape(raw):
    out = []
    i = 0
    while i < len(raw):
        ch = raw[i:i + 1]
        if ch == b"\\" and i + 1 < len(raw):
            nxt = raw[i + 1:i + 2]
            mapping = {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"(": b"(", b")": b")", b"\\": b"\\"}
            if nxt in mapping:
                out.append(mapping[nxt])
                i += 2
                continue
            if nxt.isdigit():
                oct_digits = raw[i + 1:i + 4]
                try:
                    out.append(bytes([int(oct_digits, 8) & 0xFF]))
                    i += 1 + len(oct_digits)
                    continue
                except ValueError:
                    pass
        out.append(ch)
        i += 1
    return b"".join(out)


def _decode_stream(body):
    m = re.search(rb"stream\r?\n(.*?)\r?\nendstream", body, re.S)
    if not m:
        return b""
    data = m.group(1)
    if b"FlateDecode" in body:
        try:
            data = zlib.decompress(data)
        except zlib.error:
            return b""
    return data


def page_transform(content):
    """First cm in the content stream -> page-level transform, with its angle."""
    m = CM_RE.search(content)
    if not m:
        return {"a": 1.0, "b": 0.0, "c": 0.0, "d": 1.0, "e": 0.0, "f": 0.0, "angle_deg": 0.0,
                "present": False}
    a, b, c, d, e, f = (float(x) for x in m.groups())
    return {"a": a, "b": b, "c": c, "d": d, "e": e, "f": f,
            "angle_deg": round(math.degrees(math.atan2(b, a)), 3), "present": True}


def extract(pdf_bytes):
    objs = {int(m.group(1)): m.group(2) for m in OBJ_RE.finditer(pdf_bytes)}
    pages = []
    for num, body in objs.items():
        if not PAGE_RE.search(body):
            continue
        box = BOX_RE.search(body)
        pages.append((num, body, box))
    pages.sort()

    result = []
    for idx, (num, body, box) in enumerate(pages, 1):
        width = float(box.group(3)) if box else 612.0
        height = float(box.group(4)) if box else 792.0
        cm = CONTENT_RE.search(body)
        content = b""
        if cm:
            cnum = int(cm.group(1))
            if cnum in objs:
                content = _decode_stream(objs[cnum])
        spans, rules, rects = [], [], []
        for block in BT_RE.finditer(content):
            chunk = block.group(1)
            tf = TF_RE.search(chunk)
            tm = TM_RE.search(chunk)
            tj = TJ_RE.search(chunk)
            if not (tf and tm and tj):
                continue
            size = float(tf.group(2))
            font = tf.group(1).decode("ascii", "replace")
            x = float(tm.group(5))
            y = float(tm.group(6))
            raw = _unescape(tj.group(1))
            text = raw.decode("cp1252", "replace")
            if text.strip():
                spans.append({"page": idx, "x": round(x, 2), "y": round(y, 2), "size": size,
                              "font": font, "text": text.strip(), "hex": raw.hex()})
        for m in LINE_RE.finditer(content):
            rules.append({"page": idx, "x1": float(m.group(2)), "y1": float(m.group(3)),
                          "x2": float(m.group(4)), "y2": float(m.group(5))})
        for m in RECT_RE.finditer(content):
            rects.append({"page": idx, "x": float(m.group(2)), "y": float(m.group(3)),
                          "w": float(m.group(4)), "h": float(m.group(5)), "gray": float(m.group(1))})
        result.append({"page": idx, "width": width, "height": height,
                       "spans": spans, "rules": rules, "rects": rects,
                       "transform": page_transform(content)})
    return result
