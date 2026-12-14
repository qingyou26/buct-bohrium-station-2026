#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""style_lock.py — the single source of truth for a figure series' visual style.

Subcommands
-----------
validate  check a style config and print errors / warnings (does not modify it)
seal      compute lock_sha256 and write a sealed copy; a later validate will
          fail if anything except the hash itself was edited
diff      compare two style configs and classify every change as
          info (metadata), extension (new recipe) or break (visual drift)
text      print the deterministic style contract block embedded in prompts

    python3 scripts/style_lock.py validate --config work/style-lock.json
    python3 scripts/style_lock.py seal --config work/style-lock.json --out work/style-lock.sealed.json
    python3 scripts/style_lock.py diff --before old.json --after new.json

Design rule: the style is a *vocabulary* (palette roles, fonts, stroke widths,
icon idioms, render recipes). Which object uses which recipe belongs to the
asset map, so adding a new object does not silently change the visual style.
Read the printed VERDICT; the process intentionally exits 0 after a completed
check (exit 2 only means a file could not be read at all).
"""

import argparse
import copy
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from _common import canonical_json, dump_json, load_json, sha256_text  # noqa: E402

SCHEMA_VERSION = "1.0"
REQUIRED_TOP = [
    "schema_version",
    "style_id",
    "source",
    "palette",
    "typography",
    "strokes",
    "shapes",
    "icons",
    "render_recipes",
    "rules",
]
METADATA_KEYS = {
    "source",
    "lock_sha256",
    "created_at",
    "updated_at",
    "notes",
    "description",
    "name",
}
# The connector key is a mapping of style facts; these are the ones the
# prompt builder and the QC reader understand. Unknown extra keys are allowed.
CONNECTOR_KEYS = ("style", "arrowhead", "orthogonal", "label_placement")


# --------------------------------------------------------------------------
# small validators
# --------------------------------------------------------------------------

def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def norm_hex(value):
    """#abc -> #AABBCC, #aabbcc -> #AABBCC; None when not a hex colour."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if len(text) == 4 and text.startswith("#"):
        text = "#" + "".join(ch * 2 for ch in text[1:])
    if len(text) == 7 and text.startswith("#"):
        try:
            int(text[1:], 16)
        except ValueError:
            return None
        return text.upper()
    return None


def palette_map(cfg):
    """role -> normalized #RRGGBB for every usable palette entry."""
    out = {}
    palette = cfg.get("palette") if isinstance(cfg, dict) else None
    if isinstance(palette, dict):
        for role, value in palette.items():
            if isinstance(value, dict):  # tolerate {"hex": "..."} for reading
                value = value.get("hex")
            hx = norm_hex(value)
            if hx:
                out[str(role)] = hx
    return out


def allowed_colors(cfg):
    """Every hex a delivered figure may use (palette + explicit extras + canvas)."""
    colors = set(palette_map(cfg).values())
    extra = cfg.get("extra_allowed_hex") or []
    if isinstance(extra, list):
        for value in extra:
            hx = norm_hex(value)
            if hx:
                colors.add(hx)
    canvas = cfg.get("canvas") or {}
    if isinstance(canvas, dict):
        hx = norm_hex(canvas.get("background"))
        if hx:
            colors.add(hx)
    return colors


def allowed_fonts(cfg):
    fonts = set()
    typo = cfg.get("typography") or {}
    family = typo.get("family") if isinstance(typo, dict) else None
    if isinstance(family, dict):
        for value in family.values():
            if isinstance(value, str) and value.strip():
                fonts.add(value.strip())
    fallback = typo.get("fallback") if isinstance(typo, dict) else None
    if isinstance(fallback, list):
        for value in fallback:
            if isinstance(value, str) and value.strip():
                fonts.add(value.strip())
    return fonts


def allowed_font_sizes(cfg):
    typo = cfg.get("typography") or {}
    sizes = typo.get("sizes_pt") if isinstance(typo, dict) else None
    if not isinstance(sizes, dict):
        return set()
    return {round(float(v), 4) for v in sizes.values() if is_number(v)}


def allowed_stroke_widths(cfg):
    strokes = cfg.get("strokes") or {}
    widths = strokes.get("widths_pt") if isinstance(strokes, dict) else None
    if not isinstance(widths, dict):
        return set()
    return {round(float(v), 4) for v in widths.values() if is_number(v)}


# --------------------------------------------------------------------------
# validate
# --------------------------------------------------------------------------

