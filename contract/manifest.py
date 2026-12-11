"""Block manifests: the manifest.yaml next to every block.py.

The JSON schema in contract/manifest.schema.json is generated from `Manifest`.
After changing `Manifest`, regenerate it:

    uv run python -m contract.manifest --write-schema
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

SCHEMA_PATH = Path(__file__).with_name("manifest.schema.json")

UseCaseType = Literal[
    "analytics_automation",
    "decision_intelligence",
    "process_automation",
    "process_optimization",
]


class PortSpec(BaseModel):
    """One input or output field of a block."""

    model_config = ConfigDict(extra="forbid")

    name: str
    type: str = Field(description="Plain description of the type, e.g. list[Review]")
    description: str = ""


class SettingSpec(BaseModel):
    """One setting a use case may change, with its default."""

    model_config = ConfigDict(extra="forbid")

    default: Any
    description: str = ""


class Manifest(BaseModel):
    """What a block does, what it needs, and what it changes."""

    model_config = ConfigDict(extra="forbid", title="Block manifest")

    name: str = Field(pattern=r"^[a-z][a-z0-9_]*$", description="Same as the folder")
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    description: str = Field(min_length=1)
    use_when: list[str] = Field(min_length=1)
    not_for: list[str]
    inputs: list[PortSpec]
    outputs: list[PortSpec]
    data_needed: list[str] = Field(description="Tables, files or graph parts it reads")
    writes: list[str] = Field(description="What it changes; empty if read-only")
    needs_approval: bool
    settings: dict[str, SettingSpec] = Field(default_factory=dict)
    use_case_types: list[UseCaseType] = Field(min_length=1)


def load_manifest(path: Path) -> Manifest:
    """Read and validate a manifest.yaml. Raises pydantic.ValidationError."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return Manifest.model_validate(data)


def manifest_json_schema() -> dict[str, Any]:
    schema = Manifest.model_json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    return schema


def find_block_dirs(root: Path) -> list[Path]:
    """Every block folder: blocks/<name>/ and examples/*/blocks/<name>/."""
    candidates = [*root.glob("blocks/*"), *root.glob("examples/*/blocks/*")]
    return sorted(
        p for p in candidates if p.is_dir() and not p.name.startswith(("_", "."))
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-schema", action="store_true")
    args = parser.parse_args()
    text = json.dumps(manifest_json_schema(), indent=2) + "\n"
    if args.write_schema:
        SCHEMA_PATH.write_text(text, encoding="utf-8")
        print(f"wrote {SCHEMA_PATH}")
    else:
        print(text)


if __name__ == "__main__":
    main()
