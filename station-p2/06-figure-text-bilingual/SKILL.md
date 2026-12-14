---
name: figure-label-bilingual
description: "Correct figure text labels against a provided correct-text or zh/en/bilingual table, normalise scientific symbols and units (μ, °C, m⁻², sub/superscripts), and lay out the corrected text without overlap or crowding — while leaving every non-target graphic, colour and arrow unchanged. Audits the final labels against the source figure and the plan. Trigger on: 图中文字修正, 中英双语排版, 标签拼写, 科学符号, 单位规范, figure labels, bilingual figure, 文字核对."
---

# Figure label correction and bilingual layout with a before/after audit

Changing figure text is easy; proving that only the intended text changed is not.
This skill produces a label plan, applies it, and then audits the result against
the plan and the before-state.

## Quick start

```bash
python3 scripts/scaffold.py
python3 scripts/discover.py
python3 scripts/run_example.py            # runs the bundled synthetic example end to end
python3 scripts/contract_check.py
```

The helpers always exit 0; read their printed output.

## When to use

Use when a case supplies a figure (or a figure description) with wrong labels
and a table of correct text and language versions (zh / en / bilingual). Not for
redrawing the figure or changing colours, data or layout of non-text elements.

## Runtime contract

Input `/input/case.json` + `task.md` (figure file or description, error labels,
correct text, language version). Output `/app/output/result.json` with `case_id`,
`status`, `label_table`, `audit_report`, `layout`, `invariants`, `sources`,
`uncertainty`, `change_log`, plus the case's `output_contract` fields. Edited
figure files go to `/app/output/` at runtime — not in the Skill package.

## Workflow

**Step 1 — Read the correction source.** Build the label plan from the provided
correct text / bilingual table: `id`, `before`, `provided`, `text` for the target
language version, and the invariants (colours, arrows, non-target labels).

**Step 2 — Normalise symbols and units.** `scripts/sci_symbols.py` scans for μ,
°C, m⁻², sub/superscripts, missing spaces between number and unit, and common
misspellings (`resources/common-misspellings.json`, `units-symbols.json`).

**Step 3 — Plan the layout.** For each label: line wrapping, font size, position
and spacing within the figure area; check no overlap and no clipping
(`resources/typography-rules.json`).

**Step 4 — Apply only the target labels.** Leave every non-target element
unchanged; record the before-state (`before_labels.json`).

**Step 5 — Audit.** `python3 scripts/label_audit.py --plan ... --observed ... --before ... --case ...`
checks: mapping consistency, symbol/unit scan, language version, layout
(em width, font floor, overlap, bounds), and non-target invariance. Exit 0 =
no blocking findings; 1 = blocking findings.

**Step 6 — Report.** `label_table.md` + `audit_report.json` with per-label
before/after/pass.

## Failure handling

| Situation | Action |
|---|---|
| Given text conflicts with the source | Use the given text (it is the spec), record the conflict in `uncertainty` |
| Label too long for its box | Wrap first, reduce to min font size, then move; never overlap graphics |
| Missing symbol glyph in font | Flag `glyph_missing`; propose the Unicode equivalent |
| Wrong language version | Do not silently translate; report the mismatch |
| Non-target element would change | Stop; list the element, do not modify |

## Minimal example

`examples/input/case.example.json`, `figure-description.example.md`,
`examples/work/label_plan.example.json`, `examples/output/audit_report.example.json`
(all marked example). The `.bad.example.json` files show what the audit flags.

## Contract gate

Run `python3 scripts/contract_check.py` last; fill every contract field.

## Limits

- Text layout is planned geometrically; the rendered image must be checked by
  `label_audit.py` after re-rendering.
- No OCR of raster figures: labels must come from the provided description or an
  editable source.
- Bilingual layout assumes zh/en; other language pairs need a mapping table.
