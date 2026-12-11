# graph/

The knowledge graph: the things in your domain and how they connect.
`contract/graph.py` loads it into networkx and gives blocks `neighbors`, `find`
and `path`, plus `as_tools()` to hand those to an agent.

## graph.json

```json
{
  "nodes": [
    {"id": "P010", "type": "product",  "props": {"name": "Oil Radiator J1", "category": "heating"}},
    {"id": "S07",  "type": "supplier", "props": {"name": "Brightline Components"}},
    {"id": "C:heating", "type": "category", "props": {"name": "heating"}}
  ],
  "edges": [
    {"source": "P010", "target": "S07", "type": "supplied_by"},
    {"source": "P010", "target": "C:heating", "type": "in_category"}
  ]
}
```

- `id` is unique across all nodes. Prefix ids when two types could clash (`C:heating`).
- `type` on nodes and edges is a short lower-case noun or verb phrase.
- `props` is optional, flat JSON values. Every edge must point at existing nodes.

## Where it lives

Point `graph:` in `usecase/usecase.yaml` at it:

- `graph: graph/graph.json` when the graph is fixed domain knowledge you write by hand
  (commit it here), or
- `graph: "{data_dir}/graph.json"` when your generator builds it with the data
  (the sample does this, because reviews are nodes too).

Careful with the second option: the judges also run your system on the other
team's data, and `graph.json` is not one of the files your statement requires, so
it may not be there. A missing graph file means the run has no graph
(`ctx.graph` is `None`), not a crash. The safe way for your use case is a block
that builds the graph from the statement's data files and passes it on (a
`GraphFile` output; the agent block wraps it with `Graph(...)`). Then it works on
anyone's data.

## Using it in a block

```python
suppliers = ctx.graph.neighbors("P010", edge_type="supplied_by")
heating = ctx.graph.find("product", category="heating")
route = ctx.graph.path("R00042", "S07")  # node ids, direction ignored
```
