#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_example.py — 一键跑通示例并自检（冒烟测试 + 回归测试）。

做三件事：
  1. 对 examples/input/materials 建证据索引 -> examples/work/evidence_index.json
  2. 审计「带缺陷草稿」examples/work/draft.json -> 必须 FAIL，且必须报出规定的 5 类问题
  3. 审计「已修稿」examples/work/draft_fixed.json -> 必须 PASS（0 阻塞）

用法：
    python3 scripts/run_example.py [--keep]
退出码 0 = 全部断言通过；1 = 有断言失败。

注意：示例材料是造数，只验证脚本行为，不构成任何真实案例结果。
"""

import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
EX = ROOT / "examples"
PY = sys.executable
ENV = dict(os.environ, PYTHONIOENCODING="utf-8")

EXPECTED_DRAFT_CODES = {
    "novel_number",           # 材料里没有的数字
    "stat_word_without_stat", # 说了「显著」但没有统计证据
    "strength_exceeds_evidence",  # claim 强度超过证据上限
    "word_unsupported",       # 强度词超过证据上限
    "generic_limitation",     # 限制段是套话
}


def run(args):
    p = subprocess.run([PY] + args, cwd=str(ROOT), env=ENV,
                       capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def main():
    checks = []

    def check(name, ok, detail=""):
        checks.append((name, bool(ok), detail))
        print("%-46s %s %s" % (name, "OK " if ok else "FAIL", detail))

    index_path = EX / "work" / "evidence_index.json"
    # 用相对路径，索引里就不会写死某台机器的绝对路径（示例可移植）
    code, out = run(["scripts/build_evidence_index.py",
                     "--materials", "examples/input/materials",
                     "--out", "examples/work/evidence_index.json"])
    check("build_evidence_index 退出码 0", code == 0, "" if code == 0 else out[-300:])
    index = json.loads(index_path.read_text(encoding="utf-8")) if index_path.exists() else {}
    check("索引找到 3 份材料", len(index.get("materials", [])) == 3,
          "got %d" % len(index.get("materials", [])))
    check("索引锚定了 18.6", "18.6" in set(index.get("number_set", [])))
    check("索引识别到 Table 1", any(f.get("label") == "Table 1"
                                for f in index.get("figures_tables", [])))

    draft_out = EX / "output" / "audit_report.json"
    code, out = run(["scripts/claim_audit.py",
                     "--draft", str(EX / "work" / "draft.json"),
                     "--index", str(index_path),
                     "--out", str(draft_out)])
    report = json.loads(draft_out.read_text(encoding="utf-8")) if draft_out.exists() else {}
    codes = {f["code"] for f in report.get("findings", [])}
    check("草稿被判 FAIL（退出码 1）", code == 1, "exit=%s" % code)
    missing = EXPECTED_DRAFT_CODES - codes
    check("草稿报出全部 5 类问题", not missing, "missing=%s" % sorted(missing))
    check("草稿有阻塞项", report.get("summary", {}).get("blocking", 0) > 0)
    check("草稿的 37.2 归为 novel_number",
          any(f["code"] == "novel_number" and f["where"].get("value") == "37.2"
              for f in report.get("findings", [])))
    check("草稿的 C3 被标为超出证据上限",
          any(f["code"] == "strength_exceeds_evidence"
              and f["where"].get("claim_id") == "C3"
              for f in report.get("findings", [])))
    check("草稿带 coverage 矩阵", len(report.get("coverage", [])) == 5)

    fixed_out = EX / "output" / "audit_report_fixed.json"
    code, out = run(["scripts/claim_audit.py",
                     "--draft", str(EX / "work" / "draft_fixed.json"),
                     "--index", str(index_path),
                     "--out", str(fixed_out)])
    fixed = json.loads(fixed_out.read_text(encoding="utf-8")) if fixed_out.exists() else {}
    check("修稿被判 PASS（退出码 0）", code == 0, "exit=%s" % code)
    check("修稿 0 阻塞", fixed.get("summary", {}).get("blocking", 1) == 0,
          "blocking=%s" % fixed.get("summary", {}).get("blocking"))
    check("修稿数字全部可锚定", fixed.get("numeric", {}).get("novel", 1) == 0,
          "novel=%s" % fixed.get("numeric", {}).get("novel"))
    check("修稿 0 个强度越界 claim",
          fixed.get("summary", {}).get("claims_beyond_evidence", 1) == 0)

    # 交付形状本身也要能过自己的审计（result.sample.json 是 result.json 的字段形状）
    code, out = run(["scripts/claim_audit.py",
                     "--draft", str(EX / "output" / "result.sample.json"),
                     "--index", str(index_path)])
    check("result.sample.json 通过自身审计", code == 0, "exit=%s" % code)

    # 缺文件必须 exit 2，而不是崩栈
    code, out = run(["scripts/claim_audit.py", "--draft", str(EX / "work" / "no-such.json")])
    check("缺文件时退出码 2 且提示清楚", code == 2 and "not found" in out)

    failed = [c for c in checks if not c[1]]
    print("\n%d checks, %d failed" % (len(checks), len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
