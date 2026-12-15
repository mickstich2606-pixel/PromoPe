"""Model roles and the answer cache, outside the block contract.

`contract.model.make_model` stays as the starter shipped it. This module adds what
ShelfGuard needs on top: a task may name its own deployment, and a request that was
already answered is not paid for again.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

from contract.model import (
    DEFAULT_MODEL_IDS,
    Budget,
    Model,
    ModelCall,
    ModelError,
    RawReply,
)
from contract.model import make_model as contract_make_model
from shelfguard.model_cache import DEFAULT_CACHE_PATH, CachedAnswer, ModelCache

# Tasks that may use their own deployment. A setting prefixed with the role
# (MATCH_MODEL_ID, CHAT_MODEL_PRICE_PER_MTOK, JUDGE_AZURE_OPENAI_ENDPOINT, ...)
# overrides the plain setting for that task only. A role with none uses the main model.
ROLES = {
    "agent": "the investigation agent in check_proof",
    "match": "llm and cascade matching in match_deductions",
    "chat": "the desk's Ask / Inspect assistant",
    "judge": "the benchmark's judge of misses",
}
_ROLE_SETTINGS = ("MODEL_", "AZURE_", "ANTHROPIC_", "AWS_", "OPENAI_")
# Kept on the call's purpose so a saved run record can still count cache hits.
# The contract's ModelCall has no field for this.
_CACHE_MARK = " [cache]"


def from_cache(call: ModelCall | Mapping[str, object]) -> bool:
    """True when this call was answered from the cache. The contract record has no such field."""

    if isinstance(call, Mapping):
        return str(call.get("purpose", "")).endswith(_CACHE_MARK)
    return bool(getattr(call, "_from_cache", False)) or call.purpose.endswith(
        _CACHE_MARK
    )


def cache_reuses(models: Mapping[str, Model] | None) -> int:
    """How many calls in this run were answered from the cache, counting each model once."""

    if not models:
        return 0
    seen: set[int] = set()
    total = 0
    for model in models.values():
        if id(model) in seen:
            continue
        seen.add(id(model))
        total += int(getattr(model, "cache_reuses", 0))
    return total


def role_env(env: Mapping[str, str], role: str | None) -> dict[str, str]:
    """The settings one task sees: the plain ones, with that role's prefixed ones on top.

    A role that names another model but no price of its own does not inherit the main
    model's price (it would be wrong), so its cost is flagged instead.
    """

    out = dict(env)
    if not role:
        return out
    prefix = role.upper() + "_"
    mine = {
        key.removeprefix(prefix): value.strip()
        for key, value in env.items()
        if key.startswith(prefix)
        and key.removeprefix(prefix).startswith(_ROLE_SETTINGS)
        and value.strip()
    }
    if "MODEL_PRICE_PER_MTOK" not in mine and (
        _model_id(out) != _model_id({**out, **mine})
        or _provider(out) != _provider({**out, **mine})
    ):
        out.pop("MODEL_PRICE_PER_MTOK", None)
    out.update(mine)
    return out


def _provider(env: Mapping[str, str]) -> str:
    provider = env.get("MODEL_PROVIDER", "").strip().lower()
    return "" if provider in ("", "none", "offline") else provider


def _model_id(env: Mapping[str, str]) -> str:
    provider = _provider(env)
    return env.get("MODEL_ID", "").strip() or DEFAULT_MODEL_IDS.get(provider, "")


def model_label(env: Mapping[str, str] | None = None, role: str | None = None) -> str:
    """provider:model_id for a task, without building a client. Empty when offline."""

    settings = role_env(os.environ if env is None else env, role)
    provider = _provider(settings)
    return f"{provider}:{_model_id(settings)}" if provider else ""


def model_cache(env: Mapping[str, str]) -> ModelCache | None:
    """The answer cache from MODEL_CACHE (on unless off) and MODEL_CACHE_PATH."""

    if env.get("MODEL_CACHE", "").strip().lower() in ("off", "0", "false", "no"):
        return None
    path = env.get("MODEL_CACHE_PATH", "").strip()
    return ModelCache(Path(path) if path else DEFAULT_CACHE_PATH)


def attach_cache(model: Model, cache: ModelCache | None) -> Model:
    """Answer a repeated request from `cache` before the contract model sends it."""

    model.cache = cache  # type: ignore[attr-defined]
    model.cache_reuses = 0  # type: ignore[attr-defined]
    if cache is None:
        return model
    original = model._call

    def _call(
        system: str,
        messages: list,
        max_tokens: int,
        purpose: str,
        calls: list[ModelCall],
    ) -> RawReply:
        key = cache.key(
            model.label, system, [(m.role, m.content) for m in messages], max_tokens
        )
        hit = cache.get(key)
        if hit is not None:
            call = ModelCall(
                provider=model.provider,
                model_id=model.model_id,
                purpose=f"{purpose}{_CACHE_MARK}",
                input_tokens=0,
                output_tokens=0,
                cost_usd=0.0,
            )
            object.__setattr__(call, "_from_cache", True)
            model.calls.append(call)
            calls.append(call)
            model.cache_reuses += 1  # type: ignore[attr-defined]
            return RawReply(hit.text, hit.input_tokens, hit.output_tokens)
        reply = original(system, messages, max_tokens, purpose, calls)
        if key and reply.text:
            cache.put(
                key,
                model.label,
                CachedAnswer(reply.text, reply.input_tokens, reply.output_tokens),
            )
        return reply

    model._call = _call  # type: ignore[method-assign]
    return model


def make_model(
    env: Mapping[str, str] | None = None,
    *,
    role: str | None = None,
    budget: Budget | None = None,
) -> Model | None:
    """The contract model for one task, with that task's settings and the answer cache.

    role     one of ROLES: its prefixed settings override the plain ones
    budget   share one spending cap between several models of a run
    """

    if role is not None and role not in ROLES:
        raise ModelError(f"unknown model role {role!r}: use one of {', '.join(ROLES)}")
    settings = role_env(os.environ if env is None else env, role)
    built = contract_make_model(settings)
    if built is None:
        return None
    if budget is not None:
        built.budget = budget
    return attach_cache(built, model_cache(settings))


def make_models(env: Mapping[str, str] | None = None) -> dict[str, Model] | None:
    """The run's models: "default" plus one per role, all under one spending cap.

    A role with no settings of its own gets the default model itself, so its calls
    are counted with the rest. None when no provider is set (offline).
    """

    env = os.environ if env is None else env
    default = make_model(env)
    if default is None:
        return None
    models: dict[str, Model] = {"default": default}
    for role in ROLES:
        same_label = model_label(env, role) == default.label
        same_settings = role_env(env, role) == dict(env)
        if same_label and same_settings:
            models[role] = default
        else:
            built = make_model(env, role=role, budget=default.budget)
            models[role] = built if built is not None else default
    return models
