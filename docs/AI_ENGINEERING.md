# AI engineering in ShelfGuard

Everything here is plain Python functions, with no agent framework. The chat lives in `shelfguard/assistant/`, the matcher in `shelfguard/llm_match.py`, the judge in `shelfguard/llm_judge.py` and the analyst agent in `blocks/check_proof/block.py`.

## How one question is answered

```
question
  -> guard.check_question         refuse the key, secrets, injection, paths, destructive verbs, overlong input
  -> data.load                    once per data version and rules version (in-process cache)
  -> planner.slots                IDs, retailer names, "top N", follow-ups resolved from memory
  -> memory.cache_get             answer cache keyed by mode + normalized question + slots + versions
  -> plan
       model configured:  planner.model_loop  (JSON steps, at most chat.max_tool_calls tools)
       no model:          planner.rule_plan   (keyword scoring, follow-up reuse, ID detail, search fallback)
  -> run_tool                     mode check, argument cleaning, tool-result cache
  -> guard.grounded               every number must come from a tool result
  -> guard.redact                 mask anything that looks like a secret
  -> memory.record                metrics row + trace spans
```

## The practices, one by one

| Practice | How it is done |
| --- | --- |
| Memory in sqlite | `research/promo_memory.sqlite`, with tables for turns, summaries, entities, cache, metrics and spans. Old turns are folded into a summary once a session passes `chat.history_turns` |
| Querying the data with DuckDB | `assistant/sql.py`: the `query_data` tool runs one read-only SELECT over the cleaned tables (agreements, stores, visits, deductions, findings, sales). DuckDB is built in memory once per data version; sales are read straight from the CSV. Guard rails: one statement, SELECT only, no file or network access, settings locked, 5 s timeout, 200 rows, 512 MB, 2 threads |
| Standard layer | `shelfguard/standardize.py` turns any written date, amount or percentage into one form. The date order (`standardize.date_order`, DMY or MDY) is a setting; an impossible date such as 30 Feb is reported, never guessed |
| Context window | The model sees the summary, the last `history_turns` turns (answers cut to 300 characters), the remembered entities, and the slots read from the question. Nothing else |
| Re-ranking RAG | `assistant/rag.py` indexes the agreements, the docs and the block manifests. BM25 takes the top 20, then a rerank: 45% BM25, 30% term coverage, 20% exact ID, 5% title, 5% terms close together. With a model, the top 8 are reordered by the model |
| Harness and guardrails | Input guard, mode-scoped registry, one validated writer, argument formats, file allow-list, grounding check, redaction and a budget. See `docs/SECURITY.md` |
| No LLM on every line item | The 600 deductions are decided by rules. The model is used only for the analyst cases (capped at 12), the uncertain lines in cascade matching, agreements with missing terms (`shelfguard/llm_extract.py`, only the missing terms, and it must point at a line in the document that carries the value), and chat planning. The keyword planner answers Krishna's questions with zero model calls |
| Token optimization | Tool rows go to the model as compact CSV, capped at `chat.rows_to_model` (15). The LLM matcher sends one compact catalog line per agreement and batches 10 lines per call per retailer. `max_tokens` is sized to the batch |
| AI metrics dashboard | The desk's **AI metrics** panel (`/api/metrics`) shows answers, p50 and p95 latency, cache hit rate, model calls, tokens, cost, refused and ungrounded answers, tool calls and recent answers. `/api/trace/<id>` returns one answer's spans |
| Caching | Two layers. The answer cache (sqlite) is keyed by versions, so a data or rules change invalidates it. The tool-result cache (in-process, LRU of 256) works the same way. The RAG index is cached per data version |
| Tool registry with boundaries | `assistant/tools.py`: 26 tools, each with a name, mode, description, typed args and a `writes` flag. `catalog(mode)` is the only list the model sees |
| Observability | Every answer carries a trace ID, spans with milliseconds, the tools called, guard events, versions and cost. Pipeline runs write `runs/*.json` and `runs/spend.csv` |
| Versioning | `planner-v5`, `match-v3`, `extract-v1` and the judge prompt version; `tools-v11`; a rules hash; a data hash. All of them appear on every answer and in the cache keys |
| Production grade | Fallbacks everywhere: model error → rule planner or rule brief; budget hit → stop and report; an invalid model ID → discarded and counted. Typed with pydantic, strict mypy on blocks and tests, and 282 tests |
| Efficiency | 600 lines decide in about 0.5 s. Without a model a chat answer takes about 60 ms (p50); the first answer on new data takes 2.8 s (was 22 s) because sales are summarised in DuckDB; cache hits take under 10 ms. Quality page 0.66 s (was 6 s), visits page 3.6 s (was 10.5 s) |
| Evaluation | `research/benchmark.py` covers accuracy, latency, CPU, memory, tokens and cost per method, plus every miss with its file and line, and a second-model judge. `research/testset/cases.jsonl` holds 32 hand-written cases |

