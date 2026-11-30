#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""export_trig.py — 把 result.json 导出成纳米出版物 TriG（三个命名图）。

结构对齐 Nanopublication 的常规形态：
  断言图 assertion        —— 主体/谓词/客体 + 限定条件 + 极性 + 断言类型 + 证伪方式
  来源图 provenance       —— 证据片段、位置、来源文档、抽取方法
  发布信息图 pubinfo      —— 断言 id、可信度、缺口、许可、导出时间

用法：
  python3 scripts/export_trig.py --result output/result.json --out output/nanopubs.trig
  python3 scripts/export_trig.py --result output/result.json --out out.trig \
      --created 2026-01-01T00:00:00Z --verify

诚实边界：这是 TriG 的**语法子集**（Turtle 词法 + 命名图）。脚本只做自身结构计数，
没有内置 RDF 解析器，因此不声称“已通过 RDF 校验”；下游可用 rdflib / riot 再验。
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nanopub_lib as lib  # noqa: E402

PREFIX = """@prefix np:   <http://www.nanopub.org/nschema#> .
@prefix prov: <http://www.w3.org/ns/prov#> .
@prefix dct:  <http://purl.org/dc/terms/> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix xsd:  <http://www.w3.org/2001/XMLSchema#> .
@prefix rel:  <https://w3id.org/station-p1/rel/> .
"""
NS = "https://w3id.org/station-p1/np/"


def slug(text, fallback="x"):
    s = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff._-]+", "_", (text or "")).strip("_")
    return s[:60] or fallback


def lit(value):
    """Turtle 字符串字面量转义。"""
    if value is None:
        value = ""
    s = str(value)
    s = s.replace("\\", "\\\\").replace('"', '\\"')
    s = s.replace("\r", "\\r").replace("\n", "\\n").replace("\t", "\\t")
    return '"%s"' % s


def num_lit(v):
    try:
        return '"%s"^^xsd:decimal' % ("%g" % float(v))
    except (TypeError, ValueError):
        return lit(v)


def int_lit(v):
    try:
        return '"%d"^^xsd:integer' % int(v)
    except (TypeError, ValueError):
        return lit(v)


def bool_lit(v):
    return '"%s"^^xsd:boolean' % ("true" if v else "false")


def I(uri):
    return "<%s>" % uri


