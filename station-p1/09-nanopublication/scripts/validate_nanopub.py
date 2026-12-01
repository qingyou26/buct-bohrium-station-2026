#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""validate_nanopub.py — 纳米出版物结果的结构与语义核验。

它检查的是“能不能被复核”，不是“结论对不对”：
  1. 四元组是否齐全（断言 / 证据 / 来源引用 / 可信度）；
  2. 断言是否单一、可证伪（分号/多句/超长/评价性套话/缺证伪方式）；
  3. 证据片段是否**逐字锚回原文**（归一化后子串命中），偏移是否自洽；
  4. 断言里的数字能否在证据/限定/年份中找到（防编造数值）；
  5. 来源元数据是否诚实（取不到的值必须进 missing_fields）；
  6. 可信度是否被高估（用 evidence-strength.json 复算）；
  7. 缺口是否被标注（无证据/未报告/冲突/歧义）。
  8. 有 --case 时，检查 output_contract 字段是否齐。

用法：
  python3 scripts/validate_nanopub.py --result output/result.json --source input/paper.txt
  python3 scripts/validate_nanopub.py --result output/result.json --source input/paper.txt \
      --case input/case.json --json work/validation_report.json
  python3 scripts/validate_nanopub.py --result output/result.json --source a.txt b.txt

