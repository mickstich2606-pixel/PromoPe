from pathlib import Path

from contract.block import make_context
from contract.store import Store

from .block import ReadAgreements, ReadAgreementsInput

TERMS = """
# Agreement A001

## Terms
- agreement_id: A001
- retailer_id: R01
- promo_code: PC-1001
- mechanic: price_cut
- start_date: 2026-01-01
- end_date: 2026-06-30
- monthly_fee_inr: 100000
- compliance_threshold_pct: 80
- cluster: R01-NORTH-01
- stores: S001|S002
- products: P001
"""

AMEND = """
# Amendment

## Terms
- agreement_id: A001
- amendment: 1
- stores: S001
"""


def test_amendment_replaces_only_the_stores(tmp_path: Path) -> None:
    folder = tmp_path / "agreements"
    folder.mkdir()
    (folder / "A001.md").write_text(TERMS, encoding="utf-8")
    (folder / "A001_amend_1.md").write_text(AMEND, encoding="utf-8")
    (tmp_path / "stores.csv").write_text(
        "store_id,retailer_id,region,cluster\nS001,R01,North,R01-NORTH-01\n",
        encoding="utf-8",
    )
    store = Store()
    store.load_dir(tmp_path)
    ctx = make_context(store=store)
    out = ReadAgreements().run(ReadAgreementsInput(), ctx).output
    assert out.agreements == 1
    row = ctx.store.query("SELECT stores, monthly_fee_inr FROM clean.agreements")[0]
    assert row["stores"] == "S001"
    assert int(row["monthly_fee_inr"]) == 100000
