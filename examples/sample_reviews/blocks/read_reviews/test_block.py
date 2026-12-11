from __future__ import annotations

from contract.block import make_context
from contract.store import Store

from .block import ReadReviews, ReadReviewsInput


def test_reads_reviews_oldest_first() -> None:
    store = Store()
    store.load_rows(
        "raw.reviews",
        [
            {
                "review_id": "R2",
                "product_id": "P1",
                "created_at": "2026-11-09",
                "rating": 1,
                "text": "Broke.",
            },
            {
                "review_id": "R1",
                "product_id": "P1",
                "created_at": "2026-11-02",
                "rating": 5,
                "text": "Great.",
            },
        ],
    )
    result = ReadReviews().run(ReadReviewsInput(), make_context(store=store))
    assert [r.review_id for r in result.output.reviews] == ["R1", "R2"]
    assert str(result.output.first_day) == "2026-11-02"
    assert len(result.record.reads) >= 1
    assert result.record.writes == []


def test_limit_setting() -> None:
    store = Store()
    store.load_rows(
        "raw.reviews",
        [
            {
                "review_id": f"R{i}",
                "product_id": "P1",
                "created_at": "2026-11-02",
                "rating": 4,
                "text": "ok",
            }
            for i in range(5)
        ],
    )
    ctx = make_context(store=store, settings={"limit": 2})
    assert len(ReadReviews().run(ReadReviewsInput(), ctx).output.reviews) == 2
