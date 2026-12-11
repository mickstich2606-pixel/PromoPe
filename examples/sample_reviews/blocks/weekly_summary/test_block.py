from __future__ import annotations

from pathlib import Path

from contract.block import make_context
from contract.scoring import Evidence

from .block import FindingIn, WeeklySummary, WeeklySummaryInput


def _input() -> WeeklySummaryInput:
    return WeeklySummaryInput(
        findings=[
            FindingIn(
                product_id="P1",
                product_name="Kettle A1",
                supplier_id="S7",
                verdict="confirmed",
                reason="defects",
                evidence=[Evidence(source="reviews", id="R1", quote="It broke.")],
                shared_supplier_with=["P2"],
            ),
            FindingIn(
                product_id="P3",
                product_name="Lamp C1",
                supplier_id="S1",
                verdict="dropped",
                reason="delivery",
                evidence=[],
                shared_supplier_with=[],
            ),
        ],
        theme_counts={"praise": 10, "defect": 3},
    )


def test_dry_run_plans_the_write(tmp_path: Path) -> None:
    ctx = make_context(dry_run=True, outbox_dir=tmp_path)
    result = WeeklySummary().run(_input(), ctx)
    assert not result.output.written
    assert "Kettle A1" in result.output.summary
    assert result.record.writes[0].kind == "planned_file_write"
    assert list(tmp_path.iterdir()) == []


def test_live_run_writes_the_file(tmp_path: Path) -> None:
    ctx = make_context(dry_run=False, outbox_dir=tmp_path)
    result = WeeklySummary().run(_input(), ctx)
    assert result.output.written
    assert (tmp_path / "weekly_summary.md").read_text().startswith("# Weekly")
