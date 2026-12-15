---
name: multistep-data-analysis
description: "Orchestrate a full research data analysis as resumable steps — import, audit, clean, describe, test, visualise, report — keeping one artifact per step so a failed run resumes at the exact step, and every number in the report traces back to a cleaned row and a stated rule. Trigger on: 多步骤数据分析, 数据分析流水线, 断点续跑, 分析报告, resumable analysis, step-by-step data analysis, from raw table to report."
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


# Resumable multi-step analysis with evidence at every step

A single-shot analysis script that produces only a conclusion cannot be reviewed
and cannot be resumed. This skill turns the workflow into named, inspectable
steps whose artifacts live in `/app/work`, so a reviewer can see what happened
at each step and a rerun after a failure starts from the failed step.

## Quick start

```bash
python3 scripts/scaffold.py
python3 scripts/discover.py
python3 scripts/analyze.py --case /input/case.json --work /app/work --out /app/output --resume
python3 scripts/contract_check.py
```

The helpers always exit 0; read their printed output. `analyze.py` exits
0 = ok, 4 = partial, 5 = unreadable, 2 = result not written.

## When to use

Use when a case asks for an end-to-end analysis: raw table → clean → statistics →
chart → written report, possibly with a plan file and checkpoints. Not for a
single test or a single cleaning pass (use the specialised skills).

## Runtime contract

Input `/input/case.json` (+ optional `plan.json`). Work artifacts
`/app/work/00_context.json … 08_qc.json` + `state.json`. Output
`/app/output/result.json`, `report.md`, `cleaned/*.csv`, `figures/*.svg`.

Every step writes its own artifact before the next begins, and `state.json`
records the step reached. No timestamps in artifacts (deterministic reruns; run id
is a content hash).

## Workflow

**Step 1 — Read case + plan.** Resolve material paths from `case.json`; if a plan
is given, follow its steps; otherwise use the default 8-step plan.

**Step 2 — Import and audit.** Read the table(s), report schema, duplicates,
missing tokens, non-numeric values.

**Step 3 — Clean.** Apply declared rules; every changed cell goes to a ledger.

**Step 4 — Describe and test.** n after exclusions, assumptions, test choice,
effect size, CI, multiple-comparison correction.

**Step 5 — Visualise.** Chart type chosen from the data structure; SVG written to
`/app/output/figures/`; values traced back to the cleaned table.

**Step 6 — Report.** Each number in `report.md` carries its step id and source.

**Step 7 — QC and resume.** `08_qc.json` checks step completeness; on a failed
run, `--resume` skips completed steps and continues from the failed one.

## Failure handling

| Situation | Action |
|---|---|
| Missing column / type mismatch | Stop that step with a named error; keep prior artifacts |
| Empty input | `status: unreadable`, no fabricated numbers |
| Step throws midway | Write `state.json` with the failed step; rerun with `--resume` |
| Plan file absent | Default plan; note it in `change_log` |
| Budget near limit | Stop after the last completed step; `status: partial` |

## Minimal example

`examples/input/demo-case.json` + `demo-small.csv` + `plan.example.json`;
`examples/input/bad-case.json` exercises the failure path. Run
`python3 scripts/selftest.py` to execute both.

## Contract gate

`python3 scripts/contract_check.py` last; null + `change_log` + `uncertainty`
for any field that cannot be produced.

## Limits

- The default plan covers tabular data; other sources need a plan file.
- Charts are SVG; raster export is the visualisation skill's job.
- Resume relies on `/app/work/state.json` being preserved between runs.
