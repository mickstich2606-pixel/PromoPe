"""CSV readers and writers for the binding ShelfGuard tables."""

from __future__ import annotations

import csv
from datetime import date, datetime
from pathlib import Path
from typing import Any

from shelfguard.models import Deduction, Visit


def parse_bool(value: str | None) -> bool | None:
    if value is None or str(value).strip() == "":
        return None
    text = str(value).strip().lower()
    if text == "true":
        return True
    if text == "false":
        return False
    raise ValueError(f"Not a boolean: {value!r}")


def parse_float(value: str | None) -> float | None:
    if value is None or str(value).strip() == "":
        return None
    return float(value)


def pipe(value: str | None) -> tuple[str, ...]:
    if not value or not str(value).strip():
        return ()
    return tuple(part.strip() for part in str(value).split("|") if part.strip())


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def write_rows(path: Path, rows: list[dict], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})


def _as_date(value: object) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def _as_bool(value: object) -> bool | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return value
    return parse_bool(str(value))


def _as_float(value: object) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, int | float) and not isinstance(value, bool):
        return float(value)
    return parse_float(str(value))


def deductions_from_rows(raws: list[dict[str, Any]]) -> list[Deduction]:
    rows = []
    for raw in raws:
        rows.append(
            Deduction(
                deduction_id=str(raw["deduction_id"]),
                retailer_id=str(raw["retailer_id"]),
                invoice_id=str(raw["invoice_id"]),
                day=_as_date(raw["date"]),
                period_start=_as_date(raw["period_start"]),
                period_end=_as_date(raw["period_end"]),
                amount=int(round(float(raw["amount"]))),
                stores_cited=pipe(
                    None
                    if raw.get("stores_cited") is None
                    else str(raw["stores_cited"])
                ),
                reference_text=""
                if raw.get("reference_text") is None
                else str(raw["reference_text"]),
            )
        )
    return rows


def load_deductions(path: Path) -> list[Deduction]:
    return deductions_from_rows(read_rows(path))


def visits_from_rows(raws: list[dict[str, Any]]) -> list[Visit]:
    rows = []
    for raw in raws:
        notes = raw.get("rep_notes")
        rows.append(
            Visit(
                visit_id=str(raw["visit_id"]),
                store_id=str(raw["store_id"]),
                day=_as_date(raw["date"]),
                display_present=_as_bool(raw.get("display_present")),
                shelf_share_pct=_as_float(raw.get("shelf_share_pct")),
                promo_price_seen=_as_bool(raw.get("promo_price_seen")),
                out_of_stock=_as_bool(raw.get("out_of_stock")) is True,
                rep_notes="" if notes is None else str(notes),
            )
        )
    return rows


def load_visits(path: Path) -> list[Visit]:
    return visits_from_rows(read_rows(path))
