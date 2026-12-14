#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_example.py — deterministic end-to-end smoke run on the synthetic example.

    python3 scripts/run_example.py

Writes illustrative text artifacts under examples/output/ (prompts, prompt
manifest, asset-map CSV, a good and a deliberately bad QC report, a style-drift
diff and a delivery report). Demo SVGs are generated in a temporary directory
and are NOT written into the package: the submission must stay text-only.

Everything here is labeled 示例，非评分案例. Nothing is a scored case, no image
model is called, and no claim about a real generated figure is made.
"""

import argparse
import contextlib
import copy
import io
import json
import sys
from pathlib import Path
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from _common import dump_json, load_json, temp_dir, write_utf8  # noqa: E402
from delivery_check import audit_output, print_report as print_delivery  # noqa: E402
from figure_qc import evaluate as qc_evaluate  # noqa: E402
from figure_qc import print_report as print_qc  # noqa: E402
from make_prompts import generate as generate_prompts  # noqa: E402
from make_prompts import prepare  # noqa: E402
from style_lock import diff_style, palette_map, validate_style  # noqa: E402

ROOT = HERE.parent
EXAMPLES = ROOT / "examples"
INPUT = EXAMPLES / "input"
OUTPUT = EXAMPLES / "output"
TEMPLATES = ROOT / "resources" / "prompt-templates.json"


def shape_svg(recipe, style, x, y, asset_id, index, instance_no, bad_color=False):
    palette = palette_map(style)
    widths = (style.get("strokes") or {}).get("widths_pt") or {}
    fill_role = recipe.get("fill_role", "primary")
    outline_role = recipe.get("outline_role", "ink")
    fill = palette.get(fill_role, "#FFFFFF")
    outline = palette.get(outline_role, "#1F2933")
    width_role = recipe.get("outline_width", "outline")
    width = widths.get(width_role, 0.6)
    if bad_color and instance_no == 0:
        fill = "#FF00FF"
    icon = str(recipe.get("icon") or "sphere")
    attrs = 'data-asset-id="%s" data-recipe="%s" data-instance="%d"' % (
        escape(str(asset_id)),
        escape(str(recipe.get("_recipe_id", ""))),
        instance_no,
    )
    common = 'fill="%s" stroke="%s" stroke-width="%s"' % (fill, outline, width)
    if "tri" in icon.lower():
        body = '<polygon points="%d,%d %d,%d %d,%d" %s/>' % (
            x, y - 26, x - 26, y + 20, x + 26, y + 20, common
        )
    elif "bilayer" in icon.lower() or "membrane" in icon.lower():
        body = '<rect x="%d" y="%d" width="70" height="26" rx="10" ry="10" %s/>' % (
            x - 35, y - 13, common
        )
    else:
        body = '<circle cx="%d" cy="%d" r="28" %s/>' % (x, y, common)
    return "<g %s>%s</g>" % (attrs, body)


def demo_svg(style, fig, assets_by_id, bad=False):
    palette = palette_map(style)
    background = palette.get("background") or (style.get("canvas") or {}).get("background") or "#FFFFFF"
    labels = list(fig.get("_labels") or [])
    if bad and len(labels) > 1:
        labels = labels[:1] + labels[2:]
    objects = list(fig.get("_objects") or [])
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="900" height="600" viewBox="0 0 900 600">',
        '<rect x="0" y="0" width="900" height="600" fill="%s"/>' % background,
    ]
    if bad:
        parts.append(
            '<defs><linearGradient id="badgrad" x1="0" y1="0" x2="1" y2="0">'
            '<stop offset="0" stop-color="#FF00FF"/><stop offset="1" stop-color="#FFFFFF"/>'
            '</linearGradient><filter id="badshadow"><feDropShadow dx="2" dy="2" stdDeviation="2"/>'
            "</filter></defs>"
        )
    counter = 0
    parts.append('<g id="objects">')
    for obj in objects:
        asset = assets_by_id.get(obj["asset_id"]) or {}
        recipe = dict((style.get("render_recipes") or {}).get(asset.get("recipe")) or {})
        recipe["_recipe_id"] = asset.get("recipe", "")
        for instance_index in range(int(obj["count"])):
            if bad and obj is objects[0] and instance_index == 0:
                continue  # seeded violation: one instance too few
            col = counter % 6
            row = counter // 6
            x, y = 120 + col * 130, 130 + row * 150
            parts.append(
                shape_svg(
                    recipe,
                    style,
                    x,
                    y,
                    obj["asset_id"],
                    counter,
                    instance_index,
                    bad_color=bad and obj is objects[0],
                )
            )
            counter += 1
    parts.append("</g>")
    parts.append('<g id="labels">')
    for index, label in enumerate(labels):
        family = "Arial"
        if bad and index == 0:
            family = "Comic Sans MS"
        parts.append(
            '<text x="40" y="%d" font-family="%s" font-size="7" fill="%s">%s</text>'
            % (500 + index * 20, family, palette.get("ink", "#1F2933"), escape(label))
        )
    parts.append("</g>")
    if bad:
        parts.append('<rect x="0" y="0" width="900" height="600" fill="none" stroke="#1F2933" stroke-width="0.6" filter="url(#badshadow)"/>')
    parts.append("</svg>")
    return "\n".join(parts)


def write_demo_figures(style, plan, templates, directory, bad=False):
    norm, errors, _ = prepare(plan, style, templates)
    if errors:
        raise RuntimeError("example plan invalid: %s" % "; ".join(errors))
    assets_by_id = norm["assets_by_id"]
    figures_dir = Path(directory) / "figures"
    figures_dir.mkdir(parents=True, exist_ok=True)
    new_plan = copy.deepcopy(plan)
    for fig, norm_fig in zip(new_plan["figures"], norm["figures"]):
        figure_id = str(fig.get("figure_id"))
        svg = demo_svg(style, norm_fig, assets_by_id, bad=bad and figure_id == "fig01")
        write_utf8(figures_dir / ("%s.svg" % figure_id), svg + "\n")
        fig["output"] = {"svg": "figures/%s.svg" % figure_id}
    return new_plan


def demo_delivery(style, plan, templates, manifest_files, asset_map_path, case_path, tmp):
    """Build a temporary delivery and audit it; returns a deterministic report."""
    out_dir = Path(tmp) / "demo-delivery"
    good_plan = write_demo_figures(style, plan, templates, out_dir, bad=False)
    out_dir.mkdir(parents=True, exist_ok=True)
    dump_json(out_dir / "style-config.json", style)
    dump_json(out_dir / "figure-plan.json", good_plan)
    write_utf8(out_dir / "asset-map.csv", Path(asset_map_path).read_text(encoding="utf-8"))
    result = {
        "case_id": plan.get("case_id"),
        "status": "ok",
        "figures": [
            {
                "figure_id": f.get("figure_id"),
                "svg": f["output"]["svg"],
                "asset_ids": sorted(
                    {
                        o.get("asset_id")
                        for o in (((f.get("content") or {}).get("objects")) or [])
                        if isinstance(o, dict) and o.get("asset_id")
                    }
                ),
            }
            for f in good_plan["figures"]
        ],
        "style_config": "style-config.json",
        "asset_mapping": "asset-map.csv",
        "qc": {"verdict": "consistent"},
        "sources": [{"role": "example", "note": "synthetic demo, not a scored case"}],
        "uncertainty": [],
        "change_log": [{"action": "demo_delivery", "detail": "generated synthetic SVGs in a temp dir"}],
    }
    dump_json(out_dir / "result.json", result)
    return audit_output(
        out_dir,
        out_dir / "result.json",
        str(case_path),
        str(out_dir / "style-config.json"),
        str(out_dir / "figure-plan.json"),
        str(out_dir / "asset-map.csv"),
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description="run the synthetic G01 example")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    case = load_json(INPUT / "case.example.json")
    plan = load_json(INPUT / "figure-plan.example.json")
    style = load_json(INPUT / "style-config.example.json")
    templates = load_json(TEMPLATES)
    if case is None or plan is None or style is None or templates is None:
        print("EXAMPLE: unreadable input")
        return 2

    errors, warnings = validate_style(style)
    print("example style validation:", "valid" if not errors else "invalid", "errors=%d warnings=%d" % (len(errors), len(warnings)))
    if errors:
        return 2

    OUTPUT.mkdir(parents=True, exist_ok=True)
    prompts_dir = OUTPUT / "prompts"
    manifest_path = OUTPUT / "prompt_manifest.example.json"
    asset_map_path = OUTPUT / "asset-map.example.csv"
    manifest = generate_prompts(
        plan,
        style,
        templates,
        prompts_dir,
        suffix=".example",
        manifest_path=manifest_path,
        asset_map_path=asset_map_path,
    )
    print("prompts:", len(manifest["figures"]), "figure +", len(manifest["asset_prompts"]), "asset | verdict:", manifest["verdict"])
    if manifest["errors"]:
        print("  prompt errors:", "; ".join(manifest["errors"]))
        return 2

    norm, norm_errors, _ = prepare(plan, style, templates)
    if norm_errors:
        print("example plan invalid:", "; ".join(norm_errors))
        return 2
    manifest_loaded = load_json(manifest_path)

    # good QC ---------------------------------------------------------------
    with temp_dir("g01-good-") as tmp:
        good_plan = write_demo_figures(style, plan, templates, tmp, bad=False)
        good_report = qc_evaluate(
            good_plan,
            style,
            prompt_manifest=manifest_loaded,
            prompt_manifest_dir=str(manifest_path.parent),
            base_dir=tmp,
        )
    dump_json(OUTPUT / "figure_qc.example.json", good_report)
    print("good QC verdict:", good_report["verdict"], "| summary:", good_report["summary"])

    # seeded-bad QC ----------------------------------------------------------
    with temp_dir("g01-bad-") as tmp:
        bad_plan = write_demo_figures(style, plan, templates, tmp, bad=True)
        bad_report = qc_evaluate(
            bad_plan,
            style,
            prompt_manifest=manifest_loaded,
            prompt_manifest_dir=str(manifest_path.parent),
            base_dir=tmp,
        )
    dump_json(OUTPUT / "figure_qc.bad.example.json", bad_report)
    print("bad QC verdict:", bad_report["verdict"], "| summary:", bad_report["summary"])

    # style drift diff -------------------------------------------------------
    drifted = copy.deepcopy(style)
    drifted["palette"]["primary"] = "#E00000"
    drifted["typography"]["family"]["latin"] = "Times New Roman"
    drifted["strokes"]["widths_pt"]["outline"] = 1.6
    drift_report = diff_style(style, drifted)
    drift_report["note"] = "示例，非评分案例。在 style 上改动 palette.primary、typography.family.latin、strokes.widths_pt.outline 后应被判定为 drift。"
    dump_json(OUTPUT / "style-diff.example.json", drift_report)
    print("style diff verdict:", drift_report["verdict"], "| changes:", len(drift_report["changes"]))

    # delivery audit ---------------------------------------------------------
    with temp_dir("g01-delivery-") as tmp:
        delivery_report = demo_delivery(
            style, plan, templates, manifest, asset_map_path, INPUT / "case.example.json", tmp
        )
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        print_delivery(delivery_report)
    write_utf8(
        OUTPUT / "delivery-report.example.txt",
        "示例，非评分案例。以下是对临时目录中合成交付物的 delivery_check 输出（SVG 仅在临时目录生成，未放入提交包）。\n"
        + buffer.getvalue(),
    )
    print("delivery audit verdict:", delivery_report["verdict"])

    print("示例，非评分案例：示例运行完成；输出在 examples/output/。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
