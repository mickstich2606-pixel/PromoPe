"""Local ShelfGuard desk. Reads the data folder and research/results.json on every request.

    make ui DATA_DIR=data/out
    open http://127.0.0.1:8765

Every run is configured from the page: a fresh seed or any data folder (for example the
other team's), the matching method, the guard, the filing limit, rules or agent, and
whether the model from .env is used. When the folder has an answer key the run is scored
and every line it got wrong is listed.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import mimetypes
import os
import re
import shutil
import sys
import threading
from collections import defaultdict
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from shelfguard.agreements import (  # noqa: E402
    load_agreements,
    parse_terms,
    view_to_row,
)
from shelfguard.csvdata import load_deductions, load_visits, read_rows  # noqa: E402
from shelfguard.matching import extract_codes  # noqa: E402
from shelfguard.notes import store_complies, strip_injection  # noqa: E402
from shelfguard.scope import (  # noqa: E402
    EVERYTHING,
    Buckets,
    Scope,
    from_payload,
    from_query,
    merge_results,
    month_of,
    slice_folder,
)

PAGE = Path(__file__).with_name("index.html")
LOGO = Path(__file__).with_name("logo-roizor.svg")
USECASE = ROOT / "usecase" / "usecase.yaml"
DEMO_DATA = ROOT / "data" / "demo"
STATEMENT_LIMIT = 200_000

DEFAULTS: dict[str, Any] = {
    "source": "generate",
    "seed": 42,
    "folder": "",
    "connector_id": "",
    "match_method": "normalized",
    "guard_references": True,
    "auto_file_limit_inr": None,
    "method": "agent",
    "agent_case_cap": 12,
    "agent_step_cap": 6,
    "use_model": False,
    "data_quality_gate": False,
    # The master filter for a run: {retailers, from, to}; None runs everything.
    "scope": None,
}

# The finding rules of the statement, in the order it checks them: the first rule that
# applies decides. Each has the statement's own name, the finding and reason it writes
# to the answer key, and what it means for the money.
RULES = [
    {
        "key": "no_agreement",
        "title": "No agreement",
        "finding": "no_agreement",
        "reason": "",
        "outcome": "to the analyst",
    },
    {
        "key": "duplicate",
        "title": "Duplicate",
        "finding": "invalid",
        "reason": "duplicate",
        "outcome": "invalid, full amount",
    },
    {
        "key": "outside_dates",
        "title": "Outside dates",
        "finding": "invalid",
        "reason": "outside_dates",
        "outcome": "invalid, full amount",
    },
    {
        "key": "wrong_stores",
        "title": "Wrong stores",
        "finding": "invalid",
        "reason": "wrong_stores",
        "outcome": "invalid, full amount",
    },
    {
        "key": "insufficient_evidence",
        "title": "Insufficient evidence",
        "finding": "insufficient_evidence",
        "reason": "",
        "outcome": "to the analyst",
    },
    {
        "key": "below_compliance",
        "title": "Below compliance",
        "finding": "invalid",
        "reason": "below_compliance",
        "outcome": "invalid, full amount",
    },
    {
        "key": "over_fee",
        "title": "Over fee",
        "finding": "partial",
        "reason": "over_fee",
        "outcome": "partial, the deduction minus the fee",
    },
]
# The cases the statement says the data must plant, by their answer-key tag.
TAG_TITLES = {
    "duplicate": "Duplicate",
    "two_promotions": "Two promotions",
    "missing_visits": "Missing visits",
    "notes_contradict": "Notes contradict",
    "amended": "Amended",
}
TAG_NOTES = {
    "duplicate": "The same promotion is deducted twice",
    "two_promotions": "One deduction covers two agreements",
    "missing_visits": "Few or no visit reports for some stores",
    "notes_contradict": "The rep's notes contradict the checkbox",
    "amended": "An amendment changes the dates, stores or fee",
}


def _cases() -> list[dict[str, Any]]:
    """The findings of the statement, and nothing else: rules 1 to 7, then valid."""

    cases: list[dict[str, Any]] = [
        {"key": "", "group": "", "title": "All lines", "test": lambda row: True}
    ]
    for number, rule in enumerate(RULES, 1):
        cases.append(
            {
                "key": rule["key"],
                "group": "Finding",
                "title": rule["title"],
                "note": f"Rule {number} · {rule['outcome']}",
                "test": lambda row, f=rule["finding"], r=rule["reason"]: (
                    row["finding"] == f and row["reason"] == r
                ),
            }
        )
    cases.append(
        {
            "key": "valid",
            "group": "Finding",
            "title": "Valid",
            "note": "No rule applies · not disputed",
            "test": lambda row: row["finding"] == "valid",
        }
    )
    return cases


CASES = _cases()


from shelfguard.csvdata import money  # noqa: E402


def inr(amount: int | float) -> str:
    """Indian grouping: 9244338 -> 92,44,338; paise kept: 91883.07 -> 91,883.07."""

    sign = "-" if amount < 0 else ""
    whole = int(abs(amount))
    paise = round((abs(amount) - whole) * 100)
    if paise == 100:
        whole, paise = whole + 1, 0
    cents = f".{paise:02d}" if paise else ""
    digits = str(whole)
    if len(digits) <= 3:
        return sign + digits + cents
    head, tail = digits[:-3], digits[-3:]
    groups: list[str] = []
    while head:
        groups.append(head[-2:])
        head = head[:-2]
    return sign + ",".join(reversed(groups)) + "," + tail + cents


def explain(row: dict) -> str:
    """The line in one or two sentences, with the statement's finding and reason."""

    deals = ", ".join(row["agreement_ids"]) or "no agreement"
    money = inr(row["disputable_amount"])
    taken = inr(row["amount"])
    line = row["deduction_id"]
    reason = row["reason"] or row["finding"]
    if row["finding"] == "valid":
        return f"{line} took ₹{taken} for {deals}. No finding rule applies, so it is valid and nothing is filed."
    if row["finding"] == "no_agreement":
        return f"{line}: no agreement. The note names no agreement of this retailer, or no agreement fits its stores and month. It goes to the analyst."
    if row["finding"] == "insufficient_evidence":
        return f"{line}: insufficient evidence. It matches {deals}, but fewer than half the agreement's stores were visited that month. It goes to the analyst."
    if reason == "duplicate":
        return f"{line}: invalid, duplicate. It repeats an earlier deduction for {deals} and the same month. The full ₹{money} is disputable."
    if reason == "outside_dates":
        return f"{line}: invalid, outside dates. Its month is outside the dates of {deals}, as amended. The full ₹{money} is disputable."
    if reason == "wrong_stores":
        return f"{line}: invalid, wrong stores. It cites a store that is not in {deals}. The full ₹{money} is disputable."
    if reason == "below_compliance":
        return f"{line}: invalid, below compliance. It matches {deals}, but that month's compliance rate is below the agreed threshold. The full ₹{money} is disputable."
    if reason == "over_fee":
        return f"{line}: partial, over fee. It matches {deals} and took ₹{taken}, more than the monthly fee. The deduction minus the fee, ₹{money}, is disputable."
    return f"{line}: {row['finding']} ({reason})."


class Job:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.state = "idle"
        self.log: list[str] = []
        self.error = ""
        self.seed: int | None = None
        # Set when a run was not started because the same run already finished.
        self.already: dict[str, Any] | None = None

    def snapshot(self) -> dict:
        return {
            "state": self.state,
            "log": self.log[-40:],
            "error": self.error,
            "seed": self.seed,
            "already": self.already,
        }


JOB = Job()
STATE: dict[str, Any] = {
    "config": dict(DEFAULTS),
    "score": None,
    "misses": [],
    "run": None,
    "scored_for": None,
}


# ---------- data loading ----------

_FACTS: dict[str, Any] = {"stamp": None, "value": None}


def _stamp(data_dir: Path) -> tuple:
    parts = []
    for name in ("deductions.csv", "visits.csv", "stores.csv", "sales_weekly.csv"):
        path = data_dir / name
        parts.append(path.stat().st_mtime if path.exists() else None)
    folder = data_dir / "agreements"
    parts.append(folder.stat().st_mtime if folder.exists() else None)
    return (str(data_dir), *parts)


