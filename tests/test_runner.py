"""The runner end to end, on freshly generated sample data, with no model."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from contract.model import FakeModel, Message
from contract.record import RunRecord
from contract.scoring import load_key, load_results
from examples.sample_reviews.data.generate import generate
from examples.sample_reviews.research.eval import evaluate
from usecase.run import ROOT, load_usecase, run_usecase

SAMPLE = ROOT / "examples" / "sample_reviews" / "usecase.yaml"


@pytest.fixture(scope="module")
def sample_data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("sample_data")
    generate(seed=7, out=out)
    return out


def test_generator_layout(sample_data: Path) -> None:
    assert (sample_data / "_key" / "answer_key.json").exists()
    assert not (sample_data / "answer_key.json").exists()
    meta = json.loads((sample_data / "meta.json").read_text())
    assert set(meta) == {"statement", "seed", "as_of_date", "params"}
    key = load_key(sample_data)
    assert set(key.records) == {"reviews", "products"}


def test_unattended_run_writes_results_json(sample_data: Path, tmp_path: Path) -> None:
    out = tmp_path / "results.json"
    result = run_usecase(
        SAMPLE,
        data_dir=sample_data,
        model=None,
        unattended=True,
        results_out=out,
        runs_dir=tmp_path,
        log=lambda _: None,
    )
    record = result.record
    assert record.status == "ok" and record.dry_run and record.unattended

    # The approval step was recorded as pending, nobody was asked, nothing written.
    approval = record.steps[5]
    assert approval.status == "pending"
    assert approval.approval is not None and approval.approval.how == "pending"
    summary_record = record.steps[6].record
    assert summary_record is not None
    assert [w.kind for w in summary_record.writes] == ["planned_file_write"]

    # results.json has the agreed shape, ids, predictions and evidence.
    raw = json.loads(out.read_text())
    assert set(raw) == {
        "statement",
        "records",
        "cost_usd",
        "runtime_s",
        "model_calls",
        "complete",
        "errors",
    }
    assert raw["complete"] is True and raw["errors"] == []
    results = load_results(out)
    products = {r.model_dump()["product_id"]: r for r in results.records["products"]}
    key = load_key(sample_data)
    planted = {k["product_id"] for k in key.records["products"] if k["problem"]}
    called = {pid for pid, r in products.items() if r.model_dump()["problem"]}
    assert called == planted
    assert all(products[pid].evidence for pid in planted)
    assert len(results.records["reviews"]) == len(key.records["reviews"])
    assert list(raw["records"]["products"][0])[-1] == "evidence"

    assert result.record_path is not None
    RunRecord.model_validate_json(result.record_path.read_text())


def test_unattended_must_be_dry_run(sample_data: Path) -> None:
    with pytest.raises(ValueError):
        run_usecase(SAMPLE, data_dir=sample_data, dry_run=False, unattended=True)


def test_live_run_denied_at_approval_writes_nothing(
    sample_data: Path, tmp_path: Path
) -> None:
    result = run_usecase(
        SAMPLE,
        data_dir=sample_data,
        dry_run=False,
        approve="ask",
        model=None,
        runs_dir=tmp_path,
        log=lambda _: None,
        ask=lambda _question: "n",
    )
    assert result.record.status == "stopped"
    assert result.record.steps[-1].status == "denied"
    assert "summary" not in result.outputs


def test_bad_setting_fails_the_run_with_a_clear_error(
    sample_data: Path, tmp_path: Path
) -> None:
    result = run_usecase(
        SAMPLE,
        data_dir=sample_data,
        model=None,
        overrides={"themes": {"no_such_setting": 1}},
        runs_dir=tmp_path,
        log=lambda _: None,
    )
    assert result.record.status == "failed"
    assert "unknown setting" in (result.record.steps[-1].error or "")


def test_your_usecase_yaml_is_valid() -> None:
    # Holds whatever steps you add: it only checks that the file parses.
    usecase = load_usecase(ROOT / "usecase" / "usecase.yaml")
    assert usecase.name


def test_a_usecase_with_no_steps_runs(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    (data / "items.csv").write_text("item_id,qty\nA,1\n", encoding="utf-8")
    yaml_path = tmp_path / "usecase.yaml"
    yaml_path.write_text("name: empty\nsteps: []\nresults: {}\n", encoding="utf-8")
    out = tmp_path / "results.json"
    result = run_usecase(
        yaml_path,
        data_dir=data,
        model=None,
        unattended=True,
        results_out=out,
        runs_dir=tmp_path,
        log=lambda _: None,
    )
    assert result.record.status == "ok"
    assert json.loads(out.read_text())["records"] == {}
    assert (tmp_path / "spend.csv").read_text().startswith("run_id,")


def test_missing_data_dir_fails_the_run(tmp_path: Path) -> None:
    lines: list[str] = []
    result = run_usecase(
        SAMPLE,
        data_dir=tmp_path / "no_such_dir",
        model=None,
        unattended=True,
        results_out=tmp_path / "results.json",
        runs_dir=tmp_path,
        log=lines.append,
    )
    assert result.record.status == "failed"
    assert result.record.steps == []
    assert not (tmp_path / "results.json").exists()
    assert any("does not exist" in line for line in lines)


def test_a_failed_step_still_writes_partial_results(
    sample_data: Path, tmp_path: Path
) -> None:
    out = tmp_path / "results.json"
    result = run_usecase(
        SAMPLE,
        data_dir=sample_data,
        model=None,
        unattended=True,
        overrides={"evidence": {"no_such_setting": 1}},
        results_out=out,
        runs_dir=tmp_path,
        log=lambda _: None,
    )
    assert result.record.status == "failed"
    results = load_results(out)
    assert not results.complete and results.errors
    assert results.records["reviews"]  # built before the failure
    assert results.records["products"] == []  # its step never ran


def test_missing_graph_file_means_no_graph(sample_data: Path, tmp_path: Path) -> None:
    yaml_path = tmp_path / "usecase.yaml"
    yaml_path.write_text(
        SAMPLE.read_text().replace(
            'graph: "{data_dir}/graph.json"', 'graph: "{data_dir}/missing.json"'
        )
    )
    lines: list[str] = []
    result = run_usecase(
        yaml_path,
        data_dir=sample_data,
        model=None,
        unattended=True,
        runs_dir=tmp_path,
        log=lines.append,
    )
    assert any("running without a graph" in line for line in lines)
    assert result.record.steps  # it ran instead of crashing


def test_sample_eval_passes_offline(sample_data: Path, tmp_path: Path) -> None:
    scores = evaluate(sample_data, tmp_path, model=None, runs_dir=tmp_path)
    assert [s.name for s in scores] == ["results.json"]
    assert scores[0].passed, scores[0]
    assert (tmp_path / "results.json").exists()
    assert "Problem recall" in (tmp_path / "scorecard.md").read_text()


def test_sample_eval_with_a_scripted_model(sample_data: Path, tmp_path: Path) -> None:
    """Drive the model path (batch tagging + agent) without a real provider."""
    key = load_key(sample_data)
    themes = {r["review_id"]: r["theme"] for r in key.records["reviews"]}
    planted = {r["product_id"] for r in key.records["products"] if r["problem"]}

    def reply(messages: list[Message]) -> str:
        system, last = messages[0].content, messages[-1].content
        if "tag customer reviews" in system:
            ids = re.findall(r"^(R\d+)\t", last, flags=re.MULTILINE)
            return json.dumps(
                {"tags": [{"review_id": i, "theme": themes[i]} for i in ids]}
            )
        product = re.findall(r"Product (P\d+)", messages[1].content)[0]
        args = {
            "verdict": "confirmed" if product in planted else "dropped",
            "reason": "scripted",
            "quotes": ["Leaks from the bottom every time."],
        }
        return json.dumps({"thought": "", "tool": "final_answer", "args": args})

    model = FakeModel([reply] * 200)
    scores = evaluate(sample_data, tmp_path, model=model, runs_dir=tmp_path)
    assert [s.name for s in scores] == ["results.json", "offline baseline"]
    assert scores[0].theme_accuracy == 1.0
    assert scores[0].model_calls > 0
    assert scores[0].problem_recall == 1.0 and scores[0].problem_precision == 1.0
