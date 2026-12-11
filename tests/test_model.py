from __future__ import annotations

import pytest
from pydantic import BaseModel

from contract.model import (
    AnthropicModel,
    Budget,
    BudgetExceeded,
    FakeModel,
    Message,
    ModelOutputError,
    OpenAIModel,
    make_model,
)


class Answer(BaseModel):
    label: str
    score: int


def test_plain_text() -> None:
    model = FakeModel(["hello"])
    response = model.complete([{"role": "user", "content": "hi"}])
    assert response.parsed == "hello"
    assert len(model.calls) == 1


def test_structured_output_with_code_fence() -> None:
    model = FakeModel(['```json\n{"label": "a", "score": 3}\n```'])
    response = model.complete([{"role": "user", "content": "x"}], schema=Answer)
    assert response.parsed == Answer(label="a", score=3)
    assert not response.repaired


def test_repairs_once_with_the_error() -> None:
    model = FakeModel(['{"label": "a"}', '{"label": "a", "score": 1}'])
    response = model.complete([{"role": "user", "content": "x"}], schema=Answer)
    assert response.parsed.score == 1
    assert response.repaired
    assert model.calls[-1].repaired
    repair_prompt = model.seen[-1][-1].content
    assert "did not validate" in repair_prompt and "score" in repair_prompt


def test_gives_up_after_one_repair() -> None:
    model = FakeModel(["not json", "still not json"])
    with pytest.raises(ModelOutputError):
        model.complete([{"role": "user", "content": "x"}], schema=Answer)
    assert len(model.calls) == 2


def test_schema_goes_into_the_system_prompt() -> None:
    model = FakeModel(['{"label": "a", "score": 1}'])
    model.complete(
        [{"role": "system", "content": "Be brief."}, {"role": "user", "content": "x"}],
        schema=Answer,
    )
    system = model.seen[0][0].content
    assert system.startswith("Be brief.") and '"score"' in system


def test_budget_cap_and_cost() -> None:
    budget = Budget(cap_usd=0.001)
    model = FakeModel(
        ["x" * 4000, "y"], budget=budget, price_in_per_mtok=1.0, price_out_per_mtok=1.0
    )
    model.complete([{"role": "user", "content": "q" * 4000}])
    assert model.calls[0].cost_usd > 0
    assert budget.spent_usd >= budget.cap_usd
    with pytest.raises(BudgetExceeded):
        model.complete([{"role": "user", "content": "again"}])


def test_factory_is_offline_without_provider() -> None:
    assert make_model({}) is None
    assert make_model({"MODEL_PROVIDER": "none"}) is None


def test_factory_rejects_unknown_provider() -> None:
    with pytest.raises(RuntimeError):
        make_model({"MODEL_PROVIDER": "mystery"})


# The providers cloud ops issues. These build clients only; no network call is made.


def test_azure_endpoint_becomes_a_base_url() -> None:
    from contract.model import azure_base_url

    issued = "https://team-x.services.ai.azure.com/openai/v1/responses"
    assert azure_base_url(issued) == "https://team-x.services.ai.azure.com/openai/v1/"
    assert azure_base_url("https://team-x.services.ai.azure.com") == (
        "https://team-x.services.ai.azure.com/openai/v1/"
    )


def test_factory_builds_azure_openai() -> None:
    pytest.importorskip("openai", reason="openai extra not installed")
    model = make_model(
        {
            "MODEL_PROVIDER": "azure",
            "AZURE_OPENAI_ENDPOINT": "https://team-x.services.ai.azure.com/openai/v1/responses",
            "AZURE_OPENAI_API_KEY": "test-key",
        }
    )
    assert model is not None
    assert isinstance(model, OpenAIModel)
    assert model.label == "azure:gpt-6.2-sol"
    assert (
        str(model._client.base_url) == "https://team-x.services.ai.azure.com/openai/v1/"
    )


def test_factory_builds_bedrock_claude() -> None:
    pytest.importorskip("boto3", reason="bedrock extra not installed")
    model = make_model({"MODEL_PROVIDER": "bedrock", "AWS_REGION": "us-east-1"})
    assert model is not None
    assert isinstance(model, AnthropicModel)
    assert model.label == "bedrock:global.anthropic.claude-sonnet-5-5"
    assert type(model._client).__name__ == "AnthropicBedrock"


def test_factory_builds_foundry_claude() -> None:
    pytest.importorskip("anthropic", reason="anthropic extra not installed")
    model = make_model(
        {
            "MODEL_PROVIDER": "foundry",
            "ANTHROPIC_FOUNDRY_RESOURCE": "example",
            "ANTHROPIC_FOUNDRY_API_KEY": "test-key",
        }
    )
    assert model is not None
    assert model.label == "foundry:claude-sonnet-5-5"


def test_factory_names_the_missing_setting() -> None:
    with pytest.raises(RuntimeError, match="AZURE_OPENAI_API_KEY"):
        make_model(
            {
                "MODEL_PROVIDER": "azure",
                "AZURE_OPENAI_ENDPOINT": "https://x.services.ai.azure.com",
            }
        )


def test_unset_price_is_flagged() -> None:
    pytest.importorskip("openai", reason="openai extra not installed")
    env = {
        "MODEL_PROVIDER": "azure",
        "AZURE_OPENAI_ENDPOINT": "https://x.services.ai.azure.com",
        "AZURE_OPENAI_API_KEY": "k",
    }
    model = make_model(env)
    assert model is not None and "MODEL_PRICE_PER_MTOK" in model.price_note
    priced = make_model({**env, "MODEL_PRICE_PER_MTOK": "1.5,6"})
    assert priced is not None and priced.price_note == ""


def test_provider_errors_become_model_errors() -> None:
    from contract.model import ModelError

    def stuck(_messages: list[Message]) -> str:
        raise TimeoutError("read timed out")

    model = FakeModel([stuck])
    with pytest.raises(ModelError, match="TimeoutError"):
        model.complete([{"role": "user", "content": "x"}])


def test_clients_get_a_timeout() -> None:
    pytest.importorskip("openai", reason="openai extra not installed")
    env = {
        "MODEL_PROVIDER": "azure",
        "AZURE_OPENAI_ENDPOINT": "https://x.services.ai.azure.com",
        "AZURE_OPENAI_API_KEY": "k",
        "MODEL_TIMEOUT_S": "15",
    }
    model = make_model(env)
    assert isinstance(model, OpenAIModel)
    assert model._client.timeout == 15.0 and model._client.max_retries == 1
