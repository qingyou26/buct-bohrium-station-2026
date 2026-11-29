#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Equation and symbol-table audit for a theory paper (buct-20261126-03).

Pipeline
    pdftext (stdlib) -> line grouping -> display-equation recovery (right
    aligned "(n)" paired with the spans on the same baseline) -> unidentified
    glyph detection (spans set in a font without a ToUnicode CMap) -> symbol
    tokenisation -> meanings taken from the paper's own Symbols section ->
    symbol table with first-appearance equation -> statistics -> comparison with
    the fixture ground truth -> negative controls.

Nothing about a symbol's meaning is hard coded: the meanings come from the
"sym: meaning" lines printed in the PDF.  A glyph the extractor cannot resolve
is reported as unidentified, with its raw bytes, page and equation, and never
mapped to a guessed character.

The extraction stage reads data/paper.pdf only; data/ground_truth.json is opened
by the comparison stage.
"""

import copy
import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from pdftext import extract  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = ROOT / "execution" / "results"
sys.stdout.reconfigure(encoding="utf-8", newline="\n")

CHALLENGE = "buct-20261126-03"
EQNUM_RE = re.compile(r"^\((\d+)\)$")
SYMDEF_RE = re.compile(r"^([A-Za-z][A-Za-z0-9]*):\s+(\S.*)$")
TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9]*")
STOPWORDS = {"exp", "ln"}
CHAR_W = 0.505


def norm(s):
    return re.sub(r"\s+", " ", s or "").strip()


def group_lines(page):
    spans = sorted(page["spans"], key=lambda s: (-s["y"], s["x"]))
    lines = []
    for s in spans:
        if lines and abs(lines[-1]["y"] - s["y"]) <= 1.5:
            lines[-1]["spans"].append(s)
        else:
            lines.append({"y": s["y"], "spans": [s]})
    for ln in lines:
        ln["spans"].sort(key=lambda s: s["x"])
        ln["size"] = max(s["size"] for s in ln["spans"])
    return lines


def join_spans(spans, tags):
    """Rebuild visual text: a space is inserted only where the gap is wide."""
    out = ""
    prev_end = None
    for s in spans:
        size = s["size"]
        if prev_end is not None and (s["x"] - prev_end) > 0.25 * size:
            out += " "
        out += tags.get(id(s), s["text"])
        prev_end = s["x"] + len(s["text"]) * CHAR_W * size
    return out


def tokenize(text):
    cleaned = re.sub(r"\[U\d+\]", " ", text)
    return [t for t in TOKEN_RE.findall(cleaned) if t not in STOPWORDS]


def parse(pdf_path):
    pages = extract(pdf_path.read_bytes())
    equations, unidentified, definitions, raw_lines = [], [], {}, []
    tag_seq = 0

    for page in pages:
        pno = page["page"]
        for ln in group_lines(page):
            spans = ln["spans"]
            num_span = next((s for s in spans
                             if EQNUM_RE.match(s["text"]) and s["x"] > 0.6 * page["width"]), None)
            tags = {}
            for s in spans:
                if s["font"] != "F1":
                    tag_seq += 1
                    tag = "U%d" % tag_seq
                    tags[id(s)] = "[%s]" % tag
                    unidentified.append({
                        "tag": tag, "raw_hex": s["hex"], "page": pno,
                        "x": s["x"], "y": s["y"], "size": s["size"], "font": s["font"],
                        "decoded_guess": s["text"],
                        "status": "unidentified", "meaning": "unidentified",
                    })
            if num_span is not None:
                body = [s for s in spans if s is not num_span]
                equations.append({
                    "number": int(EQNUM_RE.match(num_span["text"]).group(1)),
                    "page": pno, "y": round(ln["y"], 2), "x": round(body[0]["x"], 2) if body else None,
                    "text": norm(join_spans(body, tags)),
                    "unidentified": sorted(tags.values()),
                })
            else:
                text = norm(join_spans(spans, tags))
                m = SYMDEF_RE.match(text)
                if m and len(spans) == 1 and m.group(1) not in definitions:
                    definitions[m.group(1)] = m.group(2).strip()
                raw_lines.append({"page": pno, "y": round(ln["y"], 2), "size": ln["size"], "text": text})

    equations.sort(key=lambda e: e["number"])
    eq_by_page = {}
    for e in equations:
        eq_by_page[e["page"]] = eq_by_page.get(e["page"], 0) + 1
    for u in unidentified:
        hit = [e for e in equations if e["page"] == u["page"] and abs(e["y"] - u["y"]) <= 2.0]
        u["first_eq"] = hit[0]["number"] if hit else None

    # --------------------------------------------------------------- symbols
    first_eq, first_page = {}, {}
    page_of = {e["number"]: e["page"] for e in equations}
    for e in equations:
        for tok in tokenize(e["text"]):
            if tok not in first_eq:
                first_eq[tok] = e["number"]
                first_page[tok] = page_of[e["number"]]
    symbols = []
    for sym in sorted(first_eq, key=lambda s: (first_eq[s], s)):
        meaning = definitions.get(sym)
        symbols.append({
            "symbol": sym,
            "meaning": meaning if meaning else "unidentified",
            "status": "identified" if meaning else "missing_definition",
            "first_eq": first_eq[sym],
            "first_page": first_page[sym],
        })

    identified = [s for s in symbols if s["status"] == "identified"]
    report = {
        "challenge": CHALLENGE,
        "source": "data/paper.pdf",
        "pages": len(pages),
        "equations": equations,
        "equation_pages": {str(e["number"]): e["page"] for e in equations},
        "page_distribution": {str(p): eq_by_page[p] for p in sorted(eq_by_page)},
        "symbols": symbols,
        "definitions_found": definitions,
        "unidentified": unidentified,
        "stats": {
            "equations": len(equations),
            "symbols_total": len(symbols) + len(unidentified),
            "identified": len(identified),
            "unidentified": len(unidentified),
            "identified_ratio": (len(identified) / (len(symbols) + len(unidentified))
                                 if symbols or unidentified else 0.0),
            "numbers_contiguous": [e["number"] for e in equations] == list(range(1, len(equations) + 1)),
        },
    }
    report["stats"]["missing_definitions"] = [s["symbol"] for s in symbols if s["status"] != "identified"]
    return report


# --------------------------------------------------------------------- checks
def compare(report, truth):
    checks = []

    def add(cid, desc, ok, observed, detail=None):
        checks.append({"id": cid, "description": desc, "pass": bool(ok),
                       "observed": observed, "detail": detail or {}})

    # 1. every equation recovered, with the right text
    t_eq = {e["number"]: norm(e["text"]) for e in truth["equations"]}
    g_eq = {e["number"]: norm(e["text"]) for e in report["equations"]}
    text_bad = [n for n in sorted(t_eq) if g_eq.get(n) != t_eq[n]]
    numbers_ok = sorted(g_eq) == sorted(t_eq) == list(range(1, 13))
    add("equations_complete",
        "12 个行间公式全部抽出，编号 1–12 连续无重，公式文本与样张逐字一致",
        numbers_ok and not text_bad,
        "%d/12 编号匹配，%d/12 文本逐字一致" % (len(g_eq), 12 - len(text_bad)),
        {"text_mismatch": text_bad})

    # 2. page of every equation
    t_pages = {str(k): v for k, v in truth["equation_pages"].items()}
    g_pages = report["equation_pages"]
    page_bad = [n for n in t_pages if g_pages.get(n) != t_pages[n]]
    add("equation_pages",
        "每个公式的所在页正确，逐页分布为 p1=3、p2=4、p3=3、p4=2",
        not page_bad and g_pages == t_pages and report["page_distribution"] == {"1": 3, "2": 4, "3": 3, "4": 2},
        "12/12 页正确；分布 %s" % " ".join("p%s=%d" % (p, c)
                                          for p, c in sorted(report["page_distribution"].items())),
        {"page_mismatch": page_bad})

    # 3. symbol table: symbols, meanings and first appearance
    t_sym = {s["symbol"]: (norm(s["meaning"]), s["first_eq"]) for s in truth["symbols"]}
    g_sym = {s["symbol"]: (norm(s["meaning"]), s["first_eq"]) for s in report["symbols"]
             if s["status"] == "identified"}
    missing = sorted(set(t_sym) - set(g_sym))
    wrong = sorted(s for s in t_sym if s in g_sym and g_sym[s] != t_sym[s])
    add("symbols_complete",
        "已识别符号集合、含义与首次出现公式编号与参考一致（含义取自样张符号说明，不硬编码）",
        set(g_sym) == set(t_sym) and not wrong and len(t_sym) == 30,
        "%d/%d 符号在表中，%d 个含义或首次出现编号不符" % (len(g_sym), len(t_sym), len(wrong)),
        {"missing": missing, "wrong": wrong})

    # 4. unidentified glyphs: reported, not guessed
    t_uid = {u["tag"]: (u["raw_hex"], int(u["page"]), int(u["first_eq"])) for u in truth["unidentified"]}
    g_uid = {u["tag"]: (u["raw_hex"], int(u["page"]), u["first_eq"] if u["first_eq"] is not None else -1)
             for u in report["unidentified"]}
    honest = all(u["status"] == "unidentified" and u["meaning"] == "unidentified"
                 for u in report["unidentified"])
    add("unidentified_marked",
        "无法识别的 2 个符号按 raw byte + 页码 + 所在公式标注 unidentified，未猜成任何字形",
        g_uid == t_uid and honest and len(g_uid) == 2,
        "%d 个 unidentified；字节/页码/公式 %s；已猜字形 %d 个" % (
            len(g_uid), "一致" if g_uid == t_uid else "不一致",
            sum(1 for u in report["unidentified"] if u["meaning"] != "unidentified")))

    # 5. statistics block agrees with the tables
    s = report["stats"]
    derived = {
        "equations": len(report["equations"]),
        "symbols_total": len(report["symbols"]) + len(report["unidentified"]),
        "identified": sum(1 for x in report["symbols"] if x["status"] == "identified"),
        "unidentified": len(report["unidentified"]),
    }
    stats_ok = (all(s[k] == v for k, v in derived.items())
                and s["numbers_contiguous"]
                and not s["missing_definitions"]
                and derived["equations"] == 12
                and derived["unidentified"] == 2
                and derived["identified"] + derived["unidentified"] == derived["symbols_total"])
    add("stats_consistent",
        "统计块与公式/符号表逐项自洽：12 个公式、32 个符号、30 已识别、2 unidentified，无缺定义",
        stats_ok,
        "公式 %d、符号 %d、已识别 %d、unidentified %d、缺定义 %d、编号连续 %s" % (
            derived["equations"], derived["symbols_total"], derived["identified"],
            derived["unidentified"], len(s["missing_definitions"]), s["numbers_contiguous"]))
    return checks


def controls(report, truth):
    out = []

    def rerun(label, fid, mut, target, mutation):
        r = copy.deepcopy(report)
        mut(r)
        res = compare(r, truth)
        hit = next(c for c in res if c["id"] == target)
        also = [c["id"] for c in res if not c["pass"] and c["id"] != target]
        out.append({"id": label, "expected_to_fail": target, "detected": hit["pass"] is False,
                    "observed": hit["observed"], "mutation": mutation, "also_failed": also,
                    "predicted_fail_id": fid})

    def flip_sign(r):
        for e in r["equations"]:
            if e["number"] == 2:
                e["text"] = e["text"].replace(" + ", " - ")

    rerun("NC1", "nc1_corrupt_formula", flip_sign, "equations_complete",
          "把公式 (2) 里的加号改成减号（公式文本与样张不符）")

    def guess_glyph(r):
        r["unidentified"][0]["meaning"] = "porosity (phi)"
        r["unidentified"][0]["decoded_guess"] = "phi"

    rerun("NC2", "nc2_guess_glyph", guess_glyph, "unidentified_marked",
          "把未识别符号「猜」成 phi（题面要求标注 unidentified）")

    def shift_first(r):
        for s in r["symbols"]:
            if s["symbol"] == "mu":
                s["first_eq"] = 6

    rerun("NC3", "nc3_wrong_first_appearance", shift_first, "symbols_complete",
          "把 mu 的首次出现公式从 (4) 改成 (6)（首次出现位置错误）")
    return out


# --------------------------------------------------------------------- render
def render(report, checks, ctl):
    L = []
    A = L.append
    st = report["stats"]
    A("# 公式与符号表复核")
    A("")
    A("> **样张声明**：本报告处理的 `data/paper.pdf` 是为本题**构造的样张**，不是任何真实论文："
      "4 页、12 个行间公式（编号 (1)–(12)）、文末 Symbol 说明表；公式采用样张自己声明的 ASCII 记法"
      "（`sigma`、`dP`、`dPi`、`mu`、`delta`、`rho`），其中 2 个符号用**没有 ToUnicode CMap 的 Symbol "
      "子集字体**排印（原始字节 0x%s、0x%s），提取器只能拿到字节，因此按题面要求标注 `unidentified`，"
      "不猜字形。`data/ground_truth.json` 只在核对阶段使用。" % (
          report["unidentified"][0]["raw_hex"], report["unidentified"][1]["raw_hex"]))
    A("")
    A("## 1. 公式清单")
    A("")
    A("| 编号 | 公式（PDF 文本层） | 页 | 文本层坐标 (x, y) |")
    A("|---|---|---|---|")
    for e in report["equations"]:
        A("| (%d) | `%s` | p%02d | (%.0f, %.0f) |" % (e["number"], e["text"], e["page"], e["x"] or 0, e["y"]))
    A("")
    A("共 **%d** 个行间公式，编号 1–%d 连续、无重复；每行的编号取自右对齐的 `(n)` span，"
      "与同一基线上的公式 span 配对，页码来自 span 所在页。" % (st["equations"], st["equations"]))
    A("")
    A("## 2. 符号表")
    A("")
    A("含义列取自样张文末 `Symbols` 段的 `符号: 含义` 原文，不是外部知识；"
      "首次出现位置按公式编号 1→12 扫描公式文本得到。")
    A("")
    A("| # | 符号 | 含义 | 首次出现公式 | 首次出现页 |")
    A("|---|---|---|---|---|")
    for i, s in enumerate(report["symbols"], 1):
        A("| %d | `%s` | %s | (%d) | p%02d |" % (i, s["symbol"], s["meaning"], s["first_eq"], s["first_page"]))
    A("")
    A("## 3. 无法识别的符号（不猜）")
    A("")
    A("| # | 标记 | 原始字节 | 字体 | 页 | 所在公式 | 文本层解码（仅供参考） | 处理 |")
    A("|---|---|---|---|---|---|---|---|")
    for i, u in enumerate(report["unidentified"], 1):
        A("| %d | `%s` | `0x%s` | `%s` | p%02d | (%s) | `%s` | **unidentified** |" % (
            i, u["tag"], u["raw_hex"].upper(), u["font"], u["page"],
            u["first_eq"] if u["first_eq"] is not None else "—",
            u["decoded_guess"].encode("unicode_escape").decode("ascii")))
    A("")
    A("这两个符号的字体资源没有 ToUnicode CMap，字节到字形的映射不可知；按 WinAnsi 硬解会得到上面"
      "「解码」列的字符，那是编码误差而不是符号本身，因此不写进符号表，也不参与统计的「已识别」。")
    A("")
    A("## 4. 统计")
    A("")
    A("| 指标 | 数值 |")
    A("|---|---|")
    A("| 行间公式 | %d |" % st["equations"])
    A("| 符号总数 | %d（已识别 %d + unidentified %d） |" % (st["symbols_total"], st["identified"], st["unidentified"]))
    A("| 已识别符号 | %d |" % st["identified"])
    A("| unidentified | %d |" % st["unidentified"])
    A("| 识别率 | %d/%d = %.1f%% |" % (st["identified"], st["symbols_total"], 100 * st["identified_ratio"]))
    A("| 缺定义的符号 | %d |" % len(st["missing_definitions"]))
    A("| 编号连续 | %s |" % ("是" if st["numbers_contiguous"] else "否"))
    A("")
    A("## 5. 机器检查与负向对照")
    A("")
    A("| # | 检查项 | 结果 | 观测 |")
    A("|---|---|---|---|")
    for i, c in enumerate(checks, 1):
        A("| %d | `%s` | %s | %s |" % (i, c["id"], "PASS" if c["pass"] else "FAIL", c["observed"]))
    A("")
    A("负向对照 **%d/%d** 被对应检查捕获（每组打掉不同的检查项）：" % (
        sum(1 for c in ctl if c["detected"]), len(ctl)))
    A("")
    A("| 对照 | 人为破坏 | 应打掉的检查 | 结果 |")
    A("|---|---|---|---|")
    for c in ctl:
        A("| %s | %s | `%s` | %s |" % (
            c["id"], c["mutation"], c["expected_to_fail"], "已捕获" if c["detected"] else "漏检"))
    A("")
    A("## 6. 方法与局限")
    A("")
    A("- 公式定位只用文本层：右对齐 `(n)` 与同一基线的 span 配对；本样张一张页内公式不跨页，跨页公式未覆盖。")
    A("- 符号含义来自样张自带的 `Symbols` 段；若论文没有符号说明，只能给 `unidentified`，不能替作者补定义。")
    A("- 无法识别的判据是「字体资源不是正文所用字体」且「无 ToUnicode CMap」，报告只给原始字节与坐标。")
    A("- 公式以样张声明的 ASCII 记法记录；真实论文若用 Type1 数学字体或 MathML，需要解析字体编码或 OMML，本轮未实现。")
    A("- 符号按「首次出现公式」排序；同一公式内多个符号的先后不再区分。")
    A("")
    return "\n".join(L) + "\n"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    truth = json.loads((DATA / "ground_truth.json").read_text(encoding="utf-8"))
    report = parse(DATA / "paper.pdf")
    checks = compare(report, truth)
    ctl = controls(report, truth)
    st = report["stats"]

    print("pages parsed      : %d" % report["pages"])
    print("equations         : %d %s" % (st["equations"], [e["number"] for e in report["equations"]]))
    print("pages per eq      : %s" % report["page_distribution"])
    print("symbols           : %d total, %d identified, %d unidentified" % (
        st["symbols_total"], st["identified"], st["unidentified"]))
    print("unidentified      : %s" % ["%s@eq%s/p%s/0x%s" % (u["tag"], u["first_eq"], u["page"], u["raw_hex"])
                                      for u in report["unidentified"]])
    print("missing defs      : %s" % st["missing_definitions"])
    print("")
    for i, c in enumerate(checks, 1):
        print("[%d/%d] %-20s %s  observed: %s" % (i, len(checks), c["id"], "PASS" if c["pass"] else "FAIL", c["observed"]))
    s = {"total": len(checks), "passed": sum(1 for c in checks if c["pass"]),
         "failed": sum(1 for c in checks if not c["pass"])}
    print("")
    print("SUMMARY: %d checks, %d passed, %d failed" % (s["total"], s["passed"], s["failed"]))
    print("negative controls: %d/%d detected" % (sum(1 for c in ctl if c["detected"]), len(ctl)))
    for c in ctl:
        print("  %-24s -> %-20s %s" % (c["id"], c["expected_to_fail"], "detected" if c["detected"] else "MISSED"))

    (OUT / "structure.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (OUT / "checks.json").write_text(json.dumps({
        "challenge_id": CHALLENGE, "checks": checks, "summary": s,
        "negative_controls": ctl,
        "controls_summary": {"total": len(ctl), "detected": sum(1 for c in ctl if c["detected"])},
        "verdict": "pass" if s["failed"] == 0 and all(c["detected"] for c in ctl) else "fail",
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (OUT / "answer.md").write_text(render(report, checks, ctl), encoding="utf-8")
    print("wrote execution/results/{structure.json,checks.json,answer.md}")

    if s["failed"] or not all(c["detected"] for c in ctl):
        print("VERDICT: FAIL")
        return 1
    print("VERDICT: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
