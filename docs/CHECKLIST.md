# ShelfGuard: the review checklist, item by item

Each row says what was asked, whether it is done, and where to look in the code. All numbers come from the current data in `data/out` (600 deductions, 175 agreements, 480 stores), run offline with `python -m research.eval --data-dir data/out --offline` unless a row says a model was used.

Status: **Done** = built, tested and running on the current data. **Partly** = built, with a limit stated in the row.

## 1. Krishna's final checklist

| # | Item | Status | Where in the code | How to see it |
| --- | --- | --- | --- | --- |
| 1 | Rules are settings, not code: the finding rules, ₹2,00,000 limit, stores, mechanic | Done | `usecase/rules.yaml` (the values), `shelfguard/rules_config.py` (defaults, checks, `set`), `shelfguard/rules.py` (the rules that read them) | `python -m shelfguard.rules_config show`; Inspect ShelfGuard: "what rules is this running on" |
| 2 | The seed data is driven by settings too | Done | `data/generator.yaml`, `data/generate.py`, `data/quality_plants.py` | `make data` |
| 3 | One agreement can carry more than one mechanic | Done | `shelfguard/agreements.py:mechanics_in` reads them, joined with `+`; `shelfguard/notes.py:mechanic_shown` needs every one of them on a visit | test `tests/test_standardize.py` (two mechanics) |
| 4 | Compare exact, fuzzy and model matching, with every miss and an LLM judge | Done | `research/benchmark.py`, `shelfguard/llm_match.py`, `shelfguard/llm_judge.py` | `research/benchmark.md`; misses in `research/misses/<method>.jsonl` |
| 5 | Accuracy, latency, CPU, memory, tokens and cost per method | Done | `research/benchmark.py:_measure`, `_score` | `research/benchmark.md`, including 3 repeat runs |
| 6 | The model is used only when needed | Done | Matching: `cascade` sends only uncertain lines (8 calls, not 65). Reading agreements: `shelfguard/llm_extract.py` is asked only about agreements with missing terms, and only for those terms. Proof: the agent sees at most `agent.case_cap` (12) cases | On the current data: 0 model calls in the pipeline, because nothing needs one |
| 7 | Agentic where it helps | Done | `blocks/check_proof/block.py` (the analyst agent and its tools, including `get_links` over the link graph); `shelfguard/assistant/` (the chat) | `docs/PROMOPE_REVIEW.md` section 2 |
| 8 | Contradictory and wrong data | Done | `shelfguard/quality.py` (the scan), `blocks/check_data_quality/` | Desk: **Data quality**. Current data: 4 notes that contradict the checkbox, nothing else |
| 9 | Notes override a ticked box | Done | `shelfguard/notes.py:notes_cancel_display`, `notes_cancel_price`, `visit_out_of_stock`; phrases in `usecase/rules.yaml` (English, Hinglish and Tamil-English) | Notes can only take compliance away, never add it |
| 10 | Data connectivity | Done | `data_lineage` tool in `shelfguard/assistant/tools.py`; `kpi.links` graph from `blocks/build_kpis` | Inspect ShelfGuard: "is all the data connected correctly?" |
| 11 | KPIs | Done | `blocks/build_kpis/block.py` (sales lift against 8 baseline weeks), `blocks/track_outcomes/block.py` | Desk: overview |
| 12 | Security | Done | `docs/SECURITY.md` | Inspect ShelfGuard: "what are the security policies?" |
| 13 | Data quarantine as a setting, everything allowed by default | Done | `data_quality.gate: false` in `usecase/rules.yaml`; `shelfguard/rules.py:_hold` | Desk: **Run with the gate** / **Run without the gate** |
| 14 | Agreements with all their terms, plus amendments; otherwise REVIEW DATA | Done | `shelfguard/agreements.py:read_agreements` merges amendments in number order and records which file set each term (`file_for`). An agreement missing a needed term becomes `Incomplete`; `shelfguard/rules.py:hold_incomplete` sends its deductions to REVIEW DATA, gate or no gate | Current data: 175 read whole, 0 incomplete |
| 15 | Amendments take missing terms from the base agreement | Done | `shelfguard/agreements.py:read_agreements` (base first, then each amendment over it) | Inspect ShelfGuard: "what did the amendments change for A029?" (`amendment_changes`) |
| 16 | A standard layer with a configurable date format (MM/DD/YYYY, 30 Feb) | Done | `shelfguard/standardize.py`: dates in any written form, `standardize.date_order: DMY` or `MDY`; money in Rs, ₹, INR, lakh and Indian grouping; percentages. An impossible date such as 30 Feb is reported, never guessed | `tests/test_standardize.py` |
| 17 | The quality gate is a setting | Done | `data_quality.gate`, `hold_severities`, `disabled_checks`, required fields in `usecase/rules.yaml` | `python -m shelfguard.rules_config set data_quality.gate true` |
| 18 | Chat: Ask ShelfGuard (business questions) | Done | `shelfguard/assistant/` in `ask` mode | Desk: **Ask ShelfGuard** |
| 19 | Chat: Inspect ShelfGuard (technical questions) | Done | Same engine in `inspect` mode; only Inspect can change a rule | Desk: **Inspect ShelfGuard** |
| 20 | Chat behaves as agentic RAG, e.g. "which stores have no agreement?" answered with store names | Done | `store_coverage` tool; `query_data` (read-only SQL over DuckDB, `shelfguard/assistant/sql.py`); the model plans the tools (`planner.py:model_loop`) and RAG supplies the documents (`rag.py`) | Answer on the current data: 32 of 480 stores, with their names |

