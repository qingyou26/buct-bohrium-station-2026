#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""sci_symbols.py — 科学符号/单位规范扫描器（纯标准库，可离线运行）。

两种能力：
  scan_text(text, rules)                 只报告，不改字（默认策略 copy_exact 用它）
  apply_rules(text, rules, severities)   按规则自动改字（仅在案例要求 SI 规范化时）

规则来自 resources/units-symbols.json，每条规则有 id / severity / pattern / kind。
kind: regex | caret | unit_exp | chem_digits | sci_exp

CLI:
  python3 scripts/sci_symbols.py --text "Concentration (uM), 25oC, m2/g"
  python3 scripts/sci_symbols.py --file some-label.txt --json
  python3 scripts/sci_symbols.py --text "5mg/L, m-2" --normalize --severities error,warn

退出码：0 = 无 error 级命中（或 --normalize 模式）；1 = 有 error 级命中；2 = 用法/读取错误。
"""

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL_ROOT = HERE.parent
DEFAULT_RULES = SKILL_ROOT / "resources" / "units-symbols.json"

SUPERSCRIPTS = {
    "0": "⁰", "1": "¹", "2": "²", "3": "³", "4": "⁴",
    "5": "⁵", "6": "⁶", "7": "⁷", "8": "⁸", "9": "⁹",
    "+": "⁺", "-": "⁻", "−": "⁻",
}
SUBSCRIPTS = {
    "0": "₀", "1": "₁", "2": "₂", "3": "₃", "4": "₄",
    "5": "₅", "6": "₆", "7": "₇", "8": "₈", "9": "₉",
}


def to_superscript(s):
    return "".join(SUPERSCRIPTS.get(ch, ch) for ch in str(s))


def to_subscript(s):
    return "".join(SUBSCRIPTS.get(ch, ch) for ch in str(s))


def load_rule_data(path=None):
    """读取并返回 units-symbols.json 的原始 dict。"""
    p = Path(path) if path else DEFAULT_RULES
    return json.loads(p.read_text(encoding="utf-8"))


def compile_rules(rules):
    """给每条规则加上预编译正则。"""
    out = []
    for r in rules:
        rr = dict(r)
        rr["_re"] = re.compile(rr["pattern"], re.UNICODE)
        out.append(rr)
    return out


def load_rules(path=None):
    """读取规则并编译。"""
    data = load_rule_data(path)
    return compile_rules(data.get("rules", []))


def _replacement_for(rule, m):
    kind = rule.get("kind", "regex")
    if kind == "regex":
        return m.expand(rule["replacement"])
    if kind == "caret":
        return to_superscript(m.group(1))
    if kind == "unit_exp":
        return m.group(1) + to_superscript(m.group(2))
    if kind == "chem_digits":
        return to_subscript(m.group(0))
    if kind == "sci_exp":
        return m.group(1) + to_superscript(m.group(2))
    return m.group(0)


def scan_text(text, rules):
    """扫描文本，返回命中列表（不修改文本）。"""
    hits = []
    if not text:
        return hits
    for rule in rules:
        for m in rule["_re"].finditer(text):
            suggestion = _replacement_for(rule, m)
            if suggestion == m.group(0):
                continue
            hits.append({
                "rule_id": rule["id"],
                "severity": rule.get("severity", "error"),
                "title": rule.get("title", ""),
                "match": m.group(0),
                "suggestion": suggestion,
                "start": m.start(),
                "end": m.end(),
                "message": rule.get("message", ""),
            })
    hits.sort(key=lambda h: (h["start"], h["end"], h["rule_id"]))
    return hits


def apply_rules(text, rules, severities=None, rule_ids=None):
    """顺序应用规则；返回 (新文本, 已应用记录)。

    severities: 可接受的规则严重级别集合，默认只应用 error。
    """
    if not text:
        return text, []
    if severities is None:
        severities = {"error"}
    applied = []
    out = text
    for rule in rules:
        if rule.get("severity", "error") not in severities:
            continue
        if rule_ids is not None and rule["id"] not in rule_ids:
            continue

        def repl(m, _rule=rule):
            suggestion = _replacement_for(_rule, m)
            if suggestion != m.group(0):
                applied.append({
                    "rule_id": _rule["id"],
                    "match": m.group(0),
                    "replacement": suggestion,
                })
            return suggestion

        out = rule["_re"].sub(repl, out)
    return out, applied


def _print_hits(hits, text):
    if not hits:
        print("no symbol/unit hits")
        return
    for h in hits:
        print("[{sev}] {rid} @{start}: {match!r} -> {sugg!r}  ({title})".format(
            sev=h["severity"], rid=h["rule_id"], start=h["start"],
            match=h["match"], sugg=h["suggestion"], title=h["title"]))
    errors = [h for h in hits if h["severity"] == "error"]
    print("hits={} errors={} warnings={}".format(
        len(hits), len(errors), len(hits) - len(errors)))


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # pragma: no cover - older interpreters / redirected streams
            pass
    ap = argparse.ArgumentParser(description="scan / normalize scientific symbols and units")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--text", help="text to scan")
    src.add_argument("--file", help="UTF-8 text file to scan")
    ap.add_argument("--rules", default=str(DEFAULT_RULES))
    ap.add_argument("--normalize", action="store_true", help="apply rules and print the result")
    ap.add_argument("--severities", default="error", help="comma list, e.g. error,warn")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    try:
        rules = load_rules(a.rules)
    except Exception as e:  # noqa: BLE001 - CLI boundary
        print("ERROR: cannot load rules from {}: {}".format(a.rules, e), file=sys.stderr)
        return 2

    if a.text is not None:
        text = a.text
    else:
        try:
            text = Path(a.file).read_text(encoding="utf-8")
        except Exception as e:  # noqa: BLE001 - CLI boundary
            print("ERROR: cannot read {}: {}".format(a.file, e), file=sys.stderr)
            return 2

    hits = scan_text(text, rules)
    payload = {"text": text, "hits": hits}

    if a.normalize:
        sevs = {s.strip() for s in a.severities.split(",") if s.strip()}
        new_text, applied = apply_rules(text, rules, sevs)
        payload["normalized"] = new_text
        payload["applied"] = applied
        if a.json:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            _print_hits(hits, text)
            print("--- normalized (%s) ---" % ",".join(sorted(sevs)))
            print(new_text)
            print("applied={}".format(len(applied)))
        return 0

    if a.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        _print_hits(hits, text)
    return 1 if any(h["severity"] == "error" for h in hits) else 0


if __name__ == "__main__":
    sys.exit(main())
