from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import date

from contract.block import make_context
from contract.graph import Graph, GraphFile
from contract.model import FakeModel

from .block import CheckEvidence, CheckEvidenceInput, FlagIn, Review

DAY = date(2026, 11, 25)


def _input() -> CheckEvidenceInput:
    reviews = (
        [
            Review(
                review_id=f"A{i}",
                product_id="PA",
                created_at=DAY,
                rating=1,
                theme="defect",
                text="The kettle broke after a week.",
            )
            for i in range(4)
        ]
        + [
            Review(
                review_id=f"B{i}",
                product_id="PB",
                created_at=DAY,
                rating=1,
                theme="delivery",
                text="Arrived a week late.",
            )
            for i in range(4)
        ]
        + [
            Review(
                review_id=f"C{i}",
                product_id="PC",
                created_at=DAY,
                rating=1,
                theme="safety",
                text="Sparks came out of the plug.",
            )
            for i in range(3)
        ]
    )
    flags = [
        FlagIn(product_id=p, product_name=p, supplier_id=s, recent_rate=0.5)
        for p, s in [("PA", "S1"), ("PB", "S2"), ("PC", "S1")]
    ]
    return CheckEvidenceInput(flags=flags, reviews=reviews)


def _graph() -> Graph:
    return Graph(
        GraphFile.model_validate(
            {
                "nodes": [
                    {"id": i, "type": t}
                    for i, t in [
                        ("PA", "product"),
                        ("PB", "product"),
                        ("PC", "product"),
                        ("S1", "supplier"),
                        ("S2", "supplier"),
                    ]
                ],
                "edges": [
                    {"source": p, "target": s, "type": "supplied_by"}
                    for p, s in [("PA", "S1"), ("PB", "S2"), ("PC", "S1")]
                ],
            }
        )
    )


def test_rules_offline_confirms_product_problems_only() -> None:
    ctx = make_context(graph=_graph())
    out = CheckEvidence().run(_input(), ctx).output
    assert out.confirmed == ["PA", "PC"]
    assert out.dropped == ["PB"]
    assert out.findings[0].shared_supplier_with == ["PC"]
    quotes = [e.quote for e in out.findings[0].evidence]
    assert quotes == ["The kettle broke after a week.", None]  # review, then graph
    assert out.findings[0].evidence[0].id == "A0"
    assert [(r.product_id, r.problem, r.verdict) for r in out.results] == [
        ("PA", True, "confirmed"),
        ("PB", False, "dropped"),
        ("PC", True, "confirmed"),
    ]


def test_agent_answers_and_fake_quotes_are_removed() -> None:
    def step(tool: str, args: Mapping[str, object]) -> str:
        return json.dumps({"thought": "", "tool": tool, "args": args})

    final = {
        "verdict": "confirmed",
        "reason": "defects",
        "quotes": ["The kettle broke after a week.", "I made this up."],
    }
    dropped = {
        "verdict": "dropped",
        "reason": "delivery",
        "quotes": ["Arrived a week late."],
    }
    script = [
        step("complaint_mix", {"product_id": "PA"}),
        step("final_answer", final),
        step("final_answer", dropped),
        step("final_answer", final),
    ]
    ctx = make_context(model=FakeModel(script), graph=_graph())
    result = CheckEvidence().run(_input(), ctx)
    out = result.output
    assert [f.method for f in out.findings] == ["agent"] * 3
    assert out.confirmed == ["PA", "PC"]
    assert [e.quote for e in out.findings[0].evidence if e.source == "reviews"] == [
        "The kettle broke after a week."
    ]
    assert len(result.record.model_calls) == 4


def test_agent_without_answer_falls_back_to_rules() -> None:
    ctx = make_context(model=FakeModel([]), settings={"max_steps": 1})
    out = CheckEvidence().run(_input(), ctx).output
    assert [f.method for f in out.findings] == ["rules"] * 3