def _facts(data_dir: Path) -> dict[str, Any]:
    """Agreements, deductions, visits, and weekly sales, parsed once per data change."""

    stamp = _stamp(data_dir)
    if _FACTS["stamp"] == stamp:
        return _FACTS["value"]
    stores = (
        read_rows(data_dir / "stores.csv") if (data_dir / "stores.csv").exists() else []
    )
    folder = data_dir / "agreements"
    agreements = (
        {item.agreement_id: item for item in load_agreements(folder, stores)}
        if folder.exists()
        else {}
    )
    files: dict[str, list[str]] = defaultdict(list)
    if folder.exists():
        for path in sorted(folder.glob("*.md")):
            files[path.stem.split("_")[0].upper()].append(path.stem)
    deductions = (
        {
            item.deduction_id: item
            for item in load_deductions(data_dir / "deductions.csv")
        }
        if (data_dir / "deductions.csv").exists()
        else {}
    )
    visits = (
        load_visits(data_dir / "visits.csv")
        if (data_dir / "visits.csv").exists()
        else []
    )
    by_store_month: dict[tuple[str, str], list] = defaultdict(list)
    for visit in visits:
        by_store_month[(visit.store_id, visit.day.strftime("%Y-%m"))].append(visit)
    sales: dict[str, list[tuple[date, int]]] = defaultdict(list)
    sales_path = data_dir / "sales_weekly.csv"
    if sales_path.exists():
        with sales_path.open(newline="", encoding="utf-8") as handle:
            for raw in csv.DictReader(handle):
                try:
                    week = date.fromisoformat(raw.get("week") or "")
                except ValueError:
                    continue
                sales[raw.get("store_id") or ""].append(
                    (week, int(float(raw.get("units") or 0)))
                )
    value = {
        "agreements": agreements,
        "files": dict(files),
        "deductions": deductions,
        "visits": by_store_month,
        "visit_count": len(visits),
        "sales": dict(sales),
        "store_ids": {row.get("store_id") for row in stores},
    }
    _FACTS["stamp"] = stamp
    _FACTS["value"] = value
    return value


def _guarded_text(text: str) -> tuple[str, bool]:
    if STATE["config"].get("guard_references", True):
        return strip_injection(text or "")
    return text or "", False


def load_error(exc: Exception, data_dir: Path, results_path: Path) -> str:
    """What went wrong loading the desk's data, in words a person can act on."""

    import traceback

    traceback.print_exception(exc)
    busy = JOB.state in ("running", "generating")
    if isinstance(exc, json.JSONDecodeError):
        if busy:
            return "A run is writing new results. This page fills in when it finishes."
        return (
            f"{results_path.name} could not be read ({exc.msg}, line {exc.lineno}). "
            "Press Run again to write it afresh."
        )
    if isinstance(exc, FileNotFoundError):
        return f"A file is missing: {exc.filename}. Check the data folder {data_dir}."
    if isinstance(exc, OSError):
        if busy:
            return "A run is writing the data. This page fills in when it finishes."
        return f"Could not open {exc.filename or data_dir}: {exc.strerror or exc}."
    if isinstance(exc, csv.Error):
        return f"A CSV file in {data_dir} is not valid CSV: {exc}."
    if isinstance(exc, KeyError):
        return (
            f"A column the desk needs is missing: {exc}. "
            f"Check the headers of the CSV files in {data_dir} against data/SCHEMA.md."
        )
    return (
        f"Could not read the data in {data_dir}: {exc}. "
        "If you just changed the data, restart the desk so it runs the current code."
    )


_LOADED: dict[str, Any] = {"stamp": None, "value": None}


def _file_stamp(path: Path) -> tuple[int, int]:
    try:
        stat = path.stat()
    except OSError:
        return (0, 0)
    return (stat.st_mtime_ns, stat.st_size)


def _load(data_dir: Path, results_path: Path) -> dict:
    """The ledger joined with the results, read again only when a file it reads changed,
    and indexed by retailer and month so a filtered page reads only its slice."""

    stamp = (
        str(data_dir),
        str(results_path),
        _file_stamp(data_dir / "deductions.csv"),
        _file_stamp(data_dir / "meta.json"),
        _file_stamp(results_path),
        STATE["config"].get("match_method"),
    )
    if _LOADED["stamp"] == stamp:
        return _LOADED["value"]
    value = _read_ledger(data_dir, results_path)
    value["index"] = Buckets(
        value["rows"],
        lambda row: row["retailer_id"],
        lambda row: month_of(row["period_start"]),
    )
    _LOADED["stamp"], _LOADED["value"] = stamp, value
    return value


def scoped_rows(loaded: dict, scope: Scope) -> list[dict]:
    return loaded["index"].select(scope)


def _read_ledger(data_dir: Path, results_path: Path) -> dict:
    meta_path = data_dir / "meta.json"
    meta = (
        json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    )
    deductions: dict[str, dict] = {}
    csv_path = data_dir / "deductions.csv"
    if csv_path.exists():
        with csv_path.open(newline="", encoding="utf-8") as handle:
            for raw in csv.DictReader(handle):
                deductions[raw["deduction_id"]] = raw
    records = []
    if results_path.exists():
        payload = json.loads(results_path.read_text(encoding="utf-8"))
        records = payload.get("records", {}).get("deductions", [])
    flex = STATE["config"].get("match_method") != "literal"
    rows = []
    for record in records:
        source = deductions.get(record["deduction_id"], {})
        text = source.get("reference_text", "")
        cleaned, removed = strip_injection(text)
        named_ids, named_promos = extract_codes(cleaned, flex=flex)
        ids = list(record.get("agreement_ids") or [])
        row = {
            "deduction_id": record["deduction_id"],
            "agreement_ids": ids,
            "finding": record.get("finding") or "",
            "reason": record.get("reason") or "",
            "disputable_amount": money(str(record.get("disputable_amount") or 0)),
            "route": record.get("route") or "",
            "evidence": record.get("evidence") or [],
            "sales_context": record.get("sales_context") or "",
            "data_quality": record.get("data_quality") or "",
            "signals": record.get("signals") or [],
            "analyst_brief": record.get("analyst_brief") or "",
            "retailer_id": source.get("retailer_id", ""),
            "invoice_id": source.get("invoice_id", ""),
            "date": source.get("date", ""),
            "period_start": source.get("period_start", ""),
            "period_end": source.get("period_end", ""),
            "amount": money(str(source.get("amount") or 0)),
            "stores_cited": source.get("stores_cited", ""),
            "reference_text": text,
            "injection": removed,
            "matched_by": "named"
            if (named_ids or named_promos)
            else ("structural" if ids else "none"),
        }
        row["story"] = explain(row)
        rows.append(row)
    return {"meta": meta, "rows": rows, "source_count": len(deductions)}


def _limit(meta: dict) -> int:
    chosen = STATE["config"].get("auto_file_limit_inr")
    if chosen is not None:
        return int(chosen)
    return int((meta.get("params") or {}).get("auto_file_limit_inr") or 0)


# ---------- rule trace for one line ----------

STEP_FOR = {
    "no_agreement": 0,
    "duplicate": 1,
    "outside_dates": 2,
    "wrong_stores": 3,
    "insufficient_evidence": 4,
    "below_compliance": 5,
    "over_fee": 6,
}


def _no_agreement_detail(row: dict, facts: dict) -> str:
    text, _removed = _guarded_text(row["reference_text"])
    flex = STATE["config"].get("match_method") != "literal"
    ids, promos = extract_codes(text, flex=flex)
    agreements = facts["agreements"]
    by_promo = {item.promo_code: item for item in agreements.values()}
    problems = []
    for agreement_id in ids:
        found = agreements.get(agreement_id)
        if found is None and agreement_id in facts["files"]:
            problems.append(
                f"{agreement_id} has a file, but its terms are incomplete, so it is not a usable deal"
            )
        elif found is None:
            problems.append(f"{agreement_id} does not exist")
        elif found.retailer_id != row["retailer_id"]:
            problems.append(
                f"{agreement_id} belongs to {found.retailer_id}, not {row['retailer_id']}"
            )
    for promo in promos:
        found = by_promo.get(promo)
        if found is None:
            problems.append(f"promo code {promo} does not exist")
        elif found.retailer_id != row["retailer_id"]:
            problems.append(
                f"promo code {promo} belongs to {found.retailer_id}, not {row['retailer_id']}"
            )
    if problems:
        return "The note names a deal we cannot use: " + "; ".join(problems) + "."
    if ids or promos:
        return "The note names a deal, but it did not resolve to this retailer."
    return (
        f"The note names no deal, and no deal of {row['retailer_id']} covers every cited shop "
        f"({row['stores_cited'] or 'none'}) for {row['period_start'][:7]}."
    )


