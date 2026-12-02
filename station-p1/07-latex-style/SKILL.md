---
name: latex-static-lint
description: "Check a LaTeX project for the errors that would stop it compiling or would silently corrupt cross-references — unclosed environments, unbalanced braces, duplicate or dangling labels, .bib keys that no \\cite resolves, table column counts that do not match the ampersands, missing booktabs rules, unloaded packages, CJK text without ctex — and produce a root-cause-grouped repair plan plus a patched copy. Static only: no TeX distribution needed, and it never claims a successful compile. Trigger on: LaTeX 写作规范, LaTeX 检查, 交叉引用修复, label/ref 检查, 三线表, booktabs, bib 同步, tex 静态检查."
---

## Quick start (do this first)

These three helpers (`scaffold.py`, `discover.py`, `contract_check.py`) always exit 0; read their printed output, never their exit code.



```bash
python3 scripts/scaffold.py        # writes /app/output/result.json skeleton immediately
```

Then follow the workflow below and overwrite the skeleton. If the budget runs out
half-way, the skeleton is already a valid, honestly-labelled partial result —
never leave `/app/output/result.json` missing.

# Static LaTeX lint with root-cause grouping

LaTeX failures are usually reported one at a time by the compiler, at the line
where the symptom surfaces, not where the cause lives. This skill works before
compilation: it parses the source, groups findings by root cause, and gives a
repair order where fixing the first item removes a whole cluster.

## Step 0 — orient before touching anything

```bash
python3 scripts/discover.py    # case.json + material list + output_contract
python3 scripts/scaffold.py    # writes a valid /app/output/result.json immediately
```

`discover.py` prints the real paths; read those files, never infer content from a
file name. `scaffold.py` guarantees a result file exists from the first second.

## Output contract compliance

The case's `output_contract` lists the fields the grader checks. Every field must
be present in `/app/output/result.json`, even when its value is `null`:

- present and correct → the field's normal value;
- not applicable → `null` plus an entry in `uncertainty`;
- could not be produced → `null` plus a `change_log` entry naming the reason.

Never drop a field because it was hard. A missing field is scored as a failure; a
declared-null field with a reason is scored as an honest gap.

## Budget discipline

The runtime gives 64 model requests and 900 seconds per case. Spend them in this
order:

1. `scaffold.py` (seconds) — a valid partial result exists.
2. `discover.py` + reading the materials (~10% of budget).
3. The highest-value work first: the fields the contract names, in contract order.
4. Self-check the result against the contract, rewrite it, and stop.

When ~80% of the budget is gone, stop exploring and write the best complete
result you can. Never spend the last 20% on a new idea.


## When to use

Use when a manuscript in LaTeX must be checked or repaired, when citations and
labels must be synchronised, or when a table/figure must be brought to journal
conventions (booktabs three-line table, caption rules). Not a replacement for a
real compile: it is the pass that makes the compile succeed on the first try.

## Runtime contract

Input `/input/case.json` + `task.md`; the case normally points at a source tree.
Output `/app/output/result.json` and, when asked, `/app/output/patched/` plus a
diff:

```json
{
  "case_id": "...",
  "status": "ok | partial",
  "summary": {"files": 3, "errors": 4, "warnings": 9, "root_causes": 5},
  "findings": [{"rule": "LBL-DUP-01", "severity": "error",
                "locator": {"file": "main.tex", "line": 88, "col": 7},
                "snippet": "\\label{eq:darcy}",
                "why": "the same label is defined twice; \\ref will resolve to the last one",
                "fix": "rename to eq:darcy-2 or delete the duplicate",
                "root_cause": "RC1"}],
  "root_causes": [{"id": "RC1", "symptom": "duplicate label", "findings": ["LBL-DUP-01", "REF-..."]}],
  "repairs": [{"order": 1, "action": "rename/remove duplicate labels", "then": "re-run"}],
  "compile_claim": "static-only; not compiled",
  "change_log": [{"action": "linted", "detail": "3 files", "at": "step 1"}]
}
```

## Workflow

**Step 1 — Expand the project.** `python3 scripts/texlint.py --root /app/work/src`
follows `\input`/`\include`/`\subfile` and fails loudly on a missing file instead
of skipping it.

**Step 2 — Run the rule set.** The linter checks: environment pairing, brace and
math-delimiter balance, duplicate labels, dangling `\ref`/`\eqref`, `.bib` keys
vs `\cite`, table column declarations vs `&` counts, booktabs presence for
three-line tables, package providers for used macros, `hyperref` ordering, CJK
text without `ctex`/`xeCJK`, and template-required elements.

**Step 3 — Read root causes, not the list.** Findings are grouped; fix group by
group in the order printed. A patched tree is written with `--fix --out-dir
/app/output/patched`, and `--json` gives the machine-readable report.

**Step 4 — Close the loop.** After patching, re-run the linter on the patched
tree; a repair that introduces a new finding is not a repair. If the environment
has a TeX distribution, feed the real log with `--log` to compare the static
prediction with the compiler.

**Step 5 — State the claim precisely.** Always report `compile_claim:
"static-only; not compiled"` unless a real compile was run and its log attached.

## Failure handling

| Situation | Action |
|---|---|
| No TeX installed | Static checks only; never claim a successful compile |
| Missing `\input` file | Error with the expected path; do not silently skip |
| `\cite` key absent from .bib | Error, list key and every occurrence |
| Table uses `\hline` instead of booktabs | Warning with a ready-to-paste replacement |
| Patch would change semantics (renaming a public label) | Propose the rename, do not apply silently |
| Binary/encoded files in the tree | Skip with a warning that names the file |

## Minimal example (illustrative, not a scored case)

Input `main.tex` (excerpt):

```latex
\begin{equation}\label{eq:darcy} J = V/At \end{equation}
\begin{equation}\label{eq:darcy} R = 1-C_p/C_f \end{equation}
See Eq.~\ref{eq:reynolds}.
```

Output excerpt:

```json
{"case_id": "demo-tex", "status": "ok",
 "summary": {"files": 1, "errors": 2, "warnings": 0, "root_causes": 2},
 "findings": [
  {"rule": "LBL-DUP-01", "severity": "error", "locator": {"file": "main.tex", "line": 2},
   "why": "label eq:darcy defined twice", "fix": "rename second to eq:mass-balance", "root_cause": "RC1"},
  {"rule": "REF-DANGLING-01", "severity": "error", "locator": {"file": "main.tex", "line": 3},
   "why": "eq:reynolds is never defined", "fix": "define it or point to the intended label", "root_cause": "RC2"}],
 "compile_claim": "static-only; not compiled",
 "change_log": [{"action": "linted", "detail": "1 file", "at": "step 1"}]}
```

## Before you finish — contract gate

```bash
python3 scripts/contract_check.py    # lists every contract field still missing or empty
```

Run it last, fill what it lists, run it again until it prints `VERDICT: complete`.
A contract field that cannot be produced is set to `null` **and** recorded in
`change_log` + `uncertainty`; that counts as an honest gap. A field that is simply
absent counts as a failure.

## Limits

- No compilation, no package installation, no visual layout check.
- Macro expansion is approximate: a label built by a macro may be reported as
  unresolved; the report says so rather than guessing.
- Journal templates are checked only against the spec file provided in
  `resources/` (or the case's own).
