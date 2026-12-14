---
name: academic-ppt-generate-edit
description: "Generate and iteratively edit an academic presentation from a paper and a template: one claim per slide, slide roles, speaker notes, chart/figure insertion with source locators, targeted page edits that do not disturb the master or other slides, and export checks. Trigger on: 学术PPT生成, 修改PPT, 编辑演示稿, 页级主张, 讲稿备注, edit a slide deck, academic slides."
---

# Academic slide generation and targeted page editing

Most deck generators can build a deck once; they cannot edit page 7 without
breaking the master and slides 1–6. This skill keeps a slide plan as the single
source of truth, so generation and editing are the same operation.

## Quick start

```bash
python3 scripts/scaffold.py
python3 scripts/discover.py
python3 scripts/build_deck.py --case /input/case.json --out /app/output
python3 scripts/contract_check.py
```

## When to use

Use when a case supplies a paper plus a template and asks for an editable deck,
possibly with follow-up edit requests on specific slides. Not for paper reading
only or for designing charts.

## Runtime contract

Input `/input/case.json` + `task.md` (paper, template, page limit, optional
slide plan / edit requests, `output_contract`). Output `/app/output/deck.pptx`
and `/app/output/result.json` with `case_id`, `status`, `slides` (role, claim,
bullets, visual, evidence locators, notes), `edits`, `checks`, `sources`,
`uncertainty`, `change_log`.

## Workflow

**Step 1 — Plan.** Extract the storyline: question → method → results →
discussion → limitations. One claim per slide, ≤5 bullets, each bullet has an
evidence locator.

**Step 2 — Generate.** `scripts/build_deck.py` builds slides from the supplied
template's real layouts so master/theme/fonts/footers stay editable; notes are
written per slide.

**Step 3 — Edit.** An edit request names a slide and what changes; the plan is
updated, the deck rebuilt from the plan, and unrelated slides are diffed to prove
they did not change.

**Step 4 — Check.** Slide count ≤ limit, text not overflowing, numbers and
figure references match the paper, notes present, exportable.

## Failure handling

| Situation | Action |
|---|---|
| Template lacks a needed layout | Use the closest layout and record it |
| Slide text would overflow | Shorten bullets or split the slide; never shrink below min font |
| Figure missing | Placeholder + figure number + uncertainty entry |
| Edit request unclear | Apply the literal change, record interpretation in `change_log` |

## Minimal example

`examples/` holds a tiny synthetic case and plan; `build_deck.py --case ...`
produces a two-slide deck (marked example).

## Contract gate

`python3 scripts/contract_check.py` last; fill every contract field.

## Limits

- Rendering to PDF/PNG requires a renderer at runtime; the check falls back to
  geometry when unavailable.
- Complex animations are out of scope.
- Only the supplied template's layouts are used.
