#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""selftest.py — prove both the success and the failure paths of this Skill.

    python3 scripts/selftest.py --report evidence/selftest.txt

Uses only the synthetic example (示例，非评分案例), writes only to temporary
directories, and does not call an image model. It asserts that good input passes
the scripts and that seeded-bad input is actually rejected. The report includes
machine-readable metrics and the final package audit. Exits 0 always; read the
last line (SELFTEST: n/n PASS).
"""

import argparse
import contextlib
import copy
import io
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from _common import dump_json, load_json, temp_dir, write_utf8  # noqa: E402
import contract_check as contract_check_module  # noqa: E402
import scaffold as scaffold_module  # noqa: E402
from contract_check import contract_fields  # noqa: E402
from delivery_check import audit_package  # noqa: E402
from figure_qc import evaluate as qc_evaluate  # noqa: E402
from make_prompts import generate as generate_prompts  # noqa: E402
from run_example import ROOT, demo_delivery, write_demo_figures  # noqa: E402
from style_lock import canonical_style_hash, diff_style, seal_style, validate_style  # noqa: E402

EXAMPLES = ROOT / "examples"
INPUT = EXAMPLES / "input"
TEMPLATES = ROOT / "resources" / "prompt-templates.json"


def quiet_call(function, argv):
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        function(argv)
    return buffer.getvalue()


def main(argv=None):
    parser = argparse.ArgumentParser(description="self-test the G01 figure-series scripts")
    parser.add_argument("--report", default=None, help="write the text report here (e.g. evidence/selftest.txt)")
    args = parser.parse_args(argv)

    plan = load_json(INPUT / "figure-plan.example.json")
    style = load_json(INPUT / "style-config.example.json")
    templates = load_json(TEMPLATES)
    case = load_json(INPUT / "case.example.json")
    if plan is None or style is None or templates is None or case is None:
        print("SELFTEST: 0/0 (example inputs unreadable)")
        return 0

    results = []

    def record(name, ok, detail=""):
        results.append({"name": name, "ok": bool(ok), "detail": detail})
        print("[%s] %s%s" % ("PASS" if ok else "FAIL", name, (" — " + detail) if detail else ""))

    # 1 style valid -----------------------------------------------------------
    errors, warnings = validate_style(style)
    record("style_example_valid", not errors, "errors=%d warnings=%d" % (len(errors), len(warnings)))

    # 2 invalid style detected ------------------------------------------------
    bad_style = copy.deepcopy(style)
    bad_style["palette"]["primary"] = "blue"
    bad_style["typography"]["sizes_pt"]["node_label"] = "big"
    bad_style["render_recipes"]["sphere_flat"]["fill_role"] = "missing_role"
    bad_errors, _ = validate_style(bad_style)
    record("style_invalid_detected", len(bad_errors) >= 3, "errors=%d" % len(bad_errors))

    # 3 seal detects tampering ------------------------------------------------
    sealed = seal_style(style)
    tampered = copy.deepcopy(sealed)
    tampered["palette"]["ink"] = "#000000"
    tamper_errors, _ = validate_style(tampered)
    record(
        "seal_tamper_detected",
        any("lock_sha256 mismatch" in e for e in tamper_errors) and not validate_style(sealed)[0],
        "tampered palette is detected; sealed copy stays valid",
    )

    # 4 diff classification ---------------------------------------------------
    drift = copy.deepcopy(style)
    drift["palette"]["primary"] = "#E00000"
    drift["typography"]["family"]["latin"] = "Times New Roman"
    drift["strokes"]["widths_pt"]["outline"] = 1.6
    drift_report = diff_style(style, drift)
    extension = copy.deepcopy(style)
    extension["render_recipes"]["new_recipe"] = copy.deepcopy(extension["render_recipes"]["sphere_flat"])
    extension_report = diff_style(style, extension)
    record(
        "style_diff_classifies",
        drift_report["verdict"] == "drift" and extension_report["verdict"] == "extension_only",
        "drift=%s extension=%s" % (drift_report["verdict"], extension_report["verdict"]),
    )

    with temp_dir("g01-selftest-") as tmp:
        tmp = Path(tmp)
        prompts_dir = tmp / "prompts"
        manifest_path = prompts_dir / "prompt_manifest.json"
        asset_map_path = tmp / "asset-map.csv"
        manifest = generate_prompts(
            plan,
            style,
            templates,
            prompts_dir,
            manifest_path=manifest_path,
            asset_map_path=asset_map_path,
        )
        prompt_texts = [
            (prompts_dir / entry["prompt_file"]).read_text(encoding="utf-8")
            for entry in manifest["figures"]
        ]
        ready = (
            manifest["verdict"] == "ready"
            and len(manifest["figures"]) == 3
            and all(manifest["style_lock_sha256"] in text for text in prompt_texts)
            and all("NEGATIVE PROMPT" in text for text in prompt_texts)
        )
        record("make_prompts_ready", ready, "figures=%d verdict=%s" % (len(manifest["figures"]), manifest["verdict"]))

        # determinism: a second run must produce identical prompt hashes ---------
        with temp_dir("g01-selftest-det-") as tmp2:
            prompts2 = Path(tmp2) / "prompts"
            manifest2 = generate_prompts(plan, style, templates, prompts2, manifest_path=prompts2 / "prompt_manifest.json")
            same = [f["prompt_sha256"] for f in manifest["figures"]] == [
                f["prompt_sha256"] for f in manifest2["figures"]
            ]
        record("prompt_generation_deterministic", same, "same prompt hashes across two runs")

        # 6 blocked generation ----------------------------------------------------
        blocked_plan = copy.deepcopy(plan)
        blocked_plan["figures"][0]["content"]["objects"][0]["asset_id"] = "A99"
        blocked_dir = tmp / "blocked"
        blocked = generate_prompts(blocked_plan, style, templates, blocked_dir)
        record(
            "make_prompts_blocks_bad_mapping",
            blocked["verdict"] == "blocked" and any("A99" in e for e in blocked["errors"]) and not (blocked_dir / "fig01.prompt.txt").exists(),
            "unknown asset id blocks prompt generation",
        )

        # 7/8 QC successes and seeded failures ------------------------------------
        good_dir = tmp / "good"
        good_plan = write_demo_figures(style, plan, templates, good_dir, bad=False)
        good_report = qc_evaluate(
            good_plan, style, prompt_manifest=manifest, prompt_manifest_dir=str(prompts_dir), base_dir=str(good_dir)
        )
        record("figure_qc_good_consistent", good_report["verdict"] == "consistent", "summary=%s" % good_report["summary"])

        bad_dir = tmp / "bad"
        bad_plan = write_demo_figures(style, plan, templates, bad_dir, bad=True)
        bad_report = qc_evaluate(
            bad_plan, style, prompt_manifest=manifest, prompt_manifest_dir=str(prompts_dir), base_dir=str(bad_dir)
        )
        codes = set()
        for figure in bad_report["figures"]:
            codes.update(issue["code"] for issue in figure["issues"])
        expected_codes = {
            "LABEL_MISSING",
            "COLOR_NOT_LOCKED",
            "FONT_NOT_LOCKED",
            "GRADIENT_FORBIDDEN",
            "SHADOW_FORBIDDEN",
            "ASSET_COUNT_MISMATCH",
        }
        record(
            "figure_qc_catches_seeded_violations",
            bad_report["verdict"] == "needs_fix" and expected_codes.issubset(codes),
            "missing=%s" % sorted(expected_codes - codes),
        )

        # 9 stale prompt detection ------------------------------------------------
        stale_plan = copy.deepcopy(good_plan)
        stale_plan["figures"][0]["content"]["labels"].append("STALE-LABEL")
        stale_report = qc_evaluate(
            stale_plan, style, prompt_manifest=manifest, prompt_manifest_dir=str(prompts_dir), base_dir=str(good_dir)
        )
        stale_codes = set()
        for figure in stale_report["figures"]:
            stale_codes.update(issue["code"] for issue in figure["issues"])
        record(
            "prompt_stale_detected",
            stale_report["verdict"] == "needs_fix" and "PROMPT_STALE" in stale_codes,
            "content changed after prompt compilation",
        )

        # 10 contract gate ---------------------------------------------------------
        skeleton_path = tmp / "skeleton-result.json"
        scaffold_output = quiet_call(
            scaffold_module.main,
            ["--case", str(INPUT / "case.example.json"), "--out", str(skeleton_path)],
        )
        skeleton_check = quiet_call(
            contract_check_module.main,
            ["--case", str(INPUT / "case.example.json"), "--out", str(skeleton_path)],
        )
        complete_path = tmp / "complete-result.json"
        complete = {field: "filled" for field in contract_fields(case)}
        complete["case_id"] = case.get("case_id")
        complete["status"] = "ok"
        complete["uncertainty"] = []
        dump_json(complete_path, complete)
        complete_check = quiet_call(
            contract_check_module.main,
            ["--case", str(INPUT / "case.example.json"), "--out", str(complete_path)],
        )
        record(
            "contract_gate_incomplete_then_complete",
            "VERDICT: incomplete" in skeleton_check and "VERDICT: complete" in complete_check and "wrote skeleton" in scaffold_output,
            "skeleton flagged, filled result passes (empty uncertainty allowed)",
        )

        # 11 delivery check on a temporary demo delivery --------------------------
        with temp_dir("g01-selftest-delivery-") as delivery_tmp:
            delivery_report = demo_delivery(
                style, plan, templates, manifest, asset_map_path, INPUT / "case.example.json", delivery_tmp
            )
        record("delivery_check_pass", delivery_report["verdict"] == "pass", "checks=%d" % len(delivery_report["checks"]))

    # 12 package audit -----------------------------------------------------------
    package_report = audit_package(ROOT)
    record(
        "package_audit_pass",
        package_report["verdict"] == "pass",
        "files=%d total_bytes=%d max_file=%d warnings=%s"
        % (
            package_report["file_count"],
            package_report["total_bytes"],
            package_report["max_file_bytes"],
            [w["code"] for w in package_report["warnings"]],
        ),
    )

    # 13 binary package must fail -------------------------------------------------
    with temp_dir("g01-selftest-badpkg-") as tmp:
        bad_pkg = Path(tmp) / "pkg"
        bad_pkg.mkdir()
        (bad_pkg / "picture.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)
        bad_package = audit_package(bad_pkg)
        record(
            "package_audit_rejects_binary",
            bad_package["verdict"] == "fail" and any(v["code"] == "BAD_EXTENSION" for v in bad_package["violations"]),
            "PNG in the package is rejected",
        )

    passed = sum(1 for r in results if r["ok"])
    total = len(results)
    lines = ["G01 figure-series selftest — 示例，非评分案例 (synthetic example only)"]
    lines += ["[%s] %s%s" % ("PASS" if r["ok"] else "FAIL", r["name"], (" — " + r["detail"]) if r["detail"] else "") for r in results]
    palette = style.get("palette") or {}
    lines.append(
        "metrics: palette_roles=%d fonts=%d render_recipes=%d assets=%d figures=%d prompts=%d qc_good=%s qc_bad=%s"
        % (
            len(palette),
            len((style.get("typography") or {}).get("family") or {}),
            len(style.get("render_recipes") or {}),
            len(plan.get("assets") or []),
            len(plan.get("figures") or []),
            len(manifest.get("figures") or []),
            "consistent" if "good_report" in locals() and good_report["verdict"] == "consistent" else "unknown",
            "needs_fix" if "bad_report" in locals() and bad_report["verdict"] == "needs_fix" else "unknown",
        )
    )
    lines.append(
        "package: files=%d total_bytes=%d max_file_bytes=%d violations=%d warnings=%d"
        % (
            package_report["file_count"],
            package_report["total_bytes"],
            package_report["max_file_bytes"],
            len(package_report["violations"]),
            len(package_report["warnings"]),
        )
    )
    lines.append("style_lock_sha256: %s" % canonical_style_hash(style))
    lines.append("SELFTEST: %d/%d %s" % (passed, total, "PASS" if passed == total else "FAIL"))
    report_text = "\n".join(lines) + "\n"
    print("\n" + "metrics:", lines[-4])
    print("SELFTEST:", "%d/%d %s" % (passed, total, "PASS" if passed == total else "FAIL"))
    if args.report:
        write_utf8(args.report, report_text)
        print("report:", args.report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
