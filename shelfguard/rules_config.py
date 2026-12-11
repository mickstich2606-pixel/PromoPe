"""Load the desk rules from usecase/rules.yaml. Missing keys keep the defaults."""

from __future__ import annotations

from pathlib import Path

import yaml

DEFAULTS = {
    "auto_file_limit_inr": 200_000,
    "match_method": "normalized",
    "guard_references": True,
    "data_quality_gate": False,
    "required_agreement_fields": [
        "agreement_id",
        "retailer_id",
        "promo_code",
        "mechanic",
        "start_date",
        "end_date",
        "monthly_fee_inr",
        "compliance_threshold_pct",
        "stores",
    ],
    "llm_case_cap": 12,
    "llm_step_cap": 6,
}

_WRITABLE = {
    "auto_file_limit_inr": int,
    "match_method": str,
    "guard_references": bool,
    "data_quality_gate": bool,
    "llm_case_cap": int,
    "llm_step_cap": int,
}

_METHODS = {"literal", "normalized", "fuzzy"}


def rules_path(root: Path | None = None) -> Path:
    base = root or Path(__file__).resolve().parents[1]
    return base / "usecase" / "rules.yaml"


def load_rules(root: Path | None = None) -> dict:
    path = rules_path(root)
    data = dict(DEFAULTS)
    if path.exists():
        loaded = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if isinstance(loaded, dict):
            data.update(loaded)
    return data


def set_rule(key: str, value: object, root: Path | None = None) -> dict:
    """Change one allowed key. Refuses anything that is not on the list."""

    if key not in _WRITABLE:
        raise ValueError(f"{key} is not a rule you can change from the desk")
    kind = _WRITABLE[key]
    if kind is bool:
        if isinstance(value, str):
            value = value.strip().lower() in {"1", "true", "yes", "on"}
        value = bool(value)
    elif kind is int:
        value = int(value)
    else:
        value = str(value).strip()
    if key == "match_method" and value not in _METHODS:
        raise ValueError("match_method must be literal, normalized, or fuzzy")
    if key == "auto_file_limit_inr" and int(value) < 0:
        raise ValueError("the limit cannot be negative")
    path = rules_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    current = load_rules(root)
    current[key] = value
    path.write_text(yaml.safe_dump(current, sort_keys=False), encoding="utf-8")
    return current
