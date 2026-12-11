"""Check standardized tables and agreement documents without removing rows."""

from __future__ import annotations

from collections import Counter
from decimal import Decimal, InvalidOperation

from pydantic import BaseModel

from contract.block import Block, BlockContext, BlockResult, NoSettings
from shelfguard.normalization import parse_date

REQUIRED = {
    "retailers": ("retailer_id", "name"),
    "stores": ("store_id", "retailer_id", "region", "cluster"),
    "products": ("product_id", "brand", "category", "list_price"),
    "deductions": (
        "deduction_id",
        "retailer_id",
        "invoice_id",
        "date",
        "period_start",
        "period_end",
        "amount",
        "stores_cited",
        "reference_text",
    ),
    "visits": ("visit_id", "store_id", "date"),
    "sales_weekly": ("week", "store_id", "product_id", "units", "price"),
    "agreements": (
        "agreement_id",
        "retailer_id",
        "promo_code",
        "mechanic",
        "start_date",
        "end_date",
        "monthly_fee_inr",
        "threshold_pct",
        "stores",
        "products",
    ),
}
KEYS = {
    "retailers": "retailer_id",
    "stores": "store_id",
    "products": "product_id",
    "deductions": "deduction_id",
    "visits": "visit_id",
    "agreements": "agreement_id",
}
DATES = {
    "deductions": ("date", "period_start", "period_end"),
    "visits": ("date",),
    "sales_weekly": ("week",),
    "agreements": ("start_date", "end_date"),
}
NUMBERS = {
    "products": ("list_price",),
    "deductions": ("amount",),
    "visits": ("shelf_share_pct",),
    "sales_weekly": ("units", "price"),
    "agreements": ("monthly_fee_inr", "threshold_pct", "shelf_share_pct"),
}
BOOLEANS = ("display_present", "promo_price_seen", "out_of_stock")


class CheckDataQualityInput(BaseModel):
    """The clean tables and documents are already in the store."""


class CheckDataQualityOutput(BaseModel):
    issues: int
    summary: str