def validate_style(cfg):
    """Return (errors, warnings). Empty errors means the config is usable."""
    errors, warnings = [], []
    if not isinstance(cfg, dict):
        return ["style config root must be a JSON object"], []

    for key in REQUIRED_TOP:
        if key not in cfg:
            errors.append("missing required field: %s" % key)

    if "schema_version" in cfg and str(cfg.get("schema_version")) != SCHEMA_VERSION:
        errors.append(
            "schema_version must be %r, got %r" % (SCHEMA_VERSION, cfg.get("schema_version"))
        )
    if "style_id" in cfg and not (
        isinstance(cfg.get("style_id"), str) and cfg.get("style_id", "").strip()
    ):
        errors.append("style_id must be a non-empty string")

    source = cfg.get("source")
    if source is not None:
        if not isinstance(source, dict):
            errors.append("source must be an object with a 'type'")
        elif not (isinstance(source.get("type"), str) and source.get("type").strip()):
            errors.append("source.type must be a non-empty string")
        elif isinstance(source.get("refs"), list):
            for i, ref in enumerate(source.get("refs") or []):
                if not isinstance(ref, str) or not ref.strip():
                    errors.append("source.refs[%d] must be a non-empty string" % i)

    # palette -----------------------------------------------------------------
    palette = cfg.get("palette")
    if palette is not None:
        if not isinstance(palette, dict) or not palette:
            errors.append("palette must be a non-empty object mapping role -> '#RRGGBB'")
        else:
            for role, value in palette.items():
                if not isinstance(role, str) or not role.strip():
                    errors.append("palette role names must be non-empty strings")
                if isinstance(value, dict):
                    errors.append(
                        "palette.%s must be a hex string, not an object" % role
                    )
                elif norm_hex(value) is None:
                    errors.append(
                        "palette.%s is not a valid #RGB/#RRGGBB colour: %r" % (role, value)
                    )
            if "ink" not in palette:
                warnings.append("palette has no 'ink' role (text/outline colour is implicit)")
            if "background" not in palette and not (
                isinstance(cfg.get("canvas"), dict) and cfg["canvas"].get("background")
            ):
                warnings.append("no background colour: set palette.background or canvas.background")

    extra = cfg.get("extra_allowed_hex")
    if extra is not None:
        if not isinstance(extra, list):
            errors.append("extra_allowed_hex must be an array")
        else:
            for i, value in enumerate(extra):
                if norm_hex(value) is None:
                    errors.append("extra_allowed_hex[%d] is not a hex colour" % i)

    canvas = cfg.get("canvas")
    if canvas is not None and isinstance(canvas, dict):
        if "background" in canvas and norm_hex(canvas.get("background")) is None:
            errors.append("canvas.background is not a hex colour")
        if "margin_mm" in canvas and not (is_number(canvas.get("margin_mm")) and canvas["margin_mm"] >= 0):
            errors.append("canvas.margin_mm must be a number >= 0")

    # typography --------------------------------------------------------------
    typo = cfg.get("typography")
    if typo is not None:
        if not isinstance(typo, dict):
            errors.append("typography must be an object")
        else:
            family = typo.get("family")
            if not isinstance(family, dict) or not family:
                errors.append("typography.family must be a non-empty object")
            else:
                for lang, name in family.items():
                    if not isinstance(name, str) or not name.strip():
                        errors.append("typography.family.%s must be a non-empty string" % lang)
                for required_lang in ("latin",):
                    if required_lang not in family:
                        warnings.append(
                            "typography.family has no '%s' entry; prompts will not state the Latin font"
                            % required_lang
                        )
            fallback = typo.get("fallback")
            if fallback is not None:
                if not isinstance(fallback, list) or not all(
                    isinstance(x, str) and x.strip() for x in fallback
                ):
                    errors.append("typography.fallback must be an array of non-empty strings")
            sizes = typo.get("sizes_pt")
            if not isinstance(sizes, dict) or not sizes:
                errors.append("typography.sizes_pt must be a non-empty object of positive numbers")
            else:
                for role, value in sizes.items():
                    if not (is_number(value) and value > 0):
                        errors.append("typography.sizes_pt.%s must be a positive number" % role)
            weights = typo.get("weights")
            if weights is not None:
                if not isinstance(weights, dict) or not all(
                    isinstance(k, str) and isinstance(v, str) for k, v in weights.items()
                ):
                    errors.append("typography.weights must be an object of role -> weight string")

    # strokes -----------------------------------------------------------------
    strokes = cfg.get("strokes")
    if strokes is not None:
        if not isinstance(strokes, dict):
            errors.append("strokes must be an object")
        else:
            widths = strokes.get("widths_pt")
            if not isinstance(widths, dict) or not widths:
                errors.append("strokes.widths_pt must be a non-empty object of positive numbers")
            else:
                for role, value in widths.items():
                    if not (is_number(value) and value > 0):
                        errors.append("strokes.widths_pt.%s must be a positive number" % role)
            connector = strokes.get("connector")
            if connector is not None:
                if not isinstance(connector, dict):
                    errors.append("strokes.connector must be an object")
                else:
                    for key in CONNECTOR_KEYS:
                        if key in connector and not isinstance(
                            connector.get(key), (str, bool)
                        ):
                            errors.append("strokes.connector.%s must be a string or boolean" % key)
            for key in ("join", "cap"):
                if key in strokes and not isinstance(strokes.get(key), str):
                    errors.append("strokes.%s must be a string" % key)

    # shapes / icons ----------------------------------------------------------
    shapes = cfg.get("shapes")
    if shapes is not None:
        if not isinstance(shapes, dict):
            errors.append("shapes must be an object")
        else:
            for key in ("gradient", "shadow"):
                if key in shapes and not isinstance(shapes.get(key), bool):
                    errors.append("shapes.%s must be true or false" % key)
            if "corner_radius_mm" in shapes and not (
                is_number(shapes.get("corner_radius_mm")) and shapes["corner_radius_mm"] >= 0
            ):
                errors.append("shapes.corner_radius_mm must be a number >= 0")
    icons = cfg.get("icons")
    if icons is not None:
        if not isinstance(icons, dict):
            errors.append("icons must be an object")
        elif icons and not isinstance(icons.get("style"), str):
            errors.append("icons.style must be a string describing the icon idiom")

    # render recipes ----------------------------------------------------------
    recipes = cfg.get("render_recipes")
    if recipes is not None:
        if not isinstance(recipes, dict) or not recipes:
            errors.append("render_recipes must be a non-empty object recipe_id -> recipe")
        else:
            pal = palette_map(cfg)
            sizes = set((((cfg.get("typography") or {}).get("sizes_pt")) or {}).keys())
            widths = set((((cfg.get("strokes") or {}).get("widths_pt")) or {}).keys())
            for rid, recipe in recipes.items():
                if not isinstance(recipe, dict):
                    errors.append("render_recipes.%s must be an object" % rid)
                    continue
                for role_key in ("fill_role", "outline_role"):
                    if role_key in recipe and recipe[role_key] not in pal:
                        errors.append(
                            "render_recipes.%s.%s=%r is not a palette role"
                            % (rid, role_key, recipe[role_key])
                        )
                if "label_role" in recipe and recipe["label_role"] not in sizes:
                    errors.append(
                        "render_recipes.%s.label_role=%r is not in typography.sizes_pt"
                        % (rid, recipe["label_role"])
                    )
                if "outline_width" in recipe and recipe["outline_width"] not in widths:
                    errors.append(
                        "render_recipes.%s.outline_width=%r is not in strokes.widths_pt"
                        % (rid, recipe["outline_width"])
                    )
                if not any(
                    recipe.get(k) for k in ("fill_role", "outline_role", "icon", "description")
                ):
                    warnings.append(
                        "render_recipes.%s does not reference a palette role or describe an icon" % rid
                    )

    # rules -------------------------------------------------------------------
    rules = cfg.get("rules")
    if rules is not None:
        if not isinstance(rules, dict):
            errors.append("rules must be an object")
        else:
            for key in ("require", "forbid"):
                if key in rules and not isinstance(rules.get(key), list):
                    errors.append("rules.%s must be an array of strings" % key)
            if "require" not in rules and "forbid" not in rules:
                warnings.append("rules has neither 'require' nor 'forbid' entries")

    # seal --------------------------------------------------------------------
    stored = cfg.get("lock_sha256")
    if stored is not None:
        if not isinstance(stored, str) or len(stored) != 64:
            errors.append("lock_sha256 must be a 64-character hex digest")
        else:
            computed = canonical_style_hash(cfg)
            if stored.lower() != computed:
                errors.append(
                    "lock_sha256 mismatch: stored %s... != computed %s...; the style "
                    "was edited after sealing. Re-run 'seal' and review a diff."
                    % (stored[:12], computed[:12])
                )
    elif "lock_sha256" not in cfg:
        warnings.append("style is not sealed (no lock_sha256); run 'style_lock.py seal'")
    return errors, warnings


