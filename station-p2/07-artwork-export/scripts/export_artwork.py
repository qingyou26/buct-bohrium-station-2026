#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""export_artwork.py - export a provided figure to a specified format and verify
the real output file, writing preflight.json.

Usage (fixed platform entry point):
    python3 export_artwork.py <requirements.json> <figure_script.py> <output_dir>

The figure script must expose ``make_figure()`` returning a matplotlib Figure
(a PIL.Image is also accepted as a fallback, TIFF/PDF only).  The script reads
the technical requirements, builds the figure, exports the file named by
``file_name`` and then measures the *actual generated file*: readability,
format, physical size, dpi, colour mode, compression, fonts, transparency,
line width, vector content, glyph coverage, clipping and file size.  Every
measurement is written to <output_dir>/preflight.json with required / measured
/ pass for each indicator plus an ``all_pass`` summary.

Exit codes:
    0  export finished and preflight.json written (read preflight["all_pass"])
    1  fatal: no artwork and/or no preflight could be produced
    2  with --strict only: preflight written but not all checks passed

No claims are made about rendering in external software unless a renderer
(Ghostscript) was actually run; see preflight["limitations"].
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import importlib.util
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
import traceback
import warnings
import zlib
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

sys.dont_write_bytecode = True

TOOL_NAME = "export_artwork.py"
TOOL_VERSION = "1.0.0"
PREFLIGHT_SCHEMA = "preflight/1.0"
SUPPORTED_FORMATS = ("TIFF", "PDF", "EPS")
FORMAT_EXT = {"TIFF": ".tiff", "PDF": ".pdf", "EPS": ".eps"}
EXT_FORMAT = {
    ".tif": "TIFF", ".tiff": "TIFF", ".pdf": "PDF", ".eps": "EPS",
    ".ps": "EPS", ".epsi": "EPS",
}

# ---------------------------------------------------------------------------
# requirement field vocabulary
# ---------------------------------------------------------------------------

ALIASES = {
    "file_name": ["file_name", "filename", "file", "output_file", "outputfile",
                  "output_filename", "name", "figure_name", "文件名", "文件名称"],
    "format": ["format", "file_format", "fileformat", "output_format",
               "target_format", "type", "extension", "ext", "格式"],
    "width_mm": ["width_mm", "widthmm", "width_millimeters", "width_millimetres",
                 "figure_width_mm", "physical_width_mm", "image_width_mm", "w_mm"],
    "height_mm": ["height_mm", "heightmm", "height_millimeters",
                  "height_millimetres", "figure_height_mm", "physical_height_mm",
                  "image_height_mm", "h_mm"],
    "width_in": ["width_in", "width_inch", "width_inches", "figure_width_in",
                 "physical_width_in", "width_inch"],
    "height_in": ["height_in", "height_inch", "height_inches", "figure_height_in",
                  "physical_height_in"],
    "width_cm": ["width_cm", "width_cm_", "figure_width_cm", "physical_width_cm",
                 "width_centimeters", "width_centimetres"],
    "height_cm": ["height_cm", "figure_height_cm", "physical_height_cm",
                  "height_centimeters", "height_centimetres"],
    "width_px": ["width_px", "width_pixels", "image_width_px", "figure_width_px",
                 "width_pixel"],
    "height_px": ["height_px", "height_pixels", "image_height_px",
                  "figure_height_px", "height_pixel"],
    "width": ["width", "figure_width", "physical_width", "image_width", "w"],
    "height": ["height", "figure_height", "physical_height", "image_height", "h"],
    "generic_unit": ["unit", "units", "size_unit", "size_units", "length_unit",
                     "length_units", "dimension_unit", "dimension_units",
                     "figure_size_unit", "physical_size_unit", "page_unit"],
    "dpi": ["dpi", "dpi_x", "dpi_y", "resolution", "resolution_dpi", "image_dpi",
            "output_dpi", "render_dpi", "pixels_per_inch", "min_dpi", "minimum_dpi",
            "dpi_min", "min_resolution", "minimum_resolution", "minresolution",
            "分辨率"],
    "color_mode": ["color_mode", "colour_mode", "color", "colour", "color_space",
                   "colour_space", "colorspace", "colourspace", "color_model",
                   "mode", "image_mode", "output_color_mode", "色彩模式", "颜色模式"],
    "compression": ["compression", "compression_type", "compression_method",
                    "compress", "tiff_compression", "output_compression", "压缩方式", "压缩"],
    "font_family": ["font_family", "font", "font_name", "fontname", "family",
                    "typeface", "text_font", "main_font", "字体"],
    "font_type": ["font_type", "fonttype", "font_embed_type", "embed_font_type"],
    "embed_fonts": ["embed_fonts", "embed_font", "fonts_embedded", "embedded_fonts",
                    "font_embedding", "font_embed", "embed_fontfiles", "字体嵌入"],
    "transparent": ["transparent", "transparency", "transparent_background",
                    "transparent_bg", "background_transparent", "alpha_mode",
                    "alpha", "透明", "透明度"],
    "background": ["background", "background_color", "bg_color", "bgcolor",
                   "background_colour", "backgroundcolor", "背景色"],
    "line_width_pt": ["line_width_pt", "linewidth_pt", "stroke_width_pt",
                      "stroke_width", "axes_linewidth", "axes_line_width",
                      "plot_linewidth", "plot_line_width", "line_width",
                      "linewidth", "线宽"],
    "line_width_mm": ["line_width_mm", "linewidth_mm", "stroke_width_mm"],
    "min_line_width_pt": ["min_line_width_pt", "minimum_line_width_pt",
                          "min_linewidth_pt", "min_line_width", "minimum_line_width",
                          "min_linewidth", "minimum_linewidth", "line_width_min",
                          "linewidth_min", "line_width_min_pt"],
    "min_line_width_mm": ["min_line_width_mm", "minimum_line_width_mm",
                          "min_linewidth_mm", "line_width_min_mm"],
    "max_line_width_pt": ["max_line_width_pt", "maximum_line_width_pt",
                          "max_linewidth_pt", "max_line_width", "maximum_line_width",
                          "max_linewidth", "maximum_linewidth", "line_width_max",
                          "linewidth_max", "line_width_max_pt"],
    "max_line_width_mm": ["max_line_width_mm", "maximum_line_width_mm",
                          "max_linewidth_mm", "line_width_max_mm"],
    "line_width_exact": ["line_width_exact", "linewidth_exact", "exact_line_width",
                         "exact_linewidth"],
    "line_width_semantics": ["line_width_semantics", "line_width_mode",
                             "linewidth_mode", "line_width_rule"],
    "max_file_size_bytes": ["max_file_size_bytes", "maximum_file_size_bytes",
                            "max_size_bytes", "max_byte_size", "file_size_max_bytes"],
    "max_file_size_kb": ["max_file_size_kb", "maximum_file_size_kb", "max_file_size_k",
                         "max_kb", "max_size_kb", "file_size_max_kb",
                         "file_size_limit_kb", "max_file_size_kbytes"],
    "max_file_size_mb": ["max_file_size_mb", "maximum_file_size_mb", "max_file_size_m",
                         "max_mb", "max_size_mb", "file_size_max_mb",
                         "file_size_limit_mb", "max_file_size_mbytes"],
    "max_file_size_generic": ["max_file_size", "maximum_file_size", "max_size",
                              "max_filesize", "file_size_limit", "file_size_max",
                              "size_limit", "max_allowed_size", "file_size",
                              "filesize", "file_size_maximum", "文件大小限制"],
    "file_size_unit": ["file_size_unit", "filesize_unit", "max_file_size_unit",
                       "max_size_unit", "file_unit"],
    "vector": ["vector", "keep_vector", "preserve_vector", "retain_vector",
               "vector_output", "vector_graphics", "export_vector", "矢量"],
    "size_tolerance_mm": ["size_tolerance_mm", "physical_size_tolerance_mm",
                          "tolerance_mm", "dimension_tolerance_mm", "size_tolerance"],
    "dpi_tolerance": ["dpi_tolerance", "resolution_tolerance"],
    "rasterize": ["rasterize", "rasterized", "flatten", "flatten_output"],
}

# keys that configure the export but are not themselves graded indicators
METADATA_KEYS = {
    "caseid", "id", "title", "description", "notes", "note", "comment", "version",
    "schema", "schemaversion", "source", "figurescript", "input", "outputcontract",
    "metadata", "author", "subject", "keywords", "task", "createdby", "license",
    "reference", "requirements", "output", "outputs",
}

SIZE_SPEC_KEYS = {
    "physicalsize", "figuresize", "imagesize", "size", "dimensions", "dimension",
    "figsize", "pagesize", "sizemm", "sizein", "sizecm", "sizepx",
}
SIZE_SPEC_PREFIXES = ("physicalsize", "figuresize", "imagesize", "size")

_UNIT_FACTORS = {
    "mm": 1.0, "millimeter": 1.0, "millimetre": 1.0, "millimeters": 1.0,
    "millimetres": 1.0, "cm": 10.0, "centimeter": 10.0, "centimetre": 10.0,
    "centimeters": 10.0, "centimetres": 10.0, "in": 25.4, "inch": 25.4,
    "inches": 25.4, "pt": 25.4 / 72.0, "point": 25.4 / 72.0, "points": 25.4 / 72.0,
    "px": None, "pixel": None, "pixels": None,
}
_FILESIZE_FACTORS = {
    "b": 1.0, "byte": 1.0, "bytes": 1.0, "kb": 1024.0, "k": 1024.0,
    "kib": 1024.0, "kbyte": 1024.0, "kbytes": 1024.0, "mb": 1024.0 ** 2,
    "m": 1024.0 ** 2, "mib": 1024.0 ** 2, "mbyte": 1024.0 ** 2,
    "mbytes": 1024.0 ** 2, "gb": 1024.0 ** 3, "g": 1024.0 ** 3,
}

_ALIAS_INDEX = {}
for _canon, _names in ALIASES.items():
    for _name in _names:
        _ALIAS_INDEX[re.sub(r"[^a-z0-9]", "", _name.lower())] = _canon


def norm_key(value):
    return re.sub(r"[^a-z0-9]", "", str(value).lower())


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class FatalError(Exception):
    """The requested export or preflight cannot be produced at all."""


# ---------------------------------------------------------------------------
# small parsing helpers
# ---------------------------------------------------------------------------

def parse_bool(value, default=None):
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in ("true", "1", "yes", "y", "on", "是", "需要", "嵌入"):
        return True
    if text in ("false", "0", "no", "n", "off", "否", "不需要", "不嵌入"):
        return False
    return default


def parse_unit(value, default="mm"):
    if value is None:
        return default
    text = str(value).strip().lower()
    text = re.sub(r"[^a-z]", "", text)
    if text in ("in", "inch", "inches"):
        return "in"
    if text in ("cm", "centimeter", "centimetre", "centimeters", "centimetres"):
        return "cm"
    if text in ("pt", "point", "points"):
        return "pt"
    if text in ("px", "pixel", "pixels"):
        return "px"
    if text in ("mm", "millimeter", "millimetre", "millimeters", "millimetres"):
        return "mm"
    return default


def split_value_unit(value, default_unit):
    """Return (number, unit) for a number or a string such as '3.5 in'."""
    if isinstance(value, bool):
        return None, None
    if isinstance(value, (int, float)):
        num = float(value)
        return (num, default_unit) if math.isfinite(num) else (None, None)
    if isinstance(value, str):
        m = re.match(r"^\s*([+-]?(?:\d+\.?\d*|\.\d+))\s*([A-Za-z]+)?\s*$", value)
        if not m:
            return None, None
        num = float(m.group(1))
        unit = parse_unit(m.group(2), default_unit) if m.group(2) else default_unit
        return (num, unit) if math.isfinite(num) else (None, None)
    return None, None


def length_to_mm(value, default_unit):
    num, unit = split_value_unit(value, default_unit)
    if num is None:
        return None, None
    if unit == "px":
        return None, "px"
    factor = _UNIT_FACTORS.get(unit)
    if factor is None:
        return None, None
    return num * factor, unit


def parse_filesize_bytes(value, default_unit="kb"):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value) * _FILESIZE_FACTORS.get(default_unit, 1024.0)
    if isinstance(value, str):
        m = re.match(r"^\s*([+-]?(?:\d+\.?\d*|\.\d+))\s*([A-Za-z]+)?\s*$", value)
        if not m:
            return None
        num = float(m.group(1))
        unit = (m.group(2) or default_unit).lower()
        if unit in ("k",):
            unit = "kb"
        factor = _FILESIZE_FACTORS.get(unit)
        if factor is None:
            return None
        return num * factor
    return None


def parse_dpi_value(value):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value) if float(value) > 0 else None
    if isinstance(value, str):
        m = re.search(r"\d+(?:\.\d+)?", value)
        if m:
            val = float(m.group(0))
            return val if val > 0 else None
        return None
    if isinstance(value, (list, tuple)):
        for item in value:
            val = parse_dpi_value(item)
            if val:
                return val
        return None
    if isinstance(value, dict):
        for key in ("dpi", "x", "value", "horizontal", "x_dpi"):
            if key in value:
                val = parse_dpi_value(value[key])
                if val:
                    return val
    return None


def parse_color_mode(value):
    if value is None:
        return None
    text = re.sub(r"[^A-Za-z0-9]", "", str(value).upper())
    if not text:
        return None
    if text.startswith("CMYK"):
        return "CMYK"
    if text in ("GRAY", "GREY", "L", "GRAYSCALE", "GREYSCALE", "MONO", "MONOCHROME",
                "BW", "BLACKANDWHITE", "1BIT", "8BITGRAY"):
        return "GRAY"
    if text.startswith("GRAY") or text.startswith("GREY"):
        return "GRAY"
    if text.startswith("RGBA"):
        return "RGBA"
    if text.startswith("RGB"):
        return "RGB"
    return None


def base_color_mode(mode):
    """RGB / CMYK / GRAY / RGBA from a concrete image mode."""
    if not mode:
        return None
    m = str(mode).upper()
    if m == "CMYK":
        return "CMYK"
    if m in ("L", "LA", "1", "I", "I;16", "I;16L", "I;16B", "I;16N", "F"):
        return "GRAY"
    if m in ("RGB", "RGBA", "RGBX", "RGBa", "P", "PA"):
        return "RGB"
    if m.startswith("I;16"):
        return "GRAY"
    return "RGB"


def parse_compression(value):
    if value is None:
        return None
    text = re.sub(r"[^a-z0-9]", "", str(value).lower())
    if not text:
        return None
    if text in ("none", "raw", "uncompressed", "nocompression", "notcompressed", "无"):
        return "none"
    if "lzw" in text:
        return "lzw"
    if "deflate" in text or "flate" in text or text in ("zip", "zlib", "lossless", "无损"):
        return "flate"
    if "packbit" in text:
        return "packbits"
    if "jpeg" in text or "jpg" in text or "dct" in text or text in ("有损",):
        return "jpeg"
    if "ccitt" in text or text in ("g3", "g4", "fax"):
        return "ccitt"
    return text


def parse_format(value):
    if value is None:
        return None
    text = re.sub(r"[^A-Za-z]", "", str(value).upper())
    if not text:
        return None
    if text in ("TIF", "TIFF") or text.startswith("TIFF"):
        return "TIFF"
    if text in ("PDF",) or text.startswith("PDF"):
        return "PDF"
    if text in ("EPS", "PS", "EPSF", "POSTSCRIPT") or text.startswith("EPS"):
        return "EPS"
    return None


def _parse_size_spec(pieces, default_unit, sink, source_key, warnings_list):
    """Write width/height from a size spec into ``sink`` (canonical raw dict)."""

    def put(axis, value, unit, key):
        num, u = split_value_unit(value, unit)
        if num is None:
            warnings_list.append("尺寸值无法解析: %s=%r (%s)" % (key, value, source_key))
            return
        u = parse_unit(u, unit)
        if u == "px":
            sink[axis + "_px"] = num
        elif u in ("mm", "cm", "in", "pt"):
            sink[axis + "_" + u] = num
        else:
            warnings_list.append("未知尺寸单位: %s=%r" % (key, value))

    if isinstance(pieces, str):
        m = re.match(r"^\s*([+-]?[\d.]+)\s*[xX×*,]\s*([+-]?[\d.]+)\s*([A-Za-z]+)?\s*$",
                     pieces)
        if not m:
            warnings_list.append("尺寸字符串无法解析: %s=%r" % (source_key, pieces))
            return
        unit = parse_unit(m.group(3), default_unit)
        put("width", m.group(1), unit, source_key)
        put("height", m.group(2), unit, source_key)
        return
    if isinstance(pieces, (list, tuple)) and len(pieces) == 2:
        put("width", pieces[0], default_unit, source_key + "[0]")
        put("height", pieces[1], default_unit, source_key + "[1]")
        return
    if isinstance(pieces, dict):
        unit = parse_unit(
            pieces.get("unit") or pieces.get("units") or pieces.get("size_unit"),
            default_unit,
        )
        found = False
        suffix_units = {
            "": None, "mm": "mm", "millimeters": "mm", "millimetres": "mm",
            "millimeter": "mm", "millimetre": "mm", "cm": "cm",
            "centimeters": "cm", "centimetres": "cm", "in": "in", "inch": "in",
            "inches": "in", "px": "px", "pixels": "px", "pixel": "px",
            "pt": "pt", "points": "pt",
        }
        for key, value in pieces.items():
            nk = norm_key(key)
            if nk in ("unit", "units", "sizeunit"):
                continue
            axis = None
            rest = None
            for axis_name in ("width", "height"):
                if nk == axis_name:
                    axis, rest = axis_name, ""
                    break
                if nk.startswith(axis_name):
                    axis, rest = axis_name, nk[len(axis_name):]
                    break
            if axis is None:
                if nk in ("w", "h"):
                    axis, rest = ("width" if nk == "w" else "height"), ""
                else:
                    continue
            if rest not in suffix_units:
                warnings_list.append("未识别的尺寸键: %s.%s" % (source_key, key))
                continue
            axis_unit = suffix_units[rest] or unit
            put(axis, value, axis_unit, source_key + "." + str(key))
            found = True
        if not found:
            warnings_list.append("尺寸对象中没有 width/height: %s" % source_key)
        return
    warnings_list.append("尺寸规格格式不支持: %s=%r" % (source_key, pieces))


