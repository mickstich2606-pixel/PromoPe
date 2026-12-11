# data/

You generate your own synthetic data from your statement's data spec. Two teams
share a statement; agree the layout first and write it in `data/SCHEMA.md`.

```bash
make data SEED=42 OUT=data/out      # python data/generate.py --seed 42 --out data/out
```

For a new dataset that does not read the supplied reference ZIP or PDF, run:

```powershell
python data/generate.py --seed 43 --out data/seed1_independent_43/seed1
python -m research.eval --data-dir data/seed1_independent_43/seed1
```

`generate.py` creates the CSVs, agreement documents, graph, metadata and answer
key from the seed. It plants invalid or partial findings in 30% of deductions.
It also plants review cases for mixed and impossible dates, unknown stores in
agreements, missing terms, reversed dates, and an amendment with no amended date.
`quality_cases.json` identifies those records. The runner reads the `seed1/`
directory directly; packaging it as a ZIP is optional and separate.
`seed1_pipeline.py` is a separate adapter for the original reference `seed1.zip`.
It needs that ZIP because it modifies its rows; it is not the independent generator.

## The data dir

```
DATA_DIR/<table>.csv             raw tables -> raw.<table> in the store
DATA_DIR/<folder>/*.md           text documents -> ctx.store.documents("<folder>")
DATA_DIR/meta.json               {"statement", "seed", "as_of_date", "params"}; systems may read it
DATA_DIR/graph.json              optional knowledge graph (graph/README.md)
DATA_DIR/_key/answer_key.json    the truth; systems never read it, only eval does
```

CSV files: UTF-8, header row, comma separated. Dates `YYYY-MM-DD`; weeks as the
Monday's date; months `YYYY-MM`; lists inside a cell separated by `|`; an empty
cell is null.

### Normal input and the clean layer

Set `DATA_DIR` to the normal `seed1/` folder, for example
`data/seed1_result/seed1`. The runner's `raw.*` schema is only its in-memory
ingestion stage for that directory; it does not read the separate `seed1_raw/`
folder. `load_sources` normalizes the normal CSVs into `clean.*` and writes
row-level problems to `clean.quality_issues`. The agreement step parses prose,
tables and numbered amendments into `clean.agreements`, including the source
file for each effective term. The separate `check_data_quality` block reads the
clean tables and agreement documents, audits required fields, dates, numbers,
booleans and references, and combines issues in `clean.quality_issues`. The run
log shows a count and one record example for each issue type. Matching, proof,
graph and KPI blocks then use the clean tables. An unparseable deduction is
retained and routed to the analyst, so it cannot stop the other findings.

Verify the integration with
`python -m research.eval --data-dir data/seed1_result/seed1`. The key is read
only by the evaluator, after the runtime has produced its results.

## The answer key

```json
{"statement": 3, "seed": 42,
 "records": {"cases": [{"case_id": "C0001", "late": true, "reason": "carrier"}],
             "transactions": [{"txn_id": "T01", "suspicious": false}]}}
```

Records are grouped by record type. Each record has the id fields and the expected
values for every item in scope (not only the positives). `make eval` scores your
`research/results.json`, which has the same record types and id fields, against it.

The store refuses to load anything under `_key/`, a query cannot read files, and
the contract tests fail if a block mentions the answer key.

## Rules

- **Seeded.** The same seed gives the same files. Use `random.Random(seed)`.
- **Plant what to find, and decoys.** The eval can only score what you know is
  there. A decoy looks like the signal but is not (the sample plants a delivery
  spike that is not a product problem).
- **Make it hard enough.** If a keyword rule gets 100%, a model has nothing to show.
- **Same layout for every seed**, and the one in `SCHEMA.md`, so judges can swap
  your data for the other team's on the same statement.
- **No model calls while generating for eval.** Text documents come from the
  committed pool in `data/templates/`; the seed picks and fills them.
- Generated data dirs are not committed (`.gitignore`); commit the generator,
  `SCHEMA.md` and `templates/`.

The sample's generator, `examples/sample_reviews/data/generate.py`, is a complete
example.
