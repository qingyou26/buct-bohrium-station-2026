#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Verify an introduction / related-work draft against its evidence index.

    python3 scripts/check_writing.py \
        --draft /app/work/draft.md \
        --ledger /app/work/ledger.json \
        --evidence /app/work/evidence_index.json \
        [--refs /app/work/refs.bib] \
        [--rules resources/evidence-rules.json] \
        [--report /app/work/writing_report.json]

What it proves, per draft block:

  1. every number carries a `<!--K-xx-->` claim marker, the marker resolves to
     a ledger claim, and the claim's evidence contains that exact value;
  2. every `[@key]` citation resolves to a reference entry, and every reference
     entry has the metadata its type requires;
  3. every research gap is supported by >= N distinct cited works and is tied
     to a contribution;
  4. every contribution reaches at least one measured value and one artifact
     (table/figure) through its claims;
  5. research background contains no filler phrases and no unproven numbers.

Output: `writing_report.json` with four gates (立得住 / 分得清 / 说得实 /
对得上), coverage metrics usable as a before/after comparison, a per-number
trace, and `open_items` — the gap list a human must close.

Exit code: 0 = no errors (warnings allowed), 1 = errors, 2 = bad input.
Standard library only.
"""

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as C  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_RULES = os.path.join(HERE, "..", "resources", "evidence-rules.json")
DEFAULT_FILLER = os.path.join(HERE, "..", "resources", "filler-phrases.json")

CLAIM_TYPES = ("empirical", "qualitative", "method", "literature", "gap", "judgment")

SECTION_PATTERNS = [
    ("background", r"(background|introduction|研究背景|引言|绪论)"),
    ("related", r"(related work|related research|prior work|related literature|相关工作|文献综述)"),
    ("gap", r"(research gap|gap|problem statement|motivation|研究空白|问题陈述|研究动机)"),
    ("contributions", r"(contribution|贡献)"),
]
HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+(.*)$")
LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\S")
REASON_PRIORITY = {"exact": 0, "rounded": 1, "percent": 2, "bare_unit": 3}


# --------------------------------------------------------------------------
# loading / structure
# --------------------------------------------------------------------------
def load_rules(path):
    rules = {
        "allow_rounding": True,
        "percent_equivalence": True,
        "bare_unit_policy": "warn",
        "abs_epsilon": 1e-9,
        "min_gap_support": 2,
        "require_group_works": 2,
        "allow_year_like": True,
    }
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            rules.update(json.load(fh))
    return rules


def load_filler(path):
    if not path or not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    out = []
    for p in data.get("phrases", []):
        try:
            out.append((re.compile(p["pattern"], re.IGNORECASE), p))
        except re.error:
            continue
    return out


def detect_section(heading):
    h = (heading or "").lower()
    for name, pat in SECTION_PATTERNS:
        if re.search(pat, h):
            return name
    return "other"


def strip_comments(text):
    """Drop HTML comments (author notes) but keep the claim markers.

    A draft may carry reviewer notes in `<!-- ... -->`; those must not be
    counted as draft text, or their numbers would be audited as claims.
    Line count is preserved so reported line numbers stay meaningful.
    """
    def repl(m):
        s = m.group(0)
        if C.CLAIM_MARK.fullmatch(s.strip()):
            return s
        return re.sub(r"[^\n]", " ", s)
    return re.sub(r"<!--.*?-->", repl, text, flags=re.S)


def blocks_from_markdown(text):
    """Markdown -> list of blocks. A block is a paragraph, a heading or a list
    item, so a claim marker closes exactly the text a reader sees as one unit.
    """
    text = strip_comments(text)
    out = []
    cur, cur_start = [], 0
    section = "preamble"
    heading_text = ""

    def flush():
        nonlocal cur, cur_start
        if cur:
            out.append({
                "text": "\n".join(cur).strip(),
                "line": cur_start,
                "section": section,
                "heading": heading_text,
            })
            cur = []

    for n, line in enumerate(text.splitlines(), start=1):
        hm = HEADING.match(line)
        if hm:
            flush()
            heading_text = C.norm_space(hm.group(2))
            det = detect_section(heading_text)
            if det != "other":
                section = det
            elif len(hm.group(1)) <= 2:
                # a top-level heading starts a new, unclassified section;
                # a sub-heading inherits the section it sits in
                section = "other"
            out.append({"text": C.norm_space(line), "line": n, "section": section,
                        "heading": heading_text, "is_heading": True})
            continue
        if not line.strip():
            flush()
            continue
        if LIST_ITEM.match(line):
            flush()
            cur = [line]
            cur_start = n
            flush()
            continue
        if not cur:
            cur_start = n
        cur.append(line)
    flush()
    return out


def markers_in(text):
    return C.CLAIM_MARK.findall(text or "")


# --------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--draft", required=True)
    ap.add_argument("--ledger", required=True)
    ap.add_argument("--evidence", required=True)
    ap.add_argument("--refs", default="")
    ap.add_argument("--rules", default=DEFAULT_RULES)
    ap.add_argument("--filler", default=DEFAULT_FILLER)
    ap.add_argument("--report", default="")
    ap.add_argument("--case-id", default="")
    # overrides for repeatable before/after comparison
    ap.add_argument("--min-gap-support", type=int, default=0)
    a = ap.parse_args()

    for p in (a.draft, a.ledger, a.evidence):
        if not os.path.exists(p):
            sys.stderr.write("missing input: %s\n" % p)
            return 2
    rules = load_rules(a.rules)
    if a.min_gap_support:
        rules["min_gap_support"] = a.min_gap_support
    fillers = load_filler(a.filler)

    draft = open(a.draft, encoding="utf-8").read()
    ledger = C.read_json(a.ledger)
    index = C.read_json(a.evidence)
    refs, ref_warnings = C.load_refs(a.refs)
    refs_by_key = {r["key"]: r for r in refs}

    errors, warnings, open_items = [], [], []

    def err(kind, where, detail, fix):
        item = {"severity": "error", "kind": kind, "where": where,
                "detail": detail, "fix": fix}
        open_items.append(item)

    def warn(kind, where, detail, fix=""):
        open_items.append({"severity": "warning", "kind": kind, "where": where,
                           "detail": detail, "fix": fix})

    # ---------------- evidence index ----------------
    ev_by_id = {}
    for it in index.get("items", []):
        ev_by_id[it["id"]] = it
    number_ev = [it for it in index.get("items", []) if it["kind"] == "number"]

    # ---------------- ledger structure ----------------
    claims = {}
    for c in ledger.get("claims", []):
        cid = c.get("claim_id") or c.get("id")
        if not cid:
            err("ledger_invalid", "ledger.claims", c, "every claim needs claim_id")
            continue
        if cid in claims:
            err("ledger_duplicate", cid, "duplicate claim_id", "rename one of them")
        c["claim_id"] = cid
        ctype = c.get("type", "empirical")
        c["type"] = ctype
        if ctype not in CLAIM_TYPES:
            err("ledger_invalid", cid, "unknown claim type %r" % ctype,
                "use one of %s" % ", ".join(CLAIM_TYPES))
        claims[cid] = c

    contributions = {}
    for c in ledger.get("contributions", []):
        cid = c.get("contribution_id") or c.get("id")
        if not cid:
            err("ledger_invalid", "ledger.contributions", c,
                "every contribution needs contribution_id")
            continue
        c["contribution_id"] = cid
        contributions[cid] = c

    groups = ledger.get("groups", [])

    allowed = []
    for r in C.as_list(ledger.get("allowed_numbers")):
        toks = C.find_numbers(str(r.get("value", r)))
        if toks:
            allowed.append({"value": toks[0]["value"], "unit": toks[0]["unit"],
                            "decimals": max(toks[0]["decimals"], 3),
                            "reason": r.get("reason", "")})

    # ---------------- ledger self-audit ----------------
    for cid, c in claims.items():
        for eid in C.as_list(c.get("evidence")):
            if eid not in ev_by_id:
                err("unknown_evidence", cid, "evidence %s not in index" % eid,
                    "re-run extract_evidence.py or fix the id")
        for k in C.as_list(c.get("citations")):
            if k not in refs_by_key:
                err("dangling_citation", cid, "citation key %s not in references" % k,
                    "add the entry to refs.bib or drop the key")
        ctype = c["type"]
        if ctype in ("empirical", "qualitative") and not C.as_list(c.get("evidence")):
            err("claim_without_evidence", cid,
                "%s claim has no evidence id" % ctype,
                "bind it to an E-id, or retype it as judgment with a reason")
        if ctype == "method" and not C.as_list(c.get("method_refs")):
            err("claim_without_evidence", cid, "method claim has no method_refs",
                "add the method section/figure it describes")
        if ctype == "literature" and not C.as_list(c.get("citations")):
            err("claim_without_evidence", cid, "literature claim has no citation",
                "cite the work this sentence describes")
        if ctype == "gap":
            keys = C.as_list(c.get("citations"))
            if len(set(keys)) < rules["min_gap_support"]:
                err("thin_gap_support", cid,
                    "gap cites %d distinct works, need >= %d"
                    % (len(set(keys)), rules["min_gap_support"]),
                    "cite the specific works whose limitation creates the gap")
            if not C.as_list(c.get("addressed_by")):
                err("gap_without_contribution", cid,
                    "gap is not tied to a contribution", "add addressed_by: [C-xx]")
            for con in C.as_list(c.get("addressed_by")):
                if con not in contributions:
                    err("unknown_contribution", cid,
                        "addressed_by %s does not exist" % con, "fix the id")
        if ctype == "judgment":
            if not C.as_list(c.get("scope")):
                err("judgment_without_scope", cid,
                    "author judgment needs an explicit scope", "add scope: [...]")
            if not C.norm_space(c.get("reason", "")):
                err("judgment_without_reason", cid,
                    "author judgment needs a reason", "add reason: ...")
        # numbers inside the claim sentence must themselves be traceable
        pool = [ev_by_id[e] for e in C.as_list(c.get("evidence")) if e in ev_by_id]
        for tok in C.find_numbers(c.get("text", "")):
            if C.token_class(tok, c.get("text", "")) != "value":
                continue
            if not _match_any(tok, pool, allowed, rules):
                err("claim_number_without_provenance", cid,
                    "%s in the claim sentence has no evidence" % tok["raw"],
                    "add the E-id that holds it or remove the number")

    # ---------------- draft scan ----------------
    blocks = blocks_from_markdown(draft)
    number_trace = []
    seen_claims = set()
    numeric_blocks = 0
    numeric_blocks_ok = 0
    value_tokens = 0
    value_tokens_ok = 0
    filler_hits = []
    citations_in_draft = []
    unbound_numeric = []
    section_stats = {}
    gap_key_issues = {}
    unproven_numbers = {}
    section_keys = {}

    for blk in blocks:
        text = blk["text"]
        sec = blk["section"]
        st = section_stats.setdefault(sec, {"blocks": 0, "claims": 0,
                                            "value_tokens": 0, "value_tokens_ok": 0})
        st["blocks"] += 1
        mks = markers_in(text)
        seen_claims.update(mks)
        for c in _expand_markers(mks, claims, contributions):
            seen_claims.add(c.get("claim_id"))
        st["claims"] += len(mks)
        for mk in mks:
            if mk not in claims and mk not in contributions:
                err("unknown_claim_marker", "L%d" % blk["line"],
                    "marker %s has no ledger entry" % mk,
                    "add the claim or remove the marker")

        block_keys = set()
        for fm in C.CITE_MARK.finditer(text):
            for key in re.split(r"[;,]", fm.group(1)):
                key = key.strip().lstrip("@")
                if key:
                    block_keys.add(key)
                    citations_in_draft.append({"key": key, "line": blk["line"]})
                    if refs and key not in refs_by_key:
                        err("dangling_citation", "L%d" % blk["line"],
                            "[@%s] is not in the reference file" % key,
                            "add the entry or remove the citation")
        section_keys.setdefault(sec, set()).update(block_keys)
        for nm in C.NUM_CITE.finditer(text):
            warn("numeric_citation", "L%d" % blk["line"],
                 "[%s] style citation cannot be checked against keys" % nm.group(1),
                 "use [@key] so citation metadata can be verified")

        scan = C.NUM_CITE.sub(" ", C.CITE_MARK.sub(" ", text))
        scan = C.CLAIM_MARK.sub(" ", scan)
        if blk.get("is_heading"):
            # "## 2.1 Related work" — the numbering is structure, not a value
            scan = re.sub(r"^\s*#{1,6}\s*\d+(?:\.\d+)*\.?\s+", " ", scan)
        pool = []
        bound_claims = _expand_markers(mks, claims, contributions)
        for c in bound_claims:
            for eid in C.as_list(c.get("evidence")):
                if eid in ev_by_id:
                    pool.append(ev_by_id[eid])
        # a gap claim must carry all of its supporting citations in the same
        # paragraph, otherwise the derivation is invisible to the reader
        for c in bound_claims:
            if c.get("type") != "gap":
                continue
            missing = [k for k in C.as_list(c.get("citations")) if k not in block_keys]
            if missing:
                gap_key_issues.setdefault(c["claim_id"], []).append(
                    {"line": blk["line"], "missing": missing})
                err("gap_citation_not_in_text", "L%d" % blk["line"],
                    "%s relies on %s but the paragraph does not cite %s"
                    % (c["claim_id"], ", ".join(C.as_list(c.get("citations"))),
                       ", ".join(missing)),
                    "cite every supporting work where the gap is derived")
        # filler detection is independent of numbers: a paragraph with no
        # measurable content is exactly where a filler sentence hides
        for rx, spec in fillers:
            for m in rx.finditer(text):
                filler_hits.append({"line": blk["line"], "section": sec,
                                    "phrase": m.group(0),
                                    "why": spec.get("why", ""),
                                    "fix": spec.get("fix", "")})

        tokens = C.find_numbers(scan)
        vals = [t for t in tokens if C.token_class(t, scan) == "value"]
        if not vals:
            continue
        numeric_blocks += 1
        ok = True
        for tok in vals:
            value_tokens += 1
            st["value_tokens"] += 1
            if not mks:
                ok = False
                unbound_numeric.append({"line": blk["line"], "token": tok["raw"],
                                        "section": sec})
                err("unbound_number", "L%d" % blk["line"],
                    "number %s%s has no claim marker" % (tok["raw"], tok["unit"]),
                    "bind the sentence to a claim id (<!--K-xx-->) backed by evidence")
                continue
            hit = _match_any_detail(tok, pool, allowed, rules)
            if hit is None:
                ok = False
                for c in bound_claims:
                    unproven_numbers.setdefault(c["claim_id"], []).append(
                        {"line": blk["line"], "token": tok["raw"], "unit": tok["unit"]})
                err("number_without_provenance", "L%d" % blk["line"],
                    "number %s%s is not in any evidence bound to %s"
                    % (tok["raw"], tok["unit"], ", ".join(mks)),
                    "remove the number, or add the evidence item and bind it")
                number_trace.append({"line": blk["line"], "section": sec,
                                     "token": tok["raw"], "unit": tok["unit"],
                                     "claim": ",".join(mks), "evidence": None,
                                     "reason": "not_found"})
            else:
                value_tokens_ok += 1
                st["value_tokens_ok"] += 1
                reason = hit["reason"]
                if reason == "bare_unit" and rules.get("bare_unit_policy") != "allow":
                    warn("bare_unit", "L%d" % blk["line"],
                         "%s is quoted without the unit %r used in the evidence (%s)"
                         % (tok["raw"], hit["item"]["unit"], hit["item"]["id"]),
                         "quote the unit or state the unit once per paragraph")
                number_trace.append({"line": blk["line"], "section": sec,
                                     "token": tok["raw"], "unit": tok["unit"],
                                     "claim": ",".join(mks),
                                     "evidence": hit["item"]["id"],
                                     "reason": reason})
        if ok:
            numeric_blocks_ok += 1

    for f in filler_hits:
        err("filler_phrase", "L%d" % f["line"],
            "empty filler sentence: %r" % f["phrase"],
            f.get("fix") or "replace it with the concrete problem and its constraint")
        open_items[-1]["why"] = f.get("why", "")

    cited_keys = {c["key"] for c in citations_in_draft}

    # claims in the ledger that the draft never writes
    for cid in claims:
        if cid not in seen_claims:
            warn("claim_not_written", cid,
                 "ledger claim is never used in the draft",
                 "mark it in the draft or delete it from the ledger")

    # ---------------- contributions ----------------
    contrib_rows = []
    for cid, c in contributions.items():
        cl = [x for x in C.as_list(c.get("claims")) if x in claims]
        for x in C.as_list(c.get("claims")):
            if x not in claims:
                err("unknown_claim", cid, "contribution references %s" % x,
                    "fix the claim id")
        ev_ids, arts, nums = [], set(), []
        for cl_id in cl:
            for eid in C.as_list(claims[cl_id].get("evidence")):
                it = ev_by_id.get(eid)
                if not it:
                    continue
                ev_ids.append(eid)
                arts.add(it.get("artifact_id", ""))
                if it["kind"] == "number":
                    nums.append(it)
        if not C.norm_space(c.get("text", "")):
            err("contribution_without_text", cid, "empty contribution text",
                "write the one-sentence contribution claim")
        if not cl:
            err("unbacked_contribution", cid, "contribution has no claims",
                "list the claims that carry it")
        if not nums:
            err("unbacked_contribution", cid,
                "contribution reaches no measured value", "bind a numeric claim")
        if not arts:
            err("unbacked_contribution", cid,
                "contribution reaches no table/figure artifact",
                "bind the table or figure that shows it")
        written = cid in seen_claims
        if not written:
            warn("contribution_not_written", cid,
                 "contribution marker does not appear in the draft",
                 "mark the contribution bullet with <!--%s-->" % cid)
        unproven = []
        seen_unproven = set()
        for cl_id in cl:
            for u in unproven_numbers.get(cl_id, []):
                k = (u["line"], u["token"], u["unit"])
                if k in seen_unproven:
                    continue
                seen_unproven.add(k)
                unproven.append(u)
        contrib_rows.append({
            "contribution_id": cid,
            "claims": cl,
            "evidence_ids": ev_ids,
            "artifacts": sorted(a for a in arts if a),
            "metrics": sorted({n.get("metric", "") for n in nums if n.get("metric")}),
            "values": [" ".join(x for x in (n.get("value_text"), n.get("unit", "")) if x)
                       for n in nums],
            "unproven_values": unproven,
            "written": written,
            "status": "backed" if (nums and arts and cl and not unproven) else "unbacked",
        })

    # ---------------- groups (related work) ----------------
    group_rows, group_work_total, group_work_cited = [], 0, 0
    rel_keys = section_keys.get("related") or cited_keys
    for g in groups:
        works = C.as_list(g.get("works"))
        gid = g.get("group_id", "?")
        if not C.norm_space(g.get("dimension", "")):
            warn("group_without_dimension", gid,
                 "group has no comparison dimension",
                 "state the axis (problem setting / method route / data & eval)")
        if len(works) < rules["require_group_works"]:
            err("thin_group", gid,
                "group %s has %d works, need >= %d" % (gid, len(works),
                                                       rules["require_group_works"]),
                "add works or merge the group")
        for w in works:
            key = w.get("key", "") if isinstance(w, dict) else str(w)
            group_work_total += 1
            if refs and key not in refs_by_key:
                err("unknown_group_work", gid, "work %s not in references" % key,
                    "add the entry or fix the key")
            if isinstance(w, dict):
                for fld in ("route", "limitation"):
                    if not C.norm_space(w.get(fld, "")):
                        err("group_work_thin", gid,
                            "%s for %s is empty" % (fld, key),
                            "每篇至少写清方法路线与局限，才能在同一维度上比较")
            if key and key in rel_keys:
                group_work_cited += 1
            else:
                warn("group_work_not_cited", gid, "%s never cited in the draft" % key,
                     "cite it where the group is compared")
        group_rows.append({"group_id": gid, "dimension": g.get("dimension", ""),
                           "works": [w.get("key") if isinstance(w, dict) else w
                                     for w in works]})

    # ---------------- references ----------------
    uncited = [r["key"] for r in refs if r["key"] not in cited_keys]
    missing_meta = [{"key": r["key"], "missing": r["missing"]}
                    for r in refs if r["missing"]]
    for m in missing_meta:
        warn("reference_metadata_missing", m["key"],
             "missing %s" % ", ".join(m["missing"]),
             "fill the field; metadata must survive a row-by-row check")
    for k in uncited:
        warn("reference_uncited", k, "reference loaded but never cited",
             "cite it or drop it")
    if not refs and a.refs:
        warn("refs_unreadable", a.refs, "; ".join(ref_warnings) or "no entries")

    # ---------------- evidence conflicts / orphans ----------------
    for c in index.get("conflicts", []):
        warn("evidence_conflict", "%s @ %s" % (c.get("metric"), c.get("condition")),
             "; ".join("%s (%s)" % (v["value"], ",".join(v["evidence"]))
                       for v in c.get("values", [])),
             "report both values or mark the claim uncertain; do not average them")

    used = set()
    for c in claims.values():
        used.update(C.as_list(c.get("evidence")))
    unused = [it["id"] for it in index.get("items", []) if it["id"] not in used]

    # ---------------- gates ----------------
    bg = section_stats.get("background", {"blocks": 0, "claims": 0})
    rel = [g for g in group_rows if len(g["works"]) >= rules["require_group_works"]]
    gap_claims = [c for c in claims.values() if c["type"] == "gap"]
    gap_ok = [c for c in gap_claims
              if len(set(C.as_list(c.get("citations")))) >= rules["min_gap_support"]
              and C.as_list(c.get("addressed_by"))
              and c["claim_id"] not in gap_key_issues]
    bg_numbers = section_stats.get("background", {}).get("value_tokens", 0)
    bg_numbers_ok = section_stats.get("background", {}).get("value_tokens_ok", 0)

    gates = {
        "G1_background_grounded": {
            "label": "立得住",
            "status": "fail" if (filler_hits or bg_numbers != bg_numbers_ok
                                 or bg["blocks"] == 0) else "pass",
            "detail": {
                "background_blocks": bg["blocks"],
                "filler_phrases": len(filler_hits),
                "background_numbers": "%d/%d traceable" % (bg_numbers_ok, bg_numbers),
            },
            "fix": "把泛化铺垫换成本文要解决的具体问题与约束；背景里出现的每个数字同样要绑证据",
        },
        "G2_related_grouped": {
            "label": "分得清",
            "status": "fail" if (not groups or len(rel) < 2
                                 or group_work_cited < group_work_total) else "pass",
            "detail": {
                "groups": len(groups),
                "groups_with_>=%d_works" % rules["require_group_works"]: len(rel),
                "works_cited": "%d/%d" % (group_work_cited, group_work_total),
            },
            "fix": "至少两组、每组至少两篇；同一维度上比较问题设定/方法路线/数据与评价，并写明各自局限",
        },
        "G3_gap_supported": {
            "label": "说得实",
            "status": "fail" if (not gap_claims or len(gap_ok) < len(gap_claims)) else "pass",
            "detail": {
                "gap_claims": len(gap_claims),
                "sufficiently_supported": len(gap_ok),
                "min_support": rules["min_gap_support"],
            },
            "fix": "空白必须由已引工作的共同限制或冲突结论推出，并指向具体贡献条目",
        },
        "G4_contributions_aligned": {
            "label": "对得上",
            "status": "fail" if (not contrib_rows or any(
                r["status"] != "backed" for r in contrib_rows)) else "pass",
            "detail": {
                "contributions": len(contrib_rows),
                "backed": sum(1 for r in contrib_rows if r["status"] == "backed"),
                "unwritten": sum(1 for r in contrib_rows if not r["written"]),
                "unproven_values": sum(len(r["unproven_values"]) for r in contrib_rows),
            },
            "fix": "每条贡献都要能走到一个具体数值和一个图表/工件；走不到就降级为作者判断或删掉",
        },
    }

    fails = [i for i in open_items if i["severity"] == "error"]
    warns = [i for i in open_items if i["severity"] == "warning"]
    status = "fail" if fails else ("warn" if warns else "pass")

    def rate(ok, total):
        pct = (100.0 * ok / total) if total else 100.0
        return "%d/%d (%.1f%%)" % (ok, total, pct)

    report = {
        "case_id": a.case_id or ledger.get("case_id", ""),
        "generator": "check_writing.py v1.0",
        "status": status,
        "verdict": {
            "errors": len(fails),
            "warnings": len(warns),
            "headline": ("draft is traceable: every number, citation, gap and "
                         "contribution resolves" if status != "fail"
                         else "%d blocking issue(s); see open_items" % len(fails)),
        },
        "inputs": {"draft": a.draft, "ledger": a.ledger, "evidence": a.evidence,
                   "refs": a.refs, "rules": a.rules},
        "gates": gates,
        "metrics": {
            "blocks": len(blocks),
            "claims_in_ledger": len(claims),
            "claims_written": len(seen_claims & set(claims)),
            "numeric_blocks": numeric_blocks,
            "numeric_blocks_with_provenance": numeric_blocks_ok,
            "number_provenance_rate": rate(numeric_blocks_ok, numeric_blocks),
            "value_tokens": value_tokens,
            "value_tokens_traceable": value_tokens_ok,
            "value_token_provenance_rate": rate(value_tokens_ok, value_tokens),
            "citations_in_draft": len(citations_in_draft),
            "contributions": len(contrib_rows),
            "contribution_backing_rate": rate(
                sum(1 for r in contrib_rows if r["status"] == "backed"),
                len(contrib_rows)),
            "gap_claims": len(gap_claims),
            "gap_support_rate": rate(len(gap_ok), len(gap_claims)),
            "groups": len(groups),
            "group_work_citation_rate": rate(group_work_cited, group_work_total),
            "references": len(refs),
            "evidence_items": len(index.get("items", [])),
            "evidence_used": len(used),
            "evidence_utilization": rate(len(used), len(index.get("items", []))),
        },
        "sections": section_stats,
        "contributions": contrib_rows,
        "groups": group_rows,
        "number_trace": number_trace,
        "references": {"total": len(refs), "uncited": uncited,
                       "missing_metadata": missing_meta},
        "unused_evidence": unused[:200],
        "open_items": open_items,
    }

    if a.report:
        C.write_json(a.report, report)

    print("status: %s  (errors %d, warnings %d)" % (status, len(fails), len(warns)))
    for name, g in gates.items():
        print("  %-28s %-4s %s" % (name, g["status"], json.dumps(
            g["detail"], ensure_ascii=False)))
    m = report["metrics"]
    print("  number provenance : %s" % m["number_provenance_rate"])
    print("  contribution rate : %s" % m["contribution_backing_rate"])
    print("  gap support       : %s" % m["gap_support_rate"])
    print("  evidence used     : %s" % m["evidence_utilization"])
    for i in fails[:15]:
        print("  ERROR %-28s %-8s %s" % (i["kind"], i["where"], i["detail"]))
    if a.report:
        print("report: %s" % a.report)
    return 1 if fails else 0


def _expand_markers(mks, claims, contributions):
    """A block marker binds either one claim or all claims of a contribution."""
    out = []
    for m in mks:
        if m in claims:
            out.append(claims[m])
        elif m in contributions:
            for cl in C.as_list(contributions[m].get("claims")):
                if cl in claims:
                    out.append(claims[cl])
    return out


def _match_any_detail(tok, pool, allowed, rules):
    best = None
    for it in pool:
        if it.get("kind") != "number":
            continue
        ok, reason = C.match_number(tok, it["value"], it.get("unit", ""), rules)
        if ok and (best is None or
                   REASON_PRIORITY.get(reason, 9) < REASON_PRIORITY.get(best["reason"], 9)):
            best = {"item": it, "reason": reason}
    if best:
        if best["reason"] == "bare_unit" and rules.get("bare_unit_policy") == "error":
            return None
        return best
    for a in allowed:
        ok, reason = C.match_number(tok, a["value"], a["unit"], rules)
        if ok:
            return {"item": {"id": "allowed:%s" % a["reason"], "unit": a["unit"]},
                    "reason": "allowed"}
    return None


def _match_any(tok, pool, allowed, rules):
    return _match_any_detail(tok, pool, allowed, rules) is not None


if __name__ == "__main__":
    sys.exit(main())
