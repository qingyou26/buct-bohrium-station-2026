#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Turn the evidence index + claim ledger into a fill-in writing skeleton.

    python3 scripts/build_skeleton.py \
        --ledger /app/work/ledger.json \
        --evidence /app/work/evidence_index.json \
        [--refs /app/work/refs.bib] \
        --out /app/work/skeleton.md \
        [--lang en|zh]

The skeleton is deliberately *not* prose. It lays out the four sections the
task requires (background / related work / gap / contributions), places one
line per ledger claim with its `<!--K-xx-->` marker, prints the group
comparison table shell, and marks every missing piece as `TODO`. Nothing is
invented: a slot without a ledger claim says so.

Output is Markdown so the writer (human or agent) keeps the markers while
filling in the sentences, then runs check_writing.py on the result.

Standard library only.
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as C  # noqa: E402

H = {
    "en": {
        "title": "# Draft skeleton (introduction + related work)",
        "howto": [
            "Replace every `TODO` with a real sentence; keep the `<!--K-xx-->` marker on the same line.",
            "Do not introduce a number that is not already in the evidence index and bound to a claim.",
            "Cite with a key in square brackets (`[`, `@key`, `]`) so citation metadata can be checked.",
            "`<!-- meta: ... -->` lines are working notes: they are ignored by the checker and by the renderer.",
            "When done: `python3 scripts/check_writing.py --draft ... --ledger ... --evidence ...`",
        ],
        "background": "## 1. Background",
        "background_goal": "Concrete problem + constraints + why it is unsolved now. No \"has attracted extensive attention\" filler.",
        "related": "## 2. Related work",
        "related_goal": "Group by problem setting / method route / data & evaluation; compare inside a group, do not summarise paper by paper.",
        "gap": "## 3. Research gap",
        "gap_goal": "The gap must follow from the cited works' shared limitation or conflicting findings, and point at a contribution.",
        "contrib": "## 4. Contributions",
        "contrib_goal": "One line per contribution, each reaching a measured value and an artifact.",
        "appendix": "## Appendix A. Evidence not used yet",
        "gaps": "## Appendix B. Gaps to close before submission",
        "work": "Work", "setting": "Problem setting", "route": "Method route",
        "eval": "Data & evaluation", "limit": "Stated limitation",
        "support": "supported by", "addr": "addressed by",
        "todo_claim": "TODO write the sentence for this claim",
        "todo_more": "TODO add at least one more work to compare",
        "todo_gap": "TODO derive the gap from the cited works",
        "todo_contrib": "TODO state the contribution (no numbers without evidence)",
    },
    "zh": {
        "title": "# 写作骨架（引言 + 相关工作）",
        "howto": [
            "把每个 `TODO` 换成真实句子，`<!--K-xx-->` 标记留在同一行。",
            "不要引入 evidence_index 里没有、且未绑定到声明的数字。",
            "引用写成方括号加 key（`[`、`@key`、`]`），否则引用元数据无法核对。",
            "`<!-- meta: ... -->` 行是工作备注：渲染与核对都会忽略它。",
            "写完后运行：`python3 scripts/check_writing.py --draft ... --ledger ... --evidence ...`",
        ],
        "background": "## 1. 研究背景",
        "background_goal": "具体问题 + 技术约束 + 为什么现在仍未解决；禁止“近年来受到广泛关注”式铺垫。",
        "related": "## 2. 相关工作",
        "related_goal": "按问题设定 / 方法路线 / 数据与评价分组；组内比较取舍，不要逐篇摘要。",
        "gap": "## 3. 研究空白",
        "gap_goal": "空白必须由已引工作的共同限制或冲突结论推出，并指向具体贡献。",
        "contrib": "## 4. 贡献",
        "contrib_goal": "每条贡献一行，且能走到一个实测数值与一个图表工件。",
        "appendix": "## 附录 A. 尚未使用的证据",
        "gaps": "## 附录 B. 提交前必须补齐的缺口",
        "work": "工作", "setting": "问题设定", "route": "方法路线",
        "eval": "数据与评价", "limit": "已述局限",
        "support": "支持", "addr": "对应贡献",
        "todo_claim": "TODO 为这条声明写出句子",
        "todo_more": "TODO 这一组至少再补一篇可比较的工作",
        "todo_gap": "TODO 从已引工作推出空白",
        "todo_contrib": "TODO 写清贡献（没有证据就不要写数字）",
    },
}


