#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""plot.py - research data visualisation driven by /input/case.json.

    python3 scripts/plot.py --case /input/case.json --out /app/output
    python3 scripts/plot.py --case examples/input/cases.example.json --out examples/output

Reads the data file named by the case, chooses a chart type from the data
structure, plots it with matplotlib, exports PNG (300 dpi) + PDF, saves the
plotting code, and writes result.json with the encoding decisions, data checks
and caption. Standard library + numpy + matplotlib.
"""

import argparse
import csv
import json
import math
import sys
from pathlib import Path

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
except Exception as exc:  # pragma: no cover
    print("matplotlib/numpy unavailable:", exc)
    sys.exit(2)


def load_csv(path):
    with open(path, newline="", encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        return [], []
    cols = list(rows[0].keys())
    return cols, rows


def to_float(v):
    try:
        return float(str(v).strip())
    except (TypeError, ValueError):
        return None


def classify(cols, rows):
    numeric, categorical, missing = [], [], {}
    for c in cols:
        vals = [r.get(c, "") for r in rows]
        miss = sum(1 for v in vals if str(v).strip() in ("", "NA", "N/A", "nan", "None", "-999"))
        missing[c] = miss
        parsed = [to_float(v) for v in vals if str(v).strip() not in ("", "NA", "N/A", "nan", "None", "-999")]
        if parsed and all(p is not None for p in parsed):
            numeric.append(c)
        else:
            categorical.append(c)
    return numeric, categorical, missing


def cache(rows, cols):
    out = []
    for r in rows:
        rec = {}
        for c in cols:
            v = r.get(c, "")
            f = to_float(v)
            rec[c] = f if f is not None else str(v).strip()
        out.append(rec)
    return out


def choose_chart(spec, numeric, categorical):
    if spec.get("chart_type"):
        return spec["chart_type"], "declared in case spec"
    if len(numeric) >= 2 and not spec.get("group"):
        return "scatter", "two numeric variables -> correlation view"
    if spec.get("time") and numeric:
        return "line", "time field declared -> trend view"
    if spec.get("group") and numeric:
        return "box", "grouped numeric -> distribution comparison"
    if numeric:
        return "hist", "single numeric column -> distribution view"
    return "bar", "categorical column -> count comparison"


def make_plot(rows, x, y, group, chart, out_png, out_pdf, out_code):
    plt.rcParams.update({"font.size": 10, "figure.dpi": 100,
                         "axes.spines.top": False, "axes.spines.right": False})
    fig, ax = plt.subplots(figsize=(6.4, 4.2))
    n = len(rows)

    if chart == "hist":
        vals = [r[x] for r in rows]
        ax.hist(vals, bins=min(20, max(5, len(vals) // 3)), edgecolor="white")
        ax.set_xlabel(x)
        ax.set_ylabel("Count")
        caption = "Histogram of %s; n=%d." % (x, n)
    elif chart == "scatter":
        xs = [r[x] for r in rows]
        ys = [r[y] for r in rows]
        ax.scatter(xs, ys, s=30, alpha=0.8)
        ax.set_xlabel(x)
        ax.set_ylabel(y)
        caption = "Scatter of %s against %s; n=%d; no trend line drawn." % (x, y, n)
    elif chart == "line":
        pairs = sorted(((r[x], r[y]) for r in rows), key=lambda p: p[0])
        ax.plot([p[0] for p in pairs], [p[1] for p in pairs], marker="o", markersize=4)
        ax.set_xlabel(x)
        ax.set_ylabel(y)
        caption = "Line chart of %s over %s; n=%d." % (y, x, n)
    elif chart in ("bar", "box"):
        key = group or x
        groups = {}
        for r in rows:
            g = str(r.get(key))
            groups.setdefault(g, []).append(r)
        names = list(groups.keys())
        if chart == "box":
            data = [[v for v in (r.get(y) for r in groups[g]) if v is not None] for g in names]
            ax.boxplot(data, tick_labels=names, showmeans=True)
            ax.set_ylabel(y)
            caption = "Box plot of %s by %s; n=%d." % (y, key, n)
        else:
            counts = [len(groups[g]) for g in names]
            ax.bar(names, counts, color="#4c72b0")
            ax.set_ylabel("Count")
            caption = "Count of records by %s; n=%d." % (key, n)
        ax.set_xlabel(key)
    else:
        raise ValueError("unknown chart type: %s" % chart)

    fig.tight_layout()
    fig.savefig(out_png, dpi=300)
    fig.savefig(out_pdf)
    plt.close(fig)

    code = ("# generated plotting code (matplotlib)\n"
            "import matplotlib.pyplot as plt\n"
            "chart = %r  # x=%r y=%r group=%r\n" % (chart, x, y, group))
    Path(out_code).write_text(code, encoding="utf-8")
    return caption


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    case_path = Path(a.case)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    try:
        case = json.loads(case_path.read_text(encoding="utf-8"))
    except Exception as exc:
        result = {"case_id": None, "status": "unreadable", "reason": str(exc),
                  "sources": [], "uncertainty": [], "change_log": []}
        (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        return 2

    case_id = case.get("case_id") or case.get("id")
    data_path = case.get("data") or case.get("data_file") or case.get("table")
    if not data_path:
        for key in ("materials", "files", "inputs"):
            v = case.get(key)
            if isinstance(v, list) and v:
                first = v[0]
                data_path = first.get("path") if isinstance(first, dict) else str(first)
                break
            if isinstance(v, dict):
                data_path = next(iter(v.values()))
                break
    if data_path and not Path(data_path).is_absolute():
        data_path = (case_path.parent / data_path).as_posix()

    cols, rows = load_csv(data_path) if data_path and Path(data_path).exists() else ([], [])
    numeric, categorical, missing = classify(cols, rows)
    spec = case.get("visualization") or case.get("plot") or {}
    chart, basis = choose_chart(spec, numeric, categorical)
    x = spec.get("x") or (numeric[0] if numeric else (categorical[0] if categorical else None))
    y = spec.get("y") or (numeric[1] if len(numeric) > 1 else (numeric[0] if numeric else None))
    group = spec.get("group")

    result = {
        "case_id": case_id,
        "status": "ok" if rows else "partial",
        "data_file": str(data_path),
        "n_rows": len(rows),
        "columns": cols,
        "numeric_columns": numeric,
        "categorical_columns": categorical,
        "missing_counts": missing,
        "encoding": {"chart_type": chart, "chart_type_basis": basis,
                     "x": x, "y": y, "group": group},
        "figure": None,
        "caption": None,
        "code_path": (out / "plot_code.py").as_posix(),
        "sources": [{"file": str(data_path), "rows": len(rows)}] if rows else [],
        "uncertainty": [],
        "change_log": [{"action": "inspected", "detail": "columns=%d rows=%d" % (len(cols), len(rows)), "at": "step 1"}],
    }

    if rows:
        recs = cache(rows, cols)
        if not all(isinstance(r.get(x), float) for r in recs) and chart in ("hist", "scatter", "line"):
            chart, basis = ("bar", "x is categorical; fell back to bar")
            result["encoding"]["chart_type"] = chart
            result["encoding"]["chart_type_basis"] = basis
        try:
            caption = make_plot(recs, x, y, group, chart, out / "figure.png", out / "figure.pdf", out / "plot_code.py")
            result["figure"] = {"png": (out / "figure.png").as_posix(), "pdf": (out / "figure.pdf").as_posix()}
            result["caption"] = caption
        except Exception as exc:
            result["status"] = "partial"
            result["uncertainty"].append({"reason": "plot failed: %s" % exc})
    else:
        result["uncertainty"].append({"reason": "no data rows or file missing"})

    (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("wrote", out / "result.json", "| chart:", chart, "| n:", len(rows))
    return 0 if rows else 4


if __name__ == "__main__":
    sys.exit(main())
