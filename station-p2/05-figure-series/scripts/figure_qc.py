#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""figure_qc.py — mechanical consistency / preservation checks for a figure series.

    python3 scripts/figure_qc.py \
        --plan work/figure-plan.json --style work/style-lock.json \
        --prompts-manifest work/prompts/prompt_manifest.json \
        --out work/qc/figure_qc.json

For editable SVG outputs it checks:
  * the style lock is valid and sealed;
  * delivered colours are a subset of the locked palette (no new colours);
  * every font-family is one of the locked families;
  * gradients / shadows are absent when the style forbids them;
  * stroke-width and font-size values belong to the locked scale (warning: fix or waive);
  * required labels survive, and object counts match the content inventory;
  * every reused object carries data-asset-id + data-recipe, matching the
    approved asset's recipe, and no undeclared asset appears;
  * prompts were generated from the same style lock and the same content
    inventory (the prompt manifest is not stale).

For raster/PDF outputs only file existence, the prompt lock and the plan
declarations can be checked; the rest is explicitly marked as requiring
visual review (`manual`), never silently passed. Read VERDICT; the process exits
0 after a completed check.
"""

import argparse
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from _common import dump_json, load_json, norm_text, sha256_file  # noqa: E402
from make_prompts import content_signature  # noqa: E402
from style_lock import (  # noqa: E402
    allowed_colors,
    allowed_font_sizes,
    allowed_fonts,
    allowed_stroke_widths,
    canonical_style_hash,
    norm_hex,
    validate_style,
)

RASTER_EXT = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp", ".pdf", ".eps"}
SVG_EXT = {".svg"}
COLOR_ATTRS = {"fill", "stroke", "stop-color", "flood-color", "color"}
COLOR_STYLE_PROPS = {"fill", "stroke", "stop-color", "flood-color", "color"}
NAMED_COLORS = {
    "black": "#000000",
    "white": "#FFFFFF",
    "red": "#FF0000",
    "green": "#008000",
    "blue": "#0000FF",
    "yellow": "#FFFF00",
    "orange": "#FFA500",
    "purple": "#800080",
    "gray": "#808080",
    "grey": "#808080",
    "brown": "#A52A2A",
    "pink": "#FFC0CB",
    "cyan": "#00FFFF",
    "magenta": "#FF00FF",
}
IGNORE_COLORS = {"none", "currentcolor", "inherit", "transparent", "context-fill", "context-stroke"}
WAIVABLE = {
    "STROKE_WIDTH_OFF_LOCK",
    "FONT_SIZE_OFF_LOCK",
    "NO_STROKE_WIDTH",
    "NO_FONT_FAMILY",
    "RECIPE_UNLABELED",
    "CONTENT_INVENTORY_MISSING",
}
LIMITS = [
    "SVG checks are lexical: they verify the declared contract, not scientific meaning or visual quality.",
    "Raster/PDF outputs cannot be inspected here; they require the visual checklist in resources/self-check.md.",
    "A figure whose labels are converted to outlines cannot be label-checked; it is flagged manual.",
    "Image models are stochastic: a clean config/prompt pair does not prove the rendered pixels obey it.",
]


def local(tag):
    return str(tag).split("}")[-1]


def declared_paths(fig):
    out = fig.get("output") if isinstance(fig, dict) else None
    if isinstance(out, dict):
        return {str(k): v for k, v in out.items() if isinstance(v, str) and v}
    if isinstance(out, str) and out:
        return {"path": out}
    out = {}
    for key in ("svg", "png", "pdf", "path", "file"):
        if isinstance(fig.get(key), str) and fig.get(key):
            out[key] = fig[key]
    return out


def find_existing(path_value, base_dir):
    p = Path(path_value)
    if p.exists():
        return p
    if base_dir is not None and not p.is_absolute():
        candidate = Path(base_dir) / p
        if candidate.exists():
            return candidate
    return None


def looks_like(path_value):
    suffix = Path(str(path_value)).suffix.lower()
    if suffix in SVG_EXT:
        return "svg"
    if suffix in RASTER_EXT:
        return "raster"
    return "other"


def hex_from_rgb(text):
    nums = re.findall(r"[-+]?\d*\.?\d+%?", text)
    if len(nums) < 3:
        return None
    out = []
    for value in nums[:3]:
        try:
            if value.endswith("%"):
                n = float(value[:-1]) * 2.55
            else:
                n = float(value)
        except ValueError:
            return None
        out.append(max(0, min(255, int(round(n)))))
    return "#%02X%02X%02X" % tuple(out)


def classify_color(raw):
    """Return (kind, normalized_hex_or_None, original). kind=ignore for non-colours."""
    text = str(raw or "").strip()
    low = text.lower()
    if not text or low in IGNORE_COLORS:
        return ("ignore", None, text)
    if low.startswith("url("):
        return ("url", None, text)
    if low.startswith("#"):
        m = re.match(r"^#([0-9a-fA-F]{3,8})$", text)
        if not m:
            return ("unknown", None, text)
        digits = m.group(1)
        if len(digits) in (3, 4):
            digits = "".join(ch * 2 for ch in digits[:3])
        elif len(digits) == 8:
            digits = digits[:6]
        elif len(digits) != 6:
            return ("unknown", None, text)
        return ("hex", "#" + digits.upper(), text)
    m = re.match(r"^rgba?\(([^)]+)\)$", low)
    if m:
        hx = hex_from_rgb(m.group(1))
        return ("hex", hx, text) if hx else ("unknown", None, text)
    if low in NAMED_COLORS:
        return ("named", NAMED_COLORS[low], text)
    return ("unknown", None, text)


def style_decls(style_text):
    for part in str(style_text or "").split(";"):
        if ":" in part:
            prop, value = part.split(":", 1)
            yield prop.strip().lower(), value.strip()


def scan_svg(root):
    colors, fonts, stroke_widths, font_sizes = [], [], [], []
    style_blocks = []
    for el in root.iter():
        tag = local(el.tag)
        for attr, value in el.attrib.items():
            name = local(attr)
            if name == "style":
                for prop, val in style_decls(value):
                    if prop in COLOR_STYLE_PROPS:
                        colors.append(val)
                    elif prop == "font-family":
                        fonts.append(val)
                    elif prop == "stroke-width":
                        stroke_widths.append(val)
                    elif prop == "font-size":
                        font_sizes.append(val)
            elif name in COLOR_ATTRS:
                colors.append(value)
            elif name == "font-family":
                fonts.append(value)
            elif name == "stroke-width":
                stroke_widths.append(value)
            elif name == "font-size":
                font_sizes.append(value)
        if tag == "style" and el.text:
            style_blocks.append(el.text)
    for block in style_blocks:
        for prop, val in re.findall(
            r"(fill|stroke|stop-color|flood-color|color|font-family|stroke-width|font-size)\s*:\s*([^;{}]+)",
            block,
            flags=re.I,
        ):
            prop = prop.lower()
            if prop in COLOR_STYLE_PROPS:
                colors.append(val)
            elif prop == "font-family":
                fonts.append(val)
            elif prop == "stroke-width":
                stroke_widths.append(val)
            elif prop == "font-size":
                font_sizes.append(val)
    return colors, fonts, stroke_widths, font_sizes


def rendered_text(root):
    parts = []
    for el in root.iter():
        if local(el.tag) in ("style", "script", "desc", "title"):
            continue
        if el.text:
            parts.append(el.text)
        if el.tail:
            parts.append(el.tail)
    return norm_text(" ".join(parts))


def numbers_from(values):
    out = []
    for raw in values:
        text = str(raw or "").strip().lower()
        if not text or text == "none":
            continue
        match = re.match(r"^([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)\s*(px|pt|mm|cm|in|%)?$", text)
        if not match:
            out.append((None, text))
            continue
        value = float(match.group(1))
        unit = match.group(2) or ""
        if unit == "px":  # 96 dpi: 1 pt = 1.3333 px
            value = value / 1.3333333
        out.append((round(value, 3), text))
    return out


def font_family_list(value):
    parts = []
    for part in str(value or "").split(","):
        clean = part.strip().strip("'\"").lower()
        if clean and clean not in ("inherit",):
            parts.append(clean)
    return parts


def svg_issues(root, fig, style, plan, assets_by_id):
    issues = []
    labels = []
    content = fig.get("content") if isinstance(fig, dict) else {}
    if isinstance(content, dict):
        for item in content.get("labels") or []:
            if isinstance(item, dict):
                item = item.get("text") or item.get("label") or item.get("name")
            text = norm_text(item)
            if text:
                labels.append(text)
    content_declared = isinstance(content, dict) and "objects" in content and "labels" in content
    required_objects = []
    if isinstance(content, dict):
        for item in content.get("objects") or []:
            if isinstance(item, dict):
                required_objects.append(
                    {
                        "object": item.get("object") or item.get("name"),
                        "asset_id": item.get("asset_id") or item.get("asset"),
                        "count": item.get("count", item.get("quantity", 1)),
                    }
                )
    if not content_declared:
        issues.append(
            {
                "code": "CONTENT_INVENTORY_MISSING",
                "severity": "warn",
                "message": "figure has no explicit labels/objects inventory; preservation is only manually checkable",
            }
        )

    # labels ------------------------------------------------------------------
    text = rendered_text(root)
    text_nodes = [el for el in root.iter() if local(el.tag) in ("text", "tspan", "textPath")]
    if labels:
        if not text_nodes:
            issues.append(
                {
                    "code": "LABELS_NOT_MACHINE_READABLE",
                    "severity": "manual",
                    "message": "no SVG text elements (labels may be converted to outlines); verify labels visually",
                }
            )
        else:
            for label in labels:
                if label not in text:
                    issues.append(
                        {
                            "code": "LABEL_MISSING",
                            "severity": "fail",
                            "message": "required label %r is not present as rendered text" % label,
                        }
                    )
    elif text_nodes:
        issues.append(
            {
                "code": "TEXT_NOT_IN_INVENTORY",
                "severity": "manual",
                "message": "the SVG contains visible text, but the plan declares no required labels",
            }
        )

    # colours -----------------------------------------------------------------
    colors, fonts, stroke_widths, font_sizes = scan_svg(root)
    allowed = {hex_upper for hex_upper in allowed_colors(style)}
    seen_bad = set()
    for raw in colors:
        kind, hx, original = classify_color(raw)
        if kind == "ignore" or kind == "url":
            continue
        if kind == "unknown":
            key = ("unknown", original)
            if key not in seen_bad:
                seen_bad.add(key)
                issues.append(
                    {
                        "code": "COLOR_UNRECOGNIZED",
                        "severity": "fail",
                        "message": "colour expression %r is not in the locked palette" % original,
                    }
                )
            continue
        if hx not in allowed:
            key = ("bad", hx)
            if key not in seen_bad:
                seen_bad.add(key)
                issues.append(
                    {
                        "code": "COLOR_NOT_LOCKED",
                        "severity": "fail",
                        "message": "colour %s is not in the style lock palette (%s)" % (hx, original),
                    }
                )

    # fonts -------------------------------------------------------------------
    allowed_family = {f.lower() for f in allowed_fonts(style)}
    bad_fonts = set()
    declared_fonts = []
    for raw in fonts:
        for family in font_family_list(raw):
            declared_fonts.append(family)
            if allowed_family and family not in allowed_family:
                if family not in bad_fonts:
                    bad_fonts.add(family)
                    issues.append(
                        {
                            "code": "FONT_NOT_LOCKED",
                            "severity": "fail",
                            "message": "font-family %r is not in the style lock (%s)"
                            % (family, ", ".join(sorted(allowed_family))),
                        }
                    )
    if fonts and not declared_fonts:
        issues.append(
            {
                "code": "FONT_NOT_DECLARED",
                "severity": "manual",
                "message": "font-family declarations exist but could not be parsed",
            }
        )
    if not fonts:
        issues.append(
            {
                "code": "NO_FONT_FAMILY",
                "severity": "warn",
                "message": "no explicit font-family in this SVG; inherited/rendered fonts must be checked visually",
            }
        )

    # gradients / shadows -----------------------------------------------------
    shapes = style.get("shapes") if isinstance(style.get("shapes"), dict) else {}
    tags = [local(el.tag) for el in root.iter()]
    if shapes.get("gradient") is False and any(t in ("linearGradient", "radialGradient") for t in tags):
        issues.append(
            {
                "code": "GRADIENT_FORBIDDEN",
                "severity": "fail",
                "message": "style lock forbids gradients but the SVG defines one",
            }
        )
    if shapes.get("shadow") is False:
        shadow = False
        for el in root.iter():
            if local(el.tag) in ("filter", "feDropShadow", "feGaussianBlur"):
                shadow = True
            for attr, value in el.attrib.items():
                name = local(attr)
                if name == "filter" and str(value).strip().lower() not in ("", "none"):
                    shadow = True
                if name == "style" and ("filter:" in str(value).lower() or "drop-shadow" in str(value).lower()):
                    shadow = True
        if shadow:
            issues.append(
                {
                    "code": "SHADOW_FORBIDDEN",
                    "severity": "fail",
                    "message": "style lock forbids shadows/filters but the SVG uses one",
                }
            )

    # stroke widths and font sizes -------------------------------------------
    allowed_widths = allowed_stroke_widths(style)
    if stroke_widths:
        bad = []
        for value, raw in numbers_from(stroke_widths):
            if value is None:
                bad.append(raw)
            elif value != 0 and allowed_widths and value not in allowed_widths:
                bad.append(raw)
        if bad:
            issues.append(
                {
                    "code": "STROKE_WIDTH_OFF_LOCK",
                    "severity": "warn",
                    "message": "stroke-width value(s) outside the locked scale %s: %s"
                    % (sorted(allowed_widths), ", ".join(str(x) for x in sorted(set(bad)))),
                }
            )
    else:
        issues.append(
            {
                "code": "NO_STROKE_WIDTH",
                "severity": "warn",
                "message": "no explicit stroke-width in this SVG; line weights must be checked visually",
            }
        )
    allowed_sizes = allowed_font_sizes(style)
    if font_sizes:
        bad = []
        for value, raw in numbers_from(font_sizes):
            if value is None:
                bad.append(raw)
            elif allowed_sizes and value not in allowed_sizes:
                bad.append(raw)
        if bad:
            issues.append(
                {
                    "code": "FONT_SIZE_OFF_LOCK",
                    "severity": "warn",
                    "message": "font-size value(s) outside the locked set %s: %s"
                    % (sorted(allowed_sizes), ", ".join(str(x) for x in sorted(set(bad)))),
                }
            )

    # asset reuse -------------------------------------------------------------
    required_by_asset = {}
    for obj in required_objects:
        aid = obj.get("asset_id")
        if not aid:
            # resolve through the plan asset map by object name
            for candidate_id, asset in assets_by_id.items():
                if asset.get("object") == obj.get("object"):
                    aid = candidate_id
                    break
        if not aid:
            continue
        required_by_asset[aid] = required_by_asset.get(aid, 0) + int(obj.get("count") or 1)
    counts = {}
    recipes_seen = {}
    undeclared = set()
    for el in root.iter():
        aid = el.get("data-asset-id")
        href = el.get("href") or el.get("{http://www.w3.org/1999/xlink}href") or el.get("xlink:href") or ""
        if aid:
            aid = str(aid).strip()
            if aid not in assets_by_id:
                undeclared.add(aid)
            counts[aid] = counts.get(aid, 0) + 1
            rid = el.get("data-recipe")
            if rid:
                recipes_seen.setdefault(aid, set()).add(str(rid).strip())
        elif local(el.tag) == "image" and href:
            basename = re.split(r"[\\/]", str(href))[-1]
            for candidate_id in assets_by_id:
                if candidate_id and candidate_id in basename:
                    counts[candidate_id] = counts.get(candidate_id, 0) + 1
                    break
    for aid in sorted(undeclared):
        issues.append(
            {
                "code": "UNDECLARED_ASSET",
                "severity": "fail",
                "message": "SVG uses data-asset-id %r which is not in the plan asset map" % aid,
            }
        )
    for aid, required in sorted(required_by_asset.items()):
        actual = counts.get(aid, 0)
        if actual == 0:
            issues.append(
                {
                    "code": "ASSET_NOT_FOUND",
                    "severity": "fail",
                    "message": "required asset %s is not present in the SVG (expected %d instance(s))" % (aid, required),
                }
            )
        elif actual != required:
            issues.append(
                {
                    "code": "ASSET_COUNT_MISMATCH",
                    "severity": "fail",
                    "message": "asset %s appears %d time(s); content inventory requires %d" % (aid, actual, required),
                }
            )
    for aid, recipes in sorted(recipes_seen.items()):
        asset = assets_by_id.get(aid)
        expected = asset.get("recipe") if asset else None
        wrong = sorted(r for r in recipes if expected and r != expected)
        if wrong:
            issues.append(
                {
                    "code": "RECIPE_MISMATCH",
                    "severity": "fail",
                    "message": "asset %s is drawn with recipe(s) %s but the map locks recipe %r"
                    % (aid, ", ".join(wrong), expected),
                }
            )
    for aid in sorted(required_by_asset):
        if counts.get(aid, 0) and aid not in recipes_seen:
            issues.append(
                {
                    "code": "RECIPE_UNLABELED",
                    "severity": "warn",
                    "message": "asset %s instances have no data-recipe attribute; same-recipe reuse cannot be verified" % aid,
                }
            )
    return issues, {
        "labels_required": len(labels),
        "labels_found": sum(1 for x in labels if x in text),
        "colors_allowed": len(allowed),
        "fonts_allowed": len(allowed_family),
        "asset_instances": counts,
        "font_family_declared": sorted(set(declared_fonts)),
    }


def apply_waivers(issues, fig):
    waivers = fig.get("waivers") if isinstance(fig, dict) else None
    if not isinstance(waivers, list):
        return issues
    waiver_map = {}
    for waiver in waivers:
        if isinstance(waiver, dict) and waiver.get("code") and len(str(waiver.get("reason") or "")) >= 10:
            waiver_map[str(waiver["code"])] = str(waiver["reason"])
    out = []
    for issue in issues:
        if issue.get("severity") == "fail" and issue["code"] in WAIVABLE and issue["code"] in waiver_map:
            issue = dict(issue)
            issue["waived"] = True
            issue["waiver_reason"] = waiver_map[issue["code"]]
            issue["severity"] = "warn"
            issue["message"] = issue["message"] + " [waived: %s]" % waiver_map[issue["code"]]
        out.append(issue)
    return out


def evaluate(plan, style, prompt_manifest=None, prompt_manifest_dir=None, base_dir=None):
    report = {
        "report": "figure_qc",
        "action": "figure_qc",
        "note": plan.get("note") if isinstance(plan, dict) else None,
        "style_id": style.get("style_id") if isinstance(style, dict) else None,
        "style_lock_sha256": canonical_style_hash(style) if isinstance(style, dict) else None,
        "style_errors": [],
        "style_warnings": [],
        "prompt_manifest_checked": prompt_manifest is not None,
        "prompt_issues": [],
        "figures": [],
        "summary": {},
        "verdict": "needs_fix",
        "limits": LIMITS,
    }
    if not isinstance(style, dict):
        report["style_errors"] = ["style config is missing or not an object"]
        report["verdict"] = "needs_fix"
        return report
    style_errors, style_warnings = validate_style(style)
    report["style_errors"] = style_errors
    report["style_warnings"] = style_warnings
    figures = plan.get("figures") if isinstance(plan, dict) else None
    if not isinstance(figures, list):
        report["style_errors"].append("plan.figures is missing or not an array")
        report["verdict"] = "needs_fix"
        return report
    assets_by_id = {}
    for asset in (plan.get("assets") or []) if isinstance(plan, dict) else []:
        if isinstance(asset, dict) and asset.get("asset_id"):
            assets_by_id[str(asset["asset_id"])] = asset

    # prompt manifest ---------------------------------------------------------
    manifest_by_id = {}
    if isinstance(prompt_manifest, dict):
        manifest_hash = prompt_manifest.get("style_lock_sha256")
        computed = canonical_style_hash(style)
        if manifest_hash and manifest_hash != computed:
            report["prompt_issues"].append(
                {
                    "code": "STYLE_LOCK_CHANGED",
                    "severity": "fail",
                    "message": "prompts were compiled against %s but the current style lock is %s; regenerate prompts"
                    % (manifest_hash, computed),
                }
            )
        for entry in prompt_manifest.get("figures") or []:
            if isinstance(entry, dict) and entry.get("figure_id"):
                manifest_by_id[str(entry["figure_id"])] = entry
    else:
        report["prompt_issues"].append(
            {
                "code": "PROMPT_MANIFEST_MISSING",
                "severity": "warn",
                "message": "no prompt manifest supplied: style/content lock between prompts and figures is unverified",
            }
        )

    for fig in figures:
        if not isinstance(fig, dict):
            continue
        figure_id = str(fig.get("figure_id") or fig.get("id") or "?")
        issues = []
        metrics = {}
        formats = []

        # prompt trace --------------------------------------------------------
        if prompt_manifest is not None:
            entry = manifest_by_id.get(figure_id)
            if not entry:
                issues.append(
                    {
                        "code": "PROMPT_MISSING",
                        "severity": "fail",
                        "message": "no prompt entry for this figure in the prompt manifest",
                    }
                )
            else:
                if entry.get("style_lock_sha256") != canonical_style_hash(style):
                    issues.append(
                        {
                            "code": "PROMPT_STALE_STYLE",
                            "severity": "fail",
                            "message": "prompt entry refers to a different style lock",
                        }
                    )
                current_sig = content_signature(fig)
                if entry.get("content_sha256") != current_sig:
                    issues.append(
                        {
                            "code": "PROMPT_STALE",
                            "severity": "fail",
                            "message": "plan content changed after the prompt was compiled; regenerate prompts (content hash mismatch)",
                        }
                    )
                pfile = entry.get("prompt_file")
                if pfile and prompt_manifest_dir is not None:
                    prompt_root = Path(prompt_manifest_dir)
                    pdir = prompt_manifest.get("prompt_dir") if isinstance(prompt_manifest, dict) else None
                    if isinstance(pdir, str) and pdir:
                        prompt_root = prompt_root / pdir
                    candidate = prompt_root / str(pfile)
                    if not candidate.exists():
                        candidate = Path(prompt_manifest_dir) / str(pfile)
                    if candidate.exists():
                        if entry.get("prompt_sha256") and sha256_file(candidate) != entry.get("prompt_sha256"):
                            issues.append(
                                {
                                    "code": "PROMPT_FILE_EDITED",
                                    "severity": "fail",
                                    "message": "prompt file %s no longer matches its manifest hash" % pfile,
                                }
                            )
                    else:
                        issues.append(
                            {
                                "code": "PROMPT_FILE_MISSING",
                                "severity": "warn",
                                "message": "prompt file %s referenced by the manifest was not found next to it" % pfile,
                            }
                        )

        # outputs -------------------------------------------------------------
        outputs = declared_paths(fig)
        inline_svg = fig.get("inline_svg") if isinstance(fig.get("inline_svg"), str) else None
        existing = {}
        for key, value in outputs.items():
            found = find_existing(value, base_dir)
            if found is not None:
                existing[key] = found
            else:
                issues.append(
                    {
                        "code": "OUTPUT_MISSING",
                        "severity": "fail",
                        "message": "declared output %s=%s does not exist" % (key, value),
                    }
                )

        svg_source, svg_file = None, None
        if inline_svg:
            svg_source = inline_svg
            formats.append("inline_svg")
        else:
            for key, path in existing.items():
                if looks_like(path) == "svg":
                    svg_source = path.read_text(encoding="utf-8", errors="replace")
                    svg_file = str(path)
                    formats.append("svg")
                    break
        if svg_source is None and not inline_svg:
            raster_exists = [k for k, p in existing.items() if looks_like(p) == "raster"]
            if raster_exists:
                formats.append("raster")
                issues.append(
                    {
                        "code": "RASTER_NEEDS_VISUAL_REVIEW",
                        "severity": "manual",
                        "message": "raster/PDF output; palette/font/labels/asset reuse must be checked visually (resources/self-check.md)",
                    }
                )
            elif not existing:
                issues.append(
                    {
                        "code": "NO_DELIVERABLE",
                        "severity": "fail",
                        "message": "no existing output (SVG/raster) and no inline SVG to inspect",
                    }
                )
        if svg_source is not None:
            try:
                root = ET.fromstring(svg_source)
            except Exception as exc:
                issues.append(
                    {
                        "code": "SVG_UNPARSABLE",
                        "severity": "fail",
                        "message": "SVG output is not well-formed XML: %s" % exc,
                    }
                )
            else:
                svg_issue_list, metrics = svg_issues(root, fig, style, plan, assets_by_id)
                issues.extend(svg_issue_list)
        issues = apply_waivers(issues, fig)
        status = "consistent"
        if any(issue["severity"] == "fail" for issue in issues):
            status = "needs_fix"
        elif any(issue["severity"] in ("warn", "manual") for issue in issues):
            status = "review"
        report["figures"].append(
            {
                "figure_id": figure_id,
                "operation": fig.get("operation"),
                "format": formats[0] if formats else "none",
                "outputs": {k: str(v) for k, v in outputs.items()},
                "status": status,
                "issues": issues,
                "metrics": metrics,
            }
        )

    # manifest entries with no matching plan figure ---------------------------
    if prompt_manifest is not None:
        plan_ids = {str(f.get("figure_id") or f.get("id")) for f in figures if isinstance(f, dict)}
        for entry in prompt_manifest.get("figures") or []:
            if isinstance(entry, dict) and str(entry.get("figure_id")) not in plan_ids:
                report["prompt_issues"].append(
                    {
                        "code": "PROMPT_ORPHAN",
                        "severity": "warn",
                        "message": "prompt manifest has an entry for figure %r that is not in the current plan" % entry.get("figure_id"),
                    }
                )

    # fold top-level prompt/style issues into the verdict only; details are kept above
    fail_count = sum(1 for i in report["prompt_issues"] if i["severity"] == "fail") + len(report["style_errors"])
    warn_count = sum(1 for i in report["prompt_issues"] if i["severity"] in ("warn", "manual"))
    for figure in report["figures"]:
        fail_count += sum(1 for i in figure["issues"] if i["severity"] == "fail")
        warn_count += sum(1 for i in figure["issues"] if i["severity"] in ("warn", "manual"))
    report["summary"] = {
        "figures": len(report["figures"]),
        "consistent": sum(1 for f in report["figures"] if f["status"] == "consistent"),
        "review": sum(1 for f in report["figures"] if f["status"] == "review"),
        "needs_fix": sum(1 for f in report["figures"] if f["status"] == "needs_fix"),
        "fails": fail_count,
        "warns_or_manual": warn_count,
    }
    if fail_count:
        report["verdict"] = "needs_fix"
    elif warn_count:
        report["verdict"] = "review"
    else:
        report["verdict"] = "consistent"
    return report


def print_report(report):
    print("style_id:", report.get("style_id"))
    print("style lock sha256:", report.get("style_lock_sha256"))
    if report.get("style_errors"):
        print("style errors:", len(report["style_errors"]))
        for err in report["style_errors"]:
            print("  ERROR:", err)
    for issue in report.get("prompt_issues", []):
        print("  [%s] %s: %s" % (issue["severity"].upper(), issue["code"], issue["message"]))
    for figure in report.get("figures", []):
        print("figure %s: %s (%s)" % (figure["figure_id"], figure["status"], figure["format"]))
        for issue in figure["issues"]:
            print("  [%s] %s: %s" % (issue["severity"].upper(), issue["code"], issue["message"]))
    summary = report.get("summary", {})
    print("summary:", summary)
    print("VERDICT:", report.get("verdict"))


def main(argv=None):
    parser = argparse.ArgumentParser(description="check consistency and content preservation of delivered figures")
    parser.add_argument("--plan", required=True)
    parser.add_argument("--style", required=True)
    parser.add_argument("--prompts-manifest", default=None)
    parser.add_argument("--base-dir", default=None, help="resolve relative output paths against this dir")
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)
    plan = load_json(args.plan)
    style = load_json(args.style)
    if plan is None or style is None:
        print("VERDICT: unreadable")
        print("--plan or --style is missing or not valid JSON")
        return 2
    manifest = load_json(args.prompts_manifest) if args.prompts_manifest else None
    if args.prompts_manifest and manifest is None:
        print("VERDICT: unreadable")
        print("--prompts-manifest could not be parsed")
        return 2
    report = evaluate(
        plan,
        style,
        prompt_manifest=manifest,
        prompt_manifest_dir=str(Path(args.prompts_manifest).parent) if args.prompts_manifest else None,
        base_dir=args.base_dir,
    )
    print_report(report)
    if args.out:
        dump_json(args.out, report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
