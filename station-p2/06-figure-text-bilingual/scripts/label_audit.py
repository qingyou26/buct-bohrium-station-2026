#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""label_audit.py — 科研图文字修正 + 中英双语的核对器（纯标准库）。

输入：
  --plan      work/label_plan.json      标签映射表：错→对、zh/en/bilingual 三版本、版式与不变量
  --observed  work/after_labels.json     从最终图稿逐字读回的全部标签
  --before    work/before_labels.json    改前全部标签（用于证明“非目标标签未变”）
  --case      /input/case.json           可选；用于交叉核对 provided 是否照抄案例给定文本

检查：
  1. 标签映射：id、before、provided（案例给定）、text（计划文字）一致性；不得擅改/删限定语
  2. 符号/单位：sci_symbols.scan_text 扫描 μ、°C、m⁻²、上下标、数值-单位空格等
  3. 语言版本：zh / en / bilingual；中英对照两侧齐全；数字 token 对齐
  4. 排版：行宽（em）、行数、字号下限、同角色字号一致、bbox 重叠/间距/出界
  5. 不变量：非目标标签逐字不变；计划里声明的颜色/结构不变量 before == after
  6. 输出：JSON 报告 + Markdown 标签核对表

退出码：0 = 无阻塞（strict 模式下警告也算阻塞）；1 = 有阻塞；2 = 用法/读取错误。
"""

import argparse
import json
import math
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
SKILL_ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from sci_symbols import load_rule_data, load_rules, scan_text, apply_rules, DEFAULT_RULES  # noqa: E402

VERSION = "1.0"
DEFAULT_DOC = "https://github.com/PENDING"

LANG_ALIASES = {
    "zh": "zh", "cn": "zh", "chinese": "zh", "中文": "zh", "zh-cn": "zh", "zh-hans": "zh",
    "简体中文": "zh", "中文（简体）": "zh",
    "en": "en", "english": "en", "英文": "en", "en-us": "en", "en-gb": "en",
    "bilingual": "bilingual", "both": "bilingual", "zh-en": "bilingual", "en-zh": "bilingual",
    "zh+en": "bilingual", "双语": "bilingual", "中英": "bilingual", "中英双语": "bilingual",
    "中英对照": "bilingual",
}

CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
LATIN_RE = re.compile(r"[A-Za-z]")
WS_RE = re.compile(r"\s+")
SUP_TO_NORMAL = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺", "0123456789-+")
SUP_RUN_RE = re.compile(r"[⁻⁰¹²³⁴⁵⁶⁷⁸⁹⁺]+")

LAYOUT_ERROR_CODES = {
    "E_OUT_OF_BOUNDS", "E_OVERLAP", "E_LINE_TOO_WIDE", "E_TOO_MANY_LINES",
    "E_FONT_TOO_SMALL", "E_FONT_MISMATCH", "E_LABEL_OVERLAP", "E_BBOX_FORMAT",
}

LANGUAGE_ERROR_CODES = {
    "E_LANGUAGE_VERSION", "E_BILINGUAL_INCOMPLETE", "E_BILINGUAL_SIDE_MISSING",
    "E_OBSERVED_LANGUAGE", "E_OBSERVED_BILINGUAL",
}


class UsageError(Exception):
    pass


# --------------------------------------------------------------------------- #
# basic helpers
# --------------------------------------------------------------------------- #

def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write_text(path, text):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")


def norm_lang(value):
    if value is None:
        return None
    s = str(value).strip().lower().replace("_", "-")
    if s in LANG_ALIASES:
        return LANG_ALIASES[s]
    if "zh" in s and "en" in s:
        return "bilingual"
    if s.startswith("zh"):
        return "zh"
    if s.startswith("en"):
        return "en"
    return None


def content_key(text):
    """内容比较键：NFC、NBSP/全角空格→空格、删除所有空白。用于容忍换行/字距调整。"""
    if text is None:
        return ""
    s = unicodedata.normalize("NFC", str(text))
    s = s.replace("\u00a0", " ").replace("\u3000", " ").replace("\u200b", "")
    return WS_RE.sub("", s)


def has_cjk(text):
    return bool(text and CJK_RE.search(text))


def has_latin(text):
    return bool(text and LATIN_RE.search(text))


def display_em(text, charw):
    """按字符类别估算文本宽度（em）。CJK/全角=1.0，ASCII=0.55，空格=0.3，其他=0.8。"""
    total = 0.0
    if not text:
        return 0.0
    for ch in text:
        if ch.isspace():
            total += float(charw.get("space", 0.3))
        elif unicodedata.east_asian_width(ch) in ("W", "F"):
            total += float(charw.get("cjk", 1.0))
        elif ord(ch) < 128:
            total += float(charw.get("ascii", 0.55))
        else:
            total += float(charw.get("other", 0.8))
    return total


def as_text_list(value):
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, (list, tuple)):
        out = []
        for v in value:
            if isinstance(v, str):
                out.append(v)
            elif isinstance(v, (int, float)) and not isinstance(v, bool):
                out.append(str(v))
            elif isinstance(v, dict):
                out.extend(as_text_list(v))
        return out
    if isinstance(value, dict):
        out = []
        for v in value.values():
            out.extend(as_text_list(v))
        return out
    return [str(value)]


def _text_dict(raw, target_lang):
    """把 label 的 text/provided 归一为 {zh,en,bilingual}。"""
    if raw is None:
        return {}
    if isinstance(raw, str):
        if target_lang in ("zh", "en"):
            return {target_lang: raw}
        return {"bilingual": raw}
    if isinstance(raw, dict):
        out = {}
        for k, v in raw.items():
            if v is None:
                continue
            kl = norm_lang(k)
            if kl and isinstance(v, str):
                out[kl] = v
            elif kl and not isinstance(v, str) and isinstance(v, (int, float)):
                out[kl] = str(v)
        return out
    return {}


def mk_issue(code, severity, message, label_id=None, detail=None):
    d = {"code": code, "severity": severity, "message": message}
    if label_id is not None:
        d["label_id"] = label_id
    if detail is not None:
        d["detail"] = detail
    return d


# --------------------------------------------------------------------------- #
# scientific tokens
# --------------------------------------------------------------------------- #

def number_tokens(text):
    """数字 token 计数器（把上标、科学计数法、千分位归一）。"""
    if not text:
        return Counter()
    s = unicodedata.normalize("NFC", str(text)).replace("µ", "μ").replace("−", "-")
    s = SUP_RUN_RE.sub(lambda m: "^" + m.group(0).translate(SUP_TO_NORMAL), s)
    s = WS_RE.sub("", s)
    toks = []
    for m in re.finditer(r"[±]?\d+(?:[.,]\d+)*(?:\^[-+]?\d+)?", s):
        t = m.group(0)
        core = t.lstrip("±")
        if re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?(?:\^[-+]?\d+)?", core):
            t = t.replace(",", "")
        else:
            t = t.replace(",", ".")
        toks.append(t)
    return Counter(toks)


def build_unit_re(units):
    uniq = sorted({u for u in units if isinstance(u, str) and u}, key=len, reverse=True)
    if not uniq:
        return None
    pat = "(?:" + "|".join(re.escape(u) for u in uniq) + ")(?![A-Za-zμµ])"
    return re.compile(pat)


def unit_tokens(text, unit_re):
    """只统计紧跟数值的单位 token（降低把普通单词误当单位的概率）。"""
    if not text or unit_re is None:
        return Counter()
    s = unicodedata.normalize("NFC", str(text)).replace("µ", "μ").replace("℃", "°C").replace("−", "-")
    toks = []
    num_re = re.compile(r"\d+(?:[.,]\d+)*(?:[⁻⁰¹²³⁴⁵⁶⁷⁸⁹]+|\^[-+]?\d+)?")
    for m in num_re.finditer(s):
        tail = s[m.end():]
        if not tail:
            continue
        tail = tail.lstrip()
        um = unit_re.match(tail)
        if um:
            toks.append(um.group(0))
    return Counter(toks)


def token_delta(a, b, unit_re):
    an, bn = number_tokens(a), number_tokens(b)
    au, bu = unit_tokens(a, unit_re), unit_tokens(b, unit_re)
    return {
        "numbers_missing": sorted((an - bn).elements()),
        "numbers_added": sorted((bn - an).elements()),
        "units_missing": sorted((au - bu).elements()),
        "units_added": sorted((bu - au).elements()),
    }


def has_letters(text):
    return has_cjk(text) or has_latin(text)


# --------------------------------------------------------------------------- #
# misspelling scanner (advisory only)
# --------------------------------------------------------------------------- #

def scan_misspellings(text, word_rules, zh_rules):
    hits = []
    if not text:
        return hits
    for r in word_rules:
        w = r.get("wrong", "")
        if not w:
            continue
        if re.search(r"[A-Za-z]", w):
            pat = r"(?i)(?<![A-Za-z])" + re.escape(w) + r"(?![A-Za-z])"
        else:
            pat = re.escape(w)
        for m in re.finditer(pat, text):
            hits.append({
                "rule_id": r.get("id", ""), "wrong": m.group(0), "right": r.get("right", ""),
                "note": r.get("note", ""), "start": m.start(), "end": m.end(),
                "severity": "warn",
            })
    for r in zh_rules:
        w = r.get("wrong", "")
        if not w:
            continue
        for m in re.finditer(re.escape(w), text):
            hits.append({
                "rule_id": r.get("id", ""), "wrong": m.group(0), "right": r.get("right", ""),
                "note": r.get("note", ""), "start": m.start(), "end": m.end(),
                "severity": "warn",
            })
    hits.sort(key=lambda h: (h["start"], h["end"], h["rule_id"]))
    return hits


# --------------------------------------------------------------------------- #
# geometry
# --------------------------------------------------------------------------- #

def parse_rect(value):
    """[x, y, width, height] 或 {"x","y","width"|"w","height"|"h"}；非法返回 None。"""
    try:
        if isinstance(value, dict):
            x = value.get("x")
            y = value.get("y")
            w = value.get("width", value.get("w"))
            h = value.get("height", value.get("h"))
        elif isinstance(value, (list, tuple)) and len(value) == 4:
            x, y, w, h = value
        else:
            return None
        x, y, w, h = float(x), float(y), float(w), float(h)
    except (TypeError, ValueError):
        return None
    if w <= 0 or h <= 0:
        return None
    return (x, y, w, h)


def edges(rect):
    x, y, w, h = rect
    return x, y, x + w, y + h


def rect_overlap(a, b, tol):
    ax0, ay0, ax1, ay1 = edges(a)
    bx0, by0, bx1, by1 = edges(b)
    ix = min(ax1, bx1) - max(ax0, bx0)
    iy = min(ay1, by1) - max(ay0, by0)
    if ix > tol and iy > tol:
        return {"overlap_w": round(ix, 2), "overlap_h": round(iy, 2), "area": round(ix * iy, 2)}
    return None


def rect_gap(a, b):
    ax0, ay0, ax1, ay1 = edges(a)
    bx0, by0, bx1, by1 = edges(b)
    dx = max(0.0, max(ax0, bx0) - min(ax1, bx1))
    dy = max(0.0, max(ay0, by0) - min(ay1, by1))
    return math.hypot(dx, dy)


# --------------------------------------------------------------------------- #
# cas   cross-check
# --------------------------------------------------------------------------- #

def find_case_language(case):
    if not isinstance(case, dict):
        return None
    for key in ("language", "output_language", "target_language", "lang", "language_version"):
        v = case.get(key)
        if isinstance(v, str) and norm_lang(v):
            return norm_lang(v)
    req = case.get("requirements") or case.get("output_requirements")
    if isinstance(req, dict):
        for key in ("language", "output_language", "target_language"):
            v = req.get(key)
            if isinstance(v, str) and norm_lang(v):
                return norm_lang(v)
    return None


def extract_case_texts(case):
    """尽力从 case 里取“案例给定的正确文字”（只识别保守的字段名）。

    返回 {label_id: {"zh"/"en": text}} 或 {label_id: {"__string__": text}}；
    识别不到时返回 None（不报错，只在报告里注明未交叉核对）。
    """
    if not isinstance(case, dict):
        return None
    labels = None
    for key in ("labels", "target_labels", "items", "edits"):
        if isinstance(case.get(key), list):
            labels = case[key]
            break
    if not labels:
        return None
    out = {}
    recognized = 0
    for lab in labels:
        if not isinstance(lab, dict):
            continue
        lid = lab.get("label_id") or lab.get("id")
        if lid is None:
            continue
        raw = None
        for key in ("correct", "correct_text", "text_correct", "corrected", "approved_text"):
            if lab.get(key) is not None:
                raw = lab[key]
                break
        if raw is None:
            continue
        if isinstance(raw, str):
            out[str(lid)] = {"__string__": raw}
            recognized += 1
        elif isinstance(raw, dict):
            d = {}
            for k, v in raw.items():
                kl = norm_lang(k)
                if kl and isinstance(v, str):
                    d[kl] = v
            if d:
                out[str(lid)] = d
                recognized += 1
    return out if recognized else None


def extract_case_before(case):
    if not isinstance(case, dict):
        return {}
    labels = None
    for key in ("labels", "target_labels", "items", "edits"):
        if isinstance(case.get(key), list):
            labels = case[key]
            break
    out = {}
    if not labels:
        return out
    for lab in labels:
        if not isinstance(lab, dict):
            continue
        lid = lab.get("label_id") or lab.get("id")
        if lid is None:
            continue
        for key in ("before", "wrong", "old", "text_wrong", "incorrect"):
            if lab.get(key) is not None:
                vals = as_text_list(lab[key])
                if vals:
                    out[str(lid)] = vals
                break
    return out


# --------------------------------------------------------------------------- #
# ledger loading
# --------------------------------------------------------------------------- #

def load_ledger(path):
    """读标签台账：列表或 {"labels": [...]}；返回 (id->text, meta, duplicates)。"""
    data = read_json(path)
    meta = {}
    rows = data
    if isinstance(data, dict):
        rows = None
        for key in ("labels", "rows", "items"):
            if isinstance(data.get(key), list):
                rows = data[key]
                break
        if rows is None and ("text" in data or "label_id" in data):
            rows = [data]
        meta = {k: v for k, v in data.items() if k not in ("labels", "rows", "items")}
    if not isinstance(rows, list):
        raise UsageError("ledger {} is neither a list nor {{'labels': [...]}}".format(path))
    out = {}
    dups = []
    src_map = {}
    for i, row in enumerate(rows):
        if isinstance(row, dict):
            lid = row.get("label_id") or row.get("id") or row.get("labelId")
            if lid is None:
                lid = "#{}".format(i + 1)
            text = None
            for key in ("text", "observed", "observed_text", "text_after", "label",
                        "value", "label_text", "text_before", "before"):
                if row.get(key) is not None and isinstance(row[key], str):
                    text = row[key]
                    break
            if text is None:
                text = ""
            src = row.get("source")
            if src:
                src_map[str(lid)] = src
        elif isinstance(row, (list, tuple)) and len(row) >= 2:
            lid, text = row[0], row[1]
        else:
            continue
        lid, text = str(lid), str(text)
        if lid in out:
            dups.append(lid)
            continue
        out[lid] = text
    if not (meta.get("source") or meta.get("observed_source") or meta.get("read_from")):
        srcs = [v for v in src_map.values() if v]
        if srcs:
            meta["source"] = srcs[0]
    meta["_row_sources"] = src_map
    return out, meta, dups


# --------------------------------------------------------------------------- #
# main audit
# --------------------------------------------------------------------------- #

def audit(plan, observed, observed_meta, observed_dups, before, before_meta, before_dups,
          case, rules, misspell, typo, unit_re):
    note = plan.get("note") or (case or {}).get("note") or ""
    case_id = plan.get("case_id") or (case or {}).get("case_id")
    plan_lang = norm_lang(plan.get("language") or plan.get("output_language")
                          or plan.get("target_language"))
    case_lang = find_case_language(case)
    if plan_lang is None:
        plan_lang = case_lang
    if plan_lang is None:
        raise UsageError("plan 缺少 language（zh / en / bilingual）")

    labels = plan.get("labels")
    if not isinstance(labels, list) or not labels:
        raise UsageError("plan 缺少 labels（至少一个目标标签）")

    figure = plan.get("figure") if isinstance(plan.get("figure"), dict) else {}
    fig_w = figure.get("width")
    fig_h = figure.get("height")
    dpi = figure.get("dpi", 96) or 96
    try:
        dpi = float(dpi)
    except (TypeError, ValueError):
        dpi = 96.0
    typo_unit = str(plan.get("typography_unit") or "pt").lower()
    if typo_unit not in ("pt", "px"):
        typo_unit = "pt"
    symbol_policy = plan.get("symbol_policy") or "copy_exact"
    if symbol_policy not in ("copy_exact", "normalize_units"):
        symbol_policy = "copy_exact"
    apply_sevs = plan.get("symbol_rules_apply") or ["error"]
    if isinstance(apply_sevs, str):
        apply_sevs = [s.strip() for s in apply_sevs.split(",") if s.strip()]
    apply_sevs = {str(s) for s in apply_sevs}

    join = plan.get("bilingual_join")
    if join is None:
        join = "\n"
    order = plan.get("bilingual_order") or ["zh", "en"]
    if not isinstance(order, list) or sorted(order) != ["en", "zh"]:
        order = ["zh", "en"]
    min_gap = float(plan.get("min_gap_px", typo.get("min_gap_px", 2)) or 2)
    bbox_tol = float(typo.get("bbox_tolerance_px", 0.5))
    overflow_factor = float(typo.get("overflow_factor", 1.1))
    line_tol = float(typo.get("line_width_tolerance", 1.02))
    charw = typo.get("char_width_em", {"cjk": 1.0, "space": 0.3, "ascii": 0.55, "other": 0.8})
    role_defaults = typo.get("role_defaults", {})
    default_role = role_defaults.get("default", {"max_line_em": 18, "max_lines": 2, "min_font_pt": 7})
    lh_default = float(typo.get("line_height_default", 1.2))
    lh_range = typo.get("line_height_range", [1.0, 1.8])
    font_tol = float(typo.get("font_spread_tolerance_pt", 1.0))

    word_rules = misspell.get("word_rules", [])
    zh_rules = misspell.get("zh_rules", [])

    global_issues = []
    rows = []
    label_infos = []
    mapping = []
    applied_policy = []

    seen_ids = {}
    for i, lab in enumerate(labels):
        if not isinstance(lab, dict):
            global_issues.append(mk_issue("E_LABEL_FORMAT", "error",
                                          "labels[{}] 不是对象".format(i)))
            continue

        lid = lab.get("label_id") or lab.get("id")
        if lid is None:
            lid = "L{:02d}".format(i + 1)
            lbl_id_for_issue = lid
        else:
            lid = str(lid)
            lbl_id_for_issue = lid
        locator = lab.get("locator") or lab.get("position") or lab.get("object") or ""
        layout = lab.get("layout") if isinstance(lab.get("layout"), dict) else {}
        role = lab.get("role") or layout.get("role") or "default"
        req_lang = norm_lang(lab.get("language") or lab.get("target_language")) or plan_lang
        if req_lang not in ("zh", "en", "bilingual"):
            raise UsageError("plan language 无法识别: {!r}".format(
                lab.get("language") or lab.get("target_language") or plan_lang))
        exempt = bool(lab.get("language_exempt", layout.get("language_exempt", False)))
        before_list = as_text_list(lab.get("before") if lab.get("before") is not None
                                   else lab.get("wrong"))
        provided_raw = _text_dict(lab.get("provided") if lab.get("provided") is not None
                                  else lab.get("source_text"), req_lang)
        provided_eff = {}
        for k, v in provided_raw.items():
            if symbol_policy == "normalize_units":
                nv, ap = apply_rules(v, rules, apply_sevs)
                provided_eff[k] = nv
                for a in ap:
                    a2 = dict(a)
                    a2["label_id"] = lid
                    a2["field"] = k
                    applied_policy.append(a2)
            else:
                provided_eff[k] = v
        texts = _text_dict(lab.get("text") if lab.get("text") is not None else lab.get("after"),
                           req_lang)

        issues = []
        if lid in seen_ids:
            issues.append(mk_issue("E_DUPLICATE_LABEL_ID", "error",
                                   "label_id 重复", lid))
        seen_ids[lid] = True
        if not (lab.get("label_id") or lab.get("id")):
            issues.append(mk_issue("E_LABEL_NO_ID", "error", "缺少 label_id", lid))
        if not before_list:
            issues.append(mk_issue("E_NO_BEFORE", "warn",
                                   "没有记录原图中的错误文字（before），映射无法核对", lid))
        if not locator:
            issues.append(mk_issue("E_NO_LOCATOR", "warn", "缺少 locator（位置/对象说明）", lid))

        # --- provided signatures (for advisory downgrade; per-label only) ---
        label_provided_sigs = set()
        for pv in provided_raw.values():
            for h in scan_text(pv, rules):
                label_provided_sigs.add((h["rule_id"], content_key(h["match"])))
            for h in scan_misspellings(pv, word_rules, zh_rules):
                label_provided_sigs.add(("MISS:" + h["rule_id"], content_key(h["wrong"])))

        # --- per-language text vs provided ---
        sides = {}
        for side in ("zh", "en"):
            if req_lang not in (side, "bilingual"):
                continue
            t = texts.get(side)
            p = provided_eff.get(side)
            if t is None:
                issues.append(mk_issue("E_MISSING_TEXT", "error",
                                       "缺少 {} 版本的 text（计划输出文字）".format(side), lid,
                                       {"side": side}))
            if p is None:
                sev = "warn" if exempt else "error"
                issues.append(mk_issue("E_NO_PROVIDED", sev,
                                       "案例未给出 {} 版本的 provided（正确文字来源）".format(side),
                                       lid, {"side": side}))
            if t is not None and p is not None and content_key(t) != content_key(p):
                delta = token_delta(p, t, unit_re)
                issues.append(mk_issue(
                    "E_TEXT_DEVIATES", "error",
                    "{} 版本文字与案例给定文本不一致".format(side), lid,
                    {"side": side, "provided": p, "text": t,
                     "whitespace_only": content_key(t) == content_key(p) and t != p,
                     "token_delta": delta}))
                if delta["numbers_missing"] or delta["units_missing"]:
                    issues.append(mk_issue(
                        "E_TOKEN_LOST", "error",
                        "{} 版本相对案例给定文本少了数字/单位（疑似删科学限定语）".format(side),
                        lid, {"side": side, "missing": delta}))
                if delta["numbers_added"] or delta["units_added"]:
                    issues.append(mk_issue(
                        "E_TOKEN_ADDED", "error",
                        "{} 版本相对案例给定文本多了数字/单位".format(side), lid,
                        {"side": side, "added": delta}))
            sides[side] = t if t is not None else p

        # --- expected text + bilingual alignment ---
        expected = None
        bilingual_ok = None
        if req_lang == "bilingual":
            zh_side = sides.get("zh")
            en_side = sides.get("en")
            if zh_side is None:
                issues.append(mk_issue("E_BILINGUAL_INCOMPLETE", "error",
                                       "双语版本缺少中文侧", lid))
            if en_side is None:
                issues.append(mk_issue("E_BILINGUAL_INCOMPLETE", "error",
                                       "双语版本缺少英文侧", lid))
            composed = None
            if zh_side is not None and en_side is not None:
                parts = {"zh": zh_side, "en": en_side}
                composed = join.join(parts[k] for k in order)
            bt = texts.get("bilingual")
            bp = provided_eff.get("bilingual")
            if bt is None:
                issues.append(mk_issue("E_MISSING_TEXT", "error",
                                       "缺少 text.bilingual（双语显示串）", lid,
                                       {"side": "bilingual"}))
            if bt is not None and bp is not None and content_key(bt) != content_key(bp):
                issues.append(mk_issue(
                    "E_TEXT_DEVIATES", "error",
                    "bilingual 版本文字与案例给定文本不一致", lid,
                    {"side": "bilingual", "provided": bp, "text": bt}))
            expected = bt if bt is not None else (bp if bp is not None else composed)
            if expected is None:
                issues.append(mk_issue("E_MISSING_EXPECTED", "error",
                                       "无法得到期望的双语文字", lid))
            if bt is not None and zh_side is not None and en_side is not None:
                c_bt = content_key(bt)
                if content_key(zh_side) not in c_bt:
                    issues.append(mk_issue("E_BILINGUAL_SIDE_MISSING", "error",
                                           "text.bilingual 未包含中文侧内容", lid))
                if content_key(en_side) not in c_bt:
                    issues.append(mk_issue("E_BILINGUAL_SIDE_MISSING", "error",
                                           "text.bilingual 未包含英文侧内容", lid))
                if composed is not None and c_bt != content_key(composed):
                    issues.append(mk_issue(
                        "E_BILINGUAL_FORMAT", "warn",
                        "text.bilingual 与按 bilingual_join/bilingual_order 拼接的结果不同"
                        "（仅格式不同可接受，需确认内容齐全）", lid,
                        {"composed": composed, "text_bilingual": bt}))
            if zh_side is not None and en_side is not None:
                zn, en_ = number_tokens(zh_side), number_tokens(en_side)
                zu, eu = unit_tokens(zh_side, unit_re), unit_tokens(en_side, unit_re)
                biling_errors = []
                if zn != en_:
                    biling_errors.append(mk_issue(
                        "E_BILINGUAL_TOKEN_MISMATCH", "error",
                        "中英两侧的数字 token 不一致（对照表可能漏/多数字）", lid,
                        {"zh_only": sorted((zn - en_).elements()),
                         "en_only": sorted((en_ - zn).elements())}))
                if zu != eu:
                    issues.append(mk_issue(
                        "E_BILINGUAL_UNIT_MISMATCH", "warn",
                        "中英两侧紧跟数值的单位 token 不一致（请人工确认）", lid,
                        {"zh_only": sorted((zu - eu).elements()),
                         "en_only": sorted((eu - zu).elements())}))
                issues.extend(biling_errors)
                bilingual_ok = not biling_errors and bool(zh_side) and bool(en_side)
            else:
                bilingual_ok = False
        else:
            expected = texts.get(req_lang)
            if expected is None:
                expected = provided_eff.get(req_lang)
                issues.append(mk_issue("E_MISSING_TEXT", "error",
                                       "缺少 {} 版本的 text".format(req_lang), lid,
                                       {"side": req_lang}))
            if expected is None:
                issues.append(mk_issue("E_MISSING_EXPECTED", "error",
                                       "无法得到期望文字", lid))

        # --- before mapping sanity ---
        if expected is not None:
            for b in before_list:
                if content_key(b) == content_key(expected):
                    issues.append(mk_issue("E_MAPPING_NOOP", "warn",
                                           "before 与目标文字相同（映射没有变化）", lid,
                                           {"before": b}))

        # --- language heuristics (heuristic; exempt labels skip) ---
        if not exempt:
            if req_lang == "zh" and expected:
                if has_latin(expected) and not has_cjk(expected):
                    issues.append(mk_issue(
                        "E_LANGUAGE_VERSION_ZH", "warn",
                        "中文版未检出汉字（单位/缩写-only 标签可设 language_exempt）", lid))
            if req_lang == "en" and expected and has_cjk(expected):
                issues.append(mk_issue("E_LANGUAGE_VERSION", "error",
                                       "英文版仍含汉字", lid))
            if req_lang == "bilingual":
                if sides.get("en") and has_cjk(sides.get("en")):
                    issues.append(mk_issue("E_LANGUAGE_VERSION", "error",
                                           "双语版的英文侧仍含汉字", lid))
                if sides.get("zh") and has_latin(sides.get("zh")) and not has_cjk(sides.get("zh")):
                    issues.append(mk_issue(
                        "E_LANGUAGE_VERSION_ZH", "warn",
                        "双语版的中文侧未检出汉字（单位/缩写-only 标签可设 language_exempt）", lid))

        # --- symbol / misspelling scans (advisory unless introduced by the plan) ---
        texts_to_scan = []
        if req_lang == "bilingual":
            if sides.get("zh"):
                texts_to_scan.append(("zh", sides["zh"]))
            if sides.get("en"):
                texts_to_scan.append(("en", sides["en"]))
            if expected:
                texts_to_scan.append(("bilingual", expected))
        else:
            if expected:
                texts_to_scan.append((req_lang, expected))
        symbol_hits = []
        miss_hits = []
        seen_sym = set()
        seen_miss = set()
        for via, txt in texts_to_scan:
            for h in scan_text(txt, rules):
                key = (h["rule_id"], content_key(h["match"]))
                if key in seen_sym:
                    continue
                seen_sym.add(key)
                hh = dict(h)
                hh["via"] = via
                hh["provided_also"] = key in label_provided_sigs
                if hh["provided_also"]:
                    hh["severity"] = "warn"
                symbol_hits.append(hh)
                if hh["severity"] == "error":
                    issues.append(mk_issue(
                        "E_SYMBOL_UNIT", "error",
                        "符号/单位不规范：{}（{} → {}）".format(hh["title"], hh["match"], hh["suggestion"]),
                        lid, {"rule_id": h["rule_id"], "match": h["match"],
                              "suggestion": h["suggestion"], "via": via}))
                elif not hh["provided_also"]:
                    issues.append(mk_issue(
                        "E_SYMBOL_ADVISORY", "warn",
                        "符号/单位提示：{}（{} → {}）".format(hh["title"], hh["match"], hh["suggestion"]),
                        lid, {"rule_id": h["rule_id"], "match": h["match"],
                              "suggestion": h["suggestion"], "via": via}))
            for h in scan_misspellings(txt, word_rules, zh_rules):
                key = ("MISS:" + h["rule_id"], content_key(h["wrong"]))
                if key in seen_miss:
                    continue
                seen_miss.add(key)
                hh = dict(h)
                hh["via"] = via
                hh["provided_also"] = key in label_provided_sigs
                miss_hits.append(hh)
                issues.append(mk_issue(
                    "E_MISSPELLING_HINT", "warn",
                    "常见错拼提示：{} → {}（以案例给定文本为准）".format(h["wrong"], h["right"]),
                    lid, {"rule_id": h["rule_id"], "wrong": h["wrong"],
                          "right": h["right"], "via": via,
                          "provided_also": hh["provided_also"]}))
        symbols_ok = not any(h["severity"] == "error" for h in symbol_hits)

        # --- observed (text read back from the final figure) ---
        observed_text = observed.get(lid)
        text_match = None
        if observed_text is None:
            issues.append(mk_issue("E_NO_OBSERVATION", "error",
                                   "改后标签台账里没有这个标签（无法证明已修正）", lid))
        else:
            if expected is not None:
                text_match = content_key(observed_text) == content_key(expected)
                if not text_match:
                    delta = token_delta(expected, observed_text, unit_re)
                    issues.append(mk_issue(
                        "E_OBSERVED_MISMATCH", "error",
                        "最终图稿读回的文字与期望不一致", lid,
                        {"expected": expected, "observed": observed_text,
                         "token_delta": delta}))
            c_obs = content_key(observed_text)
            c_exp = content_key(expected or "")
            for b in before_list:
                cb = content_key(b)
                if not cb or cb in c_exp:
                    continue
                if len(cb) >= 4 and cb in c_obs:
                    issues.append(mk_issue(
                        "E_RESIDUE", "error",
                        "改后文字仍残留原错误文本片段", lid,
                        {"before": b, "observed": observed_text}))
            if not exempt:
                if req_lang == "en" and has_cjk(observed_text):
                    issues.append(mk_issue("E_OBSERVED_LANGUAGE", "error",
                                           "最终英文标签含汉字", lid))
                if req_lang == "zh" and has_latin(observed_text) and not has_cjk(observed_text):
                    issues.append(mk_issue("E_LANGUAGE_VERSION_ZH", "warn",
                                           "最终中文标签未检出汉字", lid))
                if req_lang == "bilingual":
                    if sides.get("zh") and content_key(sides["zh"]) not in c_obs:
                        issues.append(mk_issue("E_OBSERVED_BILINGUAL", "error",
                                               "最终图稿缺少中文侧", lid))
                    if sides.get("en") and content_key(sides["en"]) not in c_obs:
                        issues.append(mk_issue("E_OBSERVED_BILINGUAL", "error",
                                               "最终图稿缺少英文侧", lid))
            # bilingual_ok also reflects the final figure
            if req_lang == "bilingual" and sides.get("zh") and sides.get("en"):
                obs_ok = (content_key(sides["zh"]) in c_obs
                          and content_key(sides["en"]) in c_obs)
                bilingual_ok = bool(bilingual_ok) and obs_ok

        lang_errs = [i for i in issues if i["severity"] == "error"
                     and i["code"] in LANGUAGE_ERROR_CODES]
        language_ok = None if exempt else (len(lang_errs) == 0)

        row = {
            "label_id": lid,
            "locator": locator,
            "role": role,
            "language": req_lang,
            "language_exempt": exempt,
            "before": before_list,
            "provided": provided_eff,
            "provided_raw": provided_raw,
            "expected": expected,
            "observed": observed_text,
            "text_match": text_match,
            "language_ok": language_ok,
            "symbols_ok": symbols_ok,
            "bilingual_ok": bilingual_ok if req_lang == "bilingual" else None,
            "layout_ok": None,
            "observed_source": (observed_meta.get("_row_sources") or {}).get(lid)
                               or observed_meta.get("source"),
            "symbol_hits": symbol_hits,
            "misspelling_hits": miss_hits,
            "issues": issues,
            "verdict": "fail" if any(i["severity"] == "error" for i in issues) else "pass",
        }
        rows.append(row)
        mapping.append({
            "label_id": lid, "locator": locator, "before": before_list,
            "expected": expected, "language": req_lang,
        })
        label_infos.append({
            "label_id": lid, "role": role, "language": req_lang, "expected": expected,
            "texts": texts, "sides": sides, "provided": provided_eff, "layout": layout,
            "font_layout": {
                k: v for k in (
                    "bbox", "protected_boxes", "font_size", "line_height", "rotation_deg",
                    "font_required", "font_used", "max_line_em", "max_lines", "min_font_pt")
                if (v := layout.get(k, lab.get(k))) is not None
            },
            "source": lab.get("source") or "",
        })

    # ------------------------------------------------------------------ #
    # layout checks
    # ------------------------------------------------------------------ #
    global_protected = []
    raw_gp = plan.get("protected_boxes")
    if raw_gp is None and isinstance(figure.get("protected_boxes"), list):
        raw_gp = figure.get("protected_boxes")
    if isinstance(raw_gp, list):
        for idx, pb in enumerate(raw_gp):
            r = parse_rect(pb)
            if r is None:
                global_issues.append(mk_issue("E_BBOX_FORMAT", "error",
                                              "protected_boxes[{}] 无法解析".format(idx)))
            else:
                global_protected.append(r)

    font_groups = defaultdict(list)
    label_boxes = []
    labels_with_bbox = 0
    for row, info in zip(rows, label_infos):
        lid = row["label_id"]
        lf = info["font_layout"]
        expected = row["expected"]
        issues = row["issues"]

        role = info["role"] if info["role"] in role_defaults else "default"
        defaults = dict(default_role)
        defaults.update(role_defaults.get(role, {}))
        max_line_em = lf.get("max_line_em", defaults.get("max_line_em", 18))
        max_lines = lf.get("max_lines", defaults.get("max_lines", 2))
        min_font_pt = lf.get("min_font_pt", defaults.get("min_font_pt", 7))
        try:
            max_line_em = float(max_line_em)
            max_lines = int(max_lines)
            min_font_pt = float(min_font_pt)
        except (TypeError, ValueError):
            max_line_em, max_lines, min_font_pt = 18.0, 2, 7.0

        # text width / line count
        em_widths = []
        if expected:
            lines = expected.split("\n")
            em_widths = [display_em(line, charw) for line in lines]
            wide = [(line, em) for line, em in zip(lines, em_widths)
                    if em > max_line_em * line_tol]
            if wide:
                issues.append(mk_issue(
                    "E_LINE_TOO_WIDE", "error",
                    "有行超出角色行宽上限（{:.1f} em），请按语义换行而不是缩字号".format(max_line_em),
                    lid, {"lines": [{"text": line, "em": round(em, 2)} for line, em in wide],
                          "max_line_em": max_line_em}))
            if len(lines) > max_lines:
                issues.append(mk_issue(
                    "E_TOO_MANY_LINES", "error",
                    "行数超过该角色上限（{} > {}）".format(len(lines), max_lines),
                    lid, {"max_lines": max_lines}))
        else:
            lines = []

        # font size + required/used font
        fs = lf.get("font_size")
        font_px = None
        font_pt = None
        if fs is None:
            issues.append(mk_issue("E_FONT_UNKNOWN", "warn",
                                   "未记录 font_size，无法核查字号下限与溢出", lid))
        else:
            try:
                fs = float(fs)
            except (TypeError, ValueError):
                fs = None
            if fs is not None:
                if typo_unit == "pt":
                    font_pt = fs
                    font_px = fs * dpi / 72.0
                else:
                    font_px = fs
                    font_pt = fs * 72.0 / dpi
                if font_pt < min_font_pt - 1e-6:
                    issues.append(mk_issue(
                        "E_FONT_TOO_SMALL", "error",
                        "字号 {:.1f} pt 低于角色下限 {:.1f} pt".format(font_pt, min_font_pt),
                        lid, {"font_pt": round(font_pt, 2), "min_font_pt": min_font_pt}))
                font_groups[role].append((font_pt, lid))
        required = lf.get("font_required")
        used = lf.get("font_used")
        if required and used:
            if str(required).strip().lower() != str(used).strip().lower():
                issues.append(mk_issue(
                    "E_FONT_MISMATCH", "error",
                    "实际使用字体与案例字体要求不一致", lid,
                    {"font_required": required, "font_used": used}))
        elif required and not used:
            issues.append(mk_issue("E_FONT_UNVERIFIED", "warn",
                                   "案例有字体要求但未记录实际使用字体", lid,
                                   {"font_required": required}))
        lh = lf.get("line_height")
        if lh is not None:
            try:
                lh = float(lh)
                if lh < float(lh_range[0]) or lh > float(lh_range[1]):
                    issues.append(mk_issue("E_LINE_HEIGHT", "warn",
                                           "行距 {:.2f} 超出建议范围 {}".format(lh, lh_range),
                                           lid, {"line_height": lh}))
            except (TypeError, ValueError):
                lh = None
        lh = lh if lh is not None else lh_default

        # bbox geometry
        raw_bbox = lf.get("bbox")
        bbox = parse_rect(raw_bbox) if raw_bbox is not None else None
        if raw_bbox is not None and bbox is None:
            issues.append(mk_issue("E_BBOX_FORMAT", "error",
                                   "bbox 无法解析（应为 [x, y, width, height]）", lid,
                                   {"bbox": raw_bbox}))
        if bbox is None:
            issues.append(mk_issue("E_NO_BBOX", "warn",
                                   "没有 bbox，遮挡与溢出只能靠视觉复核", lid))
        else:
            labels_with_bbox += 1
            x, y, w, h = bbox
            if fig_w is not None and fig_h is not None:
                try:
                    if x < 0 or y < 0 or x + w > float(fig_w) or y + h > float(fig_h):
                        issues.append(mk_issue("E_OUT_OF_BOUNDS", "error",
                                               "文字框超出画布范围", lid,
                                               {"bbox": list(bbox),
                                                "figure": [fig_w, fig_h]}))
                except (TypeError, ValueError):
                    pass
            label_protected = []
            for idx, pb in enumerate(lf.get("protected_boxes") or []):
                r = parse_rect(pb)
                if r is None:
                    issues.append(mk_issue("E_BBOX_FORMAT", "error",
                                           "layout.protected_boxes[{}] 无法解析".format(idx), lid))
                else:
                    label_protected.append(r)
            for category, prot_list in (("global", global_protected),
                                        ("label", label_protected)):
                for idx, pb in enumerate(prot_list):
                    ov = rect_overlap(bbox, pb, bbox_tol)
                    if ov is not None:
                        issues.append(mk_issue(
                            "E_OVERLAP", "error",
                            "文字框与受保护图形区域重叠（{} #{}）".format(category, idx), lid,
                            {"bbox": list(bbox), "protected": list(pb), "overlap": ov}))
                    else:
                        gap = rect_gap(bbox, pb)
                        if gap < min_gap:
                            issues.append(mk_issue(
                                "E_CROWDING", "warn",
                                "文字框与受保护图形区域间距 {:.1f} px < {:.1f} px".format(
                                    gap, min_gap), lid,
                                {"bbox": list(bbox), "protected": list(pb),
                                 "gap_px": round(gap, 2), "min_gap_px": min_gap}))
            label_boxes.append((lid, bbox))

            # text overflow estimate (warn only: metrics are approximations)
            if font_px and em_widths:
                rotation = lf.get("rotation_deg") or 0
                try:
                    rotation = float(rotation)
                except (TypeError, ValueError):
                    rotation = 0
                avail_w, avail_h = w, h
                if abs(rotation) % 180 == 90:
                    avail_w, avail_h = h, w
                est_w = max(em_widths) * font_px
                est_h = len(em_widths) * font_px * lh
                if est_w > avail_w * overflow_factor:
                    issues.append(mk_issue(
                        "E_TEXT_OVERFLOW", "warn",
                        "估算文字宽度 {:.1f} px 超过文字框宽度 {:.1f} px".format(est_w, avail_w),
                        lid, {"est_w_px": round(est_w, 2), "bbox_w": avail_w,
                              "overflow_factor": overflow_factor}))
                if est_h > avail_h * overflow_factor:
                    issues.append(mk_issue(
                        "E_TEXT_OVERFLOW", "warn",
                        "估算文字高度 {:.1f} px 超过文字框高度 {:.1f} px".format(est_h, avail_h),
                        lid, {"est_h_px": round(est_h, 2), "bbox_h": avail_h,
                              "overflow_factor": overflow_factor}))
        row["_bbox"] = bbox

    # pairwise label overlaps
    for i in range(len(label_boxes)):
        for j in range(i + 1, len(label_boxes)):
            lid_a, ba = label_boxes[i]
            lid_b, bb = label_boxes[j]
            ov = rect_overlap(ba, bb, bbox_tol)
            if ov is not None:
                for lid in (lid_a, lid_b):
                    r = next((x for x in rows if x["label_id"] == lid), None)
                    if r is not None:
                        r["issues"].append(mk_issue(
                            "E_LABEL_OVERLAP", "error", "标签文字框与其他标签重叠",
                            lid, {"with": lid_b if lid == lid_a else lid_a, "overlap": ov}))
            else:
                gap = rect_gap(ba, bb)
                if gap < min_gap:
                    for lid in (lid_a, lid_b):
                        r = next((x for x in rows if x["label_id"] == lid), None)
                        if r is not None:
                            r["issues"].append(mk_issue(
                                "E_LABEL_CROWDING", "warn",
                                "标签之间的间距 {:.1f} px < {:.1f} px".format(gap, min_gap),
                                lid, {"with": lid_b if lid == lid_a else lid_a,
                                      "gap_px": round(gap, 2)}))

    # font consistency per role
    for role, items in sorted(font_groups.items()):
        if len(items) < 2:
            continue
        vals = [v for v, _ in items]
        if max(vals) - min(vals) > font_tol + 1e-9:
            global_issues.append(mk_issue(
                "E_FONT_INCONSISTENT", "warn",
                "同一角色（{}）字号不一致：{:.1f}–{:.1f} pt".format(role, min(vals), max(vals)),
                detail={"role": role, "min_pt": min(vals), "max_pt": max(vals),
                        "labels": [lid for _, lid in items]}))

    # finalize rows
    for row in rows:
        layout_codes = [i["code"] for i in row["issues"]
                        if i["severity"] == "error" and i["code"] in LAYOUT_ERROR_CODES]
        row["layout_ok"] = not layout_codes
        row["verdict"] = "fail" if any(i["severity"] == "error" for i in row["issues"]) else "pass"
        row.pop("_bbox", None)

    # ------------------------------------------------------------------ #
    # ledgers: non-target labels must be unchanged; no unexpected labels
    # ------------------------------------------------------------------ #
    target_ids = {r["label_id"] for r in rows}
    if observed_dups:
        global_issues.append(mk_issue("E_LEDGER_DUPLICATE", "error",
                                      "after_labels 里 label_id 重复", detail={"ids": observed_dups}))
    if before_dups:
        global_issues.append(mk_issue("E_LEDGER_DUPLICATE", "error",
                                      "before_labels 里 label_id 重复", detail={"ids": before_dups}))
    if before is None:
        global_issues.append(mk_issue(
            "E_NO_BEFORE_LEDGER", "warn",
            "未提供 before_labels：无法机器核对非目标标签是否保持原样"))
    else:
        for lid, btext in before.items():
            if lid in target_ids:
                if lid not in observed:
                    global_issues.append(mk_issue(
                        "E_TARGET_LABEL_MISSING", "error",
                        "目标标签在改后台账中不存在", detail={"label_id": lid}))
                continue
            if lid not in observed:
                global_issues.append(mk_issue(
                    "E_NON_TARGET_REMOVED", "error",
                    "非目标标签在改后图稿中消失", detail={"label_id": lid, "before": btext}))
            elif content_key(observed[lid]) != content_key(btext):
                global_issues.append(mk_issue(
                    "E_NON_TARGET_CHANGED", "error",
                    "非目标标签文字被改动（本 Skill 只允许改目标标签）",
                    detail={"label_id": lid, "before": btext, "observed": observed[lid]}))
        for lid in target_ids:
            if lid not in before:
                global_issues.append(mk_issue(
                    "E_TARGET_NOT_IN_BEFORE", "warn",
                    "目标标签在改前台账中未出现（请确认不是新增标签）", detail={"label_id": lid}))
        for lid in observed:
            if lid not in before and lid not in target_ids:
                global_issues.append(mk_issue(
                    "E_LABEL_ADDED", "error",
                    "改后图稿出现原图没有、计划也没有的标签",
                    detail={"label_id": lid, "observed": observed[lid]}))
        obs_src = (observed_meta.get("source") or "").strip()
        if not obs_src:
            global_issues.append(mk_issue(
                "E_OBSERVED_SOURCE_MISSING", "warn",
                "after_labels 未记录来源（应写明从哪里读回，如视觉复核最终图稿）"))
        elif not (before_meta.get("source") or "").strip():
            global_issues.append(mk_issue(
                "E_BEFORE_SOURCE_MISSING", "warn",
                "before_labels 未记录来源（原图读取方式）"))

    # plan invariants
    invariants_in = plan.get("invariants")
    invariants_report = []
    if not isinstance(invariants_in, list) or not invariants_in:
        global_issues.append(mk_issue(
            "E_NO_INVARIANTS", "warn",
            "未声明 invariants：没有复核数据、颜色、图例映射、面板结构等非文字元素"))
    else:
        for i, item in enumerate(invariants_in):
            if not isinstance(item, dict):
                global_issues.append(mk_issue("E_INVARIANT_FORMAT", "error",
                                              "invariants[{}] 不是对象".format(i)))
                continue
            iid = item.get("id") or "I{:02d}".format(i + 1)
            prop = item.get("property") or item.get("name") or ""
            verified = item.get("verified_by") or item.get("evidence") or item.get("check")
            has_vals = ("before" in item and "after" in item)
            ok = has_vals and item.get("before") == item.get("after")
            if not prop:
                global_issues.append(mk_issue("E_INVARIANT_INCOMPLETE", "error",
                                              "不变量 {} 缺少 property".format(iid),
                                              detail={"id": iid}))
            if not has_vals:
                global_issues.append(mk_issue("E_INVARIANT_INCOMPLETE", "error",
                                              "不变量 {} 缺少 before/after".format(iid),
                                              detail={"id": iid}))
            elif item.get("before") != item.get("after"):
                global_issues.append(mk_issue(
                    "E_INVARIANT_CHANGED", "error",
                    "不变量 {}（{}）改后与改前不同".format(iid, prop),
                    detail={"id": iid, "property": prop, "before": item.get("before"),
                            "after": item.get("after")}))
            if not verified:
                global_issues.append(mk_issue(
                    "E_INVARIANT_UNVERIFIED", "error",
                    "不变量 {} 缺少 verified_by（怎么确认的）".format(iid),
                    detail={"id": iid}))
            invariants_report.append({
                "id": iid, "property": prop, "before": item.get("before"),
                "after": item.get("after"), "verified_by": verified, "ok": bool(ok and verified),
            })

    # ------------------------------------------------------------------ #
    # case cross-check: plan.provided must copy the case's given text
    # ------------------------------------------------------------------ #
    case_texts = extract_case_texts(case)
    case_before = extract_case_before(case)
    cross = {"compared_labels": 0, "mismatches": 0, "note": ""}
    if case_texts:
        for row in rows:
            lid = row["label_id"]
            c = case_texts.get(lid)
            if not c:
                continue
            plan_prov = row.get("provided") or {}
            plan_raw = row.get("provided_raw") or {}
            compared = False

            def _matches(lang, ctext):
                for d in (plan_prov, plan_raw):
                    if lang in d and content_key(d[lang]) == content_key(ctext):
                        return True
                return False

            def _has(lang):
                return (lang in plan_prov) or (lang in plan_raw)

            if "__string__" in c:
                s = c["__string__"]
                langs = []
                if row["language"] in ("zh", "en"):
                    langs = [row["language"]]
                elif "bilingual" in plan_prov or "bilingual" in plan_raw:
                    langs = ["bilingual"]
                for lang in langs:
                    compared = True
                    if not _has(lang):
                        row["issues"].append(mk_issue(
                            "E_PROVIDED_MISSING_FROM_CASE", "error",
                            "plan.provided 缺少案例给定的 {} 文本".format(lang), lid,
                            {"lang": lang, "case": s}))
                    elif not _matches(lang, s):
                        row["issues"].append(mk_issue(
                            "E_PROVIDED_DEVIATES_FROM_CASE", "error",
                            "plan.provided.{} 与案例给定文本不一致".format(lang), lid,
                            {"lang": lang, "case": s,
                             "plan_provided": plan_prov.get(lang, plan_raw.get(lang))}))
            else:
                for lang, ctext in c.items():
                    compared = True
                    if not _has(lang):
                        row["issues"].append(mk_issue(
                            "E_PROVIDED_MISSING_FROM_CASE", "error",
                            "plan.provided 缺少案例给定的 {} 文本".format(lang), lid,
                            {"lang": lang, "case": ctext}))
                    elif not _matches(lang, ctext):
                        row["issues"].append(mk_issue(
                            "E_PROVIDED_DEVIATES_FROM_CASE", "error",
                            "plan.provided.{} 与案例给定文本不一致".format(lang), lid,
                            {"lang": lang, "case": ctext,
                             "plan_provided": plan_prov.get(lang, plan_raw.get(lang))}))
            if compared:
                cross["compared_labels"] += 1
            row["verdict"] = "fail" if any(i["severity"] == "error" for i in row["issues"]) else "pass"
        mism = sum(1 for r in rows for i in r["issues"]
                   if i["code"] in ("E_PROVIDED_DEVIATES_FROM_CASE",
                                    "E_PROVIDED_MISSING_FROM_CASE"))
        cross["mismatches"] = mism
        cross["note"] = "compared plan.provided against case label.correct"
    else:
        cross["note"] = "case labels/correct fields not recognized; provided not cross-checked"

    # before mapping cross-check (warn only)
    if case_before:
        for row in rows:
            cb = case_before.get(row["label_id"])
            if not cb or not row["before"]:
                continue
            if sorted(content_key(x) for x in cb) != sorted(content_key(x) for x in row["before"]):
                row["issues"].append(mk_issue(
                    "E_BEFORE_DEVIATES_FROM_CASE", "warn",
                    "plan.before 与案例给定的原标签文字不完全一致（可接受：计划可能补充了图中变体）",
                    row["label_id"], {"case": cb, "plan": row["before"]}))
        for row in rows:
            row["verdict"] = "fail" if any(i["severity"] == "error" for i in row["issues"]) else "pass"

    # plan language vs case language
    if case_lang and plan_lang and case_lang != plan_lang:
        global_issues.append(mk_issue(
            "E_PLAN_CASE_LANGUAGE_MISMATCH", "warn",
            "plan.language 与 case.language 不一致", detail={"plan": plan_lang, "case": case_lang}))

    # duplicate before strings across target labels (warn)
    before_map = defaultdict(list)
    for row in rows:
        for b in row["before"]:
            k = content_key(b)
            if k:
                before_map[k].append(row["label_id"])
    for k, ids in before_map.items():
        if len(ids) > 1:
            global_issues.append(mk_issue("E_DUPLICATE_BEFORE", "warn",
                                          "多个目标标签的 before 文字相同", detail={"ids": ids}))

    # ------------------------------------------------------------------ #
    # summary / report
    # ------------------------------------------------------------------ #
    all_issues = list(global_issues)
    for row in rows:
        all_issues.extend(row["issues"])
    blocking = sum(1 for i in all_issues if i["severity"] == "error")
    warnings = sum(1 for i in all_issues if i["severity"] == "warn")
    infos = sum(1 for i in all_issues if i["severity"] == "info")
    checked = sum(1 for r in rows if r["observed"] is not None)
    passed = sum(1 for r in rows if r["verdict"] == "pass")
    layout_err = sum(1 for i in all_issues if i["severity"] == "error"
                     and i["code"] in LAYOUT_ERROR_CODES)

    status = "pass" if blocking == 0 else "fail"

    next_actions = []
    seen_actions = set()
    for i in all_issues:
        if i["severity"] != "error":
            continue
        prefix = "{}: ".format(i.get("label_id")) if i.get("label_id") else "global: "
        action = prefix + i["code"] + " — " + i["message"]
        if action not in seen_actions:
            seen_actions.add(action)
            next_actions.append(action)
    if not next_actions:
        if warnings:
            next_actions.append("no blocking issues; review {} warning(s) before delivery".format(warnings))
        else:
            next_actions.append("no issues; run scripts/contract_check.py and deliver")
    if len(next_actions) > 40:
        next_actions = next_actions[:40] + ["... ({} more; see issues[])".format(len(next_actions) - 40)]

    uncertainty_candidates = [
        {"label_id": i.get("label_id"), "code": i["code"], "message": i["message"]}
        for i in all_issues if i["severity"] in ("warn", "info")
    ]

    report = {
        "tool": "label_audit.py",
        "version": VERSION,
        "note": note,
        "case_id": case_id,
        "language": plan_lang,
        "status": status,
        "summary": {
            "labels_total": len(rows),
            "labels_checked": checked,
            "labels_passed": passed,
            "blocking": blocking,
            "warnings": warnings,
            "infos": infos,
            "layout_errors": layout_err,
            "symbol_rule_hits": sum(1 for r in rows for h in r["symbol_hits"]),
            "misspelling_hits": sum(1 for r in rows for h in r["misspelling_hits"]),
            "observation_complete": checked == len(rows) and len(rows) > 0,
        },
        "policy": {
            "symbol_policy": symbol_policy,
            "symbol_rules_apply": sorted(apply_sevs),
            "bilingual_join": join,
            "bilingual_order": order,
            "typography_unit": typo_unit,
            "figure": {"width": fig_w, "height": fig_h, "dpi": dpi},
            "min_gap_px": min_gap,
        },
        "rows": rows,
        "issues": all_issues,
        "mapping": mapping,
        "layout": {
            "labels_with_bbox": labels_with_bbox,
            "protected_boxes": len(global_protected),
            "role_font_groups": {k: [{"label_id": lid, "font_pt": v} for v, lid in items]
                                 for k, items in sorted(font_groups.items())},
        },
        "invariants": invariants_report,
        "case_crosscheck": cross,
        "symbol_rules_applied": applied_policy,
        "uncertainty_candidates": uncertainty_candidates,
        "next_actions": next_actions,
        "inputs": {
            "plan": "<plan>",
            "case": "<case>" if case is not None else None,
            "before_labels": len(before) if before is not None else None,
            "after_labels": len(observed),
            "after_source": observed_meta.get("source"),
        },
    }
    return report


# --------------------------------------------------------------------------- #
# markdown table
# --------------------------------------------------------------------------- #

def md_cell(value):
    if value is None:
        return "—"
    s = str(value)
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    s = s.replace("\\", "\\\\").replace("|", "\\|")
    s = s.replace("\n", "<br>")
    return s if s else "—"


def mark(value):
    if value is None:
        return "—"
    return "✓" if value else "✗"


def render_table(report):
    lines = []
    lines.append("# 标签核对表 — {}".format(report.get("case_id") or "(no case_id)"))
    lines.append("")
    note = report.get("note")
    if note:
        lines.append("> {}".format(note))
        lines.append("")
    lines.append("- 目标语言版本：{}".format(report.get("language")))
    lines.append("- 审核结论：{}".format(report.get("status")))
    sm = report.get("summary", {})
    lines.append("- 阻塞 / 警告 / 提示：{} / {} / {}".format(
        sm.get("blocking"), sm.get("warnings"), sm.get("infos")))
    lines.append("- 标签数 / 已读回 / 通过：{} / {} / {}".format(
        sm.get("labels_total"), sm.get("labels_checked"), sm.get("labels_passed")))
    lines.append("- 生成工具：label_audit.py v{}".format(report.get("version")))
    lines.append("")
    lines.append("| ID | 位置 | 角色 | 修正前 | 期望文字 | 图中实测 | 文字一致 | 语言版本 | 符号/单位 | 双语对齐 | 排版 | 结论 | 问题代码 |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for r in report.get("rows", []):
        codes = []
        for i in r.get("issues", []):
            if i["code"] not in codes:
                codes.append(i["code"])
        lines.append("| {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} |".format(
            md_cell(r.get("label_id")), md_cell(r.get("locator")), md_cell(r.get("role")),
            md_cell(" / ".join(r.get("before", []))),
            md_cell(r.get("expected")), md_cell(r.get("observed")),
            mark(r.get("text_match")), mark(r.get("language_ok")), mark(r.get("symbols_ok")),
            mark(r.get("bilingual_ok")), mark(r.get("layout_ok")),
            md_cell(r.get("verdict")), md_cell(", ".join(codes) if codes else "—")))
    lines.append("")
    issues = report.get("issues", [])
    errs = [i for i in issues if i["severity"] == "error"]
    if errs:
        lines.append("## 阻塞项")
        lines.append("")
        for i in errs[:40]:
            who = i.get("label_id") or "global"
            lines.append("- **{}** `{}`：{}".format(who, i["code"], i["message"]))
        if len(errs) > 40:
            lines.append("- … 另有 {} 项，见 JSON 报告".format(len(errs) - 40))
        lines.append("")
    warns = [i for i in issues if i["severity"] == "warn"]
    if warns:
        lines.append("## 警告（需人工确认）")
        lines.append("")
        for i in warns[:40]:
            who = i.get("label_id") or "global"
            lines.append("- **{}** `{}`：{}".format(who, i["code"], i["message"]))
        if len(warns) > 40:
            lines.append("- … 另有 {} 项，见 JSON 报告".format(len(warns) - 40))
        lines.append("")
    inv = report.get("invariants") or []
    if inv:
        lines.append("## 不变量复核")
        lines.append("")
        lines.append("| ID | 属性 | before == after | 复核方式 |")
        lines.append("|---|---|---|---|")
        for it in inv:
            lines.append("| {} | {} | {} | {} |".format(
                md_cell(it.get("id")), md_cell(it.get("property")),
                "✓" if it.get("ok") else "✗", md_cell(it.get("verified_by"))))
        lines.append("")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def load_resource_dir(path):
    d = Path(path)
    try:
        rules = load_rules(d / "units-symbols.json")
        unit_data = load_rule_data(d / "units-symbols.json")
        misspell = read_json(d / "common-misspellings.json")
        typo = read_json(d / "typography-rules.json")
    except Exception as e:  # noqa: BLE001 - CLI boundary
        raise UsageError("cannot load resources from {}: {}".format(d, e))
    unit_re = build_unit_re(unit_data.get("unit_tokens", []))
    return rules, unit_re, misspell, typo


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # pragma: no cover
            pass

    ap = argparse.ArgumentParser(description="audit scientific figure label corrections and bilingual text")
    ap.add_argument("--plan", default="/app/work/label_plan.json")
    ap.add_argument("--observed", default="/app/work/after_labels.json",
                    help="labels read back from the final figure")
    ap.add_argument("--before", default=None,
                    help="labels read from the original figure (non-target invariance)")
    ap.add_argument("--case", default=None, help="optional /input/case.json for cross-checks")
    ap.add_argument("--resources", default=str(SKILL_ROOT / "resources"))
    ap.add_argument("--report-out", default=None)
    ap.add_argument("--table-out", default=None)
    ap.add_argument("--strict", action="store_true", help="treat warnings as failures")
    a = ap.parse_args(argv)

    try:
        plan = read_json(a.plan)
        if not isinstance(plan, dict):
            raise UsageError("plan must be a JSON object")
        rules, unit_re, misspell, typo = load_resource_dir(a.resources)
        try:
            observed, observed_meta, observed_dups = load_ledger(a.observed)
        except FileNotFoundError:
            raise UsageError("observed ledger not found: {} (read labels back from the final figure first)"
                             .format(a.observed))
        before = before_meta = None
        before_dups = []
        if a.before:
            try:
                before, before_meta, before_dups = load_ledger(a.before)
            except FileNotFoundError:
                raise UsageError("before ledger not found: {}".format(a.before))
        case = None
        if a.case:
            try:
                case = read_json(a.case)
            except FileNotFoundError:
                print("WARN: case not found, skipped cross-check: {}".format(a.case), file=sys.stderr)
            except Exception as e:  # noqa: BLE001
                print("WARN: case unreadable, skipped cross-check: {}".format(e), file=sys.stderr)
        report = audit(plan, observed, observed_meta, observed_dups,
                       before, before_meta or {}, before_dups,
                       case, rules, misspell, typo, unit_re)
        report["inputs"]["plan"] = str(a.plan)
        report["inputs"]["case"] = str(a.case) if case is not None else None
        report["inputs"]["before_labels"] = str(a.before) if a.before else None
        report["inputs"]["after_labels"] = str(a.observed)

        if a.strict and report["summary"]["warnings"] > 0:
            report["status"] = "fail"
            report["strict"] = True
            report["next_actions"] = ["strict mode: resolve warnings before delivery"] + \
                                     report.get("next_actions", [])

        plan_dir = Path(a.plan).resolve().parent
        report_out = Path(a.report_out) if a.report_out else plan_dir / "label_audit_report.json"
        table_out = Path(a.table_out) if a.table_out else plan_dir / "label_table.md"
        report["outputs"] = {"report": str(report_out), "table": str(table_out)}
        write_text(report_out, json.dumps(report, ensure_ascii=False, indent=2) + "\n")
        write_text(table_out, render_table(report))

        sm = report["summary"]
        print("case_id :", report.get("case_id"))
        print("language:", report.get("language"))
        print("labels  : {labels_total} (checked {labels_checked}, passed {labels_passed})".format(**sm))
        print("blocking/warnings/infos: {blocking} / {warnings} / {infos}".format(**sm))
        if report.get("next_actions"):
            print("next_actions:")
            for act in report["next_actions"][:8]:
                print("  -", act)
        print("report:", report_out)
        print("table :", table_out)
        print("STATUS:", report["status"])
        return 0 if report["status"] == "pass" else 1
    except UsageError as e:
        print("ERROR:", e, file=sys.stderr)
        return 2
    except json.JSONDecodeError as e:
        print("ERROR: invalid JSON: {}".format(e), file=sys.stderr)
        return 2
    except OSError as e:
        print("ERROR: cannot read/write: {}".format(e), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
