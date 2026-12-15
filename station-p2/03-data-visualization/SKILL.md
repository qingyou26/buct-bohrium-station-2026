---
name: research-data-visualization
description: "Turn a research data table into a publication-ready figure: choose the right chart type from the data structure (distribution, comparison, trend, composition, correlation), map data to encodings honestly (axes, colour-blind-safe palette, error bars labelled SD/SE/CI, units, caption), export the figure plus the plotting code, and check that every plotted value traces back to the source table. Trigger on: 科研数据可视化, 画图, 图表类型选择, 误差线, 图注, 色盲友好, research data visualization, chart selection, plot this data."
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


# Research data visualisation from data structure to a traceable figure

A figure is a claim about data. This skill picks the chart type from the data
structure and analysis purpose, keeps every visual element traceable to a source
column, and refuses to draw an unsupported encoding.

## Quick start

```bash
python3 scripts/scaffold.py
python3 scripts/discover.py
python3 scripts/plot.py --case /input/case.json --out /app/output
python3 scripts/contract_check.py
```

The three helpers always exit 0; read their printed output. `plot.py` needs
matplotlib and numpy (already installed).

## When to use

Use when a case supplies tabular data and asks for a chart with code and caption.
Not for statistical inference (use the statistics skill) or for design of the
figure layout in a paper.

## Runtime contract

Input `/input/case.json` + `task.md` (data file, optional analysis spec). Output
`/app/output/result.json` with `case_id`, `status`, `figure` (path, chart type,
encoding), `data_checks`, `caption`, `code_path`, `sources`, `uncertainty`,
`change_log`, plus the case's `output_contract` fields. The figure files
(`figure.png` / `figure.pdf`) and the plotting script are written to
`/app/output/`.

## Workflow

**Step 1 — Read the data and the data dictionary.** Detect column types,
missing tokens and units; a column whose semantic is unknown goes to
`uncertainty`, not to an axis.

**Step 2 — Choose the chart type from a decision table.** Distribution → histogram
or box; two-group comparison → bar with mean±SD or box with points; time trend →
line; composition → stacked bar (not 3D pie); correlation → scatter with a stated
correlation. The decision and the reason are recorded in `encoding.chart_type_basis`.

**Step 3 — Encode honestly.** Axis starts at zero for bar charts; log axis only
when declared; colour palette checked for grayscale and colour-vision deficiency;
error bars labelled SD/SE/95% CI; units on every axis; caption states n.

**Step 4 — Plot and export.** `plot.py` writes PNG (≥300 dpi) and PDF, and saves
the exact plotting code to `/app/output/plot_code.py` for reproducibility.

**Step 5 — Traceability check.** Every plotted summary (mean, count, correlation)
is recomputed from the source data and compared with the figure's numbers; any
mismatch is a failure, not a warning.

## Failure handling

| Situation | Action |
|---|---|
| Month/date strings or non-numeric columns | Numeric conversion only when apparent; else `partial` |
| Fewer than 2 points for a trend | Do not draw a line; report insufficient data |
| Too many categories for one chart | Facet or top-N; record the choice |
| Missing values | Plot what exists; state n per group; never fill with zero |
| Font lacks CJK glyphs | Use a known CJK font if present; otherwise report and avoid CJK labels |
| Export fails | Keep the code and data report; `status: partial` |

## Minimal example (illustrative — not a scored case)

`examples/input/demo.csv` + `cases.example.json` are synthetic. Running
`plot.py --case examples/input/cases.example.json --out examples/output` produces
a PNG/PDF, the plotting code and `result.json` (all marked as example).

## Contract gate

`python3 scripts/contract_check.py` last; fill every contract field.

## Limits

- Chart-type choice covers the common scientific cases; an unusual chart needs a
  custom `encoding` spec in the case.
- Rendering depends on the matplotlib font set available at runtime.
- Statistical annotations are drawn only from values supplied by the data or a
  paired statistics result; this skill does not run hypothesis tests itself.