# --------------------------------------------------------------------------
# hash
# --------------------------------------------------------------------------

def style_payload(cfg):
    payload = copy.deepcopy(cfg) if isinstance(cfg, dict) else {}
    payload.pop("lock_sha256", None)
    return payload


def canonical_style_hash(cfg):
    return sha256_text(canonical_json(style_payload(cfg)))


def seal_style(cfg):
    sealed = copy.deepcopy(cfg)
    sealed["lock_sha256"] = canonical_style_hash(sealed)
    return sealed


# --------------------------------------------------------------------------
# deterministic prompt contract text
# --------------------------------------------------------------------------

def _fmt(value):
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (int, float)):
        return ("%g" % value)
    if isinstance(value, (list, tuple)):
        return ", ".join(str(v) for v in value)
    if isinstance(value, dict):
        return "; ".join("%s=%s" % (k, _fmt(v)) for k, v in value.items())
    return str(value)


def style_contract_text(cfg):
    """Mechanical, deterministic style block reused VERBATIM in every prompt."""
    pal = palette_map(cfg)
    lines = []
    lines.append("STYLE LOCK %s (sha256 %s)" % (cfg.get("style_id"), canonical_style_hash(cfg)))
    lines.append(
        "COLOURS (use only these exact hex values; no other colour is allowed): "
        + "; ".join("%s=%s" % (k, pal[k]) for k in sorted(pal))
    )
    extra = cfg.get("extra_allowed_hex") or []
    if extra:
        lines.append("Additional allowed colours: " + ", ".join(str(x) for x in extra))
    typo = cfg.get("typography") or {}
    lines.append("FONTS: " + "; ".join("%s=%s" % (k, v) for k, v in (typo.get("family") or {}).items()))
    if typo.get("fallback"):
        lines.append("Font fallbacks: " + ", ".join(str(x) for x in typo.get("fallback")))
    lines.append(
        "FONT SIZES (pt): "
        + "; ".join("%s=%g" % (k, float(v)) for k, v in (typo.get("sizes_pt") or {}).items() if is_number(v))
    )
    if typo.get("weights"):
        lines.append("FONT WEIGHTS: " + _fmt(typo.get("weights")))
    strokes = cfg.get("strokes") or {}
    lines.append(
        "STROKE WIDTHS (pt): "
        + "; ".join("%s=%g" % (k, float(v)) for k, v in (strokes.get("widths_pt") or {}).items() if is_number(v))
    )
    if isinstance(strokes.get("connector"), dict):
        lines.append("CONNECTORS: " + _fmt(strokes.get("connector")))
    if strokes.get("join") or strokes.get("cap"):
        lines.append("Line join/cap: %s / %s" % (strokes.get("join"), strokes.get("cap")))
    shapes = cfg.get("shapes") or {}
    lines.append(
        "SHAPES: corner_radius_mm=%s; gradient=%s; shadow=%s"
        % (
            _fmt(shapes.get("corner_radius_mm")),
            _fmt(shapes.get("gradient", False)),
            _fmt(shapes.get("shadow", False)),
        )
    )
    icons = cfg.get("icons") or {}
    lines.append("ICONS: " + _fmt(icons))
    lines.append("RENDER RECIPES (one fixed idiom per recipe; reuse the approved asset):")
    for rid in sorted((cfg.get("render_recipes") or {}).keys()):
        recipe = (cfg.get("render_recipes") or {})[rid]
        parts = []
        if isinstance(recipe, dict):
            for key in ("icon", "fill_role", "outline_role", "outline_width", "label_role", "size_rule", "notes"):
                if key in recipe:
                    parts.append("%s=%s" % (key, _fmt(recipe[key])))
        lines.append("  - %s: %s" % (rid, "; ".join(parts)))
    layout = cfg.get("layout") or {}
    if layout:
        lines.append("LAYOUT CONSTANTS: " + _fmt(layout))
    rules = cfg.get("rules") or {}
    if rules.get("require"):
        lines.append("MUST: " + " | ".join(str(x) for x in rules.get("require")))
    if rules.get("forbid"):
        lines.append("NEVER: " + " | ".join(str(x) for x in rules.get("forbid")))
    return "\n".join(lines)