def emit(result, preds, created_iso):
    meta = result.get("source_metadata") or {}
    cid = slug(result.get("case_id") or "case")
    base = "%s%s/" % (NS, cid)
    src_iri = "%ssource/%s" % (base, slug(meta.get("source_id") or "src"))
    out = [PREFIX]
    out.append("# case_id: %s" % (result.get("case_id") or ""))
    out.append("# status:  %s" % (result.get("status") or ""))
    out.append("")

    for i, np_row in enumerate(result.get("nanopublications") or [], start=1):
        ass = np_row.get("assertion") or {}
        aid = slug(ass.get("assertion_id") or "a%03d" % i)
        np_iri = "%s%s" % (base, aid)
        a_iri = "%s/assertion" % np_iri
        p_iri = "%s/provenance" % np_iri
        pi_iri = "%s/pubinfo" % np_iri
        claim = "%s/claim" % a_iri
        subj_name = (ass.get("subject") or {}).get("name") or "unknown_subject"
        obj_name = (ass.get("object") or {}).get("name") or "unknown_object"
        subj = "%sentity/%s" % (base, slug(subj_name))
        obj = "%sentity/%s" % (base, slug(obj_name))
        pid = (ass.get("predicate") or {}).get("id") or "related-to"
        p = preds.get(pid) or {}
        pred_iri = p.get("iri") or ("https://w3id.org/station-p1/rel/%s" % slug(pid))
        quals = ass.get("qualifiers") or {}
        prov = np_row.get("provenance") or {}

        out.append("# --- nanopublication %s ---" % aid)
        out.append("%s np:hasAssertion %s ;" % (I(np_iri), I(a_iri)))
        out.append("    np:hasProvenance %s ;" % I(p_iri))
        out.append("    np:hasPublicationInfo %s ." % I(pi_iri))
        out.append("")

        # --- assertion graph
        out.append("%s {" % I(a_iri))
        out.append("  %s a rel:ScientificAssertion ;" % I(claim))
        out.append("      rel:subject %s ;" % I(subj))
        out.append("      rel:predicate %s ;" % I(pred_iri))
        out.append("      rel:object %s ;" % I(obj))
        out.append("      rel:text %s ;" % lit(ass.get("text")))
        out.append("      rel:polarity %s ;" % lit(ass.get("polarity")))
        out.append("      rel:claimType %s ;" % lit(ass.get("claim_type")))
        if ass.get("falsification_test"):
            out.append("      rel:falsificationTest %s ;" % lit(ass.get("falsification_test")))
        atom = ass.get("atomicity") or {}
        if atom.get("split_from"):
            out.append("      rel:splitFrom %s ;" % lit(atom.get("split_from")))
        out.append("      rel:atomic %s ;" % bool_lit(bool(atom.get("single_claim"))))
        for k, v in quals.items():
            out.append("      rel:qualifier [ rel:key %s ; rel:value %s ] ;"
                       % (lit(k), lit(v)))
        out.append("      rel:assertionId %s ." % lit(ass.get("assertion_id")))
        out.append("  %s a rel:Entity ; rdfs:label %s ." % (I(subj), lit(subj_name)))
        out.append("  %s a rel:Entity ; rdfs:label %s ." % (I(obj), lit(obj_name)))
        out.append("}")
        out.append("")

        # --- provenance graph
        out.append("%s {" % I(p_iri))
        out.append("  %s prov:wasAttributedTo %s ;" % (I(p_iri), I(src_iri)))
        out.append("      prov:generatedAtTime %s ;" % (lit(created_iso) + "^^xsd:dateTime"))
        out.append("      rel:method %s ." % lit(prov.get("method")))
        for ev in np_row.get("evidence") or []:
            eid = slug(ev.get("evidence_id") or "e")
            e_iri = "%sevidence/%s/%s" % (base, aid, eid)
            loc = ev.get("locator") or {}
            out.append("  %s a rel:Evidence ;" % I(e_iri))
            out.append("      rel:claim %s ;" % I(claim))
            out.append("      rel:role %s ;" % lit(ev.get("role")))
            out.append("      rel:snippet %s ;" % lit(ev.get("snippet")))
            if loc.get("doc"):
                out.append("      rel:doc %s ;" % lit(loc.get("doc")))
            if loc.get("page") is not None:
                out.append("      rel:page %s ;" % int_lit(loc.get("page")))
            if loc.get("section"):
                out.append("      rel:section %s ;" % lit(loc.get("section")))
            if loc.get("block_id"):
                out.append("      rel:blockId %s ;" % lit(loc.get("block_id")))
            if loc.get("char_start") is not None and loc.get("char_end") is not None:
                out.append("      rel:charStart %s ;" % int_lit(loc.get("char_start")))
                out.append("      rel:charEnd %s ;" % int_lit(loc.get("char_end")))
            if loc.get("figure"):
                out.append("      rel:figure %s ;" % lit(loc.get("figure")))
            if loc.get("table"):
                out.append("      rel:table %s ;" % lit(loc.get("table")))
            out.append("      rel:minimalSufficient %s ." % bool_lit(ev.get("minimal_sufficient")))
        out.append("  %s a rel:SourceDocument ;" % I(src_iri))
        out.append("      dct:title %s ;" % lit(meta.get("title")))
        for author in meta.get("authors") or []:
            out.append("      dct:creator %s ;" % lit(author))
        if meta.get("year") is not None:
            out.append("      dct:issued %s ;" % (lit(meta["year"]) + "^^xsd:gYear"))
        if meta.get("doi"):
            out.append("      rel:doi %s ;" % lit(meta.get("doi")))
        if meta.get("version"):
            out.append("      rel:version %s ;" % lit(meta.get("version")))
        if meta.get("material_sha256"):
            out.append("      rel:sha256 %s ;" % lit(meta.get("material_sha256")))
        out.append("      rel:sourceId %s ." % lit(meta.get("source_id")))
        out.append("}")
        out.append("")

        # --- publication info graph
        cred = np_row.get("credibility") or {}
        out.append("%s {" % I(pi_iri))
        out.append("  %s a np:Nanopublication ;" % I(np_iri))
        out.append("      dct:created %s ;" % (lit(created_iso) + "^^xsd:dateTime"))
        out.append("      dct:license <https://creativecommons.org/licenses/by/4.0/> ;")
        out.append("      rel:caseId %s ;" % lit(result.get("case_id")))
        out.append("      rel:credibilityGrade %s ;" % lit(cred.get("grade")))
        out.append("      rel:credibilityScore %s ;" % num_lit(cred.get("score")))
        for b in cred.get("basis") or []:
            out.append("      rel:basis %s ;" % lit(b))
        out.append("      rel:reviewStatus %s ." % lit(prov.get("review_status") or "machine_draft"))
        for g in np_row.get("gaps") or []:
            out.append("  %s rel:gap [ rel:field %s ; rel:status %s ; rel:needs %s ] ."
                       % (I(np_iri), lit(g.get("field")), lit(g.get("status")),
                          lit(g.get("needs"))))
        out.append("}")
        out.append("")

    return "\n".join(out), base


def main() -> int:
    ap = argparse.ArgumentParser(description="export result.json to nanopublication TriG")
    ap.add_argument("--result", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--created", default=None,
                    help="导出时间（ISO8601，默认当前 UTC）；示例请传固定值以便复现")
    ap.add_argument("--vocab", default=None)
    ap.add_argument("--verify", action="store_true", help="导出后做自身结构计数")
    a = ap.parse_args()

    result = lib.load_json(a.result)
    vocab = lib.load_vocab(a.vocab) if a.vocab else lib.load_vocab()
    preds = {p["id"]: p for p in vocab.get("predicates", [])}
    created = a.created or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if not re.match(r"^\d{4}-\d{2}-\d{2}T", created):
        print("--created must look like 2026-01-01T00:00:00Z", file=sys.stderr)
        return 2

    text, _ = emit(result, preds, created)
    d = os.path.dirname(os.path.abspath(a.out))
    if d and not os.path.isdir(d):
        os.makedirs(d, exist_ok=True)
    with open(a.out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text.rstrip() + "\n")

    n_np = len(re.findall(r"np:hasAssertion", text))
    n_graph = len(re.findall(r"^<[^>]+> \{$", text, re.M))
    bad = re.findall(r"<(?!(?:https?|urn):)[A-Za-z]+:[^>]*>", text)
    print("wrote %s" % a.out)
    print("nanopublications=%d named_graphs=%d bytes=%d"
          % (n_np, n_graph, len(text.encode("utf-8"))))
    if bad:
        print("BAD IRI (prefixed name inside <>): %s" % sorted(set(bad))[:5])
        return 1
    if a.verify:
        want = len(result.get("nanopublications") or [])
        ok = (n_np == want and n_graph == want * 3)
        print("verify: %s (expect %d np, %d graphs)"
              % ("PASS" if ok else "FAIL", want, want * 3))
        return 0 if ok else 1
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    sys.exit(main())
