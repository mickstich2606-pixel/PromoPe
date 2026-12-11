"""match_deductions: tie each messy note to the agreements it names."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

from contract.block import Block, BlockContext, BlockResult
from shelfguard.agreements import agreements_from_documents, agreements_from_rows
from shelfguard.csvdata import deductions_from_rows
from shelfguard.matching import extract_codes, match_all
from shelfguard.notes import strip_injection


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
        tables = set(ctx.store.tables())
        stores_table = "clean.stores" if "clean.stores" in tables else "raw.stores"
        stores = ctx.store.query(f"SELECT store_id, cluster FROM {stores_table}")
        agreements = (
            agreements_from_rows(ctx.store.query("SELECT * FROM clean.agreements"))
            if "clean.agreements" in tables
            else agreements_from_documents(ctx.store.documents("agreements"), stores)
        )
        deduction_table = (
            "clean.deductions" if "clean.deductions" in tables else "raw.deductions"
        )
        raw_rows = ctx.store.query(f"SELECT * FROM {deduction_table}")
        deductions = []
        for row in raw_rows:
            try:
                deductions.extend(deductions_from_rows([row]))
            except (ValueError, TypeError, KeyError):
                ctx.note(
                    f"{row.get('deduction_id')}: malformed deduction sent to analyst"
                )
        found = match_all(
            deductions,
            agreements,
            method=settings.match_method,
            guard=settings.guard_references,
        )
        by_id = {agreement.agreement_id: agreement for agreement in agreements}
        by_promo = {agreement.promo_code.upper(): agreement for agreement in agreements}
        issues = []
        for row in raw_rows:
            reference = str(row.get("reference_text") or "")
            if settings.guard_references:
                reference, _removed = strip_injection(reference)
            named_ids, named_promos = extract_codes(reference, flex=True)
            retailer_id = str(row.get("retailer_id") or "")
            unknown = any(
                code not in by_id or by_id[code].retailer_id != retailer_id
                for code in named_ids
            ) or any(
                code not in by_promo or by_promo[code].retailer_id != retailer_id
                for code in named_promos
            )
            if unknown:
                issues.append(
                    {
                        "source": "deductions",
                        "record_id": str(row["deduction_id"]),
                        "field": "reference_text",
                        "issue": "unknown_agreement_reference",
                        "raw_value": str(row["reference_text"]),
                    }
                )
        if issues:
            ctx.store.write("clean.quality_issues", issues, mode="append")
        matches = [
            Match(
                deduction_id=str(row["deduction_id"]),
                agreement_ids=found.get(str(row["deduction_id"]), []),
            )
            for row in raw_rows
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
