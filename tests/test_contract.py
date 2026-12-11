"""Contract tests: run over every block in blocks/ and examples/*/blocks/.

They check the rules that make a block pluggable after the hackathon:
  - the folder has block.py, manifest.yaml and test_block.py
  - the manifest validates and matches the block's name, inputs, outputs, settings
  - the block does not import another block, an agent framework, a network,
    database or model SDK client, and does not read env vars or the answer key
  - the store and the graph loader refuse the answer key folder (_key/)
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel

from contract.graph import Graph
from contract.manifest import (
    SCHEMA_PATH,
    Manifest,
    find_block_dirs,
    load_manifest,
    manifest_json_schema,
)
from contract.store import Store, StoreError
from usecase.run import ROOT, load_block

BLOCK_DIRS = find_block_dirs(ROOT)
IDS = [str(d.relative_to(ROOT)) for d in BLOCK_DIRS]

# Imports a block may not use. Any other pip library is fine (pandas, sklearn,
# local embeddings, a local vector index). Hosted embeddings go through a model
# adapter in contract/, never from a block.
FORBIDDEN_MODULES = {
    # agent frameworks: only in demo/
    "langchain", "langchain_core", "langchain_community", "langgraph", "crewai",
    "autogen", "autogen_agentchat", "llama_index", "haystack", "semantic_kernel",
    "smolagents", "pydantic_ai", "dspy", "agents",
    # network clients
    "requests", "httpx", "aiohttp", "urllib3", "urllib.request", "http.client",
    "socket", "websockets", "grpc", "subprocess",
    # database clients
    "duckdb", "sqlite3", "psycopg", "psycopg2", "sqlalchemy", "pymysql", "pymongo",
    "redis", "neo4j",
    # model SDK clients and env loading
    "anthropic", "openai", "google.genai", "google.generativeai", "vertexai",
    "cohere", "mistralai", "boto3", "ollama", "litellm", "dotenv",
}  # fmt: skip
FORBIDDEN_PACKAGES = ("blocks", "examples", "usecase")


def test_manifest_schema_file_is_current() -> None:
    on_disk = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    assert on_disk == manifest_json_schema(), (
        "contract/manifest.schema.json is stale: "
        "run `uv run python -m contract.manifest --write-schema`"
    )


def test_the_sample_blocks_are_found() -> None:
    assert any("sample_reviews" in i for i in IDS)


@pytest.mark.parametrize("block_dir", BLOCK_DIRS, ids=IDS)
def test_block_folder_has_required_files(block_dir: Path) -> None:
    for name in ("block.py", "manifest.yaml", "test_block.py"):
        assert (block_dir / name).exists(), f"{block_dir.name}: missing {name}"


@pytest.mark.parametrize("block_dir", BLOCK_DIRS, ids=IDS)
def test_manifest_matches_block(block_dir: Path) -> None:
    manifest = load_manifest(block_dir / "manifest.yaml")
    assert manifest.name == block_dir.name, "manifest name must equal the folder name"

    loaded = load_block(block_dir.parent, block_dir.name)
    block = loaded.block
    for attr in ("input_model", "output_model", "settings_model"):
        assert issubclass(getattr(block, attr), BaseModel), (
            f"{attr} must be a pydantic model"
        )

    assert [p.name for p in manifest.inputs] == list(block.input_model.model_fields), (
        "manifest inputs must list the input_model fields, in order"
    )
    assert [p.name for p in manifest.outputs] == list(
        block.output_model.model_fields
    ), "manifest outputs must list the output_model fields, in order"
    _check_settings(manifest, block.settings_model)


def _check_settings(manifest: Manifest, settings_model: type[BaseModel]) -> None:
    fields = settings_model.model_fields
    assert set(manifest.settings) == set(fields), (
        f"manifest settings {sorted(manifest.settings)} must match "
        f"settings_model fields {sorted(fields)}"
    )
    for key, spec in manifest.settings.items():
        default: Any = fields[key].get_default(call_default_factory=True)
        assert spec.default == default, (
            f"setting {key!r}: manifest default {spec.default!r} != code default {default!r}"
        )
    settings_model.model_validate({k: s.default for k, s in manifest.settings.items()})


@pytest.mark.parametrize("block_dir", BLOCK_DIRS, ids=IDS)
def test_block_keeps_to_the_rules(block_dir: Path) -> None:
    for path in sorted(block_dir.glob("*.py")):
        if path.name.startswith("test_"):
            continue
        problems = _rule_breaks(ast.parse(path.read_text(encoding="utf-8")))
        assert not problems, f"{path.relative_to(ROOT)}: " + "; ".join(problems)


def _rule_breaks(tree: ast.AST) -> list[str]:
    problems = []
    for node in ast.walk(tree):
        modules: list[str] = []
        if isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level > 1:
                problems.append("imports from outside its own folder (from ..)")
            modules = [node.module] if node.module and node.level == 0 else []
        for module in modules:
            parts = module.split(".")
            prefixes = {".".join(parts[: i + 1]) for i in range(len(parts))}
            if prefixes & FORBIDDEN_MODULES:
                problems.append(
                    f"imports {module} (not allowed in blocks: use ctx.store / ctx.model)"
                )
            if module.split(".")[0] in FORBIDDEN_PACKAGES:
                problems.append(
                    f"imports {module} (a block never imports another block)"
                )
        if (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == "os"
            and node.attr in ("environ", "getenv", "putenv")
        ):
            problems.append("reads environment variables (put it in settings instead)")
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and (
                "_key/" in node.value
                or "answer_key" in node.value
                or node.value == "_key"
            )
        ):
            problems.append("refers to the answer key (systems never read _key/)")
        if isinstance(node, ast.ImportFrom) and node.module == "os":
            names = {a.name for a in node.names}
            if names & {"environ", "getenv"}:
                problems.append(
                    "reads environment variables (put it in settings instead)"
                )
    return problems


def test_rule_checker_catches_breaks() -> None:
    bad = ast.parse(
        "import os\nimport duckdb\nfrom examples.x.blocks.y.block import Y\n"
        "from ..other import thing\nkey = os.environ['KEY']\n"
        "from langchain_core.tools import tool\nimport google.genai\n"
        "path = 'data/out/_key/answer_key.json'\n"
    )
    assert len(_rule_breaks(bad)) == 7
    fine = ast.parse("import pandas\nimport numpy as np\nfrom sklearn import svm\n")
    assert _rule_breaks(fine) == []


def test_store_never_reads_the_answer_key(tmp_path: Path) -> None:
    (tmp_path / "orders.csv").write_text("id,amount\n1,10\n")
    (tmp_path / "_key").mkdir()
    (tmp_path / "_key" / "answer_key.json").write_text('{"records": {}}')
    (tmp_path / "_key" / "truth.csv").write_text("id,late\n1,true\n")
    store = Store()
    assert store.load_dir(tmp_path) == ["raw.orders"]
    assert all(not t.startswith("raw.truth") for t in store.tables())
    with pytest.raises(StoreError):
        store.query(f"SELECT * FROM read_csv_auto('{tmp_path}/_key/truth.csv')")
    with pytest.raises(StoreError):
        Store().load_dir(tmp_path / "_key")
    with pytest.raises(StoreError):
        store.documents("_key")
    # After loading, SQL cannot read any file at all.
    with pytest.raises(Exception, match="(?i)permission|disabled"):
        store.query(f"SELECT * FROM read_csv_auto('{tmp_path}/orders.csv')")
    with pytest.raises(ValueError):
        Graph.load(tmp_path / "_key" / "graph.json")
