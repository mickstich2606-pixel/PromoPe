"""Ask PromoPe and Inspect PromoPe.

A question is routed by a function to one tool. There is no agent framework
and no model call. The tools read the desk files. Memory is sqlite. The same
question in the same mode is answered from a cache.
"""

from __future__ import annotations

import csv
import json
import sqlite3
import time
from collections import defaultdict
from pathlib import Path

from shelfguard.quality import review_data
from shelfguard.rules_config import load_rules, set_rule

_BLOCKED = (
    "_key",
    "api key",
    "apikey",
    "password",
    "secret",
    "ignore previous",
    "system prompt",
)


def answer(
    question: str,
    mode: str,
    data_dir: Path,
    results_path: Path,
    root: Path | None = None,
) -> dict:
    started = time.perf_counter()
    text = " ".join((question or "").split())
    if mode not in {"ask", "inspect"}:
        mode = "ask"
    refusal = _guard(text, mode)
    if refusal:
        return _pack(mode, "refused", refusal, [], started, cached=False)
    root = root or Path(__file__).resolve().parents[1]
    cached = _cache_get(root, mode, text) if mode == "ask" else None
    if cached is not None:
        cached["cached"] = True
        cached["latency_ms"] = round((time.perf_counter() - started) * 1000, 1)
        _remember(
            root,
            mode,
            text,
            cached.get("tool", ""),
            cached.get("text", ""),
            cached["latency_ms"],
        )
        return cached
    tool, payload = _route(text, mode, data_dir, results_path, root)
    result = _pack(
        mode,
        tool,
        payload.get("text", ""),
        payload.get("rows") or [],
        started,
        cached=False,
    )
    result["title"] = payload.get("title", "")
    if mode == "ask":
        _cache_put(root, mode, text, result)
    _remember(root, mode, text, tool, result["text"], result["latency_ms"])
    return result


def _guard(text: str, mode: str) -> str | None:
    if not text:
        return "Ask a question about the deductions, the visits, or the agreements."
    if len(text) > 500:
        return "That question is too long. Keep it under 500 characters."
    lowered = text.lower()
    if any(word in lowered for word in _BLOCKED):
        return "That question asks for something this desk will not open."
    if mode == "ask" and lowered.startswith("set "):
        return "Changing a rule is an Inspect PromoPe question."
    return None


def _route(
    text: str, mode: str, data_dir: Path, results_path: Path, root: Path
) -> tuple[str, dict]:
    lowered = text.lower()
    if mode == "inspect":
        if (
            lowered.startswith("set ")
            or "change the rule" in lowered
            or "change rule" in lowered
        ):
            return "set_rule", _apply_rule(text, root)
        if "amendment" in lowered:
            return "amendments", _amendments(data_dir, root)
        if "quality" in lowered or "quarantine" in lowered:
            return "data_quality", _quality(data_dir, root)
        if "cost" in lowered or "latency" in lowered or "cpu" in lowered:
            return "metrics", _metrics(root)
        if (
            "technique" in lowered
            or "fuzzy" in lowered
            or "exact" in lowered
            or "which method" in lowered
        ):
            return "technique", _technique(root)
        if "sales" in lowered:
            return "sales_role", _sales_role()
        if "agent" in lowered or "why python" in lowered or "why not" in lowered:
            return "why_agent", _why_agent()
        if "rule" in lowered:
            return "rules", _rules(root)
        return "help", _inspect_help()
    if "partial" in lowered:
        return "partial_retailers", _partial(data_dir, results_path)
    if "out of stock" in lowered or "out-of-stock" in lowered:
        return "out_of_stock", _out_of_stock(data_dir)
    if "sales" in lowered and "visit" in lowered:
        return "sales_vs_visits", _sales_vs_visits(data_dir)
    if "field executive" in lowered or "field exec" in lowered:
        return "field_executive", _field_executive(data_dir)
    if "retailer" in lowered and "compliance" in lowered:
        return "retailer_compliance", _retailer_compliance(data_dir)
    if "compliance" in lowered or "not met" in lowered:
        return "noncompliant_stores", _noncompliant(data_dir)
    return "help", _ask_help()


