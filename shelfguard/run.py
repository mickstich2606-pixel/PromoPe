"""Run usecase/usecase.yaml with the settings from usecase/rules.yaml applied.

    python -m shelfguard.run --data-dir data/out            # dry run
    python -m shelfguard.run --data-dir data/out --gate on  # with the data-quality gate

The runner in usecase/run.py takes per-step overrides; this turns rules.yaml
into those overrides, the same way research/eval.py and the desk do.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from shelfguard.model_factory import make_model
from shelfguard.rules_config import load_rules, root_dir, step_overrides
from usecase.run import run_usecase


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data-dir", type=Path, default=None)
    parser.add_argument(
        "--gate", choices=["on", "off"], default=None, help="override data_quality.gate"
    )
    parser.add_argument("--offline", action="store_true", help="never call a model")
    parser.add_argument("--results-out", type=Path, default=None)
    args = parser.parse_args(argv)

    root = root_dir()
    model = None if args.offline else make_model()
    overrides = step_overrides(load_rules(root), has_model=model is not None)
    if args.gate is not None:
        overrides.setdefault("proof", {})["data_quality_gate"] = args.gate == "on"
    result = run_usecase(
        root / "usecase" / "usecase.yaml",
        data_dir=args.data_dir,
        model=model,
        overrides=overrides,
        unattended=args.results_out is not None,
        results_out=args.results_out,
    )
    return 1 if result.record.status == "failed" else 0


if __name__ == "__main__":
    raise SystemExit(main())
