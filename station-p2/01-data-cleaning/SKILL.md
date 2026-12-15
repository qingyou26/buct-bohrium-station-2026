---
name: research-data-cleaning
description: "Clean a research data table by following its data dictionary and metric rules: classify missing-value encodings (blank / NA / -999 / below-LOD vs a genuine 0), flag outliers with a stated basis, deduplicate on a real key, convert units and formats without losing precision, and emit a cleaned table plus a reversible change ledger and a quality report. Trigger on: 科研数据清洗, 缺失值, 异常值, 重复记录, 数据质量报告, clean this CSV, data dictionary, tidy research data."
---
## Step 0 — orient before touching anything

```bash
python3 scripts/discover.py    # prints the case, the material paths and output_contract
python3 scripts/scaffold.py    # writes a valid /app/output/result.json immediately
```

Read the real files discovered from `/input/case.json`; never infer content from
a file name or from the case label. `discover.py`, `scaffold.py` and
`contract_check.py` always exit 0 — read their printed output, not the exit code.

## Output contract and budget

The case's `output_contract` lists the fields the grader checks. Every field must
be present in `/app/output/result.json`: a normal value when available, `null` +
`uncertainty` + `change_log` when it genuinely cannot be produced. A field that
is simply absent counts as a failure; an honest gap does not.

The runtime gives 64 model requests and 900 seconds per case. Spend the budget in
this order: scaffold → read materials → produce the contract fields in order →
self-check → stop. When ~80% of the budget is gone, write the best complete
result instead of starting a new idea.


# Dictionary-driven research data cleaning with a reversible ledger

Research tables fail in five predictable ways, and this skill blocks each one by
construction:

1. **Missing values get imputed.** `-999`, blank, `NA`, `not detected` and a real
   `0` are different facts. → This skill never imputes; it maps each missing
   encoding to a typed status, keeps real zeros, and records the rule.
2. **Duplicates are only exact rows.** Near-duplicates on a sample key stay in. →
   Deduplication runs on the key the dictionary declares, and every removed row is
   written to a change ledger.
3. **Outliers are silently dropped or kept.** → Outliers are flagged with a
   stated basis (robust z / IQR / domain rule) and kept unless the workorder says
   otherwise; a sensitivity note records what changes if they are removed.
4. **Unit and format conversion loses information.** → Conversions are declared
   per column, applied once, and written to the ledger with the original value.
5. **The quality report disagrees with the cleaned table.** → The report is
   computed from the actual output rows, not from a narrative.

## Quick start

```bash
python3 scripts/scaffold.py          # writes a valid /app/output/result.json skeleton
python3 scripts/discover.py          # prints the real material paths + output_contract
python3 scripts/dataclean.py --case /input/case.json --out /app/output --work /app/work
python3 scripts/contract_check.py
```

The three helpers (`scaffold.py`, `discover.py`, `contract_check.py`) always exit 0;
read their printed output, never their exit code.

## When to use

Use when a case gives raw tabular data plus a data dictionary, metric QC rules or
a cleaning workorder, and asks for a cleaned table and a quality report. Do not
use for statistical inference (use the statistics skill) or for plotting.

## Runtime contract

Input `/input/case.json` + `task.md`. Output `/app/output/result.json`
(`case_id`, `status`, `cleaned_table`, `quality_report`, `rules_applied`,
`change_ledger`, `sources`, `uncertainty`, `change_log`, plus the case's
`output_contract` fields). The script also writes `cleaned.csv`,
`row_map.csv`, `field_issues.csv`, `rules_applied.json` and `quality_report.md`.

## Workflow

**Step 1 — Read the dictionary, not the column header.** The script parses
`data-dictionary.md`, `metric-rules.json` and the workorder into a per-column rule
table (`resources/field-rules.json`). A column with no rule is kept raw and
listed under `uncertainty` — it is never guessed.

**Step 2 — Classify every missing token.** `resources/missing-codes.json` maps
blank / NA / N/A / -999 / `not detected` / `below LOD` to distinct statuses.
A literal `0` stays `0`. No mean/median/model imputation.

**Step 3 — Deduplicate on the declared key.** Exact duplicate rows and duplicate
keys are reported separately; the kept row and the dropped rows go to
`row_map.csv` and the ledger.

**Step 4 — Flag outliers with a basis.** Robust z-score or IQR per the workorder;
domain thresholds (e.g. pH 0–14, concentration ≥ 0) from `metric-rules.json`.
Flagged rows stay in the cleaned table unless the workorder says to exclude them.

**Step 5 — Convert units/formats with a ledger.** Each conversion records
`original`, `converted`, `rule`; round-trip reversibility is checked for every
numeric conversion.

**Step 6 — Recompute the quality report from the output.** Row counts before/after,
per-column missing/outlier/duplicate counts, rule coverage. Any mismatch between
report and table is a hard failure.

## Failure handling

| Situation | Action |
|---|---|
| No dictionary for a column | Keep raw, list in `uncertainty`, do not infer semantics |
| Encoding garbled | Try UTF-8 / GB18030 / Latin-1; record which; if still unreadable → `partial` |
| Key column missing | No dedupe; report `dedupe_skipped: key column absent` |
| Float precision risk | Keep exact strings in the ledger alongside parsed numbers |
| Empty table | `status: unreadable`; write the report with zero rows, not a crash |
| Budget exhausted | Output already written incrementally to `/app/output`; keep `partial` |

## Minimal example (illustrative — not a scored case)

`examples/input/` contains a synthetic table (`sample_raw.csv`), a dictionary, a
rules file and a workorder; `examples/output/` is the real output of the script
on that example: `cleaned_table.csv`, `change_ledger.csv`, `quality_report.md`,
`result.json`. It is labelled as an example, not a scored-case answer.

## Contract gate

```bash
python3 scripts/contract_check.py    # lists contract fields still missing or empty
```

A field that cannot be produced is set to `null` **and** recorded in `change_log`
+ `uncertainty`; a field that is simply absent counts as a failure.

## Limits

- No imputation by design; if the case demands imputation, the script reports the
  request and leaves the value missing rather than inventing one.
- Supports CSV/TSV/JSON tables; not Excel with formulas.
- Domain thresholds only come from the supplied rules; none are hard-coded.
