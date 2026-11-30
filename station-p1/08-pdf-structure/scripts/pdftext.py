#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pdftext.py — a dependency-free PDF text-layer and geometry extractor.

Why this exists: a skill that claims to parse paper structure must work on the
real runtime image, where third-party wheels (pypdf / pdfminer / PyMuPDF) may be
absent or refuse to install.  This module therefore uses nothing but ``re``,
``zlib`` and ``base64`` from the standard library.

What it recovers, per page:

* ``spans``  — text runs with baseline ``(x, y)``, font size, estimated width and
  font name.  Literal and hex strings, ``Tj``/``TJ``/``'``/``"``, text and
  graphics matrices, character/word spacing and rendered ``q``/``Q`` state.
* ``rules``  — stroked line segments (``m``/``l``/``S``), used for table grids.
* ``rects``  — filled rectangles (``re`` + ``f``/``B``), used for shaded blocks.
* ``images`` — image XObject placements with their transformed bounding box, so a
  region that carries no text can be reported as an image instead of guessed.
* page geometry (``width``/``height``/``rotate``), fonts, and an honest
  ``undecodable`` character count.

Supported container features: uncompressed objects, FlateDecode / ASCIIHex /
ASCII85 / RunLength streams, object streams (``/ObjStm``) as written by modern
producers, page trees with inherited attributes, and indirect ``/Contents``
arrays.  Not supported: encryption (detected and reported, never guessed) and
glyph outlines for fonts that expose neither an encoding nor a ToUnicode CMap.