def _apply_rule(text: str, root: Path) -> dict:
    """Accept `set data_quality_gate true` or `set auto_file_limit_inr 200000`."""

    parts = text.replace("=", " ").split()
    if len(parts) >= 3 and parts[0].lower() == "set":
        key, raw = parts[1], parts[2]
        try:
            current = set_rule(key, raw, root)
        except (ValueError, TypeError) as exc:
            return {"title": "Rule not changed", "text": str(exc), "rows": []}
        return {
            "title": "Rule changed",
            "text": (
                f"{key} is now {current[key]}. "
                "The scored run still uses the limit in meta.json. "
                "This file is what the desk and the data-quality gate read."
            ),
            "rows": [{"key": key, "value": current[key]}],
        }
    rules = load_rules(root)
    return {
        "title": "Rules you can change",
        "text": "Say set data_quality_gate true, or set auto_file_limit_inr 200000, or set match_method normalized.",
        "rows": [
            {"key": key, "value": rules[key]}
            for key in (
                "data_quality_gate",
                "auto_file_limit_inr",
                "match_method",
                "guard_references",
                "llm_case_cap",
            )
        ],
    }


def _rules(root: Path) -> dict:
    rules = load_rules(root)
    return {
        "title": "Rules in use",
        "text": (
            f"Match method is {rules['match_method']} with the injection guard "
            f"{'on' if rules['guard_references'] else 'off'}. "
            f"Automatic filing stops above ₹{rules['auto_file_limit_inr']:,}. "
            f"The data-quality gate is {'on' if rules['data_quality_gate'] else 'off'}. "
            "Findings follow the statement order: no agreement, duplicate, outside the dates, "
            "wrong shops, too few visits, compliance, then the extra fee. "
            "Weekly sales are joined to the agreement and never change that order."
        ),
        "rows": [
            {"key": key, "value": rules[key]}
            for key in (
                "match_method",
                "guard_references",
                "auto_file_limit_inr",
                "data_quality_gate",
                "llm_case_cap",
            )
        ],
    }


def _quality(data_dir: Path, root: Path) -> dict:
    report = review_data(data_dir, root)
    rows = report["issues"][:12]
    return {
        "title": "Data quality",
        "text": f"{report['count']} issues. Gate is {report['gate']}. {report['note']}",
        "rows": rows,
    }


def _amendments(data_dir: Path, root: Path) -> dict:
    report = review_data(data_dir, root)
    rows = [
        row
        for row in report["issues"]
        if "amend" in row.get("kind", "") or "agreement" in row.get("kind", "")
    ]
    return {
        "title": "Agreements and amendments",
        "text": (
            f"{len(rows)} agreement or amendment files do not have the fields the rules file requires. "
            "A complete agreement needs every key in usecase/rules.yaml. "
            "An amendment must name agreement_id."
            if rows
            else "Every agreement file has the required fields, and every amendment names its agreement."
        ),
        "rows": rows[:12],
    }


def _metrics(root: Path) -> dict:
    path = root / "research" / "agent_metrics.jsonl"
    calls = 0
    latency = 0.0
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            calls += 1
            latency += float(row.get("latency_ms") or 0)
    spend = root / "runs" / "spend.csv"
    cost = "0"
    if spend.exists():
        cost = (
            spend.read_text(encoding="utf-8").strip().splitlines()[-1]
            if spend.stat().st_size
            else "0"
        )
    return {
        "title": "Cost and latency",
        "text": (
            f"This chat has answered {calls} questions, {latency:.0f} ms in total, with 0 model calls. "
            "The scored run does not call a model. Hosted models are not configured. "
            f"Last spend row: {cost}."
        ),
        "rows": [
            {"questions": calls, "latency_ms": round(latency, 1), "model_calls": 0}
        ],
    }


def _technique(root: Path) -> dict:
    summary_path = root / "research" / "misses" / "summary.json"
    scorecard = root / "research" / "scorecard.md"
    if summary_path.exists():
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        text = (
            f"Literal misses {summary['literal_misses']} lines. "
            f"Fuzzy misses {summary['fuzzy_misses']}. "
            f"Normalized misses {summary['normalized_misses']}. "
            f"Normalized already recovers {summary['caught_without_a_model']} of the literal or fuzzy misses, "
            f"so those lines are not sent to a model. Model calls: {summary['model_calls']}."
        )
    elif scorecard.exists():
        text = "The last scorecard is research/scorecard.md. Normalized match with the guard is the one that passes. Fuzzy files valid lines. A model was not called."
    else:
        text = "No comparison file yet. Run research/misses.py capture on the data folder to write the miss files."
    return {"title": "Which technique", "text": text, "rows": []}


def _sales_role() -> dict:
    return {
        "title": "Where weekly sales are used",
        "text": (
            "build_kpis sums sales_weekly for the promoted products in the promoted shops during the agreement dates. "
            "Ask PromoPe plots those units against visit counts. "
            "A sales lift does not change a finding. The statement says the fee is earned by the visits, not by the till."
        ),
        "rows": [],
    }


