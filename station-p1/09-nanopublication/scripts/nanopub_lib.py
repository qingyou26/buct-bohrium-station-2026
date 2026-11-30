#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""nanopub_lib.py — 共享工具：文本归一化、句子切分、资源加载、可信度复算、逐字锚定。

被 source_index.py / validate_nanopub.py / export_trig.py 复用。
只依赖 Python 3 标准库，无第三方包。

设计约束（重要）：
- `normalize()` 是全局唯一的归一化口径。索引里的 char_start/char_end 与结果里的
  locator.char_start/char_end 都相对 **归一化文本**，不是原始字节偏移。
- `credibility()` 是可复算的启发式模型，权重来自 resources/evidence-strength.json。
  它保证“同输入同分数”，不保证分数等于真实可信度。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import unicodedata

SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESOURCES = os.path.join(SKILL_ROOT, "resources")
VERSION = "0.1.0"

_CHAR_MAP = {
    "\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201b": "'",
    "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u201f": '"',
    "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-",
    "\u2014": "-", "\u2015": "-", "\u2212": "-", "\u2043": "-",
    "\u00a0": " ", "\u2007": " ", "\u202f": " ", "\u2009": " ",
    "\u200b": "", "\ufeff": "", "\u00ad": "",
    "\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl",
    "\ufb03": "ffi", "\ufb04": "ffl",
}
_DEHYPH = re.compile(r"(?<=[A-Za-z])-\s*\n\s*(?=[A-Za-z])")
_WS = re.compile(r"\s+")

NUM_RE = re.compile(r"(?<![A-Za-z0-9])\d+(?:\.\d+)?(?![A-Za-z0-9])")
UNIT_VALUE_RE = re.compile(
    r"\d+(?:\.\d+)?\s*(?:%|‰|mg|g|kg|µg|ug|ng|pg|mL|ml|L|µL|uL|dL|"
    r"mmol|mol|µmol|nmol|mM|µM|uM|nM|pM|nm|µm|um|mm|cm|m|km|"
    r"ms|s|min|h|day|days|week|weeks|month|months|year|years|"
    r"°C|℃|K|Pa|kPa|MPa|bar|atm|Hz|kHz|MHz|GHz|V|mV|kV|A|mA|W|kW|"
    r"J|kJ|cal|kcal|Da|kDa|ppm|bp|kb|Mbp|rpm|rpm|fold|倍|个|例|天|周|月|年|小时|分钟)"
)
STAT_RE = re.compile(r"\bp\s*[=<>]\s*0?\.\d+|\bp\s*<\s*0?\.0|95%\s*(?:CI|confidence)", re.I)
EFFECT_RE = re.compile(
    r"\b(?:OR|HR|RR|IRR|AUC|Hedges|Cohen|eta|η|R2|r)\s*[=:]\s*\d|"
    r"\b(?:odds ratio|hazard ratio|risk ratio|effect size|confidence interval|CI)\b",
    re.I,
)

_SENT_END = re.compile(r"[.!?](?=\s|$)|[。！？]")
_ABBREV = (
    "e.g.", "i.e.", "et al.", "vs.", "fig.", "figs.", "eq.", "eqs.", "ref.",
    "refs.", "no.", "approx.", "ca.", "dr.", "prof.", "al.", "cf.", "suppl.",
    "sec.", "tab.", "resp.",
)


# --------------------------------------------------------------------------- io

def read_text(path: str) -> str:
    """读文本，优先 UTF-8（含 BOM），失败再退 latin-1，保证不因编码直接崩。"""
    with open(path, "rb") as fh:
        raw = fh.read()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_json(path: str):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def write_json(path: str, obj) -> None:
    d = os.path.dirname(os.path.abspath(path))
    if d and not os.path.isdir(d):
        os.makedirs(d, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2)
        fh.write("\n")


# ------------------------------------------------------------------ normalize

def normalize(text) -> str:
    """唯一归一化口径。

    步骤：NFKC → 制表符/不间断空格折叠 → 弯引号/破折号统一 → 跨行连字符还原
    → 所有空白折叠为单空格。返回字符串，长度与偏移均以此为准。
    """
    if not isinstance(text, str):
        return ""
    t = unicodedata.normalize("NFKC", text)
    for k, v in _CHAR_MAP.items():
        t = t.replace(k, v)
    t = _DEHYPH.sub("", t)
    t = _WS.sub(" ", t)
    return t.strip()


def _trim(text: str, start: int, end: int):
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return start, end


