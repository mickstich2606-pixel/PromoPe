"""Label 100 deductions from the files, then compare with the answer key.

The label step does not open `_key/`. It reads the deduction text, the agreement
documents and the visit notes, and applies the statement's matching rule and the
note phrases. The key is opened only to fill the generator columns and to choose
which 100 rows the file keeps.
"""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path

from shelfguard.agreements import load_agreements
from shelfguard.csvdata import load_deductions, load_visits
from shelfguard.ruleset import DISPLAY_ABSENT, PRICE_ABSENT

ROOT = Path(__file__).resolve().parents[1]
ID_RE = re.compile(r"\bA\s*(\d{3})\b", re.IGNORECASE)
CODE_RE = re.compile(r"\b([A-Za-z]{3})[\s-]?(\d{4})\b")
_NOT_A_CODE = {
    "JAN",
    "FEB",
    "MAR",
    "APR",
    "MAY",
    "JUN",
    "JUL",
    "AUG",
    "SEP",
    "OCT",
    "NOV",
    "DEC",
    "INV",
}
CAUSE = (
    "labelled from the deduction text, the agreement files and the visit notes; "
    "the answer key was opened only afterwards"
)


def _named(text: str) -> tuple[set[str], set[str]]:
    ids = {f"A{int(match):03d}" for match in ID_RE.findall(text)}
    codes = {
        f"{letters}{digits}".upper()
        for letters, digits in CODE_RE.findall(text)
        if letters.upper() not in _NOT_A_CODE
    }
    return ids, codes


def _match(deduction, agreements: list) -> list[str]:
    """The statement's matching rule, read off the text and the documents."""

    retailer = [
        agreement
        for agreement in agreements
        if agreement.retailer_id == deduction.retailer_id
    ]
    ids, codes = _named(deduction.reference_text)
    if ids or codes:
        return sorted(
            agreement.agreement_id
            for agreement in retailer
            if agreement.agreement_id in ids or agreement.promo_code.upper() in codes
        )
    fitting = [
        agreement
        for agreement in retailer
        if set(deduction.stores_cited) <= agreement.stores
        and agreement.start <= deduction.period_start
        and deduction.period_end <= agreement.end
    ]
    if len(fitting) == 1:
        return [fitting[0].agreement_id]
    if len(fitting) > 1:
        fitting.sort(
            key=lambda agreement: (len(agreement.stores), agreement.agreement_id)
        )
        return [fitting[0].agreement_id]
    return []


def _contradictions(
    deduction, agreements: list, matched: list[str], visits: list
) -> list[str]:
    by_id = {agreement.agreement_id: agreement for agreement in agreements}
    found: list[str] = []
    for agreement_id in matched:
        agreement = by_id.get(agreement_id)
        if agreement is None:
            continue
        phrases = {
            "display": DISPLAY_ABSENT,
            "price_cut": PRICE_ABSENT,
        }.get(agreement.mechanic)
        if not phrases:
            continue
        tick = (
            "display_present" if agreement.mechanic == "display" else "promo_price_seen"
        )
        for visit in visits:
            if visit.store_id not in agreement.stores:
                continue
            if visit.day < deduction.period_start or visit.day > deduction.period_end:
                continue
            checked = getattr(visit, tick)
            note = (visit.rep_notes or "").lower()
            if checked is True and any(phrase in note for phrase in phrases):
                found.append(visit.visit_id)
    return sorted(set(found))


def _covers(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    """100 rows: every finding, every tag, 30 with no name, 15 note contradictions."""

    def has(row: dict[str, str], tag: str) -> bool:
        return tag in row["tags"].split("|") if row["tags"] else False

    chosen: list[dict[str, str]] = []
    seen: set[str] = set()

    def take(row: dict[str, str]) -> None:
        if row["deduction_id"] not in seen and len(chosen) < 100:
            chosen.append(row)
            seen.add(row["deduction_id"])

    for finding in (
        "valid",
        "invalid",
        "partial",
        "no_agreement",
        "insufficient_evidence",
    ):
        for row in rows:
            if row["finding"] == finding:
                take(row)
                break
    for tag in (
        "duplicate",
        "two_promotions",
        "missing_visits",
        "notes_contradict",
        "amended",
    ):
        for row in rows:
            if has(row, tag):
                take(row)
                break
    quiet = 0
    for row in rows:
        if quiet >= 30:
            break
        ids, codes = _named(row["reference_text"])
        if not ids and not codes:
            before = len(chosen)
            take(row)
            quiet += len(chosen) - before
    notes = 0
    for row in rows:
        if notes >= 15:
            break
        if row["generator_notes_contradict"] == "true":
            before = len(chosen)
            take(row)
            notes += len(chosen) - before
    for row in rows:
        take(row)
        if len(chosen) == 100:
            break
    return chosen


def write_labels(data_dir: Path, out: Path) -> dict[str, int]:
    stores = list(csv.DictReader((data_dir / "stores.csv").open(encoding="utf-8")))
    agreements = load_agreements(data_dir / "agreements", stores)
    deductions = load_deductions(data_dir / "deductions.csv")
    visits = load_visits(data_dir / "visits.csv")
    human: dict[str, tuple[list[str], list[str]]] = {}
    for deduction in deductions:
        matched = _match(deduction, agreements)
        human[deduction.deduction_id] = (
            matched,
            _contradictions(deduction, agreements, matched, visits),
        )

    key = json.loads(
        (data_dir / "_key" / "answer_key.json").read_text(encoding="utf-8")
    )
    prepared: list[dict[str, str]] = []
    disagree = 0
    for record in key["records"]["deductions"]:
        deduction_id = record["deduction_id"]
        matched, visits_found = human[deduction_id]
        generator_ids = sorted(record["agreement_ids"])
        notes = "notes_contradict" in record["tags"]
        ids_agree = matched == generator_ids
        notes_agree = bool(visits_found) == notes
        if not ids_agree or not notes_agree:
            disagree += 1
        text = next(
            item.reference_text
            for item in deductions
            if item.deduction_id == deduction_id
        )
        prepared.append(
            {
                "deduction_id": deduction_id,
                "human_agreement_ids": "|".join(matched),
                "generator_agreement_ids": "|".join(generator_ids),
                "ids_agree": "true" if ids_agree else "false",
                "human_contradict_visit_ids": "|".join(visits_found),
                "generator_notes_contradict": "true" if notes else "false",
                "notes_agree": "true" if notes_agree else "false",
                "cause": CAUSE,
                "finding": record["finding"],
                "tags": "|".join(record["tags"]),
                "reference_text": text,
            }
        )
    chosen = _covers(prepared)
    out.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "deduction_id",
        "human_agreement_ids",
        "generator_agreement_ids",
        "ids_agree",
        "human_contradict_visit_ids",
        "generator_notes_contradict",
        "notes_agree",
        "cause",
    ]
    with out.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in chosen:
            writer.writerow({field: row[field] for field in fields})
    return {
        "rows": len(chosen),
        "disagree": sum(
            1
            for row in chosen
            if row["ids_agree"] == "false" or row["notes_agree"] == "false"
        ),
        "labelled": len(prepared),
        "disagree_all": disagree,
    }


def main() -> None:
    summary = write_labels(ROOT / "data" / "out", ROOT / "research" / "hand_labels.csv")
    print(summary)


if __name__ == "__main__":
    main()