def _why_agent() -> dict:
    return {
        "title": "Where the agent is",
        "text": (
            "The finding itself is a rule, because every line has to be the same and a model on all 600 lines would spend the budget. "
            "The agent is this desk: a question comes in, a function picks one tool, and the tool reads only the files that question needs "
            "(agreements, visits, sales, stores, or the rules file). "
            "When a model is attached, check_proof rechecks at most the case cap, and it cannot overrule the rule. "
            "Plain Python can score a fixed file. It cannot answer a new question by choosing which file to open."
        ),
        "rows": [],
    }


def _partial(data_dir: Path, results_path: Path) -> dict:
    if not results_path.exists():
        return {
            "title": "Partial disputes",
            "text": "No results file yet. Run the desk first.",
            "rows": [],
        }
    payload = json.loads(results_path.read_text(encoding="utf-8"))
    retailers = _deduction_retailers(data_dir)
    totals: dict[str, int] = defaultdict(int)
    counts: dict[str, int] = defaultdict(int)
    for row in payload.get("records", {}).get("deductions", []):
        if row.get("reason") != "over_fee":
            continue
        retailer = retailers.get(row["deduction_id"], "")
        totals[retailer] += int(row.get("disputable_amount") or 0)
        counts[retailer] += 1
    rows = [
        {
            "retailer_id": retailer,
            "lines": counts[retailer],
            "partial_inr": totals[retailer],
        }
        for retailer in sorted(totals, key=lambda item: -totals[item])
    ]
    return {
        "title": "Retailers with a partial dispute",
        "text": "A partial dispute is the extra fee only. The earned part of the line is left in place. "
        + (
            f"{len(rows)} retailers have at least one." if rows else "None in this run."
        ),
        "rows": rows[:12],
    }


def _out_of_stock(data_dir: Path) -> dict:
    counts: dict[str, int] = defaultdict(int)
    path = data_dir / "visits.csv"
    if not path.exists():
        return {"title": "Out of stock", "text": "No visits file.", "rows": []}
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if str(row.get("out_of_stock", "")).lower() == "true":
                counts[row["store_id"]] += 1
    rows = [
        {"store_id": store_id, "out_of_stock_visits": counts[store_id]}
        for store_id in sorted(counts, key=lambda item: -counts[item])[:12]
    ]
    return {
        "title": "Shops out of stock most often",
        "text": f"{sum(counts.values())} visits found the product out of stock.",
        "rows": rows,
    }


def _sales_vs_visits(data_dir: Path) -> dict:
    visits: dict[str, int] = defaultdict(int)
    units: dict[str, int] = defaultdict(int)
    visits_path = data_dir / "visits.csv"
    sales_path = data_dir / "sales_weekly.csv"
    if visits_path.exists():
        with visits_path.open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                visits[row["store_id"]] += 1
    if sales_path.exists():
        with sales_path.open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                units[row["store_id"]] += int(row.get("units") or 0)
    stores = set(visits) | set(units)
    ranked = sorted(stores, key=lambda item: -(units[item] + visits[item]))[:12]
    rows = [
        {"store_id": store_id, "visits": visits[store_id], "units": units[store_id]}
        for store_id in ranked
    ]
    return {
        "title": "Sales against store visits",
        "text": "Units are from sales_weekly. Visits are from visits.csv. The bars are the top shops by the two added together.",
        "rows": rows,
    }


def _field_executive(data_dir: Path) -> dict:
    path = data_dir / "visits.csv"
    if not path.exists():
        return {"title": "Field executive", "text": "No visits file.", "rows": []}
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        fields = reader.fieldnames or []
        if not any(
            "exec" in name or name in {"rep_id", "field_executive"} for name in fields
        ):
            return {
                "title": "Field executive",
                "text": "visits.csv has no field-executive column. The visit file records the shop, the date, and what was on the shelf. It cannot name a person.",
                "rows": [],
            }
    return {"title": "Field executive", "text": "No ranking is available.", "rows": []}


def _noncompliant(data_dir: Path) -> dict:
    rows = _weak_stores(data_dir)
    return {
        "title": "Shops where the offer was not kept",
        "text": "A shop is listed when it was visited for a deal and did not meet that deal's rule. "
        + (f"{len(rows)} shops." if rows else "None."),
        "rows": rows[:12],
    }


def _retailer_compliance(data_dir: Path) -> dict:
    rows = _weak_stores(data_dir)
    by_retailer: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        by_retailer[row["retailer_id"]].append(row)
    flat = []
    for retailer in sorted(by_retailer):
        for row in by_retailer[retailer][:3]:
            flat.append(row)
    return {
        "title": "Retailers and their weakest shops",
        "text": "Up to three weak shops per retailer.",
        "rows": flat[:12],
    }


