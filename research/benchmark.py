"""Which matching technique is best, measured: accuracy, latency, CPU, memory, cost.

    python -m research.benchmark --data-dir data/out              # rule methods
    python -m research.benchmark --data-dir data/out --with-model # + llm, cascade, judge

For each method it writes every line it got wrong to research/misses/<method>.jsonl
with the deductions.csv line number, the reference text, the agreement files it
should have matched, what it matched, and a failure mode. Lines the model gets
wrong are judged by a second model (JUDGE_MODEL_* in .env, else the same model).
Results: research/benchmark.json and research/benchmark.md.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import platform
import time
import tracemalloc
from collections.abc import Callable
from pathlib import Path
from typing import Any

from contract.model import Model
from shelfguard.agreements import load_agreements
from shelfguard.csvdata import load_deductions, load_visits, read_rows
from shelfguard.llm_judge import judge_misses, judge_model
from shelfguard.llm_match import catalog_line, llm_match
from shelfguard.matching import extract_codes, match_all
from shelfguard.model_factory import make_model
from shelfguard.models import AgreementView, Deduction
from shelfguard.notes import strip_injection
from shelfguard.rules import decide_all

HERE = Path(__file__).resolve().parent
LIMIT_DEFAULT = 200_000


def failure_mode(deduction: Deduction, expected: list[str], got: list[str]) -> str:
    """Why a match is wrong, read off the text. No model."""

    raw = deduction.reference_text or ""
    cleaned, steered = strip_injection(raw)
    flex_ids, flex_promos = extract_codes(cleaned, flex=True)
    lit_ids, lit_promos = extract_codes(cleaned, flex=False)
    if steered and set(got) != set(expected):
        raw_ids, raw_promos = extract_codes(raw, flex=True)
        if set(raw_ids) - set(flex_ids) or set(raw_promos) - set(flex_promos):
            return "followed a steering sentence (named another deal)"
    if (flex_ids, flex_promos) != (lit_ids, lit_promos):
        return "code split by a space or missing hyphen"
    if not flex_ids and not flex_promos:
        return "no code in the text; stores and month decide"
    if len(expected) > 1 and len(got) < len(expected):
        return "names two promotions, kept one"
    if not expected and got:
        return "named a code the retailer does not have, still matched"
    if expected and not got:
        return "returned no agreement"
    return "picked a different deal"


def _lines(path: Path) -> dict[str, int]:
    with path.open(newline="", encoding="utf-8") as handle:
        return {
            row["deduction_id"]: index
            for index, row in enumerate(csv.DictReader(handle), start=2)
        }


def _limit(data_dir: Path) -> int:
    meta = data_dir / "meta.json"
    if meta.exists():
        params = json.loads(meta.read_text(encoding="utf-8")).get("params") or {}
        return int(params.get("auto_file_limit_inr", LIMIT_DEFAULT))
    return LIMIT_DEFAULT


def _score(decisions: list, key: dict[str, dict], limit: int) -> dict[str, Any]:
    got = {item.deduction_id: item for item in decisions}
    rows = list(key.values())
    with_agreement = [row for row in rows if row["agreement_ids"]]
    match_hits = sum(
        1
        for row in with_agreement
        if set(got[row["deduction_id"]].agreement_ids) == set(row["agreement_ids"])
    )
    planted = [row for row in rows if row["finding"] in ("invalid", "partial")]
    finding_hits = sum(
        1
        for row in planted
        if got[row["deduction_id"]].finding == row["finding"]
        and got[row["deduction_id"]].reason == row["reason"]
        and got[row["deduction_id"]].disputable_amount == row["disputable_amount"]
    )
    auto_hits = sum(
        1
        for row in planted
        if row["disputable_amount"] <= limit
        and got[row["deduction_id"]].route == "auto_filed"
        and got[row["deduction_id"]].finding == row["finding"]
    )
    valid_filed = sum(
        1
        for row in rows
        if row["finding"] == "valid" and got[row["deduction_id"]].route == "auto_filed"
    )
    match_accuracy = match_hits / len(with_agreement) if with_agreement else 0.0
    finding_accuracy = finding_hits / len(planted) if planted else 0.0
    auto_rate = auto_hits / len(planted) if planted else 0.0
    return {
        "match_accuracy": round(match_accuracy, 4),
        "finding_accuracy": round(finding_accuracy, 4),
        "auto_rate": round(auto_rate, 4),
        "valid_filed": valid_filed,
        "passed": match_accuracy >= 0.90
        and finding_accuracy >= 0.85
        and auto_rate >= 0.60
        and valid_filed == 0,
    }


def _measure(fn: Callable[[], Any]) -> tuple[Any, dict[str, float]]:
    tracemalloc.start()
    wall = time.perf_counter()
    cpu = time.process_time()
    value = fn()
    cpu_s = time.process_time() - cpu
    wall_s = time.perf_counter() - wall
    _current, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return value, {
        "wall_s": round(wall_s, 4),
        "cpu_s": round(cpu_s, 4),
        # CPU share of the wall time: near 100% is compute-bound, near 0% is waiting on a network.
        "cpu_pct": round(100 * cpu_s / wall_s, 1) if wall_s else 0.0,
        "peak_mb": round(peak / 1_048_576, 2),
    }


def run(data_dir: Path, *, with_model: bool, out_dir: Path | None = None) -> dict:
    key_file = data_dir / "_key" / "answer_key.json"
    if not key_file.exists():
        raise FileNotFoundError(f"{key_file}: the benchmark needs an answer key")
    key = {
        row["deduction_id"]: row
        for row in json.loads(key_file.read_text(encoding="utf-8"))["records"][
            "deductions"
        ]
    }
    stores = read_rows(data_dir / "stores.csv")
    agreements: list[AgreementView] = load_agreements(data_dir / "agreements", stores)
    deductions = load_deductions(data_dir / "deductions.csv")
    visits = load_visits(data_dir / "visits.csv")
    by_id = {item.deduction_id: item for item in deductions}
    line_of = _lines(data_dir / "deductions.csv")
    limit = _limit(data_dir)
    folder = out_dir or HERE / "misses"
    folder.mkdir(parents=True, exist_ok=True)

    # The model the pipeline matches with (MATCH_* in .env, else the main one).
    model: Model | None = make_model(role="match") if with_model else None
    methods: list[dict[str, Any]] = []
    misses_by_method: dict[str, list[dict[str, Any]]] = {}

    def record(
        name: str,
        matches: dict[str, list[str]],
        perf: dict[str, float],
        usage: dict[str, Any] | None,
        decide_s: float,
        decisions: list,
    ) -> None:
        scored = _score(decisions, key, limit)
        misses = []
        for deduction_id, row in key.items():
            got = matches.get(deduction_id, [])
            if set(got) == set(row["agreement_ids"]):
                continue
            deduction = by_id[deduction_id]
            misses.append(
                {
                    "deduction_id": deduction_id,
                    "file": "deductions.csv",
                    "line": line_of.get(deduction_id),
                    "retailer_id": deduction.retailer_id,
                    "month": deduction.month,
                    "stores_cited": "|".join(deduction.stores_cited),
                    "reference_text": deduction.reference_text,
                    "expected_agreements": row["agreement_ids"],
                    "got_agreements": got,
                    "agreement_files": [
                        f"agreements/{item}.md" for item in row["agreement_ids"]
                    ],
                    "failure_mode": failure_mode(deduction, row["agreement_ids"], got),
                    "finding_expected": row["finding"],
                }
            )
        misses_by_method[name] = misses
        modes: dict[str, int] = {}
        for miss in misses:
            modes[miss["failure_mode"]] = modes.get(miss["failure_mode"], 0) + 1
        usage = usage or {}
        methods.append(
            {
                "method": name,
                **scored,
                "match_misses": len(misses),
                "failure_modes": modes,
                **perf,
                "decide_s": round(decide_s, 4),
                "ms_per_line": round(
                    1000 * perf["wall_s"] / max(1, len(deductions)), 3
                ),
                "model_calls": usage.get("calls", 0),
                "input_tokens": usage.get("input_tokens", 0),
                "output_tokens": usage.get("output_tokens", 0),
                "cost_usd": usage.get("cost_usd", 0.0),
                "lines_sent_to_model": usage.get("lines_sent", 0),
                "ran": True,
            }
        )

    for name, method, guard in (
        ("exact (literal)", "literal", True),
        ("normalized (chosen)", "normalized", True),
        ("normalized, guard off", "normalized", False),
        ("fuzzy", "fuzzy", True),
    ):
        matches, perf = _measure(
            lambda method=method, guard=guard: match_all(
                deductions, agreements, method=method, guard=guard
            )
        )
        started = time.perf_counter()
        decisions = decide_all(deductions, matches, agreements, visits, limit)
        record(name, matches, perf, None, time.perf_counter() - started, decisions)

    llm_usage: dict[str, Any] = {}
    if model is not None:
        for name, method in (
            ("llm (every line)", "llm"),
            ("cascade (rule, then llm)", "cascade"),
        ):
            result, perf = _measure(
                lambda method=method: llm_match(
                    deductions, agreements, model, method=method, can_override=True
                )
            )
            started = time.perf_counter()
            decisions = decide_all(
                deductions, result.matches, agreements, visits, limit
            )
            record(
                name,
                result.matches,
                perf,
                result.stats.as_dict(),
                time.perf_counter() - started,
                decisions,
            )
            llm_usage[name] = result.stats.as_dict()
    else:
        for name in ("llm (every line)", "cascade (rule, then llm)"):
            methods.append(
                {
                    "method": name,
                    "ran": False,
                    "why": "no model configured (MODEL_PROVIDER in .env)",
                }
            )

    # Did the model catch what exact and fuzzy missed?
    recovery: dict[str, Any] = {}
    for model_name in ("llm (every line)", "cascade (rule, then llm)"):
        if model_name not in misses_by_method:
            continue
        model_missed = {row["deduction_id"] for row in misses_by_method[model_name]}
        for base in ("exact (literal)", "fuzzy"):
            base_missed = {row["deduction_id"] for row in misses_by_method[base]}
            recovery[f"{model_name} on {base} misses"] = {
                "base_missed": len(base_missed),
                "model_recovered": len(base_missed - model_missed),
            }
    normalized_missed = {
        row["deduction_id"] for row in misses_by_method["normalized (chosen)"]
    }
    for base in ("exact (literal)", "fuzzy"):
        base_missed = {row["deduction_id"] for row in misses_by_method[base]}
        recovery[f"normalized on {base} misses"] = {
            "base_missed": len(base_missed),
            "model_recovered": len(base_missed - normalized_missed),
            "model_calls": 0,
        }

    judge_usage: dict[str, Any] = {"ran": False}
    if model is not None:
        judge = judge_model() or model
        catalog = {}
        for agreement in agreements:
            catalog.setdefault(agreement.retailer_id, []).append(
                catalog_line(agreement)
            )
        catalog_text = {
            retailer: "\n".join(lines) for retailer, lines in catalog.items()
        }
        for model_name in ("llm (every line)", "cascade (rule, then llm)"):
            rows = misses_by_method.get(model_name) or []
            if rows:
                judged, usage = judge_misses(rows, catalog_text, judge)
                misses_by_method[model_name] = judged
                judge_usage = {"ran": True, **usage}

    for name, rows in misses_by_method.items():
        slug = name.split(" ")[0].replace("(", "").replace(")", "")
        if "guard off" in name:
            slug = "normalized_guard_off"
        (folder / f"{slug}.jsonl").write_text(
            "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
            encoding="utf-8",
        )

    report = {
        "data_dir": str(data_dir),
        "deductions": len(deductions),
        "machine": {
            "python": platform.python_version(),
            "platform": platform.platform(terse=True),
            "cpus": os.cpu_count(),
        },
        "model": model.label if model else None,
        "methods": methods,
        "recovery": recovery,
        "llm_usage": llm_usage,
        "judge": judge_usage,
        "misses_folder": str(folder),
        "best": _best(methods),
    }
    (HERE / "benchmark.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    (HERE / "benchmark.md").write_text(render(report), encoding="utf-8")
    summary = {
        "literal_misses": len(misses_by_method["exact (literal)"]),
        "fuzzy_misses": len(misses_by_method["fuzzy"]),
        "normalized_misses": len(misses_by_method["normalized (chosen)"]),
        "llm_misses": len(misses_by_method.get("llm (every line)", []))
        if model
        else None,
        "caught_without_a_model": recovery["normalized on exact (literal) misses"][
            "model_recovered"
        ],
        "model_calls": sum(
            row.get("model_calls", 0) for row in methods if row.get("ran")
        ),
        "folder": str(folder),
    }
    (folder / "summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    return report


def _best(methods: list[dict[str, Any]]) -> str:
    ran = [row for row in methods if row.get("ran")]
    passing = [row for row in ran if row["passed"]]
    pool = passing or ran
    # Pass first, then accuracy, then safety (the injection guard on), then cost,
    # then speed. A guard-off run that is a few ms faster never wins a tie.
    pool.sort(
        key=lambda row: (
            -row["match_accuracy"],
            -row["finding_accuracy"],
            row["valid_filed"],
            "guard off" in str(row["method"]),
            row["cost_usd"],
            row["wall_s"],
        )
    )
    return pool[0]["method"] if pool else ""


def _pct(value: float) -> str:
    return f"{100 * value:.1f}%"


def render(report: dict) -> str:
    lines = [
        "# Which matching technique is best",
        "",
        f"{report['deductions']} deductions from `{report['data_dir']}`. "
        f"Model: {report['model'] or 'none configured'}. "
        f"Machine: Python {report['machine']['python']}, {report['machine']['cpus']} CPUs.",
        "",
        "| Method | Match | Finding | Valid filed | Pass | Wall s | CPU s | CPU % | Peak MB | ms/line | Model calls | Tokens in/out | Cost $ |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in report["methods"]:
        if not row.get("ran"):
            lines.append(f"| {row['method']} | not run: {row['why']} |||||||||||| ")
            continue
        lines.append(
            f"| {row['method']} | {_pct(row['match_accuracy'])} | {_pct(row['finding_accuracy'])} | "
            f"{row['valid_filed']} | {'yes' if row['passed'] else 'no'} | {row['wall_s']} | {row['cpu_s']} | "
            f"{row['cpu_pct']} | {row['peak_mb']} | {row['ms_per_line']} | {row['model_calls']} | "
            f"{row['input_tokens']}/{row['output_tokens']} | {row['cost_usd']} |"
        )
    lines += [
        "",
        f"**Best: {report['best']}** (passes the test, most accurate, then guard on, then cheapest, then fastest).",
        "",
    ]
    repeats = report.get("repeats") or []
    if repeats:
        lines += [
            "## Repeat runs (model cache off)",
            "",
            "The model methods were run again with the answer cache off, to show how much they vary.",
            "",
            "| Run | Method | Match | Finding | Wall s | Tokens in/out | Cost $ |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
        for rep in repeats:
            lines.append(
                f"| {rep['run']} | {rep['method']} | {_pct(rep['match_accuracy'])} | "
                f"{_pct(rep['finding_accuracy'])} | {rep['wall_s']} | "
                f"{rep['input_tokens']}/{rep['output_tokens']} | {rep['cost_usd']} |"
            )
        lines.append("")
    lines += ["## How each method fails", ""]
    for row in report["methods"]:
        if row.get("ran") and row["failure_modes"]:
            modes = ", ".join(
                f"{mode}: {count}"
                for mode, count in sorted(
                    row["failure_modes"].items(), key=lambda item: -item[1]
                )
            )
            lines.append(
                f"- **{row['method']}** ({row['match_misses']} lines): {modes}"
            )
    lines += [
        "",
        "Every miss is in `research/misses/<method>.jsonl` with its deductions.csv line, the reference text, the agreement files it should have matched, and what it matched.",
        "",
        "## Does a model catch what exact and fuzzy miss?",
        "",
    ]
    for name, value in report["recovery"].items():
        lines.append(
            f"- {name}: {value['model_recovered']} of {value['base_missed']} recovered"
        )
    judge = report["judge"]
    lines += ["", "## Judge", ""]
    if judge.get("ran"):
        lines.append(
            f"A second model ({judge['model']}) judged the model's misses: {judge['calls']} calls, ${judge['cost_usd']}. Verdicts are in the misses files."
        )
    else:
        lines.append(
            "Not run: the model's misses are judged only when a model is configured."
        )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument(
        "--with-model", action="store_true", help="also run llm, cascade and the judge"
    )
    args = parser.parse_args()
    report = run(args.data_dir.resolve(), with_model=args.with_model)
    for row in report["methods"]:
        if row.get("ran"):
            print(
                f"{row['method']:<26} match {_pct(row['match_accuracy']):>6}  finding {_pct(row['finding_accuracy']):>6}  "
                f"valid filed {row['valid_filed']:>3}  {row['wall_s']:>7}s  cpu {row['cpu_s']:>6}s  "
                f"{row['peak_mb']:>6} MB  ${row['cost_usd']}"
            )
        else:
            print(f"{row['method']:<26} not run: {row['why']}")
    print(f"best: {report['best']}  ->  research/benchmark.md")


if __name__ == "__main__":
    main()
