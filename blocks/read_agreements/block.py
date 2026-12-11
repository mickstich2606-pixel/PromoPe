"""read_agreements: pull the terms, including amendments, out of the markdown."""

from __future__ import annotations

import re

from pydantic import BaseModel

from contract.block import Block, BlockContext, BlockResult, NoSettings
from shelfguard.agreements import (
    agreement_row,
    agreements_from_documents,
    parse_terms,
)
from shelfguard.freeform import prose_terms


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
        table = "clean.stores" if "clean.stores" in ctx.store.tables() else "raw.stores"
        stores = ctx.store.query(f"SELECT store_id, cluster FROM {table}")
        documents = ctx.store.documents("agreements")
        views = agreements_from_documents(documents, stores)
        rows = [agreement_row(view) for view in views]
        ctx.store.write("clean.agreements", rows)
        parsed_ids = {view.agreement_id for view in views}
        issues = [
            {
                "source": "agreements",
                "record_id": doc["id"],
                "field": "terms",
                "issue": "invalid_or_incomplete_agreement",
                "raw_value": doc["path"],
            }
            for doc in documents
            if "_amend_" not in doc["id"] and doc["id"] not in parsed_ids
        ]
        store_ids = {str(row["store_id"]) for row in stores}
        for doc in documents:
            doc_id = doc["id"]
            document = doc["text"]
            for store_id in set(re.findall(r"\bS\d{3,4}\b", document, re.I)):
                if store_id.upper() not in store_ids:
                    issues.append(
                        {
                            "source": "agreements",
                            "record_id": doc_id,
                            "field": "stores",
                            "issue": "unknown_store",
                            "raw_value": store_id,
                        }
                    )
            is_amendment = "_amend_" in doc_id
            terms, _quotes = parse_terms(document)
            if not terms:
                terms, _quotes = prose_terms(document, amendment=is_amendment)
            if is_amendment:
                for match in re.finditer(
                    r"(?:start|end)\s+date[ \t]*:[ \t]*([^\r\n]*)", document, re.I
                ):
                    if not match.group(1).strip():
                        issues.append(
                            {
                                "source": "agreements",
                                "record_id": doc_id,
                                "field": "date",
                                "issue": "missing_amended_date_value",
                                "raw_value": doc["path"],
                            }
                        )
            elif doc_id not in parsed_ids:
                for field in (
                    "retailer_id",
                    "promo_code",
                    "mechanic",
                    "start_date",
                    "end_date",
                    "monthly_fee_inr",
                    "compliance_threshold_pct",
                    "products",
                ):
                    if not terms.get(field):
                        issues.append(
                            {
                                "source": "agreements",
                                "record_id": doc_id,
                                "field": field,
                                "issue": "missing_mandatory_term",
                                "raw_value": doc["path"],
                            }
                        )
                if not terms.get("stores") and not terms.get("cluster"):
                    issues.append(
                        {
                            "source": "agreements",
                            "record_id": doc_id,
                            "field": "stores",
                            "issue": "missing_mandatory_term",
                            "raw_value": doc["path"],
                        }
                    )
                if (
                    terms.get("start_date")
                    and terms.get("end_date")
                    and terms["start_date"] > terms["end_date"]
                ):
                    issues.append(
                        {
                            "source": "agreements",
                            "record_id": doc_id,
                            "field": "start_date|end_date",
                            "issue": "date_order_mismatch",
                            "raw_value": f"{terms['start_date']}|{terms['end_date']}",
                        }
                    )
        if issues:
            ctx.store.write("clean.quality_issues", issues, mode="append")
        ctx.note(f"read {len(views)} agreements after amendments")
        return ctx.result(
            ReadAgreementsOutput(
                agreements=len(views),
                summary=f"{len(views)} agreements, amendments applied",
            )
        )