The module never invents text: a code point it cannot map becomes U+FFFD and is
counted in ``undecodable``.
"""

from __future__ import annotations

import base64
import binascii
import re
import zlib

WS = b"\x00\t\n\x0c\r "
DELIMS = b"()<>[]{}/%"
REPLACEMENT = "\ufffd"

# --------------------------------------------------------------------------
# small object model
# --------------------------------------------------------------------------


class Ref:
    """An indirect reference ``num gen R``."""

    __slots__ = ("num", "gen")

    def __init__(self, num, gen=0):
        self.num = int(num)
        self.gen = int(gen)

    def __repr__(self):
        return "Ref(%d,%d)" % (self.num, self.gen)

    def __eq__(self, other):
        return isinstance(other, Ref) and other.num == self.num

    def __hash__(self):
        return hash(self.num)


class PName(str):
    """A PDF name object (``/Foo`` -> ``PName('Foo')``)."""


OBJ_HDR = re.compile(rb"(?<![0-9])(\d{1,10})\s+(\d{1,5})\s+obj\b")
INT_RE = re.compile(rb"[+-]?\d+$")
NUM_RE = re.compile(rb"[+-]?(?:\d+\.?\d*|\.\d+)$")


def _skip_ws(data, pos):
    n = len(data)
    while pos < n:
        c = data[pos]
        if c in WS:
            pos += 1
        elif c == 0x25:  # '%' comment
            while pos < n and data[pos] not in b"\r\n":
                pos += 1
        else:
            break
    return pos


def _read_token(data, pos):
    """Read one bare token (number / operator / keyword)."""
    n = len(data)
    start = pos
    while pos < n and data[pos] not in WS and data[pos] not in DELIMS:
        pos += 1
    return data[start:pos], pos


def _parse_literal_string(data, pos):
    assert data[pos:pos + 1] == b"("
    pos += 1
    depth = 0
    out = bytearray()
    n = len(data)
    escapes = {0x6E: 10, 0x72: 13, 0x74: 9, 0x62: 8, 0x66: 12, 0x28: 40, 0x29: 41, 0x5C: 92}
    while pos < n:
        c = data[pos]
        if c == 0x5C:  # backslash
            pos += 1
            if pos >= n:
                break
            e = data[pos]
            if e in escapes:
                out.append(escapes[e])
                pos += 1
            elif 0x30 <= e <= 0x37:
                digits = bytearray()
                while pos < n and len(digits) < 3 and 0x30 <= data[pos] <= 0x37:
                    digits.append(data[pos])
                    pos += 1
                out.append(int(digits, 8) & 0xFF)
            elif e in (0x0D, 0x0A):  # line continuation
                if e == 0x0D and pos + 1 < n and data[pos + 1] == 0x0A:
                    pos += 1
                pos += 1
            else:
                out.append(e)
                pos += 1
        elif c == 0x28:
            depth += 1
            out.append(c)
            pos += 1
        elif c == 0x29:
            if depth == 0:
                pos += 1
                break
            depth -= 1
            out.append(c)
            pos += 1
        else:
            out.append(c)
            pos += 1
    return bytes(out), pos


def _parse_hex_string(data, pos):
    end = data.find(b">", pos)
    if end < 0:
        return b"", len(data)
    body = re.sub(rb"[\s\x00]", b"", data[pos + 1:end])
    if len(body) % 2:
        body += b"0"
    try:
        return binascii.unhexlify(body), end + 1
    except (binascii.Error, ValueError):
        return b"", end + 1


def _parse_name(data, pos):
    assert data[pos:pos + 1] == b"/"
    pos += 1
    start = pos
    n = len(data)
    while pos < n and data[pos] not in WS and data[pos] not in DELIMS:
        pos += 1
    raw = data[start:pos]
    if b"#" in raw:
        out = bytearray()
        i = 0
        while i < len(raw):
            if raw[i] == 0x23 and i + 2 < len(raw) + 1:
                try:
                    out.append(int(raw[i + 1:i + 3], 16))
                    i += 3
                    continue
                except ValueError:
                    out.append(raw[i])
                    i += 1
            else:
                out.append(raw[i])
                i += 1
        raw = bytes(out)
    return PName(raw.decode("latin-1")), pos


def parse_value(data, pos):
    """Parse one PDF object starting at ``pos``; return ``(value, next_pos)``."""
    pos = _skip_ws(data, pos)
    if pos >= len(data):
        return None, pos
    c = data[pos]
    if c == 0x2F:  # '/'
        return _parse_name(data, pos)
    if c == 0x28:  # '('
        return _parse_literal_string(data, pos)
    if c == 0x3C:  # '<'
        if data[pos:pos + 2] == b"<<":
            return _parse_dict(data, pos)
        return _parse_hex_string(data, pos)
    if c == 0x5B:  # '['
        pos += 1
        arr = []
        while True:
            pos = _skip_ws(data, pos)
            if pos >= len(data) or data[pos:pos + 1] == b"]":
                pos += 1
                return arr, pos
            val, new = parse_value(data, pos)
            if new <= pos:
                return arr, len(data)
            arr.append(val)
            pos = new
    tok, nxt = _read_token(data, pos)
    if not tok:
        return None, pos + 1
    if tok == b"true":
        return True, nxt
    if tok == b"false":
        return False, nxt
    if tok == b"null":
        return None, nxt
    if INT_RE.match(tok):
        num = int(tok)
        # possible indirect reference: "12 0 R"
        p2 = _skip_ws(data, nxt)
        m = re.match(rb"(\d{1,5})\s+R(?![A-Za-z])", data[p2:p2 + 24])
        if m:
            return Ref(num, int(m.group(1))), p2 + m.end()
        return num, nxt
    if NUM_RE.match(tok):
        try:
            return float(tok), nxt
        except ValueError:
            return 0.0, nxt
    return PName(tok.decode("latin-1")), nxt


def _parse_dict(data, pos):
    assert data[pos:pos + 2] == b"<<"
    pos += 2
    out = {}
    while True:
        pos = _skip_ws(data, pos)
        if pos >= len(data):
            return out, pos
        if data[pos:pos + 2] == b">>":
            return out, pos + 2
        key, pos = parse_value(data, pos)
        if not isinstance(key, str):
            # malformed dictionary; skip one byte to make progress
            pos += 1
            continue
        val, new = parse_value(data, pos)
        if new <= pos:
            return out, len(data)
        out[str(key)] = val
        pos = new


def resolve(objs, value, depth=0):
    """Follow indirect references (bounded, cycle safe)."""
    while isinstance(value, Ref) and depth < 32:
        value = objs.get(value.num)
        depth += 1
    return value


def resolve_deep(objs, value, depth=0):
    """Resolve refs inside arrays/dicts one level down (enough for /Filter)."""
    value = resolve(objs, value)
    if depth > 6:
        return value
    if isinstance(value, list):
        return [resolve_deep(objs, v, depth + 1) for v in value]
    if isinstance(value, dict):
        return {k: resolve_deep(objs, v, depth + 1) for k, v in value.items()}
    return value


# --------------------------------------------------------------------------
# stream decoding
# --------------------------------------------------------------------------


def _flate(raw):
    for wbits in (15, -15, 47):
        try:
            return zlib.decompress(raw, wbits)
        except zlib.error:
            continue
    try:  # tolerate trailing garbage / truncated tails
        d = zlib.decompressobj()
        out = d.decompress(raw)
        return out
    except zlib.error:
        return None


def _predictor(data, parms):
    if not isinstance(parms, dict):
        return data
    pred = parms.get("Predictor", 1)
    if not isinstance(pred, int) or pred < 10:
        return data
    colors = parms.get("Colors", 1) or 1
    bpc = parms.get("BitsPerComponent", 8) or 8
    columns = parms.get("Columns", 1) or 1
    bpp = max(1, (colors * bpc + 7) // 8)
    row_len = (colors * bpc * columns + 7) // 8
    out = bytearray()
    prev = bytearray(row_len)
    i = 0
    while i + row_len < len(data):
        ft = data[i]
        row = bytearray(data[i + 1:i + 1 + row_len])
        i += row_len + 1
        if ft == 1:
            for j in range(bpp, row_len):
                row[j] = (row[j] + row[j - bpp]) & 0xFF
        elif ft == 2:
            for j in range(row_len):
                row[j] = (row[j] + prev[j]) & 0xFF
        elif ft == 3:
            for j in range(row_len):
                left = row[j - bpp] if j >= bpp else 0
                row[j] = (row[j] + ((left + prev[j]) >> 1)) & 0xFF
        elif ft == 4:
            for j in range(row_len):
                a = row[j - bpp] if j >= bpp else 0
                b = prev[j]
                c = prev[j - bpp] if j >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                row[j] = (row[j] + pr) & 0xFF
        out.extend(row)
        prev = row
    return bytes(out)


def decode_stream(objs, sdict, raw):
    """Apply the filter chain of ``sdict`` to ``raw``; ``None`` if unsupported."""
    filters = resolve(objs, sdict.get("Filter")) if isinstance(sdict, dict) else None
    parms = resolve(objs, sdict.get("DecodeParms")) if isinstance(sdict, dict) else None
    if filters is None:
        return raw
    if not isinstance(filters, list):
        filters = [filters]
    if not isinstance(parms, list):
        parms = [parms] * len(filters)
    data = raw
    for i, f in enumerate(filters):
        f = resolve(objs, f)
        pm = resolve(objs, parms[i]) if i < len(parms) else None
        if f in ("FlateDecode", "Fl"):
            data = _flate(data)
            if data is None:
                return None
            data = _predictor(data, pm)
        elif f in ("ASCIIHexDecode", "AHx"):
            body = re.sub(rb"[^0-9A-Fa-f]", b"", data.split(b">")[0])
            if len(body) % 2:
                body += b"0"
            try:
                data = binascii.unhexlify(body)
            except (binascii.Error, ValueError):
                return None
        elif f in ("ASCII85Decode", "A85"):
            body = data.strip()
            if body.startswith(b"<~"):
                body = body[2:]
            body = body.split(b"~>")[0]
            try:
                data = base64.a85decode(body, adobe=False)
            except (ValueError, TypeError):
                return None
        elif f in ("RunLengthDecode", "RL"):
            out = bytearray()
            i = 0
            while i < len(data):
                ln = data[i]
                if ln == 128:
                    break
                if ln < 128:
                    out.extend(data[i + 1:i + 2 + ln])
                    i += ln + 2
                else:
                    out.extend(data[i + 1:i + 2] * (257 - ln))
                    i += 2
            data = bytes(out)
        else:
            return None
    return data


def _stream_bytes(data, body_start, sdict, objs):
    """Return the raw (still filtered) bytes of a stream object."""
    pos = _skip_ws(data, body_start)
    if data[pos:pos + 6] != b"stream":
        return None, body_start
    pos += 6
    if data[pos:pos + 2] == b"\r\n":
        pos += 2
    elif data[pos:pos + 1] in (b"\n", b"\r"):
        pos += 1
    length = sdict.get("Length") if isinstance(sdict, dict) else None
    end = None
    if isinstance(length, int) and length >= 0:
        cand = data[pos + length:pos + length + 24]
        if b"endstream" in cand and cand.strip().startswith(b"endstream"):
            end = pos + length
    if end is None:
        e = data.find(b"endstream", pos)
        end = len(data) if e < 0 else e
        while end > pos and data[end - 1:end] in (b"\n", b"\r"):
            end -= 1
    return data[pos:end], pos


# --------------------------------------------------------------------------
# document loading
# --------------------------------------------------------------------------


class Document:
    """A parsed PDF: indirect objects, page list and per-page resources."""

    def __init__(self, data):
        self.data = data
        self.objs = {}
        self.encrypted = b"/Encrypt" in data
        self.version = (re.match(rb"%PDF-(\d+\.\d+)", data) or [None, b"?"])[1]
        self.warnings = []
        self._scan_objects()
        self._expand_object_streams()
        self.pages = self._collect_pages()

    # -- object table ------------------------------------------------------
    def _scan_objects(self):
        for m in OBJ_HDR.finditer(self.data):
            num = int(m.group(1))
            pos = _skip_ws(self.data, m.end())
            try:
                val, nxt = parse_value(self.data, pos)
            except Exception:  # noqa: BLE001 - malformed object, keep going
                continue
            sdict = val if isinstance(val, dict) else None
            if sdict is not None:
                p = _skip_ws(self.data, nxt)
                if self.data[p:p + 6] == b"stream":
                    raw, _ = _stream_bytes(self.data, nxt, sdict, self.objs)
                    if raw is not None:
                        self.objs[num] = sdict
                        self._raw_streams = getattr(self, "_raw_streams", {})
                        self._raw_streams[num] = raw
                        continue
            self.objs[num] = val

    def _expand_object_streams(self):
        raw_streams = getattr(self, "_raw_streams", {})
        added = 0
        for num, sdict in list(self.objs.items()):
            if not isinstance(sdict, dict):
                continue
            if resolve(self.objs, sdict.get("Type")) != "ObjStm":
                continue
            raw = raw_streams.get(num)
            if raw is None:
                continue
            body = decode_stream(self.objs, sdict, raw)
            if body is None:
                self.warnings.append("ObjStm %d could not be decoded" % num)
                continue
            count = resolve(self.objs, sdict.get("N")) or 0
            first = resolve(self.objs, sdict.get("First")) or 0
            header = body[:first]
            nums = [int(x) for x in re.findall(rb"\d+", header)]
            pairs = list(zip(nums[0::2], nums[1::2]))[:count]
            for objnum, off in pairs:
                try:
                    val, _ = parse_value(body, first + off)
                except Exception:  # noqa: BLE001
                    continue
                if objnum not in self.objs:
                    self.objs[objnum] = val
                    added += 1
        if added:
            self.warnings.append("expanded %d object(s) from object streams" % added)

    def stream(self, ref_or_dict):
        """Decoded bytes of a stream object, or ``None``."""
        if isinstance(ref_or_dict, Ref):
            num = ref_or_dict.num
            sdict = self.objs.get(num)
        else:
            num = None
            sdict = ref_or_dict
        if not isinstance(sdict, dict):
            return None
        raw = getattr(self, "_raw_streams", {}).get(num) if num is not None else None
        if raw is None:
            # object parsed without a stream (should not happen); re-read
            return None
        return decode_stream(self.objs, sdict, raw)

    # -- page tree ---------------------------------------------------------
    def _collect_pages(self):
        root = None
        for obj in self.objs.values():
            if isinstance(obj, dict) and resolve(self.objs, obj.get("Type")) == "Catalog":
                root = obj.get("Pages")
                break
        pages = []
        if root is not None:
            seen = set()

            def walk(node_ref, inherited):
                node = resolve(self.objs, node_ref)
                if not isinstance(node, dict):
                    return
                key = node_ref.num if isinstance(node_ref, Ref) else id(node)
                if key in seen:
                    return
                seen.add(key)
                inh = dict(inherited)
                for attr in ("MediaBox", "CropBox", "Rotate", "Resources"):
                    if attr in node:
                        inh[attr] = node[attr]
                kids = resolve(self.objs, node.get("Kids"))
                ntype = resolve(self.objs, node.get("Type"))
                if ntype == "Pages" or (kids is not None and ntype != "Page"):
                    for kid in kids or []:
                        walk(kid, inh)
                else:
                    pages.append((node_ref, node, inh))

            walk(root, {})
        if not pages:  # fallback: every /Type /Page, in object-number order
            self.warnings.append("page tree unavailable; falling back to object order")
            for num in sorted(self.objs):
                obj = self.objs[num]
                if isinstance(obj, dict) and resolve(self.objs, obj.get("Type")) == "Page":
                    pages.append((Ref(num), obj, {}))
        return pages

    def page_content(self, page_dict):
        contents = resolve_deep(self.objs, page_dict.get("Contents"))
        chunks = []
        if isinstance(contents, list):
            for c in contents:
                data = self.stream(c)
                if data:
                    chunks.append(data)
        elif contents is not None:
            data = self.stream(page_dict.get("Contents"))
            if data:
                chunks.append(data)
        return b"\n".join(chunks)

    def page_resources(self, page_dict, inherited):
        return resolve(self.objs, page_dict.get("Resources", inherited.get("Resources"))) or {}


# --------------------------------------------------------------------------
# fonts
# --------------------------------------------------------------------------

# Glyph names that show up in /Differences of math fonts and in WinAnsi
# fallbacks.  Keeping the widely used ones avoids romanising Greek symbols.
GLYPHS = {
    "space": " ", "exclam": "!", "quotedbl": '"', "numbersign": "#", "dollar": "$",
    "percent": "%", "ampersand": "&", "quotesingle": "'", "parenleft": "(",
    "parenright": ")", "asterisk": "*", "plus": "+", "comma": ",", "hyphen": "-",
    "minus": "\u2212", "period": ".", "slash": "/", "zero": "0", "one": "1",
    "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7",
    "eight": "8", "nine": "9", "colon": ":", "semicolon": ";", "less": "<",
    "equal": "=", "greater": ">", "question": "?", "at": "@", "bracketleft": "[",
    "backslash": "\\", "bracketright": "]", "asciicircum": "^", "underscore": "_",
    "grave": "`", "braceleft": "{", "bar": "|", "braceright": "}", "asciitilde": "~",
    "endash": "\u2013", "emdash": "\u2014", "quoteleft": "\u2018", "quoteright": "\u2019",
    "quotedblleft": "\u201c", "quotedblright": "\u201d", "bullet": "\u2022",
    "dagger": "\u2020", "daggerdbl": "\u2021", "ellipsis": "\u2026",
    "perthousand": "\u2030", "guillemotleft": "\u00ab", "guillemotright": "\u00bb",
    "degree": "\u00b0", "plusminus": "\u00b1", "multiply": "\u00d7", "divide": "\u00f7",
    "mu": "\u00b5", "micro": "\u00b5", "periodcentered": "\u00b7", "section": "\u00a7",
    "paragraph": "\u00b6", "copyright": "\u00a9", "registered": "\u00ae",
    "trademark": "\u2122", "fi": "\ufb01", "fl": "\ufb02", "ff": "\ufb00",
    "ffi": "\ufb03", "ffl": "\ufb04", "dotlessi": "\u0131", "germandbls": "\u00df",
    "Alpha": "\u0391", "Beta": "\u0392", "Gamma": "\u0393", "Delta": "\u0394",
    "Epsilon": "\u0395", "Zeta": "\u0396", "Eta": "\u0397", "Theta": "\u0398",
    "Iota": "\u0399", "Kappa": "\u039a", "Lambda": "\u039b", "Mu": "\u039c",
    "Nu": "\u039d", "Xi": "\u039e", "Omicron": "\u039f", "Pi": "\u03a0",
    "Rho": "\u03a1", "Sigma": "\u03a3", "Tau": "\u03a4", "Upsilon": "\u03a5",
    "Phi": "\u03a6", "Chi": "\u03a7", "Psi": "\u03a8", "Omega": "\u03a9",
    "alpha": "\u03b1", "beta": "\u03b2", "gamma": "\u03b3", "delta": "\u03b4",
    "epsilon": "\u03b5", "zeta": "\u03b6", "eta": "\u03b7", "theta": "\u03b8",
    "iota": "\u03b9", "kappa": "\u03ba", "lambda": "\u03bb", "nu": "\u03bd",
    "xi": "\u03be", "omicron": "\u03bf", "pi": "\u03c0", "rho": "\u03c1",
    "sigma": "\u03c3", "sigma1": "\u03c2", "tau": "\u03c4", "upsilon": "\u03c5",
    "phi": "\u03c6", "chi": "\u03c7", "psi": "\u03c8", "omega": "\u03c9",
    "infinity": "\u221e", "lessequal": "\u2264", "greaterequal": "\u2265",
    "notequal": "\u2260", "approxequal": "\u2248", "arrowright": "\u2192",
    "arrowleft": "\u2190", "arrowboth": "\u2194", "partialdiff": "\u2202",
    "summation": "\u2211", "product": "\u220f", "radical": "\u221a",
    "integral": "\u222b", "approxequal": "\u2248", "element": "\u2208",
    "nbspace": "\u00a0", "sfthyphen": "\u00ad",
}


def _cmap_unicode(dst_hex):
    """Decode the destination of a bfchar/bfrange entry (UTF-16BE hex)."""
    try:
        raw = binascii.unhexlify(dst_hex)
    except (binascii.Error, ValueError):
        return None
    if len(raw) % 2:
        raw = b"\x00" + raw
    try:
        return raw.decode("utf-16-be", "replace")
    except Exception:  # noqa: BLE001
        return None


def parse_tounicode(stream_text):
    """Parse a ToUnicode CMap into ``(mapping, code_bytes)``."""
    mapping = {}
    nbytes = 2
    txt = stream_text
    for block in re.findall(r"beginbfchar(.*?)endbfchar", txt, re.S):
        for src, dst in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block):
            nbytes = max(1, len(src) // 2)
            val = _cmap_unicode(dst)
            if val is not None:
                mapping[int(src, 16)] = val
    for block in re.findall(r"beginbfrange(.*?)endbfrange", txt, re.S):
        for lo, hi, dst in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block):
            nbytes = max(1, len(lo) // 2)
            base = _cmap_unicode(dst)
            if base is None:
                continue
            a, b = int(lo, 16), int(hi, 16)
            if b - a > 65535:
                continue
            for k in range(a, b + 1):
                mapping[k] = base[:-1] + chr(ord(base[-1]) + (k - a)) if base else ""
        for lo, hi, arr in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*\[(.*?)\]", block, re.S):
            nbytes = max(1, len(lo) // 2)
            a = int(lo, 16)
            for k, dst in enumerate(re.findall(r"<([0-9A-Fa-f]+)>", arr)):
                val = _cmap_unicode(dst)
                if val is not None:
                    mapping[a + k] = val
    return mapping, nbytes


class FontDecoder:
    """Maps show-string bytes to Unicode and to an em-width estimate."""

    def __init__(self, doc, font_dict, name="?"):
        self.name = name
        self.mapping = {}
        self.nbytes = 1
        self.widths = {}
        self.default_width = 500.0
        self.missing = 0
        fdict = font_dict if isinstance(font_dict, dict) else {}
        subtype = resolve(doc.objs, fdict.get("Subtype"))
        self.composite = subtype == "Type0"
        tu = fdict.get("ToUnicode")
        raw = doc.stream(tu) if tu is not None else None
        if raw:
            text = raw.decode("latin-1", "replace")
            self.mapping, self.nbytes = parse_tounicode(text)
        elif self.composite:
            self.nbytes = 2
        if not self.composite:
            self.nbytes = 1
            enc = resolve(doc.objs, fdict.get("Encoding"))
            base = enc if isinstance(enc, str) else None
            self.base = "cp1252"
            if isinstance(enc, dict):
                base = resolve(doc.objs, enc.get("BaseEncoding"))
                diffs = resolve(doc.objs, enc.get("Differences")) or []
                code = 0
                for item in diffs if isinstance(diffs, list) else []:
                    item = resolve(doc.objs, item)
                    if isinstance(item, int):
                        code = item
                    elif isinstance(item, str):
                        g = GLYPHS.get(str(item))
                        if g is not None:
                            self.mapping[code] = g
                        code += 1
            if base in ("MacRomanEncoding",):
                self.base = "mac_roman"
        widths = resolve(doc.objs, fdict.get("Widths"))
        first = resolve(doc.objs, fdict.get("FirstChar")) or 0
        if isinstance(widths, list) and widths:
            for i, w in enumerate(widths):
                w = resolve(doc.objs, w)
                if isinstance(w, (int, float)):
                    self.widths[first + i] = float(w)
        desc = resolve(doc.objs, fdict.get("FontDescriptor"))
        if isinstance(desc, dict):
            mw = resolve(doc.objs, desc.get("MissingWidth"))
            if isinstance(mw, (int, float)) and mw:
                self.default_width = float(mw)

    def decode(self, raw):
        """Return ``(text, advance_in_em)`` for a PDF string."""
        if self.nbytes == 2:
            codes = [int.from_bytes(raw[i:i + 2], "big") for i in range(0, len(raw) - 1, 2)]
        else:
            codes = list(raw)
        out = []
        adv = 0.0
        for code in codes:
            ch = self.mapping.get(code)
            if ch is None:
                if self.nbytes == 2:
                    ch = REPLACEMENT
                    self.missing += 1
                else:
                    try:
                        ch = bytes([code]).decode(self.base, "replace")
                    except (LookupError, UnicodeDecodeError):
                        ch = REPLACEMENT
                    if ch == REPLACEMENT:
                        self.missing += 1
            out.append(ch)
            w = self.widths.get(code)
            adv += (w / 1000.0) if w is not None else (self.default_width / 1000.0)
        return "".join(out), adv


# --------------------------------------------------------------------------
# content stream interpretation
# --------------------------------------------------------------------------


def _mul(m, n):
    """Multiply two PDF 6-element matrices: m × n."""
    a, b, c, d, e, f = m
    A, B, C, D, E, F = n
    return [a * A + b * C, a * B + b * D,
            c * A + d * C, c * B + d * D,
            e * A + f * C + E, e * B + f * D + F]


def _apply(m, x, y):
    a, b, c, d, e, f = m
    return a * x + c * y + e, b * x + d * y + f


IDENTITY = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]


def iter_ops(data):
    """Yield ``(operator, operands)`` from a content stream."""
    pos = 0
    stack = []
    n = len(data)
    while True:
        pos = _skip_ws(data, pos)
        if pos >= n:
            return
        c = data[pos]
        if c in b"/([<" or c == 0x2F:
            try:
                val, nxt = parse_value(data, pos)
            except Exception:  # noqa: BLE001
                pos += 1
                continue
            if nxt <= pos:
                pos += 1
                continue
            stack.append(val)
            pos = nxt
            continue
        tok, nxt = _read_token(data, pos)
        if not tok:
            pos += 1
            continue
        pos = nxt
        if INT_RE.match(tok):
            stack.append(int(tok))
            continue
        if NUM_RE.match(tok):
            stack.append(float(tok))
            continue
        if tok in (b"true", b"false", b"null"):
            stack.append(tok == b"true")
            continue
        op = tok.decode("latin-1")
        if op == "BI":  # inline image: skip the binary payload up to EI
            id_pos = data.find(b"ID", pos)
            if id_pos < 0:
                return
            m = re.search(rb"\sEI(?=[\s]|$)", data[id_pos + 3:])
            pos = (id_pos + 3 + m.end()) if m else n
            stack = []
            continue
        yield op, stack
        stack = []


def _num(x, default=0.0):
    return float(x) if isinstance(x, (int, float)) else default


def extract_page(doc, page_no, page_ref, page_dict, inherited):
    """Interpret one page's content stream into spans / rules / rects / images."""
    box = resolve(doc.objs, page_dict.get("CropBox") or page_dict.get("MediaBox")
                  or inherited.get("CropBox") or inherited.get("MediaBox"))
    if isinstance(box, list) and len(box) == 4:
        vals = [resolve(doc.objs, v) for v in box]
        try:
            x0, y0, x1, y1 = [float(v) for v in vals]
            width, height = abs(x1 - x0), abs(y1 - y0)
            ox, oy = min(x0, x1), min(y0, y1)
        except (TypeError, ValueError):
            width, height, ox, oy = 612.0, 792.0, 0.0, 0.0
    else:
        width, height, ox, oy = 612.0, 792.0, 0.0, 0.0
    rotate = resolve(doc.objs, page_dict.get("Rotate", inherited.get("Rotate"))) or 0
    try:
        rotate = int(rotate) % 360
    except (TypeError, ValueError):
        rotate = 0

    res = doc.page_resources(page_dict, inherited)
    fonts = resolve(doc.objs, res.get("Font")) or {}
    xobjects = resolve(doc.objs, res.get("XObject")) or {}
    content = doc.page_content(page_dict)
    page = {
        "page": page_no, "width": round(width, 2), "height": round(height, 2),
        "rotate": rotate, "spans": [], "rules": [], "rects": [], "images": [],
        "fonts": [], "warnings": [], "content_bytes": len(content),
    }
    if not content:
        return page

    decoders = {}

    def decoder(name):
        if name in decoders:
            return decoders[name]
        fref = resolve(doc.objs, fonts.get(name)) if isinstance(fonts, dict) else None
        dec = FontDecoder(doc, fref if isinstance(fref, dict) else {}, str(name))
        decoders[name] = dec
        page["fonts"].append({"name": str(name), "composite": dec.composite,
                              "has_tounicode": bool(dec.mapping), "base": getattr(dec, "base", "identity")})
        return dec

    ctm = list(IDENTITY)
    gstack = []
    tm = list(IDENTITY)
    tlm = list(IDENTITY)
    font = None
    size = 0.0
    leading = 0.0
    char_sp = 0.0
    word_sp = 0.0
    hscale = 1.0
    rise = 0.0

    def show(raw):
        nonlocal tm
        dec = decoder(font)
        text, adv = dec.decode(raw)
        if not text:
            return
        x, y = _apply(_mul(tm, ctm), 0.0, rise)
        w = adv * size * hscale + char_sp * max(0, len(text) - 1) + word_sp * text.count(" ")
        if text.strip():
            page["spans"].append({
                "x": round(x, 2), "y": round(y, 2), "size": round(size, 2),
                "w": round(max(w, size * 0.3), 2), "font": str(font), "text": text,
            })
        tm = _mul([1, 0, 0, 1, (adv * size * hscale + char_sp * max(0, len(text) - 1)
                                + word_sp * text.count(" ")), 0], tm)

    for op, args in iter_ops(content):
        try:
            if op == "q":
                gstack.append((list(ctm), font, size, leading, char_sp, word_sp, hscale, rise))
            elif op == "Q":
                if gstack:
                    ctm, font, size, leading, char_sp, word_sp, hscale, rise = gstack.pop()
            elif op == "cm":
                if len(args) >= 6:
                    ctm = _mul([_num(a) for a in args[:6]], ctm)
            elif op == "BT":
                tm = list(IDENTITY)
                tlm = list(IDENTITY)
            elif op == "Tf":
                if len(args) >= 2:
                    font, size = str(args[0]), _num(args[1])
            elif op == "TL":
                if args:
                    leading = _num(args[0])
            elif op == "Tc":
                if args:
                    char_sp = _num(args[0])
            elif op == "Tw":
                if args:
                    word_sp = _num(args[0])
            elif op == "Tz":
                if args:
                    hscale = _num(args[0], 100.0) / 100.0
            elif op == "Ts":
                if args:
                    rise = _num(args[0])
            elif op == "Td":
                if len(args) >= 2:
                    tlm = _mul([1, 0, 0, 1, _num(args[0]), _num(args[1])], tlm)
                    tm = list(tlm)
            elif op == "TD":
                if len(args) >= 2:
                    leading = -_num(args[1])
                    tlm = _mul([1, 0, 0, 1, _num(args[0]), _num(args[1])], tlm)
                    tm = list(tlm)
            elif op == "Tm":
                if len(args) >= 6:
                    tlm = [_num(a) for a in args[:6]]
                    tm = list(tlm)
            elif op == "T*":
                tlm = _mul([1, 0, 0, 1, 0, -leading], tlm)
                tm = list(tlm)
            elif op == "Tj":
                if args and isinstance(args[-1], bytes):
                    show(args[-1])
            elif op == "TJ":
                if args and isinstance(args[-1], list):
                    for item in args[-1]:
                        if isinstance(item, bytes):
                            show(item)
                        elif isinstance(item, (int, float)):
                            shift = -_num(item) / 1000.0 * size * hscale
                            if -item >= 180 and not page["spans"]:
                                pass
                            elif -item >= 180:
                                # a wide negative adjustment is how many producers
                                # encode an inter-word space inside TJ
                                tm = _mul([1, 0, 0, 1, shift, 0], tm)
                                if page["spans"] and not page["spans"][-1]["text"].endswith(" "):
                                    page["spans"].append({
                                        "x": round(_apply(_mul(tm, ctm), 0, 0)[0], 2),
                                        "y": round(_apply(_mul(tm, ctm), 0, 0)[1], 2),
                                        "size": round(size, 2), "w": round(shift, 2),
                                        "font": str(font), "text": " ",
                                    })
                            else:
                                tm = _mul([1, 0, 0, 1, shift, 0], tm)
            elif op == "'":
                tlm = _mul([1, 0, 0, 1, 0, -leading], tlm)
                tm = list(tlm)
                if args and isinstance(args[-1], bytes):
                    show(args[-1])
            elif op == '"':
                if len(args) >= 3:
                    word_sp, char_sp = _num(args[0]), _num(args[1])
                tlm = _mul([1, 0, 0, 1, 0, -leading], tlm)
                tm = list(tlm)
                if args and isinstance(args[-1], bytes):
                    show(args[-1])
            elif op in ("m", "l"):
                if len(args) >= 2:
                    p = _apply(ctm, _num(args[0]), _num(args[1]))
                    page.setdefault("_path", []).append(p)
            elif op in ("S", "s"):
                path = page.pop("_path", []) if "s" == op else page.get("_path", [])
                if len(path) >= 2:
                    for i in range(len(path) - 1):
                        (px, py), (qx, qy) = path[i], path[i + 1]
                        if abs(py - qy) < 0.6 or abs(px - qx) < 0.6:
                            page["rules"].append({
                                "x1": round(px, 2), "y1": round(py, 2),
                                "x2": round(qx, 2), "y2": round(qy, 2),
                                "width": round(_num(args[0]) if args else 0.5, 2),
                            })
                page["_path"] = []
            elif op == "re":
                if len(args) >= 4:
                    x, y = _apply(ctm, _num(args[0]), _num(args[1]))
                    w2, h2 = _apply(ctm, _num(args[0]) + _num(args[2]), _num(args[1]) + _num(args[3]))
                    page.setdefault("_rect_pending", []).append(
                        {"x": round(min(x, w2), 2), "y": round(min(y, h2), 2),
                         "w": round(abs(w2 - x), 2), "h": round(abs(h2 - y), 2)})
            elif op in ("f", "F", "f*", "B", "B*", "b", "b*"):
                for r in page.pop("_rect_pending", []):
                    page["rects"].append(r)
                page.get("_path", []).clear()
            elif op == "Do":
                if args:
                    name = str(args[0])
                    xo = resolve(doc.objs, xobjects.get(name)) if isinstance(xobjects, dict) else None
                    if isinstance(xo, dict) and resolve(doc.objs, xo.get("Subtype")) == "Image":
                        corners = [_apply(ctm, 0, 0), _apply(ctm, 1, 0), _apply(ctm, 0, 1), _apply(ctm, 1, 1)]
                        xs = [p[0] for p in corners]
                        ys = [p[1] for p in corners]
                        page["images"].append({
                            "name": name,
                            "x": round(min(xs), 2), "y": round(min(ys), 2),
                            "w": round(max(xs) - min(xs), 2), "h": round(max(ys) - min(ys), 2),
                            "px": resolve(doc.objs, xo.get("Width")),
                            "py": resolve(doc.objs, xo.get("Height")),
                        })
                    else:
                        page["warnings"].append("form/unsupported XObject %s skipped" % name)
        except Exception as exc:  # noqa: BLE001 - one bad operator must not kill the page
            page["warnings"].append("op %s failed: %s" % (op, exc))

    for r in page.get("rects", []):
        # normalise negative dimensions produced by mirrored matrices
        r["x"], r["y"] = round(min(r["x"], r["x"] + r["w"]), 2), round(min(r["y"], r["y"] + r["h"]), 2)
        r["w"], r["h"] = abs(r["w"]), abs(r["h"])
    for key in ("_path", "_rect_pending"):
        page.pop(key, None)

    # page-level normalisation: origin at the lower-left of the CropBox
    if ox or oy:
        for s in page["spans"]:
            s["x"] = round(s["x"] - ox, 2)
            s["y"] = round(s["y"] - oy, 2)
        for r in page["rules"]:
            r["x1"], r["x2"] = round(r["x1"] - ox, 2), round(r["x2"] - ox, 2)
            r["y1"], r["y2"] = round(r["y1"] - oy, 2), round(r["y2"] - oy, 2)
        for r in page["rects"] + page["images"]:
            r["x"], r["y"] = round(r["x"] - ox, 2), round(r["y"] - oy, 2)

    if rotate:
        page.update(_rotate_page(page, rotate, width, height))
    return page