def _parse_filesize_dict(spec, sink, source_key, warnings_list):
    unit = parse_unit(spec.get("unit") or spec.get("units"), "kb")
    for key, value in spec.items():
        nk = norm_key(key)
        if nk in ("unit", "units"):
            continue
        if nk in ("maxbytes", "bytes", "byte", "valuebytes"):
            sink["max_file_size_bytes"] = value
        elif nk in ("maxkb", "kb", "kbytes", "kilobytes", "valuekb"):
            sink["max_file_size_kb"] = value
        elif nk in ("maxmb", "mb", "mbytes", "megabytes", "valuemb"):
            sink["max_file_size_mb"] = value
        elif nk in ("max", "limit", "value", "size", "maxsize"):
            if isinstance(value, str):
                sink["max_file_size_generic"] = value
            elif unit == "mm":  # nonsensical, avoids silent wrong unit
                sink["max_file_size_generic"] = value
                warnings_list.append("文件大小单位无法识别: %s" % source_key)
            else:
                canonical_unit = "b" if unit == "px" else unit
                sink["max_file_size_generic"] = {"value": value, "unit": canonical_unit}
        else:
            warnings_list.append("未识别的文件大小键: %s.%s" % (source_key, key))


def _parse_dpi_spec(value, sink, source_key):
    if isinstance(value, dict):
        for key in ("dpi", "x", "value", "horizontal"):
            if key in value:
                dpi = parse_dpi_value(value[key])
                if dpi:
                    sink["dpi"] = dpi
                    return True
        return False
    dpi = parse_dpi_value(value)
    if dpi:
        sink["dpi"] = dpi
        return True
    return False


# ---------------------------------------------------------------------------
# requirement normalisation
# ---------------------------------------------------------------------------

def normalize_requirements(raw, source_path):
    if not isinstance(raw, dict):
        raise FatalError("requirements JSON 顶层必须是对象，实际为 %s" % type(raw).__name__)

    norm_warnings = []
    data = {}
    for key, value in raw.items():
        nk = norm_key(key)
        if nk == "requirements" and isinstance(value, dict):
            data.update(value)
        elif nk == "requirements" and isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    data.update(item)
        else:
            data[key] = value

    raw_canon = {}
    aliases_used = {}
    meta = {}
    unmapped = []
    conflicts = []

    def put(canon, value, key):
        if canon in raw_canon and raw_canon[canon] != value:
            if canon == "dpi":
                old_dpi = parse_dpi_value(raw_canon[canon])
                new_dpi = parse_dpi_value(value)
                if old_dpi and new_dpi:
                    raw_canon[canon] = max(old_dpi, new_dpi)
                    norm_warnings.append(
                        "多个 dpi 要求同时出现（%s / %s），采用更严格值 %s"
                        % (raw_canon[canon], key, max(old_dpi, new_dpi)))
                    return
            conflicts.append({"field": canon, "kept": raw_canon[canon], "ignored": value,
                              "key": key})
            return
        raw_canon[canon] = value
        aliases_used.setdefault(canon, key)

    default_size_unit = "mm"
    default_unit_explicit = False
    for key, value in data.items():
        nk = norm_key(key)
        if nk in ("sizeunit", "figuresizeunit", "physicalsizeunit", "unit", "units"):
            if value:
                default_size_unit = parse_unit(value, "mm")
                default_unit_explicit = True
                break

    # explicit unit-suffixed size spec keys such as physical_size_mm / figure_size_in
    spec_key_units = {}
    for key in data:
        nk = norm_key(key)
        if nk in SIZE_SPEC_KEYS:
            spec_key_units[nk] = None
        else:
            for prefix in SIZE_SPEC_PREFIXES:
                if nk.startswith(prefix):
                    rest = nk[len(prefix):]
                    if rest in ("mm", "millimeters", "millimetres", "cm", "in", "inch",
                                "inches", "px", "pixels", "pt", "points", "pixel"):
                        spec_key_units[nk] = parse_unit(rest, default_size_unit)

    for key, value in data.items():
        nk = norm_key(key)
        if nk in METADATA_KEYS:
            meta[key] = value
            continue
        if nk == "requirements":
            continue

        # ---- size specs (dict / list / '85x60 mm') ----
        if nk in spec_key_units:
            looks_like_size = isinstance(value, (list, tuple)) or (
                isinstance(value, str) and re.search(r"[xX×*,]", value))
            if isinstance(value, dict):
                dim_keys = {"width", "height", "w", "h"}
                for inner_key in value:
                    inner_nk = norm_key(inner_key)
                    if inner_nk in dim_keys or inner_nk.startswith("width") or \
                            inner_nk.startswith("height"):
                        looks_like_size = True
                        break
            if looks_like_size:
                unit = spec_key_units[nk]
                if unit is None:
                    if not default_unit_explicit and (
                            nk == "figsize" or nk.startswith("figuresize")):
                        # matplotlib's figsize convention is inches
                        unit = "in"
                    else:
                        unit = default_size_unit
                _parse_size_spec(value, unit, raw_canon, key, norm_warnings)
                aliases_used.setdefault("width_mm", key)
                aliases_used.setdefault("height_mm", key)
                continue

        # ---- nested resolution ----
        if nk == "resolution" and isinstance(value, dict):
            if _parse_dpi_spec(value, raw_canon, key):
                aliases_used.setdefault("dpi", key)
                continue

        # ---- nested file size ----
        if nk in ("filesize", "filesizelimit", "maxfilesize", "size") and isinstance(value, dict):
            _parse_filesize_dict(value, raw_canon, key, norm_warnings)
            aliases_used.setdefault("max_file_size_bytes" if "max_file_size_bytes" in raw_canon
                                    else "max_file_size_kb", key)
            continue

        # ---- nested font ----
        if nk == "font" and isinstance(value, dict):
            family = None
            for fk in ("family", "name", "font", "font_family", "fontname", "typeface"):
                if fk in value:
                    family = value[fk]
                    break
            if family is not None:
                put("font_family", family, key + ".family")
            embedded = None
            for ek in ("embed", "embedded", "embed_fonts", "embed_font", "embedding"):
                if ek in value:
                    embedded = value[ek]
                    break
            if embedded is not None:
                put("embed_fonts", embedded, key + ".embed")
            for tk in ("type", "font_type", "fonttype", "embed_type"):
                if tk in value:
                    put("font_type", value[tk], key + ".type")
                    break
            for uk in ("size", "size_pt", "fontsize"):
                if uk in value:
                    meta.setdefault("font_size_note", value[uk])
            continue

        if nk == "font" and isinstance(value, (list, tuple)):
            if value:
                put("font_family", value[0], key)
            continue

        if nk in _ALIAS_INDEX:
            put(_ALIAS_INDEX[nk], value, key)
            continue

        # keys that are handled but not alias-mapped
        if nk in ("genericunit",):
            put("generic_unit", value, key)
            continue
        if nk == "linewidthexact":
            put("line_width_exact", value, key)
            continue

        unmapped.append(key)
        meta[key] = value

    dpi = parse_dpi_value(raw_canon.get("dpi"))
    if raw_canon.get("dpi") is not None and dpi is None:
        norm_warnings.append("dpi 无法解析: %r" % (raw_canon.get("dpi"),))

    # ---- widths / heights ----
    def resolve_dimension(axis):
        for suffix, unit in (("_mm", "mm"), ("_cm", "cm"), ("_in", "in")):
            key = axis + suffix
            if key in raw_canon:
                value, _ = length_to_mm(raw_canon[key], unit)
                return value, key
        if axis + "_px" in raw_canon:
            dpi_for_px = dpi or 300.0
            try:
                return float(raw_canon[axis + "_px"]) / dpi_for_px * 25.4, axis + "_px"
            except (TypeError, ValueError):
                return None, axis + "_px"
        if axis in raw_canon:
            unit = parse_unit(raw_canon.get("generic_unit"), "mm")
            value, _ = length_to_mm(raw_canon[axis], unit)
            return value, axis
        return None, None

    width_mm, width_key = resolve_dimension("width")
    height_mm, height_key = resolve_dimension("height")
    # pt-suffixed physical size is rare; resolve it via width_pt if present
    if width_mm is None and "width_pt" in raw_canon:
        width_mm, _ = length_to_mm(raw_canon["width_pt"], "pt")
    if height_mm is None and "height_pt" in raw_canon:
        height_mm, _ = length_to_mm(raw_canon["height_pt"], "pt")
    if width_mm is not None and width_mm <= 0:
        norm_warnings.append("width 非正数，忽略")
        width_mm = None
    if height_mm is not None and height_mm <= 0:
        norm_warnings.append("height 非正数，忽略")
        height_mm = None

    # ---- required scalar fields ----
    file_name = raw_canon.get("file_name")
    file_name_source = aliases_used.get("file_name")
    if isinstance(file_name, (list, tuple)):
        file_name = file_name[0] if file_name else None
    if file_name is not None:
        file_name = str(file_name).strip()

    fmt = parse_format(raw_canon.get("format"))
    fmt_source = aliases_used.get("format")
    raw_format_value = raw_canon.get("format")
    if fmt is None and file_name:
        fmt = EXT_FORMAT.get(Path(file_name).suffix.lower())
        if fmt:
            fmt_source = file_name_source + "(extension)"
    if fmt is None:
        if raw_format_value is not None:
            raise FatalError("不支持的导出格式 %r；本技能只支持 TIFF/PDF/EPS" %
                             (raw_format_value,))
        if file_name and Path(file_name).suffix:
            raise FatalError("不支持的 file_name 扩展名 %s；本技能只支持 TIFF/PDF/EPS" %
                             Path(file_name).suffix)
        raise FatalError("无法确定目标格式：requirements 中缺少有效的 format/file_name 扩展名")
    if file_name is None or not file_name:
        file_name = "artwork" + FORMAT_EXT[fmt].replace(".tiff", ".tif")
        norm_warnings.append("requirements 缺少 file_name，使用默认名 %s" % file_name)

    color_mode = parse_color_mode(raw_canon.get("color_mode"))
    if raw_canon.get("color_mode") is not None and color_mode is None:
        norm_warnings.append("color_mode 无法解析: %r" % (raw_canon.get("color_mode"),))
    compression = parse_compression(raw_canon.get("compression"))
    if raw_canon.get("compression") is not None and compression is None:
        norm_warnings.append("compression 无法解析: %r" % (raw_canon.get("compression"),))

    transparent = parse_bool(raw_canon.get("transparent"))
    if raw_canon.get("transparent") is not None and transparent is None:
        t_text = str(raw_canon.get("transparent")).strip().lower()
        if t_text in ("none", "opaque", "solid", "不透明", "无"):
            transparent = False
        elif t_text in ("transparent", "clear", "透明"):
            transparent = True
        else:
            transparent = None
            norm_warnings.append("transparent 无法解析: %r" % (raw_canon.get("transparent"),))

    background = raw_canon.get("background")
    if background is not None:
        bg_norm = str(background).strip().lower()
        if bg_norm in ("none", "transparent", "clear", "无", "透明"):
            if transparent is None:
                transparent = True
            background = None
        else:
            background = str(background).strip()

    font_family = raw_canon.get("font_family")
    if isinstance(font_family, (list, tuple)):
        font_family = str(font_family[0]) if font_family else None
    if font_family is not None:
        font_family = str(font_family).strip() or None

    font_type = raw_canon.get("font_type")
    if font_type is not None:
        try:
            m = re.search(r"\d+", str(font_type))
            font_type = int(m.group(0)) if m else None
        except Exception:
            font_type = None
        if font_type not in (3, 42):
            norm_warnings.append("font_type 只支持 3 或 42，收到 %r" % (raw_canon.get("font_type"),))
            font_type = None

    embed_fonts = parse_bool(raw_canon.get("embed_fonts"))
    if raw_canon.get("embed_fonts") is not None and embed_fonts is None:
        embed_fonts = None
        norm_warnings.append("embed_fonts 无法解析: %r" % (raw_canon.get("embed_fonts"),))

    vector = parse_bool(raw_canon.get("vector"))
    if raw_canon.get("vector") is not None and vector is None:
        vector = None
    rasterize = parse_bool(raw_canon.get("rasterize"))
    if raw_canon.get("rasterize") is not None and rasterize is None:
        rasterize = None

    # ---- line width ----
    def lw_value(canon, default_unit):
        if canon not in raw_canon:
            return None
        num, unit = split_value_unit(raw_canon[canon], default_unit)
        if num is None:
            norm_warnings.append("%s 无法解析: %r" % (canon, raw_canon[canon]))
            return None
        if unit == "mm":
            return num * 72.0 / 25.4
        if unit == "cm":
            return num * 72.0 / 2.54
        if unit == "in":
            return num * 72.0
        return num

    line_width_value = None
    line_width_semantics = None
    line_width_source_key = None
    for canon, default_unit in (("line_width_pt", "pt"), ("line_width_mm", "mm")):
        if canon in raw_canon:
            line_width_value = lw_value(canon, default_unit)
            line_width_semantics = "exact"
            line_width_source_key = canon
    for canon, default_unit in (("min_line_width_pt", "pt"), ("min_line_width_mm", "mm")):
        if canon in raw_canon:
            value = lw_value(canon, default_unit)
            if line_width_value is None:
                line_width_value = value
                line_width_source_key = canon
            else:
                norm_warnings.append("%s 与 %s 同时出现；使用 min 语义" %
                                     (line_width_source_key, canon))
            line_width_semantics = "min"
            line_width_source_key = canon
    if raw_canon.get("line_width_semantics") is not None:
        sem = str(raw_canon["line_width_semantics"]).strip().lower()
        if sem in ("min", "minimum", "atleast", "at_least", "至少", "min_line"):
            line_width_semantics = "min"
        elif sem in ("max", "maximum", "atmost", "at_most", "不超过", "max_line"):
            line_width_semantics = "max"
        elif sem in ("exact", "equal", "exactly", "精确", "target"):
            line_width_semantics = "exact"
        else:
            norm_warnings.append("line_width_semantics 无法解析: %r" % sem)
    if raw_canon.get("line_width_exact") is not None:
        exact_flag = parse_bool(raw_canon["line_width_exact"])
        if exact_flag is True:
            line_width_semantics = "exact"
        elif exact_flag is False and line_width_semantics is None:
            line_width_semantics = "min"
    max_line_width_value = None
    for canon, default_unit in (("max_line_width_pt", "pt"), ("max_line_width_mm", "mm")):
        if canon in raw_canon:
            max_line_width_value = lw_value(canon, default_unit)
    if line_width_value is not None and line_width_semantics is None:
        line_width_semantics = "exact"

    # ---- file size ----
    size_candidates = []
    if "max_file_size_bytes" in raw_canon:
        value = parse_filesize_bytes(raw_canon["max_file_size_bytes"], "b")
        if value:
            size_candidates.append(("bytes", value))
    if "max_file_size_kb" in raw_canon:
        value = parse_filesize_bytes(raw_canon["max_file_size_kb"], "kb")
        if value:
            size_candidates.append(("kb", value))
    if "max_file_size_mb" in raw_canon:
        value = parse_filesize_bytes(raw_canon["max_file_size_mb"], "mb")
        if value:
            size_candidates.append(("mb", value))
    if "max_file_size_generic" in raw_canon:
        generic = raw_canon["max_file_size_generic"]
        explicit_unit = raw_canon.get("file_size_unit")
        shared_unit = raw_canon.get("generic_unit")
        unit = "kb"
        assumed_unit = False
        if explicit_unit is not None:
            text_unit = re.sub(r"[^a-z]", "", str(explicit_unit).lower())
            unit = text_unit if text_unit in _FILESIZE_FACTORS else "kb"
        elif shared_unit is not None and \
                re.sub(r"[^a-z]", "", str(shared_unit).lower()) in _FILESIZE_FACTORS:
            unit = re.sub(r"[^a-z]", "", str(shared_unit).lower())
        elif not isinstance(generic, dict) and not (
                isinstance(generic, str) and re.search(r"[a-zA-Z]", generic)):
            # no unit anywhere: infer from magnitude and say so
            try:
                magnitude = float(generic)
            except (TypeError, ValueError):
                magnitude = None
            if magnitude is not None:
                if magnitude < 64:
                    unit = "mb"
                elif magnitude < 10000:
                    unit = "kb"
                else:
                    unit = "b"
                assumed_unit = True
        if isinstance(generic, dict):
            inner_value = generic.get("value")
            inner_text = re.sub(r"[^a-z]", "", str(generic.get("unit", "kb")).lower())
            inner_unit = inner_text if inner_text in _FILESIZE_FACTORS else "kb"
            value = parse_filesize_bytes(inner_value, inner_unit)
        else:
            value = parse_filesize_bytes(generic, unit)
            if value is not None and assumed_unit:
                norm_warnings.append(
                    "max_file_size 未写单位，按 %s 解释（数值 %r）；建议显式写单位"
                    % (unit.upper(), generic))
        if value:
            size_candidates.append(("generic", value))
    max_file_size_bytes = None
    if size_candidates:
        max_file_size_bytes = int(min(value for _, value in size_candidates))
        if len(size_candidates) > 1:
            norm_warnings.append("多个文件大小限制同时出现；采用最严格值 %d 字节" %
                                 max_file_size_bytes)
    if raw_canon.get("max_file_size_bytes") is not None and max_file_size_bytes is None:
        norm_warnings.append("文件大小限制无法解析")

    try:
        size_tolerance_mm = float(raw_canon.get("size_tolerance_mm", 0.5))
    except (TypeError, ValueError):
        size_tolerance_mm = 0.5
    if not math.isfinite(size_tolerance_mm) or size_tolerance_mm < 0:
        size_tolerance_mm = 0.5
    try:
        dpi_tolerance = float(raw_canon.get("dpi_tolerance", 0.5))
    except (TypeError, ValueError):
        dpi_tolerance = 0.5
    if not math.isfinite(dpi_tolerance) or dpi_tolerance < 0:
        dpi_tolerance = 0.5

    # ---- file name expected path ----
    original_file_name = file_name
    clean = file_name.replace("\\", "/")
    rel = Path(clean)
    name_warnings = []
    if rel.is_absolute():
        name_warnings.append("file_name 是绝对路径，已只保留文件名 %s" % rel.name)
        rel = Path(rel.name)
    if any(part == ".." for part in rel.parts):
        name_warnings.append("file_name 含 '..'，已只保留文件名 %s" % rel.name)
        rel = Path(rel.name)
    if not rel.suffix:
        rel = rel.with_name(rel.name + FORMAT_EXT[fmt])
        name_warnings.append("file_name 缺少扩展名，已补 %s" % FORMAT_EXT[fmt])
    if FORMAT_EXT[fmt].replace(".tiff", ".tif") != rel.suffix.lower().replace(".tiff", ".tif"):
        name_warnings.append("file_name 扩展名 %s 与 format %s 不一致；将按 format 写内容"
                             % (rel.suffix, fmt))

    expected_name = str(rel).replace("\\", "/")

    provided = set()
    if width_mm is not None:
        provided.add("width_mm")
    if height_mm is not None:
        provided.add("height_mm")
    if dpi is not None and raw_canon.get("dpi") is not None:
        provided.add("dpi")
    if color_mode is not None:
        provided.add("color_mode")
    if compression is not None:
        provided.add("compression")
    if font_family is not None:
        provided.add("font_family")
    if font_type is not None:
        provided.add("font_type")
    if embed_fonts is not None:
        provided.add("embed_fonts")
    if transparent is not None:
        provided.add("transparent")
    if background is not None:
        provided.add("background")
    if line_width_value is not None:
        provided.add("line_width_pt")
    if max_line_width_value is not None:
        provided.add("max_line_width_pt")
    if max_file_size_bytes is not None:
        provided.add("max_file_size_bytes")
    if vector is not None:
        provided.add("vector")
    if rasterize is not None:
        provided.add("rasterize")
    if size_tolerance_mm != 0.5 or "size_tolerance_mm" in raw_canon:
        provided.add("size_tolerance_mm")

    req = {
        "file_name": original_file_name,
        "expected_name": expected_name,
        "format": fmt,
        "width_mm": width_mm,
        "height_mm": height_mm,
        "dpi": dpi,
        "color_mode": color_mode,
        "compression": compression,
        "font_family": font_family,
        "font_type": font_type,
        "embed_fonts": embed_fonts,
        "transparent": transparent,
        "background": background,
        "line_width_pt": line_width_value,
        "line_width_semantics": line_width_semantics,
        "max_line_width_pt": max_line_width_value,
        "max_file_size_bytes": max_file_size_bytes,
        "vector": vector,
        "rasterize": rasterize,
        "size_tolerance_mm": size_tolerance_mm,
        "dpi_tolerance": dpi_tolerance,
        "title": meta.get("title"),
        "author": meta.get("author"),
        "provided": sorted(provided),
    }

    info = {
        "source_path": str(source_path),
        "aliases_used": {k: v for k, v in sorted(aliases_used.items())},
        "unmapped_keys": unmapped,
        "metadata": meta,
        "warnings": norm_warnings + name_warnings,
        "conflicts": conflicts,
        "metadata_fields": sorted(meta.keys()),
        "canonical": {k: v for k, v in req.items() if k not in ("provided",)},
    }
    return req, info


