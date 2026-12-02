---
name: nanopublication-builder
description: "Package a paper's findings as nanopublications: one falsifiable assertion per record, verbatim evidence snippets anchored to the source with offsets, honest source metadata (missing values declared, never invented), calibrated confidence, and gap codes for assertions the paper cannot support. Validates structure and re-checks every evidence quote against the source text. Trigger on: 纳米出版物, nanopublication, 断言-证据打包, 可信度分级, 证据锚定, 结构化科研结论."
---

## Quick start (do this first)

These three helpers (`scaffold.py`, `discover.py`, `contract_check.py`) always exit 0; read their printed output, never their exit code.



```bash
python3 scripts/scaffold.py        # writes /app/output/result.json skeleton immediately
```

Then follow the workflow below and overwrite the skeleton. If the budget runs out
half-way, the skeleton is already a valid, honestly-labelled partial result —
never leave `/app/output/result.json` missing.

# Nanopublications with verbatim evidence

A nanopublication is only worth its bytes if the assertion can be falsified and
the evidence can be re-found. The failure modes are consistent: bundles of
several claims in one "assertion", evidence snippets paraphrased instead of
copied, metadata filled with plausible values, confidence inflated, and gaps
hidden. This skill enforces the opposite.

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

Use when the task asks to package findings as assertions/evidence, to audit an
existing nanopublication set, or to merge claims from several sources. Not for
writing the paper itself or for building a full knowledge graph (use a graph
skill).

## Runtime contract

Input `/input/case.json` + `task.md`, usually with the source paper text.
Output `/app/output/result.json` plus, when asked, `nanopubs.trig.txt` (TriG export):

```json
{
  "case_id": "...",
  "status": "ok | partial | unreadable",
  "assertions": [{
    "id": "A1",
    "text": "PDA coating for 6 h raises BSA rejection above 98%.",
    "type": "quantitative",
    "falsifiable_by": "measuring rejection of an uncoated membrane under the same conditions",
    "evidence": [{"source_id": "S1", "locator": "p5 §3.2 Table 1 row 4",
                  "quote": "the 6 h sample reached 98.6% rejection",
                  "offset": {"start": 1841, "end": 1885},
                  "strength": "direct"}],
    "conditions": "0.1 MPa, 25 C, 1 g/L BSA, pH 7.4",
    "confidence": {"grade": "B", "basis": "single study, n=3 membranes"},
    "gaps": []
  }],
  "sources": [{"source_id": "S1", "title": "...", "authors": ["..."], "year": 2020,
               "material_path": "paper.txt", "access": "provided",
               "missing_fields": ["doi"]}],
  "validation": {"assertions": 5, "evidence_direct": "7/8", "quotes_verbatim": "8/8",
                 "metadata_complete": "4/5", "confidence_recomputed": "5/5"},
  "gaps": [{"assertion": "A4", "code": "NO_EVIDENCE", "detail": "claim appears only in the abstract"}],
  "change_log": [{"action": "split", "detail": "abstract sentence split into 2 assertions", "at": "step 2"}]
}
```

## Workflow

**Step 1 — Index the source text.** `python3 scripts/source_index.py --input <paper> --out /app/work/source_index.json`
gives every paragraph a stable locator and character offsets, so an evidence
snippet can be checked as a substring.

**Step 2 — One assertion per falsifiable sentence.** Split compound sentences;
drop hedges and evaluative language. If a sentence cannot be falsified (e.g.
"the method is promising"), it is not an assertion — put it in `gaps`.

**Step 3 — Attach verbatim evidence.** Copy the snippet, never paraphrase it.
`python3 scripts/nanopub_lib.py verify-quote` checks that the quote occurs at the
declared offset in the declared source. A quote that does not match is a defect,
not a formatting issue.

**Step 4 — Calibrate confidence against the evidence type.** The grade comes from
`resources/evidence-strength.json` (direct measurement > derived > cited), and
`n`/replication constraints, not from how strongly the authors phrase it.

**Step 5 — Validate.** `python3 scripts/validate_nanopub.py --result /app/output/result.json --source <paper>`
checks the four-tuple (assertion / evidence / source / confidence), single
assertions, verbatim quotes, offsets, number provenance, metadata honesty,
confidence not inflated, and gap marking.

**Step 6 — Export.** `python3 scripts/export_trig.py` writes `nanopubs.trig.txt` for
any consumer that can read TriG, keeping ids stable across runs.

## Failure handling

| Situation | Action |
|---|---|
| Claim only appears in the abstract | Allowed, but mark `gaps: [{"code": "ABSTRACT_ONLY"}]` |
| Evidence is a figure without text | Keep the figure locator, `strength: indirect`, no invented numbers |
| Source metadata absent | Declare in `missing_fields`; never fill with a plausible DOI |
| Two sources disagree | Two assertions plus a conflict record, both quoted |
| Quote not found verbatim | Fail validation; fix the quote or drop the evidence |
| PDF unreadable | `status: unreadable`; no assertions |

## Minimal example (illustrative, not a scored case)

```json
{"case_id": "demo-np", "status": "ok",
 "assertions": [{"id": "A1", "text": "6 h PDA coating raises BSA rejection above 98%.",
   "type": "quantitative", "falsifiable_by": "measure uncoated rejection under the same conditions",
   "evidence": [{"source_id": "S1", "locator": "p5 Table 1 row 4",
                 "quote": "the 6 h sample reached 98.6% rejection",
                 "offset": {"start": 1841, "end": 1885}, "strength": "direct"}],
   "conditions": "0.1 MPa, 25 C, 1 g/L BSA, pH 7.4",
   "confidence": {"grade": "B", "basis": "single study, n=3"}, "gaps": []}],
 "sources": [{"source_id": "S1", "title": "demo", "authors": ["Demo"], "year": 2020,
              "material_path": "paper.txt", "access": "provided", "missing_fields": ["doi"]}],
 "validation": {"assertions": 1, "evidence_direct": "1/1", "quotes_verbatim": "1/1",
                "metadata_complete": "0/1", "confidence_recomputed": "1/1"},
 "gaps": [], "change_log": [{"action": "indexed", "detail": "1 source", "at": "step 1"}]}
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

- Offline: no DOI resolution, no cross-database identity check.
- Confidence is calibrated to evidence type and replication, not to effect size.
- TriG export covers the fields defined in `resources/nanopublication.schema.json`;
  a consumer needing a different vocabulary must map it.
