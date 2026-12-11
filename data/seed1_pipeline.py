"""Prepare the supplied seed1 test set and audit every row without dropping records.

Run: python data/seed1_pipeline.py INPUT_ZIP OUTPUT_DIR
Only ZIP members below seed1/ are read. The seed1_raw/ tree is never accessed.
The two public stages are standardize_data() and check_data_quality().
"""

from __future__ import annotations

import argparse
import calendar
import csv
import json
import re
import shutil
import zipfile
from collections import Counter
from datetime import date, datetime
from pathlib import Path

TABLES = {
    "retailers.csv": ("retailer_id", "name"),
    "stores.csv": ("store_id", "retailer_id", "region", "cluster"),
    "products.csv": ("product_id", "brand", "category", "list_price"),
    "deductions.csv": (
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
    "visits.csv": (
        "visit_id",
        "store_id",
        "date",
        "display_present",
        "shelf_share_pct",
        "promo_price_seen",
        "out_of_stock",
        "rep_notes",
    ),
    "sales_weekly.csv": ("week", "store_id", "product_id", "units", "price"),
}
KEYS = {
    "retailers.csv": "retailer_id",
    "stores.csv": "store_id",
    "products.csv": "product_id",
    "deductions.csv": "deduction_id",
    "visits.csv": "visit_id",
}
DATE_FIELDS = {
    "deductions.csv": ("date", "period_start", "period_end"),
    "visits.csv": ("date",),
    "sales_weekly.csv": ("week",),
}
NUMERIC = {
    "products.csv": ("list_price",),
    "deductions.csv": ("amount",),
    "visits.csv": ("shelf_share_pct",),
    "sales_weekly.csv": ("units", "price"),
}
BOOLEAN = ("display_present", "promo_price_seen", "out_of_stock")
ISSUE_FIELDS = ("source", "record_id", "field", "issue", "value")


def parse_date(value: str) -> date | None:
    value = value.strip()
    for fmt in (
        "%Y-%m-%d",
        "%m/%d/%Y",
        "%d %b %Y",
        "%d %B %Y",
        "%b %d, %Y",
        "%B %d, %Y",
    ):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            pass
    return None


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def write_csv(path: Path, rows: list[dict[str, str]], fields: tuple[str, ...]) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def standardize_data(
    root: Path, names: tuple[str, ...] | None = None
) -> dict[str, int]:
    """Normalize parseable dates, booleans, whitespace and numbers; retain bad values."""
    counts = {}
    for name in names or tuple(TABLES):
        fields = TABLES[name]
        path = root / name
        rows = read_csv(path)
        for row in rows:
            for field in fields:
                row[field] = (row.get(field) or "").strip()
            for field in DATE_FIELDS.get(name, ()):
                parsed = parse_date(row[field])
                if parsed:
                    row[field] = parsed.isoformat()
            for field in BOOLEAN if name == "visits.csv" else ():
                if row[field].lower() in ("true", "false"):
                    row[field] = row[field].lower()
            for field in NUMERIC.get(name, ()):
                if row[field]:
                    try:
                        number = float(row[field].replace(",", ""))
                        row[field] = (
                            str(int(number)) if number.is_integer() else str(number)
                        )
                    except ValueError:
                        pass
        write_csv(path, rows, fields)
        counts[name] = len(rows)
    return counts


def fee_from_documents(folder: Path, agreement_id: str) -> int | None:
    """Use the last fee stated by the base agreement or numbered amendment."""
    files = [folder / f"{agreement_id}.md"] + sorted(
        folder.glob(f"{agreement_id}_amend_*.md"),
        key=lambda p: int(p.stem.rsplit("_", 1)[-1]),
    )
    fee = None
    for path in files:
        for line in path.read_text(encoding="utf-8").splitlines():
            if not re.search(r"\b(fee|consideration)\b", line, re.I):
                continue
            amounts = re.findall(r"(?:INR|Rs\.?|₹)\s*([\d,.]+)\s*(lakh)?", line, re.I)
            if amounts:
                value, unit = amounts[-1]
                fee = round(float(value.replace(",", "")) * (100_000 if unit else 1))
    return fee


def plant_thirty_percent(root: Path) -> dict[str, int]:
    deductions = read_csv(root / "deductions.csv")
    key_path = root / "_key" / "answer_key.json"
    key = json.loads(key_path.read_text(encoding="utf-8"))
    keyed = {row["deduction_id"]: row for row in key["records"]["deductions"]}
    target = round(len(deductions) * 0.30)
    current = sum(row["finding"] in ("invalid", "partial") for row in keyed.values())
    needed = target - current
    if needed < 0:
        raise ValueError("Source has more than 30% invalid or partial rows")
    chosen = []
    for row in deductions:
        label = keyed[row["deduction_id"]]
        if (
            label["finding"] != "valid"
            or len(label["agreement_ids"]) != 1
            or label["tags"]
        ):
            continue
        fee = fee_from_documents(root / "agreements", label["agreement_ids"][0])
        if fee is None or fee <= 0 or not parse_date(row["date"]):
            continue
        chosen.append((row, label, fee))
        if len(chosen) == needed:
            break
    if len(chosen) != needed:
        raise ValueError(
            f"Need {needed} clean valid rows for over-fee cases; found {len(chosen)}"
        )
    for index, (row, label, fee) in enumerate(chosen):
        excess = 5_000 * (1 + index % 12)
        row["amount"] = str(fee + excess)
        label.update(finding="partial", reason="over_fee", disputable_amount=excess)
        label["tags"].append("over_fee_30pct")
    write_csv(root / "deductions.csv", deductions, TABLES["deductions.csv"])
    key_path.write_text(
        json.dumps(key, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return {"target": target, "previous": current, "added_over_fee": needed}


def add_quality_cases(root: Path) -> None:
    """Add audit cases without changing the planted finding of any deduction."""
    rows = read_csv(root / "deductions.csv")
    key = json.loads((root / "_key" / "answer_key.json").read_text(encoding="utf-8"))
    by_id = {row["deduction_id"]: row for row in key["records"]["deductions"]}
    unmatched = [
        row for row in rows if by_id[row["deduction_id"]]["finding"] == "no_agreement"
    ]
    # Filing date is immaterial to a no-agreement finding but exercises date validation.
    unmatched[0]["date"] = "Feb 30, 2026"
    unmatched[1]["date"] = "05/14/2026"
    write_csv(root / "deductions.csv", rows, TABLES["deductions.csv"])
    # These intentionally incomplete, unreferenced documents exercise agreement QA.
    (root / "agreements" / "A176.md").write_text(
        "# Agreement A176\n\nRetailer: R001\nStores: S9999\nStart date: 2026-04-01\nEnd date: 2026-06-30\nMechanic: display\nMonthly fee: INR 85000\n",
        encoding="utf-8",
    )
    (root / "agreements" / "A177.md").write_text(
        "# Agreement A177\n\nRetailer: R002\nStores: S0061\nStart date: 2026-06-01\nEnd date: 2026-04-30\nMechanic: price_cut\nMonthly fee: INR 95000\nCompliance threshold: 70%\nPromo code: NV-R002-26-9001\nProducts: P0001\n",
        encoding="utf-8",
    )
    (root / "agreements" / "A177_amend_1.md").write_text(
        "# Amendment 1 to A177\n\nRevised end date: \nMonthly fee: INR 97000\n",
        encoding="utf-8",
    )


def check_data_quality(root: Path) -> list[dict[str, str]]:
    """Audit all binding columns, references, dates, and document terms."""
    issues: list[dict[str, str]] = []
    data = {name: read_csv(root / name) for name in TABLES}

    def issue(
        source: str, record_id: str, field: str, code: str, value: str = ""
    ) -> None:
        issues.append(
            dict(
                source=source,
                record_id=record_id,
                field=field,
                issue=code,
                value=str(value),
            )
        )

    ids = {
        name: {row[field] for row in rows}
        for name, rows in data.items()
        if (field := KEYS.get(name))
    }
    store_retailer = {r["store_id"]: r["retailer_id"] for r in data["stores.csv"]}
    clusters: dict[str, str] = {}
    for row in data["stores.csv"]:
        cluster, retailer = row["cluster"], row["retailer_id"]
        if cluster in clusters and clusters[cluster] != retailer:
            issue(
                "stores.csv",
                row["store_id"],
                "cluster",
                "cluster_crosses_retailers",
                cluster,
            )
        clusters[cluster] = retailer
    agreement_ids = {p.stem for p in (root / "agreements").glob("A[0-9][0-9][0-9].md")}
    promo_codes = set()
    for path in (root / "agreements").glob("A[0-9][0-9][0-9].md"):
        promo_codes.update(
            re.findall(r"NV-R\d{3}-\d{2}-\d{4}", path.read_text(encoding="utf-8"), re.I)
        )
    for name, rows in data.items():
        key_field = KEYS.get(name, "")
        seen = set()
        for index, row in enumerate(rows, 2):
            rid = row.get(key_field) or str(index)
            if key_field:
                if rid in seen:
                    issue(name, rid, key_field, "duplicate_id", rid)
                seen.add(rid)
            for field in TABLES[name]:
                value = row.get(field, "")
                if not value and field not in (
                    "rep_notes",
                    "shelf_share_pct",
                    *BOOLEAN,
                ):
                    issue(name, rid, field, "missing_required")
            for field in DATE_FIELDS.get(name, ()):
                if row[field] and not parse_date(row[field]):
                    issue(name, rid, field, "invalid_date", row[field])
            for field in NUMERIC.get(name, ()):
                if row[field]:
                    try:
                        number = float(row[field])
                        if number < 0 or (field == "shelf_share_pct" and number > 100):
                            issue(name, rid, field, "out_of_range", row[field])
                        if (
                            field in ("list_price", "amount", "units")
                            and not number.is_integer()
                        ):
                            issue(name, rid, field, "not_integer", row[field])
                    except ValueError:
                        issue(name, rid, field, "invalid_number", row[field])
            if name == "visits.csv":
                for field in BOOLEAN:
                    if row[field] and row[field] not in ("true", "false"):
                        issue(name, rid, field, "invalid_boolean", row[field])
            if "retailer_id" in row and row["retailer_id"] not in ids["retailers.csv"]:
                issue(name, rid, "retailer_id", "unknown_retailer", row["retailer_id"])
            if (
                "store_id" in row
                and row["store_id"] not in ids["stores.csv"]
                and name != "stores.csv"
            ):
                issue(name, rid, "store_id", "unknown_store", row["store_id"])
            if (
                "product_id" in row
                and row["product_id"] not in ids["products.csv"]
                and name != "products.csv"
            ):
                issue(name, rid, "product_id", "unknown_product", row["product_id"])
            if name == "deductions.csv":
                start, end = (
                    parse_date(row["period_start"]),
                    parse_date(row["period_end"]),
                )
                if (
                    start
                    and end
                    and (
                        start.day != 1
                        or (end.year, end.month) != (start.year, start.month)
                        or end.day != calendar.monthrange(end.year, end.month)[1]
                    )
                ):
                    issue(
                        name,
                        rid,
                        "period_start|period_end",
                        "not_one_calendar_month",
                        f"{row['period_start']}|{row['period_end']}",
                    )
                for sid in filter(None, row["stores_cited"].split("|")):
                    if sid not in store_retailer:
                        issue(name, rid, "stores_cited", "unknown_store", sid)
                    elif store_retailer[sid] != row["retailer_id"]:
                        issue(name, rid, "stores_cited", "store_retailer_mismatch", sid)
                named_ids = {
                    "A" + digits
                    for digits in re.findall(
                        r"\bA\s*-?\s*(\d{3})\b", row["reference_text"], re.I
                    )
                }
                named_codes = {
                    code.upper()
                    for code in re.findall(
                        r"NV-R\d{3}-\d{2}-\d{4}", row["reference_text"], re.I
                    )
                }
                if named_ids - agreement_ids or named_codes - promo_codes:
                    issue(
                        name,
                        rid,
                        "reference_text",
                        "unknown_agreement_reference",
                        row["reference_text"][:100],
                    )
            if name == "visits.csv":
                notes = row["rep_notes"].lower()
                if row["display_present"] == "true" and re.search(
                    r"no (?:end.?cap|display)|display (?:not|missing)|not set up", notes
                ):
                    issue(
                        name,
                        rid,
                        "rep_notes",
                        "contradicts_display_checkbox",
                        row["rep_notes"],
                    )
                if row["promo_price_seen"] == "true" and re.search(
                    r"regular price|full price|no promo price|not on promo|no price cut|not discounted",
                    notes,
                ):
                    issue(
                        name,
                        rid,
                        "rep_notes",
                        "contradicts_price_checkbox",
                        row["rep_notes"],
                    )
            if (
                name == "sales_weekly.csv"
                and (day := parse_date(row["week"]))
                and day.weekday() != 0
            ):
                issue(name, rid, "week", "not_monday", row["week"])

    for path in sorted((root / "agreements").glob("*.md")):
        text = path.read_text(encoding="utf-8")
        rid = path.stem
        is_amend = "_amend_" in rid
        if is_amend:
            if not re.search(r"\b(?:19|20)\d{2}\b", text):
                issue("agreements", rid, "date", "missing_amendment_date")
            for match in re.finditer(
                r"(?:revised\s+)?(?:start|end)\s+date\s*:\s*([^\n]*)", text, re.I
            ):
                if not parse_date(match.group(1)):
                    issue(
                        "agreements",
                        rid,
                        "date",
                        "invalid_amended_date",
                        match.group(1).strip(),
                    )
            continue
        for field, pattern in {
            "retailer": r"R\d{3}",
            "stores": r"S\d{4}|\bcluster\s+R\d{3}-",
            "products": r"P\d{4}",
            "mechanic": r"display|shelf|facings|planogram|price[_ ]cut|price reduction|promo(?:tional)? price|price tag|discount",
            "fee": r"(?:fee|consideration).{0,50}(?:INR|Rs\.?|₹)",
            "threshold": r"compliance|percent|per cent|%",
            "promo_code": r"NV-R\d{3}-\d{2}-\d{4}",
            "dates": r"\b(?:20\d{2}|\d{1,2}(?:st|nd|rd|th)?\s+[A-Z][a-z]{2})\b",
        }.items():
            if not re.search(pattern, text, re.I):
                issue("agreements", rid, field, "missing_mandatory_term")
        for sid in set(re.findall(r"\bS\d{4}\b", text)):
            if sid not in ids["stores.csv"]:
                issue("agreements", rid, "stores", "unknown_store", sid)
        start = re.search(r"start date:\s*(\S+)", text, re.I)
        end = re.search(r"end date:\s*(\S+)", text, re.I)
        if (
            start
            and end
            and parse_date(start.group(1))
            and parse_date(end.group(1))
            and parse_date(start.group(1)) > parse_date(end.group(1))
        ):
            issue(
                "agreements",
                rid,
                "start_date|end_date",
                "date_order_mismatch",
                f"{start.group(1)}|{end.group(1)}",
            )
    write_csv(root / "quality_issues.csv", issues, ISSUE_FIELDS)
    return issues


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("input_zip", type=Path)
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args()
    root = args.output_dir / "seed1"
    root.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(args.input_zip) as source:
        for member in source.infolist():
            if not member.filename.startswith("seed1/") or member.is_dir():
                continue
            relative = Path(member.filename).relative_to("seed1")
            if ".." in relative.parts:
                raise ValueError("Unsafe ZIP path")
            target = root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            if (
                not target.exists()
                or target.stat().st_size != member.file_size
                or target.read_bytes() != source.read(member)
            ):
                with source.open(member) as incoming, target.open("wb") as outgoing:
                    shutil.copyfileobj(incoming, outgoing)
    counts = standardize_data(root)
    planted = plant_thirty_percent(root)
    add_quality_cases(root)
    standardize_data(root, ("deductions.csv",))
    issues = check_data_quality(root)
    summary = {
        "source": str(args.input_zip),
        "tables": counts,
        "planting": planted,
        "issues_by_type": dict(Counter(row["issue"] for row in issues)),
        "note": "All source rows retained; invalid literals remain for QA.",
    }
    (root / "quality_summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    output_zip = args.output_dir.with_suffix(".zip")
    with zipfile.ZipFile(
        output_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=6
    ) as package:
        for path in sorted(root.rglob("*")):
            if path.is_file():
                package.write(path, path.relative_to(args.output_dir).as_posix())
        package.write(Path(__file__), "seed1_pipeline.py")
        readme = args.output_dir / "README.md"
        if readme.exists():
            package.write(readme, "README.md")
    with zipfile.ZipFile(output_zip) as package:
        if package.testzip() is not None:
            raise RuntimeError("Output ZIP failed CRC verification")
        if any(name.startswith("seed1_raw/") for name in package.namelist()):
            raise RuntimeError("Output ZIP contains seed1_raw")
    print(json.dumps(summary, indent=2))
    print(f"Package: {output_zip}")


if __name__ == "__main__":
    main()