def trace(row: dict, facts: dict, limit: int) -> dict[str, Any]:
    """The rules in the order the statement fixes, with the numbers behind each one."""

    deduction = facts["deductions"].get(row["deduction_id"])
    matched = [
        facts["agreements"][item]
        for item in row["agreement_ids"]
        if item in facts["agreements"]
    ]
    month = row["period_start"][:7]
    cited = [store for store in (row["stores_cited"] or "").split("|") if store]
    decided_at = STEP_FOR.get(row["reason"] or row["finding"], 7)

    details: list[str] = []
    # 0. find the deal
    if not matched:
        details.append(_no_agreement_detail(row, facts))
    elif row["matched_by"] == "named":
        codes = ", ".join(
            f"{item.agreement_id} ({item.promo_code})" for item in matched
        )
        owner = "They belong" if len(matched) > 1 else "It belongs"
        details.append(f"The note names {codes}. {owner} to {row['retailer_id']}.")
    else:
        details.append(
            f"The note names no deal. {matched[0].agreement_id} is the smallest deal of "
            f"{row['retailer_id']} that covers every cited shop for {month}."
        )
    # 1. duplicate
    earlier = next(
        (item["id"] for item in row["evidence"] if item.get("source") == "deductions"),
        None,
    )
    details.append(
        f"{earlier} already charged {', '.join(row['agreement_ids'])} for {month}."
        if earlier
        else f"No earlier line charged these deals for {month}."
    )
    # 2. dates
    details.append(
        " ".join(
            f"{item.agreement_id} runs {item.start} to {item.end}"
            f"{' (set by ' + item.deciding('end') + ')' if item.deciding('end') != item.agreement_id else ''}."
            for item in matched
        )
        + f" The bill is for {row['period_start']} to {row['period_end']}."
    )
    # 3. stores
    covered: set[str] = set()
    for item in matched:
        covered |= set(item.stores)
    extra = sorted(set(cited) - covered)
    details.append(
        f"Cited {', '.join(cited) or 'none'}. "
        + (
            f"{', '.join(extra)} {'is' if len(extra) == 1 else 'are'} not on the deal."
            if extra
            else "All are on the deal."
        )
    )
    # 4 and 5. coverage and compliance
    coverage_bits = []
    compliance_bits = []
    for item in matched:
        grouped = {
            store: facts["visits"].get((store, month), [])
            for store in sorted(item.stores)
        }
        visited = [store for store, visits in grouped.items() if visits]
        complying = [
            store
            for store in visited
            if store_complies(grouped[store], item.mechanic, item.shelf_share)
        ]
        coverage_bits.append(
            f"{item.agreement_id}: {len(visited)} of {len(item.stores)} shops visited in {month} (need at least half)."
        )
        pct = round(len(complying) * 100 / len(visited)) if visited else 0
        compliance_bits.append(
            f"{item.agreement_id}: {len(complying)} of {len(visited)} visited shops showed the {item.mechanic}"
            f"{f' at {item.shelf_share}% shelf' if item.shelf_share else ''} = {pct}%, need {item.threshold_pct}%."
        )
    details.append(" ".join(coverage_bits))
    details.append(" ".join(compliance_bits))
    # 6. fee
    fee = sum(item.fee for item in matched)
    details.append(
        f"Took ₹{inr(row['amount'])}, the deal pays ₹{inr(fee)} a month"
        + (
            f", so ₹{inr(row['amount'] - fee)} is extra."
            if matched and row["amount"] > fee
            else "."
        )
    )

    # The statement's seven finding rules, by its names. A rule passes when it does not
    # apply; the first one that applies decides, and the rest are not checked.
    checks = []
    for index, rule in enumerate(RULES):
        if index < decided_at:
            status, verdict = "pass", "Does not apply."
        elif index == decided_at:
            status = "partial" if rule["reason"] == "over_fee" else "fail"
            verdict = f"Applies: {rule['outcome']}."
        else:
            status, verdict = "skip", ""
        checks.append(
            {
                "title": f"Rule {index + 1} · {rule['title']}",
                "status": status,
                "detail": f"{verdict} {details[index]}"
                if status != "skip"
                else "Not checked. An earlier rule already decided.",
            }
        )

    if row["route"] == "none":
        route_text = "Valid: no finding rule applies, so nothing is filed."
    elif row["finding"] in ("no_agreement", "insufficient_evidence"):
        route_text = (
            "Always goes to a person. The rules cannot decide it from the data."
        )
    elif row["route"] == "auto_filed":
        route_text = f"Dispute ₹{inr(row['disputable_amount'])} is within the ₹{inr(limit)} limit, so it is filed automatically."
    else:
        route_text = f"Dispute ₹{inr(row['disputable_amount'])} is over the ₹{inr(limit)} limit, so a person signs it off."

    terms = []
    for item in matched:
        terms.append(
            {
                "agreement_id": item.agreement_id,
                "files": facts["files"].get(item.agreement_id, []),
                "retailer_id": item.retailer_id,
                "promo_code": item.promo_code,
                "mechanic": item.mechanic,
                "dates": f"{item.start} to {item.end}",
                "fee": item.fee,
                "threshold_pct": item.threshold_pct,
                "shelf_share": item.shelf_share,
                "stores": sorted(item.stores),
                "changed": {
                    key: value
                    for key, value in item.file_for.items()
                    if value != item.agreement_id
                },
            }
        )

    shops = sorted(covered | set(cited))
    visits = []
    for store in shops:
        for visit in facts["visits"].get((store, month), []):
            visits.append(
                {
                    "visit_id": visit.visit_id,
                    "store_id": visit.store_id,
                    "date": visit.day.isoformat(),
                    "display": visit.display_present,
                    "shelf": visit.shelf_share_pct,
                    "price": visit.promo_price_seen,
                    "out_of_stock": visit.out_of_stock,
                    "notes": visit.rep_notes,
                    "cited": store in cited,
                }
            )
    units = 0
    if deduction is not None:
        for store in cited:
            for week, amount in facts["sales"].get(store, []):
                if deduction.period_start <= week <= deduction.period_end:
                    units += amount
    cleaned, removed = _guarded_text(row["reference_text"])
    return {
        "checks": checks,
        "route_text": route_text,
        "terms": terms,
        "visits": visits[:60],
        "visit_total": len(visits),
        "sales_units": units,
        "unknown_shops": [store for store in cited if store not in facts["store_ids"]],
        "cleaned_note": cleaned if removed else None,
    }


# ---------- scoring and misses ----------


def _score_and_misses(results_path: Path, data_dir: Path) -> tuple[dict | None, list]:
    from contract.scoring import key_path, load_key, load_results, same_value
    from research.eval import _score

    if not key_path(data_dir).exists() or not results_path.exists():
        return None, []
    scored = _score(results_path, data_dir)
    got = {
        row.deduction_id: row.model_dump()
        for row in load_results(results_path).records["deductions"]
    }
    misses = []
    for row in load_key(data_dir).records["deductions"]:
        mine = got.get(row["deduction_id"])
        if mine is None:
            misses.append(
                {
                    "deduction_id": row["deduction_id"],
                    "what": ["missing from results"],
                    "expected": row,
                    "got": None,
                }
            )
            continue
        what = []
        if not same_value(row["agreement_ids"], mine["agreement_ids"]):
            what.append("wrong deal")
        if row["finding"] != mine["finding"] or (row.get("reason") or "") != (
            mine["reason"] or ""
        ):
            what.append("wrong finding")
        elif row["disputable_amount"] != mine["disputable_amount"]:
            what.append("wrong amount")
        if row["finding"] == "valid" and mine["route"] == "auto_filed":
            what.append("filed a fair bill")
        if mine["route"] == "auto_filed" and not mine["evidence"]:
            what.append("filed with no evidence")
        if what:
            misses.append(
                {
                    "deduction_id": row["deduction_id"],
                    "what": what,
                    "expected": {
                        "agreement_ids": row["agreement_ids"],
                        "finding": row["finding"],
                        "reason": row.get("reason") or "",
                        "disputable_amount": row["disputable_amount"],
                        "tags": row.get("tags") or [],
                    },
                    "got": {
                        "agreement_ids": mine["agreement_ids"],
                        "finding": mine["finding"],
                        "reason": mine["reason"],
                        "disputable_amount": mine["disputable_amount"],
                        "route": mine["route"],
                    },
                }
            )
    return scored, misses


def _key_tags(data_dir: Path) -> dict[str, list[str]]:
    from contract.scoring import key_path, load_key

    if not key_path(data_dir).exists():
        return {}
    tags: dict[str, list[str]] = defaultdict(list)
    for row in load_key(data_dir).records["deductions"]:
        for tag in row.get("tags") or []:
            tags[tag].append(row["deduction_id"])
    return dict(tags)


def _refresh_score() -> None:
    try:
        scored, misses = _score_and_misses(Handler.results_path, Handler.data_dir)
    except Exception as exc:  # results from another folder, or a broken key
        scored, misses = None, []
        STATE["score_error"] = str(exc)
    else:
        STATE["score_error"] = ""
    STATE["score"] = scored
    STATE["misses"] = misses
    STATE["scored_for"] = _score_stamp(Handler.data_dir)


def _score_stamp(data_dir: Path) -> str:
    """The folder and the results file's time: a new results.json (from make eval or a run) is scored again."""

    results = Handler.results_path
    stamp = results.stat().st_mtime_ns if results.exists() else 0
    return f"{data_dir}|{stamp}"


# ---------- runs ----------