# ---------------------------------------------------------------------------
# matplotlib helpers
# ---------------------------------------------------------------------------

LINE_WIDTH_RC_KEYS = [
    "lines.linewidth", "lines.markeredgewidth", "patch.linewidth",
    "axes.linewidth", "grid.linewidth", "hatch.linewidth",
    "xtick.major.width", "xtick.minor.width", "ytick.major.width",
    "ytick.minor.width", "errorbar.capsize",
]


def capture(warning_sink, fn, *args, **kwargs):
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        result = fn(*args, **kwargs)
    for item in caught:
        warning_sink.append({
            "category": getattr(item.category, "__name__", str(item.category)),
            "message": str(item.message),
        })
    return result


def prepare_matplotlib(req):
    import matplotlib
    matplotlib.use("Agg")

    rc = matplotlib.rcParams
    family = req.get("font_family")
    if family:
        rc["font.family"] = [family]
        for generic in ("sans-serif", "serif", "monospace", "cursive", "fantasy"):
            try:
                current = list(rc[generic])
                if family not in current:
                    current.insert(0, family)
                rc[generic] = current
            except Exception:
                pass
        try:
            rc["mathtext.fontset"] = rc["mathtext.fontset"]
        except Exception:
            pass
    rc["axes.unicode_minus"] = False
    rc["ps.useafm"] = bool(req.get("embed_fonts") is False)
    rc["pdf.use14corefonts"] = bool(req.get("embed_fonts") is False)
    if req.get("font_type") in (3, 42):
        rc["pdf.fonttype"] = int(req["font_type"])
        rc["ps.fonttype"] = int(req["font_type"])
    elif req.get("embed_fonts") is True or family:
        rc["pdf.fonttype"] = 42
        rc["ps.fonttype"] = 42
    lw = req.get("line_width_pt")
    if lw is not None:
        for key in LINE_WIDTH_RC_KEYS:
            try:
                rc[key] = lw
            except Exception:
                pass
    compression = req.get("compression")
    if compression == "none":
        rc["pdf.compression"] = 0
    elif req.get("max_file_size_bytes") and compression in (None, "flate"):
        rc["pdf.compression"] = 9
    else:
        rc["pdf.compression"] = 6
    rc["savefig.bbox"] = None
    rc["savefig.dpi"] = "figure"
    return matplotlib


def load_figure_module(script_path, warning_sink):
    script = Path(script_path).resolve()
    if not script.exists():
        raise FatalError("作图脚本不存在: %s" % script)
    name = "artwork_source_" + hashlib.md5(str(script).encode("utf-8")).hexdigest()[:10]
    sys.path.insert(0, str(script.parent))
    spec = importlib.util.spec_from_file_location(name, str(script))
    if spec is None or spec.loader is None:
        raise FatalError("无法加载作图脚本: %s" % script)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    old_cwd = os.getcwd()
    try:
        os.chdir(str(script.parent))
        capture(warning_sink, spec.loader.exec_module, module)
    except FatalError:
        raise
    except Exception as exc:
        raise FatalError("作图脚本导入失败: %s: %s" % (type(exc).__name__, exc))
    finally:
        os.chdir(old_cwd)
    if not hasattr(module, "make_figure"):
        raise FatalError("作图脚本没有 make_figure() 函数: %s" % script)
    return module, script.parent


def call_make_figure(module, script_dir, warning_sink):
    if not callable(getattr(module, "make_figure", None)):
        raise FatalError("make_figure 不可调用")
    old_cwd = os.getcwd()
    try:
        os.chdir(str(script_dir))
        figure = capture(warning_sink, module.make_figure)
    except FatalError:
        raise
    except Exception as exc:
        raise FatalError("make_figure() 执行失败: %s: %s\n%s" %
                         (type(exc).__name__, exc, traceback.format_exc(limit=4)))
    finally:
        os.chdir(old_cwd)
    if figure is None:
        raise FatalError("make_figure() 返回 None")
    return figure


def detect_figure_kind(figure):
    if hasattr(figure, "savefig") and hasattr(figure, "savefig") and \
            hasattr(figure, "get_tightbbox"):
        return "matplotlib"
    try:
        from PIL import Image as PILImage
        if isinstance(figure, PILImage.Image):
            return "pil"
    except Exception:
        pass
    if hasattr(figure, "savefig") and hasattr(figure, "set_size_inches"):
        return "matplotlib"
    raise FatalError("make_figure() 返回对象既不是 matplotlib Figure 也不是 PIL.Image: %s"
                     % type(figure).__name__)


def fit_figure_size(figure, req, export_info):
    current = [float(x) for x in figure.get_size_inches()]
    width = req.get("width_mm")
    height = req.get("height_mm")
    new_width, new_height = current[0], current[1]
    if width and current[0] > 0:
        new_width = width / 25.4
    if height and current[1] > 0:
        new_height = height / 25.4
    if width and not height:
        new_height = new_width * current[1] / current[0]
    if height and not width:
        new_width = new_height * current[0] / current[1]
    if new_width <= 0 or new_height <= 0:
        raise FatalError("图幅尺寸无效: %.4f x %.4f in" % (new_width, new_height))
    figure.set_size_inches(new_width, new_height)
    export_info["size_inches"] = [round(new_width, 6), round(new_height, 6)]
    export_info["size_mm"] = [round(new_width * 25.4, 4), round(new_height * 25.4, 4)]


def apply_artist_linewidths(figure, req):
    """Apply the line width requirement to the figure's stroke artists.

    Semantics: exact -> every visible stroke gets the requested width;
    min -> strokes below the minimum are raised; max -> strokes above the
    maximum are lowered.  Applied changes are counted for the preflight log.
    """
    lw = req.get("line_width_pt")
    semantic = req.get("line_width_semantics")
    if lw is None or semantic not in ("exact", "min", "max"):
        return {"applied": False, "changed": 0}
    try:
        import matplotlib
    except Exception:
        return {"applied": False, "changed": 0}
    changed = 0
    seen = 0
    candidates = []
    try:
        candidates = list(figure.findobj())
    except Exception:
        candidates = []
    for obj in candidates:
        try:
            getters = []
            if hasattr(obj, "get_linewidth"):
                getters.append(("linewidth", obj.get_linewidth, getattr(obj, "set_linewidth", None)))
            if hasattr(obj, "get_linewidths"):
                getters.append(("linewidths", obj.get_linewidths,
                                getattr(obj, "set_linewidths", getattr(obj, "set_linewidth", None))))
            for _, getter, setter in getters:
                if setter is None:
                    continue
                current = getter()
                if isinstance(current, (list, tuple)) or (
                        hasattr(current, "shape") and getattr(current, "shape", ()) != ()):
                    try:
                        values = [float(v) for v in current]
                    except Exception:
                        continue
                else:
                    try:
                        values = [float(current)]
                    except Exception:
                        continue
                if not values:
                    continue
                seen += 1
                if semantic == "exact":
                    target = lw
                elif semantic == "min":
                    if all(v >= lw - 1e-9 or v <= 0 for v in values):
                        continue
                    new_values = [max(v, lw) if v > 0 else lw for v in values]
                    try:
                        if len(new_values) == 1:
                            setter(new_values[0])
                        else:
                            setter(new_values)
                        changed += 1
                    except Exception:
                        pass
                    continue
                else:  # max
                    if all(v <= lw + 1e-9 for v in values):
                        continue
                    new_values = [min(v, lw) for v in values]
                    try:
                        if len(new_values) == 1:
                            setter(new_values[0])
                        else:
                            setter(new_values)
                        changed += 1
                    except Exception:
                        pass
                    continue
                if all(abs(v - target) < 1e-9 for v in values):
                    continue
                try:
                    if len(values) == 1:
                        setter(target)
                    else:
                        setter(target)
                    changed += 1
                except Exception:
                    pass
        except Exception:
            continue
    return {"applied": True, "changed": changed, "stroked_objects_seen": seen,
            "semantics": semantic}


def measure_artist_fonts(figure):
    names = set()
    try:
        import matplotlib.text as mtext
        for text in figure.findobj(mtext.Text):
            try:
                if str(text.get_text()).strip():
                    names.add(str(text.get_fontname()))
            except Exception:
                continue
    except Exception:
        pass
    return sorted(n for n in names if n)


def measure_artist_linewidths(figure):
    widths = set()
    try:
        for obj in figure.findobj():
            try:
                if hasattr(obj, "get_visible") and not obj.get_visible():
                    continue
                for attr in ("get_linewidths", "get_linewidth"):
                    getter = getattr(obj, attr, None)
                    if getter is None:
                        continue
                    value = getter()
                    if isinstance(value, (list, tuple)) or (
                            hasattr(value, "shape") and getattr(value, "shape", ()) != ()):
                        values = value
                    else:
                        values = [value]
                    for item in values:
                        try:
                            number = float(item)
                        except Exception:
                            continue
                        if math.isfinite(number) and number > 0:
                            widths.add(round(number, 6))
                if hasattr(obj, "get_linewidth") and hasattr(obj, "get_linewidths"):
                    pass
            except Exception:
                continue
    except Exception:
        pass
    return sorted(widths)


def layout_overflow_in(figure, warning_sink):
    capture(warning_sink, figure.canvas.draw)
    renderer = figure.canvas.get_renderer()
    tight = figure.get_tightbbox(renderer)
    if tight is None:
        return None
    width, height = figure.get_size_inches()
    try:
        return {
            "left_in": max(0.0, float(-tight.x0)),
            "right_in": max(0.0, float(tight.x1 - width)),
            "bottom_in": max(0.0, float(-tight.y0)),
            "top_in": max(0.0, float(tight.y1 - height)),
        }
    except Exception:
        return None


def _overflow_total(overflow):
    if not overflow:
        return None
    return sum(float(overflow.get(k, 0.0)) for k in
               ("left_in", "right_in", "bottom_in", "top_in"))


def remediate_layout(figure, warning_sink, req):
    """Try to remove clipping without changing the requested physical size."""
    attempts = []
    overflow = layout_overflow_in(figure, warning_sink)
    attempts.append({"remedy": "as_created", "overflow_in": overflow})
    tolerance_in = max(0.01, req.get("size_tolerance_mm", 0.5) / 25.4 * 0.25)
    if overflow is None or _overflow_total(overflow) <= tolerance_in:
        return attempts, overflow

    for name, action in (
        ("tight_layout", lambda: figure.set_layout_engine("tight")),
        ("constrained_layout", lambda: figure.set_layout_engine("constrained")),
    ):
        try:
            capture(warning_sink, action)
            capture(warning_sink, figure.canvas.draw)
            new_overflow = layout_overflow_in(figure, warning_sink)
            attempts.append({"remedy": name, "overflow_in": new_overflow})
            overflow = new_overflow
            if overflow is not None and _overflow_total(overflow) <= tolerance_in:
                return attempts, overflow
        except Exception as exc:
            attempts.append({"remedy": name, "error": "%s: %s" % (type(exc).__name__, exc)})

    if overflow is not None:
        try:
            sp = figure.subplotpars
            width, height = figure.get_size_inches()
            pad = 0.02  # inches
            left = sp.left + (overflow["left_in"] + pad) / width
            right = sp.right - (overflow["right_in"] + pad) / width
            bottom = sp.bottom + (overflow["bottom_in"] + pad) / height
            top = sp.top - (overflow["top_in"] + pad) / height
            if 0 <= left < right <= 1 and 0 < bottom < top <= 1:
                capture(warning_sink, figure.subplots_adjust,
                        left=left, right=right, bottom=bottom, top=top)
                capture(warning_sink, figure.set_layout_engine, "none")
                capture(warning_sink, figure.canvas.draw)
                overflow = layout_overflow_in(figure, warning_sink)
                attempts.append({"remedy": "subplots_adjust", "overflow_in": overflow})
        except Exception as exc:
            attempts.append({"remedy": "subplots_adjust",
                             "error": "%s: %s" % (type(exc).__name__, exc)})
    return attempts, overflow


# ---------------------------------------------------------------------------
# file inspection
# ---------------------------------------------------------------------------

def tiff_compression_name(tag_value, info_value=None):
    mapping = {
        1: "none", 2: "ccitt", 3: "ccitt", 4: "ccitt", 5: "lzw", 6: "jpeg",
        7: "jpeg", 8: "flate", 32773: "packbits", 32946: "flate",
    }
    if tag_value in mapping:
        return mapping[tag_value]
    if info_value:
        return parse_compression(info_value) or str(info_value)
    return "unknown"


def tiff_compression_tag(path):
    """Read TIFF tag 259 without loading pixels."""
    try:
        from PIL import Image
        with Image.open(path) as im:
            value = int(im.tag_v2.get(259, 0))
            return value
    except Exception:
        return None


def border_stats(image):
    """Measure whether non-background pixels touch the image border."""
    try:
        from PIL import Image  # noqa: F401
        width, height = image.size
        if width < 2 or height < 2:
            return None
        strips = [
            image.crop((0, 0, width, 1)),
            image.crop((0, height - 1, width, height)),
            image.crop((0, 0, 1, height)),
            image.crop((width - 1, 0, width, height)),
        ]
        converted = []
        for strip in strips:
            converted.append(strip.convert("RGBA") if strip.mode != "RGBA" else strip)
        pixel_lists = []
        for strip in converted:
            if hasattr(strip, "get_flattened_data"):
                pixel_lists.append(list(strip.get_flattened_data()))
            else:
                pixel_lists.append(list(strip.getdata()))
        all_pixels = [px for pixels in pixel_lists for px in pixels]
        if not all_pixels:
            return None
        counts = Counter(all_pixels)
        modal, modal_count = counts.most_common(1)[0]
        edge_ratios = []
        for pixels in pixel_lists:
            same = sum(1 for px in pixels if px == modal)
            edge_ratios.append(round(1.0 - same / max(1, len(pixels)), 6))
        ratio = round(1.0 - modal_count / len(all_pixels), 6)
        return {
            "border_content_ratio": ratio,
            "edge_content_ratios": {
                "top": edge_ratios[0], "bottom": edge_ratios[1],
                "left": edge_ratios[2], "right": edge_ratios[3],
            },
            "modal_border_color_rgba": list(modal),
            "modal_border_color_rgb": list(modal[:3]),
            "pixels_sampled": len(all_pixels),
        }
    except Exception:
        return None


