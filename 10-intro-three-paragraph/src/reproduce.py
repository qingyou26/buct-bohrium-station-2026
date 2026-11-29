#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generic deliverable checker for the BUCT station bundles.

Every bundle produced by factory/build.py ships this same script.  It reads the
task description and the authored deliverable from data/, runs the checks the
task declares, replays the negative controls, and writes the evidence files under
execution/results/.  Standard library only.
"""

import json
import re
import shutil
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", newline="\n")

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = ROOT / "execution" / "results"

CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def load(name, default=None):
    p = DATA / name
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8"))


def answer_text():
    p = DATA / "answer.md"
    return p.read_text(encoding="utf-8") if p.exists() else ""


def count_words(text):
    return len(re.findall(r"[A-Za-z0-9][A-Za-z0-9'\-\.]*", text))


def count_cjk(text):
    return len(CJK_RE.findall(text))


def run_check(chk, text, doc):
    kind = chk["type"]
    if kind == "word_count":
        unit = chk.get("unit", "words")
        if unit == "words":
            n = count_words(text)
        elif unit == "cjk":
            n = count_cjk(text)
        elif unit == "chars":
            n = len(re.sub(r"\s", "", text))
        else:
            raise ValueError("unknown unit: %s" % unit)
        ok = chk.get("min", 0) <= n <= chk.get("max", 10 ** 9)
        return ok, "%d %s (allowed %s..%s)" % (n, unit, chk.get("min", 0), chk.get("max", "inf")), {"count": n}
    if kind == "contains_all":
        missing = [s for s in chk["strings"] if s not in text]
        return (not missing), ("%d/%d required items present" % (len(chk["strings"]) - len(missing), len(chk["strings"]))), {"missing": missing}
    if kind == "forbidden":
        hits = [s for s in chk["strings"] if s in text]
        return (not hits), ("%d/%d forbidden items absent" % (len(chk["strings"]) - len(hits), len(chk["strings"]))), {"hits": hits}
    if kind == "count_matches":
        n = len(re.findall(chk["pattern"], text, flags=chk.get("flags", 0)))
        return n == chk["expected"], "%d matches (expected %d)" % (n, chk["expected"]), {"count": n}
    if kind == "numbers_present":
        found = re.findall(r"\d+(?:\.\d+)?", text)
        missing = [n for n in chk["expected"] if n not in found]
        return (not missing), ("%d/%d numbers present" % (len(chk["expected"]) - len(missing), len(chk["expected"]))), {"missing": missing, "found": found}
    if kind == "json_keys":
        missing = [k for k in chk["keys"] if k not in (doc or {})]
        return (not missing), ("%d/%d keys present" % (len(chk["keys"]) - len(missing), len(chk["keys"]))), {"missing": missing}
    if kind == "regex_all":
        bad = [r["id"] for r in chk["patterns"] if not re.search(r["pattern"], text, flags=chk.get("flags", 0))]
        return (not bad), ("%d/%d patterns matched" % (len(chk["patterns"]) - len(bad), len(chk["patterns"]))), {"unmatched": bad}
    if kind == "line_count":
        n = len([l for l in text.splitlines() if l.strip()])
        return chk.get("min", 0) <= n <= chk.get("max", 10 ** 9), "%d non-empty lines" % n, {"count": n}
    raise ValueError("unknown check type: %s" % kind)


def mutate(text, control):
    op = control["op"]
    if op == "remove":
        return text.replace(control["text"], "")
    if op == "append":
        return text + control["text"]
    if op == "replace":
        return text.replace(control["text"], control["with"])
    raise ValueError("unknown control op: %s" % op)


def main():
    task = load("task.json", {})
    doc = load("answer.json", {})
    text = answer_text()
    OUT.mkdir(parents=True, exist_ok=True)

    print("challenge : %s (%s)" % (task.get("cid"), task.get("title")))
    print("deliverable: answer.md, %d chars (%d CJK), %d words" % (len(text), count_cjk(text), count_words(text)))
    print("")

    results = []
    for chk in task["checks"]:
        ok, observed, detail = run_check(chk, text, doc)
        results.append({"id": chk["id"], "description": chk["description"], "pass": ok, "observed": observed, "detail": detail})
        print("[%d/%d] %-28s %s  observed: %s" % (len(results), len(task["checks"]), chk["id"], "PASS" if ok else "FAIL", observed))

    summary = {"total": len(results), "passed": sum(1 for r in results if r["pass"]), "failed": sum(1 for r in results if not r["pass"])}
    print("")
    print("SUMMARY: %d checks, %d passed, %d failed" % (summary["total"], summary["passed"], summary["failed"]))

    controls = []
    for c in task.get("controls", []):
        mutated = mutate(text, c)
        failing = []
        for chk in task["checks"]:
            ok, _, _ = run_check(chk, mutated, doc)
            if not ok:
                failing.append(chk["id"])
        detected = c["expect_fail"] in failing
        controls.append({"id": c["id"], "mutation": c.get("description", ""), "expected_to_fail": c["expect_fail"], "detected": detected, "checks_that_failed": failing})
    caught = sum(1 for c in controls if c["detected"])
    if controls:
        print("negative controls: %d/%d detected" % (caught, len(controls)))
        for c in controls:
            print("  %-18s -> %s" % (c["id"], "detected" if c["detected"] else "MISSED"))

    shutil.copyfile(DATA / "answer.md", OUT / "answer.md")
    print("wrote execution/results/answer.md")

    if doc:
        (OUT / "answer.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("wrote execution/results/answer.json")

    qc = {
        "challenge_id": task.get("cid"),
        "checks": results,
        "summary": summary,
        "negative_controls": controls,
        "controls_summary": {"total": len(controls), "detected": caught},
        "verdict": "pass" if summary["failed"] == 0 and caught == len(controls) else "fail",
    }
    (OUT / "checks.json").write_text(json.dumps(qc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("wrote execution/results/checks.json")

    if summary["failed"] or caught != len(controls):
        print("VERDICT: FAIL")
        return 1
    print("VERDICT: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
