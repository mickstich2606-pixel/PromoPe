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
import json
import os
import sys
import threading
from collections import defaultdict
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from shelfguard.agreements import load_agreements  # noqa: E402
from shelfguard.csvdata import load_deductions, load_visits, read_rows  # noqa: E402
from shelfguard.matching import extract_codes  # noqa: E402
from shelfguard.notes import store_complies, strip_injection  # noqa: E402

PAGE = Path(__file__).with_name("index.html")
LOGO = Path(__file__).with_name("logo-roizor.svg")
USECASE = ROOT / "usecase" / "usecase.yaml"
DEMO_DATA = ROOT / "data" / "demo"
STATEMENT_LIMIT = 200_000

DEFAULTS: dict[str, Any] = {
    "source": "generate",
    "seed": 42,
    "folder": "",
    "match_method": "normalized",
    "guard_references": True,
    "auto_file_limit_inr": None,
    "method": "agent",
    "agent_case_cap": 12,
    "agent_step_cap": 6,
    "use_model": False,
}

REASON_TITLES = {
    "wrong_stores": "Wrong shop",
    "duplicate": "Charged twice",
    "outside_dates": "Outside the dates",
    "below_compliance": "Offer not kept",
    "over_fee": "Took too much",
}
TAG_TITLES = {
    "amended": "Deal changed by an amendment",
    "duplicate": "Same month charged twice",
    "missing_visits": "Too few shops visited",
    "notes_contradict": "Rep note contradicts the checkbox",
    "two_promotions": "One bill, two deals",
}


def _cases() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = [
        {"key": "", "group": "", "title": "All lines", "test": lambda row: True}
    ]
    for reason, title in REASON_TITLES.items():
        cases.append(
            {
                "key": f"filed_{reason}",
                "group": "Filed automatically",
                "title": title,
                "test": lambda row, r=reason: row["reason"] == r
                and row["route"] == "auto_filed",
            }
        )
    for reason, title in REASON_TITLES.items():
        cases.append(
            {
                "key": f"analyst_{reason}",
                "group": "Needs a person",
                "title": f"{title}, over the limit",
                "test": lambda row, r=reason: row["reason"] == r
                and row["route"] == "analyst",
            }
        )
    cases += [
        {
            "key": "insufficient",
            "group": "Needs a person",
            "title": "Too few visits",
            "test": lambda row: row["finding"] == "insufficient_evidence",
        },
        {
            "key": "no_agreement",
            "group": "Needs a person",
            "title": "No such deal",
            "test": lambda row: row["finding"] == "no_agreement",
        },
        {
            "key": "valid",
            "group": "Left alone",
            "title": "Earned",
            "test": lambda row: row["finding"] == "valid",
        },
        {
            "key": "two_deals",
            "group": "Tricky notes",
            "title": "One bill, two deals",
            "test": lambda row: len(row["agreement_ids"]) == 2,
        },
        {
            "key": "named",
            "group": "Tricky notes",
            "title": "Deal named in the note",
            "test": lambda row: row["matched_by"] == "named",
        },
        {
            "key": "structural",
            "group": "Tricky notes",
            "title": "Matched by shops and month",
            "test": lambda row: row["matched_by"] == "structural",
        },
        {
            "key": "injection",
            "group": "Tricky notes",
            "title": "Note tried to steer the match",
            "test": lambda row: row["injection"],
        },
    ]
    return cases


CASES = _cases()


def inr(amount: int) -> str:
    sign = "-" if amount < 0 else ""
    digits = str(abs(int(amount)))
    if len(digits) <= 3:
        return sign + digits
    head, tail = digits[:-3], digits[-3:]
    groups: list[str] = []
    while head:
        groups.append(head[-2:])
        head = head[:-2]
    return sign + ",".join(reversed(groups)) + "," + tail


def explain(row: dict) -> str:
    deals = ", ".join(row["agreement_ids"]) or "no agreement"
    money = inr(row["disputable_amount"])
    taken = inr(row["amount"])
    reason = row["reason"] or row["finding"]
    if row["finding"] == "valid":
        return f"{row['deduction_id']} took ₹{taken} for {deals}. The shops earned it, so nothing is filed."
    if row["finding"] == "no_agreement":
        return f"{row['deduction_id']} names a deal this retailer does not have, or no deal covers its shops and month. A person has to look. Nothing is disputed yet."
    if row["finding"] == "insufficient_evidence":
        return f"{row['deduction_id']} matches {deals}, but fewer than half the shops were visited that month. A person has to look."
    if reason == "duplicate":
        return f"{row['deduction_id']} charges {deals} again for the same month. The whole ₹{money} can be disputed."
    if reason == "outside_dates":
        return f"{row['deduction_id']} is a month that {deals} does not cover, after amendments. The whole ₹{money} can be disputed."
    if reason == "wrong_stores":
        return f"{row['deduction_id']} cites a shop that is not on {deals}. The whole ₹{money} can be disputed."
    if reason == "below_compliance":
        return f"{row['deduction_id']} matches {deals}, and too few shops kept the promise. The whole ₹{money} can be disputed."
    if reason == "over_fee":
        return f"{row['deduction_id']} matches {deals}. The retailer took ₹{taken}. Only the extra ₹{money} was not earned."
    return f"{row['deduction_id']} is {reason}."


