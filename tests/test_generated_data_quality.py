"""The independent generator plants review cases that the clean quality step finds."""

from __future__ import annotations

import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

from blocks.check_data_quality.block import CheckDataQuality, CheckDataQualityInput
from blocks.load_sources.block import LoadSources, LoadSourcesInput
from blocks.read_agreements.block import ReadAgreements, ReadAgreementsInput
from contract.block import make_context
from contract.store import Store


def test_generated_quality_cases_are_reported_without_dropping_rows(
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "seed1"
    subprocess.run(
        [sys.executable, "data/generate.py", "--seed", "45", "--out", str(data_dir)],
        check=True,
        cwd=Path(__file__).resolve().parents[1],
    )
    cases = json.loads((data_dir / "quality_cases.json").read_text(encoding="utf-8"))
    key = json.loads(
        (data_dir / "_key" / "answer_key.json").read_text(encoding="utf-8")
    )
    findings = Counter(row["finding"] for row in key["records"]["deductions"])
    assert findings["invalid"] + findings["partial"] == 180

    store = Store()
    store.load_dir(data_dir)
    ctx = make_context(store=store)
    LoadSources().run(LoadSourcesInput(), ctx)
    ReadAgreements().run(ReadAgreementsInput(), ctx)
    quality = CheckDataQuality().run(CheckDataQualityInput(), ctx).output
    assert quality.issues > 0
    issues = {
        (row["record_id"], row["issue"])
        for row in store.query("SELECT record_id, issue FROM clean.quality_issues")
    }
    assert not any(code == "missing_amendment_date" for _record, code in issues)
    assert (cases["invalid_date_deduction"], "invalid_date") in issues
    assert (cases["incomplete_unknown_store_agreement"], "unknown_store") in issues
    assert (
        cases["incomplete_unknown_store_agreement"],
        "missing_mandatory_term",
    ) in issues
    assert (cases["reversed_date_agreement"], "date_order_mismatch") in issues
    assert (cases["missing_date_amendment"], "missing_amended_date_value") in issues
    assert store.query(
        "SELECT date FROM clean.deductions WHERE deduction_id = ?",
        [cases["mixed_date_deduction"]],
    ) == [{"date": "2026-05-14"}]
    for table in (
        "retailers",
        "stores",
        "products",
        "deductions",
        "visits",
        "sales_weekly",
    ):
        raw = store.query(f"SELECT count(*) AS n FROM raw.{table}")[0]["n"]
        clean = store.query(f"SELECT count(*) AS n FROM clean.{table}")[0]["n"]
        assert clean == raw