def _non_empty_image(image):
    try:
        from PIL import Image
        small = image.copy()
        small.thumbnail((128, 128))
        colors = small.getcolors(maxcolors=128 * 128 + 1)
        if colors is None:
            return True
        return len(colors) > 1
    except Exception:
        return None


def inspect_tiff(path, req, recalc=True):
    result = {
        "readable": {"available": True, "value": False, "method": "Pillow Image.open + verify + full decode"},
        "format_detected": None,
        "physical": {"available": False, "value": None, "method": "pixels / dpi"},
        "dpi": {"available": False, "value": None, "method": "TIFF tags 282/283/296 or Pillow info"},
        "color": {"available": False, "value": None, "method": "Pillow image mode"},
        "compression": {"available": False, "value": None, "method": "TIFF tag 259"},
        "transparency": {"available": True, "value": None, "method": "alpha channel extrema"},
        "vector": {"available": True, "value": {"is_vector": False, "vector_elements": 0,
                                                "raster_images": 1},
                   "method": "TIFF is a raster format"},
        "content": {"available": False, "value": None, "method": "sampled unique colours"},
        "clipping": {"available": False, "value": None,
                     "method": "non-background pixels on the 1-pixel border"},
        "background": {"available": False, "value": None, "method": "modal border colour"},
        "render": {"available": True, "value": {"method": "Pillow full decode",
                                                "rendered": False}},
    }
    try:
        from PIL import Image
    except Exception as exc:
        result["readable"]["error"] = "Pillow 不可用: %s" % exc
        return result
    try:
        with Image.open(path) as im:
            result["format_detected"] = im.format
            if im.format != "TIFF":
                result["readable"]["error"] = "实际格式为 %s，不是 TIFF" % im.format
                return result
            frames = getattr(im, "n_frames", 1)
            mode = im.mode
            size = im.size
            tags = dict(im.tag_v2)
            dpi_info = im.info.get("dpi")
            compression_tag = tags.get(259)
            compression_info = im.info.get("compression")
            # verify then reopen and fully decode
            im.verify()
        with Image.open(path) as im2:
            im2.load()
            result["readable"]["value"] = True
            result["readable"]["details"] = {
                "frames": frames, "mode": mode, "size_px": list(size),
                "frame0_loaded": True,
            }
            result["render"]["value"]["rendered"] = True

            # dpi
            unit = tags.get(296, 2)
            res_x = tags.get(282)
            res_y = tags.get(283)
            dpi_x = dpi_y = None
            if res_x is not None and res_y is not None:
                try:
                    dpi_x = float(res_x) * (2.54 if int(unit) == 3 else 1.0)
                    dpi_y = float(res_y) * (2.54 if int(unit) == 3 else 1.0)
                except Exception:
                    dpi_x = dpi_y = None
            if dpi_x is None and dpi_info:
                try:
                    dpi_x, dpi_y = float(dpi_info[0]), float(dpi_info[1])
                except Exception:
                    pass
            if dpi_x is not None:
                result["dpi"] = {"available": True,
                                 "value": {"x": round(dpi_x, 4), "y": round(dpi_y, 4),
                                           "unit": "dpi"},
                                 "method": "TIFF tags 282/283/296 or Pillow info"}
                result["physical"] = {
                    "available": True,
                    "value": {
                        "width_mm": round(size[0] / dpi_x * 25.4, 4),
                        "height_mm": round(size[1] / dpi_y * 25.4, 4),
                        "width_px": size[0], "height_px": size[1],
                    },
                    "method": "pixels / dpi",
                }
            result["color"] = {"available": True,
                               "value": {"mode": mode, "base": base_color_mode(mode),
                                         "has_alpha": mode in ("RGBA", "LA", "PA")
                                         or "transparency" in im2.info},
                               "method": "Pillow image mode"}
            result["compression"] = {
                "available": True,
                "value": {"canonical": tiff_compression_name(compression_tag, compression_info),
                          "tag_259": compression_tag,
                          "pillow_info": str(compression_info)},
                "method": "TIFF tag 259",
            }
            result["content"] = {"available": True, "value": _non_empty_image(im2),
                                 "method": "sampled unique colours"}

            # transparency
            alpha_min = None
            has_alpha = False
            try:
                if mode in ("RGBA", "LA"):
                    alpha = im2.getchannel("A")
                    alpha_min = int(alpha.getextrema()[0])
                    has_alpha = True
                elif mode in ("PA",) or "transparency" in im2.info:
                    rgba = im2.convert("RGBA")
                    alpha_min = int(rgba.getchannel("A").getextrema()[0])
                    has_alpha = True
                elif "A" in mode:
                    rgba = im2.convert("RGBA")
                    alpha_min = int(rgba.getchannel("A").getextrema()[0])
                    has_alpha = True
            except Exception:
                pass
            result["transparency"] = {
                "available": True,
                "value": {
                    "has_alpha": has_alpha, "alpha_min": alpha_min,
                    "transparent": bool(has_alpha and alpha_min is not None and alpha_min < 250),
                },
                "method": "alpha channel extrema",
            }
            stats = border_stats(im2)
            if stats:
                result["clipping"] = {
                    "available": True,
                    "value": {
                        "border_content_ratio": stats["border_content_ratio"],
                        "edge_content_ratios": stats["edge_content_ratios"],
                        "touches_border": stats["border_content_ratio"] > 0.01,
                    },
                    "method": "non-background pixels on the 1-pixel border",
                }
                result["background"] = {
                    "available": True,
                    "value": {"modal_border_color_rgb": stats["modal_border_color_rgb"]},
                    "method": "modal border colour",
                }
    except Exception as exc:
        result["readable"]["value"] = False
        result["readable"]["error"] = "%s: %s\n%s" % (
            type(exc).__name__, exc, traceback.format_exc(limit=6))
    return result


def _pdf_decode_streams(raw):
    """Return (all_streams, content_streams, filters) from a PDF using stdlib."""
    streams = []
    filters = set()
    for match in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.S):
        data = match.group(1)
        prefix_start = max(0, match.start() - 800)
        prefix = raw[prefix_start:match.start()]
        local_filters = re.findall(rb"/([A-Za-z0-9]+Decode)", prefix)
        for f in local_filters:
            filters.add(f.decode("latin-1"))
        payload = data
        try:
            if b"ASCII85Decode" in local_filters or b"ASCII85Decode" in prefix:
                stripped = payload.strip()
                try:
                    fixed = stripped
                    if not fixed.endswith(b"~>"):
                        fixed += b"~>"
                    payload = base64.a85decode(fixed, adobe=True)
                except Exception:
                    pass
            if b"FlateDecode" in local_filters or (
                    b"FlateDecode" in prefix and b"stream" in prefix):
                try:
                    payload = zlib.decompress(payload)
                except Exception:
                    try:
                        payload = zlib.decompressobj().decompress(payload)
                    except Exception:
                        pass
        except Exception:
            pass
        if len(payload) > 30_000_000:
            continue
        streams.append((payload, prefix))
    content = []
    for payload, _prefix in streams:
        if len(payload) < 4 or len(payload) > 30_000_000:
            continue
        sample = payload[:4000]
        printable = sum(1 for b in sample if 32 <= b < 127 or b in (9, 10, 13))
        ratio = printable / max(1, len(sample))
        if ratio < 0.80:
            continue
        if b"begincmap" in payload or b"CIDInit" in payload:
            continue
        if re.search(rb"(?<![A-Za-z])(BT|Tj|TJ|Do|cm|re)(?![A-Za-z])", payload) or \
                re.search(rb"\bTf\b", payload):
            content.append(payload)
    return streams, content, filters


def _pdf_extract_images(raw, content):
    objects = {}
    for match in re.finditer(rb"(?m)^(\d+)\s+0\s+obj\b(.*?)\bendobj", raw, re.S):
        objects[int(match.group(1))] = match.group(2)
    image_objs = {}
    for number, body in objects.items():
        if b"/Subtype" in body and re.search(rb"/Subtype\s*/Image\b", body):
            width = re.search(rb"/Width\s+(\d+)", body)
            height = re.search(rb"/Height\s+(\d+)", body)
            color = re.search(rb"/ColorSpace\s*/([A-Za-z0-9]+)", body)
            filt = re.findall(rb"/([A-Za-z0-9]+Decode)", body)
            image_objs[number] = {
                "object": number,
                "width_px": int(width.group(1)) if width else None,
                "height_px": int(height.group(1)) if height else None,
                "colorspace": color.group(1).decode("latin-1") if color else None,
                "filters": [f.decode("latin-1") for f in filt],
            }
    name_to_obj = {}
    for match in re.finditer(rb"/([A-Za-z][A-Za-z0-9]*)\s+(\d+)\s+0\s+R", raw):
        obj = int(match.group(2))
        if obj in image_objs:
            name_to_obj[match.group(1).decode("latin-1")] = obj
    images = []
    content_bytes = b"\n".join(content)
    draw_pattern = re.compile(
        rb"([-+0-9.eE]+)\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)\s+"
        rb"([-+0-9.eE]+)\s+([-+0-9.eE]+)\s+cm\s*/([A-Za-z0-9]+)\s+Do")
    draws = list(draw_pattern.finditer(content_bytes))
    used_objects = set()
    for draw in draws:
        name = draw.group(7).decode("latin-1")
        obj_number = name_to_obj.get(name)
        if obj_number is None and len(image_objs) == 1:
            obj_number = next(iter(image_objs))
        if obj_number is None or obj_number not in image_objs or obj_number in used_objects:
            continue
        used_objects.add(obj_number)
        info = dict(image_objs[obj_number])
        info["resource_name"] = name
        try:
            a, b, c, d = (float(draw.group(i)) for i in (1, 2, 3, 4))
            width_pt = math.hypot(a, b)
            height_pt = math.hypot(c, d)
            if info["width_px"] and width_pt > 0:
                info["placed_width_pt"] = round(width_pt, 4)
                info["placed_height_pt"] = round(height_pt, 4)
                info["effective_dpi"] = {
                    "x": round(info["width_px"] / (width_pt / 72.0), 3),
                    "y": round(info["height_px"] / (height_pt / 72.0), 3)
                    if info["height_px"] and height_pt > 0 else None,
                }
        except Exception:
            pass
        images.append(info)
    # include images that were never placed (still counted as raster content)
    for number, info in image_objs.items():
        if number not in used_objects:
            entry = dict(info)
            entry["placed"] = False
            images.append(entry)
    return images


def _pdf_stroke_widths(content_bytes):
    """Track line width state and collect widths active at stroke paint ops.

    A plain regex over 'w' operators counts widths set by the renderer for text
    blocks that never stroke anything; this state machine avoids that.
    """
    if not content_bytes:
        return set()
    token_re = re.compile(
        rb"\((?:\\.|[^\\()])*\)|<<|>>|\[|\]|/[^\s/\[\]<>()]+|"
        rb"[-+]?(?:\d+\.\d*|\.\d+|\d+)|[A-Za-z*']+|[^\s]"
    )
    number_re = re.compile(rb"[-+]?(?:\d+\.\d*|\.\d+|\d+)")
    stroke_ops = {b"S", b"s", b"B", b"B*", b"b", b"b*"}
    widths = set()
    stack = []
    width = 1.0
    operands = []
    for token in token_re.findall(content_bytes):
        if number_re.fullmatch(token):
            try:
                operands.append(float(token))
            except Exception:
                pass
            continue
        if token == b"q":
            stack.append(width)
            operands.clear()
            continue
        if token == b"Q":
            width = stack.pop() if stack else 1.0
            operands.clear()
            continue
        if token == b"w":
            if operands:
                candidate = operands[-1]
                if math.isfinite(candidate) and 0 <= candidate < 1000:
                    width = candidate
            operands.clear()
            continue
        if token in stroke_ops:
            if math.isfinite(width) and 0 < width < 1000:
                widths.add(round(width, 6))
            operands.clear()
            continue
        operands.clear()
    return widths


def _pdf_background(content_bytes):
    """Return (painted, fill_color_rgb, method_note) for the first page-sized rect."""
    if not content_bytes:
        return None, None, "no content stream"
    match = re.search(
        rb"0\s+0\s+m\s+([-+0-9.]+)\s+0\s+l\s+([-+0-9.]+)\s+([-+0-9.]+)\s+l\s+"
        rb"0\s+([-+0-9.]+)\s+l", content_bytes)
    if not match:
        return None, None, "no full-page rectangle path found"
    tail = content_bytes[match.end():match.end() + 120]
    paint = re.search(rb"h\s+(f\*|f|n|S|s|B|b|b\*)", tail)
    if not paint:
        return None, None, "rectangle path has no paint operator"
    operator = paint.group(1).decode("latin-1")
    painted = operator in ("f", "f*", "B", "b", "b*")
    prefix = content_bytes[max(0, match.start() - 600):match.start()]
    color_patterns = [
        (re.compile(rb"([-+0-9.]+)\s+g"), "gray"),
        (re.compile(rb"([-+0-9.]+)\s+([-+0-9.]+)\s+([-+0-9.]+)\s+rg"), "rgb"),
        (re.compile(rb"([-+0-9.]+)\s+([-+0-9.]+)\s+([-+0-9.]+)\s+([-+0-9.]+)\s+[kK]"), "cmyk"),
    ]
    fill_rgb = None
    last = None
    for pattern, kind in color_patterns:
        for m in pattern.finditer(prefix):
            if last is None or m.end() > last[2]:
                last = (m, kind, m.end())
    if last is not None:
        m, kind, _ = last
        try:
            if kind == "gray":
                v = max(0.0, min(1.0, float(m.group(1))))
                fill_rgb = [int(round(v * 255))] * 3
            elif kind == "rgb":
                fill_rgb = [int(round(max(0.0, min(1.0, float(m.group(i)))) * 255))
                            for i in (1, 2, 3)]
            else:
                c, m_, y, k = (max(0.0, min(1.0, float(m.group(i)))) for i in (1, 2, 3, 4))
                fill_rgb = [int(round(255 * (1 - c) * (1 - k))),
                            int(round(255 * (1 - m_) * (1 - k))),
                            int(round(255 * (1 - y) * (1 - k)))]
        except Exception:
            fill_rgb = None
    note = "first page-sized rectangle ends with '%s'; painted=%s" % (operator, painted)
    return painted, fill_rgb, note