def sentence_spans(text: str):
    """返回 [(start, end)]，偏移相对传入文本（约定：传入已归一化文本）。"""
    spans = []
    start = 0
    for m in _SENT_END.finditer(text):
        end = m.end()
        head = text[start:end].lower().rstrip()
        if any(head.endswith(a) for a in _ABBREV):
            continue
        if (m.group() == "." and 0 < m.start() < len(text) - 1
                and text[m.start() - 1].isdigit() and text[m.start() + 1].isdigit()):
            continue  # 小数 41.2
        s, e = _trim(text, start, end)
        if e > s:
            spans.append((s, e))
        start = end
    s, e = _trim(text, start, len(text))
    if e > s:
        spans.append((s, e))
    return spans


def count_sentences(text: str) -> int:
    return len(sentence_spans(normalize(text)))


def numbers_in(text: str):
    return NUM_RE.findall(text or "")


# ------------------------------------------------------------------- resources

_CACHE = {}


def load_vocab(path: str | None = None) -> dict:
    p = path or os.path.join(RESOURCES, "assertion-vocabulary.json")
    if p not in _CACHE:
        _CACHE[p] = load_json(p)
    return _CACHE[p]


def load_strength(path: str | None = None) -> dict:
    p = path or os.path.join(RESOURCES, "evidence-strength.json")
    if p not in _CACHE:
        _CACHE[p] = load_json(p)
    return _CACHE[p]


def vocab_index(vocab: dict):
    preds = {p["id"]: p for p in vocab.get("predicates", []) if not p.get("deprecated")}
    claims = {c["id"]: c for c in vocab.get("claim_types", [])}
    roles = {r["id"]: r for r in vocab.get("evidence_roles", [])}
    gaps = {g["id"]: g for g in vocab.get("gap_status", [])}
    basis = {b["id"]: b for b in vocab.get("basis_codes", [])}
    pols = {p["id"]: p for p in vocab.get("polarities", [])}
    return preds, claims, roles, gaps, basis, pols


def design_weights(strength: dict) -> dict:
    return {d["id"]: float(d["weight"]) for d in strength.get("study_designs", [])}


# -------------------------------------------------------------------- anchoring

def anchor(snippet: str, canonical: str):
    """在归一化全文中逐字定位 snippet。

    返回 {"found": bool, "start": int|None, "end": int|None, "mode": str, "reason": str|null}
    mode: exact（归一化后逐字命中）/ casefold（忽略大小写命中）。
    """
    sn = normalize(snippet)
    if not sn:
        return {"found": False, "start": None, "end": None, "mode": "none",
                "reason": "empty snippet"}
    idx = canonical.find(sn)
    if idx >= 0:
        return {"found": True, "start": idx, "end": idx + len(sn),
                "mode": "exact", "reason": None}
    low_c, low_s = canonical.lower(), sn.lower()
    idx = low_c.find(low_s)
    if idx >= 0:
        return {"found": True, "start": idx, "end": idx + len(low_s),
                "mode": "casefold", "reason": None}
    return {"found": False, "start": None, "end": None, "mode": "none",
            "reason": "normalized substring not found"}


def _tokens(text: str):
    return {w for w in re.findall(r"[0-9A-Za-z\u4e00-\u9fff]{2,}", (text or "").lower())}


def nearest_block(snippet: str, blocks):
    """锚定失败时的诊断线索：返回 token 重叠最高的 block 及比值，不改变判定。"""
    st = _tokens(snippet)
    if not st:
        return None
    best, best_score = None, 0.0
    for b in blocks or []:
        bt = _tokens(b.get("text", ""))
        if not bt:
            continue
        score = len(st & bt) / float(len(st))
        if score > best_score:
            best, best_score = b, score
    if best is None or best_score < 0.5:
        return None
    return {"block_id": best.get("block_id"), "page": best.get("page"),
            "overlap": round(best_score, 2)}


# ---------------------------------------------------------- credibility model

_PENALTY_CLAIMS = {"causal", "associational", "comparative", "descriptive"}


