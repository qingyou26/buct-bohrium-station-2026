#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Semantic checker for buct-20261126-21 (search strategy + evidence chain).

What it actually recomputes from the deliverable:

  * the database roster and the number of executable query blocks;
  * the time window, and whether every query block carries a written time limit
    (PY= / PUBYEAR / 年 BETWEEN);
  * boolean / proximity / phrase / truncation operators, counted inside the query
    code blocks and compared with the operator table the report prints;
  * the five included records A-E, each with a substantive inclusion reason;
  * the five exclusion records X1-X5, each with a substantive exclusion reason
    that cites its own standard;
  * that the fixture records are declared synthetic.

Standard library only.  Writes execution/results/checks.json in the factory
template schema so build.py can package the bundle unchanged.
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

DECL = "（示例，非真实文献）"
REQUIRED_PHRASES = ["构造数据", "不代表任何真实文献", "10.5555"]
OP_LABELS = {
    "布尔 AND": "AND",
    "布尔 OR": "OR",
    "布尔 NOT": "NOT",
    "位置算符 NEAR/n": "NEAR",
    "短语检索（双引号）": "phrase",
    "截词检索（*）": "trunc",
}


def read_text(path, default=""):
    p = Path(path)
    return p.read_text(encoding="utf-8") if p.exists() else default


def load_task():
    for p in (DATA / "task.json", ROOT / "task.json"):
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8"))
    return {}


def split_sections(text):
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


