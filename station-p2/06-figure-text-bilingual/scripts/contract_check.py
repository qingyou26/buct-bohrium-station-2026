#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""contract_check.py — 最后一道门：result.json 是否满足 case.output_contract。

    python3 scripts/contract_check.py
    python3 scripts/contract_check.py --case /input/case.json --out /app/output/result.json

它不判断画得好不好，只回答评分器也会问的问题：
  - case 的 output_contract 字段是否都在？是否非空？
  - 平台约定的 case_id / status / 主结果 / sources / evidence / uncertainty / change_log 是否在？
  - 空字段是否在 uncertainty + change_log 里写明了原因（诚实的缺口）？

退出码始终 0（把结论打印出来；让 Agent 自己决定是否继续补）。最后一行才是 VERDICT。
"""

import argparse
import json
import sys
from pathlib import Path

BASE_REQUIRED = ["case_id", "status", "sources", "evidence", "uncertainty", "change_log"]
BASE_SOFT = ["sources", "evidence", "uncertainty", "change_log"]
VALID_STATUS = {"ok", "partial", "unreadable", "refused"}
FIGURE_KEYS = ("figures", "figure", "updated_figure", "updated_figures",
               "output_figures", "figure_path", "figure_paths")
TABLE_KEYS = ("label_verification", "label_table_path", "label_table",
              "label_check_table", "label_verification_table", "labels", "label_rows")


def contract_fields(contract):
    if isinstance(contract, str):
        return [contract]
    if isinstance(contract, list):
        out = []
        for item in contract:
            if isinstance(item, str):
                out.append(item)
            elif isinstance(item, dict):
                for k in ("name", "field", "key", "path"):
                    if isinstance(item.get(k), str):
                        out.append(item[k])
                        break
                else:
                    # list of single-key field specs
                    if len(item) == 1:
                        out.append(str(next(iter(item))))
        return out
    if isinstance(contract, dict):
        for key in ("required_fields", "requiredFields", "fields", "outputs",
                    "expected_outputs"):
            v = contract.get(key)
            if isinstance(v, list):
                return [x if isinstance(x, str) else
                        (x.get("name") or x.get("field") or x.get("key") or "")
                        for x in v if isinstance(x, (str, dict))]
            if isinstance(v, dict):
                return list(v.keys())
        for key in ("required", "properties"):
            v = contract.get(key)
            if isinstance(v, list):
                return [x for x in v if isinstance(x, str)]
            if isinstance(v, dict):
                return list(v.keys())
        meta = {"type", "description", "version", "$schema", "title", "required",
                "properties", "additionalProperties", "items", "enum", "default",
                "definitions", "$defs", "anyOf", "oneOf", "allOf", "examples"}
        return [k for k in contract if not str(k).startswith("$") and k not in meta]
    return []


def is_empty(v):
    """递归判断：None / 空串 / 空容器（或只含空值的容器）。"""
    if v is None:
        return True
    if isinstance(v, str):
        return v.strip() == ""
    if isinstance(v, (list, tuple)):
        return all(is_empty(x) for x in v)
    if isinstance(v, dict):
        return all(is_empty(x) for x in v.values())
    return False


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # pragma: no cover
            pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--out", default="/app/output/result.json")
    a = ap.parse_args(argv)

    case = {}
    case_error = None
    cp = Path(a.case)
    if cp.exists():
        try:
            case = json.loads(cp.read_text(encoding="utf-8-sig"))
        except Exception as e:  # noqa: BLE001
            case_error = str(e)
    else:
        case_error = "case.json not found at {}".format(a.case)
    if case_error:
        print("WARN: {}; contract fields cannot be read".format(case_error))

    fields = contract_fields(case.get("output_contract")) if isinstance(case, dict) else []
    if isinstance(case, dict) and not fields:
        for key in ("outputs", "output_schema", "expected_outputs"):
            if key in case:
                fields = contract_fields(case.get(key))
                if fields:
                    break

    out_path = Path(a.out)
    if not out_path.exists():
        print("MISSING FILE:", out_path)
        print("run scripts/scaffold.py first; never leave result.json missing")
        print("VERDICT: incomplete")
        return 0
    try:
        result = json.loads(out_path.read_text(encoding="utf-8-sig"))
    except Exception as e:  # noqa: BLE001
        print("UNREADABLE FILE:", out_path, "-", e)
        print("VERDICT: incomplete")
        return 0
    if not isinstance(result, dict):
        print("RESULT IS NOT A JSON OBJECT:", out_path)
        print("VERDICT: incomplete")
        return 0

    gap_text = json.dumps(result.get("uncertainty") or [], ensure_ascii=False) + " " + \
        json.dumps(result.get("change_log") or [], ensure_ascii=False)

    missing_base = [k for k in BASE_REQUIRED if k not in result]
    soft_empty_base = [k for k in BASE_SOFT if k in result and is_empty(result[k])]

    missing = [k for k in fields if k not in result]
    empty = [k for k in fields if k in result and is_empty(result[k])]
    declared = [k for k in empty if k in gap_text]
    undeclared = [k for k in empty if k not in gap_text]

    status = result.get("status")
    status_ok = status in VALID_STATUS
    case_id_ok = not is_empty(result.get("case_id"))

    fig_filled = [k for k in FIGURE_KEYS if k in result and not is_empty(result[k])]
    table_filled = [k for k in TABLE_KEYS if k in result and not is_empty(result[k])]
    main_warnings = []
    if not fig_filled:
        main_warnings.append("no non-empty figure field found (looked for: {})".format(
            ", ".join(FIGURE_KEYS)))
    if not table_filled:
        main_warnings.append("no non-empty label verification/table field found (looked for: {})".format(
            ", ".join(TABLE_KEYS)))
    case_id_mismatch = None
    if isinstance(case, dict) and case.get("case_id") and result.get("case_id") \
            and str(case.get("case_id")) != str(result.get("case_id")):
        case_id_mismatch = (case.get("case_id"), result.get("case_id"))

    print("result file      :", out_path)
    print("case file        :", a.case)
    print("case_id          :", result.get("case_id"))
    print("status           :", status, "" if status_ok else "(invalid; expected one of ok/partial/unreadable/refused)")
    print("contract fields  :", len(fields), fields if fields else "(none declared)")
    print("base fields missing   :", missing_base or "none")
    print("base fields empty     :", soft_empty_base or "none")
    print("contract fields missing:", missing or "none")
    print("contract fields empty (undeclared):", undeclared or "none")
    print("contract fields empty (declared gap):", declared or "none")
    print("figure fields filled  :", fig_filled or "none")
    print("table fields filled   :", table_filled or "none")

    ok = (not missing_base and not missing and not undeclared and status_ok and case_id_ok)
    if case_id_mismatch:
        print("WARN: case.case_id != result.case_id:", case_id_mismatch)
    for w in main_warnings:
        print("WARN:", w)
    if soft_empty_base:
        print("WARN: base fields present but empty:", soft_empty_base)

    print("VERDICT:", "complete" if ok else "incomplete")
    if not ok:
        print()
        print("How to fix:")
        print("  - fill every missing/empty contract field;")
        print("  - if a field genuinely cannot be produced, set it to null AND add a")
        print("    change_log entry + an uncertainty entry that name the field and the reason;")
        print("  - that is an honest gap, not a missing field.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
