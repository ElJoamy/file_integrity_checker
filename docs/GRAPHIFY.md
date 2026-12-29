# Graphify Workflow

**Recorded:** 2026-12-29

**Verified Graphify version:** 0.9.48

## Current Evidence

The code-only graph was built with `graphify update .`: 560 nodes, 1,327
edges, and 36 communities. This query was run against it:

```powershell
graphify query "How does check verify the seal before comparing files" --budget 500
```

It started from `check()` and `verify_seal()`, and found 183 related nodes, of which 18 fit the
budget.

## When to Update

Run `graphify update .` after adding, moving, or renaming modules, or
changing which layer calls which. Text and comment changes do not need it.

```powershell
graphify update .
graphify query "How does check verify the seal before comparing files"
graphify path "main()" "hash_file()"
graphify explain "compute_seal()"
```

## Generated Artifacts

`graphify-out/` holds `graph.json`, `graph.html`, and `GRAPH_REPORT.md`. It must not be edited by
hand or committed.

## Known Limitations

- Only code is indexed: the documentation is not part of the graph.
- A query returns part of the graph, so code and tests remain the evidence of behavior.
