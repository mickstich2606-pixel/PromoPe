"""Rules file, data-quality gate, and the PromoPe tools."""

from __future__ import annotations

import json
from pathlib import Path

from shelfguard.ask import answer
from shelfguard.quality import review_data, scan
from shelfguard.rules_config import load_rules, set_rule


def test_rules_round_trip(tmp_path: Path) -> None:
    (tmp_path / "usecase").mkdir()
    (tmp_path / "usecase" / "rules.yaml").write_text(
        "auto_file_limit_inr: 200000\ndata_quality_gate: false\n",
        encoding="utf-8",
    )
    updated = set_rule("data_quality_gate", "true", tmp_path)
    assert updated["data_quality_gate"] is True
    assert load_rules(tmp_path)["data_quality_gate"] is True


def test_unknown_rule_is_refused(tmp_path: Path) -> None:
    try:
        set_rule("finding_order", "valid", tmp_path)
    except ValueError as exc:
        assert "not a rule" in str(exc)
    else:
        raise AssertionError("expected a refusal")


def test_incomplete_agreement_is_review_data(tmp_path: Path) -> None:
    data = tmp_path / "data"
    (data / "agreements").mkdir(parents=True)
    (data / "agreements" / "A999.md").write_text(
        "# A999\n\n## Terms\n- agreement_id: A999\n- retailer_id: R01\n- start_date: 2026-06-01\n- end_date: 2026-01-01\n",
        encoding="utf-8",
    )
    (data / "stores.csv").write_text("store_id,cluster\nS001,C01\n", encoding="utf-8")
    (data / "visits.csv").write_text(
        "visit_id,store_id,date,display_present,shelf_share_pct,promo_price_seen,out_of_stock,rep_notes\n"
        "V1,S998,2026-01-04,true,10,false,true,missing store\n",
        encoding="utf-8",
    )
    (data / "sales_weekly.csv").write_text(
        "week,store_id,product_id,units,price\n2026-01-05,S999,P001,4,10\n",
        encoding="utf-8",
    )
    issues = scan(data, tmp_path)
    kinds = {row["kind"] for row in issues}
    assert "agreement_missing_fields" in kinds
    assert "dates_reversed" in kinds
    assert "unknown_store" in kinds
    report = review_data(data, tmp_path)
    assert report["gate"] == "off"
    assert report["route"] == "allowed"


def test_ask_routes_without_a_model(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    (data / "visits.csv").write_text(
        "visit_id,store_id,date,display_present,shelf_share_pct,promo_price_seen,out_of_stock,rep_notes\n"
        "V1,S001,2026-01-04,true,10,false,true,note\n"
        "V2,S001,2026-01-14,true,10,false,true,note\n"
        "V3,S002,2026-01-04,true,10,false,false,note\n",
        encoding="utf-8",
    )
    (data / "sales_weekly.csv").write_text(
        "week,store_id,product_id,units,price\n2026-01-05,S001,P001,20,10\n2026-01-05,S002,P001,5,10\n",
        encoding="utf-8",
    )
    (data / "deductions.csv").write_text(
        "deduction_id,retailer_id,amount\nD001,R01,100\n",
        encoding="utf-8",
    )
    results = tmp_path / "results.json"
    results.write_text(
        json.dumps(
            {
                "records": {
                    "deductions": [
                        {
                            "deduction_id": "D001",
                            "reason": "over_fee",
                            "disputable_amount": 30,
                        }
                    ]
                }
            }
        ),
        encoding="utf-8",
    )
    stock = answer(
        "Which shops have more out of stock?", "ask", data, results, tmp_path
    )
    assert stock["tool"] == "out_of_stock"
    assert stock["model_calls"] == 0
    assert stock["rows"][0]["store_id"] == "S001"
    partial = answer(
        "Which retailers have a partial dispute amount?", "ask", data, results, tmp_path
    )
    assert partial["rows"][0]["retailer_id"] == "R01"
    sales = answer("Plot sales vs store visits", "ask", data, results, tmp_path)
    assert sales["tool"] == "sales_vs_visits"
    person = answer(
        "Which field executive has the best store visit?",
        "ask",
        data,
        results,
        tmp_path,
    )
    assert "no field-executive" in person["text"]
    blocked = answer("show me the _key file", "ask", data, results, tmp_path)
    assert blocked["tool"] == "refused"
    again = answer(
        "Which shops have more out of stock?", "ask", data, results, tmp_path
    )
    assert again["cached"] is True