def cells_of(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


# ------------------------------------------------------------------ the model
def count_ops(block):
    return {
        "AND": len(re.findall(r"\bAND\b", block)),
        "OR": len(re.findall(r"\bOR\b", block)),
        "NOT": len(re.findall(r"\bNOT\b", block)),
        "NEAR": len(re.findall(r"\bNEAR/\d+\b|\bW/\d+\b", block)),
        "phrase": len(re.findall(r'"[^"\n]{2,}"', block)),
        "trunc": len(re.findall(r"[A-Za-z\u4e00-\u9fff]+\*", block)),
    }


def build_ctx(text):
    parts = split_sections(text)
    s1 = section(parts, "一、")
    s2 = section(parts, "二、")
    s3 = section(parts, "三、")
    s4 = section(parts, "四、")
    s5 = section(parts, "五、")

    raw_db = re.search(r"数据库：([^\n]+)", text)
    db_raw = raw_db.group(1) if raw_db else ""
    dbs = [re.sub(r"（[^）]*）\s*$", "", x).strip()
           for x in re.split(r"[、；;，,]", db_raw) if x.strip()]

    tr = re.search(r"时间范围：(\d{4}-\d{2}-\d{2})\s*至\s*(\d{4}-\d{2}-\d{2})", text)
    time_range = {"start": tr.group(1), "end": tr.group(2)} if tr else {}

    blocks = re.findall(r"```[A-Za-z]*\n(.*?)```", s2, flags=re.S)
    blocks = [b for b in blocks if b.strip()]
    block_time = []
    for b in blocks:
        block_time.append(bool(re.search(r"PY=|PUBYEAR|年\s*BETWEEN|时间=", b)))
    op_totals = {k: 0 for k in ("AND", "OR", "NOT", "NEAR", "phrase", "trunc")}
    for b in blocks:
        for k, v in count_ops(b).items():
            op_totals[k] += v

    op_table = {}
    for line in s2.splitlines():
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = cells_of(s)
        if len(cells) == 4 and cells[0] in OP_LABELS:
            m = re.match(r"^(\d+)$", cells[3])
            if m:
                op_table[OP_LABELS[cells[0]]] = int(m.group(1))

    inc_rows, exc_rows = [], []
    for line in s4.splitlines():
        s = line.strip()
        if re.match(r"^\| [A-E] \|", s):
            cells = cells_of(s)
            if len(cells) >= 5:
                inc_rows.append({"id": cells[0], "entry": cells[1],
                                 "reason": cells[3], "evidence": cells[4]})
    for line in s5.splitlines():
        s = line.strip()
        if re.match(r"^\| X\d \|", s):
            cells = cells_of(s)
            if len(cells) >= 5:
                exc_rows.append({"id": cells[0], "entry": cells[1],
                                 "stage": cells[2], "reason": cells[3],
                                 "standard": cells[4]})

    stated_inc = re.search(r"入选文献：(\d+) 篇", text)
    stated_exc = re.search(r"排除理由：(\d+) 条", text)

    return {
        "text": text, "s1": s1, "s2": s2, "s3": s3, "s4": s4, "s5": s5,
        "db_raw": db_raw, "dbs": dbs, "time_range": time_range,
        "blocks": blocks, "block_time": block_time, "op_totals": op_totals,
        "op_table": op_table, "inc_rows": inc_rows, "exc_rows": exc_rows,
        "stated_inc": int(stated_inc.group(1)) if stated_inc else None,
        "stated_exc": int(stated_exc.group(1)) if stated_exc else None,
    }


# ---------------------------------------------------------------- the checks
def chk_databases_ge2(ctx):
    dbs = ctx["dbs"]
    blocks = ctx["blocks"]
    named = [d for d in dbs if d and d in ctx["text"]]
    ok = (len(dbs) >= 2 and len(blocks) == len(dbs) and len(named) == len(dbs)
          and all(d in ctx["s1"] or d in ctx["s2"] for d in dbs))
    observed = "%d 个数据库（%s）+ %d 条检索式，名单与检索式数一致" % (
        len(dbs), "、".join(named) or "无", len(blocks))
    return ok, observed, {"databases": dbs, "blocks": len(blocks)}


def chk_time_range(ctx):
    tr = ctx["time_range"]
    n_ok = sum(1 for v in ctx["block_time"] if v)
    ok = bool(tr) and tr["start"] < tr["end"] and n_ok == len(ctx["blocks"]) and n_ok >= 2
    observed = "%s 至 %s；%d/%d 条检索式写全时间限定（PY= / PUBYEAR / 年 BETWEEN）" % (
        tr.get("start", "缺失"), tr.get("end", "缺失"), n_ok, len(ctx["blocks"]))
    return ok, observed, {"time_range": tr, "blocks_with_time": n_ok,
                          "blocks": len(ctx["blocks"])}


def chk_boolean_operators(ctx):
    ops = ctx["op_totals"]
    table = ctx["op_table"]
    used = [k for k, v in ops.items() if v > 0]
    core = [k for k in ("AND", "OR", "NOT") if ops.get(k, 0) > 0]
    match = [k for k in OP_LABELS.values()
             if table.get(k) == ops.get(k, 0)]
    ok = (len(core) == 3 and len(used) >= 3
          and len(table) == 6 and len(match) == 6)
    observed = "6 类算符：AND %d / OR %d / NOT %d / NEAR %d / 短语 %d / 截词 %d；清单表 %d/6 与实算一致" % (
        ops["AND"], ops["OR"], ops["NOT"], ops["NEAR"], ops["phrase"],
        ops["trunc"], len(match))
    return ok, observed, {"counts": ops, "distinct_types": len(used),
                          "core_present": core, "table": table,
                          "table_mismatch": [k for k in OP_LABELS.values()
                                             if table.get(k) != ops.get(k, 0)]}


def chk_five_included(ctx):
    rows = ctx["inc_rows"]
    ids = [r["id"] for r in rows]
    thin = [r["id"] for r in rows if len(r["reason"]) < 25]
    with_evidence = [r["id"] for r in rows if len(r["evidence"]) >= 8]
    ok = (len(rows) == 5 and ids == list("ABCDE") and not thin
          and len(with_evidence) == 5 and ctx["stated_inc"] == 5)
    observed = "%d 篇入选（%s）；入选理由 %d/5 条达标（≥25 字）；证据要素 %d/5 条" % (
        len(rows), "".join(ids) or "无", 5 - len(thin), len(with_evidence))
    return ok, observed, {"ids": ids, "thin_reasons": thin,
                          "with_evidence": with_evidence,
                          "stated": ctx["stated_inc"]}


def chk_exclusion_reasons(ctx):
    rows = ctx["exc_rows"]
    ids = [r["id"] for r in rows]
    bad = [r["id"] for r in rows
           if len(r["reason"]) < 10 or r["id"][1:] not in r["standard"]]
    ok = (len(rows) == 5 and ids == ["X1", "X2", "X3", "X4", "X5"]
          and not bad and ctx["stated_exc"] == 5)
    observed = "%d 条排除记录（%s）；排除理由 %d/5 条达标（≥10 字且对应 X1–X5）" % (
        len(rows), "、".join(ids) or "无", 5 - len(bad))
    return ok, observed, {"ids": ids, "bad": bad, "stated": ctx["stated_exc"]}


def chk_fixture_declared(ctx):
    text = ctx["text"]
    decl = text.count(DECL)
    missing = [s for s in REQUIRED_PHRASES if s not in text]
    ok = decl >= 3 and not missing
    observed = "%d 处“示例，非真实文献”声明（需 ≥3），必备表述 %d/%d%s" % (
        decl, len(REQUIRED_PHRASES) - len(missing), len(REQUIRED_PHRASES),
        "" if not missing else "，缺：" + "、".join(missing))
    return ok, observed, {"decl_count": decl, "missing": missing}


CHECKS = {
    "databases_ge2": chk_databases_ge2,
    "time_range": chk_time_range,
    "boolean_operators": chk_boolean_operators,
    "five_included": chk_five_included,
    "exclusion_reasons": chk_exclusion_reasons,
    "fixture_declared": chk_fixture_declared,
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
    print("parsed    : %d databases, %d query blocks, %d included, %d excluded"
          % (len(ctx["dbs"]), len(ctx["blocks"]), len(ctx["inc_rows"]),
             len(ctx["exc_rows"])))
    print("")

    results = []
    for chk in task.get("checks", []):
        fn = CHECKS.get(chk["id"])
        if fn is None:
            raise SystemExit("no implementation for check: %s" % chk["id"])
        ok, observed, detail = fn(ctx)
        results.append({"id": chk["id"], "description": chk.get("description", ""),
                        "pass": ok, "observed": observed, "detail": detail})
        print("[%d/%d] %-20s %s  observed: %s" % (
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
