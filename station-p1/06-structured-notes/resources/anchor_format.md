# Anchor format (v1.0)

An anchor is a pointer from a note field back to a paragraph of the material, plus
a verbatim quote that a second person can search for. The pair `(pid, quote)` is
what makes a note checkable: the `pid` says *where*, the quote proves *that it is
really there*.

## 1. Paragraph ids (`pid`)

`scripts/segment_paper.py` numbers every paragraph in reading order:

```
P0001   P0002   P0017   P0432
```

- One paragraph = one block of text separated by a blank line (or by a page
  break), headings excluded — a heading is not evidence, the text under it is.
- The id is global, not per section, so it stays unique when sections are
  re-detected or the outline is re-ordered by a human.
- Ids are stable for a given extraction. Re-running `segment_paper.py` on the
  same text file must produce the same ids; if it does not, the note and the
  index are out of sync and the QC run will fail loudly.

## 2. Anchor rows (`sources[]`)

Every `pid` used anywhere in the note appears exactly once in `sources`:

```json
{"pid": "P0012", "page": 4, "section": "3.2", "quote": "activity fell to 61% by week 12"}
```

- `pid` — required, must exist in the index.
- `page` — the page recorded in the index for that paragraph, or `null` when the
  material carries no page information. **Never invent a page number.** A note
  with `page: null` is honest; a note with a guessed page is a defect.
- `section` — the section id the paragraph belongs to, as detected in the
  outline.
- `quote` — **verbatim** substring of the paragraph text after whitespace
  normalisation (runs of spaces/newlines collapse to one space). 8–300
  characters. No ellipsis in the middle, no paraphrase, no translation. If the
  source is Chinese, quote Chinese; if it is English, quote English — the note
  body may be in the other language, the quote may not.

Verification is literal: `quote in normalised(paragraph.text)`. Case-insensitive
matching is accepted but reported as a warning (`quote_case_mismatch`), because
it usually means the quote was retyped instead of copied.

## 3. Choosing the span

| Claim type | Anchor target | Quote should contain |
|---|---|---|
| Design / setting | the paragraph that states it | the condition nouns and values (`4 °C`, `12 weeks`, `n = 24`) |
| Numeric result | the paragraph or table caption with the value | the number **and** its unit and comparator |
| Author conclusion | the paragraph that draws it, not the abstract | the hedge ("suggests", "may", "we conclude") |
| Figure / table | the **caption** paragraph, never the figure image | `Figure 3` / `Table 2` plus the axis or column meaning |
| Definition of a term | first place it is defined, not every use | the defining clause |
| Limitation | the sentence that states the limitation | the limiting condition |

Rules:

1. Minimum one anchor per filled field. A claim that needs two paragraphs gets
   two anchors — do not stretch one quote across a paragraph boundary.
2. Prefer the *narrowest* paragraph that still contains the claim. Anchoring
   everything to the abstract looks complete and verifies nothing.
3. Do not anchor a numeric claim to a paragraph that merely repeats the number
   without the unit or the comparison.
4. The quote must be long enough to be unique in the document; 8 characters is
   the floor, 40–120 is the practical range.

## 4. Human-readable shorthand

For prose and review comments, write the anchor as:

```
P0012 (p4 §3.2) — "activity fell to 61% by week 12"
```

`p?` means the page is unknown; `§S1` means the section had no number in the
paper. This shorthand is only a convenience — the machine form is `sources[]`.

## 5. What cannot be anchored

| Situation | Handling |
|---|---|
| Page numbers absent from the text layer | `page: null`, warning `page_unknown` in the index; never reconstruct from a guess |
| Claim only visible as a rasterised figure or table image | anchor the caption; add gap `not_extractable` with the page/box |
| Column order scrambled by PDF extraction | flag the paragraph in the index (`warnings`), anchor it anyway, add gap `not_extractable` |
| Quote spans two columns and cannot be split cleanly | anchor the paragraph that contains it; if neither does, gap `not_extractable` |
| The number is in a table cell that extraction dropped | anchor the table caption, quote the caption, mark the value `uncertain` — do not retype the cell from the image without saying so |
