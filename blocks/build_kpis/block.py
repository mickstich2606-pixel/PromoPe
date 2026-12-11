"""build_kpis: weekly sales of the promoted products, in the promoted shops."""

from __future__ import annotations

import datetime as dt

from pydantic import BaseModel

from contract.block import Block, BlockContext, BlockResult, NoSettings


class BuildKpisInput(BaseModel):
    """No inputs."""


class BuildKpisOutput(BaseModel):
    rows: int
    units: int
    summary: str


def _as_date(value: object) -> dt.date:
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    return dt.date.fromisoformat(str(value)[:10])


class _Window(BaseModel):
    agreement_id: str
    start: dt.date
    end: dt.date
    stores: set[str]
    products: set[str]


class BuildKpis(Block[BuildKpisInput, BuildKpisOutput]):
    name = "build_kpis"
    input_model = BuildKpisInput
    output_model = BuildKpisOutput
    settings_model = NoSettings

    def run(
        self, inputs: BuildKpisInput, ctx: BlockContext
    ) -> BlockResult[BuildKpisOutput]:
        agreements = [
            _Window(
                agreement_id=str(row["agreement_id"]),
                start=_as_date(row["start_date"]),
                end=_as_date(row["end_date"]),
                stores=set(str(row["stores"] or "").split("|")) - {""},
                products=set(str(row["products"] or "").split("|")) - {""},
            )
            for row in ctx.store.query(
                "SELECT agreement_id, start_date, end_date, stores, products "
                "FROM clean.agreements"
            )
        ]
        totals: dict[str, int] = {}
        for sale in ctx.store.query(
            "SELECT week, store_id, product_id, units FROM raw.sales_weekly"
        ):
            week = _as_date(sale["week"])
            store_id = str(sale["store_id"])
            product_id = str(sale["product_id"])
            units = int(sale["units"])
            for agreement in agreements:
                if (
                    store_id not in agreement.stores
                    or product_id not in agreement.products
                ):
                    continue
                if agreement.start <= week <= agreement.end:
                    totals[agreement.agreement_id] = (
                        totals.get(agreement.agreement_id, 0) + units
                    )
        rows = [
            {"agreement_id": agreement_id, "units": units}
            for agreement_id, units in sorted(totals.items())
        ]
        if rows:
            ctx.store.write("kpi.promotion_sales", rows)
        units = sum(totals.values())
        ctx.note(f"promotion sales: {units} units across {len(rows)} agreements")
        return ctx.result(
            BuildKpisOutput(
                rows=len(rows),
                units=units,
                summary=f"{units} units sold during the promotions",
            )
        )
