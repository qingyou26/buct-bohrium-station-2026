#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Semantic reconciliation checker for buct-20261126-20.

Nothing here is a string comparison against a hand-written answer.  Everything is
recomputed from the deliverable itself:

  1. parse the body section and extract every in-text marker "[k]（作者, 年份）";
  2. parse the reference list and take each entry's first author and year;
  3. rebuild the three problem sets (uncited / multiply cited / number mismatch),
     the per-number occurrence table, and the correct number a mismatch should use;
  4. compare those recomputed numbers with the two tables the report prints, and
     check the report declares its fixture as synthetic.

Standard library only.  Writes execution/results/checks.json in the same schema
the factory template uses, so build.py can package the bundle unchanged.
"""

import json
import re
import shutil
import sys
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", newline="\n")

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = ROOT / "execution" / "results"

DECL = "（fixture，构造数据，非真实文献）"
REQUIRED_PHRASES = ["输入性质声明", "非真实文献", "不代表任何真实文献", "10.5555"]


# --------------------------------------------------------------- text helpers
def read_text(path, default=""):
    p = Path(path)
    return p.read_text(encoding="utf-8") if p.exists() else default


def load_task():
    for p in (DATA / "task.json", ROOT / "task.json"):
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8"))
    return {}


def split_sections(text):
    """Split on '## ' headings only; '### ' stays inside its parent section."""
    parts, cur, buf = [], None, []
    for line in text.splitlines():
        if line.startswith("## ") and not line.startswith("### "):
            if cur is not None:
                parts.append((cur, "\n".join(buf)))
            cur = line[3:].strip()
            buf = []
        elif cur is not None:
            buf.append(line)
    if cur is not None:
        parts.append((cur, "\n".join(buf)))
    return parts


def section(parts, prefix):
    for name, body in parts:
        if name.startswith(prefix):
            return body
    return ""


def norm(value):
    return re.sub(r"[\s.。·'’\-]", "", value).lower()


def author_hit(entry_author, claim_author):
    a, c = norm(entry_author), norm(claim_author)
    return bool(c) and bool(a) and (c in a or a in c)


def cells_of(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


# ------------------------------------------------------------------ the model
def build_ctx(text):
    parts = split_sections(text)
    body = section(parts, "二、")
    refs = section(parts, "三、")
    recon = section(parts, "四、")
    advice = section(parts, "五、")

    markers = [(int(n), c.strip())
               for n, c in re.findall(r"\[(\d{1,2})\]（([^（）\n]*)）", body)]

    entries = {}
    for line in refs.splitlines():
        m = re.match(r"^\[(\d{1,2})\]\s+(.+)$", line.strip())
        if not m:
            continue
        num, rest = int(m.group(1)), m.group(2)
        am = re.match(r"^(.{1,40}?)[,，.。;；]", rest)
        pmid = re.search(r"(?:19|20)\d{2}", rest)
        entries[num] = {
            "author": (am.group(1) if am else rest[:20]).strip(),
            "year": pmid.group(0) if pmid else "",
        }

    claims = []
    for num, claim in markers:
        cm = re.match(r"^\s*(.+?)(?:等)?[,，]\s*((?:19|20)\d{2})\s*$", claim)
        claims.append({
            "num": num,
            "raw": claim,
            "author": cm.group(1).strip() if cm else claim,
            "year": cm.group(2) if cm else "",
            "parsed": bool(cm),
        })

    counts = Counter(c["num"] for c in claims)
    entry_ids = sorted(entries)
    uncited = [n for n in entry_ids if counts.get(n, 0) == 0]
    multi = [n for n in sorted(counts) if counts[n] >= 2]

    mismatches = []
    for c in claims:
        e = entries.get(c["num"])
        if not e or not c["parsed"]:
            continue
        if not (author_hit(e["author"], c["author"]) and e["year"] == c["year"]):
            targets = [j for j in entry_ids
                       if j != c["num"] and entries[j]["year"] == c["year"]
                       and author_hit(entries[j]["author"], c["author"])]
            mismatches.append({
                "num": c["num"],
                "claim_author": c["author"],
                "claim_year": c["year"],
                "entry_author": e["author"],
                "entry_year": e["year"],
                "targets": targets,
            })

    # reconciliation rows: | P01 | type | [k] | count | entry | claim | advice |
    p_rows = []
    q_rows = []
    for line in recon.splitlines():
        s = line.strip()
        if s.startswith("| P"):
            cells = cells_of(s)
            if len(cells) >= 7 and re.match(r"^P\d{2}$", cells[0]):
                num = re.search(r"\[(\d{1,2})\]", cells[2])
                cnt = re.match(r"^(\d+)$", cells[3])
                p_rows.append({
                    "pid": cells[0], "type": cells[1],
                    "num": int(num.group(1)) if num else None,
                    "count": int(cnt.group(1)) if cnt else None,
                    "entry": cells[4], "claim": cells[5], "advice": cells[6],
                    "line": s,
                })
        elif s.startswith("| ["):
            cells = cells_of(s)
            if len(cells) >= 2:
                num = re.match(r"^\[(\d{1,2})\]$", cells[0])
                cnt = re.match(r"^(\d+)$", cells[1])
                if num and cnt:
                    q_rows.append({"num": int(num.group(1)), "count": int(cnt.group(1))})

    return {
        "text": text, "body": body, "refs": refs, "recon": recon, "advice": advice,
        "markers": markers, "claims": claims, "entries": entries,
        "counts": counts, "entry_ids": entry_ids,
        "uncited": uncited, "multi": multi, "mismatches": mismatches,
        "p_rows": p_rows, "q_rows": q_rows,
    }


def class_of(ctx, num):
    """Mutually exclusive class, priority: mismatch > multiply cited > uncited."""
    if any(m["num"] == num for m in ctx["mismatches"]):
        return "编号错位"
    if ctx["counts"].get(num, 0) >= 2:
        return "被多次引用"
    if ctx["counts"].get(num, 0) == 0:
        return "未被引用"
    return None


def problem_numbers(ctx):
    return ([("未被引用", n) for n in ctx["uncited"]]
            + [("被多次引用", n) for n in ctx["multi"]]
            + [("编号错位", m["num"]) for m in ctx["mismatches"]])


# ---------------------------------------------------------------- the checks
def chk_fixture_declared(ctx):
    text = ctx["text"]
    decl = text.count(DECL)
    missing = [s for s in REQUIRED_PHRASES if s not in text]
    ok = decl >= 3 and not missing
    observed = "%d 次构造数据声明（需 ≥3），必备表述 %d/%d%s" % (
        decl, len(REQUIRED_PHRASES) - len(missing), len(REQUIRED_PHRASES),
        "" if not missing else "，缺：" + "、".join(missing))
    return ok, observed, {"decl_count": decl, "missing": missing}


def chk_body_and_list(ctx):
    markers = ctx["markers"]
    entries = ctx["entries"]
    counts = ctx["counts"]
    unique = sorted(counts)
    conds = {
        "markers_20": len(markers) == 20,
        "distinct_18": len(unique) == 18,
        "sum_20": sum(counts.values()) == 20,
        "in_range": all(1 <= n <= 22 for n in counts),
        "entries_22": len(entries) == 22,
        "ids_1_22": sorted(entries) == list(range(1, 23)),
        "cited_all_listed": all(n in entries for n in counts),
        "claim_parsed": all(c["parsed"] for c in ctx["claims"]),
    }
    ok = all(conds.values())
    doubles = [n for n in unique if counts[n] == 2]
    observed = "正文 %d 处标记 / %d 个不同编号 / 列表 %d 条 / 两次引用 %d 个" % (
        len(markers), len(unique), len(entries), len(doubles))
    detail = {k: v for k, v in conds.items()}
    detail["missing_entry_ids"] = [n for n in counts if n not in entries]
    return ok, observed, detail


def chk_class_counts(ctx):
    stated = {}
    for key, pat in (("uncited", r"未被引用条目：(\d+) 条"),
                     ("multi", r"被多次引用条目：(\d+) 条"),
                     ("mismatch", r"编号错位：(\d+) 条"),
                     ("total", r"问题合计：(\d+) 条")):
        m = re.search(pat, ctx["text"])
        stated[key] = int(m.group(1)) if m else None
    calc = {"uncited": len(ctx["uncited"]), "multi": len(ctx["multi"]),
            "mismatch": len(ctx["mismatches"]),
            "total": len(problem_numbers(ctx))}
    ok = (all(stated[k] == calc[k] for k in calc)
          and min(calc["uncited"], calc["multi"], calc["mismatch"]) >= 1
          and calc["total"] == calc["uncited"] + calc["multi"] + calc["mismatch"])
    observed = "报告 %s（未引用/多引/错位/合计）vs 重算 %s" % (
        "/".join(str(stated[k]) for k in ("uncited", "multi", "mismatch", "total")),
        "/".join(str(calc[k]) for k in ("uncited", "multi", "mismatch", "total")))
    return ok, observed, {"stated": stated, "computed": calc,
                          "uncited_ids": ctx["uncited"], "multi_ids": ctx["multi"],
                          "mismatch_ids": [m["num"] for m in ctx["mismatches"]]}


def chk_table_rows(ctx):
    problems = problem_numbers(ctx)
    total = len(problems)
    rows = ctx["p_rows"]
    bad = []
    seen = set()
    for row in rows:
        if row["num"] is None or row["count"] is None:
            bad.append("%s 无法解析编号/次数" % row["pid"])
            continue
        want_type = class_of(ctx, row["num"])
        if row["type"] != want_type:
            bad.append("%s 类型 %s ≠ 重算 %s" % (row["pid"], row["type"], want_type))
        if row["count"] != ctx["counts"].get(row["num"], 0):
            bad.append("%s 次数 %s ≠ 重算 %s" % (row["pid"], row["count"],
                                                 ctx["counts"].get(row["num"], 0)))
        if row["num"] in seen:
            bad.append("编号 [%d] 重复出现在两条问题行" % row["num"])
        seen.add(row["num"])
    ids = [r["pid"] for r in rows]
    ids_ok = ids == ["P%02d" % i for i in range(1, total + 1)]
    covered = [n for _, n in problems if n in seen]
    advice_missing = [n for _, n in problems if "[%d]" % n not in ctx["advice"]]
    ok = (len(rows) == total and ids_ok and not bad
          and len(covered) == total and not advice_missing)
    observed = "对账表 %d 行（问题总数 %d）；逐行一致 %d/%d；修正建议覆盖 %d/%d" % (
        len(rows), total, len(rows) - len(bad), len(rows),
        total - len(advice_missing), total)
    return ok, observed, {"rows": len(rows), "total": total, "bad": bad,
                          "advice_missing": advice_missing, "ids_ok": ids_ok}


def chk_count_consistency(ctx):
    rows = ctx["q_rows"]
    seen = {}
    bad = []
    for row in rows:
        if row["num"] in seen:
            bad.append("编号 [%d] 重复" % row["num"])
        seen[row["num"]] = row["count"]
        if row["count"] != ctx["counts"].get(row["num"], 0):
            bad.append("[%d] 表内 %d ≠ 正文 %d" % (row["num"], row["count"],
                                                  ctx["counts"].get(row["num"], 0)))
    missing = [n for n in range(1, 23) if n not in seen]
    total = sum(seen.values())
    ok = (len(rows) == 22 and not missing and not bad and total == 20
          and len(ctx["markers"]) == 20)
    observed = "%d 行次数表覆盖 %d/22 个编号，合计 %d 次（正文 %d 处）" % (
        len(rows), 22 - len(missing), total, len(ctx["markers"]))
    return ok, observed, {"rows": len(rows), "missing_ids": missing,
                          "bad": bad, "sum": total}


def chk_mismatch_evidence(ctx):
    good, missing = [], []
    for m in ctx["mismatches"]:
        rows = [r for r in ctx["p_rows"]
                if r["type"] == "编号错位" and r["num"] == m["num"]]
        if not rows:
            missing.append("[%d] 无错位行" % m["num"])
            continue
        row = rows[0]
        low = row["line"].lower()
        has_claim = norm(m["claim_author"]) in norm(row["claim"]) or \
            m["claim_author"].lower() in low
        has_entry = norm(m["entry_author"]) in norm(row["entry"]) or \
            m["entry_author"].lower() in low
        target_ok = bool(m["targets"]) and any("[%d]" % j in row["line"]
                                               for j in m["targets"])
        if has_claim and has_entry and target_ok:
            good.append("[%d]→%s" % (m["num"], "/".join("[%d]" % j for j in m["targets"])))
        else:
            missing.append("[%d] 缺括注/实际作者/应改编号" % m["num"])
    ok = len(good) == len(ctx["mismatches"]) and len(ctx["mismatches"]) >= 1 \
        and len(ctx["mismatches"]) == 3
    observed = "%d/%d 条错位给出括注作者、列表实际作者与应改编号" % (
        len(good), len(ctx["mismatches"]))
    return ok, observed, {"ok_rows": good, "bad_rows": missing}


CHECKS = {
    "fixture_declared": chk_fixture_declared,
    "body_and_list": chk_body_and_list,
    "class_counts": chk_class_counts,
    "table_rows_total": chk_table_rows,
    "count_consistency": chk_count_consistency,
    "mismatch_evidence": chk_mismatch_evidence,
}


# -------------------------------------------------------------------- driver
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
    task = load_task()
    text = read_text(DATA / "answer.md")
    OUT.mkdir(parents=True, exist_ok=True)

    print("challenge : %s (%s)" % (task.get("cid"), task.get("title")))
    print("deliverable: answer.md, %d chars" % len(text))
    print("")

    ctx = build_ctx(text)
    print("parsed    : %d markers, %d entries, %d uncited, %d multiply cited, "
          "%d mismatched" % (len(ctx["markers"]), len(ctx["entries"]),
                             len(ctx["uncited"]), len(ctx["multi"]),
                             len(ctx["mismatches"])))
    print("")

    results = []
    for chk in task.get("checks", []):
        fn = CHECKS.get(chk["id"])
        if fn is None:
            raise SystemExit("no implementation for check: %s" % chk["id"])
        ok, observed, detail = fn(ctx)
        results.append({"id": chk["id"], "description": chk.get("description", ""),
                        "pass": ok, "observed": observed, "detail": detail})
        print("[%d/%d] %-22s %s  observed: %s" % (
            len(results), len(task.get("checks", [])), chk["id"],
            "PASS" if ok else "FAIL", observed))

    summary = {"total": len(results),
               "passed": sum(1 for r in results if r["pass"]),
               "failed": sum(1 for r in results if not r["pass"])}
    print("")
    print("SUMMARY: %d checks, %d passed, %d failed" % (
        summary["total"], summary["passed"], summary["failed"]))

    controls = []
    for c in task.get("controls", []):
        mutated = build_ctx(mutate(text, c))
        failing = [chk["id"] for chk in task.get("checks", [])
                   if not CHECKS[chk["id"]](mutated)[0]]
        detected = c["expect_fail"] in failing
        controls.append({"id": c["id"], "mutation": c.get("description", ""),
                         "expected_to_fail": c["expect_fail"],
                         "detected": detected, "checks_that_failed": failing})
    caught = sum(1 for c in controls if c["detected"])
    if controls:
        print("negative controls: %d/%d detected" % (caught, len(controls)))
        for c in controls:
            print("  %-6s -> %s (%s)" % (c["id"],
                                         "detected" if c["detected"] else "MISSED",
                                         ",".join(c["checks_that_failed"]) or "-"))

    shutil.copyfile(DATA / "answer.md", OUT / "answer.md")
    print("wrote execution/results/answer.md")

    qc = {
        "challenge_id": task.get("cid"),
        "checks": results,
        "summary": summary,
        "negative_controls": controls,
        "controls_summary": {"total": len(controls), "detected": caught},
        "verdict": "pass" if summary["failed"] == 0 and caught == len(controls) else "fail",
    }
    (OUT / "checks.json").write_text(
        json.dumps(qc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("wrote execution/results/checks.json")

    if summary["failed"] or caught != len(controls):
        print("VERDICT: FAIL")
        return 1
    print("VERDICT: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