def inspect_pdf(path, req):
    result = {
        "readable": {"available": True, "value": False,
                     "method": "PDF structural parse (stdlib): header, EOF, page tree, MediaBox, streams"},
        "format_detected": None,
        "physical": {"available": False, "value": None, "method": "MediaBox (points -> mm)"},
        "dpi": {"available": True, "value": None,
                "method": "effective dpi of embedded raster images (px / placed inches)"},
        "color": {"available": True, "value": None,
                  "method": "content-stream colour operators / Device* declarations"},
        "compression": {"available": True, "value": None,
                        "method": "PDF stream /Filter operators"},
        "transparency": {"available": True, "value": None,
                         "method": "first page-sized rectangle paint (opaque vs none) + ExtGState evidence"},
        "fonts": {"available": True, "value": None,
                  "method": "PDF font objects / BaseFont / FontFile / Type3"},
        "vector": {"available": True, "value": None,
                   "method": "content-stream path/text/image operators"},
        "line_widths": {"available": True, "value": None,
                        "method": "content-stream 'w' operators (points)"},
        "content": {"available": True, "value": None,
                    "method": "text/path/image operator counts"},
        "clipping": {"available": True, "value": None,
                     "method": "figure tight-bbox vs page size; optional render border check"},
        "background": {"available": True, "value": None,
                       "method": "first page-sized rectangle fill colour"},
        "render": {"available": True, "value": {"method": "structural parse only",
                                                "rendered": False}},
    }
    try:
        raw = Path(path).read_bytes()
    except Exception as exc:
        result["readable"]["error"] = str(exc)
        return result
    try:
        header_ok = raw.startswith(b"%PDF-")
        eof_ok = raw.rstrip().endswith(b"%%EOF")
        pages = len(re.findall(rb"/Type\s*/Page\b(?!s)", raw))
        media = re.search(rb"/MediaBox\s*\[\s*([-+0-9.]+)\s+([-+0-9.]+)\s+"
                          rb"([-+0-9.]+)\s+([-+0-9.]+)\s*\]", raw)
        media_box = None
        if media:
            try:
                x0, y0, x1, y1 = (float(media.group(i)) for i in (1, 2, 3, 4))
                media_box = [x0, y0, x1, y1]
                width_pt = abs(x1 - x0)
                height_pt = abs(y1 - y0)
                result["physical"] = {
                    "available": True,
                    "value": {"width_mm": round(width_pt / 72.0 * 25.4, 4),
                              "height_mm": round(height_pt / 72.0 * 25.4, 4),
                              "width_pt": round(width_pt, 4),
                              "height_pt": round(height_pt, 4),
                              "pages": pages},
                    "method": "MediaBox (points -> mm)",
                }
            except Exception:
                media_box = None
        streams, content, filters = _pdf_decode_streams(raw)
        content_bytes = b"\n".join(content)
        text_ops = len(re.findall(rb"(?<![A-Za-z])(Tj|TJ)(?![A-Za-z])", content_bytes))
        path_ops = len(re.findall(rb"(?<![A-Za-z])(m|l|c|re)(?![A-Za-z])", content_bytes))
        paint_ops = len(re.findall(rb"(?<![A-Za-z])(S|s|f|f\*|B|b|b\*)(?![A-Za-z])",
                                   content_bytes))
        header = raw[:8].decode("latin-1", "replace")
        result["format_detected"] = "PDF" if header_ok else None
        readable = bool(header_ok and eof_ok and pages >= 1 and media)
        result["readable"]["value"] = readable
        result["readable"]["details"] = {
            "header": header, "eof_marker": eof_ok, "pages": pages,
            "media_box_pt": media_box, "header_ok": header_ok,
            "filter_names": sorted(filters), "decoded_streams": len(streams),
            "content_streams": len(content),
        }
        result["readable"]["error"] = None if readable else \
            "PDF 结构不完整（header/eof/page/MediaBox）"
        result["render"]["value"]["rendered"] = False
        result["render"]["value"]["method"] = "structural parse only"

        images = _pdf_extract_images(raw, content)
        result["vector"] = {
            "available": True,
            "value": {
                "vector_elements": path_ops,
                "path_paint_ops": paint_ops,
                "text_ops": text_ops,
                "raster_images": len(images),
                "is_vector": path_ops > 0 or text_ops > 0,
            },
            "method": "content-stream path/text/image operators",
        }
        result["content"] = {
            "available": True,
            "value": bool(text_ops or path_ops or images),
            "method": "text/path/image operator counts",
        }
        result["dpi"]["value"] = {
            "raster_images": images,
            "effective_dpi": None,
            "note": "vector-only PDF has no fixed raster dpi" if not images
            else "see raster_images",
        }
        dpis = []
        for image in images:
            eff = image.get("effective_dpi")
            if eff and eff.get("x"):
                dpis.append(eff["x"])
        if dpis:
            result["dpi"]["value"]["effective_dpi"] = {
                "min": round(min(dpis), 3), "values": sorted(round(v, 3) for v in dpis),
            }

        # fonts
        names = set()
        for match in re.finditer(rb"/BaseFont\s*/([^\s/<>\[\]()]+)", raw):
            name = match.group(1).decode("latin-1", "replace")
            names.add(re.sub(r"^[A-Z]{6}\+", "", name))
        for match in re.finditer(rb"/FontName\s*/([^\s/<>\[\]()]+)", raw):
            name = match.group(1).decode("latin-1", "replace")
            names.add(re.sub(r"^[A-Z]{6}\+", "", name))
        font_files = {
            "FontFile": len(re.findall(rb"/FontFile\b", raw)),
            "FontFile2": len(re.findall(rb"/FontFile2\b", raw)),
            "FontFile3": len(re.findall(rb"/FontFile3\b", raw)),
        }
        type3 = len(re.findall(rb"/Subtype\s*/Type3\b", raw))
        font_descriptors = len(re.findall(rb"/Type\s*/FontDescriptor\b", raw))
        types = []
        if type3:
            types.append("Type3")
        if font_files["FontFile2"]:
            types.append("TrueType (Type 42 / FontFile2)")
        if font_files["FontFile3"]:
            types.append("OpenType/CFF (FontFile3)")
        if font_files["FontFile"]:
            types.append("Type1 (FontFile)")
        embedded_count = type3 + font_files["FontFile"] + font_files["FontFile2"] + \
            font_files["FontFile3"]
        fonts_embedded = None
        if names:
            fonts_embedded = embedded_count >= len(names)
        result["fonts"] = {
            "available": True,
            "value": {
                "names": sorted(names),
                "embedded": fonts_embedded,
                "types": types,
                "evidence": {"fontfile": font_files, "type3": type3,
                             "font_descriptors": font_descriptors,
                             "distinct_font_names": len(names)},
                "text_present": text_ops > 0,
            },
            "method": "PDF font objects / BaseFont / FontFile / Type3",
        }

        # colors
        rg = len(re.findall(rb"(?<![A-Za-z])(rg|RG)(?![A-Za-z])", content_bytes))
        cmyk = len(re.findall(rb"(?<![A-Za-z])(k|K)(?![A-Za-z])", content_bytes))
        gray = len(re.findall(rb"(?<![A-Za-z])(g|G)(?![A-Za-z])", content_bytes))
        device_rgb = len(re.findall(rb"/DeviceRGB\b", raw))
        device_cmyk = len(re.findall(rb"/DeviceCMYK\b", raw))
        device_gray = len(re.findall(rb"/DeviceGray\b", raw))
        if device_cmyk or cmyk:
            color_base = "CMYK" if not (device_rgb or rg) else "MIXED"
        elif device_rgb or rg:
            color_base = "RGB"
        elif device_gray or gray:
            color_base = "GRAY"
        else:
            color_base = "UNKNOWN"
        result["color"] = {
            "available": True,
            "value": {
                "base": color_base,
                "operators": {"rg": rg, "k": cmyk, "g": gray},
                "device_declarations": {"RGB": device_rgb, "CMYK": device_cmyk,
                                        "Gray": device_gray},
            },
            "method": "content-stream colour operators / Device* declarations",
        }

        # compression
        all_filters = sorted(filters)
        if not all_filters:
            canonical = "none"
        elif any(f in ("DCTDecode", "JPXDecode") for f in all_filters) and \
                not any(f in ("FlateDecode", "LZWDecode") for f in all_filters):
            canonical = "jpeg"
        elif "FlateDecode" in all_filters:
            canonical = "flate"
        elif "LZWDecode" in all_filters:
            canonical = "lzw"
        elif "RunLengthDecode" in all_filters:
            canonical = "runlength"
        else:
            canonical = ",".join(all_filters)
        result["compression"] = {
            "available": True,
            "value": {"canonical": canonical, "filters": all_filters,
                      "lossless_only": set(all_filters) <= {"FlateDecode",
                                                            "ASCII85Decode", "LZWDecode"}},
            "method": "PDF stream /Filter operators",
        }

        # line widths: only widths that are active when a path is actually stroked
        widths = _pdf_stroke_widths(content_bytes)
        result["line_widths"] = {
            "available": True,
            "value": {"pt": sorted(widths)},
            "method": "content-stream 'w' operators at stroke paint ops (points)",
        }

        # transparency / background
        painted, fill_rgb, note = _pdf_background(content_bytes)
        alpha_values = []
        for match in re.finditer(rb"/(?:ca|CA)\s+([-+0-9.]+)", raw):
            try:
                alpha_values.append(float(match.group(1)))
            except Exception:
                pass
        background_transparent = None
        if painted is True:
            background_transparent = False
        elif painted is False:
            background_transparent = True
        result["transparency"] = {
            "available": True,
            "value": {
                "transparent": background_transparent,
                "has_alpha_state": any(v < 0.999 for v in alpha_values),
                "min_alpha_operator": min(alpha_values) if alpha_values else None,
                "evidence": {
                    "background_paint": painted,
                    "background_fill_rgb": fill_rgb,
                    "note": note,
                },
            },
            "method": "first page-sized rectangle paint (opaque vs none) + ExtGState evidence",
        }
        result["background"] = {
            "available": fill_rgb is not None,
            "value": {"fill_rgb": fill_rgb} if fill_rgb is not None else None,
            "method": "first page-sized rectangle fill colour",
        }
    except Exception as exc:
        result["readable"]["value"] = False
        result["readable"]["error"] = "%s: %s\n%s" % (
            type(exc).__name__, exc, traceback.format_exc(limit=6))
    return result


def inspect_eps(path, req):
    result = {
        "readable": {"available": True, "value": False,
                     "method": "EPS structural parse (header, BoundingBox, EOF)"},
        "format_detected": None,
        "physical": {"available": False, "value": None,
                     "method": "HiResBoundingBox / BoundingBox (points -> mm)"},
        "dpi": {"available": True, "value": None,
                "method": "EPS embedded raster dpi is not parsed reliably here"},
        "color": {"available": True, "value": None,
                  "method": "setrgbcolor/setcmykcolor/setgray operator counts"},
        "compression": {"available": True, "value": None,
                        "method": "PostScript /Filter declarations"},
        "transparency": {"available": True, "value": None,
                         "method": "PostScript transparency operators / backend support"},
        "fonts": {"available": True, "value": None,
                  "method": "/FontName, /FontType, FontFile/eexec evidence"},
        "vector": {"available": True, "value": None,
                   "method": "PostScript path/text/image operators"},
        "line_widths": {"available": True, "value": None,
                        "method": "setlinewidth operands (points)"},
        "content": {"available": True, "value": None,
                    "method": "text/path/image operator counts"},
        "clipping": {"available": True, "value": None,
                     "method": "figure tight-bbox vs page size; optional render border check"},
        "render": {"available": True, "value": {"method": "structural parse only",
                                                "rendered": False}},
    }
    try:
        raw = Path(path).read_bytes()
    except Exception as exc:
        result["readable"]["error"] = str(exc)
        return result
    try:
        text = raw.decode("latin-1", "replace")
        header_ok = text.lstrip().startswith("%!PS-Adobe-") or text.lstrip().startswith("%!")
        eof_ok = text.rstrip().endswith("%%EOF")
        has_showpage = bool(re.search(r"(?<![A-Za-z])showpage(?![A-Za-z])", text))
        bbox = None
        hires = re.search(r"%%HiResBoundingBox:\s*([-+0-9.]+)\s+([-+0-9.]+)\s+"
                          r"([-+0-9.]+)\s+([-+0-9.]+)", text)
        plain = re.search(r"%%BoundingBox:\s*([-+0-9.]+)\s+([-+0-9.]+)\s+"
                          r"([-+0-9.]+)\s+([-+0-9.]+)", text)
        chosen = hires or plain
        if chosen:
            try:
                x0, y0, x1, y1 = (float(chosen.group(i)) for i in (1, 2, 3, 4))
                bbox = [x0, y0, x1, y1]
                width_pt = abs(x1 - x0)
                height_pt = abs(y1 - y0)
                result["physical"] = {
                    "available": True,
                    "value": {"width_mm": round(width_pt / 72.0 * 25.4, 4),
                              "height_mm": round(height_pt / 72.0 * 25.4, 4),
                              "width_pt": round(width_pt, 4),
                              "height_pt": round(height_pt, 4),
                              "source": "HiResBoundingBox" if hires else "BoundingBox"},
                    "method": "HiResBoundingBox / BoundingBox (points -> mm)",
                }
            except Exception:
                bbox = None
        result["format_detected"] = "EPS" if header_ok and (bbox is not None) else None
        # matplotlib's EPS writer ends with showpage and no %%EOF; accept either
        readable = bool(header_ok and bbox is not None and (eof_ok or has_showpage))
        result["readable"]["value"] = readable
        result["readable"]["details"] = {
            "header": text[:40].splitlines()[0] if text.splitlines() else "",
            "eof_marker": eof_ok, "bbox_pt": bbox,
            "hi_res_bbox": bool(hires), "has_showpage": has_showpage,
            "eof_or_showpage": bool(eof_ok or has_showpage),
        }
        result["readable"]["error"] = None if readable else \
            "EPS 结构不完整（header/BoundingBox 且需 showpage 或 %%EOF）"

        show = len(re.findall(r"(?<![A-Za-z])show(?![A-Za-z])", text))
        path_ops = len(re.findall(r"(?<![A-Za-z])[mlc](?![A-Za-z])", text))
        image_ops = len(re.findall(r"(?<![A-Za-z])(colorimage|imagemask|image)"
                                   r"(?![A-Za-z])", text))
        image_type_count = len(re.findall(r"/ImageType\s+\d", text))
        vectors = {
            "vector_elements": path_ops,
            "text_ops": show,
            "raster_images": max(image_ops, image_type_count),
            "is_vector": bool(path_ops or show),
        }
        result["vector"] = {"available": True, "value": vectors,
                            "method": "PostScript path/text/image operators"}
        result["content"] = {"available": True,
                             "value": bool(show or path_ops or image_ops),
                             "method": "text/path/image operator counts"}
        result["dpi"]["value"] = {
            "raster_images": vectors["raster_images"],
            "effective_dpi": None,
            "note": "EPS raster placement/dpi not parsed reliably by this script",
        }
        types = sorted(set(int(v) for v in re.findall(r"/FontType\s+(\d+)", text)))
        names = set()
        for match in re.finditer(r"/FontName\s*/([^\s/<>\[\]()]+)", text):
            names.add(re.sub(r"^[A-Z]{6}\+", "", match.group(1)))
        fontfile = len(re.findall(r"/FontFile", text))
        beginfont = text.count("%%BeginFont")
        eexec = text.count("eexec")
        embedded = None
        if types or names:
            embedded = bool(types or fontfile or beginfont or eexec)
        result["fonts"] = {
            "available": True,
            "value": {
                "names": sorted(names),
                "types": types,
                "embedded": embedded,
                "evidence": {"fontfile": fontfile, "beginfont": beginfont,
                             "eexec": eexec},
                "text_present": show > 0,
            },
            "method": "/FontName, /FontType, FontFile/eexec evidence",
        }
        rgb = len(re.findall(r"setrgbcolor", text))
        cmyk = len(re.findall(r"setcmykcolor", text))
        gray = len(re.findall(r"setgray", text))
        if cmyk and not rgb:
            color_base = "CMYK"
        elif rgb:
            color_base = "RGB"
        elif gray:
            color_base = "GRAY"
        else:
            color_base = "UNKNOWN"
        result["color"] = {
            "available": True,
            "value": {"base": color_base,
                      "operators": {"setrgbcolor": rgb, "setcmykcolor": cmyk,
                                    "setgray": gray}},
            "method": "setrgbcolor/setcmykcolor/setgray operator counts",
        }
        filters = sorted(set(re.findall(r"/([A-Za-z0-9]+Decode)", text)))
        canonical = "none"
        if filters:
            if any(f in ("DCTDecode", "JPXDecode") for f in filters):
                canonical = "jpeg"
            elif "FlateDecode" in filters:
                canonical = "flate"
            elif "LZWDecode" in filters:
                canonical = "lzw"
            else:
                canonical = ",".join(filters)
        result["compression"] = {
            "available": True,
            "value": {"canonical": canonical, "filters": filters,
                      "lossless_only": set(filters) <= {"FlateDecode", "ASCII85Decode",
                                                        "LZWDecode"}},
            "method": "PostScript /Filter declarations",
        }
        widths = set()
        for match in re.finditer(r"([-+0-9.]+)\s+setlinewidth", text):
            try:
                value = float(match.group(1))
            except Exception:
                continue
            if 0 < value < 1000:
                widths.add(round(value, 6))
        result["line_widths"] = {
            "available": True,
            "value": {"pt": sorted(widths)},
            "method": "setlinewidth operands (points)",
        }
        transparency_ops = len(re.findall(r"setalpha|setopacity", text))
        result["transparency"] = {
            "available": True,
            "value": {
                "transparent": False,
                "supported": False,
                "transparency_ops": transparency_ops,
                "note": "EPS/PostScript has no standard alpha; transparency is not "
                        "representable. Matplotlib warns and renders partially "
                        "transparent artists opaque.",
            },
            "method": "PostScript transparency operators / backend support",
        }
        result["render"]["value"]["method"] = "structural parse only"
    except Exception as exc:
        result["readable"]["value"] = False
        result["readable"]["error"] = "%s: %s\n%s" % (
            type(exc).__name__, exc, traceback.format_exc(limit=6))
    return result


# ---------------------------------------------------------------------------
# optional renderer (Ghostscript)
# ---------------------------------------------------------------------------

def find_ghostscript():
    for name in ("gs", "gswin64c", "gswin32c"):
        found = shutil.which(name)
        if found:
            return found
    return None


def ghostscript_render(gs, src, dst_png, fmt, timeout=90):
    cmd = [gs, "-q", "-dBATCH", "-dNOPAUSE", "-dSAFER", "-sDEVICE=png16m",
           "-r72", "-dFirstPage=1", "-dLastPage=1",
           "-sOutputFile=" + str(dst_png)]
    if fmt == "EPS":
        cmd.append("-dEPSCrop")
    cmd.append(str(src))
    try:
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=timeout)
    except Exception as exc:
        return {"ran": False, "error": "%s: %s" % (type(exc).__name__, exc),
                "command": cmd}
    return {
        "ran": True, "returncode": proc.returncode,
        "stderr": proc.stderr.decode("utf-8", "replace")[-1000:],
        "stdout": proc.stdout.decode("utf-8", "replace")[-500:],
        "output_exists": Path(dst_png).exists(), "command": cmd,
    }


def ghostscript_convert_color(gs, src, dst, fmt, color_mode, timeout=180):
    device = "pdfwrite" if fmt == "PDF" else "eps2write"
    strategy = "CMYK" if color_mode == "CMYK" else "Gray"
    process = "DeviceCMYK" if color_mode == "CMYK" else "DeviceGray"
    cmd = [gs, "-q", "-dBATCH", "-dNOPAUSE", "-dSAFER", "-sDEVICE=" + device,
           "-dCompatibilityLevel=1.4", "-sColorConversionStrategy=" + strategy,
           "-sProcessColorModel=" + process, "-sOutputFile=" + str(dst), str(src)]
    if fmt == "EPS":
        cmd.append("-dEPSCrop")
    try:
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=timeout)
    except Exception as exc:
        return {"ran": False, "error": "%s: %s" % (type(exc).__name__, exc),
                "command": cmd}
    return {"ran": True, "returncode": proc.returncode,
            "output_exists": Path(dst).exists(), "command": cmd,
            "stderr": proc.stderr.decode("utf-8", "replace")[-800:]}


# ---------------------------------------------------------------------------
# export
# ---------------------------------------------------------------------------

