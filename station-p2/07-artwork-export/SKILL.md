---
name: artwork-export-preflight
description: "Export a scientific figure to TIFF, PDF or EPS exactly to the technical requirements (physical size, dpi, colour mode, compression, line width, file size) and then measure the real output file: readability, renderability, embedded fonts, vector content, glyph coverage and edge clipping — writing preflight.json with required / measured / pass per indicator and an all_pass summary. Trigger on: 规范导出, 科研图导出, TIFF, PDF, EPS, preflight, 导出检查, figure export check, dpi, 颜色模式."
---

# Requirements-driven figure export with a measured preflight report

An export that "looks fine in the preview" is not an export. This skill turns
the technical requirements into a contract, exports to it, and then reads back
the actual file it produced — the report is measurements, not claims.

## Quick start

The platform calls the entry point directly:

```bash
python3 scripts/export_artwork.py <requirements.json> <figure_script.py> <output_dir>
```

The figure script must expose `make_figure()` returning a matplotlib `Figure`
(a PIL image is accepted as a fallback for TIFF/PDF only). The script exports
the file named by `file_name` in the requirements and writes
`<output_dir>/preflight.json`.

## When to use

Use when a case provides a figure script plus technical requirements and asks
for an exported TIFF/PDF/EPS with a preflight report. Not for designing the
figure itself.

## Runtime contract

- Inputs: requirements JSON (format, physical size, dpi, colour mode,
  compression, line width, max file size, font rules), the figure script, and an
  output directory.
- Output: `<output_dir>/<file_name>` (real exported file) and
  `<output_dir>/preflight.json`.
- `preflight.json` must contain, per indicator: `required`, `measured`, `pass`,
  plus a top-level `all_pass`.

## Workflow

**Step 1 — Parse the requirements.** Unknown keys are kept and reported as
`unverified`, never ignored silently.

**Step 2 — Build the figure.** Execute the provided script in-process; catch its
exceptions and report them in the preflight (do not crash without a report).

**Step 3 — Export to spec.** Apply physical size and dpi, set the backend
(`Agg` for raster, pdf/eps backend for vector), font embedding, colour mode,
compression. Export to the exact `file_name`.

**Step 4 — Measure the real file.** Re-open the written file: readable,
dimensions/px ↔ physical size at dpi, colour mode, compression (TIFF), embedded
fonts and text extraction (PDF/EPS), vector vs raster content, line width where
recoverable, file size, and edge/clipping heuristics.

**Step 5 — Write preflight.json.** Per indicator `required`, `measured`, `pass`;
`all_pass` is the AND of the indicators that could be measured. An indicator that
could not be measured is `measured: null`, `pass: null`, and listed in
`unverified` — not marked pass.

**Step 6 — Re-export if a fixable indicator fails** (e.g. dpi below required,
wrong colour mode), then re-measure. Record each attempt in `attempts`.

## Failure handling

| Situation | Action |
|---|---|
| Figure script raises | Report the traceback in preflight; still write the JSON |
| Format unsupported by the available library | Say so; `measured: null, pass: null` for affected indicators |
| File unreadable after export | `readable: false`; all dependent indicators fail |
| Requirement key unknown | Keep in `unverified`; never guess |
| Time budget exhausted | Write the preflight for whatever was measured; mark `partial` |

## Minimal example (illustrative — not a scored case)

```json
{"all_pass": false,
 "indicators": {
   "format": {"required": "TIFF", "measured": "TIFF", "pass": true},
   "dpi": {"required": 300, "measured": 150, "pass": false},
   "colour_mode": {"required": "CMYK", "measured": "RGB", "pass": false}},
 "unverified": ["line_width"]}
```

## Contract gate

`python3 scripts/contract_check.py` is advisory here; the platform's own check is
`preflight.json` with `required`/`measured`/`pass` and `all_pass`.

## Limits

- EPS/PDF font embedding is checked structurally; a full renderer is not bundled.
- Line width is recoverable only from the producing figure; the preflight says
  `null` rather than guessing.
- Clipping detection is heuristic (text bbox vs canvas); visual review still needed.
