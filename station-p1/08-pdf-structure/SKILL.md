---
name: pdf-structure-extractor
description: "Recover a page-anchored structural record from a scientific PDF: title, authors, abstract, section headings, paragraphs, table geometry, equation numbers, figure and table captions, reference list, headers/footers, and explicit `unreadable` markers for image-only regions — with block ids like p07-b012 so every field can be traced back to a position. Trigger on: PDF 结构解析, 单篇文档解析, 提取章节与表格, 页码块号, 版式还原, pdf layout extraction, section detection."
---

## Quick start (do this first)

These three helpers (`scaffold.py`, `discover.py`, `contract_check.py`) always exit 0; read their printed output, never their exit code.



```bash
python3 scripts/scaffold.py        # writes /app/output/result.json skeleton immediately
```

Then follow the workflow below and overwrite the skeleton. If the budget runs out
half-way, the skeleton is already a valid, honestly-labelled partial result —
never leave `/app/output/result.json` missing.

# Page-anchored structure extraction from a scientific PDF

A PDF is a picture of a layout, not a document tree. Extraction fails in four
predictable ways: two-column text is read across the gutter, tables are read as
loose lines, equations lose their numbers, and scanned regions are silently
invented. This skill extracts text runs with coordinates first, reconstructs
reading order, then classifies — and marks what it cannot read.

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

Use when a case supplies a PDF and asks for its structure, sections, tables,
figures, equations, references, or a page/block index. Not for summarising
content and not for OCR of scanned pages (it reports them instead).

## Runtime contract

Input `/input/case.json` + `task.md`; the case name usually gives the PDF path.
Output `/app/output/result.json`:

```json
{
  "case_id": "...",
  "status": "ok | partial | unreadable",
  "document": {"pages": 3, "columns": 2, "text_layer": true},
  "title": "..." ,
  "sections": [{"level": 1, "heading": "2. Materials and Methods",
                "page": 1, "block_id": "p01-b008"}],
  "paragraphs": [{"page": 1, "block_id": "p01-b009",
                  "first_sentence": "...", "chars": 412}],
  "tables": [{"id": "T1", "caption": "Table 1", "rows": 9, "cols": 5,
              "page_start": 2, "page_end": 3, "block_id": "p02-t001"}],
  "equations": [{"number": 1, "page": 1, "block_id": "p01-b011", "text": "J = V/(A t)"}],
  "figures": [{"id": "F1", "caption": "...", "page": 2, "block_id": "p02-b014"}],
  "references": {"count": 22, "page_start": 4, "page_end": 4},
  "unreadable": [{"page": 2, "reason": "image-only region, no text layer",
                  "box": [315, 520, 243, 46]}],
  "qc": {"sections": 6, "paragraphs": 16, "tables": 1, "equations": 2},
  "change_log": [{"action": "extracted", "detail": "3 pages", "at": "step 1"}]
}
```

## Workflow

**Step 1 — Extract text runs with coordinates.** `python3 scripts/pdf_structure.py <pdf> --out result.json`
calls `scripts/pdftext.py`, a standard-library extractor handling uncompressed and
Flate content streams. No third-party packages, no network.

**Step 2 — Rebuild reading order before classifying anything.** Merge runs into
visual lines by baseline; detect gutters; read the left column fully before the
right one inside a band; let a spanning element (title, abstract, wide table)
flush the band. This is the step that prevents the classic "two columns on one
line" corruption.

**Step 3 — Find tables and figures by their geometry.** Rule grids define table
regions; cell x-clusters define columns; a table that continues on the next page
is one table with `page_start`/`page_end`, not two.

**Step 4 — Classify blocks.** Headings by size and numbering shape; captions by
prefix and size; equations by a right-aligned `(n)`; references by the section
heading and hanging indent; running headers/footers by repeated content across
pages.

**Step 5 — Assign ids and mark the unreadable.** Every block gets
`p<page>-b<order>`; tables `p<page>-t<n>`; missing regions `p<page>-m<n>` with the
box coordinates. A page with no text layer becomes `unreadable`, never guessed.

**Step 6 — Self-check.** Run the script's `--selfcheck`; it asserts that every
section/paragraph id resolves, that ids are unique, and that the counts match the
document's own structure (6 headings, 1 table, 2 equations in the shipped
example).

## Failure handling

| Situation | Action |
|---|---|
| No text layer (scanned PDF) | `status: unreadable`; list pages and boxes; no invented text |
| Two columns, no gutter whitespace | Fall back to x-cluster split, record the method used |
| Table without rules | Detect by aligned numeric columns, mark `table_detected: alignment` |
| Equation rendered as an image | Keep the number and box, `text: null`, list under `unreadable` |
| Rotated page | Apply the page transform, record `rotation` in `change_log` |
| Footnote/endnote interleaving | Classify as footnote by size + separator rule, do not merge into body |

## Minimal example (illustrative, not a scored case)

```json
{"case_id": "demo-pdf", "status": "ok",
 "document": {"pages": 1, "columns": 2, "text_layer": true},
 "sections": [{"level": 1, "heading": "1. Introduction", "page": 1, "block_id": "p01-b005"}],
 "paragraphs": [{"page": 1, "block_id": "p01-b006",
                 "first_sentence": "Ultrafiltration membranes are widely used.", "chars": 380}],
 "tables": [], "equations": [{"number": 1, "page": 1, "block_id": "p01-b011", "text": "J = V/(A t)"}],
 "figures": [], "references": {"count": 0},
 "unreadable": [], "qc": {"sections": 1, "paragraphs": 1, "tables": 0, "equations": 1},
 "change_log": [{"action": "extracted", "detail": "1 page", "at": "step 1"}]}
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

- No OCR: image-only pages are reported, not read.
- Fonts without a usable encoding may decode as boxes; the block is marked
  `unreadable` rather than transliterated.
- Complex nested tables are reported with their grid but without cell merging
  semantics.
