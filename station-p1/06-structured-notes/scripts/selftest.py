#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Self-test: prove the check script catches the failures it claims to catch.

Runs on the bundled synthetic example only. Each case mutates one property of a
good note and asserts that notes_qc.py turns red with the expected check name.
This is how "the anchor is verified" stays a statement about code, not about
the author's confidence.

    python3 scripts/selftest.py

Exit 0 = every case behaved as specified.
"""

import copy
import json
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from anchorlib import utf8_stdout  # noqa: E402

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
EXAMPLES = os.path.normpath(os.path.join(SCRIPTS, "..", "examples"))
INDEX = os.path.join(EXAMPLES, "demo_index.json")
RESULT = os.path.join(EXAMPLES, "demo_result.example.json")
QC = os.path.join(SCRIPTS, "notes_qc.py")
SEGMENT = os.path.join(SCRIPTS, "segment_paper.py")


def load(path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def run_qc(result_path, workdir, tag):
    report_path = os.path.join(workdir, "qc-%s.json" % tag)
    proc = subprocess.run(
        [sys.executable, QC, "--index", INDEX, "--result", result_path,
         "--json", report_path, "--quiet"],
        capture_output=True, text=True,
    )
    if not os.path.exists(report_path):
        raise RuntimeError("qc produced no report for %s: %s" % (tag, proc.stderr[-400:]))
    return proc.returncode, load(report_path)


def mutate_number(note):
    note["paper_card"]["limitations"]["text"] = "只测 25 °C，未测其他温度。"
    return note


def mutate_quote(note):
    note["sources"][0]["quote"] = "Activity retention was the main outcome of this study"
    return note


def mutate_anchor(note):
    note["paper_card"]["conclusion"]["anchors"] = []
    return note


def mutate_skip_section(note):
    note["section_notes"] = [n for n in note["section_notes"] if n.get("section") != "5"]
    return note


def mutate_page(note):
    note["sources"][1]["page"] = 9
    return note


def mutate_gap_code(note):
    note["gaps"][0]["code"] = "unspecified"
    return note


def mutate_empty_reported(note):
    note["paper_card"]["data"]["text"] = ""
    return note


CASES = [
    ("fabricated_number", mutate_number, "number_not_in_anchor"),
    ("paraphrased_quote", mutate_quote, "source_quote_verbatim"),
    ("claim_without_anchor", mutate_anchor, "field_no_anchor"),
    ("skipped_section", mutate_skip_section, "section_coverage"),
    ("wrong_page", mutate_page, "source_page_mismatch"),
    ("unknown_gap_code", mutate_gap_code, "gap_code"),
    ("empty_reported_field", mutate_empty_reported, "field_empty_reported"),
]


def main():
    utf8_stdout()
    keep = "--keep" in sys.argv[1:]
    # keep the scratch directory next to the skill so it is writable in a
    # confined sandbox too; it is removed on the way out unless --keep
    workdir = os.path.join(SCRIPTS, "..", ".selftest-work")
    workdir = os.path.abspath(workdir)
    if os.path.isdir(workdir):
        shutil.rmtree(workdir)
    os.makedirs(workdir)
    failures = []
    try:
        return run_cases(workdir, failures)
    finally:
        if not keep and not failures:
            shutil.rmtree(workdir, ignore_errors=True)


def run_cases(workdir, failures):

    # 1. the shipped example must pass with no warnings
    code, report = run_qc(RESULT, workdir, "clean")
    ok = code == 0 and report.get("passed") and not report.get("warnings")
    print("[%s] clean example passes with no warnings" % ("PASS" if ok else "FAIL"))
    if not ok:
        failures.append(("clean", report.get("failures"), report.get("warnings")))

    # 2. QC must be deterministic
    code2, report2 = run_qc(RESULT, workdir, "repeat")
    same = report == report2
    print("[%s] QC report is deterministic across runs" % ("PASS" if same else "FAIL"))
    if not same:
        failures.append(("determinism", "reports differ", None))

    # 3. the segmenter must be deterministic on the same input
    first = os.path.join(workdir, "index-a.json")
    second = os.path.join(workdir, "index-b.json")
    for target in (first, second):
        subprocess.run([sys.executable, SEGMENT, "--input",
                        os.path.join(EXAMPLES, "demo_paper.md"),
                        "--out", target, "--quiet"], check=True)
    stable = load(first) == load(second)
    print("[%s] segmenter yields identical ids on re-run" % ("PASS" if stable else "FAIL"))
    if not stable:
        failures.append(("segment_stability", "index differs", None))

    # 4. every planted defect must be caught, by the expected check
    base = load(RESULT)
    for name, mutate, expected in CASES:
        note = mutate(copy.deepcopy(base))
        path = os.path.join(workdir, "result-%s.json" % name)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(note, fh, ensure_ascii=False)
        code, report = run_qc(path, workdir, name)
        checks = {f.get("check") for f in report.get("failures", [])}
        caught = code != 0 and expected in checks
        print("[%s] %-22s -> %s%s" % ("PASS" if caught else "FAIL", name, expected,
                                      "" if caught else " (got %s)" % sorted(checks)))
        if not caught:
            failures.append((name, expected, sorted(checks)))

    print("")
    if failures:
        print("SELFTEST FAILED: %d case(s)" % len(failures))
        for row in failures:
            print("  -", row)
        print("workdir kept for inspection: %s" % workdir)
        return 1
    print("SELFTEST PASSED: %d checks" % (3 + len(CASES)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
