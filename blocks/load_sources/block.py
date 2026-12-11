"""load_sources: copy the raw tables into clean.* for the later blocks."""

from __future__ import annotations

from pydantic import BaseModel

from contract.block import Block, BlockContext, BlockResult, NoSettings


class LoadSourcesInput(BaseModel):
    """No inputs: the tables are already in the store."""


class LoadSourcesOutput(BaseModel):
    deductions: int
    visits: int
    sales: int
    summary: str


class LoadSources(Block[LoadSourcesInput, LoadSourcesOutput]):
    name = "load_sources"
    input_model = LoadSourcesInput
    output_model = LoadSourcesOutput
    settings_model = NoSettings

    def run(
        self, inputs: LoadSourcesInput, ctx: BlockContext
    ) -> BlockResult[LoadSourcesOutput]:
        counts = {}
        for name in ("deductions", "visits", "sales_weekly"):
            counts[name] = ctx.store.write_query(
                f"clean.{name}", f"SELECT * FROM raw.{name}"
            )
        ctx.note(
            f"loaded {counts['deductions']} deductions, "
            f"{counts['visits']} visits, {counts['sales_weekly']} sales rows"
        )
        return ctx.result(
            LoadSourcesOutput(
                deductions=counts["deductions"],
                visits=counts["visits"],
                sales=counts["sales_weekly"],
                summary=(
                    f"{counts['deductions']} deductions, "
                    f"{counts['visits']} visits, {counts['sales_weekly']} sales rows"
                ),
            )
        )
