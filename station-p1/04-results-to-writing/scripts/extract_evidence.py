#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Extract a citable evidence index (the "writing element checklist") from
result tables, numeric files and notes.

    python3 scripts/extract_evidence.py \
        --results /app/work/results \
        --out /app/work/evidence_index.json \
        --checklist /app/work/evidence_checklist.md \
        [--case-id CASE-ID]

Every number found in the input becomes one evidence item with a stable id
(`E-0001`), the file/line/cell it came from, the metric (column header, JSON
path or key), the condition (row label), the value exactly as written, and a
heuristic hint about where a writer would normally use it.

The script only *reads* the materials. It never invents a value, never rounds,
never fills a missing cell: an empty cell produces no item and is reported as a
gap in the checklist.

Standard library only. Exit code 0 on success, 1 when no evidence was found.
"""

import argparse
import csv
import io
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as C  # noqa: E402

TEXT_EXT = (".csv", ".tsv", ".md", ".txt", ".markdown", ".json")
MAX_TEXT_PER_FILE = 40
SKIP_DIRS = {".git", "__pycache__", "output", "node_modules"}

OURS = re.compile(r"\b(ours?|proposed|full[- ]model|this work|our (?:method|model|approach)|"
                  r"本文|本方法)\b", re.I)
BASELINE = re.compile(r"\b(base(?:line)?|prior|previous|state[- ]of[- ]the[- ]art|sota|"
                      r"competitor|ref(?:erence)?|已有|对照)\b", re.I)
ABLATION = re.compile(r"\b(w/o|without|remove[ds]?|ablat\w*|minus|去掉|消融)\b", re.I)
COST = re.compile(r"(time|cost|latency|memory|flops|params?|size|throughput|耗时|成本)", re.I)


def suggest_use(metric, condition, row_label):
    blob = "%s %s %s" % (metric or "", condition or "", row_label or "")
    if ABLATION.search(blob):
        return "gap_or_limitation"
    if OURS.search(blob):
        return "contribution"
    if BASELINE.search(blob):
        return "related_work_comparison"
    if COST.search(blob):
        return "efficiency_claim"
    return "background_or_method"


def clean_cell(s):
    if s is None:
        return ""
    s = s.replace("\u00a0", " ").strip()
    s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)
    return s


def numbers_in_cell(text):
    return [t for t in C.find_numbers(text) if t["decimals"] or t["unit"] or
            abs(t["value"]) < C.YEAR_RANGE[0] or abs(t["value"]) > C.YEAR_RANGE[1]]


# CSV columns often carry the unit in the name (`latency_ms`, `train_time_s`).
_METRIC_UNIT = re.compile(r"(?:_|^)(ms|s|min|h|g|mg|kg|mL|L|mM|M|%|MB|GB)$")


def unit_from_metric(metric):
    m = _METRIC_UNIT.search(metric or "")
    return m.group(1) if m else ""


def make_items(raw, path, locator, metric, condition, section, artifact_id,
               caption, sub=0, allow_text=True, source_kind="table"):
    """Turn one cell / line into zero or more evidence items."""
    out = []
    for k, tok in enumerate(numbers_in_cell(raw)):
        unit = tok["unit"]
        unit_source = "cell" if unit else ""
        if not unit:
            unit = unit_from_metric(metric)
            if unit:
                unit_source = "metric_suffix"
        out.append({
            "kind": "number",
            "source_kind": source_kind,
            "metric": metric or "",
            "condition": condition or "",
            "section": section or "",
            "value": tok["value"],
            "value_text": tok["raw"],
            "unit": unit,
            "unit_source": unit_source,
            "text": C.norm_space(raw)[:300],
            "artifact": os.path.basename(path),
            "artifact_id": artifact_id,
            "caption": caption or "",
            "locator": dict(locator, sub=sub + k),
            "file": path,
        })
    if not out and allow_text and raw and len(raw) <= 300:
        stripped = C.norm_space(raw)
        if stripped and not re.fullmatch(r"[-—–\s|]+", stripped):
            out.append({
                "kind": "text",
                "source_kind": source_kind,
                "metric": metric or "",
                "condition": condition or "",
                "section": section or "",
                "value": None,
                "value_text": "",
                "unit": "",
                "unit_source": "",
                "text": stripped,
                "artifact": os.path.basename(path),
                "artifact_id": artifact_id,
                "caption": caption or "",
                "locator": dict(locator, sub=sub),
                "file": path,
            })
    return out


def artifact_id_for(path, caption, index):
    base = os.path.splitext(os.path.basename(path))[0]
    m = re.search(r"\b(?:Table|Tab\.?|图|表)\s*(\d+)", caption or "")
    if m:
        return "tab:%s" % m.group(1)
    m = re.search(r"\b(?:Figure|Fig\.?)\s*(\d+)", caption or "")
    if m:
        return "fig:%s" % m.group(1)
    lower = base.lower()
    if lower.startswith(("table", "tab")):
        return "tab:%s" % re.sub(r"^(table|tab)[-_ ]*", "", lower) or base
    if lower.startswith(("fig", "figure")):
        return "fig:%s" % re.sub(r"^(fig|figure)[-_ ]*", "", lower) or base
    return "data:%s" % base


# --------------------------------------------------------------------------
# handlers
# --------------------------------------------------------------------------
def read_csv_like(path, text):
    items = []
    ext = os.path.splitext(path)[1].lower()
    delim = "\t" if ext == ".tsv" else None
    if delim is None:
        first = text.splitlines()[0] if text.splitlines() else ""
        counts = {d: first.count(d) for d in (",", ";", "\t")}
        delim = max(counts, key=counts.get) or ","
    rows = list(csv.reader(io.StringIO(text), delimiter=delim))
    rows = [r for r in rows if any(clean_cell(c) for c in r)]
    if not rows:
        return items, ["empty table: %s" % path]
    header = [clean_cell(c) for c in rows[0]]
    aid = artifact_id_for(path, header[0] if header else "", 0)
    for i, row in enumerate(rows[1:], start=2):
        row = [clean_cell(c) for c in row]
        label = row[0] if row else ""
        for j, cell in enumerate(row):
            if not cell:
                continue
            metric = header[j] if j < len(header) and header[j] else "col%d" % j
            cond = label if j > 0 else (header[0] if header else "")
            items.extend(make_items(
                cell, path,
                {"table": os.path.basename(path), "line": i, "row": i, "col": metric},
                metric, cond, "", aid, ""))
    return items, []


TABLE_ROW = re.compile(r"^\s*\|.*\|\s*$")
SEP_ROW = re.compile(r"^\s*\|[\s:\-|]+\|\s*$")


def read_markdown(path, text):
    items = []
    warnings = []
    lines = text.splitlines()
    section = ""
    caption = ""
    i = 0
    table_no = 0
    while i < len(lines):
        line = lines[i]
        m = re.match(r"^#{1,6}\s+(.*)$", line)
        if m:
            section = C.norm_space(m.group(1))
            caption = section
            i += 1
            continue
        if re.match(r"^\s*(Table|Figure|Fig\.?)\b", line) and len(line) < 300:
            caption = C.norm_space(line)
        if TABLE_ROW.match(line) and i + 1 < len(lines) and SEP_ROW.match(lines[i + 1]):
            table_no += 1
            block = []
            j = i
            while j < len(lines) and TABLE_ROW.match(lines[j]):
                block.append(lines[j])
                j += 1
            header = [clean_cell(c) for c in block[0].strip().strip("|").split("|")]
            aid = artifact_id_for(path, caption, table_no)
            for k, rowline in enumerate(block[2:], start=i + 3):
                cells = [clean_cell(c) for c in rowline.strip().strip("|").split("|")]
                if not any(cells):
                    continue
                label = cells[0] if cells else ""
                for c, cell in enumerate(cells):
                    if not cell:
                        continue
                    metric = header[c] if c < len(header) and header[c] else "col%d" % c
                    cond = label if c > 0 else (header[0] if header else "")
                    items.extend(make_items(
                        cell, path,
                        {"table": aid, "line": k, "row": k, "col": metric},
                        metric, cond, section, aid, caption))
            i = j
            continue
        # key: value  /  key = value  and free prose with numbers
        kv = re.match(r"^\s*[-*]?\s*([A-Za-z\u4e00-\u9fff][\w\u4e00-\u9fff /()\-]{0,60}?)\s*[:=]\s*(.+)$", line)
        if kv:
            key, val = C.norm_space(kv.group(1)), clean_cell(kv.group(2))
            items.extend(make_items(
                val, path,
                {"file": os.path.basename(path), "line": i + 1, "row": i + 1, "col": key},
                key, section, section, artifact_id_for(path, caption, table_no),
                caption, allow_text=True, source_kind="prose"))
        else:
            body = C.norm_space(re.sub(r"^\s*[-*]\s+", "", line))
            if body and len(body) <= 240:
                items.extend(make_items(
                    body, path,
                    {"file": os.path.basename(path), "line": i + 1, "row": i + 1, "col": ""},
                    "", section, section, artifact_id_for(path, caption, table_no),
                    caption, allow_text=True, source_kind="prose"))
        i += 1
    text_seen = [it for it in items if it["kind"] == "text"]
    if len(text_seen) > MAX_TEXT_PER_FILE:
        keep = set(id(x) for x in text_seen[:MAX_TEXT_PER_FILE])
        items = [it for it in items if it["kind"] != "text" or id(it) in keep]
        warnings.append("text evidence capped at %d lines in %s"
                        % (MAX_TEXT_PER_FILE, path))
    if not items:
        warnings.append("no table, key:value or numeric line in %s" % path)
    return items, warnings
    if not items:
        warnings.append("no table, key:value or numeric line in %s" % path)
    return items, warnings


def flatten_json(obj, prefix="$"):
    out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.extend(flatten_json(v, "%s.%s" % (prefix, k)))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            out.extend(flatten_json(v, "%s[%d]" % (prefix, i)))
    else:
        out.append((prefix, obj))
    return out


def read_json_evidence(path, text):
    try:
        data = json.loads(text)
    except ValueError as exc:
        return [], ["%s is not valid JSON: %s" % (path, exc)]
    items = []
    for path_key, val in flatten_json(data):
        if isinstance(val, bool) or val is None:
            continue
        cell = str(val)
        metric = path_key.split(".")[-1]
        cond = ".".join([p for p in path_key.split(".")[:-1] if p not in ("$", "")])
        items.extend(make_items(
            cell, path,
            {"file": os.path.basename(path), "path": path_key},
            metric, cond, "", artifact_id_for(path, "", 0), "",
            source_kind="json"))
    return items, []


# --------------------------------------------------------------------------
def collect(results_dir):
    items, warnings, files = [], [], []
    for root, dirs, names in os.walk(results_dir):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(names):
            path = os.path.join(root, name)
            ext = os.path.splitext(name)[1].lower()
            if ext not in TEXT_EXT:
                warnings.append("skipped non-text material: %s" % name)
                continue
            if os.path.getsize(path) > 500 * 1024:
                warnings.append("skipped oversized file (>500KB): %s" % name)
                continue
            rel = os.path.relpath(path, results_dir).replace("\\", "/")
            text = open(path, encoding="utf-8", errors="replace").read()
            files.append(rel)
            if ext in (".csv", ".tsv"):
                got, w = read_csv_like(rel, text)
            elif ext == ".json":
                got, w = read_json_evidence(rel, text)
            else:
                got, w = read_markdown(rel, text)
            items.extend(got)
            warnings.extend(w)
    return items, warnings, files


def assign_ids(items):
    def key(it):
        loc = it.get("locator", {})
        return (it.get("file", ""), loc.get("line", 0), str(loc.get("col", "")),
                loc.get("sub", 0))
    items.sort(key=key)
    for n, it in enumerate(items, start=1):
        it["id"] = "E-%04d" % n
        it["suggested_use"] = suggest_use(it.get("metric"), it.get("condition"),
                                          it.get("text", "")[:60])
    return items


def conflicts(items):
    """Same metric + condition reported with two different values."""
    buckets = {}
    for it in items:
        if it["kind"] != "number" or not it["metric"]:
            continue
        # only tabular sources: a prose line may legitimately carry several
        # numbers under one key (ranges, conditions), which is not a conflict
        if it.get("source_kind") not in ("table", "json"):
            continue
        k = (it["metric"], it["condition"])
        buckets.setdefault(k, []).append(it)
    out = []
    for (metric, cond), rows in sorted(buckets.items()):
        vals = {}
        for r in rows:
            vals.setdefault(round(float(r["value"]), 9), []).append(r["id"])
        if len(vals) > 1:
            out.append({
                "metric": metric, "condition": cond,
                "values": [{"value": v, "evidence": ids} for v, ids in sorted(vals.items())],
                "action": "materials disagree; report both or mark uncertain, do not pick silently",
            })
    return out


def checklist_md(index):
    lines = ["# Evidence checklist / 写作要素清单",
             "",
             "Generated by `scripts/extract_evidence.py` from: %s" % ", ".join(index["inputs"]),
             "",
             "Every row is one traceable fact. A draft sentence may only use these values;",
             "bind the sentence to the id with an inline `<!--K-xx-->` claim marker.",
             "",
             "## Numbers / 可引用数值",
             "",
             "| id | metric | condition | value | unit | suggested use | locator |",
             "|---|---|---|---|---|---|---|"]
    for it in index["items"]:
        if it["kind"] != "number":
            continue
        loc = it["locator"]
        where = "%s:%s" % (it["file"], loc.get("line") or loc.get("path") or "?")
        lines.append("| %s | %s | %s | %s | %s | %s | `%s` |" % (
            it["id"], it["metric"] or "-", it["condition"] or "-",
            it["value_text"], it["unit"] or "-", it["suggested_use"], where))
    texts = [it for it in index["items"] if it["kind"] == "text"]
    if texts:
        lines += ["", "## Qualitative statements / 可引用定性陈述", "",
                  "| id | section | text | locator |", "|---|---|---|---|"]
        for it in texts:
            loc = it["locator"]
            where = "%s:%s" % (it["file"], loc.get("line") or loc.get("path") or "?")
            lines.append("| %s | %s | %s | `%s` |" % (
                it["id"], it["section"] or "-", it["text"][:160].replace("|", "/"), where))
    if index["warnings"]:
        lines += ["", "## Warnings / 提取告警", ""]
        lines += ["- %s" % w for w in index["warnings"]]
    if index["conflicts"]:
        lines += ["", "## Conflicts / 材料冲突（必须显式处理）", ""]
        for c in index["conflicts"]:
            vals = "; ".join("%s (%s)" % (v["value"], ", ".join(v["evidence"]))
                             for v in c["values"])
            lines.append("- `%s` @ `%s`: %s" % (c["metric"], c["condition"], vals))
    lines += ["", "## Orphans / 尚未被任何声明使用的要素", "",
              "_fill after drafting: run check_writing.py --report, read `open_items` "
              "and the `unused_evidence` list_", ""]
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--results", required=True, help="directory with result files")
    ap.add_argument("--out", required=True, help="evidence_index.json path")
    ap.add_argument("--checklist", default="", help="markdown checklist path")
    ap.add_argument("--case-id", default="")
    a = ap.parse_args()

    if not os.path.isdir(a.results):
        sys.stderr.write("not a directory: %s\n" % a.results)
        return 2
    items, warnings, files = collect(a.results)
    if not items:
        sys.stderr.write("no evidence found under %s\n" % a.results)
        C.write_json(a.out, {"case_id": a.case_id, "inputs": files, "items": [],
                             "warnings": warnings, "conflicts": [],
                             "summary": {"items": 0}})
        return 1
    items = assign_ids(items)
    index = {
        "case_id": a.case_id,
        "generator": "extract_evidence.py v1.0",
        "inputs": files,
        "summary": {
            "items": len(items),
            "numbers": sum(1 for i in items if i["kind"] == "number"),
            "text": sum(1 for i in items if i["kind"] == "text"),
            "artifacts": sorted({i["artifact_id"] for i in items}),
        },
        "warnings": warnings,
        "conflicts": conflicts(items),
        "items": items,
    }
    C.write_json(a.out, index)
    if a.checklist:
        C.write_text(a.checklist, checklist_md(index))
    print("evidence items: %d (numbers %d, text %d), artifacts %d, warnings %d, conflicts %d"
          % (index["summary"]["items"], index["summary"]["numbers"],
             index["summary"]["text"], len(index["summary"]["artifacts"]),
             len(warnings), len(index["conflicts"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
