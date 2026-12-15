---
name: paper-to-academic-ppt
description: "Turn a research paper into an editable academic presentation: extract the storyline (question, method, evidence, conclusion, limits), design one claim per slide, keep chart/table references and page-level evidence locators, generate an editable .pptx with speaker notes, and check layout overflow and numeric consistency. Trigger on: 论文转PPT, 学术PPT, paper to slides, academic presentation, 组会汇报, 证据映射, 讲稿备注."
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


# Paper to editable academic slides with page-level evidence

A deck is not "paper paragraphs in boxes". This skill builds a slide plan where
every slide carries one claim, the evidence it rests on (figure/table/section +
page), and a speaker note that says how to talk about it — then generates the
deck from that plan and checks it.

## Quick start

```bash
python3 scripts/scaffold.py
python3 scripts/discover.py
python3 scripts/build_deck.py --plan /app/work/deck_plan.json \
    --out /app/output/deck.pptx --result /app/output/result.json
python3 scripts/check_evidence.py --plan /app/work/deck_plan.json --paper /input/paper.pdf
python3 scripts/check_layout.py --deck /app/output/deck.pptx --plan /app/work/deck_plan.json
```

## When to use

Use when a case supplies a paper (PDF/text) and a template, and asks for an
editable deck with notes. Not for writing the paper or for chart design.

## Runtime contract

Input `/input/case.json` + `task.md` (paper, template, page limit, output
contract). Output `/app/output/deck.pptx` (editable, built from real layouts of
the supplied template) and `/app/output/result.json` with `case_id`, `status`,
`deck`, `slides` (claim, bullets, visual ref, evidence locators, notes),
`evidence_check`, `layout_check`, `sources`, `uncertainty`, `change_log`.

## Workflow

**Step 1 — Read the paper.** Title, abstract, sections, figures and tables;
record page/block locators so every slide can point back.

**Step 2 — Storyline.** Question → method → 2–4 key results → discussion →
limits/future. Drop details that do not support the claim; do not copy the
abstract.

**Step 3 — Slide plan.** One claim per slide, ≤5 bullets, each bullet backed by
an evidence locator; speaker notes explain transitions and likely questions.

**Step 4 — Build the deck.** Every slide is created from a real slide layout of
the supplied template so the master, theme, fonts and placeholders stay editable.
`scripts/build_deck.py` does this from the plan.

**Step 5 — Evidence check.** `check_evidence.py` verifies that every number and
figure reference on the slides appears in the paper and maps to the stated
locator.

**Step 6 — Layout check.** `check_layout.py` flags text overflow, font too small,
clipped or stretched images, and slide count over limit.

## Failure handling

| Situation | Action |
|---|---|
| Template missing a needed layout | Use the closest available layout; record it in `change_log` |
| Figure cannot be extracted | Use a placeholder with the figure number and note the gap in `uncertainty` |
| PDF encrypted / unreadable | `status: unreadable`; no invented content |
| More slides than allowed | Merge secondary results; keep the storyline |
| Notes missing | Fill from the evidence locators; never leave empty |

## Minimal example (illustrative — not a scored case)

The plan schema is in `resources/` (`deck-plan.schema.json` if present);
`examples/` shows a tiny plan. Run `build_deck.py` on it to see the expected
`result.json` shape.

## Contract gate

`python3 scripts/contract_check.py` last; fill every contract field.

## Limits

- No OCR: a scanned paper is reported, not summarised.
- Rendered PDF/PNG preview requires a renderer at runtime; if unavailable, the
  layout check reports `render_unavailable` and works on the pptx geometry.
- The deck is editable, but complex animations are out of scope.
