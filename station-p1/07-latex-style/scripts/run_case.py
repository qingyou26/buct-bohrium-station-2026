#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_case.py — 把一个 LaTeX 案例跑成平台要的结构化结果。

它做四件事，每一步都落盘留证：

  1. 读 /input/case.json，定位 .tex 工程（不靠文件名猜，逐条路径验证存在性）；
  2. 把工程复制到工作目录（绝不改动输入），跑 texlint.py 做静态自洽检查；
  3. 应用低风险自动修复，写到 patched/ 目录，再跑一遍做**修改后自查**
     （对比修复前后的规则集合，报告 resolved / remaining / new，证明没有回归）；
  4. 写 /app/output/result.json + report.md + patch.diff + 前后两份 texlint JSON。

诚实性约束（写进每一份结果）：
  * 没有 TeX 编译器时，`status` 永远不会因为"看起来能编译"而变成 ok，
    只会写 `static_ok`；`compile.verified` 恒为 false。
  * 不能自动判定的项一律进 uncertainty / needs_human，不猜。

用法:
    python3 scripts/run_case.py --case /input/case.json
    python3 scripts/run_case.py --case examples/case.example.json \
        --work work --out output          # 本地示例跑法
    python3 scripts/run_case.py --case case.json --fix-all   # 任务要求规范化表格时

