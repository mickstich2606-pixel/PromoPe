"""The normal input, clean tables, and decision path stay connected."""

from pathlib import Path

from blocks.check_proof.block import CheckProof, CheckProofInput
from blocks.load_sources.block import LoadSources, LoadSourcesInput
from blocks.match_deductions.block import MatchDeductions, MatchDeductionsInput
from blocks.read_agreements.block import ReadAgreements, ReadAgreementsInput
from contract.block import make_context
from contract.store import Store
from shelfguard.normalization import parse_date


def test_freeform_amendment_and_bad_date_keep_both_deductions(tmp_path: Path) -> None:
    assert parse_date("05/14/2026") == parse_date("2026-05-14")
    assert parse_date("02/03/2026") is None
    (tmp_path / "agreements").mkdir()
    (tmp_path / "agreements" / "A001.md").write_text(
        """# A001
| Term | Detail |
|---|---|
| Retailer | Shop (R001) |
| Stores | S0001 and S0002 |
| Products | P0001 |
| Mechanic | End-cap display |
| Term | Jan 2026 to Feb 2026 |
| Monthly fee | INR 100000 |
| Compliance threshold | 60 percent |
| Promotion code | NV-R001-26-1234 |
""",
        encoding="utf-8",
    )
    (tmp_path / "agreements" / "A001_amend_1.md").write_text(
        "# Amendment 1 to A001\nNew monthly fee: INR 1.2 lakh.\nSigned on 2025-12-20.\n",
        encoding="utf-8",
    )
    (tmp_path / "stores.csv").write_text(
        "store_id,retailer_id,region,cluster\nS0001,R001,North,R001-N-01\nS0002,R001,North,R001-N-01\n",
        encoding="utf-8",
    )
    (tmp_path / "retailers.csv").write_text(
        "retailer_id,name\nR001,Shop\n", encoding="utf-8"
    )
    (tmp_path / "products.csv").write_text(
        "product_id,brand,category,list_price\nP0001,Brand,beverages,100\n",
        encoding="utf-8",
    )
    (tmp_path / "deductions.csv").write_text(
        "deduction_id,retailer_id,invoice_id,date,period_start,period_end,amount,stores_cited,reference_text\n"
        "D0001,R001,I1,2026-02-05,2026-01-01,2026-01-31,150000,S0001|S0002,NV R001 26 1234\n"
        'D0002,R001,I2,"Feb 30, 2026",2026-02-01,2026-02-28,50000,S0001,Unknown\n',
        encoding="utf-8",
    )
    (tmp_path / "visits.csv").write_text(
        "visit_id,store_id,date,display_present,shelf_share_pct,promo_price_seen,out_of_stock,rep_notes\n"
        "V00001,S0001,2026-01-10,true,,false,false,Setup done\n"
        "V00002,S0002,2026-01-10,true,,false,false,Setup done\n",
        encoding="utf-8",
    )
    (tmp_path / "sales_weekly.csv").write_text(
        "week,store_id,product_id,units,price\n2026-01-05,S0001,P0001,10,90\n",
        encoding="utf-8",
    )
    (tmp_path / "meta.json").write_text(
        '{"params":{"auto_file_limit_inr":200000}}', encoding="utf-8"
    )
    store = Store()
    store.load_dir(tmp_path)
    ctx = make_context(store=store)
    loaded = LoadSources().run(LoadSourcesInput(), ctx).output
    assert (loaded.deductions, loaded.visits, loaded.sales) == (2, 2, 1)
    assert store.query("SELECT count(*) AS n FROM clean.deductions")[0]["n"] == 2
    assert store.query("SELECT issue FROM clean.quality_issues") == [
        {"issue": "invalid_date"}
    ]
    assert ReadAgreements().run(ReadAgreementsInput(), ctx).output.agreements == 1
    assert (
        store.query("SELECT monthly_fee_inr FROM clean.agreements")[0][
            "monthly_fee_inr"
        ]
        == 120000
    )
    matched = MatchDeductions().run(MatchDeductionsInput(), ctx).output.matches
    decisions = (
        CheckProof()
        .run(CheckProofInput(matches=[item.model_dump() for item in matched]), ctx)
        .output.decisions
    )
    assert [
        (item.finding, item.reason, item.disputable_amount, item.route)
        for item in decisions
    ] == [
        ("partial", "over_fee", 30000, "auto_filed"),
        ("no_agreement", "", 0, "analyst"),
    ]
