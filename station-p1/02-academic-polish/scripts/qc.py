#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""qc.py -- 学术润色结果自检（纯标准库，无第三方依赖）。

用法
----
    python3 scripts/qc.py --result /app/output/result.json \
        [--segments /app/work/segments.json] [--case /input/case.json] \
        [--resources resources] [--json] [--report /app/work/qc.json] [--update-result]

它判定的不是“文笔好不好”，而是**九组机器可判定、判错了会误导作者的不变量**：

  1 结构     契约字段齐备（case_id / status / segments / polished_text / glossary /
             qc / sources / uncertainty / change_log）；edit.type 属于约定类别
  2 覆盖     工作计划的每一句都出现在结果里；polished_text 包含每一段的改文
  3 数据     数字、单位、引用标记、图/表/公式指向的多重集合守恒（新增与丢失都报）
  4 限定     hedge 0–3 级强度直方图守恒；升级/降级都报方向
  5 逻辑     否定词、量词计数守恒；相关性不得被改写成因果
  6 术语     锁定写法出现且无变体；缩写首现须与全称同段
  7 空话     高严重度黑名单在改文中的残留（segment.waivers 可豁免，须给理由）
  8 可核验   每条 edit 的 before 定位原文、after 定位改文、reason 有信息量、principle 有效
  9 最小编辑 改动率 ≤ 阈值（默认 0.5），超过即列 over_rewrite

