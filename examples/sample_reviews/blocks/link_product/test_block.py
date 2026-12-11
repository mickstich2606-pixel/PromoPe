from __future__ import annotations

from datetime import date

from contract.block import make_context
from contract.store import Store

from .block import LinkProduct, LinkProductInput, TaggedReview


def test_links_known_products_and_reports_unknown() -> None:
    store = Store()
    store.load_rows(
        "raw.products",
        [
            {
                "product_id": "P1",
                "name": "Kettle A1",
                "category": "kitchen",
                "supplier_id": "S1",
            }
        ],
    )
    store.load_rows("raw.suppliers", [{"supplier_id": "S1", "name": "Northwind"}])
    reviews = [
        TaggedReview(
            review_id=rid,
            product_id=pid,
            created_at=date(2026, 11, 2),
            rating=1,
            text="Broke.",
            theme="defect",
        )
        for rid, pid in [("R1", "P1"), ("R2", "P9")]
    ]
    result = LinkProduct().run(
        LinkProductInput(reviews=reviews), make_context(store=store)
    )
    assert [r.supplier_name for r in result.output.reviews] == ["Northwind"]
    assert result.output.unlinked == ["R2"]
    assert result.record.decisions[0].subject == "unlinked reviews"
