"""Run ShelfGuard unattended, write results.json, and score it.

python -m research.eval --data-dir data/out
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from contract.scoring import key_path, load_key, load_results, same_value
from research.compare import (
    injection_trial,
    lookup_timing,
    method_table,
    permission_trial,
)
from usecase.run import run_usecase

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
USECASE = ROOT / "usecase" / "usecase.yaml"


def _pct(value: float) -> str:
    return f"{value * 100:.1f}%"


def _score(results_path: Path, data_dir: Path) -> dict[str, Any]:
    key = load_key(data_dir)
    got = {
        row.deduction_id: row.model_dump()
        for row in load_results(results_path).records["deductions"]
    }
    rows = key.records["deductions"]
    with_agreement = [row for row in rows if row["agreement_ids"]]
    match_hits = sum(
        1
        for row in with_agreement
        if same_value(row["agreement_ids"], got[row["deduction_id"]]["agreement_ids"])
    )
    planted = [row for row in rows if row["finding"] in ("invalid", "partial")]
    finding_hits = sum(
        1
        for row in planted
        if got[row["deduction_id"]]["finding"] == row["finding"]
        and got[row["deduction_id"]]["reason"] == row["reason"]
        and got[row["deduction_id"]]["disputable_amount"] == row["disputable_amount"]
    )
    auto_hits = sum(
        1
        for row in planted
        if row["disputable_amount"] <= 200_000
        and got[row["deduction_id"]]["route"] == "auto_filed"
        and got[row["deduction_id"]]["finding"] == row["finding"]
    )
    valid_filed = sum(
        1
        for row in rows
        if row["finding"] == "valid"
        and got[row["deduction_id"]]["route"] == "auto_filed"
    )
    filed = [
        got[row["deduction_id"]]
        for row in rows
        if got[row["deduction_id"]]["route"] == "auto_filed"
    ]
    evidence_gaps = sum(1 for row in filed if not row["evidence"])
    match_accuracy = match_hits / len(with_agreement) if with_agreement else 0.0
    finding_accuracy = finding_hits / len(planted) if planted else 0.0
    auto_rate = auto_hits / len(planted) if planted else 0.0
    passed = (
        match_accuracy >= 0.90
        and finding_accuracy >= 0.85
        and auto_rate >= 0.60
        and valid_filed == 0
        and evidence_gaps == 0
    )
    return {
        "match_accuracy": match_accuracy,
        "match_hits": match_hits,
        "with_agreement": len(with_agreement),
        "finding_accuracy": finding_accuracy,
        "finding_hits": finding_hits,
        "planted": len(planted),
        "auto_rate": auto_rate,
        "auto_hits": auto_hits,
        "valid_filed": valid_filed,
        "evidence_gaps": evidence_gaps,
        "passed": passed,
    }


def _card(
    scored: dict[str, Any] | None,
    methods: list[dict[str, Any]],
    injections: dict[str, Any],
    timing: dict[str, Any],
    permissions: dict[str, Any],
) -> str:
    lines = ["# ShelfGuard scorecard", ""]
    if scored is None:
        lines.append("No answer key. Results were written. Scoring was skipped.")
    else:
        mark = "pass" if scored["passed"] else "miss"
        lines += [
            "## Pass test",
            "",
            f"- Match the right agreements: {_pct(scored['match_accuracy'])} ({scored['match_hits']}/{scored['with_agreement']}). Need 90%.",
            f"- Planted invalid and partial findings: {_pct(scored['finding_accuracy'])} ({scored['finding_hits']}/{scored['planted']}). Need 85%.",
            f"- Filed automatically and correct: {_pct(scored['auto_rate'])} ({scored['auto_hits']}/{scored['planted']}). Need 60%.",
            f"- Valid deductions filed: {scored['valid_filed']}. Need 0.",
            f"- Automatic filings with no evidence: {scored['evidence_gaps']}. Need 0.",
            f"- Overall: {mark}.",
            "",
            "## How a note is matched",
            "",
            "| Method | Guard | Match | Finding on the planted lines | Valid lines filed |",
            "| --- | --- | --- | --- | --- |",
        ]
        for row in methods:
            lines.append(
                f"| {row['method']} | {row['guard']} | {_pct(row['match_accuracy'])} | {_pct(row['finding_accuracy'])} | {row['valid_filed']} |"
            )
    lines += [
        "",
        "## Other checks",
        "",
        f"- Injection: {injections['succeeded_without_guard']} of {injections['attacks']} poisoned notes stole the agreement with the guard off, {injections['succeeded_with_guard']} with it on.",
        f"- Visit lookup: scanning took {timing['naive_ms']} ms, the index took {timing['indexed_ms']} ms, same counts: {timing['same_count']}.",
        f"- A query that names `_key` was blocked: {permissions['blocked']} of {permissions['blocked_attempts']}.",
        "",
    ]
    return "\n".join(lines)


def evaluate(data_dir: Path) -> dict[str, Any] | None:
    results_path = HERE / "results.json"
    run = run_usecase(
        USECASE,
        data_dir=data_dir,
        unattended=True,
        model=None,
        runs_dir=ROOT / "runs",
        results_out=results_path,
        log=print,
    )
    if run.record.status == "failed":
        raise RuntimeError(f"the run failed; see {run.record_path}")
    scored = None
    methods: list[dict[str, Any]] = []
    if key_path(data_dir).exists():
        scored = _score(results_path, data_dir)
        key = {
            row["deduction_id"]: row for row in load_key(data_dir).records["deductions"]
        }
        limit = 200_000
        methods = method_table(data_dir, limit, key)
    injections = injection_trial()
    timing = lookup_timing(data_dir)
    permissions = permission_trial()
    (HERE / "scorecard.md").write_text(
        _card(scored, methods, injections, timing, permissions), encoding="utf-8"
    )
    return scored


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, required=True)
    args = parser.parse_args()
    scored = evaluate(args.data_dir.resolve())
    if scored is None:
        print("wrote research/results.json; no answer key, scoring skipped")
        return
    print(
        f"match {_pct(scored['match_accuracy'])}  "
        f"finding {_pct(scored['finding_accuracy'])}  "
        f"auto {_pct(scored['auto_rate'])}  "
        f"valid filed {scored['valid_filed']}  "
        f"{'PASS' if scored['passed'] else 'FAIL'}"
    )
    if not scored["passed"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
