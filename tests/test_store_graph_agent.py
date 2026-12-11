from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import BaseModel

from contract.agent import Agent, Tool
from contract.graph import Graph, GraphFile
from contract.model import Budget, FakeModel
from contract.store import Store, StoreError

# Store


def test_load_dir_and_query(tmp_path: Path) -> None:
    (tmp_path / "orders.csv").write_text("id,amount\n1,10.5\n2,3\n")
    (tmp_path / "answer_key.json").write_text("{}")
    store = Store()
    assert store.load_dir(tmp_path) == ["raw.orders"]
    rows = store.query("SELECT sum(amount) AS total FROM raw.orders")
    assert rows == [{"total": 13.5}]
    assert [e.kind for e in store.events] == ["load", "read"]


def test_query_is_read_only() -> None:
    store = Store()
    for sql in (
        "DROP SCHEMA raw",
        "SELECT 1; DELETE FROM raw.x",
        "INSERT INTO kpi.x VALUES (1)",
    ):
        with pytest.raises(StoreError):
            store.query(sql)


def test_clean_and_kpi_layers_work_in_a_dry_run() -> None:
    # The store is in memory for one run, so a dry run can build its layers and
    # later blocks can query them. Only the outbox is refused in a dry run.
    store = Store(dry_run=True)
    store.load_rows("raw.sales", [{"sku": "A", "units": 2}, {"sku": "A", "units": 3}])
    assert store.write("clean.sales", store.query("SELECT * FROM raw.sales")) == 2
    totals = store.query("SELECT sku, sum(units) AS units FROM clean.sales GROUP BY 1")
    assert store.write("kpi.totals", totals) == 1
    assert store.query("SELECT units FROM kpi.totals") == [{"units": 5}]
    assert store.events[-2].kind == "write"


def test_write_when_live() -> None:
    store = Store(dry_run=False)
    assert store.write("clean.totals", [{"k": "a", "v": 1}, {"k": "b", "v": 2}]) == 2
    store.write("clean.totals", [{"k": "c", "v": 3}], mode="append")
    assert store.query("SELECT count(*) AS n FROM clean.totals") == [{"n": 3}]


def test_write_only_to_clean_or_kpi() -> None:
    with pytest.raises(StoreError):
        Store(dry_run=False).write("raw.reviews", [{"a": 1}])


# Graph

GRAPH = {
    "nodes": [
        {"id": "P1", "type": "product", "props": {"name": "Kettle"}},
        {"id": "P2", "type": "product", "props": {"name": "Toaster"}},
        {"id": "S1", "type": "supplier", "props": {"name": "Northwind"}},
        {"id": "C1", "type": "category", "props": {"name": "kitchen"}},
    ],
    "edges": [
        {"source": "P1", "target": "S1", "type": "supplied_by"},
        {"source": "P2", "target": "S1", "type": "supplied_by"},
        {"source": "P1", "target": "C1", "type": "in_category"},
    ],
}


def test_graph_lookups(tmp_path: Path) -> None:
    path = tmp_path / "graph.json"
    path.write_text(json.dumps(GRAPH))
    graph = Graph.load(path)
    assert len(graph) == 4
    assert graph.find("product", name="Toaster")[0]["id"] == "P2"
    suppliers = graph.neighbors("P1", edge_type="supplied_by")
    assert [n["id"] for n in suppliers] == ["S1"]
    assert {n["id"] for n in graph.neighbors("S1", direction="in")} == {"P1", "P2"}
    assert graph.path("C1", "P2") == ["C1", "P1", "S1", "P2"]
    assert graph.path("C1", "nowhere") == []


def test_graph_rejects_dangling_edges() -> None:
    bad = {
        "nodes": [{"id": "A", "type": "x"}],
        "edges": [{"source": "A", "target": "B", "type": "y"}],
    }
    with pytest.raises(ValueError):
        Graph(GraphFile.model_validate(bad))


# Agent


class Verdict(BaseModel):
    supplier: str


def _step(tool: str, args: dict[str, object]) -> str:
    return json.dumps({"thought": "", "tool": tool, "args": args})


def test_agent_uses_graph_tool_then_answers() -> None:
    graph = Graph(GraphFile.model_validate(GRAPH))
    model = FakeModel(
        [
            _step("graph_neighbors", {"node_id": "P1", "edge_type": "supplied_by"}),
            _step("final_answer", {"supplier": "S1"}),
        ]
    )
    agent = Agent(
        model, system="Find suppliers.", tools=graph.as_tools(), answer_model=Verdict
    )
    run = agent.run("Who supplies P1?")
    assert run.stop_reason == "answer"
    assert run.answer == Verdict(supplier="S1")
    assert "S1" in run.transcript[0].observation
    # The tool result went back to the model as the next user message.
    assert "Result of graph_neighbors" in model.seen[1][-1].content


def test_agent_reports_bad_args_and_unknown_tools() -> None:
    model = FakeModel(
        [
            _step("nope", {}),
            _step("echo", {"wrong": 1}),
            _step("final_answer", {"supplier": "x"}),
        ]
    )

    class EchoArgs(BaseModel):
        text: str

    agent = Agent(
        model,
        system="",
        tools=[Tool("echo", "echo text", EchoArgs, lambda a: a.text)],
        answer_model=Verdict,
    )
    run = agent.run("go")
    assert "unknown tool" in run.transcript[0].observation
    assert "did not validate" in run.transcript[1].observation
    assert run.answer is not None


def test_agent_step_cap_and_budget() -> None:
    looping = FakeModel([_step("graph_find", {"type": "product"})] * 3)
    graph = Graph(GraphFile.model_validate(GRAPH))
    agent = Agent(
        looping, system="", tools=graph.as_tools(), answer_model=Verdict, max_steps=3
    )
    assert agent.run("go").stop_reason == "step_cap"

    broke = FakeModel(
        [_step("final_answer", {"supplier": "x"})], budget=Budget(cap_usd=0)
    )
    agent = Agent(broke, system="", tools=[], answer_model=Verdict)
    assert agent.run("go").stop_reason == "budget"


def test_partial_record_counts_calls_made_before_a_failure() -> None:
    from contract.block import make_context

    model = FakeModel(["ok"], price_in_per_mtok=1.0, price_out_per_mtok=1.0)
    ctx = make_context(model=model)
    model.complete([{"role": "user", "content": "q" * 400}])
    record = ctx.record()  # what the runner keeps when the block then raises
    assert len(record.model_calls) == 1 and record.cost_usd > 0


def test_write_query_builds_a_layer_inside_duckdb() -> None:
    store = Store(dry_run=True)
    store.load_rows("raw.sales", [{"sku": "A", "units": 2}, {"sku": "A", "units": 3}])
    n = store.write_query(
        "kpi.totals", "SELECT sku, sum(units) AS units FROM raw.sales GROUP BY 1"
    )
    assert n == 1 and store.query("SELECT units FROM kpi.totals") == [{"units": 5}]
    with pytest.raises(StoreError):
        store.write_query("raw.x", "SELECT 1")
    with pytest.raises(StoreError):
        store.write_query("kpi.x", "DELETE FROM raw.sales")