# --------------------------------------------------------------------------
# diff
# --------------------------------------------------------------------------

def _flatten(obj, prefix=""):
    out = {}
    if isinstance(obj, dict):
        if not obj and prefix:
            out[prefix] = {}
        for key in sorted(obj.keys(), key=str):
            child = "%s.%s" % (prefix, key) if prefix else str(key)
            out.update(_flatten(obj[key], child))
    else:
        out[prefix] = obj
    return out


def _severity(path, kind):
    top = path.split(".")[0]
    if top in METADATA_KEYS:
        return "info"
    if top == "render_recipes" and kind == "added":
        return "extension"
    return "break"


def diff_style(before, after):
    """Return {changes, verdict} with severity per leaf change."""
    flat_a = _flatten(before if isinstance(before, dict) else {})
    flat_b = _flatten(after if isinstance(after, dict) else {})
    changes = []
    for path in sorted(set(flat_a) | set(flat_b)):
        if path not in flat_a:
            kind = "added"
        elif path not in flat_b:
            kind = "removed"
        elif flat_a[path] == flat_b[path]:
            continue
        else:
            kind = "changed"
        changes.append(
            {
                "path": path,
                "kind": kind,
                "severity": _severity(path, kind),
                "before": flat_a.get(path),
                "after": flat_b.get(path),
            }
        )
    if any(c["severity"] == "break" for c in changes):
        verdict = "drift"
    elif any(c["severity"] == "extension" for c in changes):
        verdict = "extension_only"
    else:
        verdict = "same"
    return {"changes": changes, "verdict": verdict}


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def _read_config(path):
    cfg = load_json(path)
    return cfg


