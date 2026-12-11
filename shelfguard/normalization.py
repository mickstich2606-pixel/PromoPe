"""Canonicalize normal input tables while retaining every row and bad literal."""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

FIELDS = {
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
    "visits": (
        "visit_id",
        "store_id",
        "date",
        "display_present",
        "shelf_share_pct",
        "promo_price_seen",
        "out_of_stock",
        "rep_notes",
    ),
}
DATE_FIELDS = {
    "deductions": ("date", "period_start", "period_end"),
    "visits": ("date",),
}
NUMERIC_FIELDS = {"deductions": ("amount",), "visits": ("shelf_share_pct",)}
BOOLEAN_FIELDS = {"visits": ("display_present", "promo_price_seen", "out_of_stock")}
KEYS = {"deductions": "deduction_id", "visits": "visit_id"}


def parse_date(value: object) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    slash = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", text)
    if slash and int(slash.group(1)) <= 12 and int(slash.group(2)) <= 12:
        # The source does not declare a day-first or month-first convention.
        return None
    for fmt in (
        "%Y-%m-%d",
        "%m/%d/%Y",
        "%d/%m/%Y",
        "%d %b %Y",
        "%d %B %Y",
        "%b %d, %Y",
        "%B %d, %Y",
    ):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def normalize_rows(
    table: str, rows: list[dict[str, Any]]
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """Return canonical rows and issues. An invalid field stays as supplied."""
    normalized: list[dict[str, str]] = []
    issues: list[dict[str, str]] = []
    key = KEYS[table]
    seen: set[str] = set()
    for source in rows:
        row = {
            field: str(
                source.get(field) if source.get(field) is not None else ""
            ).strip()
            for field in FIELDS[table]
        }
        record_id = row[key]

        def issue(
            field: str,
            code: str,
            record_id: str = record_id,
            row: dict[str, str] = row,
        ) -> None:
            issues.append(
                {
                    "source": table,
                    "record_id": record_id,
                    "field": field,
                    "issue": code,
                    "raw_value": row[field],
                }
            )

        if not record_id:
            issue(key, "missing_id")
        elif record_id in seen:
            issue(key, "duplicate_id")
        seen.add(record_id)
        for field in FIELDS[table]:
            if not row[field] and field not in (
                "rep_notes",
                "shelf_share_pct",
                *BOOLEAN_FIELDS.get(table, ()),
            ):
                issue(field, "missing_required")
        for field in DATE_FIELDS[table]:
            if row[field]:
                parsed = parse_date(row[field])
                if parsed is None:
                    issue(field, "invalid_date")
                else:
                    row[field] = parsed.isoformat()
        for field in NUMERIC_FIELDS[table]:
            if row[field]:
                try:
                    number = Decimal(row[field].replace(",", ""))
                    if not number.is_finite():
                        raise InvalidOperation
                    if number < 0 or (field == "shelf_share_pct" and number > 100):
                        issue(field, "out_of_range")
                    if field == "amount" and number != int(number):
                        issue(field, "not_integer")
                    row[field] = (
                        str(number.normalize())
                        if number != int(number)
                        else str(int(number))
                    )
                except (InvalidOperation, ValueError):
                    issue(field, "invalid_number")
        for field in BOOLEAN_FIELDS.get(table, ()):
            if row[field]:
                row[field] = row[field].lower()
                if row[field] not in ("true", "false"):
                    issue(field, "invalid_boolean")
        if table == "deductions":
            row["stores_cited"] = "|".join(
                part.strip().upper()
                for part in row["stores_cited"].split("|")
                if part.strip()
            )
            start, end = parse_date(row["period_start"]), parse_date(row["period_end"])
            if start and end:
                next_month = date(
                    start.year + (start.month == 12), start.month % 12 + 1, 1
                )
                if start.day != 1 or end.toordinal() + 1 != next_month.toordinal():
                    issue("period_start", "not_one_calendar_month")
        normalized.append(row)
    return normalized, issues