## 2. AI engineering list

| Item | Status | Where in the code |
| --- | --- | --- |
| Memory in SQLite or DuckDB | Done | SQLite for the chat's memory: `shelfguard/assistant/memory.py` → `research/promo_memory.sqlite` (turns, summaries, entities, answer cache, metrics, spans). DuckDB for querying the data: `shelfguard/assistant/sql.py` (in memory, built once per data version) |
| Re-ranking RAG | Done | `shelfguard/assistant/rag.py`: BM25 top 20, then a weighted rerank (BM25, term coverage, exact id, title, proximity), and a model rerank of the top 8 when a model is on |
| Harness and guard rails | Done | `shelfguard/assistant/guard.py` (input, arguments, grounding, redaction), `sql.py` (one SELECT only, no file or network access, settings locked, 5 s timeout, 200 rows, 512 MB) |
| The model is not called for every line item | Done | Rules decide all 600 lines. The model only sees uncertain lines (cascade), missing agreement terms (`llm_extract.py`) and the capped analyst cases |
| Token optimisation | Done | Compact CSV rows capped at 15; one catalog line per agreement; batches of 10 lines; the agreement reader asks only for the missing terms; answer cache. Cascade uses 11.6k input tokens against 113k for the model on every line |
| AI metrics dashboard: cost, latency and more | Done | Desk: **AI metrics** (`/api/metrics`, `/api/trace/<id>`); runs in `runs/*.json` and `runs/spend.csv` |
| Production grade at scale | Done | Sales (753k rows) are read by DuckDB, not Python; visits are indexed; every model step has a fallback; a budget caps spend; typed with pydantic; strict mypy |
| Effective guard rails | Done | `docs/SECURITY.md` |
| Caching | Done | Model answer cache (`shelfguard/model_cache.py`), chat answer cache (24 h), tool-result cache, RAG index and DuckDB connection per data version, and the desk refuses to rerun a run that already finished |
| Tool registry with boundaries | Done | `shelfguard/assistant/tools.py`: 26 tools (`tools-v11`), each marked ask or inspect, with typed arguments. One tool writes (`set_rule`), and only in Inspect |
| Context window and memory for the chat | Done | `engine.py` and `memory.py`: a summary of older turns, the last 6 turns, remembered ids, and the slots read from the question |
| Plain functions, no framework | Done | No agent or LLM framework anywhere. The contract tests check imports in `blocks/` |

## 3. The review rubric

| Criterion | Status | Evidence |
| --- | --- | --- |
| Correctness | Done | Match 100% (585/585), finding 98.3% (118/120), filed automatically 86.7%, valid lines filed 0: PASS (`research/scorecard.md`) |
| Coding standards | Done | ruff format, ruff lint and strict mypy are clean |
| Structure and design | Done | One block per step, each with a manifest; shared logic in `shelfguard/`; one source of truth for agreements (`clean.agreements`) |
| Error handling and resilience | Done | Model error → rule path; budget hit → stop and report; bad settings refused with a message; impossible dates reported; an incomplete agreement is held, not guessed |
| Testing | Done | 282 tests, including 32 hand-written cases in `research/testset/cases.jsonl` and contract tests over every block |
| Agent design | Done | The agent cannot change a finding; it has a step cap and is told how many steps remain; `AgentStats` counts how each investigation ended |
| Security | Done | `docs/SECURITY.md` |
| Observability | Done | Trace id and spans on every chat answer; a run record for every pipeline run; AI metrics panel |
| Efficiency | Done | 600 lines decided in about 0.5 s; chat's first answer 2.8 s (was 22 s); quality page 0.66 s (was 6 s); visits page 3.6 s (was 10.5 s) |
| Documentation and versions | Done | `README.md`, `docs/`, `research/decision_note.md`; versions `tools-v11`, `planner-v5`, `match-v3`, `extract-v1`, plus a rules hash and a data hash on every answer |

## 4. Open points

| Point | Status |
| --- | --- |
| Model roles, the answer cache and the agent step note | Done. They live in `shelfguard/model_factory.py`, `shelfguard/model_cache.py` and `shelfguard/agent.py`. `contract/` matches the starter. |
| Planted faults in the generator match the new `SCHEMA.md` format | Partly: the current data has no planted faults beyond 4 note contradictions; the generator's plants follow the old format. Needs agreement on `SCHEMA.md` first |
