"""load_sources: normalize the normal input tables without losing rows."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from pydantic import BaseModel

from contract.block import Block, BlockContext, BlockResult, NoSettings
from shelfguard.normalization import normalize_rows
from shelfguard.notes import notes_cancel_display, notes_cancel_price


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
        issues: list[dict[str, str]] = []
        prepared: dict[str, list[dict[str, str]]] = {}
        for name in ("deductions", "visits"):
            rows, found = normalize_rows(
                name, ctx.store.query(f"SELECT * FROM raw.{name}")
            )
            counts[name] = ctx.store.write(f"clean.{name}", rows)
            prepared[name] = rows
            issues.extend(found)
        counts["sales_weekly"] = ctx.store.write_query(
            "clean.sales_weekly",
            "SELECT coalesce(strftime(try_cast(week AS DATE), '%Y-%m-%d'), "
            "trim(cast(week AS VARCHAR))) AS week, "
            "trim(cast(store_id AS VARCHAR)) AS store_id, "
            "trim(cast(product_id AS VARCHAR)) AS product_id, "
            "trim(cast(units AS VARCHAR)) AS units, "
            "trim(cast(price AS VARCHAR)) AS price FROM raw.sales_weekly",
        )
        present = set(ctx.store.tables())
        selectors = {
            "retailers": "retailer_id, name",
            "stores": "store_id, retailer_id, region, cluster",
            "products": "product_id, brand, category, list_price",
        }
        for name, columns in selectors.items():
            if f"raw.{name}" in present:
                clean_columns = ", ".join(
                    f"trim(cast({column} AS VARCHAR)) AS {column}"
                    for column in columns.split(", ")
                )
                ctx.store.write_query(
                    f"clean.{name}", f"SELECT {clean_columns} FROM raw.{name}"
                )
                id_field = {
                    "retailers": "retailer_id",
                    "stores": "store_id",
                    "products": "product_id",
                }[name]
                for row in ctx.store.query(f"SELECT * FROM clean.{name}"):
                    for field in columns.split(", "):
                        if not row[field]:
                            issues.append(
                                {
                                    "source": name,
                                    "record_id": row[id_field],
                                    "field": field,
                                    "issue": "missing_required",
                                    "raw_value": "",
                                }
                            )
                    if name == "products" and row["list_price"]:
                        try:
                            if Decimal(row["list_price"]) < 0:
                                raise InvalidOperation
                        except InvalidOperation:
                            issues.append(
                                {
                                    "source": name,
                                    "record_id": row[id_field],
                                    "field": "list_price",
                                    "issue": "invalid_number",
                                    "raw_value": row["list_price"],
                                }
                            )
        for sale in ctx.store.query(
            "SELECT week, store_id, product_id, units, price FROM clean.sales_weekly "
            "WHERE try_cast(week AS DATE) IS NULL "
            "OR strftime(try_cast(week AS DATE), '%w') <> '1' "
            "OR try_cast(units AS BIGINT) IS NULL OR try_cast(units AS BIGINT) < 0 "
            "OR try_cast(price AS DOUBLE) IS NULL OR try_cast(price AS DOUBLE) < 0"
        ):
            record_id = f"{sale['week']}|{sale['store_id']}|{sale['product_id']}"
            for field, invalid in (
                ("week", sale["week"] is None),
                ("units", sale["units"] is None),
                ("price", sale["price"] is None),
            ):
                if invalid:
                    issues.append(
                        {
                            "source": "sales_weekly",
                            "record_id": record_id,
                            "field": field,
                            "issue": "invalid_value",
                            "raw_value": "",
                        }
                    )
            if all(sale[field] is not None for field in ("week", "units", "price")):
                issues.append(
                    {
                        "source": "sales_weekly",
                        "record_id": record_id,
                        "field": "week|units|price",
                        "issue": "invalid_date_week_or_number",
                        "raw_value": f"{sale['week']}|{sale['units']}|{sale['price']}",
                    }
                )
        if "clean.stores" in ctx.store.tables():
            store_retailer = {
                row["store_id"]: row["retailer_id"]
                for row in ctx.store.query(
                    "SELECT store_id, retailer_id FROM clean.stores"
                )
            }
            for row in prepared["deductions"]:
                for store_id in row["stores_cited"].split("|"):
                    if store_id and store_id not in store_retailer:
                        issues.append(
                            {
                                "source": "deductions",
                                "record_id": row["deduction_id"],
                                "field": "stores_cited",
                                "issue": "unknown_store",
                                "raw_value": store_id,
                            }
                        )
                    elif store_id and store_retailer[store_id] != row["retailer_id"]:
                        issues.append(
                            {
                                "source": "deductions",
                                "record_id": row["deduction_id"],
                                "field": "stores_cited",
                                "issue": "store_retailer_mismatch",
                                "raw_value": store_id,
                            }
                        )
            for row in prepared["visits"]:
                if row["store_id"] not in store_retailer:
                    issues.append(
                        {
                            "source": "visits",
                            "record_id": row["visit_id"],
                            "field": "store_id",
                            "issue": "unknown_store",
                            "raw_value": row["store_id"],
                        }
                    )
                if row["display_present"] == "true" and notes_cancel_display(
                    row["rep_notes"]
                ):
                    issues.append(
                        {
                            "source": "visits",
                            "record_id": row["visit_id"],
                            "field": "rep_notes",
                            "issue": "notes_contradict_display",
                            "raw_value": row["rep_notes"],
                        }
                    )
                if row["promo_price_seen"] == "true" and notes_cancel_price(
                    row["rep_notes"]
                ):
                    issues.append(
                        {
                            "source": "visits",
                            "record_id": row["visit_id"],
                            "field": "rep_notes",
                            "issue": "notes_contradict_price",
                            "raw_value": row["rep_notes"],
                        }
                    )
            if "clean.retailers" in ctx.store.tables():
                retailer_ids = {
                    row["retailer_id"]
                    for row in ctx.store.query(
                        "SELECT retailer_id FROM clean.retailers"
                    )
                }
                for store_id, retailer_id in store_retailer.items():
                    if retailer_id not in retailer_ids:
                        issues.append(
                            {
                                "source": "stores",
                                "record_id": store_id,
                                "field": "retailer_id",
                                "issue": "unknown_retailer",
                                "raw_value": retailer_id,
                            }
                        )
            clusters: dict[str, str] = {}
            for row in ctx.store.query(
                "SELECT store_id, retailer_id, cluster FROM clean.stores"
            ):
                if (
                    row["cluster"] in clusters
                    and clusters[row["cluster"]] != row["retailer_id"]
                ):
                    issues.append(
                        {
                            "source": "stores",
                            "record_id": row["store_id"],
                            "field": "cluster",
                            "issue": "cluster_crosses_retailers",
                            "raw_value": row["cluster"],
                        }
                    )
                clusters[row["cluster"]] = row["retailer_id"]
            for sale in ctx.store.query(
                "SELECT s.week, s.store_id, s.product_id FROM clean.sales_weekly s "
                "LEFT JOIN clean.stores t ON s.store_id = t.store_id "
                "WHERE t.store_id IS NULL"
            ):
                issues.append(
                    {
                        "source": "sales_weekly",
                        "record_id": f"{sale['week']}|{sale['store_id']}|{sale['product_id']}",
                        "field": "store_id",
                        "issue": "unknown_store",
                        "raw_value": sale["store_id"],
                    }
                )
        if "clean.products" in ctx.store.tables():
            for sale in ctx.store.query(
                "SELECT s.week, s.store_id, s.product_id FROM clean.sales_weekly s "
                "LEFT JOIN clean.products p ON s.product_id = p.product_id "
                "WHERE p.product_id IS NULL"
            ):
                issues.append(
                    {
                        "source": "sales_weekly",
                        "record_id": f"{sale['week']}|{sale['store_id']}|{sale['product_id']}",
                        "field": "product_id",
                        "issue": "unknown_product",
                        "raw_value": sale["product_id"],
                    }
                )
        if issues:
            ctx.store.write("clean.quality_issues", issues)
        ctx.note(
            f"loaded {counts['deductions']} deductions, "
            f"{counts['visits']} visits, {counts['sales_weekly']} sales rows; "
            f"{len(issues)} quality issues"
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
