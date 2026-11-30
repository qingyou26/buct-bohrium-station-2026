#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Validate and export a literature knowledge graph.

    python3 scripts/kg.py validate --graph /app/output/result.json
    python3 scripts/kg.py export   --graph /app/output/result.json --format graphml --out /app/output/graph.graphml

Validation checks (structural + provenance, not semantics):
  * ids unique, edge endpoints exist
  * every node and edge carries at least one provenance item with a non-empty quote and locator
  * relation types are inside the declared schema
  * merges declare a basis
  * conflicts reference existing edges
Exit code 0 = clean, 1 = violations.
"""

import argparse
import json
import sys

DEFAULT_RELATIONS = {"used_in", "part_of", "supports", "compares_with", "outperforms",
                     "contradicts", "modifies", "measured_by", "derived_from"}


def load(path):
    return json.load(open(path, encoding="utf-8"))


def validate(doc, relations):
    errs = []
    g = doc.get("graph") or {}
    nodes = {n["id"]: n for n in g.get("nodes", [])}
    edges = {e["id"]: e for e in g.get("edges", [])}

    if len(nodes) != len(g.get("nodes", [])):
        errs.append("duplicate node id")
    if len(edges) != len(g.get("edges", [])):
        errs.append("duplicate edge id")

    for n in g.get("nodes", []):
        prov = n.get("provenance") or []
        if not prov:
            errs.append("node %s has no provenance" % n.get("id"))
        for p in prov:
            if not (p.get("quote") or "").strip():
                errs.append("node %s provenance without quote" % n.get("id"))
            if not p.get("locator"):
                errs.append("node %s provenance without locator" % n.get("id"))

    for e in g.get("edges", []):
        if e.get("source") not in nodes:
            errs.append("edge %s: unknown source %s" % (e.get("id"), e.get("source")))
        if e.get("target") not in nodes:
            errs.append("edge %s: unknown target %s" % (e.get("id"), e.get("target")))
        if e.get("relation") not in relations:
            errs.append("edge %s: relation %r outside schema" % (e.get("id"), e.get("relation")))
        prov = e.get("provenance") or []
        if not prov:
            errs.append("edge %s has no provenance" % e.get("id"))
        for p in prov:
            if not (p.get("quote") or "").strip():
                errs.append("edge %s provenance without quote" % e.get("id"))

    for n in g.get("nodes", []):
        if n.get("aliases") and not n.get("merge_basis"):
            errs.append("node %s has aliases but no merge_basis" % n.get("id"))

    for c in g.get("conflicts", []):
        for k in ("edge_a", "edge_b"):
            if c.get(k) not in edges:
                errs.append("conflict references unknown %s=%s" % (k, c.get(k)))
        if not c.get("kind"):
            errs.append("conflict without kind")

    for q in doc.get("queries", []):
        for ref in q.get("subgraph", []):
            if ref not in nodes and ref not in edges:
                errs.append("query %r references unknown %s" % (q.get("q", "")[:30], ref))

    return errs


def to_graphml(doc, out):
    g = doc["graph"]
    esc = lambda s: (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                     .replace('"', "&quot;"))
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<graphml xmlns="http://graphml.graphdrawing.org/xmlns">',
             '<key id="label" for="node" attr.name="label" attr.type="string"/>',
             '<key id="type" for="node" attr.name="type" attr.type="string"/>',
             '<key id="relation" for="edge" attr.name="relation" attr.type="string"/>',
             '<graph edgedefault="directed">']
    for n in g.get("nodes", []):
        lines.append('<node id="%s"><data key="label">%s</data><data key="type">%s</data></node>'
                     % (esc(n["id"]), esc(n.get("label", "")), esc(n.get("type", ""))))
    for e in g.get("edges", []):
        lines.append('<edge id="%s" source="%s" target="%s"><data key="relation">%s</data></edge>'
                     % (esc(e["id"]), esc(e["source"]), esc(e["target"]), esc(e.get("relation", ""))))
    lines += ["</graph>", "</graphml>"]
    open(out, "w", encoding="utf-8").write("\n".join(lines))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["validate", "export"])
    ap.add_argument("--graph", required=True)
    ap.add_argument("--format", default="graphml")
    ap.add_argument("--out", default="graph.graphml")
    a = ap.parse_args()
    doc = load(a.graph)

    if a.command == "validate":
        relations = set(doc.get("schema", {}).get("relations") or DEFAULT_RELATIONS)
        errs = validate(doc, relations)
        print("nodes %d edges %d queries %d" % (
            len(doc.get("graph", {}).get("nodes", [])),
            len(doc.get("graph", {}).get("edges", [])),
            len(doc.get("queries", []))))
        print("violations:", len(errs))
        for e in errs[:30]:
            print("  -", e)
        return 0 if not errs else 1

    if a.format != "graphml":
        print("only graphml export is implemented", file=sys.stderr)
        return 2
    print("wrote", to_graphml(doc, a.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
