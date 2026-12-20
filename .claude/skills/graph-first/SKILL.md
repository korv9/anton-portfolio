---
name: graph-first
description: Optional Graphify knowledge-graph navigation for large codebase exploration, architecture reviews, and cross-module data-flow investigations. Use ONLY when graphify-out/graph.json exists in the checkout; skip silently for trivial edits or when the graph file is absent.
---

# Read the Graph First (When Present)

Use the repository knowledge graph as a fast navigation index when exploring unfamiliar or multi-module code:

1. Check whether `graphify-out/graph.json` exists at the repository root. If it is absent, skip directly to targeted file search without rebuilding the graph.
2. Query the relevant symbol or topic with `graphify query "<symbol or topic>" --budget 1000`, `graphify explain "<name>"`, or `graphify path "<A>" "<B>" --undirected`.
3. Use returned file paths and line numbers to read only the needed source. Always verify behavior against current code; treat `INFERRED` and `AMBIGUOUS` edges as leads.
4. Keep the existing graph between tasks; rebuild only if the user explicitly requests it. Never load the full `graph.json` into context.

## Exploring Connections

When evaluating reuse, duplication, or combinations across modules, data sources, or methods, label each statement:
1. **Observed**: graph edge/path and query used.
2. **Verified**: confirmed in source with file and line.
3. **Hypothesis**: what the connection could enable, framed as a question.
4. **Experiment**: smallest check that tests whether it is worth doing.
