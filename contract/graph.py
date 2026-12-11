"""The knowledge graph: graph.json loaded into networkx, with a few lookups.

graph.json:
    {"nodes": [{"id": "P014", "type": "product", "props": {"name": "..."}}],
     "edges": [{"source": "P014", "target": "S07", "type": "supplied_by"}]}

`as_tools()` exposes neighbors / find / path to an agent.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

import networkx as nx
from pydantic import BaseModel, Field

from contract.agent import Tool
from contract.scoring import is_key_path


class NodeSpec(BaseModel):
    id: str
    type: str
    props: dict[str, Any] = Field(default_factory=dict)


class EdgeSpec(BaseModel):
    source: str
    target: str
    type: str
    props: dict[str, Any] = Field(default_factory=dict)


class GraphFile(BaseModel):
    nodes: list[NodeSpec]
    edges: list[EdgeSpec] = Field(default_factory=list)


class NeighborsArgs(BaseModel):
    node_id: str
    edge_type: str | None = None


class FindArgs(BaseModel):
    type: str
    props: dict[str, Any] = Field(default_factory=dict)


class PathArgs(BaseModel):
    source: str
    target: str


class Graph:
    """A read-only view of graph.json."""

    def __init__(self, data: GraphFile) -> None:
        self._g: nx.MultiDiGraph[str] = nx.MultiDiGraph()
        for node in data.nodes:
            self._g.add_node(node.id, type=node.type, props=node.props)
        for edge in data.edges:
            for end in (edge.source, edge.target):
                if end not in self._g:
                    raise ValueError(f"edge {edge.type} points at unknown node {end!r}")
            self._g.add_edge(edge.source, edge.target, type=edge.type, props=edge.props)

    @classmethod
    def load(cls, path: Path) -> Graph:
        if is_key_path(path.resolve()):
            raise ValueError(f"refusing to load {path}: _key/ is for scoring only")
        return cls(
            GraphFile.model_validate(json.loads(path.read_text(encoding="utf-8")))
        )

    def __len__(self) -> int:
        return int(self._g.number_of_nodes())

    def node(self, node_id: str) -> dict[str, Any]:
        """{"id", "type", "props"} for one node. KeyError if it does not exist."""
        data = self._g.nodes[node_id]
        return {"id": node_id, "type": data["type"], "props": data["props"]}

    def neighbors(
        self,
        node_id: str,
        *,
        edge_type: str | None = None,
        direction: Literal["out", "in", "both"] = "both",
    ) -> list[dict[str, Any]]:
        """Nodes one edge away, each with the edge type and direction."""
        found: list[dict[str, Any]] = []
        if direction in ("out", "both"):
            for _, other, data in self._g.out_edges(node_id, data=True):
                if edge_type is None or data["type"] == edge_type:
                    found.append(
                        {**self.node(other), "edge": data["type"], "direction": "out"}
                    )
        if direction in ("in", "both"):
            for other, _, data in self._g.in_edges(node_id, data=True):
                if edge_type is None or data["type"] == edge_type:
                    found.append(
                        {**self.node(other), "edge": data["type"], "direction": "in"}
                    )
        return found

    def find(self, type: str | None = None, **props: Any) -> list[dict[str, Any]]:
        """Nodes of a type whose props match every given value."""
        found = []
        for node_id, data in self._g.nodes(data=True):
            if type is not None and data["type"] != type:
                continue
            if all(data["props"].get(k) == v for k, v in props.items()):
                found.append(self.node(node_id))
        return found

    def path(self, source: str, target: str) -> list[str]:
        """Node ids on a shortest path, ignoring edge direction. [] if none."""
        try:
            return list(
                nx.shortest_path(self._g.to_undirected(as_view=True), source, target)
            )
        except (nx.NetworkXNoPath, nx.NodeNotFound):
            return []

    def as_tools(self, *, max_results: int = 25) -> list[Tool]:
        """graph_neighbors, graph_find and graph_path, ready for an Agent."""

        def neighbors(args: NeighborsArgs) -> list[dict[str, Any]]:
            return self.neighbors(args.node_id, edge_type=args.edge_type)[:max_results]

        def find(args: FindArgs) -> list[dict[str, Any]]:
            return self.find(args.type, **args.props)[:max_results]

        def path(args: PathArgs) -> list[str]:
            return self.path(args.source, args.target)

        return [
            Tool(
                "graph_neighbors",
                "nodes linked to a node, optionally only one edge type",
                NeighborsArgs,
                neighbors,
            ),
            Tool("graph_find", "nodes of a type with matching props", FindArgs, find),
            Tool(
                "graph_path",
                "shortest path of node ids between two nodes",
                PathArgs,
                path,
            ),
        ]