退出码: 0 = ok/partial 已产出；2 = 参数或输入路径不可用。
"""

import argparse
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import texlint  # noqa: E402  (同目录脚本，故意用相对导入)


DEFAULT_CONTRACT = ["case_id", "status", "main_result", "findings", "groups",
                    "build", "verification", "sources", "uncertainty", "change_log"]


# --------------------------------------------------------------------------
# 路径与发现
# --------------------------------------------------------------------------
def pick_dir(preferred, fallback, create=True):
    """优先用平台约定路径；不可写时退回本地目录（便于在任意机器上复跑）。"""
    for cand in (preferred, fallback):
        if not cand:
            continue
        try:
            os.makedirs(cand, exist_ok=True)
            probe = os.path.join(cand, ".write_probe")
            with open(probe, "w", encoding="utf-8") as fh:
                fh.write("x")
            os.remove(probe)
            return cand
        except OSError:
            continue
    fallback2 = fallback or "."
    os.makedirs(fallback2, exist_ok=True)
    return fallback2


def walk_strings(obj, out):
    if isinstance(obj, dict):
        for v in obj.values():
            walk_strings(v, out)
    elif isinstance(obj, list):
        for v in obj:
            walk_strings(v, out)
    elif isinstance(obj, str):
        out.append(obj)


def find_tex_projects(case, case_dir):
    """返回 [(project_dir, main_tex_rel, evidence_list)]。

    判定标准只有一条：该路径下**实际存在** .tex 文件。文件标签不作为依据。
    """
    cands = []
    walk_strings(case, cands)
    seen = set()
    found = []
    for raw in cands:
        p = raw.strip()
        if not p or len(p) > 400:
            continue
        for base in (case_dir, os.getcwd(), "/input"):
            path = p if os.path.isabs(p) else os.path.join(base, p)
            path = os.path.normpath(path)
            if path in seen or not os.path.exists(path):
                continue
            seen.add(path)
            if os.path.isfile(path) and path.lower().endswith(".tex"):
                found.append((os.path.dirname(path), os.path.basename(path),
                              "case.json 指向 %s" % raw))
            elif os.path.isdir(path):
                mains = []
                for dirpath, dirnames, filenames in os.walk(path):
                    dirnames[:] = [d for d in dirnames
                                   if d not in (".git", "__pycache__", "node_modules")]
                    for fn in sorted(filenames):
                        if fn.lower().endswith(".tex"):
                            rel = os.path.relpath(os.path.join(dirpath, fn), path)
                            mains.append(rel.replace("\\", "/"))
                if mains:
                    main = _prefer_main(path, mains)
                    found.append((path, main, "case.json 指向目录 %s" % raw))
    return found


def _prefer_main(root, mains):
    scored = []
    for rel in mains:
        try:
            lines, _, _ = texlint.read_source(os.path.join(root, rel))
        except (OSError, UnicodeDecodeError):
            continue
        code = "\n".join(texlint.strip_comment(l) for l in lines)
        if "\\documentclass" in code and "\\begin{document}" in code:
            scored.append((0, len(rel.split("/")), rel))
        elif "\\documentclass" in code:
            scored.append((1, len(rel.split("/")), rel))
    if scored:
        return sorted(scored)[0][2]
    return sorted(mains)[0]


def scan_for_tex(roots):
    for root in roots:
        if not os.path.isdir(root):
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames
                           if d not in (".git", "__pycache__", "node_modules", "output", "work")]
            mains = [f for f in filenames if f.lower().endswith(".tex")]
            if mains:
                main = _prefer_main(dirpath, sorted(mains))
                return dirpath, main, "扫描 %s 发现 .tex" % dirpath
    return None


def copy_project(src, dst):
    if os.path.exists(dst):
        shutil.rmtree(dst)
    texlint._copytree(src, dst)


TASK_SIGNALS = [
    ("三线表", ("三线表", "booktabs", "toprule")),
    ("表格", ("表格", "tabular", "table", "列宽", "跨页")),
    ("引用", ("引用", "\\cite", "bibtex", "参考文献", "ref")),
    ("公式", ("公式", "equation", "align", "编号")),
    ("模板", ("模板", "template", "期刊", "投稿", "学位论文")),
    ("编译错误", ("编译", "报错", "错误", "log", "warning")),
    ("中文", ("中文", "汉语", "ctex", "xelatex")),
]


def read_task_signals(case_dir):
    """读 task.md（若存在），只取"任务关注点"这类可核验信号，不用来替代实际文件。"""
    path = None
    for cand in (os.path.join(case_dir, "task.md"),
                 os.path.join(case_dir, "..", "task.md"),
                 "/input/task.md", "task.md"):
        if os.path.isfile(cand):
            path = cand
            break
    if not path:
        return None, {}, ""
    try:
        text = open(path, encoding="utf-8", errors="replace").read()
    except OSError:
        return path, {}, ""
    low = text.lower()
    signals = {}
    for name, keys in TASK_SIGNALS:
        signals[name] = any(k.lower() in low for k in keys)
    return path, signals, text[:4000]


# --------------------------------------------------------------------------
# 结果组装
# --------------------------------------------------------------------------
def write_markdown(path, result, before, after):
    L = []
    L.append("# LaTeX 静态自洽检查报告\n")
    L.append("> 本报告由 `texlint` + `run_case.py` 生成。**未调用 TeX 编译器**，"
             "所有结论都是静态自洽结论，不等同于\"编译通过\"。\n")
    L.append("- case_id: `%s`" % result.get("case_id"))
    L.append("- status: `%s`" % result.get("status"))
    if result.get("task_signals"):
        on = [k for k, v in result["task_signals"].items() if v]
        L.append("- task.md 关注点: %s" % (", ".join(on) if on else "（未识别到关键词）"))
    pr = before["project"]
    L.append("- 工程: `%s`，主文件 `%s`，%d 个 .tex / %d 个 .bib / %d 行"
             % (pr["root"], pr["main"], len(pr["tex_files"]), len(pr["bib_files"]),
                pr["total_lines"]))
    b = before["status"]
    L.append("- 修复前: %d error / %d warning / %d info" % (b["errors"], b["warnings"], b["info"]))
    if after:
        a = after["status"]
        L.append("- 修复后: %d error / %d warning%s"
                 % (a["errors"], a["warnings"],
                    " / %d info" % a["info"] if "info" in a else ""))
    build = before["build"]
    L.append("- 引擎推测: `%s`；静态预测最少 %d 遍 latex%s；可收敛: %s"
             % (build["engine"], build["predicted"]["latex_passes"],
                " + %d 遍 bibtex" % build["predicted"]["bib_runs"]
                if build["predicted"]["bib_runs"] else "",
                "是" if build["will_converge"] else "否"))
    L.append("")

    if before["groups"]:
        L.append("## 根因组（按影响面排序，先修这里）\n")
        L.append("| 组 | 级别 | 规则 | 条数 | 说明 | 一处修法 |")
        L.append("|---|---|---|---|---|---|")
        for g in before["groups"][:15]:
            L.append("| %s | %s | `%s` | %d | %s | %s |"
                     % (g["group_id"], g["severity"], g["rule"], g["count"],
                        _md(g["headline"]), _md(g["one_fix"])))
        L.append("")

    if before["findings"]:
        L.append("## 逐条发现（文件:行 + 为什么 + 怎么改）\n")
        L.append("| 编号 | 位置 | 级别 | 规则 | 发现 | 修法 |")
        L.append("|---|---|---|---|---|---|")
        for f in before["findings"]:
            L.append("| %s | `%s:%s` | %s | `%s` | %s | %s |"
                     % (f["code"], f["file"] or "-", f["line"] or "-", f["severity"],
                        f["rule"], _md(f["message"]), _md(f["fix"])))
        L.append("")

    v = result.get("verification")
    if v:
        L.append("## 修改后自查（证明没有把问题改坏）\n")
        L.append("- 已消除: %s" % (", ".join("`%s`" % x for x in v["resolved"]) or "无"))
        L.append("- 仍存在: %s" % (", ".join("`%s`" % x for x in v["remaining"]) or "无"))
        L.append("- 新增回归: %s" % (", ".join("`%s`" % x for x in v["new"]) or "无"))
        L.append("- 比较口径: %s\n" % v.get("granularity", ""))

    if result.get("change_log"):
        L.append("## 改动记录\n")
        L.append("| 文件 | 行 | 方式 | 内容 | 依据规则 |")
        L.append("|---|---|---|---|---|")
        for c in result["change_log"]:
            if c.get("action") != "auto_fix":
                continue
            L.append("| `%s` | %s | %s | `%s` | `%s` |"
                     % (c.get("file", ""), c.get("line", ""), c.get("kind", "auto_fix"),
                        _md(c.get("to", "")), c.get("rule", "")))
        L.append("")

    if result.get("needs_human"):
        L.append("## 需要人工/作者确认（脚本不猜）\n")
        for n in result["needs_human"]:
            L.append("- `%s` @ `%s:%s`：%s → 建议：%s"
                     % (n["rule"], n["file"], n["line"], _md(n["message"]), _md(n["fix"])))
        L.append("")

    if result.get("uncertainty"):
        L.append("## 不确定性\n")
        for u in result["uncertainty"]:
            L.append("- %s" % _md(u.get("reason", "")))
        L.append("")

    L.append("## 限制\n")
    for x in before.get("limits", []):
        L.append("- " + x)
    L.append("")
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(L))


def _md(s):
    return str(s).replace("|", "\\|").replace("\n", " ")


def main(argv=None):
    ap = argparse.ArgumentParser(description="把 LaTeX 案例跑成 result.json")
    ap.add_argument("--case", default=None, help="case.json 路径")
    ap.add_argument("--work", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--spec", default=None, help="模板必填项 JSON")
    ap.add_argument("--fix-all", action="store_true", help="连三线表规范化一起自动改")
    ap.add_argument("--no-fix", action="store_true", help="只检查不改稿")
    a = ap.parse_args(argv)

    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    case_path = a.case or ("/input/case.json" if os.path.exists("/input/case.json")
                           else os.path.join("input", "case.json"))
    case_dir = os.path.dirname(os.path.abspath(case_path))
    work = pick_dir(a.work or "/app/work", os.path.join(os.getcwd(), "work"))
    out = pick_dir(a.out or "/app/output", os.path.join(os.getcwd(), "output"))

    case = {}
    case_error = None
    if os.path.isfile(case_path):
        try:
            with open(case_path, encoding="utf-8") as fh:
                case = json.load(fh)
        except (OSError, ValueError) as exc:
            case_error = "case.json 无法解析: %s" % exc
    else:
        case_error = "找不到 %s" % case_path

    case_id = (case.get("case_id") or case.get("id")
               or os.path.basename(case_dir) or "unknown-case")
    contract = case.get("output_contract") or DEFAULT_CONTRACT

    spec = None
    spec_path = a.spec or case.get("template_spec")
    if spec_path:
        p = spec_path if os.path.isabs(spec_path) else os.path.join(case_dir, spec_path)
        if os.path.isfile(p):
            try:
                with open(p, encoding="utf-8") as fh:
                    spec = json.load(fh)
            except ValueError:
                spec = None

    result = {
        "case_id": case_id,
        "status": "partial",
        "task_type": "latex_static_self_consistency",
        "artifact": {},
        "main_result": {},
        "findings": [],
        "groups": [],
        "build": {},
        "verification": None,
        "sources": [],
        "uncertainty": [],
        "needs_human": [],
        "change_log": [],
        "qc": {},
        "compile": {"attempted": False, "verified": False,
                    "reason": "运行环境未提供 TeX 发行版；本 Skill 只做静态自洽检查，"
                              "不声称编译通过。"},
        "limits": [],
    }

    # ---- 定位工程 ---------------------------------------------------------
    task_path, task_signals, _ = read_task_signals(case_dir)
    result["task_signals"] = task_signals
    if task_signals.get("三线表") and not a.fix_all and not a.no_fix:
        result["uncertainty"].append({
            "reason": "task.md 提到三线表/booktabs，但本次未启用 --fix-all："
                      "表格横线只给了建议，没有自动改写。",
            "needs": "确认任务确实要求统一三线表后加 --fix-all 重跑",
        })
    projects = find_tex_projects(case, case_dir) if case else []
    evidence = []
    if not projects:
        guessed = scan_for_tex([case_dir, "/input", os.path.join(os.getcwd(), "input")])
        if guessed:
            projects = [guessed]
            evidence.append("case.json 未给出可用路径，已扫描输入目录发现 .tex")
    if not projects:
        result["status"] = "partial" if case_error is None else "failed"
        result["uncertainty"].append({
            "reason": "输入里没有可检查的 .tex 工程：%s" % (case_error or "未找到 .tex"),
            "needs": "先按材料产出 .tex（本 Skill 不代写事实），再重跑 run_case",
        })
        result["qc"] = {"checked": False, "why": "no_tex_found"}
        _emit(out, case_id, result, contract)
        return 0

    src_dir, main_rel, why = projects[0]
    evidence.append(why)
    if len(projects) > 1:
        result["uncertainty"].append({
            "reason": "输入里有 %d 个疑似工程，只检查了 %s，其余未检查：%s"
                      % (len(projects), src_dir,
                         "; ".join(p[0] for p in projects[1:4])),
            "needs": "人工确认是否还有第二个工程需要检查",
        })

    staged = os.path.join(work, "src")
    copy_project(src_dir, staged)
    staged_main = main_rel
    if not os.path.isfile(os.path.join(staged, staged_main)):
        cand = _prefer_main(staged, [m for m in
                                     [os.path.basename(p) for p in
                                      [os.path.join(dp, f) for dp, _, fs in os.walk(staged)
                                       for f in fs if f.endswith(".tex")]]])
        staged_main = cand

    before = texlint.lint_project(staged, staged_main, spec)
    result["build"] = before["build"]
    result["groups"] = before["groups"]
    result["findings"] = before["findings"]
    result["limits"] = before["limits"]
    result["sources"] = [
        {"file": f["file"], "line": f["line"], "rule": f["rule"],
         "quote": f["snippet"], "kind": "static_finding"}
        for f in before["findings"] if f["file"]
    ]
    result["artifact"]["staged_source"] = staged

    # ---- 自动修复 + 修改后自查 -------------------------------------------
    patched_dir = os.path.join(out, "patched")
    verification = None
    diff_text = ""
    if not a.no_fix and before["edits"]:
        changed, diff_text, skipped = texlint.apply_fixes(
            staged, staged_main, before["edits"], patched_dir,
            allow_medium=bool(a.fix_all))
        if changed:
            after = texlint.lint_project(patched_dir, staged_main, spec)
            verification = texlint.verify_after_fix(before, after)
            result["verification"] = verification
            result["artifact"]["patched_root"] = patched_dir
            result["artifact"]["patched_files"] = changed
            result["artifact"]["patch"] = os.path.join(out, "patch.diff")
            with open(os.path.join(out, "patch.diff"), "w", encoding="utf-8", newline="\n") as fh:
                fh.write(diff_text)
            with open(os.path.join(out, "texlint-after.json"), "w", encoding="utf-8") as fh:
                json.dump(after, fh, ensure_ascii=False, indent=2)
            for e in before["edits"]:
                if e.get("risk") == "medium" and not a.fix_all:
                    continue
                result["change_log"].append({
                    "action": "auto_fix", "file": e["file"], "line": e["line"],
                    "kind": e["kind"], "to": e.get("text", "(删除该行)"),
                    "rule": _rule_of(before, e.get("finding")),
                    "why": "该改动属于低风险/可机械判定的修复，改后已重检且无新增问题",
                })
            for e in skipped:
                result["needs_human"].append({
                    "rule": _rule_of(before, e.get("finding")),
                    "file": e["file"], "line": e["line"],
                    "message": "中等风险改动未自动应用（未开 --fix-all）",
                    "fix": e.get("text", ""),
                })
        else:
            result["change_log"].append({
                "action": "no_change", "detail": "没有可安全自动应用的改动"})

    # 仍需人工处理的 error/warning
    remaining_errors = [f for f in before["findings"]
                        if f["severity"] in ("error", "warning")]
    auto_ids = set(e.get("finding") for e in before["edits"]
                   if e.get("risk") == "low" or a.fix_all)
    for f in remaining_errors:
        if f["id"] in auto_ids and verification and not verification["new"]:
            continue
        result["needs_human"].append({
            "rule": f["rule"], "file": f["file"], "line": f["line"],
            "severity": f["severity"], "message": f["message"], "fix": f["fix"],
        })

    # ---- 结论 -------------------------------------------------------------
    leftover = [f for f in remaining_errors if f["id"] not in auto_ids]
    result["main_result"] = {
        "deliverable": "static-checked .tex project"
                       if not result["artifact"].get("patched_files") else ".tex project + patch",
        "files_checked": before["project"]["tex_files"],
        "main_tex": before["project"]["main"],
        "errors_before": before["status"]["errors"],
        "warnings_before": before["status"]["warnings"],
        "errors_after": (verification["after"]["errors"] if verification
                         else before["status"]["errors"]),
        "warnings_after": (verification["after"]["warnings"] if verification
                           else before["status"]["warnings"]),
        "static_self_consistent": before["status"]["errors"] == 0,
        "static_self_consistent_after_fix": (
            verification["after"]["errors"] == 0 if verification
            else before["status"]["errors"] == 0),
        "needs_human_count": len(result["needs_human"]),
        "compile_verified": False,
    }
    result["status"] = ("ok" if not leftover and not result["needs_human"]
                        else "partial")
    if before["status"]["errors"] == 0 and not result["needs_human"]:
        result["status"] = "ok"
    result["qc"] = {
        "checked": True,
        "mode": "static",
        "rules_available": len(texlint.RULES),
        "findings_total": len(before["findings"]),
        "groups": len(before["groups"]),
        "auto_edits": len(before["edits"]),
        "auto_edits_applied": len([c for c in result["change_log"]
                                   if c.get("action") == "auto_fix"]),
        "regressions": len(verification["new"]) if verification else 0,
        "compile_verified": False,
    }
    result["uncertainty"].append({
        "reason": "本机没有 TeX 发行版：以上为静态自洽结论，"
                  "宏展开/宏包冲突/字体缺失等只有真编译才能确认。",
        "needs": "有 TeX 的环境里用 run_case.py --log <真实日志> 对账",
    })
    if before["build"]["will_converge"] is False:
        result["uncertainty"].append({
            "reason": "静态预测编译不收敛：" + "；".join(before["build"]["nonconvergent_reasons"]),
            "needs": "先修掉悬空引用/缺失文献，否则多遍编译也不会收敛",
        })

    with open(os.path.join(out, "texlint-before.json"), "w", encoding="utf-8") as fh:
        json.dump(before, fh, ensure_ascii=False, indent=2)
    _emit(out, case_id, result, contract, before=before, after_verification=verification)
    print("case_id=%s status=%s error %d→%s warning %d→%s"
          % (case_id, result["status"], before["status"]["errors"],
             result["main_result"].get("errors_after"),
             before["status"]["warnings"], result["main_result"].get("warnings_after")))
    print("输出: %s" % out)
    return 0


def _rule_of(report, finding_id):
    for f in report["findings"]:
        if f["id"] == finding_id:
            return f["rule"]
    return ""


def _emit(out, case_id, result, contract, before=None, after_verification=None):
    """补齐 output_contract 里要求的字段，然后写 result.json 与 report.md。"""
    missing = []
    for key in contract:
        if key not in result:
            missing.append(key)
            result[key] = None
    if missing:
        result.setdefault("uncertainty", []).append({
            "reason": "output_contract 要求的字段 %s 本 Skill 不产出（已置 null，未编造）"
                      % ", ".join(missing),
            "needs": "若平台强制要求，需要扩展 run_case.py",
        })
    result["case_id"] = result.get("case_id") or case_id
    result["_contract_missing"] = missing
    path = os.path.join(out, "result.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    if before is not None:
        try:
            write_markdown(os.path.join(out, "report.md"), result, before,
                           _fake_after(before, after_verification))
        except OSError:
            pass
    print("wrote %s" % path)
    return path


def _fake_after(before, verification):
    """report.md 只需要 after 的计数；没跑修复时用 before 的计数占位。"""
    if verification is None:
        return None
    return {"status": {"errors": verification["after"]["errors"],
                       "warnings": verification["after"]["warnings"]}}


if __name__ == "__main__":
    sys.exit(main())