TIFF_COMPRESSION_TO_PIL = {
    None: "tiff_lzw", "lzw": "tiff_lzw", "none": "raw",
    "flate": "tiff_adobe_deflate", "packbits": "packbits", "jpeg": "jpeg",
    "ccitt": "tiff_ccitt",
}


def _tiff_mode_for(req):
    base = req.get("color_mode")
    transparent = req.get("transparent")
    if base == "CMYK":
        return "CMYK"
    if base == "GRAY":
        return "LA" if transparent else "L"
    if base == "RGBA":
        return "RGBA"
    if transparent:
        return "RGBA"
    return "RGB"


def write_tiff_from_pil(image, target, req, dpi, work_dir, export_info):
    """Convert + save a final TIFF with the requested mode/compression/dpi."""
    from PIL import Image
    mode = _tiff_mode_for(req)
    compression = req.get("compression")
    pil_compression = TIFF_COMPRESSION_TO_PIL.get(compression, "tiff_lzw")
    if compression is None:
        pil_compression = "tiff_lzw"
        export_info["defaults_used"].append("compression: lzw (TIFF 默认无损压缩)")
    working = image
    if mode == "CMYK":
        working = image.convert("RGB").convert("CMYK")
    elif mode == "LA":
        working = image.convert("LA")
    elif mode == "L":
        working = image.convert("L")
    elif mode == "RGBA":
        working = image.convert("RGBA")
    else:
        working = image.convert("RGB")
    if pil_compression == "jpeg" and working.mode in ("RGBA", "LA"):
        # JPEG cannot store an alpha channel; keep the file exportable and be honest
        export_info["notes"].append(
            "TIFF JPEG 压缩不支持透明通道；已丢弃 alpha 通道（透明度检查将失败）")
        working = working.convert("RGB" if working.mode == "RGBA" else "L")
    attempts = []
    max_bytes = req.get("max_file_size_bytes")
    qualities = [90] if compression == "jpeg" else [None]
    if compression == "jpeg" and max_bytes:
        qualities = [90, 80, 70, 55, 40]
    chosen_quality = None
    for quality in qualities:
        kwargs = {"format": "TIFF", "compression": pil_compression,
                  "dpi": (float(dpi), float(dpi))}
        if quality is not None:
            kwargs["quality"] = quality
        try:
            working.save(target, **kwargs)
        except Exception as exc:
            export_info["notes"].append("TIFF 保存失败（compression=%s）: %s" %
                                        (pil_compression, exc))
            if pil_compression != "tiff_lzw":
                pil_compression = "tiff_lzw"
                kwargs["compression"] = pil_compression
                working.save(target, **kwargs)
            else:
                raise
        size = os.path.getsize(target)
        attempts.append({"compression": pil_compression, "mode": working.mode,
                         "quality": quality, "size_bytes": size})
        chosen_quality = quality
        if not max_bytes or size <= max_bytes or quality is None:
            break
    if max_bytes and os.path.getsize(target) > max_bytes and compression is None:
        # compression was not constrained: try a more efficient lossless option
        try:
            working.save(target, format="TIFF", compression="tiff_adobe_deflate",
                         dpi=(float(dpi), float(dpi)))
            attempts.append({"compression": "tiff_adobe_deflate", "mode": working.mode,
                             "quality": None, "size_bytes": os.path.getsize(target)})
            export_info["notes"].append("未指定压缩方式但超出大小限制，改用 Deflate 重存")
        except Exception as exc:
            export_info["notes"].append("Deflate 重存失败: %s" % exc)
    export_info["tiff"] = {
        "mode": working.mode, "compression": pil_compression,
        "quality": chosen_quality, "attempts": attempts,
    }


def rasterize_figure_png(figure, work_dir, dpi, transparent, warnings_list):
    png = Path(work_dir) / "rasterized.png"
    kwargs = {"format": "png", "dpi": dpi, "bbox_inches": None}
    if transparent is not None:
        kwargs["transparent"] = bool(transparent)
    capture(warnings_list, figure.savefig, png, **kwargs)
    return png


def export_matplotlib(figure, req, target, dpi, work_dir, warnings_list, export_info):
    from PIL import Image
    fmt = req["format"]
    params = {}
    transparent = req.get("transparent")
    if fmt == "TIFF":
        png = rasterize_figure_png(figure, work_dir, dpi, transparent, warnings_list)
        with Image.open(png) as raster:
            raster.load()
            image = raster.copy()
        write_tiff_from_pil(image, target, req, dpi, work_dir, export_info)
        params = {"intermediate": "PNG rendered at %s dpi" % dpi,
                  "final": "TIFF via Pillow"}
        export_info["attempts"].append({"engine": "matplotlib->Pillow", "action": "tiff"})
        return params

    if fmt == "PDF" and req.get("compression") == "jpeg":
        # whole-page rasterisation is the only way to obtain DCTDecode from this stack
        png = rasterize_figure_png(figure, work_dir, dpi, transparent, warnings_list)
        with Image.open(png) as raster:
            raster.load()
            image = raster.copy()
        image.convert("RGB").save(target, "PDF", resolution=float(dpi))
        export_info["attempts"].append({"engine": "Pillow", "action": "rasterized PDF"})
        export_info["notes"].append(
            "PDF 压缩要求 jpeg：整页栅格化后用 Pillow 写 PDF；矢量与字体保留不适用")
        export_info["rasterized_pdf"] = True
        export_info["source_border"] = border_stats(image)
        return {"intermediate": "PNG", "final": "rasterized PDF (Pillow)"}

    if fmt == "EPS" and req.get("compression") == "jpeg":
        raise FatalError("EPS 的整页 JPEG 压缩不在本技能支持范围内；请改用 TIFF/PDF 或去掉该要求")

    save_kwargs = {"format": fmt.lower(), "dpi": dpi, "bbox_inches": None}
    if transparent is not None:
        save_kwargs["transparent"] = bool(transparent)
    metadata = {}
    if req.get("title"):
        metadata["Title"] = str(req["title"])
    if req.get("author"):
        metadata["Author"] = str(req["author"])
    if metadata and fmt == "PDF":
        save_kwargs["metadata"] = metadata
    capture(warnings_list, figure.savefig, target, **save_kwargs)
    export_info["attempts"].append({"engine": "matplotlib",
                                    "action": "savefig " + fmt.lower()})
    params = {"savefig": {k: v for k, v in save_kwargs.items()}}
    return params


def _prepare_pil_image(image, req, export_info, warnings_list):
    dpi = req.get("dpi")
    if dpi is None:
        try:
            existing = image.info.get("dpi")
            dpi = float(existing[0]) if existing else None
        except Exception:
            dpi = None
        if not dpi:
            dpi = 300.0
            export_info["defaults_used"].append("dpi: 300 (PIL 输入未给分辨率)")
    width_mm = req.get("width_mm")
    height_mm = req.get("height_mm")
    if width_mm or height_mm:
        old_w, old_h = image.size
        target_w = int(round(width_mm / 25.4 * dpi)) if width_mm else None
        target_h = int(round(height_mm / 25.4 * dpi)) if height_mm else None
        if target_w and not target_h:
            target_h = max(1, int(round(old_h * target_w / old_w)))
            export_info["notes"].append("仅给定宽度，高度按源位图宽高比缩放")
        if target_h and not target_w:
            target_w = max(1, int(round(old_w * target_h / old_h)))
            export_info["notes"].append("仅给定高度，宽度按源位图宽高比缩放")
        if target_w and target_h and (target_w, target_h) != (old_w, old_h):
            if getattr(image, "is_animated", False):
                image = image.convert("RGBA")
            image = image.resize((target_w, target_h))
            export_info["resampled"] = {
                "from_px": [old_w, old_h], "to_px": [target_w, target_h],
                "note": "PIL 输入位图按目标物理尺寸/dpi 重采样；重采样不代表恢复原生高分辨率细节",
            }
    return image, dpi


def export_pil_image(image, req, target, dpi, work_dir, warnings_list, export_info):
    fmt = req["format"]
    if fmt == "TIFF":
        write_tiff_from_pil(image, target, req, dpi, work_dir, export_info)
        return {"final": "TIFF via Pillow", "source": "PIL.Image returned by make_figure"}
    if fmt == "PDF":
        if req.get("transparent"):
            export_info["notes"].append("PIL 输入转 PDF 不支持透明背景；透明度检查将失败")
        working = image
        base = req.get("color_mode")
        if base == "GRAY":
            working = image.convert("L")
        elif base == "CMYK":
            working = image.convert("RGB").convert("CMYK")
        else:
            working = image.convert("RGB")
        if req.get("compression") and req.get("compression") not in ("jpeg", None):
            export_info["notes"].append(
                "PIL 输入的 PDF 由 Pillow 写入（DCTDecode）；无法满足 %s 压缩要求"
                % req.get("compression"))
        working.save(target, "PDF", resolution=float(dpi))
        export_info["attempts"].append({"engine": "Pillow", "action": "PDF"})
        export_info["source_border"] = border_stats(working)
        return {"final": "PDF via Pillow", "source": "PIL.Image returned by make_figure"}
    if fmt == "EPS":
        raise FatalError("PIL.Image 输入只支持 TIFF/PDF；EPS 需要 matplotlib 作图脚本")
    raise FatalError("不支持的导出格式: %s" % fmt)


# ---------------------------------------------------------------------------
# checks
# ---------------------------------------------------------------------------

def _norm_font_name(value):
    name = str(value).strip().lower()
    name = re.sub(r"^[a-z]{6}\+", "", name)
    name = re.sub(r"[^a-z0-9]", "", name)
    return name


def _clamp_float(v, ndigits=4):
    try:
        return round(float(v), ndigits)
    except Exception:
        return None


