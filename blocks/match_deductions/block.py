"""match_deductions: tie each messy note to the agreements it names."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

from contract.block import Block, BlockContext, BlockResult
from shelfguard.agreements import agreements_from_documents
from shelfguard.csvdata import deductions_from_rows
from shelfguard.matching import match_all


class MatchDeductionsInput(BaseModel):
    """No inputs from earlier steps. The rows are in the store."""


class Match(BaseModel):
    model_config = ConfigDict(extra="forbid")

    deduction_id: str
    agreement_ids: list[str]


class MatchDeductionsOutput(BaseModel):
    matches: list[Match]
    summary: str


class MatchDeductionsSettings(BaseModel):
    match_method: Literal["normalized", "literal", "fuzzy"] = "normalized"
    guard_references: bool = True


class MatchDeductions(Block[MatchDeductionsInput, MatchDeductionsOutput]):
    name = "match_deductions"
    input_model = MatchDeductionsInput
    output_model = MatchDeductionsOutput
    settings_model = MatchDeductionsSettings

    def run(
        self, inputs: MatchDeductionsInput, ctx: BlockContext
    ) -> BlockResult[MatchDeductionsOutput]:
        settings = MatchDeductionsSettings.model_validate(ctx.settings)
        stores = ctx.store.query("SELECT store_id, cluster FROM raw.stores")
        products = ctx.store.query(
            "SELECT product_id, brand, category FROM raw.products"
        )
        agreements = agreements_from_documents(
            ctx.store.documents("agreements"), stores, products
        )
        deductions = deductions_from_rows(
            ctx.store.query("SELECT * FROM raw.deductions")
        )
        found = match_all(
            deductions,
            agreements,
            method=settings.match_method,
            guard=settings.guard_references,
        )
        matches = [
            Match(
                deduction_id=deduction.deduction_id,
                agreement_ids=found[deduction.deduction_id],
            )
            for deduction in deductions
        ]
        ctx.store.write(
            "clean.matches",
            [
                {
                    "deduction_id": match.deduction_id,
                    "agreement_ids": "|".join(match.agreement_ids),
                }
                for match in matches
            ],
        )
        named = sum(1 for match in matches if match.agreement_ids)
        ctx.note(f"matched {named} of {len(matches)} deductions")
        return ctx.result(
            MatchDeductionsOutput(
                matches=matches,
                summary=f"{named} of {len(matches)} deductions named an agreement",
            )
        )