def _config(payload: dict) -> dict[str, Any]:
    config = dict(DEFAULTS)
    config.update({key: payload[key] for key in DEFAULTS if key in payload})
    if config["source"] not in ("generate", "folder", "connector"):
        raise ValueError("source must be generate, folder or connector")
    try:
        config["seed"] = int(config["seed"])
    except (TypeError, ValueError):
        raise ValueError("seed must be a whole number") from None
    if not 0 <= config["seed"] <= 1_000_000:
        raise ValueError("seed must be from 0 to 1000000")
    if config["source"] == "connector":
        from shelfguard import connectors

        try:
            item = connectors.get(ROOT, str(config["connector_id"]))
        except KeyError:
            raise ValueError("no such connector: pick one on Configure") from None
        if item["kind"] == "folder":  # a folder connector is a folder run
            config["source"] = "folder"
            config["folder"] = str(connectors.folder_of(ROOT, item["properties"]))
    if config["source"] == "folder":
        folder = Path(str(config["folder"]).strip()).expanduser()
        if not folder.is_absolute():
            folder = ROOT / folder
        if not (folder / "deductions.csv").exists():
            raise ValueError(f"{folder} has no deductions.csv")
        config["folder"] = str(folder.resolve())
    if config["match_method"] not in (
        "normalized",
        "literal",
        "fuzzy",
        "llm",
        "cascade",
    ):
        raise ValueError(
            "match method must be normalized, literal, fuzzy, llm, or cascade"
        )
    if config["match_method"] in ("llm", "cascade") and not config.get("use_model"):
        raise ValueError(
            "llm and cascade need the model: tick 'Use the model from .env'"
        )
    if config["method"] not in ("agent", "rules"):
        raise ValueError("proof method must be agent or rules")
    limit = config["auto_file_limit_inr"]
    if limit in ("", None):
        config["auto_file_limit_inr"] = None
    else:
        try:
            config["auto_file_limit_inr"] = int(limit)
        except (TypeError, ValueError):
            raise ValueError(
                "the filing limit must be a whole number of rupees"
            ) from None
        if config["auto_file_limit_inr"] < 0:
            raise ValueError("the filing limit cannot be negative")
    for name, low in (("agent_case_cap", 0), ("agent_step_cap", 1)):
        try:
            config[name] = int(config[name])
        except (TypeError, ValueError):
            raise ValueError(f"{name} must be a whole number") from None
        if config[name] < low or config[name] > 100:
            raise ValueError(f"{name} must be from {low} to 100")
    config["guard_references"] = bool(config["guard_references"])
    config["data_quality_gate"] = bool(config["data_quality_gate"])
    config["use_model"] = bool(config["use_model"])
    scope = from_payload(config.get("scope"))
    config["scope"] = None if scope.everything else scope.as_dict()
    if config["use_model"] and not _model_provider():
        raise ValueError(
            "no model in .env; start the desk with make ui so .env is loaded"
        )
    return config


_CHAT_MODEL: dict[str, Any] = {}


def _chat_model():
    """One model for the chat, built once from .env, with its own budget."""

    if "model" not in _CHAT_MODEL:
        from shelfguard.model_factory import make_model

        _CHAT_MODEL["model"] = make_model(role="chat")
    return _CHAT_MODEL["model"]


def _model_labels() -> dict[str, str]:
    """Which deployment each task uses ("" = offline). Labels only, never settings."""
    from shelfguard.model_factory import ROLES, model_label

    return {
        "default": model_label(),
        **{role: model_label(role=role) for role in ROLES},
    }


_VISITS: dict[str, Any] = {"stamp": None, "value": {}}


def _visits_review(
    data_dir: Path, results_path: Path, review: Any, scope: Scope = EVERYTHING
) -> dict[str, Any]:
    """Store visits against the till, read again only when a file it reads changed."""
    files = [
        data_dir / name
        for name in (
            "visits.csv",
            "sales_weekly.csv",
            "products.csv",
            "stores.csv",
            "deductions.csv",
        )
    ]
    files += [results_path, data_dir / "agreements"]
    stamp = (
        str(data_dir),
        *(path.stat().st_mtime_ns if path.exists() else 0 for path in files),
    )
    if _VISITS["stamp"] != stamp:
        _VISITS["value"], _VISITS["stamp"] = {}, stamp
    kept: dict[str, Any] = _VISITS["value"]
    key = scope.key()
    if key not in kept:
        if len(kept) >= 8:  # the last few filters are kept, the oldest goes
            kept.pop(next(iter(kept)))
        kept[key] = review(data_dir, ROOT, results_path, scope)
    return kept[key]


# ---------- the same run twice ----------

LAST_RUN = ROOT / "runs" / "desk_last_run.json"
# Code and settings that decide what a run does; a change to any of them is a new run.
_RUN_INPUTS = ("blocks", "shelfguard", "contract", "usecase")
_GENERATOR = ("data/generate.py", "data/generator.yaml", "data/quality_plants.py")
# Written by the run itself, or the answer key: never part of what the run reads.
_NOT_INPUT = {"graph.json", "_key", "__pycache__"}


def _input_files(folder: Path) -> list[Path]:
    return sorted(
        path
        for path in folder.rglob("*")
        if path.is_file()
        and not _NOT_INPUT.intersection(path.relative_to(folder).parts)
    )


def run_fingerprint(config: dict[str, Any]) -> str:
    """One hash of everything a run depends on: its settings, the models of each task,
    the data it reads (or the seed and generator), and the code and rules.

    Two runs with the same fingerprint give the same results and the same model
    requests, so the second one is not started.
    """
    digest = hashlib.sha256()
    settings = {key: config.get(key) for key in DEFAULTS}
    digest.update(
        json.dumps(
            {"settings": settings, "models": _model_labels()},
            sort_keys=True,
            default=str,
        ).encode()
    )
    files: list[tuple[str, Path]] = []
    for name in _RUN_INPUTS:
        files += [
            (_relative(path), path)
            for path in _input_files(ROOT / name)
            if path.suffix in (".py", ".yaml", ".yml", ".json")
        ]
    if config.get("source") == "generate":
        files += [(name, ROOT / name) for name in _GENERATOR if (ROOT / name).exists()]
    else:
        folder = Path(str(config.get("folder") or ""))
        files += [
            ("data/" + path.relative_to(folder).as_posix(), path)
            for path in _input_files(folder)
        ]
    for name, path in files:
        digest.update(
            name.encode() + b"\0" + hashlib.sha256(path.read_bytes()).digest()
        )
    return digest.hexdigest()


