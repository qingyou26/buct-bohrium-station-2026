---
name: literature-knowledge-graph
description: "Turn a set of papers into an evidence-bound literature knowledge graph: typed entities and relations, every node and edge anchored to a verbatim source span with page/section/quote, alias merging with a stated basis, conflict marking instead of silent overwrite, and at least three real queries answerable from the graph. Trigger on: 文献知识图谱, 知识图谱构建, 实体关系抽取, entity alignment, relation extraction with evidence, 增量更新图谱, GraphML/Cypher export."
---

## Quick start (do this first)

These three helpers (`scaffold.py`, `discover.py`, `contract_check.py`) always exit 0; read their printed output, never their exit code.



```bash
python3 scripts/scaffold.py        # writes /app/output/result.json skeleton immediately
```

Then follow the workflow below and overwrite the skeleton. If the budget runs out
half-way, the skeleton is already a valid, honestly-labelled partial result —
never leave `/app/output/result.json` missing.

# Literature knowledge graph with evidence on every node and edge

A literature graph is only useful if a reader can walk from any edge back to the
sentence that justifies it. Naive extraction produces a pretty graph that cannot
be checked: entities are duplicated by abbreviation, relations are invented to
connect islands, and the same relation type means different things in different
papers. This skill fixes those four failure modes by construction.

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

Use when the task asks to convert one or more papers into a graph of entities and
relations, to align entities across papers, to answer questions from that graph,
or to update an existing graph with a new paper. Do not use for single-document
summarisation (use a notes skill) or for statistical meta-analysis.

## Runtime contract

Input: `/input/case.json` (case id, paper paths, target entity/relation types,
required queries if any, `output_contract`) and `task.md`.
Work under `/app/work`; write `/app/output/result.json` containing at minimum:

```json
{
  "case_id": "...",
  "status": "ok | partial | failed",
  "graph": {
    "nodes": [{"id": "N1", "type": "material|method|task|metric|result|researcher",
               "label": "polyethersulfone", "aliases": ["PES"],
               "provenance": [{"paper": "P1", "locator": "§2.1 p3", "quote": "PES membranes were..."}],
               "merge_basis": "abbreviation defined in P1 §2.1"}],
    "edges": [{"id": "E1", "source": "N1", "relation": "used_in", "target": "N2",
               "direction": "N1->N2", "conditions": "0.1 MPa, 25 C",
               "provenance": [{"paper": "P1", "locator": "§3.1 p5", "quote": "..."}],
               "strength": "explicit|inferred|conflicting"}],
    "conflicts": [{"edge_a": "E7", "edge_b": "E12", "kind": "quantitative|contradiction",
                   "resolution": "kept both, marked conflicting", "evidence": ["P1 §3.2", "P2 §4.1"]}]
  },
  "queries": [{"q": "...", "answer": "...", "subgraph": ["N1","E1","N2"], "uncertain": []}],
  "unresolved": [{"candidate": "...", "reason": "alias likely but no definition found"}],
  "change_log": [{"action": "merged", "detail": "N4+N9 -> N4 (PES)", "at": "step 3"}]
}
```

## Workflow

**Step 1 — Fix the schema before extracting.** Read the case's entity and
relation types. If the case does not fix them, use the defaults in
`resources/schema.json` and say so in `change_log`. Never invent a relation type
mid-extraction; add it to the schema first, then use it.

**Step 2 — Extract entities with verbatim provenance.** For each entity record
the exact source span (paper id + section/page + the sentence). Distinguish
"the authors report" from "the authors cite others" — put the latter in
`attributed_to`, never as a first-class result of the paper.

**Step 3 — Align aliases before adding relations.** Merge only on evidence:
explicit definition ("PES, polyethersulfone"), a shared identifier, or identical
formula. Record `merge_basis` on every merge. If the basis is weak, keep two
nodes and list the pair in `unresolved` — a wrong merge is worse than a duplicate.

**Step 4 — Extract only evidenced relations.** An edge needs a sentence that
states the relation, not a sentence that hints at it. Put the qualifier into
`conditions` (temperature, concentration, scale). Direction matters: "A improves
B" is not "B improves A". If two papers disagree, keep both edges and add a
`conflicts` entry rather than overwriting one.

**Step 5 — Validate.** Run `python3 scripts/kg.py validate --graph result.json`.
It checks: every node/edge has provenance with a non-empty quote; ids unique;
edge endpoints exist; relation types inside the schema; merges have a basis;
conflicts reference existing edges. Fix what it reports; do not delete evidence
to make it pass.

**Step 6 — Answer at least three real queries.** Each query returns the answer,
the subgraph it used (`node`/`edge` ids), and explicitly what the graph cannot
determine. A query with no supporting path must say "unanswerable" and name the
missing edge type.

**Step 7 — Export and update.** Write `graph.json` plus a portable export
(`graph.graphml` or `graph.cypher`) under `/app/output`. On incremental updates,
keep existing ids stable, add new ones with a prefix, and log merges/conflicts.

## Failure handling

| Situation | Action |
|---|---|
| Paper has no extractable text | Mark it `unreadable`; build the graph from the rest; status `partial` |
| Entity appears only as an abbreviation | Keep the abbreviation as label, add to `unresolved` |
| Relation stated only in a figure caption | Allowed, but quote the caption and note `locator: figure caption` |
| Same entity, two spellings, no definition | Two nodes + `unresolved` pair |
| Contradictory quantitative results | Two edges + `conflicts` entry with both locators |
| Query has no path | Answer "unanswerable" + the missing relation type |

## Minimal example (illustrative, not a scored case)

```json
{"case_id": "demo-kg", "status": "ok",
 "graph": {"nodes": [{"id": "N1", "type": "material", "label": "PES", "aliases": ["polyethersulfone"],
   "provenance": [{"paper": "P1", "locator": "§2.1", "quote": "PES (polyethersulfone) membranes"}],
   "merge_basis": "explicit definition"}],
  "edges": [{"id": "E1", "source": "N1", "relation": "modified_by", "target": "N2",
   "provenance": [{"paper": "P1", "locator": "§2.2", "quote": "PES membranes were coated with PDA"}],
   "strength": "explicit", "conditions": "2 g/L dopamine, pH 8.5"}], "conflicts": []},
 "queries": [{"q": "which material was coated?", "answer": "PES", "subgraph": ["N1", "E1"], "uncertain": []}],
 "unresolved": [], "change_log": [{"action": "schema_fixed", "detail": "6 node types, 5 relations", "at": "step 1"}]}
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

- No OCR: papers without a text layer are reported, not mined.
- Extraction quality is bounded by sentence-level parsing; long-range claims that
  span paragraphs must be assembled explicitly and cited twice.
- The validator checks structural integrity and provenance presence, not semantic
  correctness; a human should spot-check 10% of edges.