def credibility(np_row: dict, meta: dict, vocab: dict, strength: dict) -> dict:
    """按 evidence-strength.json 复算可信度，返回分数/等级/建议依据码。"""
    _, _, roles, _, _, _ = vocab_index(vocab)
    d_weights = design_weights(strength)
    ev = np_row.get("evidence") or []
    role_ids = [e.get("role") for e in ev if isinstance(e, dict)]
    role_w = {rid: float(r.get("weight", 0.0)) for rid, r in roles.items()}

    e_comp = max(0.0, min(1.0, sum(role_w.get(r, 0.0) for r in role_ids)))
    design = (meta or {}).get("study_design") or "unknown"
    d_comp = d_weights.get(design, d_weights.get("unknown", 0.3))
    base = 0.5 * e_comp + 0.5 * d_comp

    ass = np_row.get("assertion") or {}
    text = (ass.get("text") or "")
    pred = ((ass.get("predicate") or {}).get("id")) or ""
    claim = ass.get("claim_type") or ""
    snippets = [e.get("snippet") or "" for e in ev if isinstance(e, dict)]

    penalties = []
    bonus = 0.0

    n_direct = role_ids.count("direct")
    if n_direct >= 2:
        bonus += 0.05
    docs = {(e.get("locator") or {}).get("doc") for e in ev if isinstance(e, dict)}
    docs.discard(None)
    if len(docs) <= 1:
        penalties.append(("single_source", -0.05))
    has_unit = any(UNIT_VALUE_RE.search(s) for s in snippets)
    if claim in _PENALTY_CLAIMS and not has_unit:
        penalties.append(("no_quantitative_value", -0.10))
    has_stat = any(STAT_RE.search(s) for s in snippets)
    has_effect = any(EFFECT_RE.search(s) for s in snippets)
    if has_stat and not has_effect:
        penalties.append(("no_effect_size", -0.03))
    if pred in ("no_difference", "was_not_detected"):
        penalties.append(("underpowered_negative", -0.10))
    low = text.lower()
    hedge = [h for h in vocab.get("hedge_patterns", []) if h.lower() in low]
    if hedge:
        penalties.append(("hedged_wording", -0.05))
    if "contradicting" in role_ids:
        penalties.append(("conflicting_evidence", -0.25))

    score = base + bonus + sum(p[1] for p in penalties)
    caps = []
    if claim == "hypothesis":
        caps.append(("hypothesis", 0.60))
    if n_direct == 0 and "indirect" in role_ids:
        caps.append(("indirect_only", 0.62))
    if not ev:
        caps.append(("no_evidence", 0.0))
    for _, cap in caps:
        score = min(score, cap)
    score = max(0.0, min(1.0, score))
    score = float(int(score * 1000)) / 1000.0  # 向下取整，避免向上凑级

    grades = sorted(strength.get("grades", []), key=lambda g: -float(g["min_score"]))
    grade = "D"
    for g in grades:
        if score >= float(g["min_score"]):
            grade = g["id"]
            break

    # 高分档的硬条件（A 必须 direct + design>=0.7）
    if grade == "A" and not (n_direct >= 1 and d_comp >= 0.7):
        grade = "B"

    suggested = []
    if n_direct:
        suggested.append("direct_evidence")
    if n_direct >= 2:
        suggested.append("multiple_direct_evidence")
    if has_unit:
        suggested.append("quantitative_result")
    if has_stat:
        suggested.append("statistical_test_reported")
    if ass.get("qualifiers", {}).get("comparator"):
        suggested.append("controlled_comparison")
    for code, _ in penalties:
        suggested.append(code)
    if claim == "hypothesis":
        suggested.append("author_hypothesis")

    return {
        "score": score,
        "grade": grade,
        "evidence_component": round(e_comp, 3),
        "design_component": round(d_comp, 3),
        "base": round(base, 3),
        "bonus": bonus,
        "penalties": [{"code": c, "delta": d} for c, d in penalties],
        "caps": [{"code": c, "cap": v} for c, v in caps],
        "basis_suggested": sorted(set(suggested)),
    }


def quadruple_complete(np_row: dict, meta: dict) -> dict:
    """四元组是否齐全：断言 / 证据 / 来源引用 / 可信度。"""
    ass = np_row.get("assertion") or {}
    ev = np_row.get("evidence") or []
    prov = np_row.get("provenance") or {}
    cred = np_row.get("credibility") or {}
    sid = (meta or {}).get("source_id")
    return {
        "assertion": bool(ass.get("text") and (ass.get("predicate") or {}).get("id")),
        "evidence": bool(ev),
        "source": bool(prov.get("source_id")) and prov.get("source_id") == sid,
        "credibility": bool(cred.get("grade") and cred.get("rationale")),
        "complete": bool(ass.get("text") and ev and cred.get("grade")
                         and prov.get("source_id") == sid and sid),
    }
