"""Focused checks for the dedicated quality block."""

from blocks.check_data_quality.block import CheckDataQuality, CheckDataQualityInput
from contract.block import make_context
from contract.store import Store


def test_invalid_clean_date_is_reported_and_row_is_retained() -> None:
    store = Store()
    store.write(
        "clean.deductions",
        [
            {
                "deduction_id": "D001",
                "retailer_id": "R01",
                "invoice_id": "I001",
                "date": "Feb 30, 2026",
                "period_start": "2026-02-01",
                "period_end": "2026-02-28",
                "amount": "1000",
                "stores_cited": "S001",
                "reference_text": "Promotion fee",
            }
        ],
    )
    result = CheckDataQuality().run(CheckDataQualityInput(), make_context(store=store))
    assert result.output.issues >= 1
    assert {
        row["issue"] for row in store.query("SELECT issue FROM clean.quality_issues")
    } >= {"invalid_date"}
    assert store.query("SELECT count(*) AS n FROM clean.deductions") == [{"n": 1}]
