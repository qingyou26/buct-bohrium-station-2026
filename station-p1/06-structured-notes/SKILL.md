---
name: structured-paper-notes
description: "Turn a paper into a section-by-section structured reading note where every filled field is anchored to a verbatim quote from a paragraph the note cites, missing fields carry a gap code instead of filler, and the section order follows the paper. Trigger on: 结构化阅读笔记, 论文总结, 一页纸笔记, 按章节记笔记, 字段锚点, 阅读笔记核验, structured reading note."
---

## Quick start (do this first)

These three helpers (`scaffold.py`, `discover.py`, `contract_check.py`) always exit 0; read their printed output, never their exit code.



```bash
python3 scripts/scaffold.py        # writes /app/output/result.json skeleton immediately
```

Then follow the workflow below and overwrite the skeleton. If the budget runs out
half-way, the skeleton is already a valid, honestly-labelled partial result —
never leave `/app/output/result.json` missing.

# Structured reading notes with anchors that survive checking

Most "summarise this paper" output is unfalsifiable: the summary is plausible, but
no sentence can be traced to a paragraph. This skill makes every field of the note
either **anchored** (paragraph id + verbatim quote that really occurs there) or
**explicitly empty with a gap code**. A note that cannot be checked is treated as
not written.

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

Use when the task asks for a structured summary of a paper — research question,
method, results, limitations, conclusion — especially when the note must be
reviewable. Do not use for free-form literature essays or for extracting a
knowledge graph (use a graph skill).

## Runtime contract

Input `/input/case.json` + `task.md`; output `/app/output/result.json`:

```json
{
  "case_id": "...",
  "status": "ok | partial | unreadable",
  "paper": {"file": "paper.pdf", "sections_found": 6, "sections_expected": 6},
  "index": {"paragraphs": 42, "anchor_ids": ["p3-p07", "p3-p08"]},
  "note": {
    "question":  {"text": "...", "anchor": "p1-p01", "quote": "verbatim ..."},
    "method":    {"text": "...", "anchor": "p2-p03", "quote": "..."},
    "results":   [{"text": "...", "value": "98.6%", "anchor": "p4-p02", "quote": "..."}],
    "limitations": [{"text": "...", "anchor": "p9-p01", "quote": "..."}],
    "conclusion": {"text": "...", "anchor": "p10-p01", "quote": "..."}
  },
  "gaps": [{"field": "sample_size", "code": "NOT_REPORTED", "detail": "no n given in §2"}],
  "qc": {"anchors_resolved": "9/9", "quotes_verbatim": "9/9",
         "numbers_traced": "5/5", "fields_filled": "9/9"},
  "change_log": [{"action": "indexed", "detail": "42 paragraphs", "at": "step 1"}]
}
```

## Workflow

**Step 1 — Index the paper, not the summary.**
`python3 scripts/segment_paper.py --input <paper> --out /app/work/index.json`
produces paragraph ids in reading order, each with its page and text. This index
is the only thing a note may cite; if a paragraph is missing, the note says so.

**Step 2 — Fill fields from the index only.** For each field (question, method,
results, limitations, conclusion) pick the paragraph that states it, copy a short
verbatim quote, then write the note text. Numbers in the note must appear in the
anchored paragraph.

**Step 3 — Use gap codes, not filler.** If a field is not reported, write
`NOT_REPORTED` / `UNCLEAR` / `CONFLICT` (see `resources/gap_codes.json`) and leave
the text empty. Never write "the paper does not clearly state, but..." — that is a
guess dressed as a note.

**Step 4 — Check.**
`python3 scripts/notes_qc.py --index /app/work/index.json --result /app/output/result.json --json /app/work/qc.json`.
Hard checks: every anchor exists; every quote is a verbatim substring of that
paragraph; every number in a field occurs in an anchored paragraph; every filled
field has an anchor; section order follows the paper; no body section silently
skipped.

**Step 5 — Report coverage.**
`python3 scripts/metrics.py` turns the QC report into coverage numbers usable as
a before/after comparison (fields anchored, sections covered, gaps declared).

## Failure handling

| Situation | Action |
|---|---|
| PDF has no text layer | `status: unreadable`; list pages; no note text |
| Paper has no explicit limitations section | `limitations[].code = NOT_REPORTED`, not an invented limitation |
| Numbers differ between abstract and body | Note both, flag `CONFLICT` with both anchors |
| Section headings missing | Fall back to paragraph clustering, say so in `change_log` |
| Note field longer than the quote supports | Shorten the note, never lengthen the quote |

## Minimal example (illustrative, not a scored case)

```json
{"case_id": "demo-note", "status": "ok",
 "paper": {"file": "demo.md", "sections_found": 3, "sections_expected": 3},
 "index": {"paragraphs": 6, "anchor_ids": ["p1-p01"]},
 "note": {"question": {"text": "Can PDA coating raise rejection without losing flux?",
                       "anchor": "p1-p01", "quote": "we ask whether ..."},
          "method": {"text": "PES membranes coated for 2-12 h", "anchor": "p1-p02",
                     "quote": "membranes were immersed for 2, 4, 6 h"}},
 "gaps": [{"field": "sample_size", "code": "NOT_REPORTED"}],
 "qc": {"anchors_resolved": "2/2", "quotes_verbatim": "2/2", "numbers_traced": "1/1", "fields_filled": "2/2"},
 "change_log": [{"action": "indexed", "detail": "6 paragraphs", "at": "step 1"}]}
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

- No OCR: scanned papers are reported as unreadable.
- The checker proves the quote exists and the number is present; it cannot judge
  whether the note text interprets the paragraph correctly — that stays human.
- Table/figure content is indexed only when the source has a text layer for it.
