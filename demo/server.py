"""Local ShelfGuard desk. Reads data/out and research/results.json on every request.

    uv run python demo/server.py
    open http://127.0.0.1:8765
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import threading
from collections import defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
PAGE = Path(__file__).with_name("index.html")
LOGO = Path(__file__).with_name("logo-roizor.svg")

CASES = [
    ("wrong_stores_filed", "Wrong shop, filed", lambda row: row["reason"] == "wrong_stores" and row["route"] == "auto_filed"),
    ("wrong_stores_analyst", "Wrong shop, over the limit", lambda row: row["reason"] == "wrong_stores" and row["route"] == "analyst"),
    ("duplicate", "Charged twice", lambda row: row["reason"] == "duplicate"),
    ("outside_dates", "Month outside the deal", lambda row: row["reason"] == "outside_dates"),
    ("insufficient", "Nobody visited", lambda row: row["finding"] == "insufficient_evidence"),
    ("compliance", "Offer price missing", lambda row: row["reason"] == "below_compliance"),
    ("two_extra", "Two deals, took too much", lambda row: len(row["agreement_ids"]) == 2 and row["reason"] == "over_fee"),
    ("two_earned", "Two deals, earned", lambda row: len(row["agreement_ids"]) == 2 and row["finding"] == "valid"),
    ("over_fee_analyst", "Extra fee, over the limit", lambda row: row["reason"] == "over_fee" and row["route"] == "analyst"),
    ("no_agreement", "No such deal", lambda row: row["finding"] == "no_agreement"),
    ("valid", "Earned, left alone", lambda row: row["finding"] == "valid" and len(row["agreement_ids"]) == 1),
]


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
        return f"{row['deduction_id']} names a deal this retailer does not have. A person has to look. Nothing is disputed yet."
    if row["finding"] == "insufficient_evidence":
        return f"{row['deduction_id']} matches {deals}, but fewer than half the shops were visited. A person has to look."
    if reason == "duplicate":
        return f"{row['deduction_id']} charges {deals} again for the same month. The whole ₹{money} can be disputed."
    if reason == "outside_dates":
        return f"{row['deduction_id']} is a month that {deals} does not cover, after amendments. The whole ₹{money} can be disputed."
    if reason == "wrong_stores":
        return f"{row['deduction_id']} cites a shop that is not on {deals}. The whole ₹{money} can be disputed."
    if reason == "below_compliance":
        return f"{row['deduction_id']} matches {deals}, and the shops did not keep the promise. The whole ₹{money} can be disputed."
    if reason == "over_fee":
        return f"{row['deduction_id']} matches {deals}. The retailer took ₹{taken}. Only the extra ₹{money} was not earned."
    return f"{row['deduction_id']} is {reason}."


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
    rows = []
    for record in records:
        source = deductions.get(record["deduction_id"], {})
        row = {
            "deduction_id": record["deduction_id"],
            "agreement_ids": list(record.get("agreement_ids") or []),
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
            "reference_text": source.get("reference_text", ""),
        }
        row["story"] = explain(row)
        rows.append(row)
    return {"meta": meta, "rows": rows, "source_count": len(deductions)}


_SALES: dict = {"mtime": None, "units": {}}


def _sales_units(data_dir: Path) -> dict[str, int]:
    path = data_dir / "sales_weekly.csv"
    if not path.exists():
        return {}
    mtime = path.stat().st_mtime
    if _SALES["mtime"] == mtime:
        return _SALES["units"]
    units: dict[str, int] = defaultdict(int)
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            units[row["store_id"]] += int(row.get("units") or 0)
    _SALES["mtime"] = mtime
    _SALES["units"] = dict(units)
    return _SALES["units"]


def _csv_rows(path: Path) -> int:
    if not path.exists():
        return 0
    with path.open(encoding="utf-8") as handle:
        return max(sum(1 for _ in handle) - 1, 0)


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
            "log": self.log[-30:],
            "error": self.error,
            "seed": self.seed,
        }


JOB = Job()


def _run_job(seed: int, data_dir: Path, results_path: Path) -> None:
    try:
        JOB.state = "generating"
        JOB.log.append(f"Writing deductions, visits, sales, and agreements for seed {seed}.")
        from data.generate import generate

        summary = generate(seed, data_dir)
        JOB.log.append(
            f"Seed {summary['seed']}: {summary['deductions']} deductions, "
            f"{summary['visits']} visits, {summary['agreements']} agreements, "
            f"{summary['sales']} sales rows."
        )
        JOB.state = "running"
        JOB.log.append("Running every block. This is a dry run, so the outbox stays empty.")
        from usecase.run import run_usecase

        run_usecase(
            ROOT / "usecase" / "usecase.yaml",
            data_dir=data_dir,
            dry_run=True,
            model=None,
            unattended=True,
            results_out=results_path,
            log=lambda line: JOB.log.append(line),
        )
        JOB.state = "done"
        JOB.log.append("Done. The desk is now this run.")
    except Exception as exc:
        JOB.state = "error"
        JOB.error = str(exc)
        JOB.log.append(str(exc))
    finally:
        JOB.lock.release()


def overview(loaded: dict) -> dict:
    rows = loaded["rows"]
    meta = loaded["meta"]
    limit = int((meta.get("params") or {}).get("auto_file_limit_inr") or 0)
    filed = [row for row in rows if row["route"] == "auto_filed"]
    cases = []
    for key, title, test in CASES:
        match = next((row for row in rows if test(row)), None)
        cases.append(
            {
                "key": key,
                "title": title,
                "deduction_id": None if match is None else match["deduction_id"],
                "story": None if match is None else match["story"],
            }
        )
    return {
        "seed": meta.get("seed"),
        "as_of_date": meta.get("as_of_date"),
        "limit": limit,
        "deductions": len(rows),
        "source_rows": loaded["source_count"],
        "visits": _csv_rows(Handler.data_dir / "visits.csv"),
        "sales": _csv_rows(Handler.data_dir / "sales_weekly.csv"),
        "agreements": len(list((Handler.data_dir / "agreements").glob("*.md")))
        if (Handler.data_dir / "agreements").exists()
        else 0,
        "filed": len(filed),
        "filed_inr": sum(row["disputable_amount"] for row in filed),
        "analyst": sum(1 for row in rows if row["route"] == "analyst"),
        "valid": sum(1 for row in rows if row["route"] == "none"),
        "scored": bool(rows),
        "cases": cases,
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
    if case:
        tests = {key: test for key, _title, test in CASES}
        test = tests.get(case)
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
        ]
    brief = []
    for row in chosen:
        brief.append(
            {
                "deduction_id": row["deduction_id"],
                "agreement_ids": row["agreement_ids"],
                "finding": row["finding"],
                "reason": row["reason"],
                "disputable_amount": row["disputable_amount"],
                "route": row["route"],
                "amount": row["amount"],
                "story": row["story"],
            }
        )
    return brief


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

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path == "/":
            self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            return
        if parsed.path == "/logo-roizor.svg":
            self._send(200, LOGO.read_bytes(), "image/svg+xml")
            return
        if parsed.path == "/api/job":
            self._send(200, json.dumps(JOB.snapshot()).encode(), "application/json")
            return
        try:
            loaded = _load(self.data_dir, self.results_path)
        except (OSError, csv.Error, json.JSONDecodeError, KeyError, ValueError):
            self._send(409, b'{"error":"data is being rewritten"}', "application/json")
            return
        if parsed.path == "/api/overview":
            body = json.dumps(overview(loaded)).encode()
            self._send(200, body, "application/json")
            return
        if parsed.path == "/api/deductions":
            body = json.dumps(filter_rows(loaded["rows"], parse_qs(parsed.query))).encode()
            self._send(200, body, "application/json")
            return
        if parsed.path.startswith("/api/deductions/"):
            deduction_id = parsed.path.rsplit("/", 1)[-1]
            row = next((item for item in loaded["rows"] if item["deduction_id"] == deduction_id), None)
            if row is None:
                self._send(404, b'{"error":"not found"}', "application/json")
                return
            cited = [store for store in (row.get("stores_cited") or "").split("|") if store]
            units = _sales_units(self.data_dir)
            row["sales_units"] = sum(units.get(store, 0) for store in cited)
            row["sales_note"] = (
                "Weekly sales in the cited shops. They are recorded and do not change the finding."
            )
            self._send(200, json.dumps(row).encode(), "application/json")
            return
        self._send(404, b"not found", "text/plain; charset=utf-8")

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path == "/api/chat":
            length = int(self.headers.get("Content-Length") or "0")
            try:
                payload = json.loads(self.rfile.read(length) or b"{}")
            except json.JSONDecodeError:
                self._send(400, b'{"error":"question must be json"}', "application/json")
                return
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
            self._send(200, json.dumps(result).encode(), "application/json")
            return
        if parsed.path != "/api/run":
            self._send(404, b"not found", "text/plain; charset=utf-8")
            return
        length = int(self.headers.get("Content-Length") or "0")
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
            seed = int(payload["seed"])
        except (KeyError, TypeError, ValueError, json.JSONDecodeError):
            self._send(400, b'{"error":"seed must be a whole number"}', "application/json")
            return
        if seed < 0 or seed > 1_000_000:
            self._send(400, b'{"error":"seed must be from 0 to 1000000"}', "application/json")
            return
        if not JOB.lock.acquire(blocking=False):
            self._send(409, b'{"error":"a run is already going"}', "application/json")
            return
        JOB.state = "generating"
        JOB.log = [f"Starting seed {seed}."]
        JOB.error = ""
        JOB.seed = seed
        threading.Thread(
            target=_run_job,
            args=(seed, self.data_dir, self.results_path),
            daemon=True,
        ).start()
        self._send(202, json.dumps(JOB.snapshot()).encode(), "application/json")


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve the ShelfGuard desk")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data" / "out")
    parser.add_argument("--results", type=Path, default=ROOT / "research" / "results.json")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    Handler.data_dir = args.data_dir
    Handler.results_path = args.results
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"ShelfGuard desk  http://127.0.0.1:{args.port}")
    print(f"Reading {args.data_dir} and {args.results}")
    server.serve_forever()


if __name__ == "__main__":
    main()
