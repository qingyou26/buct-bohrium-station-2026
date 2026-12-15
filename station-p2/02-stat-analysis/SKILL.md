---
name: statistical-analysis-interpretation
description: "Run an evidence-preserving statistical analysis on research data: audit missing/duplicate/outlier rows before computing n, check normality and variance homogeneity, choose the test that matches the design (two-group t / Mann-Whitney, multi-group ANOVA / Kruskal-Wallis), report effect size and confidence interval with every p value, correct for multiple comparisons, and write an interpretation that does not overstate the result. Trigger on: 统计分析, 假设检验, 正态性检验, 方差齐性, 效应量, 置信区间, p值, statistical analysis, choose a test, interpret results."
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


# Statistical analysis that reports n, assumptions, effect size and CI together

Most statistical failures are not arithmetic errors; they are reporting failures.
This skill makes each one visible and checkable.

## Quick start

```bash
python3 scripts/scaffold.py
python3 scripts/discover.py
python3 scripts/analyze.py --case /input/case.json
python3 scripts/contract_check.py
```

The three helpers always exit 0; read their printed output.

## When to use

Use when a case gives measured data and asks whether groups differ, how large the
difference is and how certain it is. Not for experimental design, sample-size
planning, or pure data cleaning.

## Runtime contract

Input `/input/case.json` + `task.md` (case may point at CSV/TSV/JSON/SQLite and
an analysis spec). Output `/app/output/result.json` with `case_id`, `status`,
`audit`, `descriptive`, `assumptions`, `test`, `effect_size`, `ci95`,
`multiple_comparison`, `interpretation`, `sources`, `uncertainty`, `change_log`,
plus the case's `output_contract` fields. `report.md` is generated alongside.

## Workflow

**Step 1 — Audit before computing.** Load with encoding fallback; report rows,
duplicate rows/keys, missing per column, non-numeric tokens, unit notes. Every
row excluded from the analysis is counted and named (`audit`). This is where the
sample size comes from — never from the raw row count.

**Step 2 — Describe.** mean, SD, median, IQR, n per group; state the unit.

**Step 3 — Check assumptions.** Shapiro-Wilk (n ≤ 5000) or D'Agostino for
normality; Levene for variance homogeneity; for small n report the test's power
limitation. The chosen test is written with its premise.

**Step 4 — Choose the test that matches the design.** two groups → Welch t-test
(or Mann-Whitney if normality fails) ; three or more → one-way ANOVA (or
Kruskal-Wallis); paired → paired t / Wilcoxon; continuous×continuous → Pearson /
Spearman. The decision and the reason go into `test.selection_basis`.

**Step 5 — Report effect size and CI with p.** Cohen's d (or rank-biserial),
eta²/omega², 95% CI for the difference. p alone is never a conclusion.

**Step 6 — Correct multiple comparisons.** Bonferroni / Holm / FDR when more than
one comparison is made; record the method and the adjusted p.

**Step 7 — Interpret carefully.** "p = 0.04" → "a difference was observed
(x, 95% CI …); the effect is small and the study is observational" — never
"proves". `interpretation` carries the limitation sentence.

**Step 8 — Self-check the example.** `python3 scripts/selftest.py` runs the
two-group and three-group synthetic examples and asserts the reported numbers
and gates.

## Failure handling

| Situation | Action |
|---|---|
| n < 3 per group | Report descriptive only; mark test as not run, `uncertainty` |
| Zero variance in a group | t-test not valid → report and fall back to rank test with warning |
| Missing rate > 40% | Listwise deletion reported; flag `high_missing`, mark `partial` |
| Field unit unknown | Do not silently convert; list in `uncertainty` |
| SQLite unreadable | `status: partial`, name the file and error |
| Budget exhausted | `result.json` written incrementally; keep the last complete step |

## Minimal example (illustrative — not a scored case)

`examples/input/demo-two-group.csv` and `demo-case-two-group.json` plus
`examples/output/result.two-group.example.json` (marked example). A synthetic
three-group case with a non-normal group demonstrates the Kruskal-Wallis branch.

## Contract gate

Run `python3 scripts/contract_check.py` last; fill every contract field; a field
that cannot be produced is `null` + `change_log` + `uncertainty`.

## Limits

- Assumption checks are reported, not enforced: the user sees when a parametric
  test was chosen despite a failed assumption.
- No Bayesian or mixed-effects models in the shipped script.
- Pseudo-replication is detected only when a subject/replicate column is declared.