class CheckDataQuality(Block[CheckDataQualityInput, CheckDataQualityOutput]):
    name = "check_data_quality"
    input_model = CheckDataQualityInput
    output_model = CheckDataQualityOutput
    settings_model = NoSettings

    def run(
        self, inputs: CheckDataQualityInput, ctx: BlockContext
    ) -> BlockResult[CheckDataQualityOutput]:
        present = set(ctx.store.tables())
        issues = (
            ctx.store.query("SELECT * FROM clean.quality_issues")
            if "clean.quality_issues" in present
            else []
        )
        seen_issues = {
            tuple(
                str(row.get(field) or "")
                for field in ("source", "record_id", "field", "issue", "raw_value")
            )
            for row in issues
        }

        def add(
            table: str, record_id: str, field: str, code: str, value: object = ""
        ) -> None:
            raw_value = str(value or "")
            identity = (table, record_id, field, code, raw_value)
            if identity not in seen_issues:
                seen_issues.add(identity)
                issues.append(
                    {
                        "source": table,
                        "record_id": record_id,
                        "field": field,
                        "issue": code,
                        "raw_value": raw_value,
                    }
                )

        data = {
            name: ctx.store.query(f"SELECT * FROM clean.{name}")
            for name in REQUIRED
            if f"clean.{name}" in present
        }
        for name, rows in data.items():
            if f"raw.{name}" in present:
                raw_count = ctx.store.query(f"SELECT count(*) AS n FROM raw.{name}")[0][
                    "n"
                ]
                if name != "agreements" and raw_count != len(rows):
                    add(
                        name,
                        "*",
                        "rows",
                        "row_count_mismatch",
                        f"{raw_count}|{len(rows)}",
                    )
            ids: set[str] = set()
            for index, row in enumerate(rows, start=1):
                record_id = str(row.get(KEYS.get(name, "")) or f"row:{index}")
                if name == "sales_weekly":
                    record_id = "|".join(
                        str(row.get(field) or "")
                        for field in ("week", "store_id", "product_id")
                    )
                if name in KEYS:
                    if record_id in ids:
                        add(name, record_id, KEYS[name], "duplicate_id", record_id)
                    ids.add(record_id)
                for field in REQUIRED[name]:
                    if not str(row.get(field) or "").strip():
                        add(name, record_id, field, "missing_required")
                for field in DATES.get(name, ()):
                    value = str(row.get(field) or "").strip()
                    parsed = parse_date(value) if value else None
                    if value and parsed is None:
                        add(name, record_id, field, "invalid_date", value)
                    elif (
                        field == "week" and parsed is not None and parsed.weekday() != 0
                    ):
                        add(name, record_id, field, "not_monday", value)
                for field in NUMBERS.get(name, ()):
                    value = str(row.get(field) or "").strip()
                    if not value:
                        continue
                    try:
                        number = Decimal(value.replace(",", ""))
                        if not number.is_finite():
                            raise InvalidOperation
                    except InvalidOperation:
                        add(name, record_id, field, "invalid_number", value)
                        continue
                    if number < 0 or (
                        field in ("shelf_share_pct", "threshold_pct") and number > 100
                    ):
                        add(name, record_id, field, "out_of_range", value)
                if name == "visits":
                    for field in BOOLEANS:
                        value = str(row.get(field) or "").strip().lower()
                        if value and value not in ("true", "false"):
                            add(name, record_id, field, "invalid_boolean", value)
                if name == "deductions":
                    start = parse_date(row.get("period_start"))
                    end = parse_date(row.get("period_end"))
                    if start and end and start > end:
                        add(
                            name,
                            record_id,
                            "period_start|period_end",
                            "date_order_mismatch",
                        )
                if name == "agreements":
                    start = parse_date(row.get("start_date"))
                    end = parse_date(row.get("end_date"))
                    if start and end and start > end:
                        add(
                            name,
                            record_id,
                            "start_date|end_date",
                            "date_order_mismatch",
                        )

        retailer_ids = {str(row["retailer_id"]) for row in data.get("retailers", [])}
        stores = {
            str(row["store_id"]): str(row["retailer_id"])
            for row in data.get("stores", [])
        }
        products = {str(row["product_id"]) for row in data.get("products", [])}
        for row in data.get("stores", []):
            if str(row["retailer_id"]) not in retailer_ids:
                add(
                    "stores",
                    str(row["store_id"]),
                    "retailer_id",
                    "unknown_retailer",
                    row["retailer_id"],
                )
        for table in ("deductions", "agreements"):
            for row in data.get(table, []):
                record_id = str(row[KEYS[table]])
                if str(row["retailer_id"]) not in retailer_ids:
                    add(
                        table,
                        record_id,
                        "retailer_id",
                        "unknown_retailer",
                        row["retailer_id"],
                    )
                field = "stores_cited" if table == "deductions" else "stores"
                for store_id in str(row.get(field) or "").split("|"):
                    store_id = store_id.strip()
                    if store_id and store_id not in stores:
                        add(table, record_id, field, "unknown_store", store_id)
                    elif store_id and stores[store_id] != str(row["retailer_id"]):
                        add(
                            table, record_id, field, "store_retailer_mismatch", store_id
                        )
                if table == "agreements":
                    for product_id in str(row.get("products") or "").split("|"):
                        product_id = product_id.strip()
                        if product_id and product_id not in products:
                            add(
                                table,
                                record_id,
                                "products",
                                "unknown_product",
                                product_id,
                            )
        for table in ("visits", "sales_weekly"):
            for row in data.get(table, []):
                record_id = str(
                    row.get("visit_id")
                    or "|".join(
                        str(row.get(f) or "")
                        for f in ("week", "store_id", "product_id")
                    )
                )
                if str(row["store_id"]) not in stores:
                    add(table, record_id, "store_id", "unknown_store", row["store_id"])
                if table == "sales_weekly" and str(row["product_id"]) not in products:
                    add(
                        table,
                        record_id,
                        "product_id",
                        "unknown_product",
                        row["product_id"],
                    )

        if "clean.agreements" in present:
            parsed_ids = {str(row["agreement_id"]) for row in data["agreements"]}
            for doc in ctx.store.documents("agreements"):
                if "_amend_" not in doc["id"] and doc["id"] not in parsed_ids:
                    add(
                        "agreements",
                        doc["id"],
                        "terms",
                        "invalid_or_incomplete_agreement",
                        doc["path"],
                    )

        if issues:
            ctx.store.write("clean.quality_issues", issues)
        counts = Counter(str(row["issue"]) for row in issues)
        row_status = (
            "row count mismatch detected"
            if counts["row_count_mismatch"]
            else "CSV row counts match source"
        )
        summary = f"{len(issues)} issues across {len(counts)} types; {row_status}"
        ctx.note(summary)
        for code in sorted(counts):
            example = next(row for row in issues if row["issue"] == code)
            ctx.note(
                f"quality {code}: {counts[code]} (example "
                f"{example['source']}/{example['record_id']} {example['field']})"
            )
        return ctx.result(CheckDataQualityOutput(issues=len(issues), summary=summary))
