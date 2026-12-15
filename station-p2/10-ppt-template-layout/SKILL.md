---
name: academic-ppt-template-layout
description: "Apply a supplied presentation template faithfully: inherit master, slide layouts and placeholders instead of styling shapes by hand, map content to the template's slots, enforce font/colour/spacing and slide-size rules, fit figures and tables into the real placeholders, and batch-check every slide for overflow, font drift and broken layout inheritance. Trigger on: 学术PPT模板, 模板适配, 母版, 版式继承, 占位符, 版式约束, template layout, master slide, placeholder."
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


# Faithful template application and batch layout checks

Overwriting a template's styles is the most common way a deck stops looking
like the institution's template. This skill never styles shapes by hand: every
slide is created from a real layout of the supplied template, content is mapped
to slots, and the whole deck is checked for overflow and drift.

## Quick start

```bash
python3 scripts/scaffold.py
python3 scripts/discover.py
python3 scripts/apply_template.py --case /input/case.json --out /app/output
python3 scripts/contract_check.py
```

## When to use

Use when a case supplies a template (.pptx) and content to place into it, and
requires the master/layout inheritance to remain real and editable. Not for
free-form slide design.

## Runtime contract

Input `/input/case.json` + `task.md` (template, content/paper, slide size,
slot mapping, `output_contract`). Output `/app/output/deck.pptx` and
`/app/output/result.json` with `case_id`, `status`, `template` (layouts used),
`placeholders` (slot → content mapping), `layout_checks` (overflow, font,
inheritance), `sources`, `uncertainty`, `change_log`.

## Workflow

**Step 1 — Inspect the template.** List layouts, placeholder types and indices,
slide size, theme fonts and colours. Record which layouts can carry title-only,
content, two-content and image-only slides.

**Step 2 — Map content to slots.** Each content block gets a target layout and
placeholder; content that does not fit any slot is reported, not placed in a
text box.

**Step 3 — Apply.** `scripts/apply_template.py` opens the template, adds slides
from real layouts, fills placeholders, and sets per-slot font sizes within the
template's allowed range. No shape-level styling that bypasses the master.

**Step 4 — Fit figures.** Scale images proportionally into the placeholder region
(never stretch); tables use the template's table style.

**Step 5 — Check the whole deck.** `layout_checks`: text overflow estimate,
minimum font size, slides not using template layouts, placeholders left empty,
slide count/size compliance.

## Failure handling

| Situation | Action |
|---|---|
| Needed layout missing | Use the closest layout; record the substitution |
| Text overflows placeholder | Shorten or split; never shrink below the template's min font |
| Image aspect differs | Fit inside placeholder preserving aspect; record crop |
| Placeholder unfilled | Leave empty only when the content genuinely does not exist; record why |
| Template unreadable | `status: unreadable`; no hand-styled fallback |

## Minimal example

`examples/` holds a synthetic case and a tiny template description; running
`apply_template.py` produces a deck and `result.json` (marked example).

## Contract gate

`python3 scripts/contract_check.py` last; fill every contract field.

## Limits

- Rendering to PDF/PNG needs a renderer at runtime; geometry checks work without one.
- Animations and SmartArt are preserved only if the template already has them.
- Custom fonts are referenced by name; missing fonts are reported, not substituted silently.
