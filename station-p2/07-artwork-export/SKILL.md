---
name: artwork-export-preflight
description: "Export a scientific figure to TIFF, PDF or EPS exactly to the technical requirements (physical size, dpi, colour mode, compression, line width, file size) and then measure the real output file: readability, renderability, embedded fonts, vector content, glyph coverage and edge clipping — writing preflight.json with required / measured / pass per indicator and an all_pass summary. Trigger on: 规范导出, 科研图导出, TIFF, PDF, EPS, preflight, 导出检查, figure export check, dpi, 颜色模式."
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


# Requirements-driven figure export with a measured preflight report

An export that "looks fine in the preview" is not an export. This skill turns the
technical requirements into a contract, exports to it, and then reads back the
actual file it produced — the report is measurements, not claims.

## Quick start (do this first)

```bash
python3 scripts/discover.py        # the real input paths and output_contract
python3 -c "import matplotlib, PIL; print('deps ok')"   # verify the runtime has the deps
python3 scripts/export_artwork.py <requirements.json> <figure_script.py> <output_dir>
```

The platform calls the entry point with exactly three positional arguments:
`export_artwork.py <要求.json> <作图脚本.py> <输出目录>`. Use the real paths
discovered from `/input` — never literal `<...>` placeholders.

## Runtime dependencies and how to handle them

`matplotlib` (the figure script imports it) and `Pillow` (TIFF/measurement) are
required. If the interpreter lacks them, install them first:

```bash
python3 -m pip install matplotlib pillow
```

If no interpreter on the machine has matplotlib, say so in the report and do not
claim a successful export. The figure script must expose `make_figure()` returning
a matplotlib `Figure`; the exporter calls it and never edits the figure's content.

## When to use

Use when a case provides a figure script plus technical requirements and asks for
an exported TIFF/PDF/EPS with a preflight report. Not for designing the figure
itself.

## Runtime contract

- Inputs: requirements JSON (format, physical size, dpi, colour mode, compression,
  line width, max file size, font rules), the figure script, and an output dir.
- Output: `<output_dir>/<file_name>` (real exported file) and
  `<output_dir>/preflight.json`.
- `preflight.json` must contain per indicator `required`, `measured`, `pass`,
  plus a top-level `all_pass`. The measurements must come from reading the
  generated file, not from the export call's return value.

## Workflow

**Step 1 — Read the case.** Open `/input/case.json`, locate the requirements JSON,
the figure script and the output directory from its fields (`requirements`,
`figure_script`, `output_dir`, or `materials`). If a field is missing, look for
obvious files in `/input` (e.g. `*.json`, `*figure*.py`) and record the choice.

**Step 2 — Parse the requirements.** Unknown keys are kept and reported as
`unverified`, never ignored silently. Both British and American spellings and
nested `requirements` objects are handled by the normaliser.

**Step 3 — Build the figure.** Execute the provided script in-process; catch its
exceptions and report them in the preflight (do not crash without a report).

**Step 4 — Export to spec.** Apply physical size and dpi, set the backend
(`Agg` for raster, pdf/eps backend for vector), font embedding, colour mode,
compression. Export to the exact `file_name` in the output directory.

**Step 5 — Measure the real file.** Re-open the written file: readable,
dimensions/px ↔ physical size at dpi, colour mode, compression (TIFF), embedded
fonts and text extraction (PDF/EPS), vector vs raster content, line width where
recoverable, file size, and edge/clipping heuristics.

**Step 6 — Write preflight.json.** Per indicator `required`, `measured`, `pass`;
`all_pass` is the AND of the indicators that could be measured. An indicator that
could not be measured is `measured: null`, `pass: null`, listed in `unverified` —
not marked pass.

**Step 7 — Check the result and retry.** Print the summary line
(`{"all_pass": ..., "checks": N, "failed": [...]}`). If a fixable indicator fails
(dpi below required, wrong colour mode, name/extension mismatch), adjust the
export in the script and rerun; record each attempt in `attempts`.

**Step 8 — Confirm the deliverables exist.** `<output_dir>` must contain the
exported figure named by `file_name` and `preflight.json`. If one is missing,
report `status: partial` with the reason.

## Failure handling

| Situation | Action |
|---|---|
| Figure script raises | Report the traceback in preflight; still write the JSON |
| matplotlib / Pillow missing | Install with pip, or report unavailable; no fake success |
| Format unsupported by the available library | Say so; `measured: null, pass: null` for affected indicators |
| File unreadable after export | `readable: false`; all dependent indicators fail |
| Requirement key unknown | Keep in `unverified`; never guess |
| Time budget exhausted | Write the preflight for whatever was measured; mark `partial` |

## Minimal example (illustrative — not a scored case)

`examples/input/requirements.example.json` + `examples/input/figure_script.example.py`
are synthetic. Running the entry point produces `figure1.tiff` and `preflight.json`
with 10 indicators, all pass (example only). A failing example:

```json
{"all_pass": false,
 "checks": [
   {"id": "dpi", "required": 300, "measured": {"dpi": 150}, "pass": false},
   {"id": "color_mode", "required": "CMYK", "measured": {"mode": "RGB"}, "pass": false}]}
```

## Contract gate

`python3 scripts/contract_check.py` is advisory here; the platform's own check is
`preflight.json` with `required`/`measured`/`pass` and `all_pass`.

## Limits

- EPS/PDF font embedding is checked structurally; a full renderer is not bundled.
- Line width is recoverable only from the producing figure; the preflight says
  `null` rather than guessing.
- Clipping detection is heuristic (text bbox vs canvas); visual review still needed.
