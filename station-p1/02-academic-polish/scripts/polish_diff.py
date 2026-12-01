#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""polish_diff.py -- 生成“润色前 / 润色后”逐句对照与改动率（纯标准库）。

用法
----
    python3 scripts/polish_diff.py --result /app/output/result.json \
        --out /app/work/diff.md --json /app/work/diff.json

输入：result.json（含 segments[]，每段有 segment_id / source / target / edits[]），
      或任何形如 {"segments": [...]} / [...] 的成对文本文件。
输出：Markdown 对照稿（CriticMarkup 标记：[-删除-] {+新增+}）+ 每段改动率 JSON。

改动率（changed_ratio）定义
----------------------------
    1 - SequenceMatcher(src_tokens, tgt_tokens).ratio()，取值 0–1。
    中英文分词粒度不同（英文按词，中文按连续汉字串），所以中文的改动率天然偏高，
    同一个阈值在中英两语上不可直接比较 —— 脚本会在报告里分语言给出中位数。

为什么需要它：整段重写的稿子读起来很顺，但没人能核实改了什么。逐句 diff 把
“改了什么”变成可核对的字节差，改动率则把“改了多少”变成可比较的数。
"""

import argparse
import difflib
import json
import os
import sys

CJK = "\u4e00-\u9fff\u3400-\u4dbf"
_TOKENS = {}


def tokens(text, mode="ratio"):
    """mode=ratio：中文按单字、英文按词，用于算改动率；
    mode=display：中文按连续汉字串，用于生成可读的对照标记。"""
    import re
    if mode not in _TOKENS:
        cjk = "[%s]" % CJK if mode == "ratio" else "[%s]+" % CJK
        _TOKENS[mode] = re.compile(
            cjk + r"|[A-Za-z]+(?:['\u2019\-][A-Za-z]+)*|\d+(?:[.,]\d+)*|[^\sA-Za-z0-9" + CJK + "]")
    return _TOKENS[mode].findall(text or "")


def tokenize(text):
    return tokens(text, "ratio")


def has_cjk(text):
    import re
    return bool(re.search(r"[%s]" % CJK, text or ""))


def changed_ratio(src, tgt):
    a, b = tokenize(src), tokenize(tgt)
    if not a and not b:
        return 0.0
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return round(1.0 - sm.ratio(), 4)


def span_tokens(text):
    """返回 [(token, start, end)]，用于按原文切片，保证对照稿里的空格与标点不变。"""
    tokens("", "ratio")  # 确保正则已编译
    return [(m.group(0), m.start(), m.end()) for m in _TOKENS["ratio"].finditer(text or "")]


def slice_text(text, spans):
    if not spans:
        return ""
    start = spans[0][1]
    if start > 0 and text[start - 1] in " \t":
        start -= 1
    return text[start:spans[-1][2]]


def inline_diff(src, tgt):
    """CriticMarkup 对照：[-原文-] {+改文+}。切片取自原文，空格不被重排。"""
    src, tgt = src or "", tgt or ""
    a, b = span_tokens(src), span_tokens(tgt)
    sm = difflib.SequenceMatcher(None, [t[0] for t in a], [t[0] for t in b], autojunk=False)
    parts = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            parts.append(slice_text(src, a[i1:i2]))
            continue
        old, new = slice_text(src, a[i1:i2]), slice_text(tgt, b[j1:j2])
        if old:
            parts.append("[-%s-]" % old)
        if new:
            parts.append("{+%s+}" % new)
    return "".join(parts)


def segments_of(data):
    if isinstance(data, list):
        return data
    if isinstance(data, dict) and isinstance(data.get("segments"), list):
        return data["segments"]
    if isinstance(data, dict) and isinstance(data.get("translation"), list):
        return data["translation"]
    return []


def load_pairs(path):
    """返回 [(segment_id, source, target, edits)]。"""
    data = json.load(open(path, encoding="utf-8-sig"))
    rows = []
    for i, seg in enumerate(segments_of(data), 1):
        sid = seg.get("segment_id") or "s%03d" % i
        src = seg.get("source", "")
        tgt = seg.get("target", "")
        if not tgt:
            continue
        rows.append((sid, src, tgt, seg.get("edits") or []))
    return rows


def main():
    ap = argparse.ArgumentParser(description="生成润色前后逐句对照")
    ap.add_argument("--result", required=True, help="result.json 或 {segments:[...]} 文件")
    ap.add_argument("--out", help="Markdown 输出路径")
    ap.add_argument("--json", dest="json_out", help="改动率 JSON 输出路径")
    ap.add_argument("--max-change", type=float, default=0.65,
                    help="改动率超过此值标 over_rewrite（与 qc.py 默认一致）")
    a = ap.parse_args()

    if not os.path.isfile(a.result):
        sys.stderr.write("ERROR: 找不到 %s\n" % a.result)
        return 2
    try:
        rows = load_pairs(a.result)
    except (ValueError, UnicodeDecodeError) as exc:
        sys.stderr.write("ERROR: 无法解析 JSON（%s）。请检查文件是否为合法 UTF-8 JSON。\n" % exc)
        return 2
    if not rows:
        sys.stderr.write("ERROR: 没有可对照的段（segments[] 为空或缺 target）\n")
        return 1

    table = ["| 段号 | 改动率 | 修改项 | 标记 |", "|-|-|-|-|"]
    detail, details, over = [], [], []
    zh_ratios, en_ratios = [], []
    type_count = {}
    for sid, src, tgt, edits in rows:
        r = changed_ratio(src, tgt)
        (zh_ratios if has_cjk(src) else en_ratios).append(r)
        flags = []
        if r > a.max_change:
            flags.append("over_rewrite")
            over.append(sid)
        for e in edits:
            type_count[e.get("type", "?")] = type_count.get(e.get("type", "?"), 0) + 1
        table.append("| %s | %.2f | %d | %s |" % (sid, r, len(edits), ", ".join(flags) or "-"))
        details.append({
            "segment_id": sid,
            "changed_ratio": r,
            "lang": "zh" if has_cjk(src) else "en",
            "over_rewrite": r > a.max_change,
            "edits": len(edits),
        })
        block = ["", "### %s · 改动率 %.2f" % (sid, r), "",
                 "- 原文：%s" % src, "- 改文：%s" % tgt,
                 "- 差异：`%s`" % inline_diff(src, tgt)]
        if edits:
            block.append("- 修改项：")
            for e in edits:
                block.append("  - `%s` %s → %s —— %s"
                             % (e.get("type", "?"),
                                e.get("before", "") or "（空）",
                                e.get("after", "") or "（空）",
                                e.get("reason", "") or "（缺理由）"))
        detail.extend(block)

    summary = {
        "segments": len(rows),
        "edited_segments": sum(1 for d in details if d["changed_ratio"] > 0),
        "keep_only_segments": sum(1 for d in details if d["edits"] > 0 and d["changed_ratio"] == 0),
        "mean_changed_ratio": round(sum(d["changed_ratio"] for d in details) / len(details), 4),
        "median_changed_ratio_en": sorted(en_ratios)[len(en_ratios) // 2] if en_ratios else None,
        "median_changed_ratio_zh": sorted(zh_ratios)[len(zh_ratios) // 2] if zh_ratios else None,
        "over_rewrite": over,
        "edits_by_type": dict(sorted(type_count.items())),
        "segments_detail": details,
    }
    head = ["共 %d 段，改动 %d 段（另有 %d 段只记 KEEP），平均改动率 %.2f%s%s"
            % (summary["segments"], summary["edited_segments"], summary["keep_only_segments"],
               summary["mean_changed_ratio"],
               "，英文中位 %.2f" % summary["median_changed_ratio_en"] if en_ratios else "",
               "，中文中位 %.2f" % summary["median_changed_ratio_zh"] if zh_ratios else "")]
    if over:
        head.append("注意：%d 段改动率超过 %.2f，逐段复核是否属于过度改写。"
                    % (len(over), a.max_change))

    md = ["# 润色前后逐句对照", ""] + head + [""]
    md.append("标记：`[-删除-]` `{+新增+}`；改动率 = 1 − 词级相似度（中文按字、英文按词），"
              "越接近 0 越接近最小编辑。")
    md.append("")
    md.extend(table)
    md.extend(detail)

    out_md = "\n".join(md) + "\n"
    if a.out:
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        open(a.out, "w", encoding="utf-8").write(out_md)
    if a.json_out:
        os.makedirs(os.path.dirname(os.path.abspath(a.json_out)), exist_ok=True)
        with open(a.json_out, "w", encoding="utf-8") as fh:
            json.dump(summary, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
    if not a.out and not a.json_out:
        sys.stdout.write(out_md)

    print(head[0])
    if len(head) > 1:
        print(head[1])
    return 0


if __name__ == "__main__":
    sys.exit(main())
