#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_prompts.py — compile style-locked prompts from plan + style + templates.

    python3 scripts/make_prompts.py --plan work/figure-plan.json \
        --style work/style-lock.json --out work/prompts \
        --manifest work/prompts/prompt_manifest.json \
        --asset-map work/asset-map.csv

The script refuses to emit figure prompts when the style lock is invalid or a
required object has no approved asset/recipe. It never calls an image model and
never touches the network. Every generated prompt carries the style-lock hash,
the exact palette/font/stroke contract, the approved asset ids, the scientific
content invariants, and a negative prompt. Pending assets get an asset-sheet
prompt (generate that sheet first, then approve the asset and re-run).

Read VERDICT and the manifest. Exit 0 after a completed check; exit 2 only when
the three input files cannot be parsed at all.
"""

import argparse
import csv
import io
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from _common import dump_json, load_json, norm_text, sha256_file, sha256_json, sha256_text, text_or_value, write_utf8  # noqa: E402
from style_lock import (  # noqa: E402
    allowed_fonts,
    canonical_style_hash,
    palette_map,
    style_contract_text,
    validate_style,
)

TEMPLATE_ALIASES = {
    "restyle": "figure_restyle",
    "edit": "figure_restyle",
    "existing": "figure_restyle",
    "keep": "figure_restyle",
    "new": "figure_new",
    "add": "figure_new",
    "new_figure": "figure_new",
    "add_figure": "figure_new",
    "replace": "figure_replace",
    "replacement": "figure_replace",
    "revise": "figure_replace",
    "asset": "asset_sheet",
    "asset_sheet": "asset_sheet",
}
PLACEHOLDER_RE = re.compile(r"\{([a-z_][a-z0-9_]*)\}")


def safe_name(value):
    return re.sub(r"[^A-Za-z0-9._-]+", "_", str(value)).strip("_") or "item"


def fill_template(text, values):
    """Single-pass substitution; braces inside inserted values are not rescanned."""
    return PLACEHOLDER_RE.sub(lambda m: str(values.get(m.group(1), m.group(0))), text)


def as_number(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value
    try:
        return float(str(value))
    except Exception:
        return None


def labels_of(fig):
    content = fig.get("content") if isinstance(fig, dict) else {}
    if not isinstance(content, dict):
        return []
    labels = []
    for item in content.get("labels") or []:
        text = norm_text(text_or_value(item))
        if text:
            labels.append(text)
    return labels


def content_signature(fig):
    """Stable fingerprint of the scientific content inventory of one figure."""
    content = fig.get("content") if isinstance(fig, dict) else {}
    content = content if isinstance(content, dict) else {}
    labels = sorted(set(labels_of(fig)))
    objects = []
    for item in content.get("objects") or []:
        if isinstance(item, str):
            objects.append({"object": item, "asset_id": None, "count": 1})
        elif isinstance(item, dict):
            objects.append(
                {
                    "object": item.get("object") or item.get("name"),
                    "asset_id": item.get("asset_id") or item.get("asset"),
                    "count": item.get("count", item.get("quantity", 1)),
                }
            )
    objects = sorted(objects, key=lambda x: json.dumps(x, ensure_ascii=False, sort_keys=True))
    payload = {
        "labels": labels,
        "objects": objects,
        "orientation": content.get("orientation"),
        "connections": content.get("connections"),
    }
    return sha256_json(payload)


def output_dict(fig):
    out = fig.get("output") if isinstance(fig, dict) else None
    if isinstance(out, dict):
        return out
    if isinstance(out, str) and out:
        return {"path": out}
    result = {}
    for key in ("svg", "png", "pdf", "path", "file"):
        if isinstance(fig.get(key), str) and fig.get(key):
            result[key] = fig.get(key)
    return result


def recipe_text(style, recipe_id, asset=None):
    recipe = (style.get("render_recipes") or {}).get(recipe_id) or {}
    pal = palette_map(style)
    sizes = (style.get("typography") or {}).get("sizes_pt") or {}
    widths = (style.get("strokes") or {}).get("widths_pt") or {}
    parts = []
    if "icon" in recipe:
        parts.append("icon=%s" % recipe["icon"])
    for role_key, pal_key in (("fill_role", "fill"), ("outline_role", "outline")):
        role = recipe.get(role_key)
        if role:
            parts.append("%s=%s (%s)" % (pal_key, role, pal.get(role, "(undefined)")))
    if "outline_width" in recipe:
        wrole = recipe["outline_width"]
        parts.append("outline_width=%s (%s pt)" % (wrole, widths.get(wrole)))
    if "label_role" in recipe:
        lrole = recipe["label_role"]
        parts.append("label_role=%s (%s pt)" % (lrole, sizes.get(lrole)))
    for key in ("size_rule", "notes", "description"):
        if recipe.get(key):
            parts.append("%s=%s" % (key, recipe[key]))
    if asset and asset.get("description"):
        parts.append("asset_description=%s" % asset["description"])
    return "; ".join(parts) if parts else "(no recipe details)"


def build_asset_block(fig, resolved_objects, assets_by_id, style):
    blocks = []
    seen = set()
    for obj in resolved_objects:
        asset = assets_by_id.get(obj["asset_id"])
        if not asset or obj["asset_id"] in seen:
            continue
        seen.add(obj["asset_id"])
        src = asset.get("source") or asset.get("source_file") or asset.get("path") or "(described in plan)"
        digest = asset.get("_sha256") or "n/a"
        blocks.append(
            "- ASSET %s | object=%s | recipe=%s | status=%s | instances in this figure=%s\n"
            "  locked recipe: %s\n"
            "  use this approved asset (or its exact embedded markup) in every figure; do not "
            "redraw it from memory, do not substitute a look-alike, do not restyle it.\n"
            "  source: %s | sha256: %s"
            % (
                obj["asset_id"],
                obj["object"],
                asset.get("recipe"),
                asset.get("status", "approved"),
                obj["count"],
                recipe_text(style, asset.get("recipe"), asset),
                src,
                digest,
            )
        )
    return "\n".join(blocks) if blocks else "(no approved assets mapped for this figure)"


def build_content_block(fig, resolved_objects, labels):
    content = fig.get("content") if isinstance(fig, dict) else {}
    content = content if isinstance(content, dict) else {}
    lines = []
    if labels:
        lines.append(
            "- Required text labels (exact strings; keep spelling, case, symbols, sub/superscripts, units): "
            + "; ".join(json.dumps(x, ensure_ascii=False) for x in labels)
        )
    else:
        lines.append("- Required text labels: none declared (do not add, delete or translate labels).")
    if resolved_objects:
        lines.append(
            "- Required object instances (exact count; each instance must reuse its mapped asset): "
            + "; ".join(
                "%s via %s x%d" % (o["object"], o["asset_id"], o["count"]) for o in resolved_objects
            )
        )
    else:
        lines.append("- Required object instances: none declared.")
    for key in ("orientation", "layout", "connections", "arrows", "panels", "panel_labels", "notes"):
        value = content.get(key)
        if value:
            lines.append("- %s: %s" % (key, json.dumps(value, ensure_ascii=False)))
    return "\n".join(lines)


def build_constraint_block(fig, plan):
    lines = []
    op = fig.get("_operation")
    lines.append("- Operation: %s (restyle = keep content and redraw in locked style; new = add a figure that reuses the locked style/assets; replace = rebuild only the requested figure)." % op)
    source = fig.get("source") or fig.get("source_figure") or fig.get("input")
    if source:
        lines.append("- Source/reference figure: %s" % source)
    preserve = []
    plan_constraints = plan.get("constraints") if isinstance(plan.get("constraints"), dict) else {}
    for key in ("preserve", "must_keep"):
        values = plan_constraints.get(key)
        if isinstance(values, list):
            preserve.extend(str(x) for x in values)
    for key in ("preserve", "must_keep"):
        values = fig.get(key)
        if isinstance(values, list):
            preserve.extend(str(x) for x in values)
    preserve = list(dict.fromkeys(preserve))
    if preserve:
        lines.append("- Preserve explicitly: " + " | ".join(preserve))
    lines.append(
        "- Scientific integrity: do not change, translate, abbreviate, add or remove any label, "
        "number, unit, symbol, count, node, arrow direction, connection, panel label or axis scale. "
        "Layout orientation and reading order stay as in the source/plan."
    )
    do_not = []
    for key in ("do_not", "forbidden"):
        values = plan_constraints.get(key)
        if isinstance(values, list):
            do_not.extend(str(x) for x in values)
        values = fig.get(key)
        if isinstance(values, list):
            do_not.extend(str(x) for x in values)
    if do_not:
        lines.append("- Do not: " + " | ".join(dict.fromkeys(do_not)))
    return "\n".join(lines)


def build_output_block(fig, style, plan, out_kind="figure"):
    if out_kind == "asset":
        return "- Output image: %s (single object, transparent or locked background, no extra objects)." % fig
    outputs = output_dict(fig)
    lines = []
    if outputs:
        lines.append(
            "- Declared output paths (deliver exactly these): "
            + "; ".join("%s=%s" % (k, v) for k, v in outputs.items())
        )
    else:
        lines.append("- Declared output paths: none in plan; choose /app/output/<figure_id>.svg (+ .png) and record it.")
    if fig.get("size") or fig.get("aspect"):
        lines.append("- Output size/aspect: %s / %s" % (fig.get("size"), fig.get("aspect")))
    canvas = style.get("canvas") if isinstance(style.get("canvas"), dict) else {}
    if canvas.get("default_aspect"):
        lines.append("- Series default aspect: %s (same canvas policy for every figure)." % canvas.get("default_aspect"))
    lines.append(
        "- Deliverable: keep an editable SVG when the case allows vector output; provide a PNG preview; "
        "in SVG tag every reused object group with data-asset-id=\"<asset id>\" and "
        "data-recipe=\"<recipe id>\" so reuse can be checked."
    )
    return "\n".join(lines)


def negative_for(style, kind, templates):
    rules = style.get("rules") if isinstance(style.get("rules"), dict) else {}
    shapes = style.get("shapes") if isinstance(style.get("shapes"), dict) else {}
    fonts = sorted(allowed_fonts(style))
    base = []
    if kind == "asset":
        base.append(
            "no text or labels unless explicitly specified; no other objects; no scenes/backgrounds "
            "beyond the locked background; no watermark, logo or signature"
        )
    else:
        base.append(
            "no changed, translated, abbreviated, extra or missing labels/digits/units; no changed object "
            "counts, arrow directions, connections, panel labels, orientation or axis scales; no redrawing "
            "an approved asset as a look-alike; no extra or missing objects; no watermark, signature, "
            "caption, border or UI chrome that is not requested"
        )
    base.append("no colour outside this exact palette: " + "; ".join(
        "%s=%s" % (k, v) for k, v in sorted(palette_map(style).items())
    ))
    if fonts:
        base.append("no font outside: " + ", ".join(fonts))
    if shapes.get("gradient") is False:
        base.append("no gradients")
    if shapes.get("shadow") is False:
        base.append("no drop shadows, glow or filter effects")
    for item in rules.get("forbid") or []:
        base.append("no " + str(item))
    defaults = templates.get("default_negative") or {}
    if isinstance(defaults, dict):
        if defaults.get(kind):
            base.append(str(defaults[kind]))
    return "; ".join(base)


def prepare(plan, style, templates):
    """Validate plan+style and return a normalized structure, errors, warnings."""
    errors, warnings = [], []
    if not isinstance(plan, dict):
        return None, ["plan root must be a JSON object"], []
    if not isinstance(templates, dict) or not isinstance(templates.get("templates"), dict) or not templates["templates"]:
        return None, ["prompt-templates.json has no 'templates' object"], []
    style_errors, style_warnings = validate_style(style)
    errors.extend("style: " + e for e in style_errors)
    warnings.extend("style: " + w for w in style_warnings)
    recipes = (style.get("render_recipes") if isinstance(style, dict) else None) or {}

    assets_raw = plan.get("assets")
    if not isinstance(assets_raw, list) or not assets_raw:
        errors.append("plan.assets must be a non-empty array")
        assets_raw = []
    assets_by_id, assets_by_object = {}, {}
    for index, asset in enumerate(assets_raw):
        if not isinstance(asset, dict):
            errors.append("plan.assets[%d] must be an object" % index)
            continue
        asset_id = str(asset.get("asset_id") or "").strip()
        object_name = str(asset.get("object") or "").strip()
        if not asset_id:
            errors.append("plan.assets[%d].asset_id is required" % index)
            continue
        if asset_id in assets_by_id:
            errors.append("duplicate asset_id: %s" % asset_id)
            continue
        if not object_name:
            errors.append("asset %s has no object name" % asset_id)
        recipe = asset.get("recipe")
        if not recipe:
            errors.append("asset %s has no recipe" % asset_id)
        elif recipe not in recipes:
            errors.append("asset %s uses undefined render recipe %r" % (asset_id, recipe))
        status = str(asset.get("status") or "pending").strip().lower()
        if status not in ("approved", "pending", "rejected"):
            warnings.append("asset %s has unknown status %r (treated as pending)" % (asset_id, asset.get("status")))
            status = "pending"
        if status == "pending":
            warnings.append("asset %s is pending; generate and approve it before figure generation" % asset_id)
        if status == "rejected":
            errors.append("asset %s is marked rejected but is still in the plan" % asset_id)
        asset_copy = dict(asset)
        asset_copy["status"] = status
        asset_copy["_sha256"] = None
        for path_key in ("path", "source_file", "file"):
            candidate = asset.get(path_key)
            if isinstance(candidate, str) and candidate:
                try:
                    p = Path(candidate)
                    if p.exists() and p.is_file():
                        asset_copy["_sha256"] = sha256_file(p)
                        break
                except Exception:
                    pass
        assets_by_id[asset_id] = asset_copy
        assets_by_object.setdefault(object_name, []).append(asset_id)

    requirements = plan.get("requirements") if isinstance(plan.get("requirements"), dict) else {}

    figures_raw = plan.get("figures")
    if not isinstance(figures_raw, list) or not figures_raw:
        errors.append("plan.figures must be a non-empty array")
        figures_raw = []
    if "figure_count" in requirements:
        if isinstance(requirements.get("figure_count"), int) and requirements["figure_count"] != len(figures_raw):
            errors.append(
                "plan.requirements.figure_count=%s but %d figures are present"
                % (requirements.get("figure_count"), len(figures_raw))
            )
    if "asset_count" in requirements:
        if isinstance(requirements.get("asset_count"), int) and requirements["asset_count"] != len(assets_by_id):
            errors.append(
                "plan.requirements.asset_count=%s but %d assets are present"
                % (requirements.get("asset_count"), len(assets_by_id))
            )

    allow_multiple = bool(
        (plan.get("constraints") or {}).get("allow_multiple_assets_per_object")
        if isinstance(plan.get("constraints"), dict)
        else False
    )
    templates_map = templates["templates"]
    normalized = []
    object_to_assets = {}
    totals = {asset_id: 0 for asset_id in assets_by_id}
    seen_figure_ids = set()
    for index, fig in enumerate(figures_raw):
        if not isinstance(fig, dict):
            errors.append("plan.figures[%d] must be an object" % index)
            continue
        figure_id = str(fig.get("figure_id") or fig.get("id") or "").strip()
        if not figure_id:
            errors.append("plan.figures[%d].figure_id is required" % index)
            continue
        if figure_id in seen_figure_ids:
            errors.append("duplicate figure_id: %s" % figure_id)
            continue
        seen_figure_ids.add(figure_id)
        raw_template = fig.get("prompt_template") or fig.get("template") or fig.get("operation") or "restyle"
        template_id = TEMPLATE_ALIASES.get(str(raw_template).lower(), str(raw_template))
        if template_id not in templates_map:
            errors.append("figure %s needs template %r, which prompt-templates.json does not define" % (figure_id, template_id))
            template_id = "figure_restyle"
        operation = str(fig.get("operation") or "").strip().lower()
        if not operation:
            operation = "new" if not (fig.get("source") or fig.get("source_figure")) else "restyle"
            warnings.append("figure %s had no operation; inferred %r" % (figure_id, operation))
        fig_copy = dict(fig)
        fig_copy["_operation"] = operation
        fig_copy["_template"] = template_id

        content = fig.get("content")
        if not isinstance(content, dict):
            warnings.append("figure %s has no content inventory; scientific preservation cannot be checked" % figure_id)
            content = {}
        if "labels" not in content or "objects" not in content:
            warnings.append("figure %s content is missing labels and/or objects; inventory incomplete" % figure_id)
        labels = labels_of(fig)
        resolved = []
        for oi, item in enumerate(content.get("objects") or []):
            if isinstance(item, str):
                obj_name, asset_id, count = item.strip(), None, 1
            elif isinstance(item, dict):
                obj_name = str(item.get("object") or item.get("name") or item.get("id") or "").strip()
                asset_id = item.get("asset_id") or item.get("asset")
                asset_id = str(asset_id).strip() if asset_id else None
                count = as_number(item.get("count", item.get("quantity", 1)))
            else:
                errors.append("figure %s content.objects[%d] must be a string or object" % (figure_id, oi))
                continue
            if count is None or float(count) != int(count) or int(count) < 1:
                errors.append("figure %s object %r has invalid count %r" % (figure_id, obj_name, count))
                continue
            count = int(count)
            if not asset_id:
                candidates = assets_by_object.get(obj_name, [])
                if len(candidates) == 1:
                    asset_id = candidates[0]
                elif not candidates:
                    errors.append("figure %s object %r has no mapped asset" % (figure_id, obj_name))
                    continue
                else:
                    errors.append("figure %s object %r maps to several assets (%s); set asset_id" % (figure_id, obj_name, ", ".join(candidates)))
                    continue
            asset = assets_by_id.get(asset_id)
            if not asset:
                errors.append("figure %s object %r references unknown asset %r" % (figure_id, obj_name, asset_id))
                continue
            asset_object = str(asset.get("object") or "").strip()
            aliases = asset.get("object_aliases") or []
            if obj_name and asset_object != obj_name and obj_name not in aliases:
                errors.append(
                    "figure %s object %r is mapped to asset %s whose object is %r"
                    % (figure_id, obj_name, asset_id, asset_object)
                )
            resolved.append({"object": obj_name or asset_object, "asset_id": asset_id, "count": count})
            totals[asset_id] += count
            object_to_assets.setdefault(obj_name or asset_object, set()).add(asset_id)
            if asset.get("status") == "pending":
                warnings.append("figure %s uses pending asset %s" % (figure_id, asset_id))
        fig_copy["_labels"] = labels
        fig_copy["_objects"] = resolved
        fig_copy["_outputs"] = output_dict(fig)
        normalized.append(fig_copy)

    for obj, ids in sorted(object_to_assets.items()):
        if len(ids) > 1 and not allow_multiple:
            errors.append(
                "object %r is drawn with different assets across figures (%s); one object must use "
                "one canonical asset (set constraints.allow_multiple_assets_per_object only if the "
                "case really asks for variants)" % (obj, ", ".join(sorted(ids)))
            )

    for asset_id, asset in assets_by_id.items():
        required = asset.get("reuse_required", asset.get("min_uses"))
        if required is not None:
            value = as_number(required)
            if value is None:
                warnings.append("asset %s reuse_required is not a number" % asset_id)
            elif totals[asset_id] < value:
                errors.append(
                    "asset %s is used %d time(s) but reuse_required is %s" % (asset_id, totals[asset_id], value)
                )

    asset_summary = []
    for asset_id in sorted(assets_by_id):
        asset = assets_by_id[asset_id]
        asset_summary.append(
            {
                "asset_id": asset_id,
                "object": asset.get("object"),
                "recipe": asset.get("recipe"),
                "status": asset.get("status"),
                "total_uses": totals.get(asset_id, 0),
                "reuse_required": asset.get("reuse_required", asset.get("min_uses")),
                "source_sha256": asset.get("_sha256"),
                "source": asset.get("source") or asset.get("source_file") or asset.get("path"),
                "description": asset.get("description"),
            }
        )
    return (
        {
            "plan": plan,
            "style": style,
            "templates": templates,
            "assets_by_id": assets_by_id,
            "assets_by_object": assets_by_object,
            "figures": normalized,
            "asset_summary": asset_summary,
        },
        errors,
        warnings,
    )


def generate(plan, style, templates, out_dir, suffix="", manifest_path=None, asset_map_path=None):
    """Compile and write prompts. Returns the manifest dict (also written)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    norm, errors, warnings = prepare(plan, style, templates)
    manifest = {
        "schema_version": "1.0",
        "action": "make_prompts",
        "case_id": plan.get("case_id") if isinstance(plan, dict) else None,
        "note": plan.get("note") if isinstance(plan, dict) else None,
        "style_id": style.get("style_id") if isinstance(style, dict) else None,
        "style_lock_sha256": canonical_style_hash(style) if isinstance(style, dict) else None,
        "templates_sha256": sha256_json(templates),
        "suffix": suffix,
        "prompt_dir": ".",
        "errors": errors,
        "warnings": warnings,
        "figures": [],
        "asset_prompts": [],
        "assets": [],
        "verdict": "blocked" if errors else "ready",
    }
    if manifest_path:
        try:
            manifest["prompt_dir"] = os.path.relpath(
                Path(out_dir).resolve(), Path(manifest_path).resolve().parent
            ).replace("\\", "/")
        except Exception:
            manifest["prompt_dir"] = "."
    if norm is None:
        if manifest_path:
            dump_json(manifest_path, manifest)
        return manifest

    style_hash = manifest["style_lock_sha256"]
    if not errors:
        template_sha = manifest["templates_sha256"]
        style_contract = style_contract_text(style)
        case_id = manifest.get("case_id")
        note = manifest.get("note") or "NOTE: no case note supplied; verify against task.md."
        for fig in norm["figures"]:
            figure_id = str(fig.get("figure_id") or fig.get("id"))
            template = templates["templates"].get(fig["_template"]) or templates["templates"].get("figure_restyle")
            if not isinstance(template, dict) or not isinstance(template.get("prompt"), str):
                errors.append("template %r for figure %s has no prompt text" % (fig["_template"], figure_id))
                continue
            prompt_template = template["prompt"]
            negative = template.get("negative") or negative_for(style, "figure", templates)
            values = {
                "figure_id": figure_id,
                "operation": fig["_operation"],
                "case_id": case_id,
                "note": note,
                "style_contract": style_contract,
                "asset_block": build_asset_block(fig, fig["_objects"], norm["assets_by_id"], style),
                "content_block": build_content_block(fig, fig["_objects"], fig["_labels"]),
                "constraint_block": build_constraint_block(fig, norm["plan"]),
                "output_block": build_output_block(fig, style, norm["plan"], "figure"),
                "negative_block": negative,
                "template_sha256": template_sha,
            }
            body = fill_template(prompt_template, values)
            left = sorted(set(PLACEHOLDER_RE.findall(body)))
            if left:
                warnings.append("figure %s prompt has unfilled placeholders: %s" % (figure_id, ", ".join(left)))
            header = "\n".join(
                [
                    "# G01 figure-series prompt package",
                    "# kind: figure",
                    "# prompt-id: %s" % figure_id,
                    "# operation: %s" % fig["_operation"],
                    "# template: %s" % fig["_template"],
                    "# case-id: %s" % case_id,
                    "# style-id: %s" % manifest.get("style_id"),
                    "# style-lock-sha256: %s" % style_hash,
                    "# content-sha256: %s" % content_signature(fig),
                    "# note: %s" % note,
                    "# This file is generated. Pass the PROMPT section verbatim to the image model;",
                    "# keep the NEGATIVE section as its negative prompt when supported.",
                    "# ---",
                ]
            )
            text = header + "\n" + body.rstrip() + "\n"
            filename = "%s.prompt%s.txt" % (safe_name(figure_id), suffix)
            write_utf8(out_dir / filename, text)
            labels = fig["_labels"]
            manifest["figures"].append(
                {
                    "figure_id": figure_id,
                    "operation": fig["_operation"],
                    "template": fig["_template"],
                    "prompt_file": filename,
                    "prompt_sha256": sha256_text(text),
                    "style_lock_sha256": style_hash,
                    "content_sha256": content_signature(fig),
                    "asset_ids": sorted({o["asset_id"] for o in fig["_objects"]}),
                    "labels": labels,
                    "objects": fig["_objects"],
                    "output": fig["_outputs"],
                }
            )

        asset_template = templates["templates"].get("asset_sheet")
        if isinstance(asset_template, dict) and isinstance(asset_template.get("prompt"), str):
            for asset_id in sorted(norm["assets_by_id"]):
                asset = norm["assets_by_id"][asset_id]
                if asset.get("status") == "approved":
                    continue
                recipe = asset.get("recipe")
                negative = asset_template.get("negative") or negative_for(style, "asset", templates)
                values = {
                    "asset_id": asset_id,
                    "object": asset.get("object"),
                    "description": asset.get("description") or "",
                    "recipe_block": recipe_text(style, recipe, asset),
                    "style_contract": style_contract,
                    "output_block": "- Output image: %s (single object on transparent/white background; no labels)."
                    % (asset.get("output") or "work/assets/%s.png" % safe_name(asset_id)),
                    "negative_block": negative,
                    "case_id": case_id,
                    "note": note,
                }
                body = fill_template(asset_template["prompt"], values)
                left = sorted(set(PLACEHOLDER_RE.findall(body)))
                if left:
                    warnings.append("asset %s prompt has unfilled placeholders: %s" % (asset_id, ", ".join(left)))
                header = "\n".join(
                    [
                        "# G01 asset-sheet prompt package",
                        "# kind: asset_sheet",
                        "# prompt-id: asset-%s" % asset_id,
                        "# asset-id: %s" % asset_id,
                        "# object: %s" % asset.get("object"),
                        "# recipe: %s" % recipe,
                        "# style-id: %s" % manifest.get("style_id"),
                        "# style-lock-sha256: %s" % style_hash,
                        "# note: %s" % note,
                        "# Generate this object ONCE, approve it in the asset map, then reuse it in every figure.",
                        "# ---",
                    ]
                )
                text = header + "\n" + body.rstrip() + "\n"
                filename = "asset-%s.prompt%s.txt" % (safe_name(asset_id), suffix)
                write_utf8(out_dir / filename, text)
                manifest["asset_prompts"].append(
                    {
                        "asset_id": asset_id,
                        "object": asset.get("object"),
                        "recipe": recipe,
                        "prompt_file": filename,
                        "prompt_sha256": sha256_text(text),
                        "style_lock_sha256": style_hash,
                    }
                )
        manifest["assets"] = norm["asset_summary"]
        manifest["verdict"] = "blocked" if errors else "ready"

    if asset_map_path and not errors:
        rows = [
            [
                "asset_id",
                "object",
                "recipe",
                "status",
                "total_uses",
                "reuse_required",
                "source",
                "description",
            ]
        ]
        for summary in norm["asset_summary"]:
            rows.append(
                [
                    summary["asset_id"],
                    summary["object"],
                    summary["recipe"],
                    summary["status"],
                    summary["total_uses"],
                    "" if summary["reuse_required"] is None else summary["reuse_required"],
                    summary["source"] or "",
                    summary["description"] or "",
                ]
            )
        buf = io.StringIO()
        writer = csv.writer(buf, lineterminator="\n")
        writer.writerows(rows)
        write_utf8(asset_map_path, buf.getvalue())

    manifest["errors"] = list(dict.fromkeys(errors))
    manifest["warnings"] = list(dict.fromkeys(warnings))
    manifest["verdict"] = "blocked" if manifest["errors"] else "ready"
    if manifest_path:
        dump_json(manifest_path, manifest)
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description="compile style-locked figure prompts")
    parser.add_argument("--plan", required=True)
    parser.add_argument("--style", required=True)
    parser.add_argument("--templates", default=str(HERE.parent / "resources" / "prompt-templates.json"))
    parser.add_argument("--out", default="/app/work/prompts")
    parser.add_argument("--suffix", default="", help="e.g. '.example' for illustrative outputs")
    parser.add_argument("--manifest", default=None)
    parser.add_argument("--asset-map", default=None)
    args = parser.parse_args(argv)

    plan = load_json(args.plan)
    style = load_json(args.style)
    templates = load_json(args.templates)
    if plan is None or style is None or templates is None:
        print("VERDICT: unreadable")
        print("one of --plan / --style / --templates is missing or not valid JSON")
        return 2
    manifest_path = args.manifest or str(Path(args.out) / ("prompt_manifest%s.json" % args.suffix))
    manifest = generate(
        plan,
        style,
        templates,
        args.out,
        suffix=args.suffix,
        manifest_path=manifest_path,
        asset_map_path=args.asset_map,
    )
    print("style_id:", manifest.get("style_id"))
    print("style lock sha256:", manifest.get("style_lock_sha256"))
    print("figures:", len(manifest["figures"]), "| asset prompts:", len(manifest["asset_prompts"]))
    print("errors:", len(manifest["errors"]))
    for err in manifest["errors"]:
        print("  ERROR:", err)
    print("warnings:", len(manifest["warnings"]))
    for warn in manifest["warnings"]:
        print("  WARN :", warn)
    print("manifest:", manifest_path)
    print("VERDICT:", manifest["verdict"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
