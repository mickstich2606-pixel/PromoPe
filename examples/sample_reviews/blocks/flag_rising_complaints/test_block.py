from __future__ import annotations

from datetime import date, timedelta

from contract.block import make_context

from .block import FlagInput, FlagRisingComplaints, Review, two_proportion_z

START = date(2026, 11, 2)


def _reviews(pid: str, per_week: int, complaints_by_week: list[int]) -> list[Review]:
    rows = []
    for week, complaints in enumerate(complaints_by_week):
        for i in range(per_week):
            rows.append(
                Review(
                    review_id=f"{pid}-{week}-{i}",
                    product_id=pid,
                    product_name=pid,
                    supplier_id="S1",
                    created_at=START + timedelta(days=7 * week),
                    theme="defect" if i < complaints else "praise",
                )
            )
    return rows


def test_z_is_zero_without_data() -> None:
    assert two_proportion_z(0, 0, 3, 10) == 0.0


def test_flags_rise_not_steady_or_small() -> None:
    reviews = (
        _reviews("RISING", 20, [2, 2, 8, 12])
        + _reviews("STEADY", 20, [7, 7, 7, 7])
        + _reviews("SMALL", 3, [0, 0, 2, 2])
    )
    result = FlagRisingComplaints().run(FlagInput(reviews=reviews), make_context())
    assert [f.product_id for f in result.output.flags] == ["RISING"]
    assert result.output.products_checked == 3
    assert result.record.decisions[0].subject == "RISING"


def test_settings_change_the_window() -> None:
    reviews = _reviews("LATE", 20, [2, 2, 2, 14])
    ctx = make_context(settings={"recent_weeks": 1})
    result = FlagRisingComplaints().run(FlagInput(reviews=reviews), ctx)
    assert [f.product_id for f in result.output.flags] == ["LATE"]
