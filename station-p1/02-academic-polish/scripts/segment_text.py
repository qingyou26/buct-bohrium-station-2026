#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""segment_text.py -- 把一份稿件切成稳定的句子级工作单元（纯标准库，无第三方依赖）。

为什么需要它：逐句润色的第一步不是改写，而是**先固定句子的边界与编号**。
只要编号稳定，"第 3 段第 2 句改了什么"才可被第三方复核；句子边界随改写漂移，
改动就再也对不上原文。

用法
----
    python3 scripts/segment_text.py --input /input/draft.md \
        --out /app/work/segments.json [--section "3.2"] [--max-chars 800] [--json]

输入：UTF-8（自动回退 utf-8-sig / gb18030 / utf-16 并按实际编码记录）的
      纯文本、Markdown 或 LaTeX 片段。
输出：{"doc_id", "encoding", "sha256", "sections", "segments", "stats"}，
      每个 segment 带 segment_id、locator、source、start/end（原文偏移）与 flags。

不做的事：不解析 PDF、不做 OCR、不改写任何文字。切分只依据标点与结构标记。

退出码：0 正常；1 存在空段落/定位失败等可疑情况；2 输入不可读。
"""

import argparse
import hashlib
import json
import os
import re
import sys

# --- 编码回退链：先按 UTF-8 严格解码，失败才尝试，且把实际编码写进输出 -------------
ENCODINGS = ["utf-8-sig", "gb18030", "utf-16"]

# --- 不参与断句的拉丁缩写（后接句点） ---------------------------------------------
ABBREV = {
    "e.g", "i.e", "et al", "fig", "figs", "eq", "eqs", "ref", "refs", "vs",
    "approx", "dr", "prof", "no", "tab", "sec", "suppl", "cf", "resp", "min",
    "max", "al", "etc", "inc", "ltd", "co", "st", "ca", "vol", "pp", "ed",
}

# --- 结构标记 ---------------------------------------------------------------------
MD_HEAD = re.compile(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
TEX_HEAD = re.compile(r"^\s*\\(?:sub)*section\{([^}]*)\}\s*$")
NUM_HEAD = re.compile(r"^\s*((?:\d+(?:\.\d+)*)|(?:[一二三四五六七八九十]+))\s*[、.]?\s+(\S.{0,80})$")
FENCE = re.compile(r"^\s*(```|~~~)")
DISP_MATH = re.compile(r"^\s*(\$\$|\\\[)")
OPAQUE_INLINE = [
    re.compile(r"\$\$.*?\$\$", re.S),          # display math
    re.compile(r"\\\[.*?\\\]", re.S),          # \[ ... \]
    re.compile(r"\\begin\{(?:equation|align|table|figure)\*?\}.*?\\end\{(?:equation|align|table|figure)\*?\}", re.S),
]

CJK_END = "。！？"
LAT_END = ".!?"


def read_text(path):
    raw = open(path, "rb").read()
    for enc in ENCODINGS:
        try:
            return raw.decode(enc), enc
        except (UnicodeDecodeError, LookupError):
            continue
    return None, None


def normalize(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\u00a0", " ").replace("\u3000", " ")
    text = text.replace("\u200b", "").replace("\ufeff", "")
    return text


def mask_opaque(text):
    """把公式块替换成等长占位串，避免在公式内部断句；返回 (masked, blocks)。"""
    blocks = []

    def repl(m):
        blocks.append(m.group(0))
        return "\u0001" * len(m.group(0))

    for pat in OPAQUE_INLINE:
        text = pat.sub(repl, text)
    return text, blocks


def is_abbrev_before(sent, cut):
    """cut 处的句点是否属于缩写/小数/首字母缩写因而不断句。"""
    if cut <= 1:
        return False
    prev = sent[cut - 1]
    if prev != ".":
        return False
    # 小数：数字.数字
    if cut >= 2 and sent[cut - 2].isdigit() and cut < len(sent) and sent[cut].isdigit():
        return True
    # 取句点前的词
    m = re.search(r"([A-Za-z][A-Za-z.]*)$", sent[:cut])
    if not m:
        return False
    word = m.group(1).lower().rstrip(".")
    if word in ABBREV:
        return True
    # 单字母大写首字母（J. K. Rowling / R. Smith）
    if len(word) == 1 and sent[cut - 2:cut - 1].isupper():
        return True
    return False


def split_sentences(para):
    """按 [.!?。！？] + 空白/结尾切句；保留标点。返回句子列表（已 strip）。"""
    out, buf = [], []
    i, n = 0, len(para)
    while i < n:
        ch = para[i]
        buf.append(ch)
        if ch in CJK_END:
            out.append("".join(buf))
            buf = []
        elif ch in LAT_END:
            nxt = para[i + 1] if i + 1 < n else ""
            if (nxt == "" or nxt in " \t\n") and not is_abbrev_before(para, i + 1):
                out.append("".join(buf))
                buf = []
        i += 1
    if buf:
        out.append("".join(buf))
    return [s.strip() for s in out if s.strip()]


def classify_blocks(text):
    """把文本切成 [(kind, payload)]：kind ∈ heading/para/fence/display/blank。"""
    lines = text.split("\n")
    blocks, buf, fence_open = [], [], False

    def flush():
        if buf:
            blocks.append(("para", "\n".join(buf).strip()))
            buf.clear()

    for line in lines:
        if FENCE.match(line):
            flush()
            blocks.append(("fence", line))
            fence_open = not fence_open
            continue
        if fence_open:
            blocks.append(("fence", line))
            continue
        m = MD_HEAD.match(line) or TEX_HEAD.match(line) or NUM_HEAD.match(line)
        if m:
            flush()
            title = m.group(m.lastindex).strip() if m.lastindex else line.strip()
            blocks.append(("heading", title))
            continue
        if DISP_MATH.match(line) or (line.strip().startswith("$$") and line.strip().endswith("$$") and len(line.strip()) > 4):
            flush()
            blocks.append(("display", line.strip()))
            continue
        if not line.strip():
            flush()
            blocks.append(("blank", ""))
            continue
        buf.append(line)
    flush()
    return blocks


def segment(text, doc_id="doc", max_chars=800):
    text = normalize(text)
    masked, _ = mask_opaque(text)
    blocks = classify_blocks(masked)

    sections, segments = [], []
    cur_section = ""
    para_no = 0
    cursor = 0
    split_mismatch = []

    for kind, payload in blocks:
        if kind == "heading":
            cur_section = re.sub(r"\s+", " ", payload)
            sections.append({"title": cur_section, "after_paragraphs": para_no})
            continue
        if kind in ("blank", "fence"):
            continue
        if kind == "display":
            continue  # 公式块不进句子表，由调用方另行登记
        # 段落
        para_no += 1
        para = re.sub(r"[ \t]+", " ", payload).strip()
        para = re.sub(r" *\n *", " ", para)
        sentences = split_sentences(para)
        if not sentences:
            continue
        joined = " ".join(sentences)
        # 断句只允许改变空白，不允许丢字；中文本来不加空格，故按去空白后比较
        if re.sub(r"\s+", "", joined) != re.sub(r"\s+", "", para):
            split_mismatch.append(para_no)
        for si, sent in enumerate(sentences, 1):
            sid = "p%03d-s%02d" % (para_no, si)
            start = text.find(sent, cursor)
            if start < 0:
                start = text.find(sent)
            end = start + len(sent) if start >= 0 else -1
            if start >= 0:
                cursor = end
            flags = []
            if start < 0:
                flags.append("offset_not_found")
            if len(sent) > max_chars:
                flags.append("long_sentence")
            segments.append({
                "segment_id": sid,
                "locator": {"section": cur_section, "paragraph": para_no, "sentence": si},
                "source": sent,
                "start": start,
                "end": end,
                "flags": flags,
            })

    stats = {
        "paragraphs": para_no,
        "segments": len(segments),
        "chars": len(text),
        "avg_chars": round(sum(len(s["source"]) for s in segments) / len(segments), 1) if segments else 0.0,
        "long_sentences": sum(1 for s in segments if "long_sentence" in s["flags"]),
        "missing_offsets": sum(1 for s in segments if s["start"] < 0),
        "split_mismatch_paragraphs": split_mismatch,
    }
    return sections, segments, stats


def main():
    ap = argparse.ArgumentParser(description="把稿件切成稳定的句子级工作单元")
    ap.add_argument("--input", required=True, help="稿件路径（txt/md/tex）")
    ap.add_argument("--out", help="输出 segments.json 路径；不给则只打印摘要")
    ap.add_argument("--doc-id", default=None)
    ap.add_argument("--max-chars", type=int, default=800, help="超过此长度的句子标 long_sentence")
    ap.add_argument("--json", action="store_true", help="把完整 JSON 打到 stdout")
    a = ap.parse_args()

    if not os.path.isfile(a.input):
        sys.stderr.write("ERROR: 输入文件不存在: %s\n" % a.input)
        return 2
    text, enc = read_text(a.input)
    if text is None:
        sys.stderr.write("ERROR: 无法解码 %s（已尝试 %s）。请先确认编码，本脚本不猜测内容。\n"
                         % (a.input, ", ".join(ENCODINGS)))
        return 2

    doc_id = a.doc_id or os.path.splitext(os.path.basename(a.input))[0]
    sections, segments, stats = segment(text, doc_id=doc_id, max_chars=a.max_chars)
    result = {
        "doc_id": doc_id,
        "input": os.path.basename(a.input),
        "encoding": enc,
        "sha256": hashlib.sha256(normalize(text).encode("utf-8")).hexdigest(),
        "sections": sections,
        "segments": segments,
        "stats": stats,
    }

    if a.out:
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        with open(a.out, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2)
            fh.write("\n")

    if a.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("编码 %s | 段落 %d | 句子 %d | 平均句长 %.1f 字符"
              % (enc, stats["paragraphs"], stats["segments"], stats["avg_chars"]))
        for s in segments[:5]:
            print("  %-10s %s" % (s["segment_id"], s["source"][:60]))
        if stats["segments"] > 5:
            print("  ... 其余 %d 句" % (stats["segments"] - 5))
        if stats["split_mismatch_paragraphs"]:
            print("WARN: 段落 %s 断句后无法还原原文，请人工核对"
                  % stats["split_mismatch_paragraphs"])
        if stats["missing_offsets"]:
            print("WARN: %d 句未定位到原文偏移" % stats["missing_offsets"])

    bad = stats["split_mismatch_paragraphs"] or stats["missing_offsets"]
    if not segments:
        sys.stderr.write("ERROR: 未切出任何句子（空文本或全是公式块）\n")
        return 1
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
