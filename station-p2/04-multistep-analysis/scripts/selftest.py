#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""selftest.py — one command that proves the pipeline works and that bad input fails.

    python3 scripts/selftest.py

It runs the real scripts as subprocesses on the bundled examples plus synthetic
temporary cases (never part of the deliverable): auto plan, explicit plan,
missing columns/materials, encoding fallback, SQLite query success+failure,
3-group ANOVA, unknown contract field, resume determinism, contract_check.
No network, standard library only. Exit 0 = all assertions pass.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
EXAMPLES = ROOT / "examples" / "input"
PY = sys.executable
ENV = dict(os.environ)
ENV["PYTHONDONTWRITEBYTECODE"] = "1"
ENV["PYTHONIOENCODING"] = "utf-8"
ENV["PYTHONUTF8"] = "1"

RESULTS = []


def run_script(name, args, timeout=120):
    cmd = [PY, str(SCRIPTS / name)] + [str(a) for a in args]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=ENV, cwd=str(ROOT), timeout=timeout)
    return proc.returncode, proc.stdout, proc.stderr


def analyze(case, work, out, plan=None):
    args = ["--case", case, "--work", work, "--out", out]
    if plan:
        args += ["--plan", plan]
    return run_script("analyze.py", args)


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def check(name, fn):
    try:
        detail = fn()
        RESULTS.append((name, True, detail or ""))
        print(f"[PASS] {name}: {detail or ''}")
    except Exception as exc:
        RESULTS.append((name, False, f"{type(exc).__name__}: {exc}"))
        print(f"[FAIL] {name}: {type(exc).__name__}: {exc}")


def assert_true(cond, msg):
    if not cond:
        raise AssertionError(msg)


def write_case(path, case):
    Path(path).write_text(json.dumps(case, ensure_ascii=False, indent=2) + "\n",
                          encoding="utf-8")


def make_temp_root():
    """Pick a writable temp base (the Windows sandbox may block the default one).

    Deliberately does NOT use tempfile.mkdtemp: under the DSH Windows sandbox,
    directories created with its 0700 mode reject later writes. A plain mkdir
    under a candidate base works, so we probe candidates with that.
    """
    import uuid
    candidates = []
    override = os.environ.get("SELFTEST_TMP")
    if override:
        candidates.append(Path(override))
    candidates += [None, Path.cwd(), ROOT.parent, ROOT]
    last = None
    for base in candidates:
        d = None
        try:
            parent = Path(base) if base else Path(tempfile.gettempdir())
            d = parent / ("p2-04-selftest-" + uuid.uuid4().hex[:10])
            d.mkdir(parents=True, exist_ok=False)
            probe = d / "probe"
            probe.mkdir()
            (probe / "x").write_text("x", encoding="utf-8")
            return d
        except Exception as exc:
            last = exc
            if d is not None:
                shutil.rmtree(d, ignore_errors=True)
    raise RuntimeError(f"no writable temp directory found: {last}")


