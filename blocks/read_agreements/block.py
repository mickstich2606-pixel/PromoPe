"""read_agreements: pull the terms, including amendments, out of the markdown."""

from __future__ import annotations

from pydantic import BaseModel

from contract.block import Block, BlockContext, BlockResult, NoSettings
from shelfguard.agreements import agreements_from_documents


class ReadAgreementsInput(BaseModel):
    """No inputs: the markdown is in the store."""


class ReadAgreementsOutput(BaseModel):
    agreements: int
    summary: str


class ReadAgreements(Block[ReadAgreementsInput, ReadAgreementsOutput]):
    name = "read_agreements"
    input_model = ReadAgreementsInput
    output_model = ReadAgreementsOutput
    settings_model = NoSettings

    def run(
        self, inputs: ReadAgreementsInput, ctx: BlockContext
    ) -> BlockResult[ReadAgreementsOutput]:
        stores = ctx.store.query("SELECT store_id, cluster FROM raw.stores")
        products = ctx.store.query(
            "SELECT product_id, brand, category FROM raw.products"
        )
        views = agreements_from_documents(
            ctx.store.documents("agreements"), stores, products
        )
        rows = [
            {
                "agreement_id": view.agreement_id,
                "retailer_id": view.retailer_id,
                "promo_code": view.promo_code,
                "mechanic": view.mechanic,
                "start_date": view.start.isoformat(),
                "end_date": view.end.isoformat(),
                "monthly_fee_inr": view.fee,
                "threshold_pct": view.threshold_pct,
                "shelf_share_pct": ""
                if view.shelf_share is None
                else str(view.shelf_share),
                "stores": "|".join(sorted(view.stores)),
                "products": "|".join(view.products),
                "cluster": view.cluster or "",
            }
            for view in views
        ]
        ctx.store.write("clean.agreements", rows)
        ctx.note(f"read {len(views)} agreements after amendments")
        return ctx.result(
            ReadAgreementsOutput(
                agreements=len(views),
                summary=f"{len(views)} agreements, amendments applied",
            )
        )