def build_checks(req, obs, artist, warning_sink, export_info, norm_info, engine):
    checks = []
    raster_output = bool(
        engine == "pil"
        or export_info.get("rasterized_pdf")
        or req.get("rasterize") is True
    )

    def add(check_id, category, required, measured, passed, method, source,
            detail="", applicable=True):
        checks.append({
            "id": check_id,
            "category": category,
            "required": required,
            "measured": measured,
            "pass": bool(passed),
            "applicable": bool(applicable),
            "method": method,
            "source": source,
            "detail": detail,
        })

    readable = obs.get("readable", {})
    readable_ok = bool(readable.get("value"))
    add("readable", "integrity", True,
        {"readable": readable_ok, "method": readable.get("method"),
         "details": readable.get("details"), "error": readable.get("error")},
        readable_ok, readable.get("method", "unknown"), "file",
        "实际读取/解析生成的文件，而非信任导出调用返回值")

    fmt_actual = obs.get("format_detected")
    add("format", "format", req["format"],
        {"format_detected": fmt_actual, "magic_checked": bool(fmt_actual)},
        fmt_actual == req["format"], "file magic / parser", "file")

    expected_name = req["expected_name"]
    actual_name = Path(export_info.get("target", "")).name if export_info.get("target") else None
    rel_target = export_info.get("target_rel") or actual_name
    name_ok = bool(rel_target) and str(rel_target).replace("\\", "/") == expected_name
    add("file_name", "naming", {"file_name": req["file_name"],
                                "expected_path": expected_name},
        {"actual": rel_target or actual_name,
         "note": "按 requirements.file_name 写文件；缺少扩展名时按 format 补全"},
        name_ok, "path comparison", "export")

    suffix = Path(rel_target or "").suffix.lower()
    suffix_fmt = EXT_FORMAT.get(suffix)
    add("extension", "naming", {"format": req["format"], "extension": FORMAT_EXT[req["format"]]},
        {"actual_extension": suffix or None, "extension_implies": suffix_fmt},
        suffix_fmt == req["format"], "extension vs format", "export")

    # physical size
    if "width_mm" in req["provided"] or "height_mm" in req["provided"]:
        required = {}
        if "width_mm" in req["provided"]:
            required["width_mm"] = _clamp_float(req["width_mm"])
        if "height_mm" in req["provided"]:
            required["height_mm"] = _clamp_float(req["height_mm"])
        physical = obs.get("physical", {})
        measured = physical.get("value")
        passed = bool(physical.get("available") and measured)
        notes = []
        if passed:
            tol = req.get("size_tolerance_mm", 0.5)
            for key, mm_key in (("width_mm", "width_mm"), ("height_mm", "height_mm")):
                if key in required:
                    if abs(measured.get(mm_key, -1e9) - required[key]) > tol:
                        passed = False
                        notes.append("%s 偏差 %.3f mm > 容差 %.2f mm" %
                                     (key, abs(measured.get(mm_key, 0.0) - required[key]), tol))
        if not passed and not notes:
            notes.append("未能从文件实测物理尺寸")
        add("physical_size", "dimensions", required,
            {"measured": measured, "tolerance_mm": req.get("size_tolerance_mm", 0.5),
             "method": physical.get("method")},
            passed, physical.get("method", "unknown"), "file", "; ".join(notes))

    # dpi
    if "dpi" in req["provided"]:
        required_dpi = req["dpi"]
        measured_dpi = obs.get("dpi", {})
        detail = ""
        if req["format"] == "TIFF":
            value = measured_dpi.get("value") or {}
            passed = bool(measured_dpi.get("available") and value)
            measured_ok = []
            if passed:
                tol = req.get("dpi_tolerance", 0.5)
                for axis in ("x", "y"):
                    if abs(value.get(axis, -1e9) - required_dpi) > tol:
                        passed = False
                        measured_ok.append("%s dpi 偏差 %.3f" %
                                           (axis, abs(value.get(axis, 0.0) - required_dpi)))
                if measured_ok:
                    detail = "; ".join(measured_ok)
            add("dpi", "resolution", required_dpi,
                {"measured": value, "tolerance_dpi": req.get("dpi_tolerance", 0.5),
                 "method": measured_dpi.get("method")},
                passed, measured_dpi.get("method", "unknown"), "file", detail)
        elif req["format"] == "PDF":
            value = measured_dpi.get("value") or {}
            effective = value.get("effective_dpi")
            images = value.get("raster_images") or []
            if not images:
                add("dpi", "resolution", required_dpi,
                    {"measured": value, "applicable": False,
                     "note": "PDF 完全由矢量/文字组成，没有固定位图 dpi；矢量内容不因 dpi 要求失效"},
                    True, measured_dpi.get("method", "unknown"), "file",
                    "no raster images", applicable=False)
            elif effective:
                min_dpi = effective.get("min")
                passed = min_dpi is not None and \
                    min_dpi >= required_dpi - req.get("dpi_tolerance", 0.5)
                add("dpi", "resolution", required_dpi,
                    {"measured": value, "method": measured_dpi.get("method")},
                    passed, measured_dpi.get("method", "unknown"), "file",
                    "以嵌入位图的有效分辨率判断")
            else:
                add("dpi", "resolution", required_dpi,
                    {"measured": value, "error": "无法计算嵌入位图的有效分辨率"},
                    False, measured_dpi.get("method", "unknown"), "file",
                    "存在位图但无法实测有效 dpi")
        else:  # EPS
            value = measured_dpi.get("value") or {}
            images = value.get("raster_images") or 0
            if not images:
                add("dpi", "resolution", required_dpi,
                    {"measured": value, "applicable": False,
                     "note": "EPS 无栅格内容，dpi 不适用"},
                    True, measured_dpi.get("method", "unknown"), "file",
                    "no raster images", applicable=False)
            else:
                add("dpi", "resolution", required_dpi,
                    {"measured": value, "error": "本脚本无法从 EPS 可靠实测位图有效分辨率"},
                    False, measured_dpi.get("method", "unknown"), "file",
                    "EPS 含位图但无法实测有效 dpi")

    # color mode
    if "color_mode" in req["provided"]:
        required_mode = req["color_mode"]
        color = obs.get("color", {})
        value = color.get("value") or {}
        measured_base = value.get("base")
        measured_mode = value.get("mode")
        passed = False
        detail = ""
        if required_mode == "RGBA":
            passed = bool(value.get("has_alpha")) or measured_mode in ("RGBA", "LA", "PA")
        elif required_mode == "RGB":
            passed = measured_base == "RGB"
            if passed and measured_mode in ("RGBA", "LA") and req.get("transparent") is not True:
                passed = True  # base RGB, alpha tracked by the transparency check
        elif required_mode == "GRAY":
            passed = measured_base == "GRAY"
        elif required_mode == "CMYK":
            passed = measured_base == "CMYK"
        else:
            passed = False
            detail = "未知的 color_mode 要求"
        add("color_mode", "color", required_mode,
            {"measured": value, "method": color.get("method")},
            passed, color.get("method", "unknown"), "file", detail)

    # compression
    if "compression" in req["provided"]:
        required_comp = req["compression"]
        comp_obs = obs.get("compression", {})
        value = comp_obs.get("value") or {}
        measured_comp = value.get("canonical")
        filters = value.get("filters", [])
        passed = False
        detail = ""
        if req["format"] == "TIFF":
            passed = measured_comp == required_comp
            detail = "TIFF 以 tag 259 实测"
        elif req["format"] == "PDF":
            if required_comp == "none":
                passed = not filters
            elif required_comp == "flate":
                passed = "FlateDecode" in filters and value.get("lossless_only", False)
            elif required_comp == "jpeg":
                passed = "DCTDecode" in filters or "JPXDecode" in filters
            elif required_comp == "lzw":
                passed = "LZWDecode" in filters and value.get("lossless_only", False)
            else:
                passed = False
                detail = "PDF 不支持要求的压缩方式 %s" % required_comp
            detail = detail or "以 /Filter 实测: %s" % (", ".join(filters) or "无")
        elif req["format"] == "EPS":
            if required_comp == "none":
                passed = not filters
            elif required_comp == "flate":
                passed = "FlateDecode" in filters and value.get("lossless_only", False)
            elif required_comp == "jpeg":
                passed = "DCTDecode" in filters or "JPXDecode" in filters
            else:
                passed = False
                detail = "EPS 不支持要求的压缩方式 %s" % required_comp
            detail = detail or "以 PostScript /Filter 实测: %s" % (", ".join(filters) or "无")
        add("compression", "compression", required_comp,
            {"measured": value, "method": comp_obs.get("method")},
            passed, comp_obs.get("method", "unknown"), "file", detail)

    # fonts
    fonts_obs = obs.get("fonts")
    if fonts_obs is None:
        # raster formats: use artist fonts when available
        fonts_obs = {
            "available": bool(artist.get("available")),
            "value": {
                "names": artist.get("fonts", []),
                "embedded": None,
                "types": [],
                "text_present": bool(artist.get("fonts")),
                "source": "figure objects",
            },
            "method": "matplotlib Text artists (raster output stores no font objects)",
        }
    fonts_value = fonts_obs.get("value") or {}
    if "font_family" in req["provided"]:
        required_font = req["font_family"]
        names = fonts_value.get("names") or []
        measured_norm = [_norm_font_name(n) for n in names]
        wanted = _norm_font_name(required_font)
        if not names and not fonts_value.get("text_present"):
            if raster_output:
                add("font_family", "fonts", required_font,
                    {"measured_fonts": names, "text_present": False,
                     "method": fonts_obs.get("method"),
                     "note": "输出已被栅格化，文件内没有字体对象，无法满足/验证字体族要求"},
                    False, fonts_obs.get("method", "unknown"), "file",
                    "栅格化输出丢失了字体信息")
            else:
                add("font_family", "fonts", required_font,
                    {"measured_fonts": names, "text_present": False,
                     "method": fonts_obs.get("method")},
                    True, fonts_obs.get("method", "unknown"), "file",
                    "图中没有可见文字，字体要求不适用", applicable=False)
        else:
            passed = wanted in measured_norm if wanted else False
            add("font_family", "fonts", required_font,
                {"measured_fonts": names, "text_present": fonts_value.get("text_present"),
                 "method": fonts_obs.get("method")},
                passed, fonts_obs.get("method", "unknown"),
                "figure_object" if req["format"] == "TIFF" else "file",
                "" if passed else "实测字体中未找到要求的字体 %s" % required_font)

    if "embed_fonts" in req["provided"]:
        required_embed = req["embed_fonts"]
        embedded = fonts_value.get("embedded")
        names = fonts_value.get("names") or []
        if req["format"] == "TIFF":
            add("font_embedding", "fonts", required_embed,
                {"embedded": None, "fonts": names, "applicable": False,
                 "note": "TIFF 已栅格化，不含字体对象；字体嵌入要求不适用"},
                True, "raster format", "figure_object",
                "栅格输出无字体对象", applicable=False)
        elif not names and not fonts_value.get("text_present"):
            if raster_output and required_embed is True and \
                    req["format"] in ("PDF", "EPS"):
                add("font_embedding", "fonts", required_embed,
                    {"embedded": embedded, "fonts": names,
                     "note": "输出已被栅格化，文件内没有字体对象"},
                    False, fonts_obs.get("method", "unknown"), "file",
                    "栅格化输出丢失了字体信息")
            else:
                add("font_embedding", "fonts", required_embed,
                    {"embedded": embedded, "fonts": names, "applicable": False},
                    True, fonts_obs.get("method", "unknown"), "file",
                    "图中没有文字，字体嵌入不适用", applicable=False)
        else:
            passed = (embedded is required_embed) if embedded is not None else False
            add("font_embedding", "fonts", required_embed,
                {"embedded": embedded, "fonts": names,
                 "evidence": fonts_value.get("evidence"),
                 "method": fonts_obs.get("method")},
                passed, fonts_obs.get("method", "unknown"), "file",
                "" if passed else "字体嵌入状态与要求不符或无法确定")

    if "font_type" in req["provided"]:
        required_type = req["font_type"]
        types = fonts_value.get("types") or []
        if req["format"] == "TIFF":
            add("font_type", "fonts", required_type,
                {"types": types, "applicable": False,
                 "note": "栅格输出无字体类型"},
                True, "raster format", "figure_object", "不适用", applicable=False)
        elif req["format"] == "PDF":
            type_text = " ".join(types)
            if required_type == 3:
                passed = "Type3" in types
            else:
                passed = "TrueType" in type_text
            add("font_type", "fonts", required_type,
                {"types": types, "evidence": fonts_value.get("evidence"),
                 "method": fonts_obs.get("method")}, passed,
                fonts_obs.get("method", "unknown"), "file",
                "" if passed else "PDF 字体类型与要求不符（Type42 需 FontFile2/TrueType）")
        else:
            passed = required_type in types if types else False
            add("font_type", "fonts", required_type,
                {"types": types, "evidence": fonts_value.get("evidence"),
                 "method": fonts_obs.get("method")}, passed,
                fonts_obs.get("method", "unknown"), "file",
                "" if passed else "EPS 字体类型与要求不符")

    # transparency
    if "transparent" in req["provided"]:
        required_transparent = req["transparent"]
        trans_obs = obs.get("transparency", {})
        value = trans_obs.get("value") or {}
        measured_transparent = value.get("transparent")
        detail = ""
        applicable = True
        passed = False
        if req["format"] == "EPS" and required_transparent is True:
            applicable = False
            passed = False
            detail = "EPS/PostScript 不能表达透明背景；matplotlib 只警告并输出不透明内容"
        elif measured_transparent is None:
            passed = False
            detail = "无法从文件确定背景是否透明"
        else:
            passed = bool(measured_transparent) == bool(required_transparent)
            if not passed:
                detail = "背景透明状态与要求不符"
        add("transparency", "transparency", required_transparent,
            {"measured": value, "method": trans_obs.get("method")},
            passed, trans_obs.get("method", "unknown"), "file", detail,
            applicable=applicable)

    # line width
    if "line_width_pt" in req["provided"] or "max_line_width_pt" in req["provided"]:
        required_lw = req.get("line_width_pt")
        semantics = req.get("line_width_semantics") or "exact"
        file_widths = ((obs.get("line_widths") or {}).get("value") or {}).get("pt") or []
        artist_widths = artist.get("line_widths") or []
        if file_widths:
            widths = file_widths
            source = "file"
            method = (obs.get("line_widths") or {}).get("method", "file")
        elif artist_widths:
            widths = artist_widths
            source = "figure_object"
            method = "matplotlib stroke artists (file-based width not available)"
        else:
            widths = []
            source = "none"
            method = "no measurable stroke widths"
        detail = ""
        passed = bool(widths)
        if required_lw is not None and widths:
            tol = 0.02
            if semantics == "exact":
                bad = [w for w in widths if abs(w - required_lw) > tol]
                passed = not bad
                if bad:
                    detail = "存在不符合线宽 %.3f pt 的描边: %s" % (required_lw, bad[:8])
            elif semantics == "min":
                passed = min(widths) >= required_lw - tol
                if not passed:
                    detail = "最小线宽 %.3f pt 小于要求 %.3f pt" % (min(widths), required_lw)
            elif semantics == "max":
                passed = max(widths) <= required_lw + tol
                if not passed:
                    detail = "最大线宽 %.3f pt 大于要求 %.3f pt" % (max(widths), required_lw)
        if "max_line_width_pt" in req["provided"] and widths:
            max_allowed = req["max_line_width_pt"]
            if max_allowed is not None and max(widths) > max_allowed + 0.02:
                passed = False
                detail = (detail + "; " if detail else "") + \
                    "最大线宽 %.3f pt 超过上限 %.3f pt" % (max(widths), max_allowed)
        if not widths:
            detail = "未测得任何描边宽度（位图输入或解析失败）"
        add("line_width", "stroke", {
            "line_width_pt": required_lw, "semantics": semantics,
            "max_line_width_pt": req.get("max_line_width_pt"),
        }, {
            "pt": widths, "min_pt": min(widths) if widths else None,
            "max_pt": max(widths) if widths else None, "source": source,
            "applicable": bool(widths), "method": method,
        }, passed, method, source, detail)

    # file size
    if "max_file_size_bytes" in req["provided"]:
        size_bytes = obs.get("file_size", {}).get("size_bytes")
        max_bytes = req.get("max_file_size_bytes")
        passed = size_bytes is not None and max_bytes is not None and size_bytes <= max_bytes
        add("file_size", "size", {"max_bytes": max_bytes,
                                  "max_kb": _clamp_float(max_bytes / 1024.0, 2)},
            {"bytes": size_bytes,
             "kb": _clamp_float(size_bytes / 1024.0, 2) if size_bytes else None},
            passed, "os.stat of the generated file", "file",
            "" if passed else "文件大小超过限制或无法测量")

    # vector
    if "vector" in req["provided"] and req["vector"] is not None:
        required_vector = req["vector"]
        vector_obs = obs.get("vector", {})
        value = vector_obs.get("value") or {}
        if req["format"] == "TIFF":
            passed = required_vector is False
            detail = "TIFF 是栅格格式，无法保留矢量图元" if required_vector else ""
            add("vector", "vector", required_vector,
                {"measured": value, "method": vector_obs.get("method")},
                passed, vector_obs.get("method", "unknown"), "file", detail)
        elif required_vector is False:
            add("vector", "vector", required_vector,
                {"measured": value, "note": "vector=false 视为不要求保留矢量，不强制栅格化"},
                True, vector_obs.get("method", "unknown"), "file", "", applicable=False)
        else:
            passed = bool(value.get("is_vector")) and int(value.get("vector_elements", 0)) > 0
            add("vector", "vector", required_vector,
                {"measured": value, "method": vector_obs.get("method")},
                passed, vector_obs.get("method", "unknown"), "file",
                "" if passed else "未能实测到保留的矢量图元")

    if "rasterize" in req["provided"] and req["rasterize"] is not None:
        if req["rasterize"] is True:
            is_raster = bool(obs.get("format_detected") == "TIFF" or
                             (obs.get("vector", {}).get("value") or {}).get("raster_images"))
            add("rasterize", "vector", True,
                {"raster_images": (obs.get("vector", {}).get("value") or {})
                 .get("raster_images"), "format": obs.get("format_detected")},
                is_raster, "file inspection", "file",
                "整图栅格化要求（矢量化步骤在导出前完成）")
        else:
            add("rasterize", "vector", False,
                {"vector": obs.get("vector", {}).get("value")},
                True, "file inspection", "file", "不要求栅格化", applicable=False)

    # background (only when a colour can be measured)
    if "background" in req["provided"]:
        bg_required = str(req["background"])
        bg_value = None
        bg_method = None
        if obs.get("background", {}).get("available"):
            bg_value = (obs.get("background", {}).get("value") or {})
            bg_method = obs.get("background", {}).get("method")
        bg_measured = None
        if req["format"] == "TIFF" and bg_value:
            bg_measured = bg_value.get("modal_border_color_rgb")
        elif req["format"] == "PDF" and bg_value:
            bg_measured = bg_value.get("fill_rgb")
        required_rgb = _parse_color_to_rgb(bg_required)
        passed = False
        if required_rgb is not None and bg_measured is not None:
            passed = all(abs(int(a) - int(b)) <= 2 for a, b in zip(required_rgb, bg_measured))
            add("background", "color", {"color": bg_required, "rgb": required_rgb},
                {"measured_rgb": bg_measured, "method": bg_method}, passed,
                bg_method or "unknown", "file",
                "" if passed else "实测背景色与要求不符")
        elif bg_measured is not None:
            add("background", "color", {"color": bg_required},
                {"measured_rgb": bg_measured, "method": bg_method,
                 "note": "无法把要求颜色解析为 RGB，仅报告实测值"},
                False, bg_method or "unknown", "file", "无法比较背景色")
        else:
            add("background", "color", {"color": bg_required},
                {"measured": None, "method": bg_method,
                 "note": "已应用为图底色，但该格式未提供可靠的背景色实测"},
                True, bg_method or "not measured", "export",
                "背景色未做文件级验证（不作为失败）", applicable=False)

    # glyph coverage (matplotlib only)
    glyph_warnings = [w["message"] for w in warning_sink
                      if re.search(r"Glyph \d+ .*missing from font", w.get("message", ""))
                      or "missing from current font" in w.get("message", "")]
    if engine == "matplotlib":
        add("glyphs", "rendering", True,
            {"missing_glyph_warnings": len(glyph_warnings),
             "warnings": glyph_warnings[:20],
             "method": "matplotlib warnings captured during make_figure/draw/save"},
            not glyph_warnings, "captured draw/save warnings", "export",
            "" if not glyph_warnings else "存在缺失字形（特殊符号/字符可能丢失）")
    else:
        add("glyphs", "rendering", True,
            {"missing_glyph_warnings": 0, "applicable": False,
             "note": "PIL.Image 输入没有字体/字形诊断信息；无法验证"},
            True, "not applicable for PIL input", "export",
            "位图输入无法检测字形缺失", applicable=False)

    # clipping
    clipping_obs = obs.get("clipping") or {}
    layout = clipping_obs.get("layout") or {}
    border = clipping_obs.get("border") or {}
    overflow = layout.get("final_overflow_in")
    tolerance_in = 0.01
    passed = True
    details = []
    if overflow:
        worst = max(overflow.get(k, 0.0) for k in
                    ("left_in", "right_in", "bottom_in", "top_in"))
        if worst > tolerance_in:
            passed = False
            details.append("内容超出图幅 %.3f in（以无裁剪方式保存）" % worst)
    if border:
        ratio = border.get("border_content_ratio")
        if ratio is not None and ratio > 0.01:
            passed = False
            details.append("边框处非背景像素占比 %.3f%%（疑似裁切）" % (ratio * 100))
    if not overflow and not border:
        passed = False
        details.append("既没有图对象布局数据，也没有可渲染的边框数据；无法评估裁切")
    add("clipping", "completeness", "content must not be clipped",
        {"layout_overflow_in": overflow, "border": border,
         "tolerance_in": tolerance_in,
         "layout_attempts": (export_info.get("layout") or {}).get("attempts"),
         "method": clipping_obs.get("method")},
        passed, clipping_obs.get("method", "figure bbox / border analysis"),
        clipping_obs.get("source", "figure_object"), "; ".join(details))

    # non empty
    content_obs = obs.get("content") or {}
    content_value = content_obs.get("value")
    add("non_empty", "completeness", True,
        {"non_empty": content_value, "method": content_obs.get("method")},
        bool(content_value), content_obs.get("method", "unknown"), "file",
        "" if content_value else "文件内容为空或无法确认有绘制内容")

    # requirements coverage
    unmapped = norm_info.get("unmapped_keys") or []
    add("requirements_coverage", "requirements", "all requested requirement keys are interpreted",
        {"unmapped_keys": unmapped,
         "metadata_fields": norm_info.get("metadata_fields", []),
         "conflicts": norm_info.get("conflicts", [])},
        not unmapped, "requirement key normalisation", "requirements",
        "" if not unmapped else "存在未识别的技术要求字段，未验证: %s" % ", ".join(unmapped))

    return checks


def _parse_color_to_rgb(value):
    text = str(value).strip()
    try:
        from PIL import ImageColor
        return list(ImageColor.getrgb(text))[:3]
    except Exception:
        pass
    named = {
        "white": [255, 255, 255], "black": [0, 0, 0], "red": [255, 0, 0],
        "green": [0, 128, 0], "blue": [0, 0, 255], "gray": [128, 128, 128],
        "grey": [128, 128, 128],
    }
    if text.lower() in named:
        return named[text.lower()]
    m = re.match(r"^#([0-9a-fA-F]{6})$", text)
    if m:
        raw = m.group(1)
        return [int(raw[i:i + 2], 16) for i in (0, 2, 4)]
    return None


# ---------------------------------------------------------------------------
# preflight assembly / main
# ---------------------------------------------------------------------------

def _warning_summary(warning_sink):
    seen = set()
    entries = []
    for item in warning_sink:
        key = (item.get("category"), item.get("message"))
        if key in seen:
            continue
        seen.add(key)
        entries.append(item)
    return entries