def main():
    tmp = make_temp_root()
    demo_case = EXAMPLES / "demo-case.json"
    demo_plan = EXAMPLES / "plan.example.json"
    try:
        # ---------------------------------------------------------- discover
        def t_discover():
            code, out, err = run_script("discover.py", ["--case", demo_case])
            assert_true(code == 0, f"exit {code}: {err[-300:]}")
            assert_true("demo-multistep-001" in out, "case_id not printed")
            assert_true("demo-small.csv" in out, "material not printed")
            assert_true("materials (2" in out, "expected 2 materials")
            return "case, contract, materials and queries listed"

        check("discover orients from case.json", t_discover)

        # ---------------------------------------------------------- scaffold
        def t_scaffold():
            d = tmp / "scaffold"
            code, out, err = run_script("scaffold.py", ["--case", demo_case,
                                                      "--work", d / "work",
                                                      "--out", d / "out"])
            assert_true(code == 0, f"exit {code}: {err[-300:]}")
            r = load(d / "out" / "result.json")
            assert_true(r["status"] == "partial", "scaffold status")
            assert_true(r["case_id"] == "demo-multistep-001", "case_id not copied")
            for field in ["case_id", "status", "cleaned_data", "statistics",
                          "figures", "report", "evidence", "uncertainty",
                          "change_log", "quality_checks", "queries"]:
                assert_true(field in r, f"contract field missing from skeleton: {field}")
            h1 = (d / "out" / "result.json").stat().st_size
            code2, _, _ = run_script("scaffold.py", ["--case", demo_case,
                                                    "--work", d / "work",
                                                    "--out", d / "out"])
            assert_true(code2 == 0, "second scaffold failed")
            assert_true((d / "out" / "result.json").stat().st_size == h1,
                        "second scaffold overwrote an existing result")
            code3, c_out, _ = run_script("contract_check.py", ["--case", demo_case,
                                                              "--result", d / "out" / "result.json"])
            assert_true(code3 == 0, f"skeleton must be honestly declared, checker said {c_out[-200:]}")
            assert_true("complete-with-declared-gaps" in c_out, "declared gaps not reported")
            return "skeleton written, kept, and its declared gaps accepted"

        check("scaffold writes a valid, honest skeleton", t_scaffold)

        # ---------------------------------------------------------- demo explicit plan
        demo_run = tmp / "demo"
        demo_state = {}

        def t_demo():
            code, out, err = analyze(demo_case, demo_run / "work", demo_run / "out", plan=demo_plan)
            assert_true(code == 0, f"exit {code}: {out[-300:]} {err[-300:]}")
            r = load(demo_run / "out" / "result.json")
            demo_state["result"] = r
            assert_true(r["status"] == "ok", f"status={r['status']} errors={r.get('errors')}")
            assert_true(r["case_id"] == "demo-multistep-001", "case_id")
            assert_true(not r["contract_gaps"], f"gaps={r['contract_gaps']}")
            assert_true(r["qc"]["passed"] is True, f"qc failed: {r['qc'].get('summary')}")
            for f in ["task_boundary", "plan", "cleaned_data", "statistics", "figures",
                      "evidence", "sources", "uncertainty", "change_log", "queries",
                      "report_markdown"]:
                assert_true(f in r, f"missing result field {f}")
            for f in ["case_id", "status", "report", "quality_checks", "code",
                      "field_mapping", "task_boundary"]:
                assert_true(f in r, f"missing contract field {f}")
            # deterministic content
            cas = {d["dataset"]: d for d in r["cleaning"]["datasets"]}
            assert_true(cas["demo_small"]["n_input"] == 20, "n_input")
            assert_true(cas["demo_small"]["n_duplicates_removed"] == 1, "duplicate count")
            assert_true(cas["demo_small"]["n_after_dedup"] == 19, "n_after_dedup")
            assert_true(cas["demo_small"]["missing_by_column"].get("glucose_mmol_L") == 2,
                        "missing glucose count")
            flagged_total = sum(o["n_flagged"] + sum(g["n_flagged"] for g in o.get("by_group", []))
                                for o in cas["demo_small"]["outliers"].values())
            assert_true(flagged_total >= 1, "outlier should be flagged, not removed")
            assert_true(any(g["n_flagged"] for o in cas["demo_small"]["outliers"].values()
                            for g in o.get("by_group", [])),
                        "within-group outlier (control glucose 7.5) should be flagged")
            ds = r["statistics"]["datasets"][0]
            cmp = next(c for c in ds["group_comparisons"] if c["value_column"] == "glucose_mmol_L")
            assert_true(cmp["test"]["method"] == "welch_t", "Welch t expected")
            assert_true(cmp["cross_check"]["method"].startswith("mann_whitney"), "MW expected")
            assert_true(cmp["groups"][0]["n"] == 8 and cmp["groups"][0]["mean"] == 5.575,
                        "control glucose n/mean")
            assert_true(cmp.get("p_holm_across_endpoints") is not None, "Holm p missing")
            # artifacts / outputs
            for step in ["00_context", "01_plan", "02_import", "03_fields", "04_clean",
                         "05_statistics", "06_figures", "07_report", "08_qc"]:
                assert_true((demo_run / "work" / (step + ".json")).exists(), f"artifact {step}")
            assert_true((demo_run / "out" / "report.md").exists(), "report.md missing")
            assert_true((demo_run / "out" / "cleaned" / "demo_small.csv").exists(), "cleaned csv missing")
            figs = list((demo_run / "out" / "figures").glob("*.svg"))
            assert_true(len(figs) >= 1, "no SVG generated")
            assert_true(r["figures"]["count"] == len(r["figures"]["items"]), "figure count")
            # resume: byte-identical
            import hashlib
            h1 = hashlib.sha256((demo_run / "out" / "result.json").read_bytes()).hexdigest()
            code2, _, err2 = run_script("analyze.py", [
                "--case", demo_case, "--plan", demo_plan, "--work", demo_run / "work",
                "--out", demo_run / "out", "--resume"])
            assert_true(code2 == 0, f"resume exit {code2}: {err2[-300:]}")
            h2 = hashlib.sha256((demo_run / "out" / "result.json").read_bytes()).hexdigest()
            assert_true(h1 == h2, "resume was not byte-identical")
            state = load(demo_run / "work" / "state.json")
            assert_true(all(s["status"] == "ok" for s in state["steps"].values()),
                        "state steps not all ok")
            # force from a middle step
            code3, _, err3 = run_script("analyze.py", [
                "--case", demo_case, "--plan", demo_plan, "--work", demo_run / "work",
                "--out", demo_run / "out", "--resume", "--from-step", "04_clean"])
            assert_true(code3 == 0, f"from-step exit {code3}: {err3[-300:]}")
            h3 = hashlib.sha256((demo_run / "out" / "result.json").read_bytes()).hexdigest()
            assert_true(h1 == h3, "rerun from 04_clean changed the result")
            cc, c_out, _ = run_script("contract_check.py", ["--case", demo_case,
                                                           "--result", demo_run / "out" / "result.json"])
            assert_true(cc == 0 and "VERDICT: complete" in c_out, f"contract check failed: {c_out[-200:]}")
            return ("ok; 20->19 rows, 2 missing glucose, outlier flagged; "
                    "Welch p=" + str(cmp["test"]["p"]) + "; resume identical")

        check("explicit plan: clean/stats/figures/report + resume determinism", t_demo)

        # ---------------------------------------------------------- auto plan
        def t_auto():
            d = tmp / "auto"
            code, out, err = analyze(demo_case, d / "work", d / "out")
            assert_true(code == 0, f"exit {code}: {out[-200:]} {err[-200:]}")
            r = load(d / "out" / "result.json")
            assert_true(r["status"] == "ok", f"status={r['status']}")
            assert_true(r["plan_source"] == "auto", f"plan_source={r['plan_source']}")
            assert_true(len(r["plan_resolved_datasets"]) == 2, "auto datasets")
            assert_true(all(x["value_source"] == "auto" for x in r["plan_resolved_datasets"]),
                        "auto columns not marked")
            return "auto-selected columns/group; status ok; plan_source recorded"

        check("auto plan works without plan.json", t_auto)

        # ---------------------------------------------------------- bad case
        def t_bad():
            d = tmp / "bad"
            code, out, err = analyze(EXAMPLES / "bad-case.json", d / "work", d / "out")
            assert_true(code == 4, f"expected partial exit 4, got {code}")
            r = load(d / "out" / "result.json")
            assert_true(r["status"] == "partial", f"status={r['status']}")
            kinds = {e["kind"] for e in r["errors"]}
            assert_true("missing_columns" in kinds, f"missing_columns not recorded: {kinds}")
            assert_true("missing_material_file" in kinds, "\nmissing material not recorded")
            mc = next(e for e in r["errors"] if e["kind"] == "missing_columns")
            assert_true(mc["resume_from"] == "02_import", mc["resume_from"])
            assert_true("protein_g" in mc["missing"], "missing column name")
            assert_true(r["recovery"]["resume_from"] is not None, "recovery point missing")
            assert_true(r["qc"]["passed"] is True, "QC should pass except the data gap")
            cc, c_out, _ = run_script("contract_check.py", ["--case", EXAMPLES / "bad-case.json",
                                                           "--result", d / "out" / "result.json"])
            assert_true(cc == 0, f"contract check should accept honest partial result: {c_out[-200:]}")
            return f"partial exit 4; errors={sorted(kinds)}; recovery point={mc['resume_from']}"

        check("bad input: missing column/material located with resume point", t_bad)

        # ---------------------------------------------------------- encoding fallback
        def t_encoding():
            d = tmp / "gbk"
            d.mkdir(parents=True, exist_ok=True)
            text = ("分组,血糖,体重\n" +
                    "甲,5.1,22.4\n甲,5.3,23.1\n甲,5.0,22.9\n甲,5.6,24.0\n甲,5.2,23.3\n" +
                    "乙,6.2,24.6\n乙,6.5,25.0\n乙,6.1,24.2\n乙,6.8,24.9\n乙,6.4,25.8\n")
            (d / "gbk.csv").write_bytes(text.encode("gb18030"))
            write_case(d / "case.json", {
                "case_id": "demo-encoding-001", "example": True,
                "_note": "示例，非评分案例。GBK 编码回退测试（临时文件）。",
                "materials": ["gbk.csv"],
                "output_contract": ["case_id", "status", "cleaned_data", "statistics",
                                    "figures", "report", "evidence", "uncertainty",
                                    "change_log", "quality_checks"],
            })
            code, out, err = analyze(d / "case.json", d / "work", d / "out")
            assert_true(code == 0, f"exit {code}: {out[-300:]} {err[-200:]}")
            r = load(d / "out" / "result.json")
            assert_true(r["status"] == "ok", f"status={r['status']} errors={r.get('errors')}")
            imp = load(d / "work" / "02_import.json")
            t = imp["tables"][0]
            assert_true(t["encoding"] == "gb18030", f"encoding={t['encoding']}")
            assert_true(t["encoding_fallback"] is True, "fallback flag")
            assert_true(any("编码回退" in u.get("topic", "") for u in r["uncertainty"]),
                        "encoding fallback not declared")
            assert_true(any(ds["value_columns"] for ds in r["plan_resolved_datasets"]),
                        "no numeric values after GBK decode")
            return "gb18030 decode recorded, fallback flagged in uncertainty"

        check("encoding error: fallback decode with disclosure", t_encoding)

        # ---------------------------------------------------------- SQLite
        def t_sqlite():
            d = tmp / "sqlite"
            d.mkdir(parents=True, exist_ok=True)
            con = sqlite3.connect(d / "lab.sqlite")
            con.execute("CREATE TABLE samples (grp TEXT, glucose REAL, weight REAL)")
            rows = [("A", 5.1, 22.4), ("A", 5.3, 23.1), ("A", 5.0, 22.9),
                    ("A", 5.6, 24.0), ("A", 5.2, 23.3), ("A", None, 22.8),
                    ("B", 6.2, 24.6), ("B", 6.5, 25.0), ("B", 6.1, 24.2),
                    ("B", 6.8, 24.9), ("B", 6.4, 25.8), ("B", 6.3, 24.7)]
            con.executemany("INSERT INTO samples VALUES (?,?,?)", rows)
            con.commit()
            con.close()
            write_case(d / "case.json", {
                "case_id": "demo-sqlite-002", "example": True,
                "_note": "示例，非评分案例。SQLite 查询与失败定位测试（临时数据库）。",
                "materials": ["lab.sqlite"],
                "queries": [
                    {"id": "good", "owner": "lab.sqlite",
                     "sql": "SELECT grp, glucose, weight FROM samples WHERE glucose IS NOT NULL"},
                    {"id": "bad", "owner": "lab.sqlite",
                     "sql": "SELECT grp, protein FROM samples"},
                ],
                "output_contract": ["case_id", "status", "cleaned_data", "statistics",
                                    "figures", "report", "evidence", "uncertainty",
                                    "change_log", "quality_checks"],
            })
            code, out, err = analyze(d / "case.json", d / "work", d / "out")
            assert_true(code == 4, f"expected partial 4, got {code}: {out[-200:]}")
            r = load(d / "out" / "result.json")
            assert_true(r["status"] == "partial", "status")
            kinds = [e["kind"] for e in r["errors"]]
            assert_true("sql_error" in kinds, f"sql_error not recorded: {kinds}")
            q = r["queries"]
            assert_true(q["ok"] == 1 and q["failed"] == 1, f"query counts {q.get('ok')}/{q.get('failed')}")
            assert_true(any(i["status"] == "ok" for i in q["items"]), "good query")
            assert_true(any(i["error"] and i["error"]["kind"] == "sql_error" for i in q["items"]),
                        "bad query error item")
            assert_true(len(r["plan_resolved_datasets"]) == 1, "good query should be a dataset")
            assert_true(r["plan_resolved_datasets"][0]["value_columns"] == ["glucose", "weight"],
                        f"auto columns: {r['plan_resolved_datasets'][0]['value_columns']}")
            assert_true(r["plan_resolved_datasets"][0]["group_column"] == "grp", "auto group")
            assert_true(any(e["kind"] == "sql_error" and e["resume_from"] == "02_import"
                            for e in r["errors"]), "sql error resume point")
            return "1 query ok + 1 sql_error recorded; partial; good dataset analyzed"

        check("SQLite: successful query analyzed, failed query located", t_sqlite)

        # ---------------------------------------------------------- 3 groups
        def t_three():
            d = tmp / "three"
            d.mkdir(parents=True, exist_ok=True)
            lines = ["group,score,rate"]
            data = {"A": [(1.0, 10), (2.0, 11), (3.0, 12), (2.5, 13), (1.5, 14)],
                    "B": [(4.0, 20), (5.0, 21), (6.0, 22), (4.5, 23), (5.5, 24)],
                    "C": [(7.0, 30), (8.0, 31), (9.0, 32), (7.5, 33), (8.5, 34)]}
            for g, vals in data.items():
                for s, r in vals:
                    lines.append(f"{g},{s},{r}")
            (d / "three.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
            write_case(d / "case.json", {
                "case_id": "demo-three-002", "example": True,
                "_note": "示例，非评分案例。三组 ANOVA 路径测试（临时数据）。",
                "materials": ["three.csv"],
                "output_contract": ["case_id", "status", "cleaned_data", "statistics",
                                    "figures", "report", "evidence", "uncertainty",
                                    "change_log", "quality_checks"],
            })
            code, out, err = analyze(d / "case.json", d / "work", d / "out")
            assert_true(code == 0, f"exit {code}: {out[-300:]} {err[-200:]}")
            r = load(d / "out" / "result.json")
            assert_true(r["status"] == "ok", f"status={r['status']} errors={r.get('errors')}")
            ds = r["statistics"]["datasets"][0]
            cmp = next(c for c in ds["group_comparisons"] if c["value_column"] == "score")
            assert_true(cmp["test"]["method"] in ("one_way_anova", "welch_anova"),
                        f"method={cmp['test']['method']}")
            assert_true(abs(cmp["test"]["f"] - 72.0) < 1e-6, f"F={cmp['test']['f']}")
            assert_true(len(cmp["pairwise"]) == 3, f"pairwise={len(cmp['pairwise'])}")
            assert_true(all(p.get("p_holm") is not None for p in cmp["pairwise"]),
                        "pairwise Holm missing")
            assert_true(cmp["assumptions"]["variance_homogeneity"]["result"]["p"] is not None,
                        "levene result missing")
            return "ANOVA F=72, 3 pairwise Welch tests with Holm, Levene reported"

        check("3-group ANOVA path with assumption checks", t_three)

        # ---------------------------------------------------------- unknown contract field
        def t_contract_gap():
            d = tmp / "gap"
            d.mkdir(parents=True, exist_ok=True)
            case = load(demo_case)
            case["case_id"] = "demo-gap-001"
            case["example"] = True
            case["materials"] = [str(EXAMPLES / "demo-small.csv")]
            case["output_contract"] = ["case_id", "status", "cleaned_data", "statistics",
                                       "report", "evidence", "uncertainty", "change_log",
                                       "quality_checks", "custom_metric"]
            write_case(d / "case.json", case)
            code, out, err = analyze(d / "case.json", d / "work2", d / "out2")
            assert_true(code == 4, f"expected partial 4, got {code}: {out[-200:]}")
            r = load(d / "out2" / "result.json")
            assert_true(r["status"] == "partial", "status must be partial")
            assert_true([g["field"] for g in r["contract_gaps"]] == ["custom_metric"],
                        f"gaps={r['contract_gaps']}")
            assert_true(r["custom_metric"] is None, "unknown field must be null")
            assert_true(any(u.get("contract_field") == "custom_metric" for u in r["uncertainty"]),
                        "gap not declared in uncertainty")
            assert_true(any("custom_metric" in c.get("detail", "") for c in r["change_log"]),
                        "gap not declared in change_log")
            assert_true(r["uncertainty"] and r["change_log"], "partial needs uncertainty/change_log")
            cc, c_out, _ = run_script("contract_check.py", ["--case", d / "case.json",
                                                           "--result", d / "out2" / "result.json"])
            assert_true(cc == 0, f"declared gap must be accepted, got {c_out[-400:]}")
            assert_true("complete-with-declared-gaps" in c_out, c_out[-200:])
            return "unknown field -> null + gap declared; checker accepts it as honest"

        check("unknown contract field becomes a declared gap", t_contract_gap)

        # ---------------------------------------------------------- contract_check failure
        def t_contract_missing():
            d = tmp / "missingfield"
            d.mkdir(parents=True, exist_ok=True)
            r = load(demo_run / "out" / "result.json")
            r.pop("report", None)
            (d / "result.json").write_text(json.dumps(r, ensure_ascii=False, indent=2) + "\n",
                                           encoding="utf-8")
            code, out, err = run_script("contract_check.py", ["--case", demo_case,
                                                             "--result", d / "result.json"])
            assert_true(code == 1, f"expected exit 1, got {code}")
            assert_true("MISSING" in out and "VERDICT: incomplete" in out, out[-300:])
            return "missing contract field -> exit 1 VERDICT incomplete"

        check("contract_check fails on a missing field", t_contract_missing)

        # ---------------------------------------------------------- data gap in fixed result must stay an error
        def t_no_pycache():
            bad = [str(p) for p in ROOT.rglob("__pycache__")]
            assert_true(not bad, f"__pycache__ created: {bad}")
            return "no __pycache__ under the skill directory"

        check("no bytecode cache under skill dir", t_no_pycache)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    passed = sum(1 for _, ok, _ in RESULTS if ok)
    failed = len(RESULTS) - passed
    print("\n" + "=" * 70)
    print(f"RESULT: {passed} passed, {failed} failed, {len(RESULTS)} checks")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
