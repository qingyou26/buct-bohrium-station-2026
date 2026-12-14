#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_example.py — 冒烟 + 回归测试：示例能跑通，坏输入必须失败，包合规。

    python3 scripts/run_example.py

退出码：0 = 全部断言通过；1 = 有断言失败。
不联网，不依赖第三方包；所有临时文件写到系统临时目录，不污染 Skill 包。
"""

import io
import json
import os
import shutil
import sys
import tempfile
import uuid
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import label_audit  # noqa: E402
import sci_symbols  # noqa: E402
import scaffold  # noqa: E402
import contract_check  # noqa: E402

EX = ROOT / "examples"
CASE = EX / "input" / "case.example.json"
GOOD_PLAN = EX / "work" / "label_plan.example.json"
BAD_PLAN = EX / "work" / "label_plan.bad.example.json"
GOOD_AFTER = EX / "work" / "after_labels.example.json"
BAD_AFTER = EX / "work" / "after_labels.bad.example.json"
BEFORE = EX / "work" / "before_labels.example.json"

ALLOWED_EXT = {".md", ".txt", ".json", ".py", ".yaml", ".yml", ".csv", ".tsv",
               ".tex", ".bib", ".csl", ".sh", ".cfg", ".ini"}

CHECKS = []


def check(name, cond, detail=""):
    ok = bool(cond)
    CHECKS.append((name, ok, detail))
    line = ("PASS " if ok else "FAIL ") + name
    if detail and not ok:
        line += "  -- " + str(detail)
    print(line)
    return ok


def capture(fn, argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = fn(argv)
    return code, out.getvalue(), err.getvalue()


def make_tmpdir():
    """挑一个可写的临时根目录。

    有些沙箱的系统 TEMP 只读或禁止建子目录；平台运行时 /app/work 一定可写。
    逐个候选探测（真实写一个探针文件），都失败才退回系统临时目录。
    """
    candidates = []
    env_work = os.environ.get("WORK_DIR") or os.environ.get("DSH_WORKSPACE")
    if env_work:
        candidates.append(env_work)
    candidates += ["/app/work", os.getcwd(), str(Path.home() / "Documents"),
                   str(ROOT.parent), str(ROOT), "/tmp"]
    seen = set()
    for base in candidates:
        if not base or base in seen:
            continue
        seen.add(base)
        bp = Path(base)
        if not bp.is_dir():
            continue
        try:
            # 不用 tempfile.mkdtemp：它建 0o700 目录，Windows 沙箱下子进程可能写不进去。
            d = bp / ("figlabel-selftest-" + uuid.uuid4().hex[:10])
            d.mkdir()
            probe = d / "write-probe.txt"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
            return d
        except Exception:  # noqa: BLE001 - try the next writable root
            continue
    return Path(tempfile.mkdtemp(prefix="figlabel-selftest-"))


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, obj):
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # pragma: no cover
            pass

    tmp = make_tmpdir()
    checks_before = len(CHECKS)
    try:
        # ------------------------------------------------------------------ #
        # 0. package hygiene
        # ------------------------------------------------------------------ #
        files = [p for p in ROOT.rglob("*") if p.is_file()]
        total = sum(p.stat().st_size for p in files)
        bad_ext = [str(p.relative_to(ROOT)) for p in files if p.suffix.lower() not in ALLOWED_EXT]
        bad_bom = []
        bad_utf8 = []
        for p in files:
            raw = p.read_bytes()
            if raw.startswith(b"\xef\xbb\xbf"):
                bad_bom.append(str(p.relative_to(ROOT)))
            try:
                raw.decode("utf-8")
            except UnicodeDecodeError:
                bad_utf8.append(str(p.relative_to(ROOT)))
        check("package: file count <= 50", len(files) <= 50, len(files))
        check("package: every file <= 500KB",
              all(p.stat().st_size <= 500 * 1024 for p in files))
        check("package: total <= 2MB", total <= 2 * 1024 * 1024, total)
        check("package: allowed extensions only", not bad_ext, bad_ext)
        check("package: UTF-8 without BOM", not bad_bom, bad_bom)
        check("package: decodes as UTF-8", not bad_utf8, bad_utf8)
        check("package: no __pycache__", not any(d.name == "__pycache__" for d in ROOT.rglob("*")))
        check("package: no .pyc", not any(p.suffix == ".pyc" for p in files))
        check("package: no symlinks", not any(p.is_symlink() for p in ROOT.rglob("*")))
        check("package: GITHUB_URL.txt pending marker",
              (ROOT / "GITHUB_URL.txt").exists()
              and (ROOT / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()[0].strip() == "PENDING")

        # ------------------------------------------------------------------ #
        # 1. scaffold
        # ------------------------------------------------------------------ #
        sk_out = tmp / "sk" / "result.json"
        code, out, _ = capture(scaffold.main, ["--case", str(CASE), "--out", str(sk_out)])
        check("scaffold: exits 0 and writes file", code == 0 and sk_out.exists())
        if sk_out.exists():
            sk = read_json(sk_out)
            check("scaffold: status partial and case_id copied",
                  sk.get("status") == "partial" and sk.get("case_id") == "example-figure-001")
            check("scaffold: contract fields present",
                  all(k in sk for k in ("figures", "label_verification", "label_table_path")))
            check("scaffold: base fields present",
                  all(k in sk for k in ("sources", "evidence", "uncertainty", "change_log", "qc")))
        sk2 = tmp / "sk2" / "result.json"
        code, out, _ = capture(scaffold.main, ["--case", str(tmp / "no-such-case.json"),
                                               "--out", str(sk2)])
        check("scaffold: missing case -> unreadable skeleton, exit 0",
              code == 0 and sk2.exists() and read_json(sk2).get("status") == "unreadable")

        # ------------------------------------------------------------------ #
        # 2. scientific symbols / units
        # ------------------------------------------------------------------ #
        rules = sci_symbols.load_rules()
        sample = "Concentration (uM), 25oC, m2/g, 10^4, CO2, 5mg/L, F g-1, 2x10-3, +/-"
        ids = {h["rule_id"] for h in sci_symbols.scan_text(sample, rules)}
        expected_ids = {"SYM-MICRO-ASCII", "SYM-DEG-OC", "SYM-SUP-UNITS", "SYM-SUP-CARET",
                        "SYM-SUB-CHEM", "SYM-SPACING", "SYM-PLUSMINUS", "SYM-SCI-EXP"}
        check("symbols: scan catches micro/degree/superscript/chem/plus-minus",
              expected_ids <= ids, sorted(expected_ids - ids))
        clean = "BET 比表面积 (m²/g); 25 °C，1 atm; 0.1 g/L catalyst; R² = 0.98; 5 μM"
        check("symbols: clean labels produce no hits",
              sci_symbols.scan_text(clean, rules) == [],
              sci_symbols.scan_text(clean, rules))
        norm, applied = sci_symbols.apply_rules("25oC", rules, {"error", "warn"})
        check("symbols: normalize 25oC -> 25 °C", norm == "25 °C", norm)
        norm, _ = sci_symbols.apply_rules("m2/g", rules, {"error"})
        check("symbols: normalize m2/g -> m²/g", norm == "m²/g", norm)
        norm, _ = sci_symbols.apply_rules("F g-1", rules, {"error"})
        check("symbols: normalize F g-1 -> F g⁻¹", norm == "F g⁻¹", norm)
        norm, _ = sci_symbols.apply_rules("10^4 cells/mL", rules, {"error"})
        check("symbols: normalize 10^4 -> 10⁴", norm == "10⁴ cells/mL", norm)
        norm, _ = sci_symbols.apply_rules("CO2 and H2O", rules, {"error"})
        check("symbols: normalize CO2/H2O subscripts", norm == "CO₂ and H₂O", norm)
        norm, _ = sci_symbols.apply_rules("5mg/L, 2x10-3", rules, {"error", "warn"})
        check("symbols: normalize 5mg/L and 2x10-3", norm == "5 mg/L, 2 × 10⁻³", norm)
        code, out, err = capture(sci_symbols.main, ["--text", "m2/g"])
        check("symbols: CLI error hit exits 1", code == 1, (code, err))
        code, out, err = capture(sci_symbols.main, ["--text", "5 μM"])
        check("symbols: CLI clean exits 0", code == 0, (code, err))
        code, out, err = capture(sci_symbols.main, ["--file", str(tmp / "nope.txt")])
        check("symbols: CLI missing file exits 2", code == 2, (code, err))

        # ------------------------------------------------------------------ #
        # 3. good example audits to pass (and is deterministic)
        # ------------------------------------------------------------------ #
        rep_good = tmp / "good" / "audit.json"
        tab_good = tmp / "good" / "table.md"
        args_good = ["--plan", str(GOOD_PLAN), "--observed", str(GOOD_AFTER),
                     "--before", str(BEFORE), "--case", str(CASE),
                     "--report-out", str(rep_good), "--table-out", str(tab_good)]
        code, out, err = capture(label_audit.main, args_good)
        check("audit good: exits 0", code == 0, (code, err))
        check("audit good: report + table written", rep_good.exists() and tab_good.exists())
        if rep_good.exists():
            rep = read_json(rep_good)
            sm = rep["summary"]
            check("audit good: status pass, 0 blocking, 0 warnings",
                  rep["status"] == "pass" and sm["blocking"] == 0 and sm["warnings"] == 0,
                  sm)
            check("audit good: 5 labels checked and passed",
                  sm["labels_total"] == 5 and sm["labels_checked"] == 5 and sm["labels_passed"] == 5)
            check("audit good: case cross-check compared 5 labels, 0 mismatches",
                  rep["case_crosscheck"]["compared_labels"] == 5
                  and rep["case_crosscheck"]["mismatches"] == 0)
            check("audit good: all invariants verified",
                  len(rep["invariants"]) == 3 and all(i["ok"] for i in rep["invariants"]))
            check("audit good: layout used 5 bboxes and 4 protected boxes",
                  rep["layout"]["labels_with_bbox"] == 5
                  and rep["layout"]["protected_boxes"] == 4)
            check("audit good: table carries the example disclaimer",
                  "示例，非评分案例" in tab_good.read_text(encoding="utf-8")
                  and "| L01 |" in tab_good.read_text(encoding="utf-8"))
            first_report = rep_good.read_bytes()
            first_table = tab_good.read_bytes()
            code2, _, _ = capture(label_audit.main, args_good)
            check("audit good: rerun is byte-identical (deterministic)",
                  code2 == 0 and rep_good.read_bytes() == first_report
                  and tab_good.read_bytes() == first_table)
            good_report_obj = rep

        # ------------------------------------------------------------------ #
        # 4. bad example must fail on each dimension
        # ------------------------------------------------------------------ #
        rep_bad = tmp / "bad" / "audit.json"
        tab_bad = tmp / "bad" / "table.md"
        code, out, err = capture(label_audit.main, [
            "--plan", str(BAD_PLAN), "--observed", str(BAD_AFTER),
            "--before", str(BEFORE), "--case", str(CASE),
            "--report-out", str(rep_bad), "--table-out", str(tab_bad)])
        check("audit bad: exits 1", code == 1, (code, err))
        if rep_bad.exists():
            rb = read_json(rep_bad)
            codes = {i["code"] for i in rb["issues"]}
            must_have = {
                "E_LINE_TOO_WIDE", "E_MISSING_TEXT", "E_NO_PROVIDED", "E_BILINGUAL_INCOMPLETE",
                "E_PROVIDED_MISSING_FROM_CASE", "E_PROVIDED_DEVIATES_FROM_CASE",
                "E_SYMBOL_UNIT", "E_TEXT_DEVIATES", "E_FONT_MISMATCH", "E_OVERLAP",
                "E_TOKEN_LOST", "E_BILINGUAL_TOKEN_MISMATCH", "E_FONT_TOO_SMALL",
                "E_FONT_INCONSISTENT", "E_NO_OBSERVATION", "E_OBSERVED_MISMATCH",
                "E_RESIDUE", "E_NON_TARGET_CHANGED", "E_INVARIANT_CHANGED",
                "E_INVARIANT_UNVERIFIED", "E_OBSERVED_SOURCE_MISSING",
            }
            check("audit bad: catches all planted failure classes",
                  must_have <= codes, sorted(must_have - codes))
            check("audit bad: status fail and 4/5 observed",
                  rb["status"] == "fail" and rb["summary"]["labels_checked"] == 4
                  and rb["summary"]["observation_complete"] is False)
            check("audit bad: symbol + misspelling hit counts",
                  rb["summary"]["symbol_rule_hits"] == 1
                  and rb["summary"]["misspelling_hits"] == 1,
                  rb["summary"])
            row_codes = {r["label_id"]: {i["code"] for i in r["issues"]}
                         for r in rb["rows"]}
            check("audit bad: L01 line width, L02 bilingual gap, L03 overlap, L04 symbol",
                  "E_LINE_TOO_WIDE" in row_codes["L01"]
                  and "E_BILINGUAL_INCOMPLETE" in row_codes["L02"]
                  and "E_OVERLAP" in row_codes["L03"]
                  and "E_SYMBOL_UNIT" in row_codes["L04"])
            check("audit bad: non-target T03 change is flagged",
                  any(i["code"] == "E_NON_TARGET_CHANGED"
                      and (i.get("detail") or {}).get("label_id") == "T03"
                      for i in rb["issues"]))
            check("audit bad: markdown table lists blocking issues",
                  "阻塞项" in tab_bad.read_text(encoding="utf-8"))

        # ------------------------------------------------------------------ #
        # 5. strict mode: warnings become failures
        # ------------------------------------------------------------------ #
        plan_no_inv = read_json(GOOD_PLAN)
        plan_no_inv.pop("invariants", None)
        p_ni = tmp / "noinv" / "plan.json"
        p_ni.parent.mkdir(parents=True, exist_ok=True)
        write_json(p_ni, plan_no_inv)
        base_args = ["--plan", str(p_ni), "--observed", str(GOOD_AFTER),
                     "--before", str(BEFORE), "--case", str(CASE)]
        code, _, _ = capture(label_audit.main, base_args + [
            "--report-out", str(tmp / "noinv" / "a.json"),
            "--table-out", str(tmp / "noinv" / "a.md")])
        check("audit: missing invariants is only a warning (exit 0)", code == 0, code)
        code, _, _ = capture(label_audit.main, base_args + [
            "--strict", "--report-out", str(tmp / "noinv" / "b.json"),
            "--table-out", str(tmp / "noinv" / "b.md")])
        strict_rep = read_json(tmp / "noinv" / "b.json")
        check("audit --strict: warning makes it fail (exit 1)",
              code == 1 and strict_rep["status"] == "fail" and strict_rep.get("strict") is True)

        # ------------------------------------------------------------------ #
        # 6. normalize_units policy + bilingual token mismatch
        # ------------------------------------------------------------------ #
        nplan = {
            "case_id": "normalize-check",
            "language": "en",
            "symbol_policy": "normalize_units",
            "symbol_rules_apply": ["error"],
            "labels": [{
                "label_id": "N1", "locator": "x", "role": "annotation",
                "before": "Area (m-2)", "provided": {"en": "Area (m-2)"},
                "text": {"en": "Area (m⁻²)"},
                "layout": {"bbox": [100, 100, 200, 30], "font_size": 10,
                           "font_required": "Arial", "font_used": "Arial"},
            }],
            "invariants": [{"id": "I1", "property": "colors", "before": [], "after": [],
                            "verified_by": "示例：颜色列表未变"}],
        }
        p_norm = tmp / "norm" / "plan.json"
        p_norm.parent.mkdir(parents=True, exist_ok=True)
        write_json(p_norm, nplan)
        write_json(tmp / "norm" / "after.json", {
            "source": "示例", "labels": [{"id": "N1", "text": "Area (m⁻²)"}]})
        write_json(tmp / "norm" / "before.json", {
            "source": "示例", "labels": [{"id": "N1", "text": "Area (m-2)"}]})
        code, out, err = capture(label_audit.main, [
            "--plan", str(p_norm), "--observed", str(tmp / "norm" / "after.json"),
            "--before", str(tmp / "norm" / "before.json"),
            "--report-out", str(tmp / "norm" / "rep.json"),
            "--table-out", str(tmp / "norm" / "tab.md")])
        nrep = read_json(tmp / "norm" / "rep.json")
        check("audit normalize_units: applies error rule and passes",
              code == 0 and nrep["status"] == "pass"
              and nrep["summary"]["blocking"] == 0
              and any(a["rule_id"] == "SYM-SUP-UNITS" for a in nrep["symbol_rules_applied"]),
              (code, nrep["summary"], nrep["symbol_rules_applied"]))

        bplan = json.loads(json.dumps(nplan))
        bplan["language"] = "bilingual"
        bplan["symbol_policy"] = "copy_exact"
        bplan["labels"][0].update({
            "before": "Area (m2)",
            "provided": {"zh": "面积 (m²)", "en": "Area (m²)"},
            "text": {"zh": "面积 (m²)", "en": "Area (m³)",
                     "bilingual": "面积 (m²)\nArea (m³)"},
        })
        p_bil = tmp / "bil" / "plan.json"
        p_bil.parent.mkdir(parents=True, exist_ok=True)
        write_json(p_bil, bplan)
        write_json(tmp / "bil" / "after.json", {
            "source": "示例",
            "labels": [{"id": "N1", "text": "面积 (m²)\nArea (m³)"}]})
        write_json(tmp / "bil" / "before.json", {
            "source": "示例", "labels": [{"id": "N1", "text": "Area (m2)"}]})
        code, out, err = capture(label_audit.main, [
            "--plan", str(p_bil), "--observed", str(tmp / "bil" / "after.json"),
            "--before", str(tmp / "bil" / "before.json"),
            "--report-out", str(tmp / "bil" / "rep.json"),
            "--table-out", str(tmp / "bil" / "tab.md")])
        brep = read_json(tmp / "bil" / "rep.json")
        bcodes = {i["code"] for i in brep["issues"]}
        check("audit bilingual: zh m² vs en m³ unit mismatch is caught",
              code == 1 and "E_BILINGUAL_UNIT_MISMATCH" in bcodes
              and "E_TEXT_DEVIATES" in bcodes, sorted(bcodes))

        # ------------------------------------------------------------------ #
        # 7. failure paths: usage / unreadable inputs must exit 2
        # ------------------------------------------------------------------ #
        empty_args = ["--plan", str(GOOD_PLAN), "--observed", str(GOOD_AFTER),
                      "--before", str(BEFORE)]
        code, _, err = capture(label_audit.main, ["--plan", str(tmp / "nope.json")] + empty_args[2:])
        check("audit: missing plan exits 2", code == 2, (code, err))
        badjson = tmp / "bad.json"
        badjson.write_text("{not json", encoding="utf-8")
        code, _, err = capture(label_audit.main, ["--plan", str(badjson)] + empty_args[2:])
        check("audit: malformed plan JSON exits 2", code == 2, (code, err))
        code, _, err = capture(label_audit.main, [
            "--plan", str(GOOD_PLAN), "--observed", str(tmp / "missing-after.json"),
            "--before", str(BEFORE)])
        check("audit: missing observed ledger exits 2", code == 2, (code, err))
        code, _, err = capture(label_audit.main, [
            "--plan", str(GOOD_PLAN), "--observed", str(GOOD_AFTER),
            "--before", str(tmp / "missing-before.json")])
        check("audit: explicit missing before ledger exits 2", code == 2, (code, err))

        # ------------------------------------------------------------------ #
        # 8. contract_check: complete / missing / honest gap
        # ------------------------------------------------------------------ #
        ccase = tmp / "contract" / "case.json"
        ccase.parent.mkdir(parents=True, exist_ok=True)
        write_json(ccase, {"case_id": "contract-demo", "language": "en",
                           "output_contract": ["figures", "label_verification"]})
        good_result = {
            "case_id": "contract-demo", "status": "ok", "language": "en",
            "figures": [{"path": "figure_en.png", "language": "en"}],
            "label_verification": {"table_path": "label_table.md",
                                   "rows": [{"label_id": "L01"}], "summary": {}},
            "label_table_path": "label_table.md",
            "sources": [{"type": "case", "path": "/input/case.json"}],
            "evidence": [{"kind": "label_audit", "status": "pass"}],
            "uncertainty": [], "change_log": [{"action": "edit", "detail": "edited"}],
        }
        cr = tmp / "contract" / "result.json"
        write_json(cr, good_result)
        code, out, err = capture(contract_check.main, ["--case", str(ccase), "--out", str(cr)])
        check("contract_check: complete result -> VERDICT complete",
              code == 0 and "VERDICT: complete" in out, out[-400:])
        partial_result = dict(good_result)
        partial_result.pop("figures")
        write_json(cr, partial_result)
        code, out, err = capture(contract_check.main, ["--case", str(ccase), "--out", str(cr)])
        check("contract_check: missing contract field -> incomplete",
              "VERDICT: incomplete" in out and "figures" in out.split("contract fields empty")[0],
              out[-500:])
        gap_result = dict(good_result)
        gap_result["figures"] = None
        gap_result["uncertainty"] = [{"reason": "figures could not be produced: image tool failed"}]
        gap_result["change_log"].append({"action": "render", "detail": "figures not produced"})
        write_json(cr, gap_result)
        code, out, err = capture(contract_check.main, ["--case", str(ccase), "--out", str(cr)])
        check("contract_check: null + reason is an honest gap -> complete",
              "VERDICT: complete" in out and "figures" in out, out[-500:])

        # ------------------------------------------------------------------ #
        # 9. example result.json passes its own contract
        # ------------------------------------------------------------------ #
        ex_result = EX / "output" / "result.example.json"
        if ex_result.exists():
            code, out, err = capture(contract_check.main, ["--case", str(CASE),
                                                          "--out", str(ex_result)])
            check("example result.json satisfies example output_contract",
                  "VERDICT: complete" in out, out[-500:])
        else:
            check("example result.json exists", False)

        # ------------------------------------------------------------------ #
        # summary
        # ------------------------------------------------------------------ #
        ran = len(CHECKS) - checks_before
        failed = [c for c in CHECKS if not c[1]]
        print("")
        print("{} checks, {} failed".format(ran, len(failed)))
        if failed:
            for name, _, detail in failed:
                print("  FAILED:", name, "--", detail)
        return 0 if not failed else 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