def claim_line(c, t, refs_by_key):
    """One scaffold line per claim. The marker must sit on the same line as
    the sentence (and every supporting citation with it), because the checker
    binds a whole paragraph to the markers it finds inside that paragraph."""
    body = C.norm_space(c.get("text", "")) or t["todo_claim"]
    if c.get("type") == "gap":
        cites = " ".join("[@%s]" % k for k in C.as_list(c.get("citations")))
        body = "%s %s" % (body, cites)
    bits = ["- [ ] %s <!--%s-->" % (body, c.get("claim_id", "K-?"))]
    if c.get("type") == "gap":
        bits.append("  - `%s`: %s" % (t["addr"],
                                      ", ".join(C.as_list(c.get("addressed_by"))) or "TODO"))
    ev = C.as_list(c.get("evidence"))
    if ev:
        bits.append("  - evidence: %s" % ", ".join(ev))
    if C.as_list(c.get("scope")):
        bits.append("  - scope: %s" % "; ".join(str(s) for s in C.as_list(c.get("scope"))))
    return "\n".join(bits)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ledger", required=True)
    ap.add_argument("--evidence", required=True)
    ap.add_argument("--refs", default="")
    ap.add_argument("--out", required=True)
    ap.add_argument("--lang", default="en", choices=["en", "zh"])
    ap.add_argument("--case-id", default="")
    a = ap.parse_args()

    for p in (a.ledger, a.evidence):
        if not os.path.exists(p):
            sys.stderr.write("missing input: %s\n" % p)
            return 2
    t = H[a.lang]
    ledger = C.read_json(a.ledger)
    index = C.read_json(a.evidence)
    refs, _ = C.load_refs(a.refs)
    refs_by_key = {r["key"]: r for r in refs}
    ev_by_id = {it["id"]: it for it in index.get("items", [])}

    claims = ledger.get("claims", [])
    by_type = {}
    for c in claims:
        by_type.setdefault(c.get("type", "empirical"), []).append(c)
    contributions = ledger.get("contributions", [])
    groups = ledger.get("groups", [])

    L = []
    L.append("<!-- generated by build_skeleton.py from %s + %s -->"
             % (os.path.basename(a.ledger), os.path.basename(a.evidence)))
    L.append("<!-- This is a scaffold, not a draft. Fill the TODOs. -->")
    L.append("")
    L.append(t["title"])
    L.append("")
    L.append("`case_id`: `%s`" % (a.case_id or ledger.get("case_id", "")))
    L.append("")
    for line in t["howto"]:
        L.append("> %s" % line)
    L.append("")

    # 1 background
    L.append(t["background"])
    L.append("")
    L.append("<!-- %s -->" % t["background_goal"])
    L.append("")
    bg = [c for c in claims if c.get("section") == "background"] or by_type.get("literature", [])
    if not bg:
        L.append("- [ ] TODO %s" % t["todo_claim"])
    for c in bg:
        L.append(claim_line(c, t, refs_by_key))
    L.append("")

    # 2 related work
    L.append(t["related"])
    L.append("")
    L.append("<!-- %s -->" % t["related_goal"])
    L.append("")
    if not groups:
        L.append("- [ ] TODO add `groups` to the ledger: one group per method route, "
                 "each with >= 2 works, a route and a stated limitation")
    for gi, g in enumerate(groups, start=1):
        L.append("### 2.%d %s" % (gi, g.get("dimension") or "TODO comparison dimension"))
        L.append("")
        L.append("| %s | %s | %s | %s | %s |" % (t["work"], t["setting"], t["route"],
                                                  t["eval"], t["limit"]))
        L.append("|---|---|---|---|---|")
        works = C.as_list(g.get("works"))
        if not works:
            L.append("| TODO | | | | |")
        for w in works:
            if isinstance(w, dict):
                L.append("| [@%s] | %s | %s | %s | %s |" % (
                    w.get("key", "TODO"), w.get("setting", ""), w.get("route", ""),
                    w.get("eval", ""), w.get("limitation", "")))
            else:
                L.append("| [@%s] | | | | |" % w)
        L.append("")
        link = [c for c in claims if g.get("claim_id") and c.get("claim_id") == g["claim_id"]]
        for c in link:
            L.append(claim_line(c, t, refs_by_key))
        if len(works) < 2:
            L.append("- [ ] %s" % t["todo_more"])
        L.append("")

    # 3 gap
    L.append(t["gap"])
    L.append("")
    L.append("<!-- %s -->" % t["gap_goal"])
    L.append("")
    gaps = by_type.get("gap", [])
    if not gaps:
        L.append("- [ ] %s" % t["todo_gap"])
    for c in gaps:
        L.append(claim_line(c, t, refs_by_key))
    L.append("")

    # 4 contributions
    L.append(t["contrib"])
    L.append("")
    L.append("<!-- %s -->" % t["contrib_goal"])
    L.append("")
    for c in contributions:
        ev, arts, nums = [], set(), []
        for cl in C.as_list(c.get("claims")):
            clm = next((x for x in claims if x.get("claim_id") == cl), None)
            if not clm:
                continue
            for eid in C.as_list(clm.get("evidence")):
                it = ev_by_id.get(eid)
                if not it:
                    continue
                ev.append(eid)
                arts.add(it.get("artifact_id", ""))
                if it["kind"] == "number":
                    nums.append(it)
        L.append("- [ ] %s <!--%s-->" % (C.norm_space(c.get("text", "")) or t["todo_contrib"],
                                        c.get("contribution_id", "C-?")))
        L.append("  - claims: %s" % (", ".join(C.as_list(c.get("claims"))) or "TODO"))
        L.append("  - evidence: %s" % (", ".join(ev) or "TODO"))
        L.append("  - artifacts: %s" % (", ".join(sorted(x for x in arts if x)) or "TODO"))
        L.append("  - values: %s" % (", ".join(
            " ".join(x for x in (n.get("value_text"), n.get("unit", "")) if x)
            for n in nums) or "TODO"))
    if not contributions:
        L.append("- [ ] TODO add `contributions` to the ledger")
    L.append("")

    # appendix A: unused evidence
    used = set()
    for c in claims:
        used.update(C.as_list(c.get("evidence")))
    unused = [it for it in index.get("items", []) if it["id"] not in used]
    L.append(t["appendix"])
    L.append("")
    if not unused:
        L.append("_all extracted evidence is bound to at least one claim_")
    else:
        L.append("| id | metric | condition | value | artifact |")
        L.append("|---|---|---|---|---|")
        for it in unused[:80]:
            L.append("| %s | %s | %s | %s %s | %s |" % (
                it["id"], it.get("metric", ""), it.get("condition", ""),
                it.get("value_text", it.get("text", "")[:40]), it.get("unit", ""),
                it.get("artifact_id", "")))
        if len(unused) > 80:
            L.append("")
            L.append("_... %d more_" % (len(unused) - 80))
    L.append("")

    # appendix B: pre-writing gaps
    L.append(t["gaps"])
    L.append("")
    gap_rows = []
    for c in claims:
        cid = c.get("claim_id")
        if c.get("type") == "gap" and len(set(C.as_list(c.get("citations")))) < 2:
            gap_rows.append("`%s` gap cites fewer than 2 works" % cid)
        if c.get("type") in ("empirical", "qualitative") and not C.as_list(c.get("evidence")):
            gap_rows.append("`%s` %s claim has no evidence id" % (cid, c.get("type")))
        for eid in C.as_list(c.get("evidence")):
            if eid not in ev_by_id:
                gap_rows.append("`%s` points at unknown evidence %s" % (cid, eid))
        for k in C.as_list(c.get("citations")):
            if refs and k not in refs_by_key:
                gap_rows.append("`%s` cites unknown key %s" % (cid, k))
    for c in contributions:
        if not C.as_list(c.get("claims")):
            gap_rows.append("`%s` contribution has no claims" % c.get("contribution_id"))
    for g in groups:
        works = C.as_list(g.get("works"))
        if len(works) < 2:
            gap_rows.append("group `%s` has %d work(s)" % (g.get("group_id", "?"), len(works)))
    for r in refs:
        if r["missing"]:
            gap_rows.append("reference `%s` missing: %s" % (r["key"], ", ".join(r["missing"])))
    if not gap_rows:
        L.append("- none detected from the ledger; still verify against the draft")
    else:
        for row in gap_rows:
            L.append("- %s" % row)
    L.append("")

    C.write_text(a.out, "\n".join(L))
    print("skeleton: %s (%d claims, %d contributions, %d groups, %d unused evidence)"
          % (a.out, len(claims), len(contributions), len(groups), len(unused)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
