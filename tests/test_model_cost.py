"""Model spend: each task on its own deployment, no request paid for twice, no run repeated.

- Roles: AGENT_ / MATCH_ / CHAT_ / JUDGE_ settings point one task at another
  deployment; a task without them uses the main model, under the same budget.
- The answer cache: the same request is answered from runs/model_cache.sqlite with
  no tokens and no cost.
- The desk: a model run identical to the one on screen is reported as finished,
  not run again.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest

from contract.model import Budget, FakeModel, ModelError
from shelfguard.model_cache import ModelCache
from shelfguard.model_factory import (
    attach_cache,
    from_cache,
    make_model,
    make_models,
    model_label,
    role_env,
)

ROOT = Path(__file__).resolve().parents[1]
AZURE = {
    "MODEL_PROVIDER": "azure",
    "AZURE_OPENAI_ENDPOINT": "https://x.services.ai.azure.com/openai/v1/responses",
    "AZURE_OPENAI_API_KEY": "k",
    "MODEL_ID": "gpt-6.2-sol",
    "MODEL_PRICE_PER_MTOK": "2,10",
}


# ---------- the answer cache ----------


def test_the_same_request_is_not_paid_for_twice(tmp_path: Path) -> None:
    cache = ModelCache(tmp_path / "cache.sqlite")
    budget = Budget(cap_usd=1.0)
    first = attach_cache(
        FakeModel(
            ["answer"],
            budget=budget,
            price_in_per_mtok=2,
            price_out_per_mtok=10,
        ),
        cache,
    )
    ask = [{"role": "system", "content": "s"}, {"role": "user", "content": "q"}]
    paid = first.complete(ask)
    spent = budget.spent_usd
    assert paid.text == "answer" and not from_cache(paid.calls[0]) and spent > 0

    # A new model object on the same cache, with no scripted reply left to give:
    # it can only answer from the cache.
    again = attach_cache(
        FakeModel([], budget=budget, price_in_per_mtok=2, price_out_per_mtok=10),
        cache,
    )
    replay = again.complete(ask)
    assert replay.text == "answer"
    assert from_cache(replay.calls[0]) and replay.calls[0].cost_usd == 0
    assert replay.calls[0].input_tokens == 0 and budget.spent_usd == spent
    assert cache.stats() == {"answers": 1, "reused": 1}


def test_a_different_request_goes_to_the_model(tmp_path: Path) -> None:
    cache = ModelCache(tmp_path / "cache.sqlite")
    attach_cache(FakeModel(["one"]), cache).complete(
        [{"role": "user", "content": "q1"}]
    )
    model = attach_cache(FakeModel(["two"]), cache)
    reply = model.complete([{"role": "user", "content": "q2"}])
    assert reply.text == "two" and not from_cache(reply.calls[0])
    # Another deployment answering the same words is another request.
    other = attach_cache(FakeModel(["three"], model_id="other"), cache)
    assert other.complete([{"role": "user", "content": "q1"}]).text == "three"


def test_a_cached_answer_needs_no_budget(tmp_path: Path) -> None:
    cache = ModelCache(tmp_path / "cache.sqlite")
    attach_cache(FakeModel(["a"]), cache).complete([{"role": "user", "content": "q"}])
    spent = Budget(cap_usd=0.0)
    reply = attach_cache(FakeModel([], budget=spent), cache).complete(
        [{"role": "user", "content": "q"}]
    )
    assert from_cache(reply.calls[0])


def test_the_cache_is_on_unless_turned_off(tmp_path: Path) -> None:
    pytest.importorskip("openai", reason="openai extra not installed")
    on = make_model({**AZURE, "MODEL_CACHE_PATH": str(tmp_path / "c.sqlite")})
    assert (
        on is not None
        and on.cache is not None
        and on.cache.path == tmp_path / "c.sqlite"
    )
    off = make_model({**AZURE, "MODEL_CACHE": "off"})
    assert off is not None and off.cache is None


# ---------- one deployment per task ----------


def test_a_role_overrides_only_its_own_task() -> None:
    env = {
        **AZURE,
        "MATCH_MODEL_ID": "gpt-6-luna",
        "MATCH_MODEL_PRICE_PER_MTOK": "0.1,0.5",
    }
    assert model_label(env) == "azure:gpt-6.2-sol"
    assert model_label(env, "match") == "azure:gpt-6-luna"
    assert model_label(env, "agent") == "azure:gpt-6.2-sol"
    assert role_env(env, "match")["MODEL_PRICE_PER_MTOK"] == "0.1,0.5"


def test_another_model_does_not_inherit_the_main_price() -> None:
    env = {**AZURE, "CHAT_MODEL_ID": "gpt-6-luna"}
    assert "MODEL_PRICE_PER_MTOK" not in role_env(env, "chat")
    # The same model with only another budget keeps the price.
    same = {**AZURE, "CHAT_MODEL_BUDGET_USD": "1"}
    assert role_env(same, "chat")["MODEL_PRICE_PER_MTOK"] == "2,10"


def test_only_model_settings_are_taken_from_a_role_prefix() -> None:
    env = {**AZURE, "AGENT_NAME": "x", "AGENT_MODEL_ID": "gpt-6-luna"}
    seen = role_env(env, "agent")
    assert "NAME" not in seen and seen["MODEL_ID"] == "gpt-6-luna"


def test_the_run_models_share_one_budget() -> None:
    pytest.importorskip("openai", reason="openai extra not installed")
    env = {**AZURE, "MATCH_MODEL_ID": "gpt-6-luna", "MODEL_CACHE": "off"}
    models = make_models(env)
    assert models is not None
    assert models["agent"] is models["default"] and models["chat"] is models["default"]
    assert models["match"] is not models["default"]
    assert models["match"].label == "azure:gpt-6-luna"
    assert models["match"].budget is models["default"].budget
    assert make_models({}) is None


def test_an_unknown_role_is_refused() -> None:
    with pytest.raises(ModelError, match="unknown model role"):
        make_model(AZURE, role="planner")


def test_the_use_case_names_the_roles() -> None:
    from usecase.run import Step, load_usecase

    steps = {s.id: s for s in load_usecase(ROOT / "usecase" / "usecase.yaml").steps}
    assert steps["proof"].model_role == "agent"
    assert steps["matched"].model_role == "match"
    with pytest.raises(ValueError, match="model_role"):
        Step(id="x", block="b", model_role="planner")


# ---------- the desk does not repeat a finished run ----------


def _server() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "desk_server_cost", ROOT / "demo" / "server.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_fingerprint_follows_what_the_run_reads(tmp_path: Path) -> None:
    server = _server()
    (tmp_path / "deductions.csv").write_text("deduction_id\nD1\n", encoding="utf-8")
    config = {
        **server.DEFAULTS,
        "source": "folder",
        "folder": str(tmp_path),
        "use_model": True,
    }
    first = server.run_fingerprint(config)
    # What the run writes into the folder, and the answer key, are not inputs.
    (tmp_path / "graph.json").write_text("{}", encoding="utf-8")
    (tmp_path / "_key").mkdir()
    (tmp_path / "_key" / "answers.csv").write_text("x", encoding="utf-8")
    assert server.run_fingerprint(config) == first
    assert server.run_fingerprint({**config, "agent_case_cap": 5}) != first
    (tmp_path / "deductions.csv").write_text("deduction_id\nD2\n", encoding="utf-8")
    assert server.run_fingerprint(config) != first


def test_only_the_run_on_screen_counts_as_finished(tmp_path: Path) -> None:
    server = _server()
    server.LAST_RUN = tmp_path / "last.json"  # type: ignore[attr-defined]
    server.Handler.results_path = tmp_path / "results.json"
    server.Handler.results_path.write_text("{}", encoding="utf-8")
    assert server._already_finished("abc") is None
    last = {
        "fingerprint": "abc",
        "status": "done",
        "finished_at": "2026-12-14T10:00:00",
        "data_dir": str(tmp_path),
    }
    server.LAST_RUN.write_text(json.dumps(last), encoding="utf-8")
    assert server._already_finished("abc") is not None
    assert server._already_finished("other") is None
    server.Handler.results_path.unlink()
    assert server._already_finished("abc") is None
