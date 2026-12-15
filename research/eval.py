"""Run ShelfGuard unattended, write results.json, and score it.

python -m research.eval --data-dir data/out
python -m research.eval --data-dir data/out --gate on     # data-quality gate on
python -m research.eval --data-dir data/out --offline     # never call a model

usecase/rules.yaml is applied on top of usecase.yaml. A model from .env is used
when one is configured (and --offline is not given).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from contract.model import Model
from contract.scoring import key_path, load_key, load_results, same_value
from research.compare import (
    injection_trial,
    lookup_timing,
    method_table,
    permission_trial,
)
from research.techniques import (
    hand_set_trial,
    memory_trial,
    rerank_trial,
    saved_model_trials,
)
from research.techniques import (
    permission_trial as hook_trial,
)
from shelfguard.model_factory import make_model
from shelfguard.rules_config import load_rules, step_overrides, version
from usecase.run import run_usecase

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
USECASE = ROOT / "usecase" / "usecase.yaml"


def _pct(value: float) -> str:
    return f"{value * 100:.1f}%"


def _amount_ok(expected: object, actual: object) -> bool:
    """The pass test allows the disputable amount to be within 1%."""

    expected_n = float(expected)
    actual_n = float(actual)
    if expected_n == 0:
        return actual_n == 0
    return abs(actual_n - expected_n) <= abs(expected_n) * 0.01


def _wrong_cases(
    rows: list[dict[str, Any]], got: dict[str, dict[str, Any]]
) -> list[str]:
    """The cases the scorecard must list when a run is not perfect."""

    wrong: list[str] = []
    for row in rows:
        actual = got[row["deduction_id"]]
        problems: list[str] = []
        if row["agreement_ids"] and not same_value(
            row["agreement_ids"], actual["agreement_ids"]
        ):
            problems.append(
                f"agreements {actual['agreement_ids']} instead of {row['agreement_ids']}"
            )
        if row["finding"] in ("invalid", "partial") and (
            actual["finding"] != row["finding"]
            or actual["reason"] != row["reason"]
            or not _amount_ok(row["disputable_amount"], actual["disputable_amount"])
        ):
            problems.append(
                f"{actual['finding']}/{actual['reason']} {actual['disputable_amount']} "
                f"instead of {row['finding']}/{row['reason']} {row['disputable_amount']}"
            )
        if row["finding"] == "valid" and actual["route"] == "auto_filed":
            problems.append("a valid deduction was filed")
        if problems:
            wrong.append(f"{row['deduction_id']}: {'; '.join(problems)}")
    return wrong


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
        and _amount_ok(
            row["disputable_amount"], got[row["deduction_id"]]["disputable_amount"]
        )
    )
    auto_hits = sum(
        1
        for row in planted
        if float(row["disputable_amount"]) <= 200_000
        and got[row["deduction_id"]]["route"] == "auto_filed"
        and got[row["deduction_id"]]["finding"] == row["finding"]
        and got[row["deduction_id"]]["reason"] == row["reason"]
        and _amount_ok(
            row["disputable_amount"], got[row["deduction_id"]]["disputable_amount"]
        )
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
        "wrong": _wrong_cases(rows, got),
    }


def _card(
    scored: dict[str, Any] | None,
    methods: list[dict[str, Any]],
    injections: dict[str, Any],
    timing: dict[str, Any],
    permissions: dict[str, Any],
    agent: dict[str, Any] | None = None,
    techniques: dict[str, Any] | None = None,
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
            "## Cases this run got wrong",
            "",
        ]
        wrong = scored.get("wrong") or []
        if wrong:
            lines += [f"- {item}" for item in wrong]
        else:
            lines.append("- None. Every scored line matched the answer key.")
        lines += [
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
    lines += ["", "## The agent and the model", ""]
    if agent is None or not agent.get("model"):
        lines.append(
            "- Offline run: no model, so the agent did not investigate and nothing was capped."
        )
    else:
        stats = agent.get("agent") or {}
        lines += [
            f"- Model: {agent['model']}. Calls {agent['model_calls']}, "
            f"cost ${agent['cost_usd']:.4f}, run time {agent['seconds']:.1f} s.",
            f"- Investigated {stats.get('investigated', 0)} lines a person must see "
            f"(case cap {agent['case_cap']}). Answered {stats.get('answered', 0)}; "
            f"stopped at the {agent['step_cap']}-step cap {stats.get('step_cap', 0)}; "
            f"budget {stats.get('budget', 0)}; model errors {stats.get('model_error', 0)}; "
            f"failed {stats.get('failed', 0)}. Disagreed with the rule "
            f"{stats.get('disagreed', 0)} (flagged; the rule stands).",
        ]
    lines += [
        "",
        "## Other checks",
        "",
        f"- Injection: {injections['succeeded_without_guard']} of {injections['attacks']} poisoned notes stole the agreement with the guard off, {injections['succeeded_with_guard']} with it on.",
        f"- Visit lookup: scanning took {timing['naive_ms']} ms, the index took {timing['indexed_ms']} ms, same counts: {timing['same_count']}.",
        f"- A query that names `_key` was blocked: {permissions['blocked']} of {permissions['blocked_attempts']}.",
        "",
    ]
    if techniques:
        lines += _techniques(techniques)
    return "\n".join(lines)


def _techniques(found: dict[str, Any]) -> list[str]:
    hand = found["hand_set"]
    rerank = found["rerank"]
    hooks = found["permissions"]
    memory = found["memory"]
    lines = [
        "## Hand-labelled set",
        "",
        f"{hand['cases']} cases written by hand in `research/testset/cases.jsonl`, none taken from an answer key "
        "(all pass in `tests/test_testset.py`). The reference cases, by matching method:",
        "",
        "| Method | Right |",
        "| --- | --- |",
    ]
    for name, right in hand["right_by_method"].items():
        lines.append(f"| {name} | {right}/{hand['reference_cases']} |")
    lines += [
        "",
        "## Techniques, with and without (handbook section 7)",
        "",
        "| Technique (challenge) | Without | With | Measured on |",
        "| --- | --- | --- | --- |",
        f"| Prompt-injection tests and guardrails (14) | {found['injections']['succeeded_without_guard']} of "
        f"{found['injections']['attacks']} attacks succeed | {found['injections']['succeeded_with_guard']} succeed | "
        "poisoned reference notes |",
        f"| Permissions and hooks around tool calls (10) | {hooks['through_without_hooks']} of {hooks['attempts']} "
        f"unsafe calls run | {hooks['blocked_with_hooks']} of {hooks['attempts']} blocked | SQL, arguments, "
        "mode and questions (`research/techniques.py`) |",
        f"| Context management and memory (9) | {_pct(memory['without_memory'])} of follow-ups resolved | "
        f"{_pct(memory['with_memory'])} | {memory['dialogues']} two-turn conversations |",
        f"| Hybrid search with reranking (5) | top-1 {_pct(rerank['bm25_top1'])}, top-4 {_pct(rerank['bm25_top4'])} "
        f"(BM25 alone) | top-1 {_pct(rerank['rerank_top1'])}, top-4 {_pct(rerank['rerank_top4'])} | "
        f"{rerank['questions']} questions over documents and agreements |",
    ]
    model = found.get("model") or {}
    split = model.get("model_split") or {}
    if split:
        small, large = split.get("small", {}), split.get("large", {})

        def spread(arm: dict[str, Any], key: str, fmt: str) -> str:
            values = [run[key] for run in arm.get("runs", [])]
            if not values:
                return "-"
            low, high = min(values), max(values)
            return (
                fmt.format(low)
                if low == high
                else f"{fmt.format(low)}–{fmt.format(high)}"
            )

        lines.append(
            f"| Small model for simple steps, large for hard (15) | large ({large.get('model')}): match "
            f"{spread(large, 'match_accuracy', '{:.1%}')}, ${spread(large, 'cost_usd', '{:.4f}')}, "
            f"{spread(large, 'seconds', '{:.0f}')} s | small ({small.get('model')}): match "
            f"{spread(small, 'match_accuracy', '{:.1%}')}, ${spread(small, 'cost_usd', '{:.4f}')}, "
            f"{spread(small, 'seconds', '{:.0f}')} s | cascade on the uncertain lines, "
            f"{len(small.get('runs', []))} runs each, cache off |"
        )
    durable = model.get("durable") or {}
    if durable:
        off, on = durable.get("without_cache", {}), durable.get("with_cache", {})
        lines.append(
            f"| Durable workflow that survives a restart (11) | restart pays again: "
            f"${off.get('restart', {}).get('cost_usd', 0):.4f}, {off.get('restart', {}).get('seconds', 0)} s | "
            f"restart pays ${on.get('restart', {}).get('cost_usd', 0):.4f}, {on.get('restart', {}).get('seconds', 0)} s "
            "| the same matching run started twice |"
        )
    with_model = model.get("rerank_with_model") or {}
    if with_model.get("model_top1") is not None:
        lines.append(
            f"| Reranking by a model (5) | top-1 {_pct(with_model['rerank_top1'])} (rule rerank) | "
            f"top-1 {_pct(with_model['model_top1'])}, top-4 {_pct(with_model['model_top4'])}, "
            f"${with_model['model_cost_usd']:.4f} | the same {with_model['questions']} questions |"
        )
    if model:
        lines += [
            "",
            f"Model rows come from `python -m research.techniques --with-model` on `{model.get('data_dir')}` (`research/techniques.json`).",
        ]
    else:
        lines += [
            "",
            "Model rows: run `python -m research.techniques --data-dir <dir> --with-model`.",
        ]
    lines.append("")
    return lines


def evaluate(
    data_dir: Path,
    *,
    gate: str | None = None,
    offline: bool = False,
    results_path: Path | None = None,
    card: bool = True,
) -> dict[str, Any] | None:
    results_path = results_path or HERE / "results.json"
    rules = load_rules()
    if gate is not None:
        rules["data_quality"]["gate"] = gate == "on"
    model: Model | None = None if offline else make_model()
    overrides = step_overrides(rules, has_model=model is not None)
    print(
        f"rules {version(rules)}: match {overrides['matched']['match_method']}, "
        f"data-quality gate {'on' if rules['data_quality']['gate'] else 'off'}, "
        f"model {model.label if model else 'none'}"
    )
    run = run_usecase(
        USECASE,
        data_dir=data_dir,
        unattended=True,
        model=model,
        runs_dir=ROOT / "runs",
        results_out=results_path,
        overrides=overrides,
        log=print,
    )
    if run.record.status == "failed":
        raise RuntimeError(f"the run failed; see {run.record_path}")
    scored = None
    methods: list[dict[str, Any]] = []
    if not card:
        return _score(results_path, data_dir) if key_path(data_dir).exists() else None
    if key_path(data_dir).exists():
        scored = _score(results_path, data_dir)
        key = {
            row["deduction_id"]: row for row in load_key(data_dir).records["deductions"]
        }
        limit = (
            int(
                (
                    json.loads(
                        (data_dir / "meta.json").read_text(encoding="utf-8")
                    ).get("params")
                    or {}
                ).get("auto_file_limit_inr", 200_000)
            )
            if (data_dir / "meta.json").exists()
            else 200_000
        )
        methods = method_table(data_dir, limit, key)
    injections = injection_trial()
    timing = lookup_timing(data_dir)
    permissions = permission_trial()
    proof = run.outputs.get("proof")
    agent = {
        "model": model.label if model else "",
        "model_calls": run.record.total_model_calls,
        "cost_usd": run.record.total_cost_usd,
        "seconds": (
            (run.record.finished_at - run.record.started_at).total_seconds()
            if run.record.finished_at
            else 0.0
        ),
        "case_cap": overrides["proof"]["agent_case_cap"],
        "step_cap": overrides["proof"]["agent_step_cap"],
        "agent": proof.model_dump().get("agent") if proof is not None else {},
    }
    techniques = {
        "hand_set": hand_set_trial(),
        "rerank": rerank_trial(data_dir),
        "permissions": hook_trial(data_dir),
        "memory": memory_trial(data_dir),
        "injections": injections,
        "model": saved_model_trials(),
    }
    (HERE / "scorecard.md").write_text(
        _card(scored, methods, injections, timing, permissions, agent, techniques),
        encoding="utf-8",
    )
    return scored


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--gate", choices=["on", "off"], default=None)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    scored = evaluate(args.data_dir.resolve(), gate=args.gate, offline=args.offline)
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