def _rotate_page(page, rotate, width, height):
    """Rewrite coordinates so the page reads upright; swap width/height."""
    if rotate % 180 == 90:
        new_w, new_h = height, width
    else:
        new_w, new_h = width, height
    if rotate == 0:
        return {}
    if rotate == 90:
        def tx(x, y):
            return y, new_h - x
    elif rotate == 180:
        def tx(x, y):
            return new_w - x, new_h - y
    elif rotate == 270:
        def tx(x, y):
            return new_w - y, x
    else:
        return {}
    for s in page["spans"]:
        s["x"], s["y"] = [round(v, 2) for v in tx(s["x"], s["y"])]
    for r in page["rules"]:
        r["x1"], r["y1"] = [round(v, 2) for v in tx(r["x1"], r["y1"])]
        r["x2"], r["y2"] = [round(v, 2) for v in tx(r["x2"], r["y2"])]
    for r in page["rects"] + page["images"]:
        x0, y0 = tx(r["x"], r["y"])
        x1, y1 = tx(r["x"] + r["w"], r["y"] + r["h"])
        r["x"], r["y"] = round(min(x0, x1), 2), round(min(y0, y1), 2)
        r["w"], r["h"] = round(abs(x1 - x0), 2), round(abs(y1 - y0), 2)
    return {"width": round(new_w, 2), "height": round(new_h, 2),
            "rotated_from": rotate}


def extract(pdf_bytes, max_pages=None):
    """Parse a PDF byte string into a ``Document`` plus per-page structures."""
    doc = Document(pdf_bytes)
    pages = []
    for i, (ref, pdict, inherited) in enumerate(doc.pages, 1):
        if max_pages and i > max_pages:
            break
        pages.append(extract_page(doc, i, ref, pdict, inherited))
    return doc, pages


if __name__ == "__main__":  # tiny CLI: print the raw extraction as JSON
    import json
    import sys
    from pathlib import Path

    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    if len(sys.argv) < 2:
        print("usage: pdftext.py FILE.pdf [max_pages]")
        raise SystemExit(2)
    blob = Path(sys.argv[1]).read_bytes()
    doc_, pages_ = extract(blob, int(sys.argv[2]) if len(sys.argv) > 2 else None)
    print(json.dumps({"version": doc_.version.decode("latin-1", "replace"),
                      "encrypted": doc_.encrypted, "warnings": doc_.warnings,
                      "pages": pages_}, ensure_ascii=False, indent=1))
