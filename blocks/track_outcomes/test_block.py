from contract.block import make_context
from contract.scoring import Evidence

from .block import DecisionIn, TrackOutcomes, TrackOutcomesInput


def test_ledger_keeps_the_route() -> None:
    ctx = make_context()
    item = DecisionIn(
        deduction_id="D001",
        agreement_ids=["A001"],
        finding="invalid",
        reason="wrong_stores",
        disputable_amount=130000,
        route="auto_filed",
        evidence=[Evidence(source="agreements", id="A001", quote="- stores: S001")],
    )
    out = TrackOutcomes().run(TrackOutcomesInput(decisions=[item]), ctx).output
    assert out.results[0].route == "auto_filed"
    assert "Filed automatically: 1" in out.summary
