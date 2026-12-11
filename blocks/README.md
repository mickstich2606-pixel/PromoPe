# blocks/

One folder per block. The folder name is the block name (lower case, underscores).

```
blocks/
  find_late_orders/
    block.py         the Block subclass and its pydantic models
    manifest.yaml    what it does, needs and changes (validated against contract/manifest.schema.json)
    test_block.py    its own tests, using contract.block.make_context()
```

Start by copying a sample block that looks like yours from
`examples/sample_reviews/blocks/` and renaming it (folder, `name`, manifest).

## block.py

```python
from pydantic import BaseModel

from contract.block import Block, BlockContext, BlockResult


class FindLateInput(BaseModel):
    orders: list[Order]  # define Order here; do not import it from another block


class FindLateOutput(BaseModel):
    late: list[Order]
    summary: str  # optional; the runner prints `summary` of the last step


class FindLateSettings(BaseModel):
    days_late: int = 3


class FindLateOrders(Block[FindLateInput, FindLateOutput]):
    name = "find_late_orders"
    input_model = FindLateInput
    output_model = FindLateOutput
    settings_model = FindLateSettings

    def run(
        self, inputs: FindLateInput, ctx: BlockContext
    ) -> BlockResult[FindLateOutput]:
        settings = FindLateSettings.model_validate(ctx.settings)
        ...
        ctx.decide("O-1042", "late", "promised 3 Nov, not shipped by 7 Nov")
        return ctx.result(FindLateOutput(late=late, summary=f"{len(late)} late orders"))
```

What a block may use, all from `ctx`:

| | |
|---|---|
| `ctx.store.query(sql)` | read-only SQL over `raw.*`, `clean.*`, `kpi.*` (DuckDB); cannot read files |
| `ctx.store.documents("folder")` | the `DATA_DIR/folder/*.md` documents as `{"id", "path", "text"}` |
| `ctx.store.meta` | `DATA_DIR/meta.json`: statement, seed, as_of_date, params |
| `ctx.store.write("clean.x" or "kpi.x", rows)` | build a clean or KPI table that later blocks query; works in a dry run (the store lives for one run) |
| `ctx.store.write_query("clean.x", "SELECT ...")` | the same, built from a query inside DuckDB: much faster for large tables |
| `ctx.outbox.write("name.md", text)` | files that go out (reports, drafts); refused in a dry run |
| `ctx.graph` | `neighbors`, `find`, `path`, `as_tools()` for an agent |
| `ctx.model` | `complete(messages, schema=...)`; may be `None`: have an offline fallback |
| `ctx.settings` | the manifest defaults plus the use case's overrides |
| `ctx.decide(subject, decision, reason)` | record a choice someone may want to check |
| `ctx.note(text)` / `ctx.log(text)` | log a line (`note` also keeps it in the record) |

Two things that catch people out:

- Blocks don't import each other, so each block declares the fields it needs. Put
  `model_config = ConfigDict(extra="forbid")` on your input models: then a field
  renamed in an earlier block fails loudly here instead of being dropped silently.
- A column called `date` clashes with the `date` type under mypy. Write
  `import datetime as dt` and `date: dt.date`.

Never: open a database or HTTP connection, read `os.environ`, import another block,
import a model SDK or an agent framework, or read `_key/`. `tests/test_contract.py`
fails if you do. Any other pip library is fine.

## Results and evidence

The block that produces your final answers outputs a list whose items become
`results.json` records: the answer key's id fields, your predicted fields, and
`evidence`. Use `contract.scoring.Evidence` and point `results:` in `usecase.yaml`
at the list:

```python
from contract.scoring import Evidence


class CaseResult(BaseModel):
    case_id: str
    late: bool
    evidence: list[
        Evidence
    ]  # Evidence(source="orders", id="O-1042", quote="shipped 9 Nov")
```

```yaml
results:
  cases: $decide.results
```

## manifest.yaml

Fields: `name`, `version`, `description`, `use_when`, `not_for`, `inputs`, `outputs`,
`data_needed`, `writes` (empty list if read-only), `needs_approval`, `settings` (each
with a `default`), `use_case_types` (one or more of `analytics_automation`,
`decision_intelligence`, `process_automation`, `process_optimization`).

The contract tests check that `inputs` and `outputs` list the model fields in order
and that every setting default matches `settings_model`.

## test_block.py

```python
from contract.block import make_context
from contract.model import FakeModel

from .block import FindLateInput, FindLateOrders


def test_finds_late_orders() -> None:
    ctx = make_context(settings={"days_late": 2})  # in-memory store, dry run
    result = FindLateOrders().run(FindLateInput(orders=[...]), ctx)
    assert ...
```

Use `FakeModel([...scripted replies...])` to test the model path without a key.
