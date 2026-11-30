#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""QC for a bilingual translation result.

Usage:
    python3 scripts/qc.py --source /app/work/segments.json --result /app/output/result.json

`segments.json` is a list of {"segment_id", "source"} rows written during
segmentation. The result file must contain {"translation": [{"segment_id",
"source", "target"}], "glossary": [...]}.

Checks, per segment: numeral set equality, unit pairs, citation markers,
negation tokens, formula-ish tokens. Whole document: segment count equality,
one target rendering per glossary term.

Exit code 0 = no failures, 1 = failures found (details on stdout, JSON on --json).
"""

import argparse
import json
import re
import sys

NUM = re.compile(r"\d+(?:\.\d+)?")
UNIT = re.compile(r"(?<![A-Za-z])(?:mg|g|kg|mL|L|mM|M|mol|h|min|s|nm|um|μm|mm|cm|m|K|°C|℃|kPa|MPa|Pa|bar|MHz|GHz|kV|V|mA|A|W|kW|%|pH)(?![A-Za-z])")
CITE = re.compile(r"\[[0-9,\-\s]+\]|\([A-Z][A-Za-z\-]+(?:\s+et\s+al\.?)?,?\s*\d{4}\)")
NEG = re.compile(r"\b(?:not|no|never|none|neither|nor|cannot|can't|without|except|excluding)\b|(?:不|非|无|未|没有|除|除非)")
FORMULA = re.compile(r"[A-Za-z]\s*=\s*[^,;.]{1,40}")


def numbers(text):
    return NUM.findall(text)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--result", required=True)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    src = {s["segment_id"]: s["source"] for s in json.load(open(a.source, encoding="utf-8"))}
    res = json.load(open(a.result, encoding="utf-8"))
    tr = {t["segment_id"]: t for t in res.get("translation", [])}

    failures = []
    checks = {"numbers": [0, 0], "units": [0, 0], "citations": [0, 0],
              "negation": [0, 0], "formulas": [0, 0]}

    def bump(k, ok):
        checks[k][0] += 1
        if ok:
            checks[k][1] += 1

    for sid, source in src.items():
        row = tr.get(sid)
        if not row:
            failures.append({"segment_id": sid, "check": "missing_segment", "detail": "no translation row"})
            continue
        target = row.get("target", "")
        bump("numbers", sorted(numbers(source)) == sorted(numbers(target)))
        if sorted(numbers(source)) != sorted(numbers(target)):
            failures.append({"segment_id": sid, "check": "numbers",
                             "detail": "%s -> %s" % (numbers(source), numbers(target))})
        su, tu = sorted(UNIT.findall(source)), sorted(UNIT.findall(target))
        bump("units", su == tu)
        if su != tu:
            failures.append({"segment_id": sid, "check": "units", "detail": "%s -> %s" % (su, tu)})
        sc, tc = CITE.findall(source), CITE.findall(target)
        bump("citations", len(sc) == len(tc))
        if len(sc) != len(tc):
            failures.append({"segment_id": sid, "check": "citations", "detail": "%s -> %s" % (sc, tc)})
        bump("negation", len(NEG.findall(source)) == len(NEG.findall(target)))
        if len(NEG.findall(source)) != len(NEG.findall(target)):
            failures.append({"segment_id": sid, "check": "negation",
                             "detail": "%d -> %d" % (len(NEG.findall(source)), len(NEG.findall(target)))})
        sf, tf = FORMULA.findall(source), FORMULA.findall(target)
        bump("formulas", len(sf) == len(tf))

    # glossary: exactly one rendering per source term
    renderings = {}
    for g in res.get("glossary", []):
        renderings.setdefault(g.get("source_term"), set()).add(g.get("target_term"))
    for term, variants in renderings.items():
        if len(variants) > 1:
            failures.append({"segment_id": "*", "check": "glossary", "detail": "%s -> %s" % (term, sorted(variants))})

    report = {
        "segments_in": len(src),
        "segments_out": len(tr),
        "counts_match": len(src) == len(tr),
        "checks": {k: "%d/%d" % (v[1], v[0]) for k, v in checks.items()},
        "glossary_terms": len(renderings),
        "failures": failures,
    }
    if a.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print("segments %d -> %d" % (len(src), len(tr)))
        for k, v in report["checks"].items():
            print("  %-10s %s" % (k, v))
        print("glossary terms:", report["glossary_terms"])
        print("failures:", len(failures))
        for f in failures[:20]:
            print("  -", f)
    return 0 if not failures and report["counts_match"] else 1


if __name__ == "__main__":
    sys.exit(main())
