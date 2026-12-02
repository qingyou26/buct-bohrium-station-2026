---
name: results-to-writing
description: "Turn raw results (tables, metrics, run logs, notes) into a writing-ready evidence index, then write or check an introduction/related-work section against it so that every number and every claim has a traceable source and every research gap is tied to a contribution. Trigger on: 从结果反推写作, 结果数据回溯, 结果与写作对应, evidence index, claim ledger, 引言写作, 研究缺口, 结果不能编造, 写作核对."
---

## Quick start (do this first)

These three helpers (`scaffold.py`, `discover.py`, `contract_check.py`) always exit 0; read their printed output, never their exit code.



```bash
python3 scripts/scaffold.py        # writes /app/output/result.json skeleton immediately
```

Then follow the workflow below and overwrite the skeleton. If the budget runs out
half-way, the skeleton is already a valid, honestly-labelled partial result —
never leave `/app/output/result.json` missing.

# From result files to defensible prose

Writing from results fails silently: a number appears in the draft that exists in
no table, a contribution is claimed without an experiment behind it, a "research
gap" is asserted with no literature support, and filler sentences hide all three.
This skill builds an evidence index first, then writes or audits the prose against
it, and refuses to let an unbacked number through.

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

Use when a draft must be produced from experimental results, or when an existing
draft must be checked against the results and references that supposedly support
it. Not for polishing style (use a language-editing skill) or for designing new
experiments.

## Runtime contract

Input: `/input/case.json` + `task.md`; materials typically include result tables,
metric files, run logs and notes. Output `/app/output/result.json`:

```json
{
  "case_id": "...",
  "status": "ok | partial",
  "evidence_index": {
    "claims": [{"id": "K1", "statement": "PDA coating raises BSA rejection",
                "values": [{"metric": "rejection", "value": "98.6", "unit": "%",
                            "source": {"file": "table3.md", "row": 4, "column": 3}}],
                "artifact": "Table 3", "strength": "measured"}],
    "gaps": [{"gap": "no long-term chlorine stability data", "needs": "28-day soak test",
              "supporting_refs": ["R2", "R7"]}]
  },
  "draft": {"file": "draft.md", "sections": ["background", "gap", "contribution"]},
  "gates": {"numbers_traced": "12/12", "claims_backed": "7/7",
            "gaps_supported": "2/2", "filler_absent": true},
  "open_items": [{"item": "value 45.2 appears in draft but not in any result file",
                  "locator": "draft.md p2 l14", "action": "verify or delete"}],
  "change_log": [{"action": "evidence_index_built", "detail": "7 claims", "at": "step 2"}]
}
```

## Workflow

**Step 1 — Inventory the materials.** Read every result file: tables, CSVs, logs,
notes. Record the file and row/column of each number. A number you cannot locate
is not evidence.

**Step 2 — Build the evidence index.**
`python3 scripts/extract_evidence.py --input /app/work/materials --out /app/work/evidence_index.json`.
Each claim gets an id, its values with units, the artifact it lives in (table or
figure), and a strength (`measured` / `derived` / `cited`).

**Step 3 — Map gaps to literature and contributions.** A research gap needs at
least two independent supporting references and must connect to a contribution
that the evidence index can actually satisfy. `python3 scripts/build_skeleton.py`
produces the section skeleton with one claim marker per number.

**Step 4 — Write with markers, not from memory.** Every number in the draft
carries `<!--K-xx-->`; every citation carries `[@key]`. If a sentence needs a
number that has no claim id, the sentence is wrong — fix the sentence, not the id.

**Step 5 — Check.**
`python3 scripts/check_writing.py --draft /app/work/draft.md --ledger /app/work/ledger.json --evidence /app/work/evidence_index.json --report /app/work/writing_report.json`.
Four gates must pass: 立得住 (every claim has evidence), 分得清 (gaps are
supported and tied to contributions), 说得实 (no untraced numbers, no filler),
对得上 (citations resolve to reference entries).

**Step 6 — Report honestly.** `open_items` lists what could not be verified; a
partial draft with an explicit gap list scores better than a complete draft with
invented numbers.

## Failure handling

| Situation | Action |
|---|---|
| Result file has a number the text does not use | Fine; keep it in the index as unused |
| Text has a number absent from every result file | `open_items` + remove or mark `[待核]` |
| Gap has only one supporting reference | Mark `weak_gap`, do not delete it |
| Citation key missing from refs | Keep marker, list in `open_items` |
| Materials unreadable (scanned PDF) | `status: partial`, list unreadable files |
| Draft already written by someone else | Run step 5 only; the report is the deliverable |

## Minimal example (illustrative, not a scored case)

```json
{"case_id": "demo-r2w", "status": "ok",
 "evidence_index": {"claims": [{"id": "K1", "statement": "rejection rises after coating",
   "values": [{"metric": "rejection", "value": "98.6", "unit": "%",
               "source": {"file": "table3.md", "row": 4, "column": 3}}],
   "artifact": "Table 3", "strength": "measured"}], "gaps": []},
 "draft": {"file": "draft.md", "sections": ["background", "gap", "contribution"]},
 "gates": {"numbers_traced": "1/1", "claims_backed": "1/1", "gaps_supported": "0/0", "filler_absent": true},
 "open_items": [], "change_log": [{"action": "evidence_index_built", "detail": "1 claim", "at": "step 2"}]}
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

- The index is only as good as the result files; a missing table becomes an
  `open_item`, not a guess.
- Literature support for gaps is checked structurally (references resolve), not
  for whether the cited paper really supports that gap.
- English/Chinese both supported; mixed-language drafts keep their own section
  order.
