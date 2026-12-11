from pathlib import Path

from contract.block import make_context
from contract.scoring import Evidence

from .block import DecisionIn, FileDisputes, FileDisputesInput


def _item(deduction_id: str, route: str, amount: int) -> DecisionIn:
    return DecisionIn(
        deduction_id=deduction_id,
        agreement_ids=["A001"],
        finding="valid" if route == "none" else "invalid",
        reason="" if route == "none" else "wrong_stores",
        disputable_amount=amount,
        route=route,
        evidence=[Evidence(source="agreements", id="A001", quote="- stores: S001")],
    )


def test_valid_lines_are_not_written_and_dry_run_writes_nothing(tmp_path: Path) -> None:
    ctx = make_context(dry_run=True, outbox_dir=tmp_path)
    out = (
        FileDisputes()
        .run(
            FileDisputesInput(
                decisions=[
                    _item("D001", "auto_filed", 130000),
                    _item("D002", "analyst", 300000),
                    _item("D003", "none", 0),
                ]
            ),
            ctx,
        )
        .output
    )
    assert (out.filed, out.analyst, out.left_alone) == (1, 1, 1)
    assert list(tmp_path.iterdir()) == []
