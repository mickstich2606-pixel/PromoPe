"""Data-quality checks. The gate is off unless rules.yaml says otherwise.

A failed check is a REVIEW DATA item. It does not change a finding while the
gate is off, so the scored run still sees every row.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

from shelfguard.agreements import parse_terms
from shelfguard.rules_config import load_rules

REQUIRED_AMENDMENT = ("agreement_id",)


def ensure_samples(data_dir: Path) -> list[str]:
    """Plant a few bad rows the quality check can point at.

    The incomplete agreement has no fee, so the agreement reader skips it and
    the scored findings stay the same. The visit and the sales row name stores
    that are not in stores.csv.
    """

    planted: list[str] = []
    marker = data_dir / "quality_planted.json"
    if marker.exists():
        return json.loads(marker.read_text(encoding="utf-8")).get("files", [])

    agreements = data_dir / "agreements"
    if agreements.is_dir():
        path = agreements / "A999.md"
        if not path.exists():
            path.write_text(
                "\n".join(
                    [
                        "# Agreement A999",
                        "",
                        "This file is incomplete on purpose.",
                        "",
                        "## Terms",
                        "- agreement_id: A999",
                        "- retailer_id: R01",
                        "- promo_code: PC-9999",
                        "- mechanic: display",
                        "- start_date: 2026-01-01",
                        "- end_date: 2025-12-31",
                        "- stores: S001",
                        "",
                    ]
                ),
                encoding="utf-8",
            )
            planted.append(path.name)
        amend = agreements / "A998_amend_1.md"
        if not amend.exists():
            amend.write_text(
                "\n".join(
                    [
                        "# Amendment",
                        "",
                        "## Terms",
                        "- amendment: 1",
                        "- end_date: 2026-03-31",
                        "",
                    ]
                ),
                encoding="utf-8",
            )
            planted.append(amend.name)

    visits = data_dir / "visits.csv"
    if visits.exists() and "S998" not in visits.read_text(encoding="utf-8"):
        with visits.open("a", encoding="utf-8") as handle:
            handle.write(
                "V999998,S998,2026-03-04,true,10,false,true,"
                "Visit recorded for a store that is not on the store list.\n"
            )
        planted.append("visits.csv")

    sales = data_dir / "sales_weekly.csv"
    if sales.exists() and ",S999," not in sales.read_text(encoding="utf-8"):
        with sales.open("a", encoding="utf-8") as handle:
            handle.write("2026-03-02,S999,P001,12,40\n")
        planted.append("sales_weekly.csv")

    marker.write_text(json.dumps({"files": planted}), encoding="utf-8")
    return planted


def scan(data_dir: Path, root: Path | None = None) -> list[dict]:
    """Return one issue per bad file or bad row. Does not drop anything."""

    rules = load_rules(root)
    required = list(rules.get("required_agreement_fields") or [])
    stores = _ids(data_dir / "stores.csv", "store_id")
    issues: list[dict] = []
    folder = data_dir / "agreements"
    if folder.is_dir():
        for path in sorted(folder.glob("*.md")):
            issues.extend(_agreement_issues(path, required, stores))
    issues.extend(_unknown_store_rows(data_dir / "visits.csv", "visit_id", stores, "visits"))
    issues.extend(
        _unknown_store_rows(data_dir / "sales_weekly.csv", "week", stores, "sales_weekly")
    )
    return issues


def review_data(data_dir: Path, root: Path | None = None) -> dict:
    rules = load_rules(root)
    issues = scan(data_dir, root)
    gate = bool(rules.get("data_quality_gate"))
    return {
        "gate": "on" if gate else "off",
        "route": "REVIEW DATA" if gate else "allowed",
        "issues": issues,
        "count": len(issues),
        "note": (
            "The gate is on. These rows would be held as REVIEW DATA and would not be filed."
            if gate
            else "The gate is off, so every row is still allowed. The issues are listed for a person to see."
        ),
    }


def _agreement_issues(path: Path, required: list[str], stores: set[str]) -> list[dict]:
    text = path.read_text(encoding="utf-8")
    data, _quotes = parse_terms(text)
    stem = path.stem
    issues: list[dict] = []
    is_amendment = "_amend_" in stem
    if is_amendment:
        missing = [key for key in REQUIRED_AMENDMENT if not data.get(key)]
        if missing:
            issues.append(
                {
                    "file": path.name,
                    "kind": "amendment_missing_fields",
                    "detail": "Amendment does not name agreement_id. Required: " + ", ".join(missing),
                    "route": "REVIEW DATA",
                }
            )
        named = (data.get("agreement_id") or "").upper()
        if named and not (path.parent / f"{named}.md").exists():
            issues.append(
                {
                    "file": path.name,
                    "kind": "amendment_without_base",
                    "detail": f"Amendment names {named}, and that agreement file is not in the folder.",
                    "route": "REVIEW DATA",
                }
            )
    else:
        missing = [key for key in required if not data.get(key)]
        if missing:
            issues.append(
                {
                    "file": path.name,
                    "kind": "agreement_missing_fields",
                    "detail": "Missing " + ", ".join(missing),
                    "route": "REVIEW DATA",
                }
            )
        start = data.get("start_date") or ""
        end = data.get("end_date") or ""
        if start and end and end < start:
            issues.append(
                {
                    "file": path.name,
                    "kind": "dates_reversed",
                    "detail": f"end_date {end} is before start_date {start}",
                    "route": "REVIEW DATA",
                }
            )
    for store_id in (data.get("stores") or "").split("|"):
        store_id = store_id.strip()
        if store_id and stores and store_id not in stores:
            issues.append(
                {
                    "file": path.name,
                    "kind": "unknown_store",
                    "detail": f"{store_id} is not in stores.csv",
                    "route": "REVIEW DATA",
                }
            )
    return issues


def _ids(path: Path, column: str) -> set[str]:
    if not path.exists():
        return set()
    with path.open(newline="", encoding="utf-8") as handle:
        return {row[column].strip() for row in csv.DictReader(handle) if row.get(column)}


def _unknown_store_rows(path: Path, id_column: str, stores: set[str], source: str) -> list[dict]:
    if not path.exists() or not stores:
        return []
    issues = []
    with path.open(newline="", encoding="utf-8") as handle:
        for index, row in enumerate(csv.DictReader(handle), start=2):
            store_id = (row.get("store_id") or "").strip()
            if store_id and store_id not in stores:
                issues.append(
                    {
                        "file": path.name,
                        "line": index,
                        "id": row.get(id_column, ""),
                        "kind": "unknown_store",
                        "detail": f"{source} names {store_id}, which is not in stores.csv",
                        "route": "REVIEW DATA",
                    }
                )
    return issues
