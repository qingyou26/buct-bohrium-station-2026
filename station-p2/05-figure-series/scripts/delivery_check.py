#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""delivery_check.py — audit the Skill package and the runtime delivery.

    python3 scripts/delivery_check.py                         # audit the Skill package
    python3 scripts/delivery_check.py --package path/to/skill
    python3 scripts/delivery_check.py --output /app/output \
        --case /input/case.json --style work/style-lock.json \
        --plan work/figure-plan.json --asset-map work/asset-map.csv

Package mode checks the hard submission rules: allowed UTF-8 text extensions,
no BOM/binary/pycache/symlinks, <=50 files, <=500 KB each, <=2 MB total,
required root files, valid YAML frontmatter, SUBMISSION.md sections and
GITHUB_URL.txt shape. Output mode checks result.json, the case output_contract,
style config validity, asset map presence, and that declared figure files exist.

Read VERDICT; exits 0 after a completed audit. No network, stdlib only.
"""

import argparse
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from _common import load_json  # noqa: E402
from contract_check import FALLBACK_FIELDS, MAY_BE_EMPTY, contract_fields, is_empty  # noqa: E402
from style_lock import validate_style  # noqa: E402

ALLOWED_EXT = {
    ".md",
    ".txt",
    ".json",
    ".py",
    ".yaml",
    ".yml",
    ".csv",
    ".tsv",
    ".tex",
    ".bib",
    ".csl",
    ".sh",
    ".cfg",
    ".ini",
}
ALLOWED_NO_EXT = {"LICENSE"}
MAX_FILES = 50
MAX_FILE_BYTES = 500 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024
BANNED_DIRS = {"__pycache__", ".git", ".tmp"}
REQUIRED_ROOT = ["SKILL.md", "README.md", "SUBMISSION.md", "GITHUB_URL.txt", "scripts/scaffold.py", "scripts/contract_check.py"]
SKILL_KEYWORDS = [
    "为什么需要",
    "适用",
    "运行契约",
    "异常",
    "示例，非评分案例",
    "限制",
    "scaffold.py",
    "contract_check.py",
]
FIGURE_OUTPUT_KEYS = ("svg", "png", "pdf", "path", "file", "output", "outputs")


def add(items, code, severity, detail):
    items.append({"code": code, "severity": severity, "detail": detail})


def read_text(path):
    return Path(path).read_text(encoding="utf-8-sig")


def frontmatter_and_name(text):
    match = re.match(r"^---\s*\n(.*?)\n---\s*(?:\n|$)", text, flags=re.S)
    if not match:
        return None, None, None
    fm = match.group(1)
    name_match = re.search(r"(?m)^name:\s*(.+?)\s*$", fm)
    desc_match = re.search(r"(?m)^description:\s*(.+?)\s*$", fm)
    name = name_match.group(1).strip().strip("'\"") if name_match else None
    desc = desc_match.group(1).strip().strip("'\"") if desc_match else None
    return fm, name, desc


def audit_package(root):
    root = Path(root)
    report = {
        "report": "delivery_check",
        "mode": "package",
        "file_count": 0,
        "total_bytes": 0,
        "max_file_bytes": 0,
        "violations": [],
        "warnings": [],
        "verdict": "pass",
    }
    if not root.exists():
        add(report["violations"], "PACKAGE_MISSING", "fail", "package directory does not exist")
        report["verdict"] = "fail"
        return report

    files = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        for dirname in list(dirnames):
            full_dir = Path(dirpath) / dirname
            if dirname in BANNED_DIRS:
                add(report["violations"], "BANNED_DIR", "fail", "banned directory present: %s" % full_dir.relative_to(root))
            if full_dir.is_symlink():
                add(report["violations"], "SYMLINK", "fail", "symlink directory present: %s" % full_dir.relative_to(root))
        for filename in filenames:
            files.append(Path(dirpath) / filename)

    report["file_count"] = len(files)
    if len(files) > MAX_FILES:
        add(report["violations"], "TOO_MANY_FILES", "fail", "%d files > limit %d" % (len(files), MAX_FILES))
    extensions = {}
    for path in sorted(files, key=lambda p: str(p).lower()):
        rel = str(path.relative_to(root)).replace("\\", "/")
        try:
            size = path.stat().st_size
        except OSError:
            add(report["violations"], "UNREADABLE", "fail", "cannot stat %s" % rel)
            continue
        report["total_bytes"] += size
        report["max_file_bytes"] = max(report["max_file_bytes"], size)
        if size > MAX_FILE_BYTES:
            add(report["violations"], "FILE_TOO_LARGE", "fail", "%s is %d bytes > %d" % (rel, size, MAX_FILE_BYTES))
        if path.is_symlink():
            add(report["violations"], "SYMLINK", "fail", "symlink file present: %s" % rel)
        suffix = path.suffix.lower()
        if suffix in ALLOWED_EXT or (not suffix and path.name in ALLOWED_NO_EXT):
            extensions[suffix or path.name] = extensions.get(suffix or path.name, 0) + 1
        else:
            add(report["violations"], "BAD_EXTENSION", "fail", "%s has a disallowed extension" % rel)
        if suffix == ".pyc" or "__pycache__" in path.parts:
            add(report["violations"], "PYCACHE", "fail", "bytecode file present: %s" % rel)
        try:
            raw = path.read_bytes()
        except OSError:
            add(report["violations"], "UNREADABLE", "fail", "cannot read %s" % rel)
            continue
        if raw.startswith(b"\xef\xbb\xbf"):
            add(report["violations"], "BOM", "fail", "%s starts with a UTF-8 BOM" % rel)
        if b"\x00" in raw:
            add(report["violations"], "BINARY", "fail", "%s contains NUL bytes (binary)" % rel)
        try:
            raw.decode("utf-8")
        except UnicodeDecodeError:
            add(report["violations"], "NOT_UTF8", "fail", "%s is not valid UTF-8" % rel)
    report["extensions"] = extensions
    if report["total_bytes"] > MAX_TOTAL_BYTES:
        add(report["violations"], "TOTAL_TOO_LARGE", "fail", "%d bytes > limit %d" % (report["total_bytes"], MAX_TOTAL_BYTES))

    for required in REQUIRED_ROOT:
        if not (root / required).is_file():
            add(report["violations"], "REQUIRED_MISSING", "fail", "missing required root file: %s" % required)

    skill = root / "SKILL.md"
    if skill.is_file():
        text = read_text(skill)
        _, name, desc = frontmatter_and_name(text)
        if name is None:
            add(report["violations"], "SKILL_NAME", "fail", "SKILL.md frontmatter has no name")
        elif not re.match(r"^[a-z0-9][a-z0-9-]*$", name):
            add(report["violations"], "SKILL_NAME", "fail", "SKILL.md name is not kebab-case: %r" % name)
        if desc is None:
            add(report["violations"], "SKILL_DESCRIPTION", "fail", "SKILL.md frontmatter has no description")
        for keyword in SKILL_KEYWORDS:
            if keyword not in text:
                add(report["warnings"], "SKILL_SECTION_MISSING", "warn", "SKILL.md does not mention %r" % keyword)

    github = root / "GITHUB_URL.txt"
    if github.is_file():
        lines = read_text(github).splitlines()
        first = lines[0].strip() if lines else ""
        if not first:
            add(report["violations"], "GITHUB_URL", "fail", "GITHUB_URL.txt first line is empty")
        elif first.upper() == "PENDING":
            add(report["warnings"], "GITHUB_PENDING", "warn", "GITHUB_URL.txt still says PENDING (fill before submission)")
        elif not re.match(r"^https?://", first):
            add(report["violations"], "GITHUB_URL", "fail", "GITHUB_URL.txt first line is not a URL")

    submission = root / "SUBMISSION.md"
    if submission.is_file():
        text = read_text(submission)
        for section in ("好任务", "好作品", "好效果"):
            if section not in text:
                add(report["violations"], "SUBMISSION_SECTION", "fail", "SUBMISSION.md lacks section %r" % section)

    report["verdict"] = "fail" if any(v["severity"] == "fail" for v in report["violations"]) else "pass"
    return report


def paths_in_figure(fig):
    out = []
    if not isinstance(fig, dict):
        return out
    for key in ("svg", "png", "pdf", "path", "file"):
        value = fig.get(key)
        if isinstance(value, str) and value:
            out.append((key, value))
    output = fig.get("output")
    if isinstance(output, str) and output:
        out.append(("output", output))
    if isinstance(output, dict):
        for key, value in output.items():
            if isinstance(value, str) and value:
                out.append((key, value))
    return out


def audit_output(output_dir, result_path, case_path, style_path, plan_path, asset_map_path):
    output_dir = Path(output_dir)
    report = {
        "report": "delivery_check",
        "mode": "output",
        "checks": [],
        "violations": [],
        "warnings": [],
        "verdict": "pass",
    }
    checks = report["checks"]

    def check(code, ok, severity, detail):
        entry = {"code": code, "ok": bool(ok), "severity": severity, "detail": detail}
        checks.append(entry)
        if not ok:
            add(report["violations"] if severity == "fail" else report["warnings"], code, severity, detail)

    if not output_dir.is_dir():
        check("OUTPUT_DIR", False, "fail", "output directory does not exist")
        report["verdict"] = "fail"
        return report

    result_file = Path(result_path) if result_path else output_dir / "result.json"
    result = load_json(result_file)
    check("RESULT_PRESENT", result is not None, "fail", "result.json exists and parses as JSON")
    if not isinstance(result, dict):
        report["verdict"] = "fail"
        return report
    check("CASE_ID", not is_empty(result.get("case_id")), "fail", "result.case_id is present")
    status = result.get("status")
    check("STATUS", status in ("ok", "partial", "unreadable", "refused"), "fail", "status is one of the four allowed values")
    if status == "ok" and isinstance(result.get("qc"), dict) and result["qc"].get("verdict") == "needs_fix":
        check("STATUS_HONEST", False, "warn", "result.status is ok while qc.verdict is needs_fix")

    case = load_json(case_path) if case_path else load_json(output_dir.parent / "input" / "case.json")
    if isinstance(case, dict):
        fields = contract_fields(case) or FALLBACK_FIELDS
        missing = [f for f in fields if f not in result]
        empty = [f for f in fields if f in result and is_empty(result[f]) and f not in MAY_BE_EMPTY]
        check("CONTRACT_FIELDS", not missing and not empty, "fail", "contract fields missing=%s empty=%s" % (missing, empty))
    else:
        check("CASE_FILE", False, "warn", "case.json not found; case-specific output_contract fields were not checked")

    figures = result.get("figures")
    check("FIGURES_LIST", isinstance(figures, list) and len(figures) > 0, "fail", "result.figures is a non-empty list")

    # style config ------------------------------------------------------------
    style = None
    style_ref = style_path or result.get("style_config")
    if isinstance(result.get("style_config"), dict) and style is None:
        style = result.get("style_config")
        check("STYLE_REF", True, "fail", "result.style_config is embedded")
    elif isinstance(style_ref, str) and style_ref:
        candidate = Path(style_ref)
        if not candidate.is_absolute():
            if (output_dir / candidate).exists():
                candidate = output_dir / candidate
            elif (Path.cwd() / candidate).exists():
                candidate = Path.cwd() / candidate
        if candidate.is_file():
            style = load_json(candidate)
        check("STYLE_FILE", style is not None, "fail", "style config exists and parses: %s" % Path(str(style_ref)).name)
    else:
        check("STYLE_FILE", False, "fail", "no style config referenced (style_config is empty)")
    if isinstance(style, dict):
        style_errors, _ = validate_style(style)
        check("STYLE_VALID", not style_errors, "fail", "style config validates; errors=%s" % style_errors)

    # asset map ---------------------------------------------------------------
    asset_ref = asset_map_path or result.get("asset_mapping")
    if isinstance(asset_ref, (list, dict)):
        map_ok = len(asset_ref) > 0
    elif isinstance(asset_ref, str) and asset_ref:
        candidate = Path(asset_ref)
        if not candidate.is_absolute() and (output_dir / candidate).exists():
            candidate = output_dir / candidate
        map_ok = candidate.is_file() and candidate.stat().st_size > 0
    else:
        map_ok = False
    check("ASSET_MAPPING", map_ok, "fail", "reusable asset mapping is present and non-empty")

    # plan / figure files -----------------------------------------------------
    plan = load_json(plan_path) if plan_path else None
    if plan_path and plan is None:
        check("PLAN_FILE", False, "fail", "plan file could not be parsed")
    if isinstance(plan, dict):
        plan_figures = plan.get("figures") if isinstance(plan.get("figures"), list) else []
        all_ok = True
        missing_files = []
        for fig in plan_figures:
            if not isinstance(fig, dict):
                continue
            declared = paths_in_figure(fig)
            if not declared:
                missing_files.append("%s has no declared output" % fig.get("figure_id"))
                all_ok = False
                continue
            for key, value in declared:
                candidate = Path(value)
                if not candidate.is_absolute() and (output_dir / candidate).exists():
                    candidate = output_dir / candidate
                if not candidate.is_file() or candidate.stat().st_size == 0:
                    all_ok = False
                    missing_files.append("%s.%s=%s" % (fig.get("figure_id"), key, value))
        check("FIGURE_FILES", all_ok, "fail", "all plan-declared figure files exist%s" % (("; missing: " + ", ".join(missing_files)) if missing_files else ""))

    # result figure paths (works without a plan) ------------------------------
    if isinstance(figures, list):
        result_paths = []
        without_paths = []
        for fig in figures:
            found = paths_in_figure(fig)
            if not found:
                without_paths.append(str(fig.get("figure_id") if isinstance(fig, dict) else fig))
            result_paths.extend((fig.get("figure_id") if isinstance(fig, dict) else "?", key, value) for key, value in found)
        if not result_paths:
            check("FIGURE_PATHS", False, "warn", "result.figures entries carry no file paths; set figures[].svg/.png or run with --plan")
        else:
            absent = []
            for figure_id, key, value in result_paths:
                candidate = Path(value)
                if not candidate.is_absolute() and (output_dir / candidate).exists():
                    candidate = output_dir / candidate
                if not candidate.is_file() or candidate.stat().st_size == 0:
                    absent.append("%s.%s=%s" % (figure_id, key, value))
            check("RESULT_FIGURE_FILES", not absent, "fail", "files referenced by result.figures exist%s" % (("; missing: " + ", ".join(absent)) if absent else ""))
        if without_paths:
            check("RESULT_FIGURE_PATHS", False, "warn", "figure entries without paths: %s" % ", ".join(without_paths))

    report["verdict"] = "fail" if any(v["severity"] == "fail" for v in report["violations"]) else "pass"
    return report


def print_report(report):
    print("mode:", report.get("mode"))
    if report.get("mode") == "package":
        print("files: %d | total bytes: %d | max file: %d" % (
            report.get("file_count", 0), report.get("total_bytes", 0), report.get("max_file_bytes", 0)
        ))
    for check in report.get("checks", []):
        print("  [%s] %s: %s" % ("PASS" if check["ok"] else check["severity"].upper(), check["code"], check["detail"]))
    for entry in report.get("violations", []):
        print("  VIOLATION [%s]: %s" % (entry["code"], entry["detail"]))
    for entry in report.get("warnings", []):
        print("  WARN [%s]: %s" % (entry["code"], entry["detail"]))
    print("VERDICT:", report.get("verdict"))


def main(argv=None):
    parser = argparse.ArgumentParser(description="audit the Skill package and/or the runtime delivery")
    parser.add_argument("--package", default=None)
    parser.add_argument("--output", default=None)
    parser.add_argument("--result", default=None)
    parser.add_argument("--case", default=None)
    parser.add_argument("--style", default=None)
    parser.add_argument("--plan", default=None)
    parser.add_argument("--asset-map", default=None)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--out", default=None, help="write the JSON report (package mode or output mode)")
    args = parser.parse_args(argv)

    mode_requested = any([args.output, args.result])
    reports = []
    if args.package or not mode_requested:
        report = audit_package(args.package or HERE.parent)
        print_report(report)
        reports.append(report)
    if mode_requested:
        report = audit_output(
            args.output or "/app/output",
            args.result,
            args.case,
            args.style,
            args.plan,
            args.asset_map,
        )
        print_report(report)
        reports.append(report)
    print("VERDICT:", "pass" if all(r["verdict"] == "pass" for r in reports) else "fail")
    if args.out:
        from _common import dump_json

        dump_json(args.out, reports[0] if len(reports) == 1 else reports)
    return 0


if __name__ == "__main__":
    sys.exit(main())
