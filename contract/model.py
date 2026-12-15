"""One interface for language models.

Blocks call `ctx.model.complete(...)`. They never create a model, never read an
API key and never pick a provider: the runner does that once, with `make_model()`.

`complete()` with a `schema` returns parsed, validated output. If the first reply
does not validate, it asks once more with the validation error (one repair). Every
call is counted (tokens, cost) and checked against a spending cap.
"""

from __future__ import annotations

import json
import os
from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Generic, Literal, TypeVar, overload

from pydantic import BaseModel, ValidationError

from contract.record import ModelCall

T = TypeVar("T", bound=BaseModel)
R = TypeVar("R")


class Message(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


MessageLike = Message | Mapping[str, str]


class ModelError(RuntimeError):
    """The model could not be called, or refused."""


class BudgetExceeded(ModelError):
    """The spending cap for this run is used up."""


class ModelOutputError(ModelError):
    """The reply did not validate, even after one repair."""


@dataclass
class Budget:
    """A spending cap shared by every call in a run.

    The check happens before each call, so the last call can overshoot the cap by
    the cost of one call.
    """

    cap_usd: float
    spent_usd: float = 0.0

    def check(self) -> None:
        if self.spent_usd >= self.cap_usd:
            raise BudgetExceeded(
                f"model budget used up: ${self.spent_usd:.4f} of ${self.cap_usd:.2f}"
            )


@dataclass
class RawReply:
    """What an adapter returns: text plus token counts."""

    text: str
    input_tokens: int
    output_tokens: int


@dataclass
class ModelResponse(Generic[R]):
    """The result of `complete()`: the parsed value, the raw text and the calls."""

    parsed: R
    text: str
    calls: list[ModelCall] = field(default_factory=list)

    @property
    def repaired(self) -> bool:
        return len(self.calls) > 1

    @property
    def cost_usd(self) -> float:
        return sum(c.cost_usd for c in self.calls)


def _schema_instruction(schema: type[BaseModel]) -> str:
    return (
        "Reply with one JSON object and nothing else. "
        "It must validate against this JSON schema:\n"
        + json.dumps(schema.model_json_schema())
    )


def _parse(text: str, schema: type[T]) -> T:
    """Find the JSON object in the reply and validate it."""
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end < start:
        raise ValueError("the reply contains no JSON object")
    return schema.model_validate(json.loads(text[start : end + 1]))


def _short_error(error: Exception, limit: int = 1500) -> str:
    text = str(error)
    return text if len(text) <= limit else text[:limit] + " ..."


class Model(ABC):
    """Base class for every model adapter. Subclasses implement `_send()` only."""

    provider: str = "base"

    def __init__(
        self,
        model_id: str,
        *,
        budget: Budget | None = None,
        price_in_per_mtok: float = 0.0,
        price_out_per_mtok: float = 0.0,
    ) -> None:
        self.model_id = model_id
        self.budget = budget if budget is not None else Budget(cap_usd=float("inf"))
        self.price_in_per_mtok = price_in_per_mtok
        self.price_out_per_mtok = price_out_per_mtok
        self.calls: list[ModelCall] = []
        self.price_note = ""

    @property
    def label(self) -> str:
        return f"{self.provider}:{self.model_id}"

    @abstractmethod
    def _send(self, system: str, messages: list[Message], max_tokens: int) -> RawReply:
        """Send one request to the provider and return its text and token counts."""

    @overload
    def complete(
        self,
        messages: Sequence[MessageLike],
        *,
        schema: type[T],
        max_tokens: int = 4000,
        purpose: str = "",
    ) -> ModelResponse[T]: ...

    @overload
    def complete(
        self,
        messages: Sequence[MessageLike],
        *,
        schema: None = None,
        max_tokens: int = 4000,
        purpose: str = "",
    ) -> ModelResponse[str]: ...

    def complete(
        self,
        messages: Sequence[MessageLike],
        *,
        schema: type[BaseModel] | None = None,
        max_tokens: int = 4000,
        purpose: str = "",
    ) -> ModelResponse[Any]:
        """Send messages; with `schema`, return a validated instance of it.

        System messages anywhere in `messages` are joined into one system prompt.
        """
        msgs = [
            m if isinstance(m, Message) else Message.model_validate(m) for m in messages
        ]
        system = "\n\n".join(m.content for m in msgs if m.role == "system")
        convo = [m for m in msgs if m.role != "system"]
        if schema is not None:
            system = f"{system}\n\n{_schema_instruction(schema)}".strip()

        calls: list[ModelCall] = []
        reply = self._call(system, convo, max_tokens, purpose, calls)
        if schema is None:
            return ModelResponse(parsed=reply.text, text=reply.text, calls=calls)
        try:
            return ModelResponse(
                parsed=_parse(reply.text, schema), text=reply.text, calls=calls
            )
        except (ValidationError, ValueError) as first_error:
            repair = [
                *convo,
                Message(role="assistant", content=reply.text or "(empty reply)"),
                Message(
                    role="user",
                    content=(
                        "That reply did not validate: "
                        f"{_short_error(first_error)}\n"
                        "Reply again with only the corrected JSON object."
                    ),
                ),
            ]
            reply = self._call(system, repair, max_tokens, f"{purpose} (repair)", calls)
            calls[-1].repaired = True
            try:
                parsed = _parse(reply.text, schema)
            except (ValidationError, ValueError) as second_error:
                raise ModelOutputError(
                    f"reply did not validate after one repair: "
                    f"{_short_error(second_error, 300)}"
                ) from second_error
            return ModelResponse(parsed=parsed, text=reply.text, calls=calls)

    def _call(
        self,
        system: str,
        messages: list[Message],
        max_tokens: int,
        purpose: str,
        calls: list[ModelCall],
    ) -> RawReply:
        self.budget.check()
        try:
            reply = self._send(system, messages, max_tokens)
        except ModelError:
            raise
        except Exception as exc:
            # Timeouts, network, auth and rate-limit errors all reach the block as
            # ModelError, so a block (or the agent) can fall back instead of crashing.
            raise ModelError(
                f"{self.label} call failed: {type(exc).__name__}: "
                f"{_short_error(exc, 300)}"
            ) from exc
        cost = (
            reply.input_tokens * self.price_in_per_mtok
            + reply.output_tokens * self.price_out_per_mtok
        ) / 1_000_000
        self.budget.spent_usd += cost
        call = ModelCall(
            provider=self.provider,
            model_id=self.model_id,
            purpose=purpose,
            input_tokens=reply.input_tokens,
            output_tokens=reply.output_tokens,
            cost_usd=round(cost, 6),
        )
        self.calls.append(call)
        calls.append(call)
        return reply


Script = str | Callable[[list[Message]], str]


class FakeModel(Model):
    """A model that replies from a script. Use it in tests; it costs nothing.

    Each entry is either the reply text or a function that gets the messages and
    returns the reply text.
    """

    provider = "fake"

    def __init__(
        self,
        responses: Sequence[Script],
        *,
        model_id: str = "fake",
        budget: Budget | None = None,
        price_in_per_mtok: float = 0.0,
        price_out_per_mtok: float = 0.0,
    ) -> None:
        super().__init__(
            model_id,
            budget=budget,
            price_in_per_mtok=price_in_per_mtok,
            price_out_per_mtok=price_out_per_mtok,
        )
        self._script = list(responses)
        self.seen: list[list[Message]] = []

    def _send(self, system: str, messages: list[Message], max_tokens: int) -> RawReply:
        if not self._script:
            raise ModelError("FakeModel ran out of scripted responses")
        sent = [Message(role="system", content=system), *messages]
        self.seen.append(sent)
        entry = self._script.pop(0)
        text = entry if isinstance(entry, str) else entry(sent)
        tokens_in = sum(len(m.content) for m in sent) // 4
        return RawReply(text=text, input_tokens=tokens_in, output_tokens=len(text) // 4)


class AnthropicModel(Model):
    """Claude through the Anthropic SDK: directly, on AWS Bedrock, or on Microsoft Foundry.

    `make_model()` builds the right client from .env; the block never sees credentials.
    """

    def __init__(
        self,
        model_id: str,
        *,
        client: Any = None,
        provider: str = "anthropic",
        **kwargs: Any,
    ) -> None:
        super().__init__(model_id, **kwargs)
        self.provider = provider
        # Typed as Any to keep this adapter independent of SDK type details.
        self._client: Any = client if client is not None else _anthropic().Anthropic()

    def _send(self, system: str, messages: list[Message], max_tokens: int) -> RawReply:
        request: dict[str, Any] = {
            "model": self.model_id,
            "max_tokens": max_tokens,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
        }
        if system:
            request["system"] = system
        response = self._client.messages.create(**request)
        if response.stop_reason == "refusal":
            raise ModelError("the model declined this request (stop_reason=refusal)")
        text = "".join(block.text for block in response.content if block.type == "text")
        return RawReply(
            text=text,
            input_tokens=int(response.usage.input_tokens),
            output_tokens=int(response.usage.output_tokens),
        )


class OpenAIModel(Model):
    """OpenAI-style models through the Responses API: OpenAI directly, or Azure AI."""

    def __init__(
        self,
        model_id: str,
        *,
        client: Any = None,
        provider: str = "openai",
        **kwargs: Any,
    ) -> None:
        super().__init__(model_id, **kwargs)
        self.provider = provider
        self._client: Any = client if client is not None else _openai().OpenAI()

    def _send(self, system: str, messages: list[Message], max_tokens: int) -> RawReply:
        response = self._client.responses.create(
            model=self.model_id,
            instructions=system or None,
            input=[{"role": m.role, "content": m.content} for m in messages],
            max_output_tokens=max_tokens,
        )
        return RawReply(
            text=str(response.output_text),
            input_tokens=int(response.usage.input_tokens),
            output_tokens=int(response.usage.output_tokens),
        )


def _anthropic() -> Any:
    try:
        import anthropic
    except ImportError as exc:
        raise ModelError(
            "the anthropic package is not installed: run `make setup`"
        ) from exc
    return anthropic


def _openai() -> Any:
    try:
        import openai
    except ImportError as exc:
        raise ModelError(
            "the openai package is not installed: run `make setup`"
        ) from exc
    return openai


def azure_base_url(endpoint: str) -> str:
    """Turn the endpoint cloud ops gives (often ending in /responses) into a base URL.

    https://NAME.services.ai.azure.com/openai/v1/responses -> .../openai/v1/
    """
    url = endpoint.strip().rstrip("/")
    for suffix in ("/responses", "/chat/completions"):
        if url.endswith(suffix):
            url = url[: -len(suffix)]
    if not url.endswith("/openai/v1"):
        url = url + "/openai/v1"
    return url + "/"


def _require(env: Mapping[str, str], name: str, provider: str) -> str:
    value = env.get(name, "").strip()
    if not value:
        raise ModelError(f"MODEL_PROVIDER={provider} needs {name} in .env")
    return value


def _build(
    provider: str,
    model_id: str,
    env: Mapping[str, str],
    *,
    timeout_s: float = 60.0,
    **kwargs: Any,
) -> Model:
    """Create the adapter and its SDK client for one provider.

    Every client gets an explicit timeout and one retry, so a stuck request fails
    within about two timeouts instead of the SDK default of 10 minutes x 3 tries.
    """
    net: dict[str, Any] = {"timeout": timeout_s, "max_retries": MAX_RETRIES}
    if provider == "bedrock":
        client = _anthropic().AnthropicBedrock(
            aws_region=env.get("AWS_REGION", "").strip() or "us-east-1",
            aws_profile=env.get("AWS_PROFILE", "").strip() or None,
            **net,
        )
        return AnthropicModel(model_id, client=client, provider=provider, **kwargs)
    if provider == "foundry":
        client = _anthropic().AnthropicFoundry(
            resource=_require(env, "ANTHROPIC_FOUNDRY_RESOURCE", provider),
            api_key=_require(env, "ANTHROPIC_FOUNDRY_API_KEY", provider),
            **net,
        )
        return AnthropicModel(model_id, client=client, provider=provider, **kwargs)
    if provider == "azure":
        client = _openai().OpenAI(
            base_url=azure_base_url(_require(env, "AZURE_OPENAI_ENDPOINT", provider)),
            api_key=_require(env, "AZURE_OPENAI_API_KEY", provider),
            **net,
        )
        return OpenAIModel(model_id, client=client, provider=provider, **kwargs)
    if provider == "anthropic":
        client = _anthropic().Anthropic(**net)
        return AnthropicModel(model_id, client=client, provider=provider, **kwargs)
    client = _openai().OpenAI(**net)
    return OpenAIModel(model_id, client=client, provider=provider, **kwargs)


# The hackathon's models, as issued by cloud ops. Override with MODEL_ID in .env.
DEFAULT_MODEL_IDS = {
    "bedrock": "global.anthropic.claude-sonnet-5-5",  # Claude Sonnet 5.5 on AWS Bedrock
    "azure": "gpt-6.2-sol",  # the Azure AI deployment name
    "foundry": "claude-sonnet-5-5",  # the Foundry deployment name
    "anthropic": "claude-sonnet-5-5",
    "openai": "gpt-6.2-sol",
}
DEFAULT_BUDGET_USD = 2.0  # per run; your total allowance is set by cloud ops
DEFAULT_TIMEOUT_S = 60.0  # per request; MODEL_TIMEOUT_S in .env overrides it
MAX_RETRIES = 1

# US dollars per million tokens (input, output). Prices are not built in: set
# MODEL_PRICE_PER_MTOK="in,out" from your provider's price page so cost per run is right.
PRICES_PER_MTOK: dict[str, tuple[float, float]] = {}
UNKNOWN_PRICE_PER_MTOK = (5.00, 25.00)


def make_model(env: Mapping[str, str] | None = None) -> Model | None:
    """Build the model for a run from environment variables. Runner only.

    MODEL_PROVIDER   bedrock | azure | foundry | anthropic | openai; unset = offline (None)
    MODEL_ID         defaults to DEFAULT_MODEL_IDS[provider]
    MODEL_BUDGET_USD spending cap for one run, default DEFAULT_BUDGET_USD
    MODEL_PRICE_PER_MTOK  "in,out" dollars per million tokens
    MODEL_TIMEOUT_S  seconds per request, default DEFAULT_TIMEOUT_S (one retry)
    Provider settings: see .env.example.
    """
    env = os.environ if env is None else env
    provider = env.get("MODEL_PROVIDER", "").strip().lower()
    if provider in ("", "none", "offline"):
        return None
    if provider not in DEFAULT_MODEL_IDS:
        raise ModelError(
            f"unknown MODEL_PROVIDER {provider!r}: use one of "
            f"{', '.join(DEFAULT_MODEL_IDS)}, or leave it empty to run offline"
        )
    model_id = env.get("MODEL_ID", "").strip() or DEFAULT_MODEL_IDS[provider]
    budget_text = env.get("MODEL_BUDGET_USD", "").strip()
    budget = Budget(cap_usd=float(budget_text) if budget_text else DEFAULT_BUDGET_USD)

    note = ""
    if env.get("MODEL_PRICE_PER_MTOK", "").strip():
        price_in, price_out = (float(x) for x in env["MODEL_PRICE_PER_MTOK"].split(","))
    elif model_id in PRICES_PER_MTOK:
        price_in, price_out = PRICES_PER_MTOK[model_id]
    else:
        price_in, price_out = UNKNOWN_PRICE_PER_MTOK
        note = (
            f"price for {model_id} is not set; counting ${price_in}/${price_out} "
            "per million tokens. Set MODEL_PRICE_PER_MTOK=in,out to correct it."
        )

    timeout_text = env.get("MODEL_TIMEOUT_S", "").strip()
    model = _build(
        provider,
        model_id,
        env,
        timeout_s=float(timeout_text) if timeout_text else DEFAULT_TIMEOUT_S,
        budget=budget,
        price_in_per_mtok=price_in,
        price_out_per_mtok=price_out,
    )
    model.price_note = note
    return model
