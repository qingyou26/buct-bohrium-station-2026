#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""claim_audit.py — 结果与讨论稿的「结论-证据」审计器。

四件事，全部可复算：
  1. 覆盖：每条 claim 是否至少引到一个 result_id，引到的 id 是否真实存在于结果清单，
     support=absent/partial 的结论是否进了缺口清单。
  2. 强度：claim.strength 是否超过被引证据类型所能支撑的上限（过度推断），
     以及正文里的强度词（显著/证明/导致/机制/首次/所有…）是否比 claim 声明更强。
  3. 数字：正文每个数字是否能在已登记的 result values、已声明的 derived_numbers
     或材料索引里找到；找不到就是「补出来的数值」；讨论段复述表格数字会被计数。
  4. 结构：每个 role 的必需 slots 是否填了，限制段是否落到具体失效场景，
     图表是否被正文引用。

用法：
    python3 scripts/claim_audit.py --draft /app/work/draft.json \
        [--inventory /app/work/inventory.json] \
        [--index /app/work/evidence_index.json] \
        [--resources resources] [--out /app/work/audit_report.json] \
        [--strict] [--keep-years]

退出码：0 = 无阻塞项；1 = 有阻塞项；2 = 用法/解析错误。
纯标准库，Python 3.9+。
"""

import argparse
import decimal
import json
import re
import sys
from pathlib import Path

VERSION = "1.0"

NUM = re.compile(r"(?<![A-Za-z0-9_.])([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)")
YEAR = re.compile(r"^(?:19|20)\d{2}$")
REF_NUM = re.compile(
    r"(?:图|表|公式|式|附录|Figure|Fig\.?|Table|Tab\.?|Section|Sec\.?|§|Eq\.?|Chapter)\s*$",
    re.IGNORECASE,
)
STAT_TEST = re.compile(
    r"[pP]\s*[<>=≤≥]\s*0?\.\d+|置信区间|9[05]\s*%\s*CI|\b(?:CI|IQR)\b|"
    r"检验|\btest\b|ANOVA|Mann|Wilcoxon|Kruskal|bootstrap|置换检验|"
    r"效应量|effect size|Cohen|Hedges",
    re.IGNORECASE,
)
QUANTITY_LIKE = re.compile(r"\d")
SENT_SPLIT = re.compile(r"(?<=[。！？!?；;])\s*|\n+|(?<=[.!?])\s+")
FIGURE_REF = re.compile(r"(?:图|表|Figure|Fig\.?|Table)\s*\d", re.IGNORECASE)

BLOCKING_WARN = {"strength_exceeds_evidence", "word_unsupported",
                 "stat_word_without_stat", "novel_number"}


def canon(raw):
    """数字归一：'12.40' -> '12.4'，'0.050' -> '0.05'，'1e3' -> '1000'。"""
    try:
        d = decimal.Decimal(str(raw).replace(",", ""))
    except (decimal.InvalidOperation, ValueError):
        return None
    if not d.is_finite():
        return None
    s = format(d.normalize(), "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s if s not in ("", "-0") else "0"


def load_json(path, what):
    p = Path(path)
    if not p.exists():
        print("ERROR: %s not found: %s" % (what, p), file=sys.stderr)
        raise SystemExit(2)
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print("ERROR: cannot parse %s: %s" % (what, exc), file=sys.stderr)
        raise SystemExit(2)


class Resources(object):
    def __init__(self, base):
        self.base = Path(base)
        need = ["evidence_types.json", "strength_lexicon.json", "paragraph_templates.json"]
        self.raw = {}
        for name in need:
            p = self.base / name
            if not p.exists():
                print("ERROR: resource missing: %s" % p, file=sys.stderr)
                raise SystemExit(2)
            self.raw[name] = load_json(p, name)
        et = self.raw["evidence_types.json"]
        self.tiers = [t["name"] for t in et["tiers"]]
        self.tier_rank = {t["name"]: t["rank"] for t in et["tiers"]}
        self.types = et["evidence_types"]
        self.lex = self.raw["strength_lexicon.json"]
        self.tpl = self.raw["paragraph_templates.json"]

    def rank(self, tier):
        return self.tier_rank.get(tier, -1)

    def max_claim_of(self, result_type):
        return self.types.get(result_type, {}).get("max_claim", "none")


def sentences(text):
    return [s.strip() for s in SENT_SPLIT.split(text) if s and s.strip()]


def norm(s):
    return re.sub(r"\s+", "", s or "")


def is_hedged(text, idx, res):
    """强度词前 10 字内有否定词 -> 已对冲，不报。"""
    window = text[max(0, idx - 10):idx]
    tail = window[-8:]
    for neg in res.lex.get("negation_zh", []):
        if neg and (tail.endswith(neg) or neg in tail):
            return True
    low = text[max(0, idx - 18):idx].lower()
    for neg in res.lex.get("negation_en", []):
        if neg and re.search(r"(?<![A-Za-z])" + re.escape(neg) + r"(?![A-Za-z])", low):
            return True
    return False


def word_hits(text, entry, res):
    """返回 [(matched_phrase, index)]；含省略号的模糊词条跳过。"""
    hits = []
    for phrase in entry.get("zh", []):
        if "…" in phrase or not phrase:
            continue
        start = 0
        while True:
            i = text.find(phrase, start)
            if i < 0:
                break
            hits.append((phrase, i))
            start = i + len(phrase)
    for phrase in entry.get("en", []):
        if not phrase:
            continue
        pat = r"(?<![A-Za-z])" + re.escape(phrase) + r"(?![A-Za-z])"
        for m in re.finditer(pat, text, re.IGNORECASE):
            hits.append((phrase, m.start()))
    return hits


def has_stat_test(results):
    """是否有真正的检验/区间证据。离散度（SD/SE/SEM）不算：有方差不等于有检验。"""
    for r in results:
        stat = r.get("stat") or {}
        for key, val in stat.items():
            if not str(val).strip():
                continue
            if re.search(r"test|p_?value|^p$|ci|effect", str(key), re.IGNORECASE):
                return True
        for v in r.get("values", []) or []:
            if STAT_TEST.search(str(v)):
                return True
    return False


def main(argv=None):
    ap = argparse.ArgumentParser(description="Audit claims, strength, numbers and structure")
    ap.add_argument("--draft", required=True, help="draft.json 或 result.json")
    ap.add_argument("--inventory", default=None, help="单独的结果清单；默认取 draft.result_inventory")
    ap.add_argument("--index", default=None, help="build_evidence_index.py 的输出（可选）")
    ap.add_argument("--resources", default=None, help="resources 目录；默认脚本同级 ../resources")
    ap.add_argument("--out", default=None)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--strict", action="store_true", help="把所有 warn 也当阻塞")
    ap.add_argument("--keep-years", action="store_true", help="不排除 19xx/20xx 年份")
    args = ap.parse_args(argv)

    res = Resources(args.resources or (Path(__file__).resolve().parent.parent / "resources"))
    draft = load_json(args.draft, "draft")

    if args.inventory:
        inv = load_json(args.inventory, "inventory")
        if isinstance(inv, dict):
            inv = inv.get("results") or inv.get("result_inventory") or []
        results = inv
    else:
        results = draft.get("result_inventory") or []
    if not isinstance(results, list) or not results:
        print("ERROR: result_inventory is empty; nothing to audit", file=sys.stderr)
        return 2

    index = load_json(args.index, "index") if args.index else None
    index_set = set(index.get("number_set") or []) if index else set()

    findings = []

    def add(code, severity, where, detail, suggest="", blocking=None):
        if blocking is None:
            blocking = severity == "error" or code in BLOCKING_WARN
        if args.strict and severity == "warn":
            blocking = True
        findings.append({
            "code": code,
            "severity": severity,
            "blocking": bool(blocking),
            "where": where,
            "detail": detail,
            "suggest": suggest,
        })

    # ---------- 1. 结果清单 ----------
    by_id = {}
    for i, r in enumerate(results):
        rid = str(r.get("result_id") or "").strip()
        where = {"result_id": rid or "#%d" % i}
        if not rid:
            add("inv_missing_id", "error", where, "结果条目缺少 result_id")
            continue
        if rid in by_id:
            add("inv_duplicate_id", "error", where, "result_id 重复：%s" % rid)
            continue
        by_id[rid] = r
        rtype = r.get("type")
        if rtype not in res.types:
            add("inv_type_unknown", "error", where,
                "type=%r 不在 evidence_types.json 中" % rtype,
                "改成 %s 之一" % ", ".join(sorted(res.types)))
        loc = r.get("locator") or {}
        good_loc = [k for k, v in loc.items() if str(v).strip() not in ("", "None")]
        if not isinstance(loc, dict) or not good_loc:
            add("inv_locator_missing", "error", where,
                "locator 为空", "至少写 file/line/table/figure/row/column 之一（取自实际材料）")
        vals = r.get("values")
        if not isinstance(vals, list) or not [v for v in vals if str(v).strip()]:
            add("inv_values_empty", "warn", where,
                "values 为空，正文里的量值将无处锚定", "把原文写法的数值抄进 values")

    # ---------- 2. 数字索引 ----------
    known, derived_declared = set(), set()
    for r in by_id.values():
        for v in r.get("values", []) or []:
            for m in NUM.finditer(str(v)):
                c = canon(m.group(1))
                if c:
                    known.add(c)
    for d in draft.get("derived_numbers", []) or []:
        val = str(d.get("value", ""))
        for m in NUM.finditer(val):
            c = canon(m.group(1))
            if c:
                derived_declared.add(c)
        src_ids = d.get("from") if isinstance(d.get("from"), list) else (
            [d.get("from")] if d.get("from") else [])
        if not [s for s in src_ids if str(s).strip()]:
            add("derived_incomplete", "error", {"value": val},
                "derived_numbers 条目缺少 from", "写明由哪些 result_id 算出")
        else:
            for sid in src_ids:
                if str(sid) not in by_id:
                    add("derived_dangling_source", "error", {"value": val},
                        "derived_numbers 的 from 引用了不存在的 %r" % sid)
        if not str(d.get("why") or "").strip():
            add("derived_incomplete", "error", {"value": val},
                "derived_numbers 条目缺少 why", "写明为什么必须换算（例如原文只给计数）")

    # ---------- 3. 段落与结论 ----------
    section = draft.get("section") or {}
    paras = section.get("paragraphs") or []
    if not isinstance(paras, list) or not paras:
        print("ERROR: section.paragraphs is empty", file=sys.stderr)
        return 2

    section_texts = []
    claim_ids = set()
    coverage_rows = []
    numeric_counts = {"in_text": 0, "anchored": 0, "restated": 0,
                      "index_only": 0, "novel": 0, "derived": 0,
                      "discussion_numbers": 0, "discussion_restated": 0}
    restated_by_para = {}
    novel_rows, index_only_rows, derived_rows = [], [], []
    seen_roles = []

    for p in paras:
        pid = str(p.get("para_id") or "").strip()
        role = str(p.get("role") or "").strip()
        where = {"para_id": pid}
        seen_roles.append(role)
        text = str(p.get("text") or "")
        slots = p.get("slots") or {}
        section_texts.append(text)

        tpl = res.tpl["roles"].get(role)
        if not tpl:
            add("para_role_unknown", "error", where,
                "role=%r 未在 paragraph_templates.json 的 roles 中定义" % role,
                "用 %s 之一" % ", ".join(res.tpl["roles"]))
            tpl = {"required_slots": [], "max_restated_numbers": 99}

        # 4.1 slots
        for slot in tpl.get("required_slots", []):
            val = slots.get(slot)
            empty = val is None or (isinstance(val, str) and not val.strip()) or \
                (isinstance(val, list) and not [x for x in val if str(x).strip()])
            if empty:
                sev = "error" if slot in ("evidence", "claim") else "warn"
                add("para_missing_slot", sev, where,
                    "role=%s 缺必需槽位 %s" % (role, slot),
                    tpl.get("slot_help", {}).get(slot, ""))
        slot_ev = slots.get("evidence")
        if isinstance(slot_ev, list):
            for rid in slot_ev:
                if str(rid) not in by_id:
                    add("slot_dangling_evidence", "error", where,
                        "slots.evidence 中的 %r 不在结果清单" % rid,
                        "改用已登记的 result_id 或补登记该结果")
        if tpl.get("forbid_generic"):
            scenario = str(slots.get("failure_scenario") or "")
            generic = [g for g in res.tpl.get("generic_limitation_phrases", [])
                       if g and g in scenario]
            has_marker = any(re.search(pat, scenario)
                             for pat in res.tpl.get("conditional_markers_zh", [])) or \
                any(m in scenario.lower() for m in res.tpl.get("conditional_markers_en", []))
            if generic and not has_marker:
                add("generic_limitation", "error", where,
                    "限制段只有套话：%s" % "、".join(generic[:3]),
                    "改写成「当……时/在……条件下本结论不成立」，并给适用边界")
            elif scenario and not has_marker:
                add("limitation_no_condition", "warn", where,
                    "failure_scenario 没有条件触发词，读者不知道何时失效",
                    "加 当/若/一旦/在……条件下/不适用于")
        if role == "results_finding" and slots.get("quantity"):
            if not QUANTITY_LIKE.search(str(slots.get("quantity"))):
                add("quantity_no_number", "warn", where,
                    "quantity 槽位没有数值", "写出量值+单位，或说明为何只有定性结果")
        if tpl.get("must_reference_figure") and text and not FIGURE_REF.search(text):
            add("no_figure_reference", "warn", where,
                "对照比较段没有指向图表", "在段内写明 图 N / 表 N 或 Table N")

        # 4.2 claims
        claims = p.get("claims") or []
        if not [c for c in claims if isinstance(c, dict)]:
            add("para_no_claim", "error", where,
                "段落没有登记任何 claim", "每句结论都要登记，否则无法审计强度与证据")
        claim_texts = []
        for c in claims:
            if not isinstance(c, dict):
                continue
            cid = str(c.get("claim_id") or "").strip()
            cwhere = {"para_id": pid, "claim_id": cid or "?"}
            ctext = str(c.get("text") or "")
            claim_texts.append(ctext)
            if cid:
                if cid in claim_ids:
                    add("claim_duplicate_id", "error", cwhere, "claim_id 重复")
                claim_ids.add(cid)
            if not ctext.strip():
                add("claim_no_text", "error", cwhere, "claim.text 为空，无法定位原句")
            strength = str(c.get("strength") or "")
            if strength not in res.tiers:
                add("claim_strength_unknown", "error", cwhere,
                    "strength=%r 不在 %s 中" % (strength, res.tiers))
            ev = c.get("evidence") or []
            if not isinstance(ev, list):
                ev = [ev]
            ev = [str(x) for x in ev if str(x).strip()]
            support = str(c.get("support") or "direct")
            for rid in ev:
                if rid not in by_id:
                    add("claim_dangling_evidence", "error", cwhere,
                        "引用了不存在的 result_id %r" % rid,
                        "改用已登记 id，或先登记该结果再引用")
            if not ev and support != "absent":
                add("claim_no_evidence", "error", cwhere,
                    "结论没有任何 result_id", "补证据，或把 support 改为 absent 并挂缺口")

            cited = [by_id[r] for r in ev if r in by_id]
            if cited and all(str(r.get("type")) == "author_assertion" for r in cited):
                add("claim_author_assertion_only", "error", cwhere,
                    "唯一证据是作者判断（author_assertion），材料里没有对应结果",
                    "补结果，或把该结论移入缺口清单交作者确认")
            ceilings = [res.max_claim_of(str(r.get("type"))) for r in cited]
            ceiling = None
            for name in ceilings:
                if name == "none":
                    continue
                if ceiling is None or res.rank(name) > res.rank(ceiling):
                    ceiling = name
            ok_cov = True
            if cited and ceiling is not None and strength in res.tiers:
                if res.rank(strength) > res.rank(ceiling):
                    ok_cov = False
                    types = sorted({str(r.get("type")) for r in cited})
                    add("strength_exceeds_evidence", "warn", cwhere,
                        "声称强度 %s 超过证据上限 %s（证据类型：%s）"
                        % (strength, ceiling, ",".join(types)),
                        "把 strength 降到 %s，或补到能支撑 %s 的证据（见 resources/evidence_types.json 的 upgrade_paths）"
                        % (ceiling, strength))
            coverage_rows.append({
                "claim_id": cid, "paragraph": pid, "strength": strength,
                "evidence": ev, "ceiling": ceiling or "none",
                "within_evidence": ok_cov,
            })

            if support in ("partial", "absent"):
                gid = str(c.get("gap_id") or "").strip()
                if not gid:
                    add("claim_support_no_gap", "error", cwhere,
                        "support=%s 但没有 gap_id" % support,
                        "在 gaps 里登记缺口并回填 gap_id")

            # 4.3 强度词
            stat_ok = has_stat_test(cited)
            for entry in res.lex.get("words", []):
                implied = entry.get("implies_tier")
                hit = None
                for phrase, idx in word_hits(ctext, entry, res):
                    if is_hedged(ctext, idx, res):
                        continue
                    hit = phrase
                    break
                if not hit:
                    continue
                if implied not in res.tiers:
                    continue
                if res.rank(implied) > res.rank(strength) and strength in res.tiers:
                    add("word_outranks_claim", "warn", cwhere,
                        "用了『%s』（隐含 %s），但 claim 只声明 %s" % (hit, implied, strength),
                        "要么把 strength 提到 %s 并补证据，要么改成：%s"
                        % (implied, " / ".join(entry.get("suggest", [])[:2])))
                if ceiling is not None and res.rank(implied) > res.rank(ceiling):
                    tips = " / ".join(entry.get("suggest", [])[:3]) or "降级措辞"
                    add("word_unsupported", "warn", cwhere,
                        "正文『%s』要求 %s 级证据，被引证据最高只到 %s"
                        % (hit, implied, ceiling),
                        "改成：%s" % tips)
                if entry.get("requires_stat") and not stat_ok:
                    add("stat_word_without_stat", "warn", cwhere,
                        "『%s』需要统计证据，但被引结果里没有检验/p 值/置信区间" % hit,
                        "补统计量，或改成：%s" % " / ".join(entry.get("suggest", [])[:2]))

        # 4.4 段落数字
        num_text = text or " ".join(t for t in claim_texts if t)
        if not num_text:
            continue
        anchored_here = 0
        seen_num = set()
        for m in NUM.finditer(num_text):
            raw = m.group(1)
            if not args.keep_years and YEAR.match(raw):
                continue
            prefix = num_text[max(0, m.start() - 14):m.start()]
            if REF_NUM.search(prefix):
                continue
            c = canon(raw)
            if not c:
                continue
            numeric_counts["in_text"] += 1
            if role.startswith("discussion"):
                numeric_counts["discussion_numbers"] += 1
            if c in known:
                numeric_counts["anchored"] += 1
                numeric_counts["restated"] += 1
                anchored_here += 1
                if role.startswith("discussion"):
                    numeric_counts["discussion_restated"] += 1
                if c in derived_declared:
                    numeric_counts["derived"] += 1
            elif c in derived_declared:
                numeric_counts["derived"] += 1
                if c not in seen_num:
                    seen_num.add(c)
                    derived_rows.append({"value": raw, "canon": c, "para_id": pid})
                    add("derived_number_used", "info", dict(where, value=raw),
                        "使用了声明的换算值 %s" % raw,
                        "确认 derived_numbers 里有 from 与 why", blocking=False)
            elif index is not None and c in index_set:
                numeric_counts["index_only"] += 1
                if c not in seen_num:
                    seen_num.add(c)
                    index_only_rows.append({"value": raw, "canon": c, "para_id": pid})
                    add("number_not_in_inventory", "warn", dict(where, value=raw),
                        "数字 %s 出现在材料中，但没有登记为任何 result 的 values" % raw,
                        "补登记 result（含 locator），否则读者无法核对")
            else:
                numeric_counts["novel"] += 1
                if c not in seen_num:
                    seen_num.add(c)
                    novel_rows.append({"value": raw, "canon": c, "para_id": pid})
                    add("novel_number", "warn", dict(where, value=raw),
                        "数字 %s 在结果清单%s中都找不到" % (raw, "与材料索引" if index else ""),
                        "删除；或补材料出处；或作为 derived_numbers 声明换算来源。禁止估算补齐")
        cap = int(tpl.get("max_restated_numbers", 99))
        if anchored_here > cap:
            add("number_restatement", "info", where,
                "本段复述了 %d 个已登记数值（role=%s 上限 %d）" % (anchored_here, role, cap),
                "讨论段用方向与量级代替精确值；把数字留在结果段或表里", blocking=False)
        restated_by_para[pid] = {"anchored": anchored_here, "cap": cap,
                                 "role": role, "over": anchored_here > cap}

        # 4.5 句子是否都登记成 claim
        if text and claim_texts:
            joined = norm(" ".join(claim_texts))
            for s in sentences(text):
                ns = norm(s)
                if len(ns) >= 12 and ns not in joined and joined.find(ns[:12]) < 0:
                    add("unclaimed_sentence", "warn", dict(where, sentence=s[:40]),
                        "这句话没有登记 claim：%s" % s[:60],
                        "补 claim（strength/evidence）或删句")

    # ---------- 5. 全节规则 ----------
    rules = res.tpl.get("section_rules", {})
    if len(paras) < int(rules.get("min_paragraphs", 1)):
        add("section_too_short", "warn", {"section": section.get("kind", "")},
            "段落数 %d < 下限 %d" % (len(paras), rules.get("min_paragraphs")),
            "结果段与讨论段分开写，至少覆盖 发现/解释/限制")
    missing_roles = [r for r in rules.get("require_roles", []) if r not in seen_roles]
    if missing_roles:
        add("section_role_missing", "warn", {"section": section.get("kind", "")},
            "缺少必需段落角色：%s" % ", ".join(missing_roles),
            "补对应 paragraph（或说明该案例不需要）")

    gaps = draft.get("gaps") or []
    gap_ids = set()
    for g in gaps:
        gid = str(g.get("gap_id") or "").strip()
        if not gid:
            add("gap_missing_id", "error", {"gap": "?"}, "缺口条目缺少 gap_id")
            continue
        if gid in gap_ids:
            add("gap_duplicate_id", "error", {"gap": gid}, "gap_id 重复")
        gap_ids.add(gid)
        for field in ("what", "material_needed"):
            if not str(g.get(field) or "").strip():
                add("gap_incomplete", "error", {"gap": gid},
                    "缺口缺少 %s" % field, "说明缺什么、补什么材料能解决")
        cid = str(g.get("claim_id") or "")
        if cid and cid not in claim_ids:
            add("gap_dangling_claim", "error", {"gap": gid},
                "缺口指向不存在的 claim %r" % cid)
        if "blocking" not in g:
            add("gap_no_blocking_flag", "warn", {"gap": gid},
                "缺口没有 blocking 标记", "写 true/false，交稿时才知道哪些没解决")
    for c in [c for p in paras for c in (p.get("claims") or []) if isinstance(c, dict)]:
        if str(c.get("support") or "direct") != "direct":
            gid = str(c.get("gap_id") or "")
            if gid and gid not in gap_ids:
                add("gap_id_unresolved", "error",
                    {"claim_id": str(c.get("claim_id") or "")},
                    "claim.gap_id=%r 在 gaps 里不存在" % gid)

    disc_total = numeric_counts["discussion_numbers"]
    disc_restated = numeric_counts["discussion_restated"]
    ratio = (disc_restated / disc_total) if disc_total else 0.0
    max_ratio = float(rules.get("max_restated_number_ratio", 1.0))
    if disc_total >= 3 and ratio > max_ratio:
        add("section_number_restatement", "info", {"section": section.get("kind", "")},
            "讨论段 %.0f%% 的数字是结果段已出现的值复述（上限 %.0f%%）"
            % (ratio * 100, max_ratio * 100),
            "讨论段改成方向/量级，把精确值留给结果与表；只保留 1 个最能说明差异的数",
            blocking=False)

    # 图表引用
    if index:
        joined = " ".join(t for t in section_texts if t)
        joined = joined + " " + " ".join(str(x) for x in section.get("heading", ""))
        for item in (index.get("figures_tables") or [])[:50]:
            label = str(item.get("label") or "")
            m = re.match(r"(Table|Figure)\s*(.+)", label)
            if not m:
                continue
            kind, num = m.group(1), m.group(2)
            if kind == "Table":
                cands = ["表 %s" % num, "表%s" % num, "Table %s" % num, "Tab. %s" % num]
            else:
                cands = ["图 %s" % num, "图%s" % num, "Figure %s" % num,
                         "Fig. %s" % num, "Fig %s" % num]
            if not any(c in joined for c in cands):
                add("figure_under_referenced", "warn", {"label": label},
                    "%s 在正文中没有被引用" % label,
                    "在对应结论旁引用；不引用就说明为何不放进正文")

    if draft.get("status") == "ok":
        if any(f["blocking"] for f in findings):
            add("status_optimistic", "warn", {"status": draft.get("status")},
                "仍有阻塞项但 status=ok", "改成 partial，或先修完阻塞项")

    # ---------- 6. 报告 ----------
    errors = [f for f in findings if f["severity"] == "error"]
    warns = [f for f in findings if f["severity"] == "warn"]
    infos = [f for f in findings if f["severity"] == "info"]
    blocking = [f for f in findings if f["blocking"]]
    with_ev = len([r for r in coverage_rows if r["evidence"]])
    report = {
        "tool": "claim_audit.py",
        "version": VERSION,
        "case_id": draft.get("case_id", ""),
        "summary": {
            "paragraphs": len(paras),
            "claims": len(coverage_rows),
            "results": len(by_id),
            "errors": len(errors),
            "warnings": len(warns),
            "infos": len(infos),
            "blocking": len(blocking),
            "claims_with_evidence": "%d/%d" % (with_ev, len(coverage_rows)),
            "claims_beyond_evidence": len([r for r in coverage_rows if not r["within_evidence"]]),
        },
        "numeric": {
            "numbers_in_text": numeric_counts["in_text"],
            "anchored": numeric_counts["anchored"],
            "restated": numeric_counts["restated"],
            "discussion_numbers": disc_total,
            "discussion_restated": disc_restated,
            "discussion_restated_ratio": round(ratio, 3),
            "novel": numeric_counts["novel"],
            "index_only": numeric_counts["index_only"],
            "derived": numeric_counts["derived"],
            "novel_detail": novel_rows[:50],
            "index_only_detail": index_only_rows[:50],
            "derived_detail": derived_rows[:50],
            "by_paragraph": restated_by_para,
        },
        "structure": {
            "roles_present": seen_roles,
            "missing_required_roles": missing_roles,
        },
        "coverage": coverage_rows,
        "findings": findings,
        "verdict": {
            "pass": not blocking,
            "blocking_codes": sorted({f["code"] for f in blocking}),
            "next_actions": [{"code": f["code"], "where": f["where"],
                              "do": f["suggest"] or f["detail"]}
                             for f in blocking[:8]],
        },
    }

    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(payload + "\n", encoding="utf-8")

    if args.json:
        print(payload)
    else:
        s = report["summary"]
        print("case: %s" % (report["case_id"] or "(none)"))
        print("paragraphs %d  claims %d  results %d" % (s["paragraphs"], s["claims"], s["results"]))
        print("claims with evidence: %s   claims beyond evidence: %d"
              % (s["claims_with_evidence"], s["claims_beyond_evidence"]))
        n = report["numeric"]
        print("numbers in text: %d  anchored: %d  restated: %d  novel: %d  index-only: %d  derived: %d"
              % (n["numbers_in_text"], n["anchored"], n["restated"],
                 n["novel"], n["index_only"], n["derived"]))
        print("discussion numbers: %d  of which restated: %d (%.0f%%)"
              % (n["discussion_numbers"], n["discussion_restated"],
                 n["discussion_restated_ratio"] * 100))
        print("errors %d  warnings %d  infos %d  blocking %d"
              % (s["errors"], s["warnings"], s["infos"], s["blocking"]))
        for f in blocking[:12]:
            print("  [BLOCK] %-28s %-22s %s" % (f["code"], json.dumps(f["where"], ensure_ascii=False), f["detail"]))
        rest = [f for f in findings if not f["blocking"]][:8]
        for f in rest:
            print("  [%-5s] %-28s %-22s %s" % (f["severity"], f["code"],
                                                json.dumps(f["where"], ensure_ascii=False), f["detail"]))
        if args.out:
            print("report:", args.out)
        print("VERDICT:", "PASS" if report["verdict"]["pass"] else "FAIL (fix blocking first)")

    return 0 if report["verdict"]["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
