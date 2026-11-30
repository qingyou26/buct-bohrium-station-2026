#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_evidence_index.py — 把「材料里到底出现了哪些数字/图表/统计量」做成可检索索引。

用途（结果与讨论写作的第 0 步）：
    在动笔写任何结论之前，先建立材料事实索引。之后正文里出现的每个数字都要能在
    这个索引（或已登记的 result_inventory）里找到出处；找不到就是"补出来的数值"
    的风险，必须显式标注或删掉。

用法：
    python3 scripts/build_evidence_index.py --materials /input/materials \
        --out /app/work/evidence_index.json [--max-bytes 2000000] [--keep-years]

输出（确定性，不含时间戳，便于 diff 和回归测试）：
    {
      "tool": "build_evidence_index.py", "version": "1.0",
      "root": "...", "materials": [{"path","ext","bytes","lines","encoding","sha256_12","note"}],
      "number_set": ["12.4", ...],                 # 归一化后的数字集合（canon）
      "numbers": [{"raw","canon","path","line","snippet"[,"row","column"]}],
      "figures_tables": [{"label","kind","path","line","caption"}],
      "stats_hits": [{"kind","path","line","snippet"}],
      "warnings": [{"path","code","detail"}]
    }

只读文本类材料（.txt/.md/.csv/.tsv/.json/.log/.yaml/.yml/.ini/.cfg/.toml/.tex/.py/.r）；
PDF/DOCX 请先用平台工具转成文本再放进 --materials，二进制文件会被跳过并记警告。
纯标准库，Python 3.9+。
"""

import argparse
import csv
import decimal
import hashlib
import io
import json
import re
import sys
from pathlib import Path

VERSION = "1.0"
TEXT_EXTS = {
    ".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".log",
    ".yaml", ".yml", ".ini", ".cfg", ".toml", ".tex", ".py", ".r",
}
MAX_NUMBERS = 20000

# 数字：前面不能紧贴 ASCII 字母/数字/下划线/点，避免把标识符拆碎。
NUM = re.compile(r"(?<![A-Za-z0-9_.])([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)")
YEAR = re.compile(r"^(?:19|20)\d{2}$")
UNIT = re.compile(
    r"\s*(%|ms|us|µs|μs|min|h|d|s|mg|kg|g|µg|μg|ug|mL|µL|μL|uL|L|"
    r"mM|µM|μM|uM|nM|pM|M|K|°C|℃|Pa|kPa|MPa|bar|mV|V|mA|A|kW|W|"
    r"Hz|kHz|MHz|GHz|nm|µm|μm|um|mm|cm|m)(?![A-Za-z0-9])"
)
CAPTION = re.compile(
    r"^\s*(?:#+\s*)?(表|图|Table|Figure|Fig\.?)\s*([A-Z]?\d+(?:[.\-]\d+)?)"
    r"\s*(?:[|:：.、\-]\s*)?(.*)$",
    re.IGNORECASE,
)
STATS = [
    ("p_value", re.compile(r"(?<![A-Za-z])[pP]\s*[<>=≤≥]\s*0?\.\d+")),
    ("ci", re.compile(r"\b9[05]\s*%\s*(?:CI|置信区间|confidence)|置信区间")),
    ("test_name", re.compile(
        r"t-test|t\s*检验|ANOVA|方差分析|Mann[-\s]?Whitney|Wilcoxon|Kruskal|"
        r"chi[-\s]?square|χ2|卡方|Fisher|bootstrap|置换检验|permutation test",
        re.IGNORECASE)),
    ("effect_size", re.compile(r"Cohen|Hedges|效应量|effect size", re.IGNORECASE)),
    ("dispersion", re.compile(r"\b(?:SD|SE|SEM|IQR)\b|标准差|标准误|四分位距")),
    ("n_replicates", re.compile(
        r"\bn\s*=\s*\d+|重复\s*\d+\s*次|\d+\s*(?:次独立)?重复|生物学重复|技术重复")),
]


def canon(raw: str):
    """把 '12.40' / '0.050' / '1e3' 归一成同一写法，避免格式差异造成假报错。"""
    try:
        d = decimal.Decimal(str(raw).replace(",", ""))
    except (decimal.InvalidOperation, ValueError):
        return None
    if not d.is_finite():
        return None
    d = d.normalize()
    s = format(d, "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s if s not in ("", "-0") else "0"


def read_text(path: Path):
    """返回 (text, encoding, note)。二进制文件返回 (None, None, note)。"""
    try:
        raw = path.read_bytes()
    except OSError as exc:
        return None, None, "read_error: %s" % exc
    if b"\x00" in raw[:4096]:
        return None, None, "binary_skipped"
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return raw.decode(enc), enc, ""
        except UnicodeDecodeError:
            continue
    return None, None, "decode_failed"


def snippet(line: str, start: int, end: int, width: int = 60) -> str:
    text = line.strip()
    if len(text) <= 160:
        return text
    left = max(0, start - width)
    right = min(len(line), end + width)
    return line[left:right].strip()


def scan_csv(path: Path, text: str, numbers: list, warnings: list):
    """CSV/TSV 额外记录 row/column，把数字锚定到「表第几行第几列」。"""
    delim = "\t" if path.suffix.lower() == ".tsv" else ","
    try:
        rows = list(csv.reader(io.StringIO(text), delimiter=delim))
    except csv.Error as exc:
        warnings.append({"path": str(path), "code": "csv_parse", "detail": str(exc)})
        return
    if not rows:
        return
    header = [h.strip() for h in rows[0]]
    for r_idx, row in enumerate(rows[1:], start=1):
        for c_idx, cell in enumerate(row):
            for m in NUM.finditer(cell):
                raw = m.group(1)
                if YEAR.match(raw):
                    continue
                numbers.append({
                    "raw": raw,
                    "canon": canon(raw),
                    "path": str(path),
                    "line": r_idx + 1,
                    "row": r_idx,
                    "column": header[c_idx] if c_idx < len(header) else "col%d" % c_idx,
                    "snippet": cell.strip()[:120],
                })


def scan_lines(path: Path, text: str, numbers: list, figures: list, stats: list):
    for i, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        for m in NUM.finditer(line):
            raw = m.group(1)
            if YEAR.match(raw):
                continue
            unit_m = UNIT.match(line, m.end())
            numbers.append({
                "raw": raw,
                "canon": canon(raw),
                "path": str(path),
                "line": i,
                "snippet": snippet(line, m.start(), m.end()),
                "unit": unit_m.group(1) if unit_m else "",
            })
        cap = CAPTION.match(line)
        if cap and len(cap.group(3).strip()) >= 2:
            zh = cap.group(1).lower()
            kind = "table" if zh in ("表", "table") else "figure"
            label = "%s %s" % ("Table" if kind == "table" else "Figure", cap.group(2))
            figures.append({
                "label": label,
                "kind": kind,
                "path": str(path),
                "line": i,
                "caption": cap.group(3).strip()[:200],
            })
        for kind_name, pattern in STATS:
            if pattern.search(line):
                stats.append({
                    "kind": kind_name,
                    "path": str(path),
                    "line": i,
                    "snippet": line.strip()[:160],
                })


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build a number/figure/statistics evidence index")
    ap.add_argument("--materials", required=True, help="材料目录（递归扫描）")
    ap.add_argument("--out", default=None, help="输出 JSON 路径；省略则打印到 stdout")
    ap.add_argument("--max-bytes", type=int, default=2_000_000, help="单文件上限，超出跳过")
    ap.add_argument("--keep-years", action="store_true", help="保留 19xx/20xx 年份（默认排除）")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.materials)
    if not root.exists():
        print("ERROR: materials path not found: %s" % root, file=sys.stderr)
        return 2

    files = sorted(p for p in root.rglob("*") if p.is_file())
    numbers, figures, stats, warnings, materials = [], [], [], [], []

    for path in files:
        rel = str(path)
        if path.suffix.lower() not in TEXT_EXTS:
            warnings.append({"path": rel, "code": "ext_skipped",
                             "detail": "extension %s not in text whitelist" % path.suffix})
            continue
        size = path.stat().st_size
        if size > args.max_bytes:
            warnings.append({"path": rel, "code": "too_large",
                             "detail": "%d bytes > %d" % (size, args.max_bytes)})
            continue
        text, enc, note = read_text(path)
        if text is None:
            warnings.append({"path": rel, "code": "unreadable", "detail": note})
            continue
        materials.append({
            "path": rel,
            "ext": path.suffix.lower(),
            "bytes": size,
            "lines": len(text.splitlines()),
            "encoding": enc,
            "sha256_12": hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:12],
            "note": note,
        })
        if path.suffix.lower() in (".csv", ".tsv"):
            scan_csv(path, text, numbers, warnings)
        scan_lines(path, text, numbers, figures, stats)

    if len(numbers) > MAX_NUMBERS:
        warnings.append({"path": "*", "code": "numbers_truncated",
                         "detail": "%d > %d" % (len(numbers), MAX_NUMBERS)})
        numbers = numbers[:MAX_NUMBERS]

    number_set = sorted({n["canon"] for n in numbers if n["canon"]})

    report = {
        "tool": "build_evidence_index.py",
        "version": VERSION,
        "root": str(root),
        "materials": materials,
        "number_set": number_set,
        "numbers": numbers,
        "figures_tables": figures,
        "stats_hits": stats,
        "warnings": warnings,
    }

    payload = json.dumps(report, ensure_ascii=False, indent=1)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(payload + "\n", encoding="utf-8")
        if not args.quiet:
            print("materials: %d  numbers: %d  distinct: %d  figures/tables: %d  stats: %d  warnings: %d"
                  % (len(materials), len(numbers), len(number_set), len(figures),
                     len(stats), len(warnings)))
            print("written:", out)
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())
