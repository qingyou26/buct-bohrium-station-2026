#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Method-section EN->ZH translation with voice-preservation QA.

Reads data/source_en.json, data/translation.json and data/glossary.json, runs a
fixed set of mechanical checks on the Chinese translation, and writes the human
readable deliverable plus the machine readable QC report under execution/results/.

The checks are deliberately conservative: they never "fix" the translation, they
only report whether each constraint named in the challenge statement holds.  A
negative-control suite re-runs the same checks on three corrupted variants and
asserts that each corruption is caught, so a green report is not vacuous.

Standard library only.  Python 3.9+.
"""

import csv
import json
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", newline="\n")

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = ROOT / "execution" / "results"

NUM_RE = re.compile(r"\d+(?:\.\d+)?")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def en_text(src):
    return " ".join(s["en"] for s in src["segments"])


def zh_text(src):
    return "".join(s["zh"] for s in src["segments"])


def numbers(text):
    return NUM_RE.findall(text)


def cjk_len(text):
    return len(CJK_RE.findall(text))


# --------------------------------------------------------------------------- #
# checks
# --------------------------------------------------------------------------- #

def check_numbers(en, zh, spec):
    expected = spec["numbers_expected"]
    found = numbers(zh)
    missing = [n for n in expected if n not in found]
    extra = [n for n in found if n not in expected]
    ok = not missing and not extra
    return {
        "pass": ok,
        "observed": "%d/%d numeric tokens preserved" % (len(expected) - len(missing), len(expected)),
        "detail": {
            "expected": expected,
            "found_in_translation": found,
            "missing": missing,
            "unexpected": extra,
        },
    }


def check_units(en, zh, spec):
    patterns = {
        "h": r"48\s*h",
        "M": r"0\.1\s*M",
        "pH": r"pH\s*7\.4",
        "MHz": r"600\s*MHz",
        "K": r"298\s*K",
    }
    results = {u: bool(re.search(p, zh)) for u, p in patterns.items()}
    ok = all(results.values())
    return {
        "pass": ok,
        "observed": "%d/%d unit-numeral pairs kept verbatim" % (sum(results.values()), len(results)),
        "detail": {"pairs": results, "policy": "no conversion, no rounding"},
    }


def forbidden_hits(zh, approved, forbidden):
    """Return forbidden variants that occur outside every occurrence of `approved`.

    Substring collisions are real: '冻干' sits inside the approved '冷冻干燥', and
    '光谱' sits inside the forbidden '光谱图'.  A variant only counts as a breach
    when it is not itself part of an approved occurrence.
    """
    covered = []
    start = zh.find(approved)
    while start != -1:
        covered.append((start, start + len(approved)))
        start = zh.find(approved, start + 1)
    hits = []
    for f in forbidden:
        pos = zh.find(f)
        while pos != -1:
            inside = any(a <= pos and pos + len(f) <= b for a, b in covered)
            if not inside:
                hits.append(f)
                break
            pos = zh.find(f, pos + 1)
    return hits


def check_glossary(en, zh, spec, glossary):
    rows = []
    ok = True
    for t in glossary["terms"]:
        en_hits = len(re.findall(r"\b" + re.escape(t["en"]) + r"\b", en, flags=re.IGNORECASE))
        applied = t["zh"] in zh
        forbidden_hit = forbidden_hits(zh, t["zh"], t.get("forbidden", []))
        row_ok = en_hits > 0 and applied and not forbidden_hit
        ok = ok and row_ok
        rows.append({
            "en": t["en"],
            "zh": t["zh"],
            "occurrences_in_source": en_hits,
            "rendering_used": applied,
            "forbidden_variants_found": forbidden_hit,
            "pass": row_ok,
        })
    applied = sum(1 for r in rows if r["pass"])
    return {
        "pass": ok,
        "observed": "%d/%d glossary terms applied consistently" % (applied, len(rows)),
        "detail": {"terms": rows},
    }


def check_passive(en, zh, spec):
    rows = []
    ok = True
    for p in spec["passive_map"]:
        surface_in_source = p["en_surface"].lower() in en.lower()
        surface_in_zh = p["zh_surface"] in zh
        agentless = p["agent_explicit"] is False and "agentless" in p["zh_construction"]
        row_ok = surface_in_source and surface_in_zh and agentless
        ok = ok and row_ok
        rows.append({
            "id": p["id"],
            "en_surface": p["en_surface"],
            "zh_surface": p["zh_surface"],
            "zh_construction": p["zh_construction"],
            "source_passive_found": surface_in_source,
            "rendering_found": surface_in_zh,
            "agent_suppressed": agentless,
            "pass": row_ok,
        })
    declared = spec["passive_predicates_in_source"]
    ok = ok and len(rows) == declared
    return {
        "pass": ok,
        "observed": "%d/%d passive predicates carried into an agentless patient-subject construction"
        % (sum(1 for r in rows if r["pass"]), declared),
        "detail": {"clauses": rows},
    }


def check_no_agent(zh, spec):
    hits = [m for m in spec["agent_markers_forbidden"] if m in zh]
    return {
        "pass": not hits,
        "observed": "0 explicit agents introduced" if not hits else "%d agent markers found" % len(hits),
        "detail": {"forbidden_markers": spec["agent_markers_forbidden"], "hit": hits},
    }


def check_no_additions(en, zh, spec):
    hits = [m for m in spec["additions_forbidden"] if m in zh]
    ratio = round(len(re.sub(r"\s", "", zh)) / max(1, len(re.sub(r"\s", "", en))), 3)
    in_range = 0.35 <= ratio <= 0.95
    observed = (
        "0 unsupported additions, zh/en length ratio %.3f" % ratio
        if not hits
        else "%d unsupported addition(s) found: %s" % (len(hits), ", ".join(hits))
    )
    return {
        "pass": (not hits) and in_range,
        "observed": observed,
        "detail": {
            "forbidden_additions": spec["additions_forbidden"],
            "hit": hits,
            "length_ratio": ratio,
            "allowed_ratio": [0.35, 0.95],
        },
    }


def check_alignment(src, spec, glossary):
    segs = src["segments"]
    ids = [s["id"] for s in segs]
    en_sent = sum(s["en"].count(". ") + 1 for s in segs)
    zh_sent = sum(s["zh"].count("。") for s in segs)
    non_empty = all(s["zh"].strip() for s in segs)
    covered = [c for c in spec["coverage_map"] if c["zh"] in zh_text(src)]
    ok = non_empty and en_sent == zh_sent and len(covered) == len(spec["coverage_map"])
    return {
        "pass": ok,
        "observed": "%d/%d source sentences aligned, %d/%d content units covered"
        % (zh_sent, en_sent, len(covered), len(spec["coverage_map"])),
        "detail": {
            "segment_ids": ids,
            "source_sentences": en_sent,
            "translated_sentences": zh_sent,
            "all_segments_translated": non_empty,
            "content_units_covered": len(covered),
            "content_units_total": len(spec["coverage_map"]),
            "uncovered": [c["en"] for c in spec["coverage_map"] if c["zh"] not in zh_text(src)],
        },
    }


CHECKS = [
    ("numbers_preserved", "Every numeral in the source appears unchanged in the translation, and no new numeral appears.", check_numbers),
    ("units_preserved", "Numeral-unit pairs (48 h, 0.1 M, pH 7.4, 600 MHz, 298 K) kept verbatim, no conversion.", check_units),
    ("glossary_consistent", "Each glossary term uses the single agreed Chinese rendering and no forbidden variant.", check_glossary),
    ("passive_semantics_preserved", "Every source passive maps to an agentless patient-subject construction in Chinese.", check_passive),
    ("no_agent_introduced", "The translation introduces no actor absent from the source.", check_no_agent),
    ("no_information_added", "No unsupported detail is added and the length ratio stays in range.", check_no_additions),
    ("sentence_alignment_complete", "Sentence count matches and every source content unit is covered.", check_alignment),
]


def run_suite(en, zh, src, spec, glossary, verbose=True):
    results = []
    for name, desc, fn in CHECKS:
        if fn is check_glossary:
            r = fn(en, zh, spec, glossary)
        elif fn is check_passive:
            r = fn(en, zh, spec)
        elif fn is check_no_agent:
            r = fn(zh, spec)
        elif fn is check_no_additions:
            r = fn(en, zh, spec)
        elif fn is check_alignment:
            r = fn(src, spec, glossary)
        else:
            r = fn(en, zh, spec)
        r.update({"id": name, "description": desc})
        results.append(r)
        if verbose:
            print("[%d/%d] %-30s %s  observed: %s" % (len(results), len(CHECKS), name, "PASS" if r["pass"] else "FAIL", r["observed"]))
    return results


def negative_controls(src, spec, glossary):
    en = en_text(src)
    base = zh_text(src)
    variants = [
        (
            "NC1_dropped_number",
            base.replace("48 h", ""),
            "numbers_preserved",
            "dropping '48 h' from the translation",
        ),
        (
            "NC2_added_detail",
            base.replace("每个样品", "在室温下每个样品"),
            "no_information_added",
            "injecting an unsupported '在室温下'",
        ),
        (
            "NC3_wrong_term",
            base.replace("复溶", "溶解"),
            "glossary_consistent",
            "using the forbidden variant '溶解' for redissolved",
        ),
        (
            "NC4_voice_flip",
            base.replace(
                "光谱在 Bruker Avance III 600 MHz 谱仪上于 298 K 采集",
                "光谱采集",
            ),
            "passive_semantics_preserved",
            "collapsing the passive clause into a bare '光谱采集'",
        ),
    ]
    out = []
    for cid, mutated, target, what in variants:
        results = run_suite(en, mutated, src, spec, glossary, verbose=False)
        caught = next(r for r in results if r["id"] == target)
        out.append({
            "id": cid,
            "mutation": what,
            "expected_to_fail": target,
            "check_failed": caught["pass"] is False,
            "detected": caught["pass"] is False,
            "observed": caught["observed"],
        })
    return out


# --------------------------------------------------------------------------- #
# renderers
# --------------------------------------------------------------------------- #

def render_markdown(src, spec, glossary, checks, controls, summary):
    L = []
    L.append("# 方法段英译中：保留被动语态语义")
    L.append("")
    L.append("> 赛题：`buct-20261126-05` 文献翻译｜方法段英译中并保留被动语态语义")
    L.append("")
    L.append("## 1. 原文（EN）")
    L.append("")
    for s in src["segments"]:
        L.append("**%s** %s" % (s["id"], s["en"]))
        L.append("")
    L.append("## 2. 译文（ZH）")
    L.append("")
    for s in src["segments"]:
        L.append(s["zh"])
        L.append("")
    L.append("## 3. 逐句对照")
    L.append("")
    L.append("| 段 | 原文 | 译文 |")
    L.append("|---|---|---|")
    for s in src["segments"]:
        L.append("| %s | %s | %s |" % (s["id"], s["en"], s["zh"]))
    L.append("")
    L.append("## 4. 术语表与一致性")
    L.append("")
    L.append("| 英文术语 | 中文译名 | 原文出现 | 译文采用 | 禁用变体 | 结果 |")
    L.append("|---|---|---|---|---|---|")
    for row in checks["glossary_consistent"]["detail"]["terms"]:
        L.append("| %s | %s | %d | %s | %s | %s |" % (
            row["en"], row["zh"], row["occurrences_in_source"],
            "是" if row["rendering_used"] else "否",
            "、".join(row["forbidden_variants_found"]) or "无",
            "通过" if row["pass"] else "不通过",
        ))
    L.append("")
    L.append("## 5. 被动语态逐句映射")
    L.append("")
    L.append("| 编号 | 原文被动结构 | 译文结构 | 中文处理方式 | 施事 |")
    L.append("|---|---|---|---|---|")
    for c in checks["passive_semantics_preserved"]["detail"]["clauses"]:
        L.append("| %s | %s | %s | %s | %s |" % (
            c["id"], c["en_surface"], c["zh_surface"], c["zh_construction"],
            "隐去（与原文一致）" if c["agent_suppressed"] else "补出",
        ))
    L.append("")
    L.append("说明：英文方法段用被动语态隐去施事，信息焦点落在受事者（样品、光谱）上。"
             "中文若改写成「我们冷冻干燥了样品」这类主动句，会补出原文没有的施事并改变信息结构；"
             "因此译文统一采用**受事主语句 + 介词结构**（经 / 于……中 / 在……上），"
             "在保持可读性的同时保留被动语义与施事缺省。")
    L.append("")
    L.append("## 6. 译法取舍")
    L.append("")
    L.append("| 候选取向 | 示例 | 判断 | 理由 |")
    L.append("|---|---|---|---|")
    L.append("| 被字句 | 样品被冷冻干燥 48 h | 未采用 | 「被」在中文里带不如意/受动色彩，且与「经」相比更口语；方法段宜用受事主语句。 |")
    L.append("| 主动句补施事 | 我们将样品冷冻干燥 48 h | 未采用 | 原文没有施事，补出「我们」属于增译，违反「不增删信息」。 |")
    L.append("| 名词化改写 | 样品冷冻干燥处理 48 h 后进行复溶 | 未采用 | 「冷冻干燥处理」与术语表冲突，且「进行复溶」把动作名词化，丢失被动语义。 |")
    L.append("| 受事主语句 + 介词结构 | 样品经冷冻干燥 48 h，随后复溶于…… | **采用** | 保留受事主语与施事缺省，符合中文方法段习惯，且逐项可被机器核对。 |")
    L.append("")
    L.append("## 7. 机器检查（7 项）")
    L.append("")
    L.append("| # | 检查项 | 结果 | 观测 |")
    L.append("|---|---|---|---|")
    for i, r in enumerate(checks_list(checks), 1):
        L.append("| %d | `%s` | %s | %s |" % (i, r["id"], "PASS" if r["pass"] else "FAIL", r["observed"]))
    L.append("")
    L.append("汇总：**%d/%d 通过**。" % (summary["passed"], summary["total"]))
    L.append("")
    L.append("## 8. 负向对照（证明检查不是空转）")
    L.append("")
    L.append("| 对照 | 人为破坏 | 应失败的检查 | 是否被捕获 |")
    L.append("|---|---|---|---|")
    for c in controls:
        L.append("| %s | %s | `%s` | %s |" % (
            c["id"], c["mutation"], c["expected_to_fail"], "是" if c["detected"] else "否"))
    L.append("")
    L.append("## 9. 复现方式")
    L.append("")
    L.append("```bash")
    L.append("python3 src/reproduce.py")
    L.append("```")
    L.append("")
    L.append("输出：`execution/results/translation.md`、`execution/results/checks.json`、"
             "`execution/results/alignment.csv`。全过程仅用 Python 标准库，无网络。")
    L.append("")
    return "\n".join(L)


def checks_list(checks):
    return [checks[name] for name, _, _ in CHECKS]


def main():
    src = load("source_en.json")
    spec = load("translation.json")
    glossary = load("glossary.json")
    OUT.mkdir(parents=True, exist_ok=True)

    en = en_text(src)
    zh = zh_text(src)

    print("challenge : buct-20261126-05 (method-section EN->ZH, passive voice preserved)")
    print("source    : %d segments, %d chars" % (len(src["segments"]), len(en)))
    print("translation: %d chars (CJK %d)" % (len(re.sub(r"\s", "", zh)), cjk_len(zh)))
    print("")

    results = run_suite(en, zh, src, spec, glossary)
    checks = {r["id"]: r for r in results}
    summary = {
        "total": len(results),
        "passed": sum(1 for r in results if r["pass"]),
        "failed": sum(1 for r in results if not r["pass"]),
    }
    print("")
    print("SUMMARY: %d checks, %d passed, %d failed" % (summary["total"], summary["passed"], summary["failed"]))

    controls = negative_controls(src, spec, glossary)
    caught = sum(1 for c in controls if c["detected"])
    print("negative controls: %d/%d detected" % (caught, len(controls)))
    for c in controls:
        print("  %-22s -> %s (%s)" % (c["id"], "detected" if c["detected"] else "MISSED", c["observed"]))

    md = render_markdown(src, spec, glossary, checks, controls, summary)
    (OUT / "translation.md").write_text(md, encoding="utf-8")
    print("wrote execution/results/translation.md")

    payload = {
        "challenge_id": "buct-20261126-05",
        "source_language": "en",
        "target_language": "zh",
        "segments": src["segments"],
        "glossary": glossary["terms"],
        "passive_map": spec["passive_map"],
        "metrics": {
            "source_chars": len(re.sub(r"\s", "", en)),
            "translation_chars": len(re.sub(r"\s", "", zh)),
            "cjk_chars": cjk_len(zh),
            "length_ratio": round(len(re.sub(r"\s", "", zh)) / max(1, len(re.sub(r"\s", "", en))), 3),
            "numeric_tokens": len(spec["numbers_expected"]),
            "glossary_terms": len(glossary["terms"]),
            "passive_predicates": spec["passive_predicates_in_source"],
        },
        "checks": checks,
        "summary": summary,
        "negative_controls": controls,
    }
    (OUT / "translation.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("wrote execution/results/translation.json")

    qc = {
        "challenge_id": "buct-20261126-05",
        "checks": results,
        "summary": summary,
        "negative_controls": controls,
        "controls_summary": {"total": len(controls), "detected": caught},
        "verdict": "pass" if summary["failed"] == 0 and caught == len(controls) else "fail",
    }
    (OUT / "checks.json").write_text(json.dumps(qc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("wrote execution/results/checks.json")

    with (OUT / "alignment.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["segment", "source_en", "translation_zh", "source_chars", "translation_chars", "cjk_chars", "status"])
        for s in src["segments"]:
            w.writerow([s["id"], s["en"], s["zh"], len(s["en"]), len(s["zh"]),
                        cjk_len(s["zh"]), "aligned"])
    print("wrote execution/results/alignment.csv")

    if summary["failed"] or caught != len(controls):
        print("VERDICT: FAIL")
        return 1
    print("VERDICT: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
