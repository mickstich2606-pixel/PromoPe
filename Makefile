# make help    lists the targets. Every target runs inside the repo's .venv via uv.
# Settings in .env (copy .env.example) are passed to every target.
-include .env
export

SEED ?= 42
OUT ?= data/out
DATA_DIR ?= data/out
SAMPLE := examples/sample_reviews
SAMPLE_DATA_DIR ?= $(SAMPLE)/data/out

.PHONY: help setup check format data eval demo ui sample-data sample-eval sample-demo clean

help:
	@echo "make setup         create .venv and install everything (uv)"
	@echo "make check         format check, lint, types, tests (run before you push)"
	@echo "make format        apply ruff formatting and safe lint fixes"
	@echo "make data SEED=42 OUT=data/out   run data/generate.py (key goes to OUT/_key/)"
	@echo "make eval DATA_DIR=data/out      unattended run -> research/results.json + scorecard.md"
	@echo "make demo DATA_DIR=data/out      run usecase/usecase.yaml as a dry run"
	@echo "make ui DATA_DIR=data/out       open the local desk at http://127.0.0.1:8765"
	@echo "make sample-data | sample-eval | sample-demo   the same for the worked sample"

setup:
	uv sync --all-extras

# Tests never call a real model: MODEL_PROVIDER is cleared for pytest.
check:
	uv run ruff format --check .
	uv run ruff check .
	uv run mypy
	MODEL_PROVIDER= uv run pytest

format:
	uv run ruff format .
	uv run ruff check --fix .

data:
	uv run python data/generate.py --seed $(SEED) --out $(OUT)

eval:
	uv run python -m research.eval --data-dir $(DATA_DIR)

demo:
	uv run python -m usecase.run usecase/usecase.yaml --dry-run --data-dir $(DATA_DIR)

ui:
	uv run python demo/server.py --data-dir $(DATA_DIR)

sample-data:
	uv run python $(SAMPLE)/data/generate.py --seed $(SEED) --out $(SAMPLE_DATA_DIR)

sample-eval:
	uv run python -m examples.sample_reviews.research.eval --data-dir $(SAMPLE_DATA_DIR)

sample-demo:
	uv run python -m usecase.run $(SAMPLE)/usecase.yaml --dry-run --data-dir $(SAMPLE_DATA_DIR)

clean:
	rm -rf runs outbox $(SAMPLE)/outbox .mypy_cache .ruff_cache .pytest_cache
