from contract.block import make_context

from .block import LoadSources, LoadSourcesInput


def test_copies_the_raw_tables() -> None:
    ctx = make_context()
    ctx.store.load_rows(
        "raw.deductions",
        [
            {
                "deduction_id": "D001",
                "retailer_id": "R01",
                "invoice_id": "INV1",
                "date": "2026-01-08",
                "period_start": "2026-01-01",
                "period_end": "2026-01-31",
                "amount": 1000,
                "stores_cited": "S001",
                "reference_text": "A001",
            }
        ],
    )
    ctx.store.load_rows(
        "raw.visits",
        [
            {
                "visit_id": "V000001",
                "store_id": "S001",
                "date": "2026-01-04",
                "display_present": True,
                "shelf_share_pct": 30,
                "promo_price_seen": False,
                "out_of_stock": False,
                "rep_notes": "",
            }
        ],
    )
    ctx.store.load_rows(
        "raw.sales_weekly",
        [
            {
                "week": "2026-01-05",
                "store_id": "S001",
                "product_id": "P001",
                "units": 10,
                "price": 20,
            }
        ],
    )
    out = LoadSources().run(LoadSourcesInput(), ctx).output
    assert (out.deductions, out.visits, out.sales) == (1, 1, 1)
    assert ctx.store.query("SELECT deduction_id FROM clean.deductions") == [
        {"deduction_id": "D001"}
    ]