## Benchmark with the model (current data, cache off, 3 runs)

| Method | Match | Finding | Time | Cost | Tokens in/out |
| --- | --- | --- | --- | --- | --- |
| normalized (chosen, no model) | 100% | 98.3% | 0.5 s | $0 | 0 |
| model on every line | 99.8–100% | 98.3% | 406–426 s | $0.025 | 113–115k / 28k |
| cascade (rule, then model on 8 uncertain lines) | 100% | 98.3% | 21–46 s | $0.0016 | 11.6k / 0.9k |

The model on every line costs 16 times more, takes 9 to 20 times longer, and in 2 of 3 runs missed one line. The rules alone are as accurate, free and the same every time, which is why they decide. Full table: `research/benchmark.md`.

## Running with a real model

```bash
cp .env.example .env              # set MODEL_PROVIDER and its keys
make benchmark WITH_MODEL=1       # adds the llm and cascade rows, and judges their misses
# optional: a different judge
JUDGE_MODEL_PROVIDER=azure JUDGE_MODEL_ID=gpt-6.2-sol make benchmark WITH_MODEL=1
```

In the desk, tick **model** in the chat to use the model planner, and choose **cascade** or **llm** under Settings, Matching.

### A deployment per task

Each task can use its own deployment. A setting prefixed with the task overrides the plain one for that task only; a task without its own settings uses the main model, and all of a run's models share one budget (`MODEL_BUDGET_USD`).

| Task | Prefix | Where | Deployment now |
|---|---|---|---|
| Investigation agent | `AGENT_` | `check_proof` (`model_role: agent` in usecase.yaml) | main: gpt-6.2-sol |
| Deduction matching | `MATCH_` | `match_deductions` with llm / cascade (`model_role: match`) | gpt-6-luna |
| Ask / Inspect assistant | `CHAT_` | the desk's chat | main: gpt-6.2-sol |
| Benchmark judge | `JUDGE_` | `research/benchmark.py` | main: gpt-6.2-sol |

A task on another model needs its own price line (`MATCH_MODEL_PRICE_PER_MTOK=0.10,0.50`); without one its cost is flagged, not counted at the main model's price.

### Not paying twice

- **Answer cache** (`shelfguard/model_cache.py`, `runs/model_cache.sqlite`): a request already answered (same deployment, prompt, messages and token limit) is answered from the cache: no request, no tokens, $0. A rerun on unchanged data replays every answer; only requests that changed are paid for. `MODEL_CACHE=off` turns it off; delete the file to start over.
- **Same run, not run again** (`demo/server.py`): a run with the model whose data, settings, rules, code and models match the run on screen is not started. The desk says when it finished and that no tokens were used, and offers **Run anyway** (then served from the cache at $0).
- **Chat answers** are cached for 24 hours per question, data version and rules version, and marked "answered before: from the cache, no tokens used".
- **The agent finishes**: it is told how many steps are left and must answer on the last one, so an investigation is never cut off at the step cap with nothing to show for its calls.
