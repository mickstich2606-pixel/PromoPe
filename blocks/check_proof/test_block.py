import json
from pathlib import Path

from contract.block import make_context
from contract.model import FakeModel
from contract.store import Store

from .block import CheckProof, CheckProofInput, MatchIn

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
- stores: S001
- products: P001
"""


def _store(tmp_path: Path) -> Store:
    folder = tmp_path / "agreements"
    folder.mkdir()
    (folder / "A001.md").write_text(TERMS, encoding="utf-8")
    (tmp_path / "stores.csv").write_text(
        "store_id,retailer_id,region,cluster\nS001,R01,North,R01-NORTH-01\nS009,R01,North,R01-NORTH-01\n",
        encoding="utf-8",
    )
    (tmp_path / "deductions.csv").write_text(
        "deduction_id,retailer_id,invoice_id,date,period_start,period_end,amount,stores_cited,reference_text\n"
        'D001,R01,INV1,2026-01-08,2026-01-01,2026-01-31,50000,S009,"Trade deduction for A001"\n',
        encoding="utf-8",
    )
    (tmp_path / "visits.csv").write_text(
        "visit_id,store_id,date,display_present,shelf_share_pct,promo_price_seen,out_of_stock,rep_notes\n"
        "V000001,S001,2026-01-04,true,30,false,false,\n",
        encoding="utf-8",
    )
    (tmp_path / "meta.json").write_text(
        '{"statement": 3, "seed": 1, "as_of_date": "2026-12-31", "params": {"auto_file_limit_inr": 200000}}\n',
        encoding="utf-8",
    )
    store = Store()
    store.load_dir(tmp_path)
    return store


def test_a_store_off_the_agreement_is_invalid(tmp_path: Path) -> None:
    ctx = make_context(store=_store(tmp_path), settings={"method": "rules"})
    out = (
        CheckProof()
        .run(
            CheckProofInput(
                matches=[MatchIn(deduction_id="D001", agreement_ids=["A001"])]
            ),
            ctx,
        )
        .output
    )
    assert out.decisions[0].finding == "invalid"
    assert out.decisions[0].reason == "wrong_stores"
    assert out.decisions[0].route == "auto_filed"
    assert out.agent_checks == 0


def test_agent_disagreement_keeps_the_rule(tmp_path: Path) -> None:
    script = [
        json.dumps(
            {
                "thought": "",
                "tool": "final_answer",
                "args": {"finding": "valid", "reason": "", "disputable_amount": 0},
            }
        )
    ]
    ctx = make_context(
        store=_store(tmp_path),
        model=FakeModel(script),
        settings={"method": "agent", "agent_case_cap": 1, "agent_step_cap": 2},
    )
    out = (
        CheckProof()
        .run(
            CheckProofInput(
                matches=[MatchIn(deduction_id="D001", agreement_ids=["A001"])]
            ),
            ctx,
        )
        .output
    )
    assert out.decisions[0].reason == "wrong_stores"
    assert out.agent_checks == 1