def _categorize_warnings(warning_sink):
    buckets = {"glyph": [], "font": [], "transparency": [], "other": []}
    for item in _warning_summary(warning_sink):
        message = item.get("message", "")
        if re.search(r"Glyph \d+ .*missing from font", message) or \
                "missing from current font" in message:
            buckets["glyph"].append(message)
        elif "findfont" in message or "Font family" in message:
            buckets["font"].append(message)
        elif "does not support transparency" in message:
            buckets["transparency"].append(message)
        else:
            buckets["other"].append(message)
    return buckets


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Export a figure script according to requirements and verify the real file.")
    parser.add_argument("requirements", help="requirements JSON path")
    parser.add_argument("figure_script", help="Python script exposing make_figure()")
    parser.add_argument("output_dir", help="directory for the artwork and preflight.json")
    parser.add_argument("--strict", action="store_true",
                        help="exit 2 when preflight is written but not all checks pass")
    parser.add_argument("--quiet", action="store_true", help="only print the summary line")
    args = parser.parse_args(argv)

    req_path = Path(args.requirements)
    script_path = Path(args.figure_script)
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    preflight_path = out_dir / "preflight.json"

    warning_sink = []
    export_info = {
        "engine": None, "figure_type": None, "target": None, "target_rel": None,
        "attempts": [], "notes": [], "defaults_used": [], "layout": {},
        "environment": {},
    }
    req = None
    norm_info = None
    target = None
    obs = None
    artist = {"available": False, "fonts": [], "line_widths": []}
    checks = []
    all_pass = False
    fatal_error = None
    started = time.time()

    try:
        raw = json.loads(req_path.read_text(encoding="utf-8-sig"))
        req, norm_info = normalize_requirements(raw, str(req_path))

        # resolve target name inside output directory
        rel = Path(req["expected_name"])
        target = out_dir / rel
        try:
            target.resolve().relative_to(out_dir.resolve())
        except Exception:
            raise FatalError("file_name 解析后不在输出目录内: %s" % target)
        target.parent.mkdir(parents=True, exist_ok=True)
        export_info["target"] = str(target)
        export_info["target_rel"] = str(rel).replace("\\", "/")

        try:
            import PIL
            from PIL import Image  # noqa: F401
            export_info["environment"]["pillow"] = getattr(PIL, "__version__", None)
        except Exception:
            raise FatalError("需要 Pillow 才能检查和写入图像，请先安装 pillow")

        mpl = None
        try:
            mpl = prepare_matplotlib(req)
            export_info["environment"]["matplotlib"] = getattr(mpl, "__version__", None)
        except Exception as exc:
            export_info["notes"].append("matplotlib 不可用或初始化失败: %s" % exc)

        module, script_dir = load_figure_module(script_path, warning_sink)
        # enforce requirement rcParams again in case the script changed them on import
        if mpl is not None:
            try:
                prepare_matplotlib(req)
            except Exception:
                pass
        figure = call_make_figure(module, script_dir, warning_sink)
        kind = detect_figure_kind(figure)
        export_info["figure_type"] = kind

        # NOTE: tempfile.mkdtemp() produced directories this process could not write
        # into under the evaluation sandbox, so use an ordinary mkdir with a unique name.
        work_dir = out_dir / ("_export_tmp_%d_%s" % (os.getpid(), uuid.uuid4().hex[:8]))
        work_dir.mkdir(parents=True, exist_ok=True)
        export_info["work_dir"] = str(work_dir)
        try:
            dpi = req.get("dpi")
            if dpi is None:
                dpi = 300.0
                export_info["defaults_used"].append("dpi: 300 (requirements 未指定)")
            if kind == "matplotlib":
                export_info["engine"] = "matplotlib " + str(
                    export_info["environment"].get("matplotlib", ""))
                fit_figure_size(figure, req, export_info)
                try:
                    figure.set_dpi(float(dpi))
                except Exception:
                    pass
                if req.get("background"):
                    try:
                        figure.patch.set_facecolor(req["background"])
                    except Exception as exc:
                        export_info["notes"].append("背景色设置失败: %s" % exc)
                lw_info = apply_artist_linewidths(figure, req)
                export_info["line_width_application"] = lw_info

                if req.get("rasterize") is True:
                    # explicit rasterisation: produce an image and use the PIL export path
                    png = rasterize_figure_png(figure, work_dir, dpi,
                                               req.get("transparent"), warning_sink)
                    from PIL import Image as PILImage
                    with PILImage.open(png) as raster:
                        raster.load()
                        image = raster.copy()
                    image, _ = _prepare_pil_image(image, req, export_info, warning_sink)
                    export_pil_image(image, req, target, dpi, work_dir, warning_sink,
                                     export_info)
                    export_info["source_border"] = border_stats(image)
                    export_info["engine"] += " -> rasterized Pillow"
                    artist = {"available": False, "fonts": [], "line_widths": []}
                else:
                    layout_attempts, final_overflow = remediate_layout(
                        figure, warning_sink, req)
                    export_info["layout"] = {
                        "attempts": layout_attempts,
                        "final_overflow_in": final_overflow,
                    }
                    artist_linewidths = measure_artist_linewidths(figure)
                    artist = {
                        "available": True,
                        "kind": "matplotlib",
                        "fonts": measure_artist_fonts(figure),
                        "line_widths": artist_linewidths,
                    }
                    params = export_matplotlib(figure, req, target, dpi, work_dir,
                                               warning_sink, export_info)
                    export_info["params"] = params
            else:  # PIL
                export_info["engine"] = "Pillow"
                image, dpi = _prepare_pil_image(figure, req, export_info, warning_sink)
                if req.get("dpi") is None:
                    export_info["defaults_used"].append(
                        "dpi: %s (PIL 输入)" % dpi)
                export_pil_image(image, req, target, dpi, work_dir, warning_sink,
                                 export_info)
                artist = {"available": False, "kind": "pil", "fonts": [],
                          "line_widths": []}

            export_info["dpi_used"] = dpi

            # ---- inspect the actual file ----
            if req["format"] == "TIFF":
                obs = inspect_tiff(target, req)
            elif req["format"] == "PDF":
                obs = inspect_pdf(target, req)
            else:
                obs = inspect_eps(target, req)

            # if metrics needed for a requested property fall back to the figure
            if kind == "matplotlib" and not req.get("rasterize"):
                if req["format"] == "TIFF":
                    obs["fonts"] = {
                        "available": True,
                        "value": {"names": artist["fonts"], "embedded": None,
                                  "types": [], "text_present": bool(artist["fonts"]),
                                  "source": "figure text artists"},
                        "method": "matplotlib Text artists (raster output stores no font objects)",
                    }
                    obs["line_widths"] = {
                        "available": True,
                        "value": {"pt": artist["line_widths"]},
                        "method": "matplotlib stroke artists (raster output has no stroke metadata)",
                    }

            # whole-page rasterized PDF: use the source raster's border for clipping
            if req["format"] == "PDF" and export_info.get("source_border") and \
                    obs.get("clipping") is not None:
                stats = export_info["source_border"]
                obs["clipping"] = {
                    "available": True,
                    "value": None,
                    "layout": {
                        "final_overflow_in": (export_info.get("layout") or {})
                        .get("final_overflow_in"),
                    },
                    "border": {
                        "border_content_ratio": stats.get("border_content_ratio"),
                        "edge_content_ratios": stats.get("edge_content_ratios"),
                        "source": "source raster before whole-page rasterisation",
                    },
                    "method": "source raster border analysis",
                    "source": "source raster",
                }

            # color mode post-conversion via Ghostscript when requested and needed
            requested_color = req.get("color_mode")
            if req["format"] in ("PDF", "EPS") and requested_color in ("CMYK", "GRAY") \
                    and not req.get("rasterize"):
                measured_base = ((obs.get("color") or {}).get("value") or {}).get("base")
                if measured_base != requested_color:
                    gs = find_ghostscript()
                    if gs:
                        converted = work_dir / ("color_converted" + FORMAT_EXT[req["format"]])
                        conv = ghostscript_convert_color(gs, target, converted, req["format"],
                                                         requested_color)
                        export_info["attempts"].append(
                            {"engine": "Ghostscript", "action": "color_convert",
                             "to": requested_color, "result": {k: v for k, v in conv.items()
                                                              if k != "command"}})
                        if conv.get("ran") and conv.get("returncode") == 0 and \
                                converted.exists() and converted.stat().st_size > 0:
                            shutil.copyfile(converted, target)
                            export_info["notes"].append(
                                "使用 Ghostscript 将 %s 转换为 %s" %
                                (req["format"], requested_color))
                            # re-inspect after conversion
                            if req["format"] == "PDF":
                                obs = inspect_pdf(target, req)
                            else:
                                obs = inspect_eps(target, req)
                            if kind == "matplotlib" and req["format"] == "EPS":
                                pass
                        else:
                            export_info["notes"].append(
                                "Ghostscript 颜色转换失败，保留原文件（颜色检查将失败）")
                    else:
                        export_info["notes"].append(
                            "需要 %s 颜色空间但环境没有 Ghostscript；未做转换（颜色检查将失败）"
                            % requested_color)

            # if measurement still lacks font/line data, fill from artist
            if req["format"] in ("PDF", "EPS") and artist.get("available"):
                fval = (obs.get("fonts") or {}).get("value") or {}
                if not fval.get("names"):
                    obs["fonts"] = {
                        "available": True,
                        "value": {"names": artist["fonts"], "embedded": None,
                                  "types": [], "text_present": bool(artist["fonts"]),
                                  "source": "figure text artists"},
                        "method": "matplotlib Text artists (fallback; file fonts not found)",
                    }
                lval = (obs.get("line_widths") or {}).get("value") or {}
                if not lval.get("pt") and artist.get("line_widths"):
                    obs["line_widths"] = {
                        "available": True,
                        "value": {"pt": artist["line_widths"]},
                        "method": "matplotlib stroke artists (fallback; file widths not found)",
                    }

            # render test with Ghostscript if available
            gs = find_ghostscript()
            export_info["environment"]["ghostscript"] = gs
            obs["render"] = {
                "available": True,
                "value": {"method": "struct" if not gs else "ghostscript",
                          "rendered": False},
            }
            if gs and req["format"] in ("PDF", "EPS"):
                render_png = work_dir / "render.png"
                render = ghostscript_render(gs, target, render_png, req["format"])
                export_info["render"] = {k: v for k, v in render.items() if k != "command"}
                if render.get("ran") and render.get("returncode") == 0 and \
                        render_png.exists():
                    try:
                        from PIL import Image as PILImage
                        with PILImage.open(render_png) as rendered:
                            rendered.load()
                            obs["render"]["value"] = {
                                "method": "Ghostscript png16m at 72 dpi (page 1)",
                                "rendered": True, "size_px": list(rendered.size),
                            }
                            stats = border_stats(rendered)
                            if stats:
                                obs.setdefault("clipping", {})
                                layout = obs["clipping"].get("layout") or {}
                                layout["final_overflow_in"] = (
                                    (export_info.get("layout") or {}).get("final_overflow_in"))
                                obs["clipping"] = {
                                    "available": True,
                                    "value": {"border_content_ratio":
                                              stats["border_content_ratio"]},
                                    "layout": layout,
                                    "border": {
                                        "border_content_ratio": stats["border_content_ratio"],
                                        "edge_content_ratios": stats["edge_content_ratios"],
                                        "source": "ghostscript render at 72 dpi",
                                    },
                                    "method": "figure tight-bbox + rendered border analysis",
                                    "source": "figure_object+render",
                                }
                    except Exception as exc:
                        export_info["notes"].append("Ghostscript 渲染结果无法读取: %s" % exc)
                else:
                    export_info["notes"].append("Ghostscript 渲染失败（未宣称渲染通过）")
            else:
                # attach layout info for vector formats when available
                if obs.get("clipping") is not None and not obs["clipping"].get("border"):
                    obs["clipping"]["layout"] = {
                        "final_overflow_in": (export_info.get("layout") or {})
                        .get("final_overflow_in"),
                    }
                    obs["clipping"]["method"] = (
                        "matplotlib tight-bbox vs figure size (no PDF/EPS renderer available)"
                    )
                    obs["clipping"]["source"] = "figure_object"

            # TIFF clipping already carries border analysis; attach layout too
            if req["format"] == "TIFF" and obs.get("clipping") is not None:
                existing = obs["clipping"].get("value") or {}
                layout_obs = {
                    "final_overflow_in": (export_info.get("layout") or {})
                    .get("final_overflow_in"),
                }
                new_clipping = {
                    "available": obs["clipping"].get("available", True),
                    "value": existing,
                    "layout": layout_obs,
                    "border": existing if existing.get("border_content_ratio") is not None
                    else None,
                    "method": "figure tight-bbox + non-background border pixels",
                    "source": "figure_object+file",
                }
                obs["clipping"] = new_clipping

            # ---- file facts ----
            if req["format"] == "TIFF" and kind == "matplotlib":
                pass
            size_bytes = target.stat().st_size if target.exists() else None
            file_facts = {
                "path": str(target), "name": target.name,
                "format": req["format"], "size_bytes": size_bytes,
                "size_kb": _clamp_float(size_bytes / 1024.0, 2) if size_bytes else None,
                "sha256": _sha256_file(target) if target.exists() else None,
            }
            obs["file_size"] = file_facts

            export_info["finished_without_fatal_error"] = True
            checks = build_checks(req, obs, artist, warning_sink, export_info,
                                  norm_info, kind)
            all_pass = all(check["pass"] for check in checks)

        finally:
            shutil.rmtree(work_dir, ignore_errors=True)
            export_info.pop("work_dir", None)
    except FatalError as exc:
        fatal_error = str(exc)
    except Exception as exc:  # unexpected, still try to leave a preflight
        fatal_error = "%s: %s" % (type(exc).__name__, exc)
        traceback.print_exc()

    # ---------- write preflight (even on fatal failure) ----------
    failed = [check["id"] for check in checks if not check["pass"]]
    preflight = {
        "schema_version": PREFLIGHT_SCHEMA,
        "generated_at": _utc_now(),
        "tool": {"name": TOOL_NAME, "version": TOOL_VERSION},
        "environment": dict(export_info.get("environment") or {}),
        "requirements": {
            "path": str(req_path),
            "canonical": (norm_info or {}).get("canonical"),
            "aliases_used": (norm_info or {}).get("aliases_used"),
            "unmapped_keys": (norm_info or {}).get("unmapped_keys"),
            "metadata_fields": (norm_info or {}).get("metadata_fields"),
            "warnings": (norm_info or {}).get("warnings"),
            "conflicts": (norm_info or {}).get("conflicts"),
        },
        "figure_script": {
            "path": str(script_path),
            "sha256": _sha256_file(script_path) if script_path.exists() else None,
        },
        "file": {
            "path": str(target) if target else None,
            "name": target.name if target else None,
            "format": req["format"] if req else None,
            "size_bytes": target.stat().st_size if target and target.exists() else None,
            "sha256": _sha256_file(target) if target and target.exists() else None,
        },
        "export": {
            "engine": export_info.get("engine"),
            "figure_type": export_info.get("figure_type"),
            "dpi_used": export_info.get("dpi_used"),
            "size_inches": export_info.get("size_inches"),
            "size_mm": export_info.get("size_mm"),
            "params": export_info.get("params"),
            "attempts": export_info.get("attempts"),
            "notes": export_info.get("notes"),
            "defaults_used": export_info.get("defaults_used"),
            "layout": export_info.get("layout"),
            "resampled": export_info.get("resampled"),
            "line_width_application": export_info.get("line_width_application"),
            "render": export_info.get("render"),
        },
        "checks": checks,
        "all_pass": all_pass,
        "failed": failed,
        "warnings": _categorize_warnings(warning_sink),
        "notes": export_info.get("notes", []),
        "limitations": [],
        "fatal_error": fatal_error,
        "elapsed_seconds": round(time.time() - started, 3),
    }
    if req is not None:
        preflight["requirements"]["provided_fields"] = req.get("provided")
        preflight["requirements"]["resolved"] = {
            "file_name": req.get("file_name"),
            "expected_name": req.get("expected_name"),
            "format": req.get("format"),
            "width_mm": req.get("width_mm"),
            "height_mm": req.get("height_mm"),
            "dpi": req.get("dpi"),
            "color_mode": req.get("color_mode"),
            "compression": req.get("compression"),
            "font_family": req.get("font_family"),
            "font_type": req.get("font_type"),
            "embed_fonts": req.get("embed_fonts"),
            "transparent": req.get("transparent"),
            "background": req.get("background"),
            "line_width_pt": req.get("line_width_pt"),
            "line_width_semantics": req.get("line_width_semantics"),
            "max_line_width_pt": req.get("max_line_width_pt"),
            "max_file_size_bytes": req.get("max_file_size_bytes"),
            "vector": req.get("vector"),
            "rasterize": req.get("rasterize"),
            "size_tolerance_mm": req.get("size_tolerance_mm"),
        }
        # limitations list is derived from what was actually possible
        limitations = [
            "本报告只描述对本脚本实际生成文件的检查结果；没有运行的检查不会出现在 checks 中。",
            "PDF/EPS 的“可读取”为结构解析；只有 Ghostscript 实际运行时才做渲染测试，"
            "不会宣称已验证任何外部软件兼容性。",
            "TIFF 线宽来自 matplotlib 描边对象而非像素测量；TIFF 字体来自 Text 对象；"
            "栅格输出本身不保留矢量/字体对象。",
            "PDF/EPS 的 dpi 针对嵌入位图的有效分辨率；完全矢量内容不因 dpi 要求失效。",
            "未安装 Ghostscript 时，PDF/EPS 的 CMYK/灰度转换无法执行，颜色检查会如实失败。",
            "PIL.Image 输入只支持 TIFF/PDF，且按目标尺寸/dpi 重采样时会如实记录，"
            "不代表恢复了原生高分辨率细节。",
        ]
        if export_info.get("resampled"):
            limitations.append(export_info["resampled"].get("note", ""))
        if not (export_info.get("environment") or {}).get("ghostscript"):
            limitations.append("环境中未发现 Ghostscript：未对 PDF/EPS 做实际渲染验证。")
        preflight["limitations"] = [item for item in limitations if item]

    try:
        preflight_path.write_text(
            json.dumps(_jsonable(preflight), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")
    except Exception as exc:
        print("FATAL: 无法写入 preflight.json: %s" % exc, file=sys.stderr)
        return 1

    # small human-readable summary
    if fatal_error:
        print("EXPORT FAILED:", fatal_error)
        print("preflight:", preflight_path, "(fatal_error set, all_pass=false)")
        return 1
    summary = {
        "all_pass": all_pass,
        "checks": len(checks),
        "passed": len(checks) - len(failed),
        "failed": failed,
        "file": preflight["file"],
        "preflight": str(preflight_path),
    }
    if args.quiet:
        print(json.dumps(_jsonable(summary), ensure_ascii=False))
    else:
        print(json.dumps(_jsonable(summary), ensure_ascii=False, indent=2))
        if failed:
            print("NOTE: 有检查未通过；导出文件仍已生成，preflight.json 记录了原因。")
    if args.strict and not all_pass:
        return 2
    return 0


def _jsonable(value):
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(v) for v in value]
    if isinstance(value, Path):
        return str(value)
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    try:
        item = value.item()  # numpy scalar
        return _jsonable(item)
    except Exception:
        pass
    return str(value)


if __name__ == "__main__":
    sys.exit(main())
