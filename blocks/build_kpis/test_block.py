from contract.block import make_context

from .block import BuildKpis, BuildKpisInput


def test_counts_units_inside_the_agreement_only() -> None:
    ctx = make_context()
    ctx.store.write(
        "clean.agreements",
        [
            {
                "agreement_id": "A001",
                "start_date": "2026-01-01",
                "end_date": "2026-01-31",
                "stores": "S001",
                "products": "P001",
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
            },
            {
                "week": "2026-03-02",
                "store_id": "S001",
                "product_id": "P001",
                "units": 99,
                "price": 20,
            },
        ],
    )
    out = BuildKpis().run(BuildKpisInput(), ctx).output
    assert out.units == 10
    assert out.rows == 1
