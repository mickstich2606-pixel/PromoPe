# Gradient starter

This copy is statement 3, CPG. The use case is ShelfGuard: dispute promotion
deductions that were not earned. How the eight blocks decide a bill is in
[docs/pipeline.md](docs/pipeline.md). Run it with `make data`, `make check`,
`make eval`, and `make demo` from this folder. The worked sample under
`examples/sample_reviews/` is still here as the pattern the blocks follow.

Build one use case as a chain of **blocks**. A block is a small, typed step with a
manifest that says what it does, what it needs and what it changes. After the event
the best blocks are plugged into the product as they are, so they must follow the
contract in `contract/` and nothing else.

## Start in 10 minutes

You need **Python 3.11+** and **[uv](https://docs.astral.sh/uv/)**
(`curl -LsSf https://astral.sh/uv/install.sh | sh`). No API key is needed to start.

```bash
make setup          # creates .venv in this folder and installs everything
make sample-data    # generates the worked sample's data
make sample-demo    # runs the sample use case (dry run) and prints its report
make sample-eval    # results.json + scorecard.md for the sample
make check          # format, lint, types, tests: must pass before you push
```

Then read `examples/sample_reviews/` end to end. It is a complete project in the
same shape as yours: data generator, graph, six blocks, use case, eval, decision note.

## Starter repo at a glance

**Folders**

| Folder | What goes there |
|---|---|
| `contract/` | the block contract, model adapters, store, graph, agent loop, scoring. Read it; do not change it. |
| `blocks/` | your blocks, one folder each: `block.py`, `manifest.yaml`, `test_block.py` |
| `data/` | `generate.py` (yours), `SCHEMA.md` (agreed with the other team), `templates/` (committed text pool) |
| `graph/` | notes on `graph.json`; a hand-written graph lives here |
| `usecase/` | `usecase.yaml` (your chain, and what goes into results.json); `run.py` is the runner |
| `research/` | `eval.py`, `decision_note.md`, `testset/`; `make eval` writes `results.json` and `scorecard.md` here |
| `demo/` | anything for the demo: UIs, notebooks, agent frameworks. Never plugged in. |
| `examples/sample_reviews/` | the complete worked sample |
| `tests/` | contract tests over every block in `blocks/` and `examples/*/blocks/` |

**The four commands, and when each must work**

| Command | What it does | Must work |
|---|---|---|
| `make check` | `ruff format --check`, `ruff check`, `mypy` (strict), `pytest` incl. contract tests | from the first commit, before every push |
| `make data SEED=n OUT=dir` | runs `data/generate.py`: raw files to `OUT/` (default `data/out`), answer key to `OUT/_key/answer_key.json` | by the end of day 1 |
| `make eval DATA_DIR=dir` | runs your use case **unattended** on `DATA_DIR`, writes `research/results.json`, scores it against `DATA_DIR/_key/answer_key.json`, writes `research/scorecard.md` | from day 3. The judges run it on data you have not seen, including data from the other team's generator, with `_key/` removed: it must still write `results.json` |
| `make demo DATA_DIR=dir` | runs `usecase/usecase.yaml` as a dry run and prints the last step's `summary` | from day 3 |

`make sample-data`, `sample-eval`, `sample-demo` do the same for the sample and work
from a fresh clone with no keys.

**Answer key** (`DATA_DIR/_key/answer_key.json`, written by your generator, never
read by your system; the store refuses `_key/`):

```json
{"statement": 3, "seed": 42,
 "records": {"cases": [{"case_id": "C0001", "late": true}]}}
```

**Results** (`research/results.json`, written by the runner from `results:` in
`usecase.yaml`; judges score this file with their own scorer):

```json
{"statement": 3,
 "records": {"cases": [{"case_id": "C0001", "late": true,
                        "evidence": [{"source": "orders", "id": "O-1042", "quote": "shipped 9 Nov"}]}]},
 "cost_usd": 0.42, "runtime_s": 31.5, "model_calls": 57}
```

Same record types and id fields as the answer key, your predicted fields, and
`evidence` on every record (`quote` may be null). `contract/scoring.py` loads both
files, joins them by id, and has accuracy, precision/recall and evidence helpers.

**Data dir**: `<table>.csv`, `<folder>/*.md` documents, `meta.json` (systems may
read it: `ctx.store.meta`), `_key/` (never). Details in `data/README.md`.

**Outbox**: files a block sends out (reports, drafted emails) go through
`ctx.outbox` into `outbox/` (the sample uses `examples/sample_reviews/outbox/`),
set by `outbox:` in `usecase.yaml`. In a dry run nothing is written; the planned
file is recorded.

**Data layers**: the runner loads `DATA_DIR` into `raw.*`. Blocks build `clean.*`
and `kpi.*` with `ctx.store.write(...)`, and later blocks query them. The store is in
memory for one run, so this works in a dry run too (`make eval`, `make demo`).

**Run records**: every run writes `runs/<timestamp>.json`: per block, what it read,
wrote or planned to write, model calls, tokens, cost and decisions. Each run also
adds a line to `runs/spend.csv`, so the team can see its total model spend.

**When a run fails**: a missing or empty `DATA_DIR` fails the run straight away
(exit code 1), so a typo can't pass as an empty result. If a step fails, the run
stops there, `results.json` is still written with what the earlier steps produced
(`"complete": false`, with the errors listed), and model calls made before the
failure are still counted. A model call that times out or errors reaches your
block as `ModelError`: catch it and fall back to rules, or route the case to a
person, rather than letting one slow request stop the run.

**Approvals**

| | Approval steps (and blocks with `needs_approval: true`) |
|---|---|
| `make demo` | dry run: printed and recorded as "pending approval", not asked, nothing written |
| `make eval` | unattended dry run: recorded as "pending approval", never waits for input, no outbox writes |
| `--no-dry-run --approve ask` | asks on the terminal; no means the run stops there |
| `--no-dry-run --approve auto` | approves without asking, and the record says so |

**.env settings** (copy `.env.example` to `.env`; plain `KEY=value`, no quotes).
Cloud ops sends each participant connection details for two models; `.env.example`
shows where each value goes:

| Model | `MODEL_PROVIDER` | Settings |
|---|---|---|
| Claude Sonnet 5.5 on AWS Bedrock | `bedrock` | `AWS_REGION`, plus `AWS_SHARED_CREDENTIALS_FILE` pointing at the credentials file you were sent (or the `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` lines from it). Model id defaults to `global.anthropic.claude-sonnet-5-5`. |
| GPT-6.2-Sol on Azure AI | `azure` | `AZURE_OPENAI_ENDPOINT` (paste it as given; a trailing `/responses` is fine) and `AZURE_OPENAI_API_KEY`. Model id defaults to the deployment name `gpt-6.2-sol`. |

`foundry`, `anthropic` and `openai` also work if you have those keys. Leave
`MODEL_PROVIDER` empty to run offline. Set `MODEL_PRICE_PER_MTOK=in,out` from the
provider's price page, or cost per run is counted at a placeholder price and
flagged. `MODEL_BUDGET_USD` caps one run (default 2.00); keep an eye on your
overall allowance from cloud ops. `MODEL_TIMEOUT_S` (default 60) limits each
request, with one retry. Claude Sonnet 5.5 rejects a non-default
temperature, so the adapters never set one. Only `contract/model.py:make_model()`
reads these settings, and only the runner calls it.

**Allowed libraries in blocks**: any pip library (`uv add <name>`), except agent
frameworks (LangChain, LangGraph, CrewAI, AutoGen, LlamaIndex and similar: `demo/`
only) and network, database or model SDK clients (requests, httpx, psycopg,
duckdb, anthropic, openai and similar). Local embeddings and a local vector index
are fine. Hosted embeddings go through a model adapter in `contract/`, never from a
block. The contract tests check the imports.

## The rules, in short

1. **A block gets everything through `ctx`**: `ctx.store` (tables, documents,
   meta), `ctx.graph`, `ctx.model`, `ctx.settings`, `ctx.dry_run`, `ctx.log`,
   `ctx.outbox`. It never opens a connection, reads an environment variable,
   imports another block or reads the answer key.
2. **Typed in, typed out.** Each block declares pydantic `input_model`,
   `output_model` and `settings_model`, and returns `ctx.result(output)`.
3. **The manifest tells the truth.** `manifest.yaml` lists the same inputs, outputs
   and setting defaults as the code (tested), the data it needs, what it `writes`
   (empty if read-only) and whether it `needs_approval`.
4. **Dry run is the default.** Nothing leaves the run: outbox files are recorded as
   planned, not written, and approvals stay pending. The clean and KPI tables are
   built as usual, because the store only lives for the run.
5. **Tests work with no model.** Use `FakeModel` in block tests so `make check`
   passes without a key. The sample also falls back to an offline method when no
   model is set; that is optional for you. Model calls are counted, priced and capped.
6. **Every result carries evidence**: the source and id it came from, and a quote
   where there is one.
7. **Frameworks only in `demo/`.**
8. **Measure, then decide.** Compare at least two methods and write the outcome in
   `research/decision_note.md`.

## Running a use case by hand

Commands run outside `make` do not read `.env`, so they run offline without saying
so. Add `--env-file .env` after `uv run` when you want your model settings:

```bash
uv run python -m usecase.run usecase/usecase.yaml                       # dry run
uv run python -m usecase.run usecase/usecase.yaml --data-dir other/data
uv run python -m usecase.run usecase/usecase.yaml --unattended --results-out research/results.json
uv run python -m usecase.run usecase/usecase.yaml --no-dry-run --approve ask
```
