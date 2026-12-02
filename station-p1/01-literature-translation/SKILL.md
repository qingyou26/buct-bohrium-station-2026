---
name: paper-translation-bilingual
description: "Translate a scientific paper (PDF, Markdown or plain text) into Chinese with paragraph-level bilingual alignment, a locked glossary that is enforced across the whole document, and a QC pass that proves numbers, units, formulas, citation markers and negation/qualifier scope survived translation. Trigger on: 文献翻译, 翻译这篇论文, translate this paper, bilingual alignment, 术语一致性, 长文分段翻译, 译文核验, 中英对照, 逐段翻译."
---

## Quick start (do this first)

These three helpers (`scaffold.py`, `discover.py`, `contract_check.py`) always exit 0; read their printed output, never their exit code.



```bash
python3 scripts/scaffold.py        # writes /app/output/result.json skeleton immediately
```

Then follow the workflow below and overwrite the skeleton. If the budget runs out
half-way, the skeleton is already a valid, honestly-labelled partial result —
never leave `/app/output/result.json` missing.

# Paper translation with locked glossary and paragraph-level evidence

Most "translate this paper" attempts fail in four specific ways, and this skill
is built around preventing each one:

1. **Terminology drifts.** The same term gets three Chinese renderings across
   abstract, body and figure caption. → Fix: a glossary is extracted *first*,
   frozen, and every paragraph is translated against it; a QC pass re-scans the
   finished translation for any rendering that is not the locked one.
2. **Paragraphs go missing.** Long PDFs split across pages and columns lose or
   duplicate paragraphs. → Fix: segmentation happens before translation and the
   segment count is asserted at the end (`segments_in == segments_out`).
3. **Facts drift.** Numbers, units, formulas, citation markers, negation and
   qualifier scope get silently rewritten. → Fix: these are enumerated from the
   source and re-checked in the target, per segment.
4. **Nothing can be checked.** "Looks fine" is not evidence. → Fix: every
   translated segment carries `source_locator` (page/paragraph/block) and
   `method_note` (why this rendering), and unreadable or uncertain spans are
   marked `missing`/`uncertain` rather than guessed.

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

Use when the user asks to translate a research paper or a section of one, or to
produce a bilingual (source/target) side-by-side version, or to check the
fidelity of an existing translation. Do not use for literary translation, for
subtitle translation, or when the target is not a research document.

## Runtime contract

The evaluation harness provides:

- `/input/case.json` — the case descriptor (case id, material paths, direction,
  optional glossary or style constraints, and the `output_contract`).
- `task.md` — the case instructions.

You produce:

- `/app/output/result.json` — the structured result, always with `case_id`,
  `status`, `translation`, `glossary`, `qc`, `sources`, `uncertainty`,
  `change_log`.
- `/app/work/` — intermediate artifacts (segments, glossary draft, QC logs).
  Keep them; they are the evidence trail.
- Any rendered preview (PDF/PNG) only if the case asks for a document artifact.

Read the real files. Never infer content from a file name or a label. If a field
named in `output_contract` is absent from the result, the case fails.

## Output schema (`/app/output/result.json`)

```json
{
  "case_id": "<from case.json>",
  "status": "ok | partial | unreadable | refused",
  "direction": "en->zh | zh->en | other",
  "translation": [
    {
      "segment_id": "p001-s003",
      "source_locator": {"page": 7, "section": "3.2", "block": "p07-b012", "paragraph": 3},
      "source": "<verbatim source sentence(s)>",
      "target": "<translation>",
      "method_note": "<why this rendering, e.g. locked term + passive kept>",
      "flags": []
    }
  ],
  "glossary": [
    {"source_term": "lyophilized", "target_term": "冷冻干燥", "locked": true,
     "occurrences": 4, "evidence": ["p001-s003", "p002-s001"]}
  ],
  "qc": {
    "segments_in": 0, "segments_out": 0,
    "numbers_preserved": "n/n", "units_preserved": "n/n",
    "formulas_preserved": "n/n", "citation_markers_preserved": "n/n",
    "negation_preserved": "n/n", "glossary_consistency": "n/n",
    "failures": []
  },
  "sources": [{"segment_id": "p001-s003", "page": 7, "quote": "<short verbatim anchor>"}],
  "uncertainty": [{"segment_id": "p004-s002", "reason": "formula glyph unavailable", "needs": "human check"}],
  "change_log": [{"action": "glossary_locked", "detail": "8 terms", "at": "step 3"}]
}
```

`status` semantics: `ok` = every segment translated and QC clean; `partial` =
some segments missing/unreadable, listed in `uncertainty`; `unreadable` = no text
layer and no OCR available; `refused` = the case is not a translation task.