退出码：0 = 无错误；1 = 有错误（或 --strict 下有警告）；2 = 输入不可读。
"""

from __future__ import annotations

import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nanopub_lib as lib  # noqa: E402

STATUS = {"ok", "partial", "unreadable", "refused"}
GRADE_RANK = {"A": 4, "B": 3, "C": 2, "D": 1}
REQUIRED_META = ("source_id", "title", "authors", "year", "material_path", "access")
OPTIONAL_META = ("venue", "doi", "version", "study_design", "material_sha256")
CONTRACT_BASE = ("case_id", "status", "nanopublications", "uncertainty", "change_log")


class Report:
    def __init__(self):
        self.errors = []
        self.warnings = []
        self.notes = []

    def error(self, code, where, detail):
        self.errors.append({"code": code, "where": where, "detail": detail})

    def warn(self, code, where, detail):
        self.warnings.append({"code": code, "where": where, "detail": detail})

    def note(self, text):
        self.notes.append(text)


def _is_blank(v):
    return v is None or v == "" or v == [] or v == {}


def load_sources(paths):
    """返回 {name: normalized_text}；name 同时注册文件名与去扩展名形式。"""
    out, info = {}, []
    for p in paths or []:
        if not os.path.isfile(p):
            raise SystemExit("source not found: %s" % p)
        if p.lower().endswith(".pdf"):
            import source_index as sidx
            raw, meta = sidx.extract_text(p)
            info.append({"path": p, "extractor": meta.get("extractor")})
        else:
            raw = lib.read_text(p)
            info.append({"path": p, "extractor": "plain-text"})
        canon = lib.normalize(raw)
        base = os.path.basename(p)
        out[base] = canon
        out[os.path.splitext(base)[0]] = canon
    return out, info


def resolve_source(ev, sources):
    loc = ev.get("locator") or {}
    doc = loc.get("doc") or ev.get("doc")
    if doc:
        if doc in sources:
            return sources[doc], doc
        b = os.path.basename(doc)
        if b in sources:
            return sources[b], b
        return None, doc
    if len(sources) == 1:
        k = next(iter(sources))
        return sources[k], k
    return None, None


def num_key(tok):
    try:
        return "%g" % float(tok)
    except (TypeError, ValueError):
        return str(tok)


def validate(result, sources, case_meta=None, vocab=None, strength=None):
    vocab = vocab or lib.load_vocab()
    strength = strength or lib.load_strength()
    preds, claims, roles, gaps_v, basis_v, pols = lib.vocab_index(vocab)
    limits = vocab.get("limits", {})
    rep = Report()

    if not isinstance(result, dict):
        rep.error("RESULT_NOT_OBJECT", "*", "result.json 顶层不是对象")
        return rep, {}

    # ---------------- top level
    cid = result.get("case_id")
    if not isinstance(cid, str) or not cid.strip():
        rep.error("CASE_ID_INVALID", "*", "case_id 缺失或为空")
    if case_meta is not None:
        want = case_meta.get("case_id")
        if want and cid != want:
            rep.error("CASE_ID_MISMATCH", "*", "case.json=%r result=%r" % (want, cid))
        contract = case_meta.get("output_contract") or []
        for f in CONTRACT_BASE + tuple(contract):
            if f not in result:
                rep.error("CASE_CONTRACT_FIELD_MISSING", "*", "output_contract 要求字段缺失: %s" % f)

    status = result.get("status")
    if status not in STATUS:
        rep.error("STATUS_INVALID", "*", "status=%r 不在 %s" % (status, sorted(STATUS)))
    if status != "ok":
        if not (result.get("status_reason") or "").strip():
            rep.error("STATUS_REASON_MISSING", "*", "status=%r 但 status_reason 为空" % status)
        if not result.get("uncertainty"):
            rep.error("PARTIAL_WITHOUT_UNCERTAINTY", "*", "status=%r 但 uncertainty 为空" % status)

    # ---------------- source metadata
    meta = result.get("source_metadata")
    if not isinstance(meta, dict):
        rep.error("SOURCE_METADATA_MISSING", "*", "source_metadata 缺失")
        meta = {}
    missing = meta.get("missing_fields")
    if not isinstance(missing, list):
        rep.error("META_MISSING_FIELDS_ABSENT", "*", "missing_fields 必须是数组（没有缺失就写 []）")
        missing = []
    if not isinstance(meta.get("source_id"), str) or not meta.get("source_id"):
        rep.error("SOURCE_ID_MISSING", "*", "source_metadata.source_id 缺失")
    for f in ("title", "authors", "year"):
        if _is_blank(meta.get(f)) and f not in missing:
            rep.error("META_UNREPORTED", "source_metadata",
                      "%s 为空但没有写入 missing_fields（诚实性检查）" % f)
    for f in ("venue", "doi"):
        if _is_blank(meta.get(f)) and f not in missing:
            rep.warn("META_UNREPORTED_OPTIONAL", "source_metadata",
                     "%s 为空但没有写入 missing_fields（建议如实登记）" % f)
    access = meta.get("access") or {}
    if not access.get("retrieved_from"):
        rep.error("META_ACCESS_MISSING", "source_metadata.access", "retrieved_from 为空")
    adate = access.get("access_date") or ""
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", adate):
        rep.error("META_ACCESS_FORMAT", "source_metadata.access",
                  "access_date=%r 不符 YYYY-MM-DD" % adate)
    if access.get("text_layer") == "no" and status == "ok":
        rep.error("TEXT_LAYER_STATUS", "source_metadata.access",
                  "text_layer=no 时 status 不能是 ok")

    nps = result.get("nanopublications")
    if not isinstance(nps, list):
        rep.error("NANOPUBS_NOT_LIST", "*", "nanopublications 必须是数组")
        return rep, {}
    if not nps and status == "ok":
        rep.error("EMPTY_NANOPUBS", "*", "status=ok 但没有任何 nanopublication")

    # ---------------- per-nanopublication
    seen_np, seen_aid, seen_text = set(), set(), {}
    metrics = {
        "nps": len(nps), "assertions": 0, "assertions_atomic": 0,
        "evidence_rows": 0, "evidence_anchored": 0, "evidence_locatable": 0,
        "direct_rows": 0, "quadruple_complete": 0,
        "number_tokens": 0, "number_traceable": 0,
        "gaps": 0, "unsupported": 0,
    }
    quadruples = []
    anchor_skipped = 0

    for idx_np, np_row in enumerate(nps):
        if not isinstance(np_row, dict):
            rep.error("NP_NOT_OBJECT", "#%d" % idx_np, "nanopublication 不是对象")
            continue
        np_id = np_row.get("np_id") or "#%d" % idx_np
        where = np_id if isinstance(np_id, str) else "#%d" % idx_np
        atomic_ok = True

        if not isinstance(np_id, str) or not np_id.startswith("urn:nanopub:"):
            rep.error("NP_ID_INVALID", where, "np_id 必须是 urn:nanopub:...")
        if np_id in seen_np:
            rep.error("DUP_NP_ID", where, "np_id 重复")
        seen_np.add(np_id)

        ass = np_row.get("assertion")
        if not isinstance(ass, dict):
            rep.error("ASSERTION_MISSING", where, "缺 assertion")
            ass = {}
        text = ass.get("text") or ""
        atom = ass.get("atomicity") or {}
        if not text.strip():
            rep.error("ASSERTION_MISSING", where, "assertion.text 为空")
            atomic_ok = False
        else:
            metrics["assertions"] += 1
            n_chars = len(text)
            n_words = len(re.findall(r"[A-Za-z0-9]+|[\u4e00-\u9fff]", text))
            if n_chars < 12:
                rep.error("ASSERTION_TEXT_TOO_SHORT", where, "只有 %d 字符" % n_chars)
            if n_chars > limits.get("max_assertion_chars", 380):
                rep.error("ASSERTION_TOO_LONG", where, "%d 字符 > %d（应拆分或删修饰）"
                          % (n_chars, limits.get("max_assertion_chars", 380)))
                atomic_ok = False
            if n_words > limits.get("max_assertion_words", 45):
                rep.error("ASSERTION_TOO_LONG", where, "%d 词 > %d"
                          % (n_words, limits.get("max_assertion_words", 45)))
                atomic_ok = False
            if ";" in text or "；" in text:
                rep.error("COMPOUND_SENTENCE", where, "含分号，几乎一定是复合主张，应拆成多条")
                atomic_ok = False
            n_sent = lib.count_sentences(text)
            if n_sent > 1:
                rep.error("COMPOUND_SENTENCE", where, "含 %d 句，应拆成 %d 条断言" % (n_sent, n_sent))
                atomic_ok = False
            hits = matched_predicates(text, preds)
            if len(hits) >= 2 and re.search(r"\b(?:and|while|whereas|but)\b", text, re.I):
                rep.error("COMPOUND_SENTENCE", where,
                          "并列结构里出现多个谓词 %s：一句多个主张，应拆开" % hits)
                atomic_ok = False
            low = text.lower()
            for pat in vocab.get("evaluative_patterns", []):
                if pat.lower() in low:
                    rep.error("EVALUATIVE_NOT_FALSIFIABLE", where,
                              "命中评价性套话 %r：请改写成可测量的陈述" % pat)
                    atomic_ok = False
                    break

            if atom.get("single_claim") is True and (n_sent > 1 or int(atom.get("clauses") or 1) > 1):
                rep.error("NOT_ATOMIC", where,
                          "single_claim=true 但 sentences=%d clauses=%s" % (n_sent, atom.get("clauses")))
                atomic_ok = False
            elif "single_claim" not in atom:
                rep.warn("ATOMICITY_MISSING", where, "缺 atomicity.single_claim，无法复核拆分粒度")
                atomic_ok = False
            if atom.get("clauses") is not None and int(atom.get("clauses") or 1) > 1:
                rep.warn("MULTIPLE_CLAUSES", where,
                         "clauses=%s：确认不是把并列结果塞进一句" % atom.get("clauses"))

            ft = ass.get("falsification_test") or ""
            if len(ft.strip()) < int(limits.get("min_falsification_test_chars", 20)):
                rep.error("FALSIFICATION_MISSING", where,
                          "缺可执行的证伪方式（>=%d 字符）" % limits.get("min_falsification_test_chars", 20))

            pred = (ass.get("predicate") or {}).get("id")
            if not pred:
                rep.error("PREDICATE_MISSING", where, "predicate.id 为空")
            elif pred not in preds:
                rep.error("PREDICATE_NOT_IN_VOCAB", where,
                          "%r 不在 assertion-vocabulary.json" % pred)
            else:
                lemmas = [l.lower() for l in preds[pred].get("lemmas", [])]
                if lemmas and not any(l in low for l in lemmas):
                    others = [pid for pid, p in preds.items()
                              if pid != pred and any(l in low for l in [x.lower() for x in p.get("lemmas", [])])]
                    if others:
                        rep.warn("PREDICATE_TEXT_MISMATCH", where,
                                 "声明 %s，但文本更像 %s" % (pred, others[:3]))

            claim = ass.get("claim_type")
            if claim not in claims:
                rep.error("CLAIM_TYPE_INVALID", where, "claim_type=%r" % claim)
            pol = ass.get("polarity")
            if pol not in ("positive", "negative", "mixed"):
                rep.error("POLARITY_INVALID", where, "polarity=%r" % pol)
            elif pol == "mixed":
                rep.error("MIXED_POLARITY_SPLIT", where, "mixed 必须拆成肯定/否定两条")
            elif pol == "negative":
                cues = [c.lower() for c in vocab.get("negation_cues", [])]
                if not any(c in low for c in cues):
                    rep.warn("POLARITY_MISMATCH", where, "polarity=negative 但文本无否定线索")

            for side in ("subject", "object"):
                ent = ass.get(side) or {}
                if not (ent.get("name") or "").strip():
                    rep.error("ENTITY_MISSING", where, "%s.name 为空" % side)

            if pred and pred not in (None, ""):
                key_low = low
                if key_low in seen_text:
                    rep.error("DUP_ASSERTION_TEXT", where,
                              "与 %s 的断言文本重复（去重规则：同文同句只保留一条）" % seen_text[key_low])
                else:
                    seen_text[key_low] = where
            aid = ass.get("assertion_id")
            if not aid:
                rep.error("ASSERTION_ID_MISSING", where, "assertion_id 为空")
            elif aid in seen_aid:
                rep.error("DUP_ASSERTION_ID", where, "assertion_id=%r 重复" % aid)
            else:
                seen_aid.add(aid)

        # ------------- evidence
        ev = np_row.get("evidence")
        if not isinstance(ev, list):
            rep.error("EVIDENCE_NOT_LIST", where, "evidence 必须是数组")
            ev = []
        gaps = np_row.get("gaps") or []
        if not isinstance(gaps, list):
            rep.error("GAPS_NOT_LIST", where, "gaps 必须是数组")
            gaps = []
        has_no_evidence_gap = any((g or {}).get("status") == "no_evidence" for g in gaps)
        if not ev:
            if has_no_evidence_gap:
                metrics["unsupported"] += 1
            else:
                rep.error("EVIDENCE_MISSING", where,
                          "没有证据片段，也没有 status=no_evidence 的缺口标注")
        seen_eid = set()
        for ev_row in ev:
            if not isinstance(ev_row, dict):
                rep.error("EVIDENCE_NOT_OBJECT", where, "evidence 元素不是对象")
                continue
            eid = ev_row.get("evidence_id") or "?"
            ew = "%s/evidence:%s" % (where, eid)
            role = ev_row.get("role")
            if role not in roles:
                rep.error("EVIDENCE_ROLE_INVALID", ew, "role=%r 不在词表" % role)
            if eid in seen_eid:
                rep.error("DUP_EVIDENCE_ID", ew, "evidence_id 重复")
            seen_eid.add(eid)
            snippet = ev_row.get("snippet") or ""
            metrics["evidence_rows"] += 1
            if role == "direct":
                metrics["direct_rows"] += 1
            min_chars = int(limits.get("min_snippet_chars", 16))
            max_chars = int(limits.get("max_snippet_chars", 600))
            if len(snippet.strip()) < min_chars:
                rep.error("SNIPPET_TOO_SHORT", ew,
                          "%d 字符 < %d：太短无法证明是逐字引文" % (len(snippet), min_chars))
            if len(snippet) > max_chars:
                rep.error("SNIPPET_TOO_LONG", ew, "%d 字符 > %d：不是最小片段" % (len(snippet), max_chars))
            loc = ev_row.get("locator") or {}
            if not any(loc.get(k) for k in ("page", "section", "block_id", "figure", "table")):
                rep.error("LOCATOR_INCOMPLETE", ew,
                          "page/section/block_id/figure/table 全为空，无法回原文")
            else:
                metrics["evidence_locatable"] += 1

            src, doc = resolve_source(ev_row, sources)
            sn = lib.normalize(snippet)
            cs, ce = loc.get("char_start"), loc.get("char_end")
            if not sources:
                anchor_skipped += 1
            elif src is None:
                rep.error("SOURCE_DOC_AMBIGUOUS", ew,
                          "多份来源时必须在 locator.doc 指明文档（doc=%r）" % doc)
            elif not sn:
                rep.error("SNIPPET_TOO_SHORT", ew, "归一化后为空")
            else:
                declared_ok = (isinstance(cs, int) and isinstance(ce, int)
                               and 0 <= cs < ce <= len(src) and src[cs:ce] == sn)
                if declared_ok:
                    metrics["evidence_anchored"] += 1
                else:
                    res = lib.anchor(snippet, src)
                    if res["found"]:
                        metrics["evidence_anchored"] += 1
                        if cs is not None or ce is not None:
                            rep.error("OFFSET_MISMATCH", ew,
                                      "声明偏移 [%s,%s] 处的文本不等于片段；实际命中 [%d,%d]"
                                      % (cs, ce, res["start"], res["end"]))
                        else:
                            rep.warn("OFFSET_MISSING", ew,
                                     "可在原文命中但没有 char 偏移；建议运行 source_index.py attach")
                    else:
                        hint = lib.nearest_block(snippet, [])
                        rep.error("EVIDENCE_NOT_ANCHORED", ew,
                                  "归一化后仍找不到该片段（不是逐字引文？）%s"
                                  % ("" if not hint else " 近邻=%s" % hint))
            if ev_row.get("minimal_sufficient") is True and len(snippet) > max_chars:
                rep.warn("SNIPPET_NOT_MINIMAL", ew, "声明 minimal_sufficient 但片段过长")

        # ------------- gaps
        for g in gaps:
            if not isinstance(g, dict):
                rep.error("GAP_NOT_OBJECT", where, "gaps 元素不是对象")
                continue
            gs = g.get("status")
            if gs not in gaps_v:
                rep.error("GAP_STATUS_INVALID", where, "gap.status=%r" % gs)
                continue
            if not (g.get("field") or "").strip() or not (g.get("detail") or "").strip():
                rep.error("GAP_INCOMPLETE", where, "gap 缺 field/detail")
            if gaps_v[gs].get("needs_human") and not (g.get("needs") or "").strip():
                rep.error("GAP_NEEDS_MISSING", where,
                          "status=%s 属需人工接管，必须写 needs 指明查哪张表/哪一节" % gs)
            metrics["gaps"] += 1

        # ------------- credibility
        cred = np_row.get("credibility")
        q = lib.quadruple_complete(np_row, meta)
        if has_no_evidence_gap and not ev:
            q["evidence"] = True
            q["complete"] = bool(q["assertion"] and q["source"] and q["credibility"])
        quadruples.append({"np_id": where, **q})
        if q["complete"]:
            metrics["quadruple_complete"] += 1
        else:
            rep.error("QUADRUPLE_INCOMPLETE", where,
                      "四元组缺失：%s" % [k for k in ("assertion", "evidence", "source", "credibility")
                                          if not q[k]])
        if not isinstance(cred, dict):
            rep.error("CREDIBILITY_MISSING", where, "缺 credibility")
            continue
        grade = cred.get("grade")
        if grade not in GRADE_RANK:
            rep.error("GRADE_INVALID", where, "grade=%r" % grade)
        score = cred.get("score")
        if not isinstance(score, (int, float)) or not (0 <= float(score) <= 1):
            rep.error("SCORE_INVALID", where, "score=%r 不在 [0,1]" % score)
        basis = cred.get("basis") or []
        if not basis:
            rep.error("BASIS_CODE_MISSING", where, "basis 为空")
        for b in basis:
            if b not in basis_v:
                rep.error("BASIS_CODE_UNKNOWN", where, "%r 不在 basis_codes" % b)
        if len((cred.get("rationale") or "").strip()) < 10:
            rep.error("CREDIBILITY_RATIONALE_MISSING", where, "rationale 太短（<10 字符）")

        expected = lib.credibility(np_row, meta, vocab, strength)
        if grade in GRADE_RANK and expected["grade"] in GRADE_RANK:
            d_rank = GRADE_RANK[grade] - GRADE_RANK[expected["grade"]]
            if d_rank > 0:
                rep.error("GRADE_OVERSTATED", where,
                          "声明 %s(%.3f) 高于复算 %s(%.3f)；依据=%s"
                          % (grade, float(score or 0), expected["grade"], expected["score"],
                             expected["penalties"]))
            elif d_rank < 0:
                rep.warn("GRADE_UNDERSTATED", where,
                         "声明 %s 低于复算 %s(%.3f)，确认是否漏记了依据"
                         % (grade, expected["grade"], expected["score"]))
            if isinstance(score, (int, float)) and abs(float(score) - expected["score"]) > 0.12:
                rep.warn("SCORE_DRIFT", where,
                         "声明 %.3f 与复算 %.3f 相差 >0.12（规则版本差异或漏记依据）"
                         % (float(score), expected["score"]))
        claim = (ass.get("claim_type") or "")
        n_direct = sum(1 for e in ev if isinstance(e, dict) and e.get("role") == "direct")
        if claim == "causal" and n_direct == 0:
            rep.error("CAUSAL_WITHOUT_DIRECT", where, "因果断言没有 direct 证据")
        if claim == "hypothesis" and grade in ("A", "B"):
            rep.error("HYPOTHESIS_OVERGRADED", where, "假设类断言最高只能 C")

        # ------------- provenance
        prov = np_row.get("provenance") or {}
        if prov.get("source_id") != meta.get("source_id"):
            rep.error("SOURCE_REF_UNRESOLVED", where,
                      "provenance.source_id=%r 未指向 source_metadata.source_id=%r"
                      % (prov.get("source_id"), meta.get("source_id")))
        if not (prov.get("extracted_by") or "").strip() or not (prov.get("method") or "").strip():
            rep.warn("PROVENANCE_THIN", where, "extracted_by/method 为空，无法复核抽取方式")

        # ------------- numeric traceability
        containers = " ".join((e.get("snippet") or "") for e in ev if isinstance(e, dict))
        for v in (ass.get("qualifiers") or {}).values():
            if isinstance(v, (str, int, float)):
                containers += " " + str(v)
        if meta.get("year") is not None:
            containers += " " + str(meta["year"])
        have = {num_key(t) for t in lib.numbers_in(containers)}
        for tok in lib.numbers_in(text):
            metrics["number_tokens"] += 1
            if num_key(tok) in have:
                metrics["number_traceable"] += 1
            else:
                rep.error("NUMBER_NOT_TRACEABLE", where,
                          "数字 %r 不在证据片段/qualifiers/年份中：不能出现在断言里" % tok)

        if atomic_ok and text.strip():
            metrics["assertions_atomic"] += 1

    if anchor_skipped:
        rep.warn("SOURCE_ABSENT_SKIP_ANCHOR", "*",
                 "%d 条证据未做锚定（未提供 --source）；本次 PASS 不代表已锚回原文" % anchor_skipped)

    # ---------------- metrics
    def rate(a, b):
        return "%d/%d" % (a, b) if b else "n/a"

    ev_rows = metrics["evidence_rows"]
    metrics["atomic_rate"] = rate(metrics["assertions_atomic"], metrics["assertions"])
    metrics["anchored_rate"] = rate(metrics["evidence_anchored"], ev_rows) if sources else "n/a"
    metrics["locatable_rate"] = rate(metrics["evidence_locatable"], ev_rows)
    metrics["number_traceability"] = rate(metrics["number_traceable"], metrics["number_tokens"]) \
        if metrics["number_tokens"] else "n/a"
    metrics["quadruple_rate"] = rate(metrics["quadruple_complete"], len(quadruples))
    metrics["direct_share"] = round(metrics["direct_rows"] / float(ev_rows), 2) if ev_rows else 0.0
    meta_fields = list(OPTIONAL_META) + ["access.retrieved_from", "access.access_date"]
    filled = sum(1 for f in meta_fields
                 if not _is_blank((meta.get("access") or {}).get(f.split(".")[1]) if f.startswith("access.")
                                  else meta.get(f)))
    metrics["source_completeness"] = "%d/%d" % (filled, len(meta_fields))
    metrics["sources"] = [x["path"] for x in (sources_info or [])] if sources else []

    # qc 自报值一致性（有就比，没有不要求）
    qc = result.get("qc") or {}
    if isinstance(qc, dict):
        for k in ("atomic_rate", "anchored_rate", "number_traceability", "source_completeness"):
            claimed = qc.get(k)
            if claimed and claimed != metrics.get(k):
                rep.warn("QC_MISMATCH", "qc.%s" % k,
                         "自报 %r 与复算 %r 不一致；qc 必须由脚本回填" % (claimed, metrics.get(k)))
        if isinstance(qc.get("assertions_total"), int) and qc["assertions_total"] != metrics["assertions"]:
            rep.warn("QC_MISMATCH", "qc.assertions_total",
                     "自报 %d 与实际 %d 不一致" % (qc["assertions_total"], metrics["assertions"]))

    return rep, {"metrics": metrics, "quadruples": quadruples}


# `sources_info` is set by main() for reporting; kept module-level to avoid threading it through.
sources_info = []


def matched_predicates(text, preds):
    """Return the ids of vocabulary predicates whose lemma occurs in the text."""
    low = (text or "").lower()
    hits = []
    for pid, meta in (preds or {}).items():
        for lemma in meta.get("lemmas", []) or []:
            if lemma and lemma.lower() in low:
                hits.append(pid)
                break
    return hits


def main() -> int:
    global sources_info
    ap = argparse.ArgumentParser(description="validate a nanopublication result")
    ap.add_argument("--result", required=True)
    ap.add_argument("--source", nargs="*", default=[], help="原文文本/PDF（可多份）")
    ap.add_argument("--case", default=None, help="/input/case.json，校验 case_id 与 output_contract")
    ap.add_argument("--schema", default=None, help="（可选）仅做存在性提示，不解析 JSON Schema")
    ap.add_argument("--vocab", default=None)
    ap.add_argument("--strength", default=None)
    ap.add_argument("--json", default=None, help="把完整报告写到该路径")
    ap.add_argument("--strict", action="store_true", help="警告也算失败")
    a = ap.parse_args()

    try:
        result = lib.load_json(a.result)
    except FileNotFoundError:
        print("result not found: %s" % a.result, file=sys.stderr)
        return 2
    except json.JSONDecodeError as exc:
        print("result is not valid JSON: %s" % exc, file=sys.stderr)
        return 2

    sources, sources_info = load_sources(a.source)
    case_meta = lib.load_json(a.case) if a.case and os.path.isfile(a.case) else None
    if a.case and case_meta is None:
        print("case.json not found: %s" % a.case, file=sys.stderr)
        return 2
    vocab = lib.load_vocab(a.vocab) if a.vocab else lib.load_vocab()
    strength = lib.load_strength(a.strength) if a.strength else lib.load_strength()

    rep, extra = validate(result, sources, case_meta, vocab, strength)
    metrics = extra.get("metrics", {})
    report = {
        "tool": "validate_nanopub",
        "version": lib.VERSION,
        "result": os.path.abspath(a.result),
        "case_id": result.get("case_id") if isinstance(result, dict) else None,
        "status": result.get("status") if isinstance(result, dict) else None,
        "sources": [{"path": x["path"], "extractor": x["extractor"]} for x in sources_info],
        "ok": not rep.errors,
        "counts": {"errors": len(rep.errors), "warnings": len(rep.warnings)},
        "metrics": metrics,
        "quadruples": extra.get("quadruples", []),
        "errors": rep.errors,
        "warnings": rep.warnings,
        "notes": rep.notes,
    }
    if a.json:
        lib.write_json(a.json, report)

    print("result : %s" % a.result)
    print("case   : %s   status: %s" % (report["case_id"], report["status"]))
    print("checks : errors=%d warnings=%d  -> %s"
          % (len(rep.errors), len(rep.warnings), "PASS" if not rep.errors else "FAIL"))
    if metrics:
        print("metrics: assertions=%d atomic=%s evidence=%d anchored=%s locatable=%s"
              % (metrics.get("assertions", 0), metrics.get("atomic_rate"),
                 metrics.get("evidence_rows", 0), metrics.get("anchored_rate"),
                 metrics.get("locatable_rate")))
        print("         number_traceability=%s source_completeness=%s quadruple=%s direct_share=%s"
              % (metrics.get("number_traceability"), metrics.get("source_completeness"),
                 metrics.get("quadruple_rate"), metrics.get("direct_share")))
    for e in rep.errors:
        print("  ERROR %-28s %-28s %s" % (e["code"], e["where"], e["detail"]))
    for w in rep.warnings[:30]:
        print("  WARN  %-28s %-28s %s" % (w["code"], w["where"], w["detail"]))
    if len(rep.warnings) > 30:
        print("  ... %d more warnings" % (len(rep.warnings) - 30))

    if rep.errors:
        return 1
    if a.strict and rep.warnings:
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    sys.exit(main())
