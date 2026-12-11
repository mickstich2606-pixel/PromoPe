from pathlib import Path

from contract.block import make_context
from contract.store import Store

from .block import MatchDeductions, MatchDeductionsInput

TERMS = """
# Agreement A001

## Terms
- agreement_id: A001
- retailer_id: R01
- promo_code: PC-1001
- mechanic: display
- start_date: 2026-01-01
- end_date: 2026-06-30
- monthly_fee_inr: 50000
- compliance_threshold_pct: 80
- stores: S001|S002
- products: P001
"""


def test_a_space_in_the_code_still_matches(tmp_path: Path) -> None:
    folder = tmp_path / "agreements"
    folder.mkdir()
    (folder / "A001.md").write_text(TERMS, encoding="utf-8")
    (tmp_path / "stores.csv").write_text(
        "store_id,retailer_id,region,cluster\nS001,R01,North,R01-NORTH-01\nS002,R01,North,R01-NORTH-01\n",
        encoding="utf-8",
    )
    (tmp_path / "deductions.csv").write_text(
        "deduction_id,retailer_id,invoice_id,date,period_start,period_end,amount,stores_cited,reference_text\n"
        'D001,R01,INV1,2026-01-08,2026-01-01,2026-01-31,50000,S001|S002,"Trade deduction for A 001"\n',
        encoding="utf-8",
    )
    store = Store()
    store.load_dir(tmp_path)
    ctx = make_context(store=store)
    out = MatchDeductions().run(MatchDeductionsInput(), ctx).output
    assert out.matches[0].agreement_ids == ["A001"]
