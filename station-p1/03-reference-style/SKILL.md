---
name: reference-style-reconciler
description: "Reconcile a manuscript's citations with its reference list and render the list in a target style (GB/T 7714-2015 or APA 7): parse messy .bib/.ris/.json/.txt entries into typed fields, detect duplicates by DOI and normalised title, flag missing volume/issue/pages/DOI without inventing them, and check every citation marker in the text against the list. Trigger on: 参考文献著录, 参考文献格式统一, GB/T 7714, APA 7, citation reconciliation, 正文引用对账, 查重去重, bib 解析."
---

## Quick start (do this first)

These three helpers (`scaffold.py`, `discover.py`, `contract_check.py`) always exit 0; read their printed output, never their exit code.



```bash
python3 scripts/scaffold.py        # writes /app/output/result.json skeleton immediately
```

Then follow the workflow below and overwrite the skeleton. If the budget runs out
half-way, the skeleton is already a valid, honestly-labelled partial result —
never leave `/app/output/result.json` missing.

# Reference list reconciliation and style rendering

A reference list fails in four ways that a spell-check never catches: the same
paper appears twice under two spellings, the in-text marker `[7]` points at a
different entry after reordering, a required field is quietly invented, and the
rendered string follows "a style" that is nobody's actual style. This skill turns
the list into typed records, then reconciles those records against the text.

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

Use when a manuscript, .bib file or reference list must be normalised to a
journal style, deduplicated, or checked against the citations in the body. Do not
use to verify that a cited paper exists online — this skill is offline and never
invents metadata.

## Runtime contract

Input: `/input/case.json` (case id, material paths, target style, `output_contract`)
and `task.md`. Output `/app/output/result.json` plus an editable reference list
(`references.md` / `.bib`) and an audit report.

```json
{
  "case_id": "...",
  "status": "ok | partial | unreadable",
  "style": "gbt7714-2015 | apa7",
  "entries": [{"id": "R1", "type": "journal-article", "authors": ["Wang L"],
               "title": "...", "container": "...", "year": 2024,
               "volume": "12", "issue": "3", "pages": "45-58",
               "doi": "10.xxxx/yyy", "missing_fields": ["doi"],
               "source_locator": {"file": "refs.bib", "line": 12}}],
  "duplicates": [{"kept": "R1", "merged": ["R5", "R9"],
                  "basis": "same DOI 10.xxxx/yyy + normalised title"}],
  "citations": [{"marker": "[7]", "locator": "p3 l21", "resolves_to": "R11",
                 "problem": null}],
  "problems": {"uncited": ["R15"], "multiply_cited": ["R3"],
               "misordered": [{"marker": "[5]", "points_to": "R11", "should_be": "R5"}]},
  "change_log": [{"action": "renumbered", "detail": "22 -> 19 entries", "at": "step 4"}]
}
```

## Workflow

**Step 1 — Parse, don't pattern-match.** Run
`python3 scripts/refx.py parse --input <file> --out /app/work/parsed.json`.
Every entry becomes typed fields with a `source_locator` (file + line). A field
that cannot be parsed is left empty and recorded in `missing_fields`; it is never
guessed from the title.

**Step 2 — Deduplicate on identity, not on similarity alone.**
`python3 scripts/refx.py dedupe --input /app/work/parsed.json`. Two entries are
the same work when the DOI matches, or when the normalised title matches and
author/year are compatible. Anything weaker becomes a `merge_proposal`, not a
merge — a wrong merge destroys a citation.

**Step 3 — Render in the target style.**
`python3 scripts/refx.py style --input /app/work/parsed.json --style gbt7714-2015`
(or `apa7`). Missing fields render as an explicit `〔缺:volume〕` marker rather
than being deleted, so the reviewer sees the hole instead of a plausible string.

**Step 4 — Reconcile the body against the list.**
`python3 scripts/refx.py reconcile --text /app/work/manuscript.md --refs /app/work/parsed.json`.
This finds three classes of problem: entries never cited, entries cited more than
once (fine, but it changes numbering), and markers that point at the wrong entry
because the list was reordered. The tool emits a renumbering plan that keeps the
first-citation order required by numeric styles.

**Step 5 — End-to-end run.** `python3 scripts/refx.py check --case /input/case.json`
writes `result.json`, the rendered list, and the audit report. Then run
`python3 scripts/refx.py selftest` to confirm the shipped example still passes.

## Failure handling

| Situation | Action |
|---|---|
| DOI present but syntactically invalid | Keep it, flag `invalid_doi`, add the resolver URL for a human |
| Entry has no year | Render `〔缺:year〕`, list in `missing_fields`, do not infer from the volume |
| Two entries, same title, different years | Not a duplicate: keep both, list as `merge_proposal` with the conflict |
| Citation marker not in the list | Keep the marker, add to `problems.uncited_markers` |
| .docx/.pdf input | Parse the text layer; if unavailable, `status: partial` and list unparsed blocks |
| Style not in the shipped set | Fall back to GB/T 7714 field order, say so in `change_log` |

## Minimal example (illustrative, not a scored case)

Input `refs.bib`:

```bibtex
@article{wang2020a, author={Wang, L.}, title={PDA coated PES membranes},
 journal={J. Membr. Sci.}, year={2020}, volume={601}, pages={117-125}, doi={10.1016/j.memsci.2020.117125}}
@article{wang2020b, author={Wang, L.}, title={PDA-coated PES membranes},
 journal={Journal of Membrane Science}, year={2020}, doi={10.1016/j.memsci.2020.117125}}
```

Output excerpt:

```json
{"case_id": "demo-refs", "status": "ok", "style": "gbt7714-2015",
 "entries": [{"id": "R1", "type": "journal-article", "authors": ["Wang L"],
   "title": "PDA coated PES membranes", "container": "J. Membr. Sci.",
   "year": 2020, "volume": "601", "pages": "117-125",
   "doi": "10.1016/j.memsci.2020.117125", "missing_fields": ["issue"]}],
 "duplicates": [{"kept": "R1", "merged": ["R2"], "basis": "same DOI 10.1016/j.memsci.2020.117125"}],
 "citations": [], "problems": {"uncited": [], "multiply_cited": [], "misordered": []},
 "change_log": [{"action": "deduped", "detail": "2 -> 1 entries", "at": "step 2"}]}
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

- Offline: DOI validity is syntactic only; existence is a human/online step.
- The parser covers .bib/.ris/.json/.txt/.md/.docx text layers, not scanned PDFs.
- Style rendering follows the field tables in `resources/styles/`; a journal's
  house variant may need one more mapping row.