def cmd_validate(args):
    cfg = _read_config(args.config)
    if cfg is None:
        print("VERDICT: unreadable")
        print("reason: cannot parse %s as JSON" % args.config)
        return 2
    errors, warnings = validate_style(cfg)
    report = {
        "action": "validate",
        "config": str(args.config),
        "style_id": cfg.get("style_id") if isinstance(cfg, dict) else None,
        "computed_sha256": canonical_style_hash(cfg),
        "errors": errors,
        "warnings": warnings,
        "verdict": "valid" if not errors else "invalid",
    }
    if args.json:
        if args.out:
            dump_json(args.out, report)
        import json as _json

        print(_json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    print("style_id      :", report["style_id"])
    print("computed sha  :", report["computed_sha256"])
    print("errors        :", len(errors))
    for e in errors:
        print("  ERROR:", e)
    print("warnings      :", len(warnings))
    for w in warnings:
        print("  WARN :", w)
    print("VERDICT:", report["verdict"])
    if args.out:
        dump_json(args.out, report)
    return 0


def cmd_seal(args):
    cfg = _read_config(args.config)
    if cfg is None:
        print("VERDICT: unreadable")
        return 2
    errors, _ = validate_style(cfg)
    hard = [e for e in errors if not e.startswith("lock_sha256 mismatch")]
    if hard:
        print("VERDICT: invalid — fix these before sealing:")
        for e in hard:
            print("  ERROR:", e)
        return 0
    sealed = seal_style(cfg)
    out = args.out or args.config
    dump_json(out, sealed)
    print("sealed:", out)
    print("lock_sha256:", sealed["lock_sha256"])
    print("VERDICT: sealed")
    return 0


def cmd_diff(args):
    before = _read_config(args.before)
    after = _read_config(args.after)
    if before is None or after is None:
        print("VERDICT: unreadable")
        return 2
    report = diff_style(before, after)
    report["action"] = "diff"
    report["before"] = str(args.before)
    report["after"] = str(args.after)
    if args.out:
        dump_json(args.out, report)
    counts = {}
    for change in report["changes"]:
        counts[change["severity"]] = counts.get(change["severity"], 0) + 1
    print("changes:", len(report["changes"]), counts)
    for change in report["changes"]:
        print(
            "  [%s] %s %s: %r -> %r"
            % (
                change["severity"],
                change["kind"],
                change["path"],
                change["before"],
                change["after"],
            )
        )
    print("VERDICT:", report["verdict"])
    return 0


def cmd_text(args):
    cfg = _read_config(args.config)
    if cfg is None:
        print("VERDICT: unreadable")
        return 2
    print(style_contract_text(cfg))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="validate / seal / diff a G01 style lock")
    sub = parser.add_subparsers(dest="command", required=True)

    p_val = sub.add_parser("validate")
    p_val.add_argument("--config", required=True)
    p_val.add_argument("--json", action="store_true")
    p_val.add_argument("--out", default=None)
    p_val.set_defaults(func=cmd_validate)

    p_seal = sub.add_parser("seal")
    p_seal.add_argument("--config", required=True)
    p_seal.add_argument("--out", default=None)
    p_seal.set_defaults(func=cmd_seal)

    p_diff = sub.add_parser("diff")
    p_diff.add_argument("--before", required=True)
    p_diff.add_argument("--after", required=True)
    p_diff.add_argument("--out", default=None)
    p_diff.set_defaults(func=cmd_diff)

    p_text = sub.add_parser("text")
    p_text.add_argument("--config", required=True)
    p_text.set_defaults(func=cmd_text)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
