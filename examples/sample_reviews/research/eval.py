"""Run the sample unattended, write results.json, score it, write scorecard.md.

    python -m examples.sample_reviews.research.eval --data-dir examples/sample_reviews/data/out

1. Runs usecase.yaml unattended (dry run, approvals recorded as pending, no input,
   no outbox writes) on --data-dir and writes research/results.json.
2. Scores results.json against DATA_DIR/_key/answer_key.json with contract.scoring.
   Judges do the same with their own scorer, so results.json is what counts.
3. If a model is configured, also runs the offline methods for comparison.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from contract.model import Model, make_model
from contract.scoring import (
    AnswerKey,
    Results,
    accuracy,
    as_dicts,
    evidence_rate,
    join,
    key_path,
    load_key,
    load_results,
    precision_recall,
)
from usecase.run import ROOT, run_usecase

HERE = Path(__file__).resolve().parent
USECASE = HERE.parent / "usecase.yaml"
OFFLINE = {"themes": {"method": "keyword"}, "evidence": {"method": "rules"}}
ID_FIELDS = {"reviews": ["review_id"], "products": ["product_id"]}


@dataclass
class Score:
    name: str
    tag_methods: str
    coverage: float
    theme_accuracy: float
    problem_precision: float
    problem_recall: float
    planted_found: str
    delivery_decoy_called_problem: bool
    steady_decoy_called_problem: bool
    problems_with_quotes: float
    model_calls: int
    cost_usd: float
    runtime_s: float

    @property
    def passed(self) -> bool:
        return (
            self.coverage == 1.0
            and self.problem_precision == 1.0
            and self.problem_recall == 1.0
            and self.problems_with_quotes == 1.0
        )


def score(name: str, results: Results, key: AnswerKey) -> Score:
    """Score one results.json against the answer key. Uses only those two."""
    got = {t: as_dicts(r) for t, r in results.records.items()}
    reviews = join(key.records["reviews"], got.get("reviews", []), ID_FIELDS["reviews"])
    products = join(
        key.records["products"], got.get("products", []), ID_FIELDS["products"]
    )
    prf = precision_recall(products, "problem", positive=True)
    called = {r["product_id"] for r in products.results if r.get("problem")}
    kinds: dict[str, list[str]] = {}
    for k in key.records["products"]:
        kinds.setdefault(k["kind"], []).append(k["product_id"])
    planted = kinds.get("faulty", [])
    methods = sorted({str(r.get("method")) for r in reviews.results})
    return Score(
        name=name,
        tag_methods="+".join(methods) or "none",
        coverage=min(reviews.coverage, products.coverage),
        theme_accuracy=accuracy(reviews, "theme"),
        problem_precision=prf.precision,
        problem_recall=prf.recall,
        planted_found=f"{len(set(planted) & called)}/{len(planted)}",
        delivery_decoy_called_problem=bool(
            set(kinds.get("delivery_spike", [])) & called
        ),
        steady_decoy_called_problem=bool(
            set(kinds.get("steady_price_complaints", [])) & called
        ),
        problems_with_quotes=evidence_rate(
            [r for r in products.results if r.get("problem")], with_quote=True
        ),
        model_calls=results.model_calls,
        cost_usd=results.cost_usd,
        runtime_s=results.runtime_s,
    )


def render(
    scores: list[Score], data_dir: Path, key: AnswerKey, notes: list[str]
) -> str:
    def yes(flag: bool) -> str:
        return "yes" if flag else "no"

    def pct(x: float) -> str:
        return f"{x:.1%}"

    shown = data_dir.relative_to(ROOT) if data_dir.is_relative_to(ROOT) else data_dir
    rows: list[tuple[str, list[str]]] = [
        ("Review themes from", [s.tag_methods for s in scores]),
        ("Coverage (key records with a result)", [pct(s.coverage) for s in scores]),
        ("Theme accuracy (reviews)", [pct(s.theme_accuracy) for s in scores]),
        ("Problem precision (products)", [pct(s.problem_precision) for s in scores]),
        ("Problem recall (products)", [pct(s.problem_recall) for s in scores]),
        ("Planted faulty products found", [s.planted_found for s in scores]),
        (
            "Delivery decoy called a problem (should be no)",
            [yes(s.delivery_decoy_called_problem) for s in scores],
        ),
        (
            "Steady decoy called a problem (should be no)",
            [yes(s.steady_decoy_called_problem) for s in scores],
        ),
        ("Problems backed by a quote", [pct(s.problems_with_quotes) for s in scores]),
        ("Model calls", [str(s.model_calls) for s in scores]),
        ("Cost (USD)", [f"{s.cost_usd:.4f}" for s in scores]),
        ("Runtime (s)", [f"{s.runtime_s:.2f}" for s in scores]),
        ("Result", ["PASS" if s.passed else "FAIL" for s in scores]),
    ]
    lines = [
        "# Scorecard: spot product problems from customer reviews",
        "",
        f"- Data: `{shown}` (statement {key.statement}, seed {key.seed}, "
        + ", ".join(f"{len(v)} {k}" for k, v in key.records.items())
        + ")",
        "- Scored: `research/results.json` against `_key/answer_key.json` "
        "with `contract/scoring.py`",
        f"- Generated: {datetime.now(UTC):%Y-%m-%d %H:%M} UTC",
        *(f"- Note: {n}" for n in notes),
        "",
        "| Measure | " + " | ".join(s.name for s in scores) + " |",
        "|---|" + "---|" * len(scores),
        *(f"| {name} | " + " | ".join(values) + " |" for name, values in rows),
    ]
    return "\n".join(lines) + "\n"


def evaluate(
    data_dir: Path,
    out_dir: Path = HERE,
    *,
    model: Model | None | Literal["from_env"] = "from_env",
    runs_dir: Path = ROOT / "runs",
    quiet: bool = True,
) -> list[Score]:
    """Write out_dir/results.json and out_dir/scorecard.md. Returns the scores."""
    if model == "from_env":
        model = make_model()
    log: Any = (lambda _line: None) if quiet else print
    results_path = out_dir / "results.json"
    run = run_usecase(
        USECASE,
        data_dir=data_dir,
        unattended=True,
        model=model,
        runs_dir=runs_dir,
        results_out=results_path,
        log=log,
    )
    if not results_path.exists():
        raise RuntimeError(f"the run wrote no results.json; see {run.record_path}")
    if run.record.status == "failed":
        # results.json is partial ("complete": false); score what is there.
        log(f"the run failed part way; see {run.record_path}")

    if not key_path(data_dir).exists():
        # How the judges run it: results.json is written, scoring is skipped.
        log("no answer key in _key/: wrote results.json, skipped scoring")
        return []
    key = load_key(data_dir)  # only now, after the run, and only here
    scores = [score("results.json", load_results(results_path), key)]
    notes = []
    if model is None:
        notes.append("no model configured (MODEL_PROVIDER unset): ran offline")
    else:
        offline = run_usecase(
            USECASE,
            data_dir=data_dir,
            unattended=True,
            model=None,
            overrides=OFFLINE,
            runs_dir=runs_dir,
            log=log,
        )
        if offline.results is not None:
            scores.append(score("offline baseline", offline.results, key))
    (out_dir / "scorecard.md").write_text(
        render(scores, data_dir, key, notes), encoding="utf-8"
    )
    return scores


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=HERE.parent / "data" / "out")
    parser.add_argument("--out-dir", type=Path, default=HERE)
    args = parser.parse_args()
    for s in evaluate(args.data_dir.resolve(), args.out_dir):
        print(
            f"{s.name:<17} coverage {s.coverage:.0%}  themes {s.theme_accuracy:.1%}  "
            f"problems P {s.problem_precision:.0%} R {s.problem_recall:.0%}  "
            f"planted {s.planted_found}  quoted {s.problems_with_quotes:.0%}  "
            f"cost ${s.cost_usd:.4f}  {'PASS' if s.passed else 'FAIL'}"
        )
    print(f"wrote {args.out_dir / 'results.json'}")


if __name__ == "__main__":
    main()
