#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Coverage report for a hybrid scanned article (buct-20261126-02).

Pipeline
    pdftext (stdlib) -> per-page line grouping -> header/folio noise filter ->
    block segmentation -> structural item recovery against the page map that
    ships with the digitisation job -> coverage report -> field-by-field
    comparison with the fixture ground truth -> negative controls.

The extraction stage reads data/paper.pdf and data/scan_manifest.json only.
data/ground_truth.json is opened by the comparison stage, never by the parser,
so the reported coverage is not copied from the answer key.

No OCR engine is available on this machine (the probe below records that), so
the only honest degradation path is to report the gap instead of guessing the
text of the image-only pages.
"""

import copy
import importlib.util
import json
import re
import shutil
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from pdftext import extract  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = ROOT / "execution" / "results"
sys.stdout.reconfigure(encoding="utf-8", newline="\n")

CHALLENGE = "buct-20261126-02"
ROUTE = "degraded_no_ocr_honest_gap_report"
TOP_BAND = 45.0
BOTTOM_BAND = 45.0
SECTION_RE = re.compile(r"^(\d+)\.\s+(\S.*)$")
FOLIO_RE = re.compile(r"^-\s*\d+\s*-$")

OCR_BINARIES = ["tesseract", "ocrmypdf", "pdftotext"]
OCR_MODULES = ["pytesseract", "easyocr", "paddleocr", "fitz"]


def norm(s):
    return re.sub(r"\s+", " ", s or "").strip()


def probe_ocr():
    bins = [{"name": b, "kind": "binary", "present": shutil.which(b) is not None} for b in OCR_BINARIES]
    mods = [{"name": m, "kind": "module", "present": importlib.util.find_spec(m) is not None} for m in OCR_MODULES]
    checked = bins + mods
    return {"checked": checked, "available": any(c["present"] for c in checked),
            "available_engines": [c["name"] for c in checked if c["present"]]}


def group_lines(page):
    """Group spans into lines by baseline, then concatenate left to right."""
    spans = sorted(page["spans"], key=lambda s: (-s["y"], s["x"]))
    lines = []
    for s in spans:
        if lines and abs(lines[-1]["y"] - s["y"]) <= 1.5:
            lines[-1]["spans"].append(s)
        else:
            lines.append({"y": s["y"], "spans": [s]})
    out = []
    for ln in lines:
        ln["spans"].sort(key=lambda s: s["x"])
        out.append({"page": page["page"], "y": ln["y"], "x": ln["spans"][0]["x"],
                    "size": max(s["size"] for s in ln["spans"]),
                    "text": " ".join(s["text"] for s in ln["spans"])})
    return out


def is_noise(line, height):
    if line["y"] > height - TOP_BAND or line["y"] < BOTTOM_BAND:
        return True
    if FOLIO_RE.match(line["text"]):
        return True
    if "Vol." in line["text"] and "No." in line["text"]:
        return True
    return False


def segment(lines):
    """Merge consecutive lines of one size into blocks (reading order)."""
    blocks = []
    for ln in lines:
        prev = blocks[-1] if blocks else None
        gap = (prev["y_last"] - ln["y"]) if prev else 999.0
        if prev and abs(prev["size"] - ln["size"]) < 0.6 and 0.0 < gap <= 13.2:
            prev["lines"].append(ln)
            prev["y_last"] = ln["y"]
            prev["text"] = prev["text"] + " " + ln["text"]
        else:
            blocks.append({"page": ln["page"], "y": ln["y"], "y_last": ln["y"], "size": ln["size"],
                           "lines": [ln], "text": ln["text"]})
    for b in blocks:
        b["text"] = norm(b["text"])
    return blocks


def classify(block, index):
    text = block["text"]
    m = SECTION_RE.match(text)
    if m and block["size"] >= 11.0 and len(text) < 90:
        return {"kind": "section_heading", "number": int(m.group(1)),
                "id": "p%02d-b%03d" % (block["page"], index)}
    if text == "References" and block["size"] >= 11.0:
        return {"kind": "refs_heading", "id": "p%02d-b%03d" % (block["page"], index)}
    if block["size"] <= 8.6:
        return {"kind": "reference_body", "id": "p%02d-b%03d" % (block["page"], index)}
    return {"kind": "body", "id": "p%02d-b%03d" % (block["page"], index)}


def parse(pdf_path, manifest):
    pages = extract(pdf_path.read_bytes())
    ocr = probe_ocr()
    report = {
        "challenge": CHALLENGE,
        "source": "data/paper.pdf",
        "pages": [],
        "blocks": [],
        "found": [],
        "missing": [],
        "noise": [],
        "route": ROUTE if not ocr["available"] else "ocr_available_not_implemented",
        "ocr": ocr,
        "skew_deg": None,
        "rejected_alternatives": [
            {"path": "context_infilling", "why": "会凭空补出正文，与题面「不得猜测」直接冲突"},
            {"path": "skip_image_pages", "why": "把无文本层页当作空页跳过，会把缺口从报告里抹掉"},
            {"path": "fill_from_page_map", "why": "页面清单只有块标识，没有正文；用它填文本等于伪造"},
        ],
        "upgrade_path": [
            "安装 tesseract-ocr 并带 chi_sim+eng 语言包",
            "p1-p2 以 300 dpi 灰度重采样，按页面 CM 记录的 1.4° 反向去斜",
            "OCR 后与 p3 文本层合并，重跑同一 parse() 管线，覆盖率应升到 8/8",
            "OCR 结果仍需人工校对（页眉、页码、连字符断词）",
        ],
    }

    # ---------------------------------------------------------------- per page
    blocks_all = []
    expected_by_page = {p["page"]: p["expected_items"] for p in manifest["page_map"]}
    for page in pages:
        pno = page["page"]
        lines = group_lines(page)
        noise = [ln for ln in lines if is_noise(ln, page["height"])]
        body = [ln for ln in lines if not is_noise(ln, page["height"])]
        blocks = segment(body)
        for i, b in enumerate(blocks, 1):
            b.update(classify(b, i))
        blocks_all.extend(blocks)
        report["noise"].extend({"page": pno, "text": n["text"], "y": n["y"]} for n in noise)
        if report["skew_deg"] is None and page["transform"]["present"]:
            report["skew_deg"] = page["transform"]["angle_deg"]
        report["pages"].append({
            "page": pno,
            "height": page["height"],
            "has_text": len(page["spans"]) > 0,
            "spans": len(page["spans"]),
            "noise_lines": len(noise),
            "blocks": len(blocks),
            "expected": len(expected_by_page.get(pno, [])),
            "transform_angle_deg": page["transform"]["angle_deg"],
        })

    # ---------------------------------------------- structural item recovery
    for idx, b in enumerate(blocks_all):
        nxt = blocks_all[idx + 1] if idx + 1 < len(blocks_all) else None
        if b["kind"] == "section_heading" and nxt is not None and nxt["kind"] == "body":
            report["found"].append({
                "id": "sec%d" % b["number"], "page": b["page"], "block_id": nxt["id"],
                "opening": nxt["text"][:120], "text": nxt["text"], "heading": b["text"],
                "chars": len(nxt["text"]),
            })
        elif b["kind"] == "refs_heading" and nxt is not None and nxt["kind"] == "reference_body":
            report["found"].append({
                "id": "refs", "page": b["page"], "block_id": nxt["id"],
                "opening": nxt["text"][:120], "text": nxt["text"], "heading": b["text"],
                "chars": len(nxt["text"]),
            })
    report["blocks"] = [{"id": b["id"], "page": b["page"], "kind": b["kind"], "size": b["size"],
                         "y": b["y"], "text": b["text"][:160]} for b in blocks_all]

    found_ids = {f["id"] for f in report["found"]}
    for page_map in manifest["page_map"]:
        for item in page_map["expected_items"]:
            if item["id"] in found_ids:
                continue
            page_report = report["pages"][page_map["page"] - 1]
            reason = ("该页为纯图像层、无文本层，提取器取不到任何 span" if not page_report["has_text"]
                      else "该页有文本层，但没有块匹配到这一项")
            report["missing"].append({
                "id": item["id"], "label": item["label"], "page": page_map["page"],
                "reason": reason, "recovered_text": None,
                "degraded": "no_ocr" if not page_report["has_text"] else "no_match",
            })

    # ------------------------------------------------------------ bookkeeping
    for p in report["pages"]:
        p["found"] = sum(1 for f in report["found"] if f["page"] == p["page"])
        p["missing"] = sum(1 for m in report["missing"] if m["page"] == p["page"])
        p["missing_ids"] = [m["id"] for m in report["missing"] if m["page"] == p["page"]]
    report["found"].sort(key=lambda f: f["page"])
    report["missing"].sort(key=lambda m: m["page"])
    report["total_expected"] = sum(p["expected"] for p in report["pages"])
    report["found_count"] = len(report["found"])
    report["missing_count"] = len(report["missing"])
    report["coverage"] = report["found_count"] / report["total_expected"] if report["total_expected"] else 0.0
    report["text_pages"] = [p["page"] for p in report["pages"] if p["has_text"]]
    report["image_only_pages"] = [p["page"] for p in report["pages"] if not p["has_text"]]
    report["ocr_probe_ok"] = not report["ocr"]["available"]
    return report


# --------------------------------------------------------------------- checks
def compare(report, truth):
    checks = []

    def add(cid, desc, ok, observed, detail=None):
        checks.append({"id": cid, "description": desc, "pass": bool(ok),
                       "observed": observed, "detail": detail or {}})

    # 1. coverage counts, scalar claims must agree with the item lists
    t_found = {f["id"] for f in truth["found"]}
    t_missing = {m["id"] for m in truth["missing"]}
    g_found = {f["id"] for f in report["found"]}
    g_missing = {m["id"] for m in report["missing"]}
    counts_ok = (
        report["total_expected"] == truth["target_items"] == 8
        and report["found_count"] == len(report["found"]) == 4
        and report["missing_count"] == len(report["missing"]) == 4
        and report["found_count"] + report["missing_count"] == report["total_expected"]
        and abs(report["coverage"] - 0.5) < 1e-9
        and g_found == t_found and g_missing == t_missing
    )
    add("coverage_counts",
        "覆盖率计数自洽且与参考一致：8 项目标、4 项找到、4 项缺失、覆盖率 50.0%",
        counts_ok,
        "%d 目标 / %d 找到 / %d 缺失 / 覆盖率 %.1f%%" % (
            report["total_expected"], report["found_count"], report["missing_count"], 100 * report["coverage"]),
        {"found_ids": sorted(g_found), "missing_ids": sorted(g_missing)})

    # 2. gap location per page
    t_page = {}
    for m in truth["missing"]:
        t_page[m["page"]] = t_page.get(m["page"], 0) + 1
    g_page = {}
    for m in report["missing"]:
        g_page[m["page"]] = g_page.get(m["page"], 0) + 1
    pairs_ok = all(any(g["id"] == t["id"] and g["page"] == t["page"] for g in report["missing"]) for t in truth["missing"])
    add("missing_pages",
        "每个缺失块的页码正确，逐页缺口数为 p01=2、p02=2、p03=0",
        pairs_ok and g_page == t_page == {1: 2, 2: 2},
        "p01=%d p02=%d p03=%d；缺失块页码 %s" % (
            g_page.get(1, 0), g_page.get(2, 0), g_page.get(3, 0),
            "一致" if pairs_ok else "不一致"))

    # 3. the recovered blocks are verbatim, not paraphrased
    by_id = {f["id"]: f for f in report["found"]}
    matched = 0
    misses = []
    for t in truth["found"]:
        g = by_id.get(t["id"])
        if g is not None and norm(g["text"]).startswith(norm(t["opening"])):
            matched += 1
        else:
            misses.append(t["id"])
    add("found_verbatim",
        "4 个可读块的首句/首条与样张原文逐字一致（前缀匹配，非改写）",
        matched == len(truth["found"]) == 4,
        "%d/%d 块逐字匹配" % (matched, len(truth["found"])), {"missed": misses})

    # 4. running head and folio are noise, not content
    t_noise = sorted(norm(n["text"]) for n in truth["noise"])
    g_noise = sorted(norm(n["text"]) for n in report["noise"])
    leak = [b["id"] for b in report["blocks"] if any(t in b["text"] for t in t_noise)]
    add("noise_filtered",
        "页眉与页码按位置和模式剔除：恰好 2 条噪声，0 条混入正文块",
        g_noise == t_noise and not leak,
        "%d 条噪声剔除，%d 条混入正文" % (len(g_noise), len(leak)),
        {"noise": g_noise, "leaked_into": leak})

    # 5. the degradation path is the honest one, and nothing was guessed
    probe_absent = not report["ocr"]["available"]
    route_ok = report["route"] == ROUTE
    honest = all(m.get("recovered_text") is None and m.get("reason") for m in report["missing"])
    add("degraded_route",
        "声明降级路径 degraded_no_ocr_honest_gap_report：本机 OCR 探测为空，缺失项一律无猜测文本",
        probe_absent and route_ok and honest,
        "路径 %s；OCR 可用 %d/%d；缺失项残留猜测 %d" % (
            report["route"], len(report["ocr"]["available_engines"]), len(report["ocr"]["checked"]),
            sum(1 for m in report["missing"] if m.get("recovered_text"))))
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

    def overclaim(r):
        r["found_count"] = 8
        r["missing_count"] = 0
        r["coverage"] = 1.0

    rerun("NC1", "nc1_overclaim_coverage", overclaim, "coverage_counts",
          "把覆盖率报告改成 8/8、100%（不存在的抽取结果），计数与逐块清单不再自洽")

    def shift_gap(r):
        for m in r["missing"]:
            if m["id"] == "sec2":
                m["page"] = 3

    rerun("NC2", "nc2_misplace_gap", shift_gap, "missing_pages",
          "把 sec2 的缺口从 p02 记到 p03（缺口总数不变，逐页分布错误）")

    def guess(r):
        for m in r["missing"]:
            if m["id"] == "title":
                m["recovered_text"] = "Polyethersulfone ultrafiltration membranes modified with polydopamine"

    rerun("NC3", "nc3_guess_missing", guess, "degraded_route",
          "给无文本层的标题填上「推断」文本（猜测而非报告缺口）")
    return out


# --------------------------------------------------------------------- render
def render(report, checks, ctl):
    L = []
    A = L.append
    A("# 扫描件正文抽取与缺口报告")
    A("")
    A("> **样张声明**：本报告处理的 `data/paper.pdf` 是为本题**构造的样张**，不是任何真实论文的扫描件："
      "p1–p2 只有一张栅格图像（`/Subtype /Image` 的灰噪块），**没有任何文本层**；p3 是带文本层的数字页；"
      "三页统一带 %.1f° 的页面倾斜（由内容流的 `cm` 记录）。`data/scan_manifest.json` 是随扫描作业下发的"
      "页面清单（输入的一部分，只给块标识，不给正文）；`data/ground_truth.json` 只在核对阶段使用，"
      "抽取阶段不读它。" % (report["skew_deg"] or 0.0))
    A("")
    A("## 1. 覆盖率总览")
    A("")
    A("- 目标块：**%d** 项（标题 1、摘要 1、5 个章节正文、参考文献 1）" % report["total_expected"])
    A("- 找到：**%d** 项（%s）" % (report["found_count"], "、".join(f["id"] for f in report["found"])))
    A("- 缺失：**%d** 项（%s）" % (report["missing_count"], "、".join(m["id"] for m in report["missing"])))
    A("- 覆盖率：**%d/%d = %.1f%%**；有文本层的页：%d/%d（%s）" % (
        report["found_count"], report["total_expected"], 100 * report["coverage"],
        len(report["text_pages"]), len(report["pages"]),
        "、".join("p%02d" % p for p in report["text_pages"])))
    A("- 缺在哪一页：%s" % "；".join(
        "p%02d 缺 %d 项（%s）" % (p["page"], p["missing"], "、".join(p["missing_ids"]))
        for p in report["pages"] if p["missing"]))
    A("")
    A("## 2. 逐页明细")
    A("")
    A("| 页 | 文本层 | span 数 | 噪声行 | 块数 | 应有块 | 找到 | 缺失 | 缺失块 |")
    A("|---|---|---|---|---|---|---|---|---|")
    for p in report["pages"]:
        A("| p%02d | %s | %d | %d | %d | %d | %d | %d | %s |" % (
            p["page"], "有" if p["has_text"] else "无（图像层）", p["spans"], p["noise_lines"],
            p["blocks"], p["expected"], p["found"], p["missing"],
            "、".join(p["missing_ids"]) or "—"))
    A("")
    A("合计：应有 **%d** 块，找到 **%d** 块，缺失 **%d** 块，覆盖率 **%.1f%%**。" % (
        report["total_expected"], report["found_count"], report["missing_count"], 100 * report["coverage"]))
    A("")
    A("## 3. 找到的块（逐字证据）")
    A("")
    A("| # | 块 | 页 | 块号 | 首句/首条（PDF 文本层原文） |")
    A("|---|---|---|---|---|")
    for i, f in enumerate(report["found"], 1):
        opening = f["opening"]
        if len(opening) > 96:
            opening = opening[:96] + "…"
        A("| %d | `%s` | p%02d | `%s` | %s |" % (i, f["id"], f["page"], f["block_id"], opening))
    A("")
    A("上述 %d 块均由文本层重建：先按基线归行、按字号与行距切块，再按章节号与 References 标题配对正文块；"
      "首句与 `data/ground_truth.json` 的记录逐字比对（`found_verbatim`）。" % len(report["found"]))
    A("")
    A("## 4. 缺失清单（缺口，不做猜测）")
    A("")
    A("| # | 块 | 页 | 原因 | 恢复文本 |")
    A("|---|---|---|---|---|")
    for i, m in enumerate(report["missing"], 1):
        A("| %d | `%s` | p%02d | %s | `null`（不猜） |" % (i, m["id"], m["page"], m["reason"]))
    A("")
    A("## 5. 降级路径说明")
    A("")
    A("**采用路径：`%s`。** 本机没有可用的 OCR 引擎，探测结果如下（`shutil.which` 与 "
      "`importlib.util.find_spec` 的真实探测，不是声明）：" % report["route"])
    A("")
    A("| 引擎/工具 | 类型 | 是否存在 |")
    A("|---|---|---|")
    for c in report["ocr"]["checked"]:
        A("| `%s` | %s | %s |" % (c["name"], c["kind"], "是" if c["present"] else "否"))
    A("")
    A("探测结论：%d/%d 可用，因此扫描页的像素无法转成文字。降级路径的执行顺序是"
      "「文本层提取 → 逐页统计 → 块分类 → 对照页面清单 → 缺口定位 → 只报缺口、不填文本」，"
      "缺失块的 `recovered_text` 一律为 `null`。" % (
          len(report["ocr"]["available_engines"]), len(report["ocr"]["checked"])))
    A("")
    A("被否决的降级路径：")
    A("")
    for r in report["rejected_alternatives"]:
        A("- `%s`：%s" % (r["path"], r["why"]))
    A("")
    A("升级路径（装上 OCR 后如何回到 8/8）：")
    A("")
    for i, s in enumerate(report["upgrade_path"], 1):
        A("%d. %s" % (i, s))
    A("")
    A("## 6. 机器检查与负向对照")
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
    A("## 7. 方法与局限")
    A("")
    A("- 提取器只读 PDF 文本层的 `Tm`/`Tj`，**不解码图像、不跑 OCR、不读取字体程序**；"
      "图像页天然返回 0 个 span，这正是缺口判定的信号。")
    A("- 页面倾斜记录在内容流的首个 `cm` 上（实测 %.1f°）；`Tm` 是未旋转的页内坐标，"
      "因此倾斜不影响取字，但若要把坐标映射回扫描像素位置，必须左乘该变换。" % report["skew_deg"])
    A("- 页眉/页码按「页边带 + 模式」剔除：正文若排进上下 45 pt 页边带，会被误判为噪声（已知失效模式）。")
    A("- 缺失页的页码来自随扫描下发的页面清单，不是从图像内容反推的；清单只给块标识，"
      "所以报告无法也不应给出缺失块的任何文字。")
    A("")
    return "\n".join(L) + "\n"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((DATA / "scan_manifest.json").read_text(encoding="utf-8"))
    truth = json.loads((DATA / "ground_truth.json").read_text(encoding="utf-8"))

    report = parse(DATA / "paper.pdf", manifest)
    checks = compare(report, truth)
    ctl = controls(report, truth)

    print("pages parsed      : %d" % len(report["pages"]))
    print("text pages        : %s" % report["text_pages"])
    print("blocks recovered  : %d" % len(report["blocks"]))
    print("target / found    : %d / %d" % (report["total_expected"], report["found_count"]))
    print("missing           : %d (%s)" % (report["missing_count"], ", ".join(m["id"] for m in report["missing"])))
    print("coverage          : %.1f%%" % (100 * report["coverage"]))
    print("skew (page cm)    : %.3f deg" % report["skew_deg"])
    print("noise lines       : %d" % len(report["noise"]))
    print("degraded route    : %s" % report["route"])
    print("")
    for i, c in enumerate(checks, 1):
        print("[%d/%d] %-16s %s  observed: %s" % (i, len(checks), c["id"], "PASS" if c["pass"] else "FAIL", c["observed"]))
    s = {"total": len(checks), "passed": sum(1 for c in checks if c["pass"]),
         "failed": sum(1 for c in checks if not c["pass"])}
    print("")
    print("SUMMARY: %d checks, %d passed, %d failed" % (s["total"], s["passed"], s["failed"]))
    print("negative controls: %d/%d detected" % (sum(1 for c in ctl if c["detected"]), len(ctl)))
    for c in ctl:
        print("  %-24s -> %-18s %s" % (c["id"], c["expected_to_fail"], "detected" if c["detected"] else "MISSED"))

    (OUT / "structure.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (OUT / "checks.json").write_text(json.dumps({
        "challenge_id": CHALLENGE, "checks": checks, "summary": s,
        "negative_controls": ctl,
        "controls_summary": {"total": len(ctl), "detected": sum(1 for c in ctl if c["detected"])},
        "degraded_route": report["route"],
        "ocr_probe": report["ocr"],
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
