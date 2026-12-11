"""Validate model JSON and repair it when the shape is close."""

from __future__ import annotations

import json
import re
from typing import Any

from pydantic import BaseModel, ValidationError


def _extract_object(text: str) -> str | None:
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fenced:
        return fenced.group(1)
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        return text[start : end + 1]
    return None


def _coerce(payload: Any, model: type[BaseModel]) -> Any:
    """Fix the mistakes a model actually makes: a string where a list belongs, a float where an int belongs."""

    if not isinstance(payload, dict):
        return payload
    coerced = dict(payload)
    for name, field in model.model_fields.items():
        if name not in coerced:
            continue
        value = coerced[name]
        annotation = field.annotation
        origin = getattr(annotation, "__origin__", None)
        if origin is list and isinstance(value, str):
            parts = [part.strip() for part in re.split(r"[|,]", value) if part.strip()]
            coerced[name] = parts
        if annotation is int and isinstance(value, float) and value.is_integer():
            coerced[name] = int(value)
        if (
            annotation is int
            and isinstance(value, str)
            and re.fullmatch(r"-?\d+", value.strip())
        ):
            coerced[name] = int(value.strip())
    return coerced


def parse_structured(text: str, model: type[BaseModel]) -> BaseModel:
    """Parse `text` into `model`. Raises ValueError when it cannot be repaired."""

    candidates: list[str] = []
    stripped = text.strip()
    if stripped:
        candidates.append(stripped)
    extracted = _extract_object(text)
    if extracted and extracted not in candidates:
        candidates.append(extracted)
    last_error: Exception | None = None
    for candidate in candidates:
        try:
            payload = json.loads(candidate)
        except json.JSONDecodeError as exc:
            last_error = exc
            continue
        try:
            return model.model_validate(payload)
        except ValidationError as exc:
            last_error = exc
            try:
                return model.model_validate(_coerce(payload, model))
            except ValidationError as coerced_error:
                last_error = coerced_error
    raise ValueError(f"Could not parse {model.__name__}") from last_error