## Workflow

**Step 1 — Read the case, not the label.**
Open `/input/case.json`, then every path it names. Record material type
(PDF text layer / scanned PDF / Markdown / plain text), page count, language.
If the PDF has no text layer, say so immediately: `status: partial` with
`uncertainty[].reason = "no text layer; OCR unavailable"`. Do not invent text.

**Step 2 — Segment before translating.**
Split by section, then by paragraph, then by sentence. Assign stable ids
`p<page>-s<n>` and keep `source_locator` for each. Assert the count before
moving on: `len(segments) == expected_paragraphs`. Never merge two paragraphs
"because they are short"; never split a paragraph across two segments unless a
page break forces it (then mark `flags: ["page_break"]`).

**Step 3 — Extract and freeze the glossary.**
Collect domain terms (noun phrases, methods, instrument names, abbreviations,
quantity names). For each, choose exactly **one** Chinese rendering and record
the rejected alternatives. Freeze the table to `/app/work/glossary.json` before
translating anything. A term added later must be back-filled into every earlier
segment — that is what `change_log` is for.

**Step 4 — Translate segment by segment, carrying context.**
For each segment pass: the segment, the previous segment's target (context), the
locked glossary, and the case's style constraint. Protect these tokens verbatim:
numbers, units, formulas, citation markers (`[12]`, `(Smith 2019)`), figure/table
numbers, chemical names and gene symbols. Keep negation and qualifier scope
("only", "except", "not necessarily") attached to the same element as the source.

**Step 5 — QC every segment.**
Run `python3 scripts/qc.py --source segments.json --target result.json`. It
checks, per segment: numeral set equality, unit pairs, formula strings, citation
markers, negation tokens, glossary consistency (single rendering per term), and
segment count equality. Any failure goes into `qc.failures` with the segment id.
Do not delete a failing segment to make QC pass — mark it `uncertain`.

**Step 6 — Assemble and self-check.**
Write `result.json` with all contract fields. Re-read it against
`resources/result.schema.json`. Then answer three questions in `change_log`:
what was translated, what could not be, and where a human should look first.

## Failure handling

| Situation | Action |
|---|---|
| PDF without text layer | `status: partial`; list every page as `unreadable_page`; no guessing; propose OCR as the human next step |
| Formula rendered as an image | Keep the formula number and position; mark the formula body `uncertain` with the page/box |
| Citation marker unrecoverable | Keep the marker placeholder `[?]` and list it in `uncertainty` |
| Source language mixed (EN + ZH) | Translate only the non-target-language spans; log the decision |
| Term has no settled Chinese rendering | Use the most common rendering, mark `locked: false`, and list it in `uncertainty` |
| Runtime budget exhausted | Write the partial result immediately; `status: partial`; never leave an empty output |

## Minimal example (illustrative — not a scored case)

Input `/input/case.json`:

```json
{"case_id": "demo-001", "material": "demo/paper.pdf", "direction": "en->zh",
 "output_contract": ["case_id", "status", "translation", "glossary", "qc", "sources", "uncertainty", "change_log"]}
```

Output excerpt:

```json
{"case_id": "demo-001", "status": "ok",
 "translation": [{"segment_id": "p01-s01",
   "source_locator": {"page": 1, "section": "2.1", "paragraph": 1},
   "source": "Samples were lyophilized for 48 h.",
   "target": "样品经冷冻干燥 48 h。",
   "method_note": "被动语态改为受事主语句，术语 lyophilized→冷冻干燥（锁定）",
   "flags": []}],
 "glossary": [{"source_term": "lyophilized", "target_term": "冷冻干燥", "locked": true, "occurrences": 1, "evidence": ["p01-s01"]}],
 "qc": {"segments_in": 1, "segments_out": 1, "numbers_preserved": "1/1", "units_preserved": "1/1",
        "formulas_preserved": "0/0", "citation_markers_preserved": "0/0", "negation_preserved": "0/0",
        "glossary_consistency": "1/1", "failures": []},
 "sources": [{"segment_id": "p01-s01", "page": 1, "quote": "lyophilized for 48 h"}],
 "uncertainty": [], "change_log": [{"action": "glossary_locked", "detail": "1 term", "at": "step 3"}]}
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

- No OCR: scanned pages are reported, not translated.
- Glossary covers terms present in the source; a term the case never uses is not
  invented.
- The QC script checks preservation, not literary quality; read the `method_note`
  fields for rendering decisions.
- Long documents may need several passes; the skill is resumable from
  `/app/work/segments.json`.