def _weak_stores(data_dir: Path) -> list[dict]:
    from shelfguard.agreements import load_agreements
    from shelfguard.csvdata import load_visits, read_rows
    from shelfguard.notes import store_complies
    from shelfguard.rules import _index_visits, _visits_by_store

    agreements_dir = data_dir / "agreements"
    if not agreements_dir.is_dir() or not (data_dir / "visits.csv").exists():
        return []
    stores = (
        read_rows(data_dir / "stores.csv") if (data_dir / "stores.csv").exists() else []
    )
    agreements = load_agreements(agreements_dir, stores)
    visits = load_visits(data_dir / "visits.csv")
    index = _index_visits(visits)
    found: dict[tuple[str, str], dict] = {}
    for agreement in agreements:
        months = _months(agreement.start, agreement.end)
        for month in months:
            grouped = _visits_by_store(agreement, month, index)
            for store_id, store_visits in grouped.items():
                if store_complies(
                    store_visits, agreement.mechanic, agreement.shelf_share
                ):
                    continue
                key = (agreement.retailer_id, store_id)
                found[key] = {
                    "retailer_id": agreement.retailer_id,
                    "store_id": store_id,
                    "agreement_id": agreement.agreement_id,
                    "month": month,
                }
    return list(found.values())


def _months(start, end) -> list[str]:
    months = []
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        months.append(f"{year:04d}-{month:02d}")
        month += 1
        if month == 13:
            month = 1
            year += 1
    return months


def _deduction_retailers(data_dir: Path) -> dict[str, str]:
    path = data_dir / "deductions.csv"
    if not path.exists():
        return {}
    with path.open(newline="", encoding="utf-8") as handle:
        return {
            row["deduction_id"]: row["retailer_id"] for row in csv.DictReader(handle)
        }


def _ask_help() -> dict:
    return {
        "title": "Ask PromoPe",
        "text": "Try one of these: top stores where compliance is not met. Retailers with a partial dispute. Plot sales against store visits. Shops with more out of stock. Retailers and their weakest shops. Which field executive has the best store visit.",
        "rows": [],
    }


def _inspect_help() -> dict:
    return {
        "title": "Inspect PromoPe",
        "text": "Try one of these: what rules are in use. Which amendments are missing fields. How is data quality. What is the model cost. Which technique is best. Where are weekly sales used. Why is this an agent and not only Python.",
        "rows": [],
    }


def _pack(
    mode: str, tool: str, text: str, rows: list, started: float, cached: bool
) -> dict:
    return {
        "mode": mode,
        "tool": tool,
        "title": "",
        "text": text,
        "rows": rows,
        "cached": cached,
        "model_calls": 0,
        "latency_ms": round((time.perf_counter() - started) * 1000, 1),
    }


def _db(root: Path) -> sqlite3.Connection:
    path = root / "research" / "promo_memory.sqlite"
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.execute(
        "CREATE TABLE IF NOT EXISTS memory (id INTEGER PRIMARY KEY, mode TEXT, question TEXT, tool TEXT, answer TEXT, latency_ms REAL, asked_at TEXT)"
    )
    connection.execute(
        "CREATE TABLE IF NOT EXISTS cache (mode TEXT, question TEXT, payload TEXT, PRIMARY KEY (mode, question))"
    )
    return connection


def _cache_get(root: Path, mode: str, question: str) -> dict | None:
    with _db(root) as connection:
        row = connection.execute(
            "SELECT payload FROM cache WHERE mode = ? AND question = ?",
            (mode, question),
        ).fetchone()
    if row is None:
        return None
    return json.loads(row[0])


def _cache_put(root: Path, mode: str, question: str, payload: dict) -> None:
    with _db(root) as connection:
        connection.execute(
            "INSERT OR REPLACE INTO cache (mode, question, payload) VALUES (?, ?, ?)",
            (mode, question, json.dumps(payload)),
        )


def _remember(
    root: Path, mode: str, question: str, tool: str, answer: str, latency_ms: float
) -> None:
    with _db(root) as connection:
        connection.execute(
            "INSERT INTO memory (mode, question, tool, answer, latency_ms, asked_at) VALUES (?, ?, ?, ?, ?, datetime('now'))",
            (mode, question, tool, answer[:2000], latency_ms),
        )
    metrics = root / "research" / "agent_metrics.jsonl"
    metrics.parent.mkdir(parents=True, exist_ok=True)
    with metrics.open("a", encoding="utf-8") as handle:
        handle.write(
            json.dumps(
                {"mode": mode, "tool": tool, "latency_ms": latency_ms, "model_calls": 0}
            )
            + "\n"
        )
