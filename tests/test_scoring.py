from __future__ import annotations

from pathlib import Path

import pytest

from contract.scoring import (
    AnswerKey,
    Results,
    accuracy,
    as_dicts,
    evidence_rate,
    guess_id_fields,
    join,
    load_key,
    load_results,
    precision_recall,
    write_key,
    write_results,
)

KEY = AnswerKey(
    statement=3,
    seed=1,
    records={
        "cases": [
            {"case_id": "C1", "late": True},
            {"case_id": "C2", "late": False},
            {"case_id": "C3", "late": True},
        ]
    },
)
RESULTS = Results.model_validate(
    {
        "statement": 3,
        "records": {
            "cases": [
                {"case_id": "C1", "late": True,
                 "evidence": [{"source": "orders", "id": "O1", "quote": "shipped 9 Nov"}]},
                {"case_id": "C2", "late": True, "evidence": []},
                {"case_id": "C9", "late": True, "evidence": []},
            ]
        },
        "cost_usd": 0.1,
        "runtime_s": 2.0,
        "model_calls": 3,
    }
)  # fmt: skip


def test_round_trip(tmp_path: Path) -> None:
    write_key(KEY, tmp_path)
    assert (tmp_path / "_key" / "answer_key.json").exists()
    assert load_key(tmp_path) == KEY
    path = write_results(RESULTS, tmp_path / "results.json")
    assert load_results(path) == RESULTS


def test_join_and_measures() -> None:
    key = KEY.records["cases"]
    assert guess_id_fields(key) == ["case_id"]
    joined = join(key, RESULTS.records["cases"], ["case_id"])
    assert joined.coverage == pytest.approx(2 / 3)
    assert [r["case_id"] for r in joined.extra] == ["C9"]
    assert accuracy(joined, "late") == pytest.approx(1 / 3)  # C3 missing counts wrong
    prf = precision_recall(joined, "late")
    assert (prf.tp, prf.fp, prf.fn) == (1, 2, 1)  # C2 wrong, C9 extra, C3 missed
    assert prf.precision == pytest.approx(1 / 3) and prf.recall == pytest.approx(0.5)
    records = as_dicts(RESULTS.records["cases"])
    assert evidence_rate(records) == pytest.approx(1 / 3)
    assert evidence_rate(records, with_quote=True) == pytest.approx(1 / 3)


def test_join_needs_id_fields() -> None:
    with pytest.raises(ValueError):
        join(KEY.records["cases"], [], [])


def test_list_fields_are_compared_as_sets() -> None:
    from contract.scoring import accuracy, join, same_value

    assert same_value(["A2", "A1"], ["A1", "A2"])
    assert not same_value(["A1"], ["A1", "A2"])
    key = [{"d_id": "D1", "agreement_ids": ["A1", "A2"]}]
    got = [{"d_id": "D1", "agreement_ids": ["A2", "A1"], "evidence": []}]
    assert accuracy(join(key, got, ["d_id"]), "agreement_ids") == 1.0