def _last_run() -> dict[str, Any] | None:
    try:
        return json.loads(LAST_RUN.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _already_finished(fingerprint: str) -> dict[str, Any] | None:
    """The last run, when it had this fingerprint and its results are still on screen."""
    last = _last_run()
    if (
        not last
        or last.get("fingerprint") != fingerprint
        or last.get("status") != "done"
    ):
        return None
    if (
        not Handler.results_path.exists()
        or not Path(str(last.get("data_dir", ""))).is_dir()
    ):
        return None
    return last


def _model_provider() -> str:
    provider = os.environ.get("MODEL_PROVIDER", "").strip().lower()
    return "" if provider in ("", "none", "offline") else provider


def _read_connector(config: dict[str, Any]) -> Path:
    """A run on a database starts here: its tables into data/imports/<name>-<time>/,
    checked as an upload is checked. The folder is the run's data from then on."""
    from shelfguard import connectors, upload
    from shelfguard.dbimport import read_connector

    item = connectors.get(ROOT, str(config["connector_id"]))
    label = connectors.KINDS[item["kind"]]["label"]
    slug = (
        re.sub(r"[^a-z0-9]+", "-", item["name"].lower()).strip("-")[:30] or item["kind"]
    )
    folder = upload.new_folder(ROOT, under="imports", prefix=slug)
    JOB.log.append(f"Reading {item['name']} ({label}) into {_relative(folder)}.")
    try:
        read_connector(item["kind"], item["properties"], folder, JOB.log.append)
        checks = upload.check_folder(folder, fill_meta=True)
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    failed = [check for check in checks if not check.passed]
    if failed:
        shutil.rmtree(folder, ignore_errors=True)
        raise RuntimeError(
            f"What {item['name']} holds fails {len(failed)} of {len(checks)} schema checks, "
            "so nothing was run. "
            + " ".join(f"{check.title}: {check.detail}" for check in failed)
        )
    JOB.log.append(f"All {len(checks)} schema checks pass.")
    upload.prune(ROOT, keep=[Handler.data_dir, folder], under="imports")
    # The run's data is this folder now (Run again reads the database afresh)
    config["folder"] = str(folder)
    return folder


def _run_job(config: dict[str, Any]) -> None:
    try:
        if config["source"] == "generate":
            data_dir = DEMO_DATA
            JOB.state = "generating"
            JOB.log.append(
                f"Writing deductions, visits, sales, and agreements for seed {config['seed']} into {data_dir.relative_to(ROOT)}."
            )
            from data.generate import generate

            summary = generate(config["seed"], data_dir)
            JOB.log.append(
                f"Seed {summary['seed']}: {summary['deductions']} deductions, "
                f"{summary['visits']} visits, {summary['agreements']} agreements, "
                f"{summary['sales']} sales rows."
            )
        elif config["source"] == "connector":
            data_dir = _read_connector(config)
        else:
            data_dir = Path(config["folder"])
            JOB.log.append(f"Using the data in {data_dir}.")
        model = None
        models = None
        if config["use_model"]:
            from shelfguard.model_factory import make_models

            models = make_models()
            model = models["default"] if models else None
        if models:
            JOB.log.append(
                f"Model on: the agent ({models['agent'].label}) rechecks at most "
                f"{config['agent_case_cap']} lines"
                + (
                    f"; matching uses {models['match'].label}."
                    if config["match_method"] in ("llm", "cascade")
                    else "; matching is rules only, no model."
                )
            )
        JOB.state = "running"
        JOB.log.append(
            "Running every block. This is a dry run, so the outbox stays empty."
        )
        from shelfguard.rules_config import load_rules, step_overrides
        from usecase.run import run_usecase

        # The master filter: the blocks, and the model, see only the slice. Every
        # finding rule reads lines of one retailer and one month, so the slice's
        # findings are what a run on the whole data would give.
        scope = from_payload(config.get("scope"))
        run_dir, results_out = data_dir, Handler.results_path
        if not scope.everything:
            run_dir = _slice_dir(scope)
            counts = slice_folder(data_dir, run_dir, scope)
            results_out = run_dir / "results.json"
            JOB.log.append(
                f"Filter {scope.describe(_retailer_names(data_dir))}: "
                f"{counts.get('deductions.csv', 0)} deductions, "
                f"{counts.get('visits.csv', 0)} visits, "
                f"{counts.get('agreements', 0)} agreement files in the slice."
            )

        overrides = step_overrides(load_rules(ROOT), has_model=model is not None)
        proof: dict[str, Any] = overrides["proof"]
        proof.update(
            {
                "method": config["method"],
                "agent_case_cap": config["agent_case_cap"],
                "agent_step_cap": config["agent_step_cap"],
                "data_quality_gate": config["data_quality_gate"],
            }
        )
        if config["auto_file_limit_inr"] is not None:
            proof["auto_file_limit_inr"] = config["auto_file_limit_inr"]
        JOB.log.append(
            "Data-quality gate "
            + (
                "ON: lines resting on bad data go to REVIEW DATA."
                if config["data_quality_gate"]
                else "off: every row is allowed, issues are highlighted."
            )
        )
        run = run_usecase(
            USECASE,
            data_dir=run_dir,
            dry_run=True,
            model=model,
            models=models,
            unattended=True,
            results_out=results_out,
            overrides={
                "quality": overrides["quality"],
                "matched": {
                    **overrides["matched"],
                    "match_method": config["match_method"],
                    "guard_references": config["guard_references"],
                },
                "proof": proof,
            },
            log=lambda line: JOB.log.append(line),
        )
        record = run.record
        calls = [
            call
            for step in record.steps
            if step.record
            for call in step.record.model_calls
        ]
        from shelfguard.model_factory import cache_reuses

        cached = cache_reuses(models)
        if calls:
            JOB.log.append(
                f"Model: {len(calls) - cached} new calls (${record.total_cost_usd:.4f}), "
                f"{cached} answered from the cache (no tokens, $0)."
            )
        STATE["config"] = {
            key: value for key, value in config.items() if not key.startswith("_")
        }
        STATE["run"] = {
            "status": record.status,
            "error": record.error,
            "model": record.model,
            "model_calls": record.total_model_calls,
            "cached_calls": cached,
            "cost_usd": round(record.total_cost_usd, 4),
            "steps": [
                {
                    "step_id": step.step_id,
                    "block": step.block,
                    "status": step.status,
                    "seconds": round(step.seconds, 2),
                }
                for step in record.steps
            ],
            "data_dir": str(data_dir),
        }
        if record.status == "failed":
            raise RuntimeError(record.error or "the run failed")
        if not scope.everything:
            # The slice's lines replace theirs in the full results; every other line is
            # kept from the last run on the same data, when there is one.
            same_data = (
                Handler.data_dir.resolve() == data_dir.resolve()
                and Handler.results_path.exists()
                and (
                    config["source"] != "generate"
                    or (STATE.get("ran_seed") == config["seed"])
                )
            )
            ids = {row["deduction_id"] for row in read_rows(run_dir / "deductions.csv")}
            merged = merge_results(
                Handler.results_path if same_data else None,
                results_out,
                Handler.results_path,
                ids,
            )
            JOB.log.append(
                f"Re-checked {merged['rerun']} lines in the filter"
                + (
                    f"; kept the other {merged['kept']} from the last run."
                    if same_data
                    else "; no earlier results for this data, so the results hold the slice only."
                )
            )
            STATE["run"]["scope"] = scope.describe(_retailer_names(data_dir))
        if config["source"] == "generate":
            STATE["ran_seed"] = config["seed"]
        Handler.data_dir = data_dir
        _refresh_score()
        JOB.state = "done"
        _remember_run(config, data_dir)
        scored = STATE["score"]
        if scored is None:
            JOB.log.append(
                "Done. No answer key in this folder, so the run is not scored."
            )
        else:
            JOB.log.append(
                f"Done. {'PASS' if scored['passed'] else 'FAIL'}; {len(STATE['misses'])} lines differ from the key."
            )
    except Exception as exc:
        JOB.state = "error"
        JOB.error = str(exc)
        JOB.log.append(str(exc))
        LAST_RUN.unlink(
            missing_ok=True
        )  # the results on screen are no longer that run's
    finally:
        JOB.lock.release()


SLICES = ROOT / "runs" / "slices"


def _slice_dir(scope: Scope) -> Path:
    """runs/slices/<hash of the filter>; the newest 6 are kept."""
    SLICES.mkdir(parents=True, exist_ok=True)
    folders = sorted(SLICES.iterdir(), key=lambda path: path.stat().st_mtime)
    for old in folders[:-5]:
        shutil.rmtree(old, ignore_errors=True)
    return SLICES / hashlib.sha256(scope.key().encode()).hexdigest()[:12]


def scope_choices(loaded: dict, data_dir: Path) -> dict[str, Any]:
    """What the master filter can pick: every retailer with its lines and money, and
    every month that has a line."""
    per: dict[str, dict[str, Any]] = {}
    for row in loaded["rows"]:
        item = per.setdefault(
            row["retailer_id"], {"lines": 0, "amount": 0, "disputable": 0}
        )
        item["lines"] += 1
        item["amount"] += row["amount"]
        if row["route"] == "auto_filed":
            item["disputable"] += row["disputable_amount"]
    names = _retailer_names(data_dir)
    _per, months = loaded["index"].facets()
    retailers = [
        {
            "id": rid,
            "name": names.get(rid, ""),
            **per.get(rid, {"lines": 0, "amount": 0, "disputable": 0}),
        }
        for rid in sorted(set(names) | set(per))
    ]
    return {
        "retailers": retailers,
        "months": months,
        "first": months[0] if months else "",
        "last": months[-1] if months else "",
        "as_of_date": loaded["meta"].get("as_of_date"),
    }


def _remember_run(config: dict[str, Any], data_dir: Path) -> None:
    """Keep what the finished run was, so the same run is not started again."""
    try:
        LAST_RUN.parent.mkdir(parents=True, exist_ok=True)
        LAST_RUN.write_text(
            json.dumps(
                {
                    "fingerprint": config.get("_fingerprint")
                    or run_fingerprint(config),
                    "status": "done",
                    "finished_at": datetime.now().isoformat(timespec="seconds"),
                    "config": {key: config[key] for key in DEFAULTS},
                    "data_dir": str(data_dir),
                    "run": STATE["run"],
                    "log": JOB.log[-40:],
                },
                indent=2,
            ),
            encoding="utf-8",
        )
    except OSError:
        pass


# ---------- views ----------


def _csv_rows(path: Path) -> int:
    if not path.exists():
        return 0
    with path.open(encoding="utf-8") as handle:
        return max(sum(1 for _ in handle) - 1, 0)


def _relative(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def overview(loaded: dict, scope: Scope = EVERYTHING) -> dict:
    rows = scoped_rows(loaded, scope)
    in_view = {row["deduction_id"] for row in rows} if not scope.everything else None
    meta = loaded["meta"]
    data_dir = Handler.data_dir
    if STATE["scored_for"] != _score_stamp(data_dir):
        _refresh_score()
    filed = [row for row in rows if row["route"] == "auto_filed"]
    missed = {
        item["deduction_id"]
        for item in STATE["misses"]
        if in_view is None or item["deduction_id"] in in_view
    }
    cases = []
    for case in CASES:
        hits = [row for row in rows if case["test"](row)]
        cases.append(
            {
                "key": case["key"],
                "group": case["group"],
                "title": case["title"],
                "note": case.get("note", ""),
                "count": len(hits),
                "example": hits[0]["deduction_id"] if hits else None,
            }
        )
    tags = {
        tag: [i for i in ids if in_view is None or i in in_view]
        for tag, ids in _key_tags(data_dir).items()
    }
    # The statement's five cases, in its order; only when the folder has an answer key.
    for tag, ids in ((tag, tags.get(tag, [])) for tag in TAG_TITLES if tags):
        cases.append(
            {
                "key": f"tag_{tag}",
                "group": "Cases it must handle",
                "title": TAG_TITLES[tag],
                "note": TAG_NOTES[tag],
                "count": len(ids),
                "example": ids[0] if ids else None,
            }
        )
    if STATE["score"] is not None:
        cases.append(
            {
                "key": "missed",
                "group": "Score",
                "title": "Differs from the answer key",
                "note": "Finding, reason, amount or agreements differ",
                "count": len(missed),
                "example": next(iter(sorted(missed)), None),
            }
        )
    return {
        "seed": meta.get("seed"),
        "as_of_date": meta.get("as_of_date"),
        "limit": _limit(meta),
        "meta_limit": int((meta.get("params") or {}).get("auto_file_limit_inr") or 0),
        "data_dir": _relative(data_dir),
        "deductions": len(rows),
        "all_deductions": len(loaded["rows"]),
        "scope": {**scope.as_dict(), "text": scope.describe(_retailer_names(data_dir))},
        "source_rows": loaded["source_count"],
        "visits": _csv_rows(data_dir / "visits.csv"),
        "sales": _csv_rows(data_dir / "sales_weekly.csv"),
        "agreements": len(list((data_dir / "agreements").glob("*.md")))
        if (data_dir / "agreements").exists()
        else 0,
        "filed": len(filed),
        "filed_inr": sum(row["disputable_amount"] for row in filed),
        "analyst": sum(1 for row in rows if row["route"] == "analyst"),
        "analyst_inr": sum(row["amount"] for row in rows if row["route"] == "analyst"),
        "review_data": sum(1 for row in rows if row["route"] == "review_data"),
        "valid": sum(1 for row in rows if row["route"] == "none"),
        "valid_inr": sum(row["amount"] for row in rows if row["route"] == "none"),
        "scored": bool(rows),
        "cases": cases,
        "score": STATE["score"],
        "score_error": STATE.get("score_error", ""),
        "missed": len(missed),
        "config": STATE["config"],
        "run": STATE["run"],
        "model_provider": _model_provider(),
        "sample": None
        if not rows
        else {
            "deduction_id": rows[0]["deduction_id"],
            "amount": rows[0]["amount"],
            "reference_text": rows[0]["reference_text"],
        },
    }


_AGREEMENT_ID = re.compile(r"^A\d{3,4}$")


def _effective_terms(data_dir: Path) -> dict[str, dict[str, str]]:
    """Agreement id -> its terms after amendments, as the pipeline reads them."""

    stores = (
        read_rows(data_dir / "stores.csv")
        if (data_dir / "stores.csv").is_file()
        else []
    )
    folder = data_dir / "agreements"
    if not folder.is_dir():
        return {}
    out: dict[str, dict[str, str]] = {}
    for view in load_agreements(folder, stores):
        row = view_to_row(view)
        out[view.agreement_id] = {
            key: str(value)
            for key, value in row.items()
            if key not in ("file_for", "quotes")
        }
    return out


def _agreement_files(data_dir: Path) -> dict[str, list[Path]]:
    """Agreement id -> its files, base first, then amendments in order."""

    folder = data_dir / "agreements"
    grouped: dict[str, list[Path]] = defaultdict(list)
    if not folder.is_dir():
        return {}
    for path in sorted(folder.glob("*.md")):
        grouped[path.stem.split("_amend_")[0]].append(path)
    for files in grouped.values():
        files.sort(
            key=lambda item: (item.stem != item.stem.split("_amend_")[0], item.stem)
        )
    return dict(sorted(grouped.items()))


def _retailer_names(data_dir: Path) -> dict[str, str]:
    path = data_dir / "retailers.csv"
    if not path.exists():
        return {}
    return {row["retailer_id"]: row.get("name", "") for row in read_rows(path)}


_STEP_REF = re.compile(r"^\$(\w+)\.(\w+)$")


def _latest_run_record() -> dict[str, Any] | None:
    """The newest runs/<timestamp>.json this use case wrote, or None."""
    runs = sorted((ROOT / "runs").glob("*.json"), reverse=True)
    for path in runs[:20]:
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if record.get("usecase") == "shelfguard":
            return record
    return None


def pipeline_spec() -> dict[str, Any]:
    """The chain the desk runs, for the Studio canvas: every step of usecase.yaml
    with its block's manifest, its settings as the next run uses them (manifest
    defaults, then usecase.yaml, then usecase/rules.yaml), the steps it depends
    on (a `$step.output` input, or a table an earlier step writes and it reads)
    and how it went in the latest run."""
    import yaml

    from shelfguard.rules_config import load_rules, step_overrides

    usecase = yaml.safe_load(USECASE.read_text(encoding="utf-8"))
    overrides = step_overrides(load_rules(ROOT), has_model=False)
    record = _latest_run_record()
    last = {s["step_id"]: s for s in (record or {}).get("steps", [])}
    writers: dict[str, str] = {}
    steps: list[dict[str, Any]] = []
    labels = _model_labels()
    for step in usecase.get("steps", []):
        block = step.get("block")
        if not block:
            continue
        folder = ROOT / usecase.get("blocks_dir", "blocks") / block
        manifest = yaml.safe_load(
            (folder / "manifest.yaml").read_text(encoding="utf-8")
        )
        declared = manifest.get("settings") or {}
        settings = {key: spec.get("default") for key, spec in declared.items()}
        settings.update(step.get("settings") or {})
        settings.update(overrides.get(step["id"], {}))
        after: list[dict[str, str]] = []
        for name, ref in (step.get("inputs") or {}).items():
            m = _STEP_REF.match(str(ref))
            if m:
                after.append({"step": m.group(1), "via": f"{m.group(2)} -> {name}"})
        for need in manifest.get("data_needed") or []:
            writer = writers.get(str(need))
            if (
                writer
                and writer != step["id"]
                and not any(a["step"] == writer for a in after)
            ):
                after.append({"step": writer, "via": str(need)})
        for target in manifest.get("writes") or []:
            writers.setdefault(str(target), step["id"])
        ran = last.get(step["id"])
        steps.append(
            {
                "id": step["id"],
                "block": block,
                "version": manifest.get("version", ""),
                "description": " ".join(str(manifest.get("description", "")).split()),
                "reads": manifest.get("data_needed") or [],
                "writes": manifest.get("writes") or [],
                "inputs": [i["name"] for i in manifest.get("inputs") or []],
                "outputs": [o["name"] for o in manifest.get("outputs") or []],
                "needs_approval": bool(manifest.get("needs_approval")),
                "model_role": step.get("model_role"),
                "model": labels.get(step.get("model_role") or "default", "")
                if step.get("model_role")
                else "",
                "settings": settings,
                "setting_notes": {
                    key: " ".join(str(spec.get("description", "")).split())
                    for key, spec in declared.items()
                },
                "after": after,
                "files": {
                    "code": f"blocks/{block}/block.py",
                    "manifest": f"blocks/{block}/manifest.yaml",
                    "test": f"blocks/{block}/test_block.py",
                },
                "last": None
                if ran is None
                else {
                    "status": ran.get("status"),
                    "seconds": round(float(ran.get("seconds") or 0), 3),
                    "error": ran.get("error"),
                    "notes": ((ran.get("record") or {}).get("notes") or [])[:6],
                    "writes": [
                        {
                            "target": w.get("target"),
                            "rows": w.get("rows"),
                            "kind": w.get("kind"),
                        }
                        for w in ((ran.get("record") or {}).get("writes") or [])[:8]
                    ],
                    "model_calls": len(
                        (ran.get("record") or {}).get("model_calls") or []
                    ),
                    "cached_calls": sum(
                        1
                        for call in (ran.get("record") or {}).get("model_calls") or []
                        if call.get("cached")
                        or str(call.get("purpose", "")).endswith(" [cache]")
                    ),
                },
            }
        )
    return {
        "usecase": "usecase/usecase.yaml",
        "rules": "usecase/rules.yaml",
        "name": usecase.get("name", ""),
        "description": usecase.get("description", ""),
        "steps": steps,
        "last_run": None
        if record is None
        else {
            "run_id": record.get("run_id"),
            "started_at": record.get("started_at"),
            "finished_at": record.get("finished_at"),
            "status": record.get("status"),
            "data_dir": record.get("data_dir"),
            "dry_run": record.get("dry_run"),
            "model": record.get("model"),
        },
    }


def agreements_index(
    data_dir: Path, rows: list[dict], scope: Scope = EVERYTHING
) -> list[dict]:
    cited: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        for agreement_id in row["agreement_ids"]:
            cited[agreement_id].append(row)
    names = _retailer_names(data_dir)
    effective = _effective_terms(data_dir)
    out = []
    for agreement_id, files in _agreement_files(data_dir).items():
        base = (
            files[0].read_text(encoding="utf-8")
            if files[0].stem == agreement_id
            else ""
        )
        # Terms after amendments, from the same standardized reader the pipeline uses.
        terms = effective.get(agreement_id) or parse_terms(base)[0]
        if not scope.everything and not (
            scope.has_retailer(terms.get("retailer_id", ""))
            and scope.overlaps(terms.get("start_date", ""), terms.get("end_date", ""))
        ):
            continue
        lines = cited.get(agreement_id, [])
        out.append(
            {
                "agreement_id": agreement_id,
                "files": [path.stem for path in files],
                "has_base": bool(base),
                "retailer_id": terms.get("retailer_id", ""),
                "retailer": names.get(terms.get("retailer_id", ""), ""),
                "promo_code": terms.get("promo_code", ""),
                "mechanic": terms.get("mechanic", ""),
                "start_date": terms.get("start_date", ""),
                "end_date": terms.get("end_date", ""),
                "monthly_fee_inr": terms.get("monthly_fee_inr", ""),
                "deductions": len(lines),
                "disputable_inr": sum(row["disputable_amount"] for row in lines),
            }
        )
    return out


def agreement_detail(
    data_dir: Path, rows: list[dict], agreement_id: str
) -> dict | None:
    if not _AGREEMENT_ID.match(agreement_id):
        return None
    files = _agreement_files(data_dir).get(agreement_id)
    if not files:
        return None
    lines = [row for row in rows if agreement_id in row["agreement_ids"]]
    return {
        "agreement_id": agreement_id,
        "documents": [
            {
                "file": path.stem,
                "text": path.read_text(encoding="utf-8"),
                "terms": parse_terms(path.read_text(encoding="utf-8"))[0],
            }
            for path in files
        ],
        "deductions": [
            {
                key: row[key]
                for key in (
                    "deduction_id",
                    "retailer_id",
                    "amount",
                    "finding",
                    "reason",
                    "disputable_amount",
                    "route",
                    "period_start",
                )
                if key in row
            }
            for row in lines
        ],
        "disputable_inr": sum(row["disputable_amount"] for row in lines),
    }


def filter_rows(rows: list[dict], query: dict[str, list[str]]) -> list[dict]:
    reason = (query.get("reason") or [""])[0]
    route = (query.get("route") or [""])[0]
    finding = (query.get("finding") or [""])[0]
    text = (query.get("q") or [""])[0].strip().lower()
    case = (query.get("case") or [""])[0]
    chosen = rows
    missed = {item["deduction_id"] for item in STATE["misses"]}
    if case == "missed":
        chosen = [row for row in chosen if row["deduction_id"] in missed]
    elif case.startswith("tag_"):
        ids = set(_key_tags(Handler.data_dir).get(case[4:], []))
        chosen = [row for row in chosen if row["deduction_id"] in ids]
    elif case:
        test = next((item["test"] for item in CASES if item["key"] == case), None)
        if test is not None:
            chosen = [row for row in chosen if test(row)]
    if reason:
        chosen = [row for row in chosen if row["reason"] == reason]
    if route:
        chosen = [row for row in chosen if row["route"] == route]
    if finding:
        chosen = [row for row in chosen if row["finding"] == finding]
    if text:
        chosen = [
            row
            for row in chosen
            if text in row["deduction_id"].lower()
            or text in row["reference_text"].lower()
            or text in " ".join(row["agreement_ids"]).lower()
            or text in row["retailer_id"].lower()
            or text in row["stores_cited"].lower()
        ]
    return [
        {
            "deduction_id": row["deduction_id"],
            "agreement_ids": row["agreement_ids"],
            "finding": row["finding"],
            "reason": row["reason"],
            "disputable_amount": row["disputable_amount"],
            "route": row["route"],
            "amount": row["amount"],
            "retailer_id": row["retailer_id"],
            "period_start": row["period_start"],
            "missed": row["deduction_id"] in missed,
        }
        for row in chosen
    ]


class Handler(BaseHTTPRequestHandler):
    data_dir: Path
    results_path: Path
    # The built app (frontend/roizor-studio/dist) when started with --ui: one port for
    # the pages and the API, as on a server. Without it, / is the desk page.
    ui_dir: Path | None = None

    def log_message(self, fmt: str, *args) -> None:
        return

    def _send(
        self, code: int, body: bytes, content_type: str, cache: str = "no-store"
    ) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", cache)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, payload: Any) -> None:
        self._send(code, json.dumps(payload, default=str).encode(), "application/json")

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length") or "0")
        payload = json.loads(self.rfile.read(length) or b"{}")
        if not isinstance(payload, dict):
            raise ValueError("body must be a json object")
        return payload

    def _ui_file(self, path: str) -> bool:
        """Serve the built app: a file under dist, or index.html for an app route."""
        root = Handler.ui_dir
        if root is None or path.startswith("/api/"):
            return False
        target = (root / path.lstrip("/")).resolve()
        if not target.is_relative_to(root) or not target.is_file():
            target = root / "index.html"  # the app's own router reads the path
        kind = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if kind.startswith("text/") or kind in (
            "application/javascript",
            "image/svg+xml",
        ):
            kind += "; charset=utf-8"
        # Built assets carry a hash in their name, so they never change: cache them
        cache = (
            "public, max-age=31536000, immutable" if "/assets/" in path else "no-cache"
        )
        self._send(200, target.read_bytes(), kind, cache)
        return True

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        try:
            scope = from_query(parse_qs(parsed.query))
        except ValueError as exc:
            self._json(400, {"error": f"filter: {exc}"})
            return
        if parsed.path == "/api/health":
            # For a load balancer or a monitor: up, and reading which data
            self._json(
                200,
                {
                    "ok": True,
                    "data_dir": _relative(Handler.data_dir),
                    "results": Handler.results_path.exists(),
                    "model_provider": _model_provider() or "none",
                },
            )
            return
        if parsed.path == "/api/faq":
            from shelfguard.assistant.engine import faq_answers

            try:
                self._json(
                    200,
                    faq_answers(Handler.data_dir, Handler.results_path, ROOT, scope),
                )
            except Exception as exc:
                self._json(500, {"error": str(exc)})
            return
        if parsed.path == "/api/chat/session":
            from shelfguard.assistant.engine import session_usage

            session = (parse_qs(parsed.query).get("session") or ["desk"])[0][:40]
            self._json(200, session_usage(session, ROOT))
            return
        if self._ui_file(parsed.path):
            return
        if parsed.path == "/":
            self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            return
        if parsed.path == "/logo-roizor.svg":
            self._send(200, LOGO.read_bytes(), "image/svg+xml")
            return
        if parsed.path == "/api/job":
            self._json(200, JOB.snapshot())
            return
        if parsed.path == "/api/config":
            self._json(
                200,
                {
                    "defaults": DEFAULTS,
                    "current": STATE["config"],
                    "model_provider": _model_provider(),
                    "models": _model_labels(),
                    "data_dir": _relative(Handler.data_dir),
                    "demo_data": _relative(DEMO_DATA),
                },
            )
            return
        if parsed.path == "/api/metrics":
            from shelfguard.assistant.engine import dashboard

            self._json(200, dashboard(ROOT))
            return
        if parsed.path.startswith("/api/trace/"):
            from shelfguard.assistant.memory import Memory

            trace_id = parsed.path.rsplit("/", 1)[-1][:20]
            self._json(
                200, Memory(ROOT / "research" / "promo_memory.sqlite").trace(trace_id)
            )
            return
        if parsed.path == "/api/quality":
            from shelfguard.quality import review_data

            try:
                report = review_data(self.data_dir, ROOT)
            except (OSError, csv.Error, ValueError) as exc:
                self._json(409, {"error": str(exc)})
                return
            report["issues"] = report["issues"][:400]
            self._json(200, report)
            return
        if parsed.path == "/api/visits":
            from shelfguard.visits import review_visits

            try:
                self._json(
                    200,
                    _visits_review(
                        self.data_dir, self.results_path, review_visits, scope
                    ),
                )
            except (OSError, csv.Error, ValueError) as exc:
                self._json(409, {"error": str(exc)})
            return
        if parsed.path == "/api/connectors":
            from shelfguard.connectors import listing

            self._json(
                200,
                {
                    **listing(ROOT),
                    "data_dir": str(self.data_dir),
                    "max_upload_mb": 50,
                },
            )
            return
        if parsed.path == "/api/kpis":
            from shelfguard.kpis import kpi_report

            try:
                self._json(200, kpi_report(self.data_dir, self.results_path, scope))
            except (
                OSError,
                csv.Error,
                json.JSONDecodeError,
                KeyError,
                ValueError,
            ) as exc:
                self._json(
                    409, {"error": load_error(exc, self.data_dir, self.results_path)}
                )
            return
        if parsed.path == "/api/benchmark":
            path = ROOT / "research" / "benchmark.json"
            self._json(
                200,
                json.loads(path.read_text(encoding="utf-8")) if path.exists() else {},
            )
            return
        if parsed.path == "/api/rules":
            from shelfguard.rules_config import load_rules, version

            rules = load_rules(ROOT)
            self._json(200, {"rules": rules, "version": version(rules)})
            return
        try:
            loaded = _load(self.data_dir, self.results_path)
        except (OSError, csv.Error, json.JSONDecodeError, KeyError, ValueError) as exc:
            self._json(
                409, {"error": load_error(exc, self.data_dir, self.results_path)}
            )
            return
        if parsed.path == "/api/scope":
            self._json(200, scope_choices(loaded, self.data_dir))
            return
        if parsed.path == "/api/overview":
            payload = overview(loaded, scope)
            if self.results_path.exists():
                from datetime import datetime

                payload["results_at"] = datetime.fromtimestamp(
                    self.results_path.stat().st_mtime
                ).isoformat(sep=" ", timespec="seconds")
            self._json(200, payload)
            return
        if parsed.path == "/api/agreements":
            self._json(
                200,
                agreements_index(self.data_dir, scoped_rows(loaded, scope), scope),
            )
            return
        if parsed.path.startswith("/api/agreements/"):
            detail = agreement_detail(
                self.data_dir, loaded["rows"], parsed.path.rsplit("/", 1)[-1]
            )
            if detail is None:
                self._json(404, {"error": "not found"})
                return
            self._json(200, detail)
            return
        if parsed.path == "/api/pipeline":
            self._json(200, pipeline_spec())
            return
        if parsed.path == "/api/retailers":
            self._json(200, _retailer_names(self.data_dir))
            return
        if parsed.path == "/api/misses":
            self._json(200, {"score": STATE["score"], "misses": STATE["misses"]})
            return
        if parsed.path == "/api/deductions":
            self._json(
                200,
                filter_rows(scoped_rows(loaded, scope), parse_qs(parsed.query)),
            )
            return
        if parsed.path.startswith("/api/deductions/"):
            deduction_id = parsed.path.rsplit("/", 1)[-1]
            row = next(
                (
                    item
                    for item in loaded["rows"]
                    if item["deduction_id"] == deduction_id
                ),
                None,
            )
            if row is None:
                self._json(404, {"error": "not found"})
                return
            row = dict(row)  # the cached ledger stays as it was read
            try:
                row.update(trace(row, _facts(self.data_dir), _limit(loaded["meta"])))
            except (OSError, csv.Error, KeyError, ValueError) as exc:
                row["trace_error"] = str(exc)
            row["miss"] = next(
                (
                    item
                    for item in STATE["misses"]
                    if item["deduction_id"] == deduction_id
                ),
                None,
            )
            self._json(200, row)
            return
        self._send(404, b"not found", "text/plain; charset=utf-8")

    def _upload(self) -> None:
        """POST /api/upload: multipart files into a folder of their own, then the schema checks.

        Answers {ok, folder, checks, files, skipped, bytes}. A folder that fails a check
        is removed: nothing is run on it, and the page asks for the corrected files.
        """
        from email import policy
        from email.parser import BytesParser

        from shelfguard import upload

        ctype = self.headers.get("Content-Type") or ""
        length = int(self.headers.get("Content-Length") or "0")
        if not ctype.startswith("multipart/form-data"):
            self._json(400, {"error": "send the files as multipart/form-data"})
            return
        if (
            length > upload.MAX_BYTES + 1024 * 1024
        ):  # the files, plus room for the form's own lines
            self.close_connection = True
            self._json(
                413,
                {
                    "error": f"The upload is {length / 1024 / 1024:.1f} MB; the limit is 50 MB."
                },
            )
            return
        if JOB.lock.locked():
            self._json(409, {"error": "a run is going: upload when it has finished"})
            return
        body = self.rfile.read(length)
        message = BytesParser(policy=policy.HTTP).parsebytes(
            b"Content-Type: " + ctype.encode("latin-1") + b"\r\n\r\n" + body
        )
        files = [
            (str(part.get_filename()), part.get_payload(decode=True) or b"")
            for part in message.iter_parts()
            if part.get_filename()
        ]
        if not files:
            self._json(400, {"error": "no files in the upload"})
            return
        total = sum(len(data) for _, data in files)
        folder = upload.new_folder(ROOT)
        saved = upload.save_files(folder, files)
        checks = upload.check_folder(folder, total, fill_meta=True)
        ok = all(check.passed for check in checks)
        if ok:
            upload.prune(ROOT, keep=[Handler.data_dir, folder])
        else:
            shutil.rmtree(folder, ignore_errors=True)
        self._json(
            200,
            {
                "ok": ok,
                "folder": str(folder) if ok else None,
                "name": folder.name,
                "bytes": total,
                "checks": [check.as_dict() for check in checks],
                **saved,
            },
        )

    def _connectors(self, action: str, payload: dict) -> None:
        """POST /api/connectors/{save,delete,test}."""
        from shelfguard import connectors

        try:
            if action == "save":
                self._json(200, connectors.save(ROOT, payload))
            elif action == "delete":
                connectors.delete(ROOT, str(payload.get("id") or ""))
                self._json(200, {"deleted": payload.get("id")})
            elif action == "test":
                kind = str(payload.get("kind") or "")
                old = (
                    connectors.get(ROOT, str(payload["id"]))["properties"]
                    if payload.get("id")
                    else None
                )
                props = connectors.clean(kind, payload.get("properties") or {}, old)
                self._json(200, connectors.test(ROOT, kind, props))
            else:
                self._send(404, b"not found", "text/plain; charset=utf-8")
        except KeyError:
            self._json(404, {"error": "no such connector"})
        except ValueError as exc:
            self._json(400, {"error": str(exc)})

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path == "/api/upload":
            self._upload()
            return
        try:
            payload = self._body()
        except (json.JSONDecodeError, ValueError):
            self._json(400, {"error": "body must be json"})
            return
        if parsed.path == "/api/chat":
            from shelfguard.assistant import answer

            use_model = bool(payload.get("use_model")) and bool(_model_provider())
            try:
                chat_scope = from_payload(payload.get("scope"))
            except ValueError as exc:
                self._json(400, {"error": f"filter: {exc}"})
                return
            try:
                result = answer(
                    str(payload.get("question") or ""),
                    str(payload.get("mode") or "ask"),
                    self.data_dir,
                    self.results_path,
                    ROOT,
                    session=str(payload.get("session") or "desk")[:40],
                    model=_chat_model() if use_model else None,
                    scope=chat_scope,
                )
            except Exception as exc:  # the desk shows the error instead of hanging
                self._json(500, {"error": f"{type(exc).__name__}: {exc}"})
                return
            self._json(200, result)
            return
        if parsed.path.startswith("/api/connectors/"):
            self._connectors(parsed.path.rsplit("/", 1)[-1], payload)
            return
        if parsed.path == "/api/rules":
            from shelfguard.rules_config import set_rule, version

            try:
                rules = set_rule(
                    str(payload.get("key") or ""), payload.get("value"), ROOT
                )
            except (ValueError, KeyError, TypeError) as exc:
                self._json(400, {"error": str(exc)})
                return
            self._json(200, {"rules": rules, "version": version(rules)})
            return
        if parsed.path != "/api/run":
            self._send(404, b"not found", "text/plain; charset=utf-8")
            return
        try:
            config = _config(payload)
        except ValueError as exc:
            self._json(400, {"error": str(exc)})
            return
        if not JOB.lock.acquire(blocking=False):
            self._json(409, {"error": "a run is already going"})
            return
        # A run that uses the model is not repeated: when the run on screen had the same
        # data, settings, rules, code and models, it is reported as finished instead.
        # A database may have changed since the last run, so a run on one always runs
        fingerprint = (
            run_fingerprint(config)
            if config["use_model"] and config["source"] != "connector"
            else ""
        )
        last = (
            _already_finished(fingerprint)
            if fingerprint and not payload.get("force")
            else None
        )
        if last is not None:
            when = last["finished_at"].replace("T", " ")
            run = last.get("run") or {}
            JOB.state = "done"
            JOB.error = ""
            JOB.seed = config["seed"] if config["source"] == "generate" else None
            JOB.already = {
                "finished_at": last["finished_at"],
                "model": run.get("model"),
                "model_calls": run.get("model_calls", 0),
                "cost_usd": run.get("cost_usd", 0),
            }
            # The notice goes last: the job shows the log's last 40 lines.
            JOB.log = [
                *[
                    line
                    for line in last.get("log", [])
                    if not line.startswith(("Already finished", "Not run again"))
                ][-38:],
                f"Already finished at {when}: same data, settings, rules, code and models as the run on screen.",
                "Not run again, so no model tokens were used. Run anyway to repeat it: answers the model already gave come from the cache at $0.",
            ]
            STATE["config"] = config
            if run:
                STATE["run"] = run
            Handler.data_dir = Path(last["data_dir"])
            JOB.lock.release()
            self._json(200, JOB.snapshot())
            return
        config["_fingerprint"] = fingerprint
        JOB.state = "generating" if config["source"] == "generate" else "running"
        JOB.log = ["Starting the run."]
        JOB.already = None
        JOB.error = ""
        JOB.seed = config["seed"] if config["source"] == "generate" else None
        threading.Thread(target=_run_job, args=(config,), daemon=True).start()
        self._json(202, JOB.snapshot())


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve the ShelfGuard desk")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data" / "out")
    parser.add_argument(
        "--results", type=Path, default=ROOT / "research" / "results.json"
    )
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="the address to listen on; 0.0.0.0 on a server behind a proxy",
    )
    parser.add_argument(
        "--ui",
        type=Path,
        default=None,
        help="serve the built app from this folder (frontend/roizor-studio/dist)",
    )
    args = parser.parse_args()
    if args.ui is not None:
        ui = args.ui.resolve()
        if not (ui / "index.html").is_file():
            parser.error(
                f"{ui} has no index.html: build the app first (npx vite build)"
            )
        Handler.ui_dir = ui
    Handler.data_dir = args.data_dir.resolve()
    Handler.results_path = args.results.resolve()
    # With a model in .env the desk starts with it on; the switch on the Run page turns it off.
    DEFAULTS["use_model"] = bool(_model_provider())
    # Started on a real data folder (not the demo one): runs use that folder by default.
    if (
        Handler.data_dir != DEMO_DATA.resolve()
        and (Handler.data_dir / "deductions.csv").is_file()
    ):
        DEFAULTS["source"] = "folder"
        DEFAULTS["folder"] = str(Handler.data_dir)
    STATE["config"] = dict(DEFAULTS)
    labels = _model_labels()
    if labels["default"]:
        print(
            "Models: " + ", ".join(f"{task}={label}" for task, label in labels.items())
        )
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"ShelfGuard desk  http://{args.host}:{args.port}")
    if Handler.ui_dir is not None:
        print(f"Serving the app from {Handler.ui_dir}")
    print(f"Reading {args.data_dir} and {args.results}")
    server.serve_forever()


if __name__ == "__main__":
    main()
