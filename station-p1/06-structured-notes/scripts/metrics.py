#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Measure a structured note with the same definitions notes_qc.py enforces.

Why this exists: "the skill helps" is not evidence. These are the countable
things a second person can recompute from the same two files - section coverage,
field coverage, anchor verification, number fidelity, gap labelling - so a
baseline run and a skill run on the *same paper and the same index* can be put
side by side without inventing a score.

    python3 scripts/metrics.py --index /app/work/index.json \
        --result /app/output/result.json
    python3 scripts/metrics.py --index index.json \
        --baseline base/result.json --result skill/result.json \
        --labels baseline skill --json metrics.json

Nothing here is a benchmark result: every number is computed from the files you
pass in, and the script prints the denominators so they can be checked.
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from anchorlib import (  # noqa: E402
    collect_number_claims, fmt_rate, load_json, utf8_stdout,
)
from notes_qc import (  # noqa: E402
    DEFAULT_RESOURCES, build_index_view, compute_metrics, load_resource, minimal_fields,
)

ROWS = [
    ("section_coverage", "章节覆盖（正文节有笔记或缺口）", "sections_detected"),
    ("field_coverage", "必填字段覆盖（reported 且非空）", "fields_required"),
    ("anchor_verification", "锚点可核验（quote 能在该段落逐字找到）", "anchors_total"),
    ("number_fidelity", "数值可溯源（笔记中的数字出现在所锚段落里）", "numbers_checked"),
]


def measure(index_path, result_path, resources):
    index = load_json(index_path)
    result = load_json(result_path)
    result["_field_cfg"] = load_resource(resources, "fields.json", minimal_fields)
    paragraphs, _sections, _figures = build_index_view(index)
    table = {}
    for row in result.get("sources") or []:
        if isinstance(row, dict) and row.get("pid"):
            table[row["pid"]] = row
    numbers = collect_number_claims(result, paragraphs)
    metrics = compute_metrics(result, index, paragraphs, table, numbers)
    metrics["_index"] = {"paragraphs": len(paragraphs),
                         "sections": len(index.get("sections") or []),
                         "source": os.path.abspath(index_path)}
    metrics["_result"] = {"path": os.path.abspath(result_path),
                          "status": result.get("status"),
                          "sources": len(table)}
    return metrics


def print_single(label, metrics):
    print("%s: %s" % (label, metrics["_result"]["path"]))
    print("  index: %d paragraphs, %d sections | status: %s" % (
        metrics["_index"]["paragraphs"], metrics["_index"]["sections"],
        metrics["_result"]["status"]))
    print("")
    print("  %-52s %s" % ("indicator", "value"))
    print("  %s" % ("-" * 72))
    for key, name, _den in ROWS:
        print("  %-52s %-16s (%s)" % (name, metrics[key], metrics[key + "_raw"]))
    print("  %-52s %s" % ("gaps labelled (by code)", metrics["gaps_by_code"]))
    print("  %-52s %d (%d anchored)" % ("knowledge items", metrics["knowledge_items"],
                                        metrics["knowledge_items_anchored"]))
    print("  %-52s %d" % ("section notes", metrics["notes_total"]))


def print_pair(labels, a, b):
    print("paired comparison on the same index: %s" % a["_index"]["source"])
    print("  %-46s %-18s %-18s %s" % ("indicator", labels[0], labels[1], "delta"))
    print("  %s" % ("-" * 96))
    differ = False
    for key, name, den in ROWS:
        ra, da = a[key + "_raw"]
        rb, db = b[key + "_raw"]
        pa = 100.0 * ra / da if da else None
        pb = 100.0 * rb / db if db else None
        delta = "%+.1f pp" % (pb - pa) if (pa is not None and pb is not None) else "n/a"
        if da != db:
            differ = True
            delta += " *"
        print("  %-46s %-18s %-18s %s" % (
            name, fmt_rate(ra, da), fmt_rate(rb, db), delta))
    print("  %-46s %-18s %-18s %s" % ("gaps labelled", a["gaps_labeled"], b["gaps_labeled"], ""))
    print("  %-46s %-18s %-18s %s" % ("section notes", a["notes_total"], b["notes_total"], ""))
    if differ:
        print("")
        print("  * denominators differ: the two notes did not annotate the same spans,")
        print("    so treat the percentage delta as indicative, not as a controlled result.")


def main(argv=None):
    utf8_stdout()
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--index", required=True)
    ap.add_argument("--result", required=True, help="the run to measure (labelled --labels[1])")
    ap.add_argument("--baseline", default=None, help="optional baseline result, same index")
    ap.add_argument("--labels", nargs=2, default=["baseline", "skill"])
    ap.add_argument("--resources", default=DEFAULT_RESOURCES)
    ap.add_argument("--json", default=None)
    args = ap.parse_args(argv)

    try:
        skill = measure(args.index, args.result, args.resources)
        baseline = measure(args.index, args.baseline, args.resources) if args.baseline else None
    except (OSError, ValueError, KeyError) as exc:
        sys.stderr.write("cannot measure: %s\n" % exc)
        return 2

    if baseline:
        print_pair(args.labels, baseline, skill)
    else:
        print_single(args.labels[1], skill)
    print("")
    print("These are recomputed counts on the files above; they are not a benchmark score.")

    if args.json:
        payload = {"index": skill["_index"], "labels": args.labels, "skill": skill}
        if baseline:
            payload["baseline"] = baseline
        directory = os.path.dirname(os.path.abspath(args.json))
        if directory and not os.path.isdir(directory):
            os.makedirs(directory, exist_ok=True)
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=1, default=str)
            fh.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