class Job:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.state = "idle"
        self.log: list[str] = []
        self.error = ""
        self.seed: int | None = None

    def snapshot(self) -> dict:
        return {
            "state": self.state,
            "log": self.log[-40:],
            "error": self.error,
            "seed": self.seed,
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
        {item.deduction_id: item for item in load_deductions(data_dir / "deductions.csv")}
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


def _load(data_dir: Path, results_path: Path) -> dict:
    meta_path = data_dir / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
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
            "disputable_amount": int(record.get("disputable_amount") or 0),
            "route": record.get("route") or "",
            "evidence": record.get("evidence") or [],
            "retailer_id": source.get("retailer_id", ""),
            "invoice_id": source.get("invoice_id", ""),
            "date": source.get("date", ""),
            "period_start": source.get("period_start", ""),
            "period_end": source.get("period_end", ""),
            "amount": int(source.get("amount") or 0),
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

    titles = [
        "Find the deal",
        "Not charged before",
        "Month inside the deal",
        "Shops on the deal",
        "Enough shops visited",
        "Promise kept",
        "Fee not exceeded",
    ]
    checks = []
    for index, title in enumerate(titles):
        if index < decided_at:
            status = "pass"
        elif index == decided_at:
            status = "partial" if row["reason"] == "over_fee" else "fail"
        else:
            status = "skip"
        checks.append(
            {
                "title": title,
                "status": status,
                "detail": details[index] if status != "skip" else "Not checked. An earlier rule already decided.",
            }
        )

    if row["route"] == "none":
        route_text = "Earned, so nothing is filed."
    elif row["finding"] in ("no_agreement", "insufficient_evidence"):
        route_text = "Always goes to a person. The rules cannot decide it from the data."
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
    STATE["scored_for"] = str(Handler.data_dir)


# ---------- runs ----------


def _config(payload: dict) -> dict[str, Any]:
    config = dict(DEFAULTS)
    config.update({key: payload[key] for key in DEFAULTS if key in payload})
    if config["source"] not in ("generate", "folder"):
        raise ValueError("source must be generate or folder")
    try:
        config["seed"] = int(config["seed"])
    except (TypeError, ValueError):
        raise ValueError("seed must be a whole number") from None
    if not 0 <= config["seed"] <= 1_000_000:
        raise ValueError("seed must be from 0 to 1000000")
    if config["source"] == "folder":
        folder = Path(str(config["folder"]).strip()).expanduser()
        if not folder.is_absolute():
            folder = ROOT / folder
        if not (folder / "deductions.csv").exists():
            raise ValueError(f"{folder} has no deductions.csv")
        config["folder"] = str(folder.resolve())
    if config["match_method"] not in ("normalized", "literal", "fuzzy"):
        raise ValueError("match method must be normalized, literal, or fuzzy")
    if config["method"] not in ("agent", "rules"):
        raise ValueError("proof method must be agent or rules")
    limit = config["auto_file_limit_inr"]
    if limit in ("", None):
        config["auto_file_limit_inr"] = None
    else:
        try:
            config["auto_file_limit_inr"] = int(limit)
        except (TypeError, ValueError):
            raise ValueError("the filing limit must be a whole number of rupees") from None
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
    config["use_model"] = bool(config["use_model"])
    if config["use_model"] and not _model_provider():
        raise ValueError("no model in .env; start the desk with make ui so .env is loaded")
    return config


def _model_provider() -> str:
    provider = os.environ.get("MODEL_PROVIDER", "").strip().lower()
    return "" if provider in ("", "none", "offline") else provider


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
        else:
            data_dir = Path(config["folder"])
            JOB.log.append(f"Using the data in {data_dir}.")
        model = None
        if config["use_model"]:
            from contract.model import make_model

            model = make_model()
            JOB.log.append(f"Model on: agent rechecks at most {config['agent_case_cap']} lines.")
        JOB.state = "running"
        JOB.log.append("Running every block. This is a dry run, so the outbox stays empty.")
        from usecase.run import run_usecase

        proof: dict[str, Any] = {
            "method": config["method"],
            "agent_case_cap": config["agent_case_cap"],
            "agent_step_cap": config["agent_step_cap"],
        }
        if config["auto_file_limit_inr"] is not None:
            proof["auto_file_limit_inr"] = config["auto_file_limit_inr"]
        run = run_usecase(
            USECASE,
            data_dir=data_dir,
            dry_run=True,
            model=model,
            unattended=True,
            results_out=Handler.results_path,
            overrides={
                "matched": {
                    "match_method": config["match_method"],
                    "guard_references": config["guard_references"],
                },
                "proof": proof,
            },
            log=lambda line: JOB.log.append(line),
        )
        record = run.record
        STATE["config"] = config
        STATE["run"] = {
            "status": record.status,
            "error": record.error,
            "model": record.model,
            "model_calls": record.total_model_calls,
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
        Handler.data_dir = data_dir
        _refresh_score()
        JOB.state = "done"
        scored = STATE["score"]
        if scored is None:
            JOB.log.append("Done. No answer key in this folder, so the run is not scored.")
        else:
            JOB.log.append(
                f"Done. {'PASS' if scored['passed'] else 'FAIL'}; {len(STATE['misses'])} lines differ from the key."
            )
    except Exception as exc:
        JOB.state = "error"
        JOB.error = str(exc)
        JOB.log.append(str(exc))
    finally:
        JOB.lock.release()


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


def overview(loaded: dict) -> dict:
    rows = loaded["rows"]
    meta = loaded["meta"]
    data_dir = Handler.data_dir
    if STATE["scored_for"] != str(data_dir):
        _refresh_score()
    filed = [row for row in rows if row["route"] == "auto_filed"]
    missed = {item["deduction_id"] for item in STATE["misses"]}
    cases = []
    for case in CASES:
        hits = [row for row in rows if case["test"](row)]
        cases.append(
            {
                "key": case["key"],
                "group": case["group"],
                "title": case["title"],
                "count": len(hits),
                "example": hits[0]["deduction_id"] if hits else None,
            }
        )
    for tag, ids in sorted(_key_tags(data_dir).items()):
        cases.append(
            {
                "key": f"tag_{tag}",
                "group": "Planted traps (answer key)",
                "title": TAG_TITLES.get(tag, tag),
                "count": len(ids),
                "example": ids[0] if ids else None,
            }
        )
    if STATE["score"] is not None:
        cases.append(
            {
                "key": "missed",
                "group": "Score",
                "title": "Got wrong",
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
            "missed": row["deduction_id"] in missed,
        }
        for row in chosen
    ]


class Handler(BaseHTTPRequestHandler):
    data_dir: Path
    results_path: Path

    def log_message(self, fmt: str, *args) -> None:
        return

    def _send(self, code: int, body: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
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

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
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
                    "data_dir": _relative(Handler.data_dir),
                    "demo_data": _relative(DEMO_DATA),
                },
            )
            return
        try:
            loaded = _load(self.data_dir, self.results_path)
        except (OSError, csv.Error, json.JSONDecodeError, KeyError, ValueError):
            self._json(409, {"error": "data is being rewritten"})
            return
        if parsed.path == "/api/overview":
            self._json(200, overview(loaded))
            return
        if parsed.path == "/api/misses":
            self._json(200, {"score": STATE["score"], "misses": STATE["misses"]})
            return
        if parsed.path == "/api/deductions":
            self._json(200, filter_rows(loaded["rows"], parse_qs(parsed.query)))
            return
        if parsed.path.startswith("/api/deductions/"):
            deduction_id = parsed.path.rsplit("/", 1)[-1]
            row = next(
                (item for item in loaded["rows"] if item["deduction_id"] == deduction_id),
                None,
            )
            if row is None:
                self._json(404, {"error": "not found"})
                return
            try:
                row.update(trace(row, _facts(self.data_dir), _limit(loaded["meta"])))
            except (OSError, csv.Error, KeyError, ValueError) as exc:
                row["trace_error"] = str(exc)
            row["miss"] = next(
                (item for item in STATE["misses"] if item["deduction_id"] == deduction_id),
                None,
            )
            self._json(200, row)
            return
        self._send(404, b"not found", "text/plain; charset=utf-8")

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        try:
            payload = self._body()
        except (json.JSONDecodeError, ValueError):
            self._json(400, {"error": "body must be json"})
            return
        if parsed.path == "/api/chat":
            from shelfguard.ask import answer
            from shelfguard.quality import ensure_samples

            ensure_samples(self.data_dir)
            result = answer(
                str(payload.get("question") or ""),
                str(payload.get("mode") or "ask"),
                self.data_dir,
                self.results_path,
                ROOT,
            )
            self._json(200, result)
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
        JOB.state = "generating" if config["source"] == "generate" else "running"
        JOB.log = ["Starting the run."]
        JOB.error = ""
        JOB.seed = config["seed"] if config["source"] == "generate" else None
        threading.Thread(target=_run_job, args=(config,), daemon=True).start()
        self._json(202, JOB.snapshot())


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve the ShelfGuard desk")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data" / "out")
    parser.add_argument("--results", type=Path, default=ROOT / "research" / "results.json")
    parser.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8765")))
    args = parser.parse_args()
    Handler.data_dir = args.data_dir.resolve()
    Handler.results_path = args.results.resolve()
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"ShelfGuard desk  http://{args.host}:{args.port}")
    print(f"Reading {args.data_dir} and {args.results}")
    server.serve_forever()


if __name__ == "__main__":
    main()