退出码：0 无高风险失败；1 有高风险失败；2 输入不可读 / JSON 损坏。
"""

import argparse
import difflib
import json
import os
import re
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))

EDIT_TYPES = {"GRA", "VAG", "PAS", "NOM", "CON", "CONS", "CLR", "KEEP"}
STATUSES = {"ok", "partial", "unreadable", "refused"}
REQUIRED_FIELDS = ["case_id", "status", "segments", "polished_text", "glossary",
                   "qc", "sources", "uncertainty", "change_log"]

NUM = re.compile(r"\d+(?:[.,]\d+)*")
UNIT_ALT = (r"(?:mmol|µmol|μmol|nmol|µg|μg|ng|pg|mg|kg|mL|ml|µL|μL|uL|dL|mM|µM|μM|uM|nM"
            r"|mol|min|ms|ns|nm|µm|μm|um|mm|cm|km|kPa|MPa|GPa|hPa|mbar|bar|kHz|MHz|GHz"
            r"|kV|mV|mA|kW|mW|kJ|kcal|cal|kDa|Da|rpm|mol/L|mg/L|g/L|pH"
            r"|kg|g|m|L|s|h|K|V|A|W|J|Pa|Hz|%|‰|°C|℃)")
UNIT = re.compile(r"(?<![A-Za-z0-9])" + UNIT_ALT + r"(?![A-Za-z0-9])")
CITE = re.compile(r"\[[0-9,;\-\s]+\]|\\cite\{[^}]*\}|\\ref\{[^}]*\}"
                  r"|\([A-Z][A-Za-z\-]+(?:\s+(?:et\s+al\.?|and\s+[A-Z][A-Za-z\-]+))?,?\s*\d{4}[a-z]?\)")
FIG = re.compile(r"(?:Fig(?:ure)?s?\.?|Table|Tab\.|Eq(?:uation)?s?\.?|Section|Sec\.|Scheme|Algorithm)"
                 r"\s*\(?\d+[A-Za-z]?(?:\s*[–\-]\s*\d+[A-Za-z]?)?\)?"
                 r"|(?:图|表|式)\s*\(?\d+[A-Za-z]?\)?")
TOKEN = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]|[A-Za-z]+(?:['\u2019\-][A-Za-z]+)*"
                   r"|\d+(?:[.,]\d+)*|[^\sA-Za-z0-9\u4e00-\u9fff\u3400-\u4dbf]")

RESOURCE_FILES = {
    "principles": "editorial-principles.json",
    "blacklist": "cn-en-blacklist.json",
    "hedges": "hedge-lexicon.json",
    "genres": "genre-profiles.json",
}


# --------------------------------------------------------------------------- 工具

def norm(s):
    s = (s or "").replace("\u00a0", " ").replace("\u3000", " ")
    return re.sub(r"\s+", " ", s).strip()


def fold(s):
    """定位用的小写化形式：句首大写与全/半角标点差异不影响“能否找到”。"""
    return norm(s).casefold()


def has(hay, needle):
    return fold(needle) in fold(hay)


def multisets(text, rx):
    return Counter(norm(m) for m in rx.findall(text or ""))


def describe_gap(src_ms, tgt_ms):
    missing, extra = src_ms - tgt_ms, tgt_ms - src_ms
    parts = []
    if missing:
        parts.append("改文缺失 %s" % sorted(missing.elements()))
    if extra:
        parts.append("改文新增 %s" % sorted(extra.elements()))
    return "；".join(parts)


def spans_of(text, term):
    """术语在文本中的区间。纯 ASCII 词加边界，中文与混排直接匹配。"""
    if not term:
        return []
    if re.fullmatch(r"[\x20-\x7e]+", term):
        pat = re.compile(r"(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % re.escape(term), re.I)
    else:
        pat = re.compile(re.escape(term), re.I)
    return [(m.start(), m.end()) for m in pat.finditer(text or "")]


def count_term(text, term):
    return len(spans_of(text, term))


def count_outside(text, needle, occupied):
    """统计 needle 的出现次数，但与 occupied 区间重叠的不算
    （避免把“浸渍”当成“浸渍法”的变体、把 XRD 当成 X-ray diffraction 的变体）。"""
    total = 0
    for s, e in spans_of(text, needle):
        if not any(s < oe and os_ < e for os_, oe in occupied):
            total += 1
    return total


def load_json(path):
    with open(path, encoding="utf-8-sig") as fh:
        return json.load(fh)


def changed_ratio(src, tgt):
    """1 - 词级相似度。中文按单字、英文按词，避免中文整串当成一个 token 而虚高。"""
    a, b = TOKEN.findall(norm(src)), TOKEN.findall(norm(tgt))
    if not a and not b:
        return 0.0
    return round(1.0 - difflib.SequenceMatcher(None, a, b, autojunk=False).ratio(), 4)


class Board:
    def __init__(self):
        self.failures = []
        self.warnings = []

    def fail(self, check, sid, detail):
        self.failures.append({"check": check, "segment_id": sid, "detail": detail})

    def warn(self, check, sid, detail):
        self.warnings.append({"check": check, "segment_id": sid, "detail": detail})


def pct(pairs):
    return "%d/%d" % (sum(1 for ok in pairs if ok), len(pairs))


def fmt_hist(hist):
    items = ["%d级×%d" % (k, v) for k, v in sorted(hist.items()) if v]
    return "{" + ", ".join(items) + "}" if items else "{}"


def tier_weight(hist):
    return sum(k * v for k, v in hist.items())


def load_resources(root, board):
    res = {}
    for key, name in RESOURCE_FILES.items():
        path = os.path.join(root, name) if root else ""
        if not path or not os.path.isfile(path):
            board.warn("resource_missing", "*", "缺少资源 %s，相关检查降级跳过" % name)
            res[key] = None
            continue
        try:
            res[key] = load_json(path)
        except ValueError as exc:
            board.warn("resource_invalid", "*", "%s 不是合法 JSON：%s" % (name, exc))
            res[key] = None
    return res


def waived(seg, pattern_id):
    for w in (seg.get("waivers") or []):
        if w.get("pattern_id") == pattern_id and len(norm(w.get("reason"))) >= 10:
            return True
    return False


def compile_entries(blacklist, board):
    out = []
    for e in (blacklist or {}).get("entries", []):
        try:
            out.append((e, re.compile(e.get("pattern") or "$^")))
        except re.error as exc:
            board.warn("blacklist_pattern", e.get("id", "?"), "正则无法编译：%s" % exc)
    return out


def hedge_hist(lex, text):
    hist = {}
    for tier in (lex or {}).get("tiers", []):
        n = 0
        for p in (tier.get("en") or []) + (tier.get("zh") or []):
            try:
                n += len(re.findall(p, text or "", re.I))
            except re.error:
                continue
        if n:
            hist[tier.get("tier")] = n
    return hist


def count_tokens_of(lex, key, text):
    n = 0
    for p in (lex or {}).get(key) or []:
        try:
            n += len(re.findall(p, text or "", re.I))
        except re.error:
            continue
    return n


def check_edit(board, ed, eid, src, tgt, principles):
    ok = True
    if ed.get("type") not in EDIT_TYPES:
        board.fail("edit_type", eid, "type=%r 不属于 %s" % (ed.get("type"), sorted(EDIT_TYPES)))
        ok = False
    reason = norm(ed.get("reason"))
    if len(reason) < 8:
        board.fail("edit_reason", eid, "reason 过短或缺失：%r" % reason)
        ok = False
    p = ed.get("principle")
    if principles:
        if p is None:
            board.warn("edit_principle", eid, "未引用编辑原则（建议补 principle）")
        elif p not in principles:
            board.fail("edit_principle", eid, "principle=%r 不在编辑原则表中" % p)
            ok = False
    before, after = norm(ed.get("before")), norm(ed.get("after"))
    if not before and not after:
        board.fail("edit_empty", eid, "before 与 after 同时为空")
        return False
    if before and not has(src, before):
        board.fail("edit_before", eid, "before「%s」无法在原文中定位" % before[:40])
        ok = False
    if after and not has(tgt, after):
        board.fail("edit_after", eid, "after「%s」无法在改文中定位" % after[:40])
        ok = False
    if ed.get("type") == "KEEP" and before and before != after:
        board.fail("edit_keep", eid, "KEEP 必须 before == after（只记录“考虑过但不改”）")
        ok = False
    return ok


# --------------------------------------------------------------------------- 主逻辑

def run(a):
    board = Board()
    R = load_resources(a.resources, board)
    entries = compile_entries(R["blacklist"], board)
    principles = ({p.get("id") for p in R["principles"].get("principles", [])}
                  if R["principles"] else set())

    try:
        result = load_json(a.result)
    except (OSError, ValueError) as exc:
        sys.stderr.write("ERROR: 无法读取 result.json（%s）\n" % exc)
        return 2, None
    if not isinstance(result, dict):
        sys.stderr.write("ERROR: result.json 顶层必须是对象\n")
        return 2, None

    segs = result.get("segments") if isinstance(result.get("segments"), list) else []
    by_id = {}
    for i, s in enumerate(segs, 1):
        sid = s.get("segment_id") or "seg%03d" % i
        if sid in by_id:
            board.fail("structure", sid, "segment_id 重复")
        by_id[sid] = s

    # 1 结构 -----------------------------------------------------------------
    for f in REQUIRED_FIELDS:
        if f not in result:
            board.fail("structure", "*", "缺少契约字段 %s" % f)
    if result.get("status") not in STATUSES:
        board.fail("structure", "*", "status=%r 不在 %s" % (result.get("status"), sorted(STATUSES)))
    if not by_id:
        board.fail("structure", "*", "segments 为空：没有可核对的最小编辑单元")

    if a.case and os.path.isfile(a.case):
        try:
            for f in (load_json(a.case).get("output_contract") or []):
                if f not in result:
                    board.fail("contract", "*", "output_contract 要求字段 %s 未输出" % f)
        except ValueError as exc:
            board.warn("case_invalid", "*", "case.json 解析失败：%s" % exc)

    for s in (result.get("sources") or []):
        sid = s.get("segment_id")
        if sid and sid not in by_id:
            board.fail("sources", sid, "sources 指向不存在的段")

    if result.get("status") == "partial" and not (result.get("uncertainty") or []):
        board.warn("status", "*", "status=partial 但没有 uncertainty：必须写明缺了什么")

    # 2 覆盖 -----------------------------------------------------------------
    plan = []
    if a.segments and os.path.isfile(a.segments):
        try:
            plan = [s.get("segment_id") for s in load_json(a.segments).get("segments", [])]
        except (ValueError, KeyError) as exc:
            board.warn("plan_invalid", "*", "segments.json 解析失败：%s" % exc)
    for sid in plan:
        if sid not in by_id:
            board.fail("coverage", sid, "工作计划的句子未出现在结果中（漏段）")
    coverage = ("%d/%d" % (len(by_id), len(plan))) if plan else "%d/-" % len(by_id)

    polished = norm(result.get("polished_text"))
    if not polished:
        board.fail("structure", "*", "polished_text 为空：交付物必须是成稿，不是修改建议")
    cover_pairs = []
    for sid, s in by_id.items():
        cover_pairs.append(bool(polished) and norm(s.get("target")) in polished)
    if polished and not all(cover_pairs):
        bad = [sid for (sid, _), ok in zip(by_id.items(), cover_pairs) if not ok]
        board.fail("coverage", ",".join(bad[:5]), "polished_text 未包含这些段的改文（成稿与逐句清单不一致）")

    # 3–5, 7–9 逐段 ----------------------------------------------------------
    checks = {k: [] for k in ("numbers", "units", "citations", "figures",
                              "hedge", "negation", "quantifier", "edits", "change")}
    causal_upgrade, over_rewrite, ratios = [], [], []

    for sid, s in by_id.items():
        src, tgt = s.get("source") or "", s.get("target") or ""
        if not norm(src):
            board.fail("coverage", sid, "缺少 source，改动无法回溯")
        if not norm(tgt):
            board.fail("coverage", sid, "缺少 target")
            continue

        for key, rx in (("numbers", NUM), ("units", UNIT),
                        ("citations", CITE), ("figures", FIG)):
            gap = describe_gap(multisets(src, rx), multisets(tgt, rx))
            checks[key].append(not gap)
            if gap:
                board.fail(key, sid, gap)

        if R["hedges"]:
            hs, ht = hedge_hist(R["hedges"], src), hedge_hist(R["hedges"], tgt)
            checks["hedge"].append(hs == ht)
            if hs != ht:
                direction = "升级" if tier_weight(ht) > tier_weight(hs) else "降级"
                board.fail("hedge", sid, "限定强度%s：原文 %s → 改文 %s"
                           % (direction, fmt_hist(hs), fmt_hist(ht)))
            ns, nt = count_tokens_of(R["hedges"], "negation", src), count_tokens_of(R["hedges"], "negation", tgt)
            checks["negation"].append(ns == nt)
            if ns != nt:
                board.fail("negation", sid, "否定词 %d → %d（否定范围被改变）" % (ns, nt))
            qs, qt = count_tokens_of(R["hedges"], "quantifier", src), count_tokens_of(R["hedges"], "quantifier", tgt)
            checks["quantifier"].append(qs == qt)
            if qs != qt:
                board.fail("quantifier", sid, "量词 %d → %d（all/some 变化即改动主张）" % (qs, qt))
            src_corr = count_tokens_of(R["hedges"], "correlation", src) > 0
            src_causal = count_tokens_of(R["hedges"], "causal", src) > 0
            tgt_causal = count_tokens_of(R["hedges"], "causal", tgt) > 0
            if src_corr and not src_causal and tgt_causal and not waived(s, "CONC-01"):
                causal_upgrade.append(sid)
                board.fail("causal_upgrade", sid, "原文只陈述相关/伴随，改文出现因果表达")

        for e, pat in entries:
            hits = [m.group(0) for m in pat.finditer(tgt)]
            if not hits:
                continue
            if e.get("severity") == "high":
                if waived(s, e.get("id")):
                    board.warn("empty_phrase_waived", sid,
                               "%s 命中「%s」，已按 waiver 保留" % (e.get("id"), hits[0]))
                else:
                    board.fail("empty_phrase", sid, "%s 残留空话「%s」：%s"
                               % (e.get("id"), hits[0], e.get("why", "")))
            else:
                board.warn("empty_phrase_soft", sid, "%s 命中「%s」(%s)：%s"
                           % (e.get("id"), hits[0], e.get("severity"), e.get("why", "")))

        edits = s.get("edits") or []
        if not edits and norm(src) != norm(tgt):
            board.fail("verifiability", sid, "句子被改但没有任何 edits 记录")
        e_ok = True
        for j, ed in enumerate(edits, 1):
            e_ok = check_edit(board, ed, "%s-e%d" % (sid, j), src, tgt, principles) and e_ok
        checks["edits"].append(e_ok)
        r = changed_ratio(src, tgt)
        ratios.append(r)
        checks["change"].append(r <= a.max_change)
        if r > a.max_change:
            over_rewrite.append("%s(%.2f)" % (sid, r))
            if r >= a.fail_change:
                board.fail("over_rewrite", sid,
                           "改动率 %.2f ≥ %.2f：接近整段重写，应拆成最小编辑或说明结构不可保留"
                           % (r, a.fail_change))
            else:
                board.warn("over_rewrite", sid,
                           "改动率 %.2f > %.2f：请逐条复核是否有多余改写" % (r, a.max_change))

    # 6 术语 -----------------------------------------------------------------
    gloss_pairs = []
    glossary = result.get("glossary") or []
    full_text = polished or " ".join(norm(s.get("target")) for s in by_id.values())
    for g in glossary:
        term, locked = g.get("term") or "", g.get("locked_form") or ""
        if not term or not locked:
            board.fail("glossary", "*", "术语条目缺 term/locked_form")
            gloss_pairs.append(False)
            continue
        locked_spans = spans_of(full_text, locked)
        locked_n = len(locked_spans)
        variants = {v: count_outside(full_text, v, locked_spans)
                    for v in (g.get("variants_seen") or []) if v and v != locked}
        variants = {k: v for k, v in variants.items() if v > 0}
        ok = locked_n > 0 and not variants
        gloss_pairs.append(ok)
        if not ok:
            board.fail("glossary", "*", "术语「%s」锁定写法 %d 次，另有变体 %s"
                       % (locked, locked_n, variants or "（锁定写法未出现）"))
        full, ab = g.get("full_name"), g.get("abbrev")
        if full and ab:
            holder = next((s2 for s2 in by_id.values() if ab in (s2.get("target") or "")), None)
            if holder and full not in (holder.get("target") or ""):
                board.fail("abbrev_first_use", holder.get("segment_id", "?"),
                           "缩写 %s 首现句未见全称「%s」" % (ab, full))
    if not glossary:
        board.warn("glossary", "*", "glossary 为空：无法验证全篇术语一致性")

    if R["genres"]:
        genre = (result.get("task") or {}).get("genre")
        ids = {g.get("id") for g in R["genres"].get("genres", [])}
        if not genre:
            board.warn("genre", "*", "未声明 task.genre，无法核对语域规则")
        elif genre not in ids:
            board.fail("genre", "*", "task.genre=%r 不在文体画像中（可选 %s）" % (genre, sorted(ids)))

    report = {
        "case_id": result.get("case_id"),
        "status": result.get("status"),
        "segments_in": len(plan),
        "segments_out": len(by_id),
        "coverage": coverage,
        "polished_text_covers_segments": pct(cover_pairs),
        "numbers_preserved": pct(checks["numbers"]),
        "units_preserved": pct(checks["units"]),
        "citations_preserved": pct(checks["citations"]),
        "figure_refs_preserved": pct(checks["figures"]),
        "hedge_consistency": pct(checks["hedge"]),
        "negation_preserved": pct(checks["negation"]),
        "quantifier_preserved": pct(checks["quantifier"]),
        "glossary_consistency": pct(gloss_pairs),
        "edit_locatable": pct(checks["edits"]),
        "minimal_edit": pct(checks["change"]),
        "changed_ratio_median": round(sorted(ratios)[len(ratios) // 2], 4) if ratios else None,
        "over_rewrite": over_rewrite,
        "causal_upgrade": causal_upgrade,
        "empty_phrase_residue": {
            "high": sum(1 for f in board.failures if f["check"] == "empty_phrase"),
            "medium": sum(1 for f in board.warnings if f["check"] == "empty_phrase_soft"),
            "waived": sum(1 for f in board.warnings if f["check"] == "empty_phrase_waived"),
        },
        "edit_types": dict(sorted(Counter(ed.get("type", "?") for s in by_id.values()
                                          for ed in (s.get("edits") or [])).items())),
        "failures": board.failures,
        "warnings": board.warnings,
        "ok": not board.failures,
    }
    return (0 if report["ok"] else 1), report


def main():
    ap = argparse.ArgumentParser(description="学术润色结果自检")
    ap.add_argument("--result", required=True)
    ap.add_argument("--segments", help="segment_text.py 生成的 segments.json，用于核对漏段")
    ap.add_argument("--case", help="/input/case.json，用于核对 output_contract 字段")
    ap.add_argument("--resources", default=os.path.join(os.path.dirname(HERE), "resources"))
    ap.add_argument("--max-change", type=float, default=0.65,
                    help="改动率超过此值记为待复核（默认 0.65）")
    ap.add_argument("--fail-change", type=float, default=0.85,
                    help="改动率超过此值直接判失败（默认 0.85，即整段重写）")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--report", help="把自检报告写入该路径")
    ap.add_argument("--update-result", action="store_true",
                    help="把报告写回 result.json 的 qc 字段（只改 qc）")
    a = ap.parse_args()

    code, report = run(a)
    if report is None:
        return 2

    if a.report:
        os.makedirs(os.path.dirname(os.path.abspath(a.report)), exist_ok=True)
        with open(a.report, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
    if a.update_result:
        data = load_json(a.result)
        data["qc"] = report
        with open(a.result, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")

    if a.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return code

    print("case %s | status %s | 段 %d→%d | 覆盖 %s"
          % (report["case_id"], report["status"], report["segments_in"],
             report["segments_out"], report["coverage"]))
    for k in ("polished_text_covers_segments", "numbers_preserved", "units_preserved",
              "citations_preserved", "figure_refs_preserved", "hedge_consistency",
              "negation_preserved", "quantifier_preserved", "glossary_consistency",
              "edit_locatable", "minimal_edit"):
        print("  %-32s %s" % (k, report[k]))
    print("  改动率中位 %s | 空话残留 high=%d med=%d waived=%d"
          % (report["changed_ratio_median"], report["empty_phrase_residue"]["high"],
             report["empty_phrase_residue"]["medium"], report["empty_phrase_residue"]["waived"]))
    if report["over_rewrite"]:
        print("  过度改写:", ", ".join(report["over_rewrite"]))
    if report["causal_upgrade"]:
        print("  因果升级:", ", ".join(report["causal_upgrade"]))
    print("失败 %d 条，警告 %d 条" % (len(report["failures"]), len(report["warnings"])))
    for f in report["failures"][:25]:
        print("  FAIL [%s] %s: %s" % (f["check"], f["segment_id"], f["detail"]))
    for w in report["warnings"][:10]:
        print("  WARN [%s] %s: %s" % (w["check"], w["segment_id"], w["detail"]))
    return code


if __name__ == "__main__":
    sys.exit(main())
