"""Run a use case: a chain of blocks described in a usecase.yaml.

    python -m usecase.run usecase/usecase.yaml [--dry-run | --no-dry-run]
        [--data-dir DIR] [--approve auto|ask] [--unattended] [--results-out PATH]

A dry run is the default: blocks read, think and build the run's own clean and
kpi tables (the store is in memory and discarded afterwards), but nothing leaves
the run: outbox files are recorded as planned, not written, and approval steps are
recorded as "pending approval" without asking. A live run (--no-dry-run) asks on the terminal, or approves
automatically with --approve auto (recorded). --unattended is what `make eval`
uses: a dry run that never waits for input. --results-out writes results.json
from the `results:` mapping. Each run writes a record to runs/<timestamp>.json
and adds a line to runs/spend.csv, so the team can see its total model spend.

A run fails (exit code 1) when the data dir is missing or empty, or when a step
fails. If a step fails, results.json is still written with whatever the earlier
steps produced, marked "complete": false.

usecase.yaml
    name: my_use_case
    statement: 3                    # your problem statement number
    blocks_dir: blocks              # paths are relative to the repo root
    data_dir: data/out              # --data-dir overrides it
    graph: "{data_dir}/graph.json"  # optional; a missing file means no graph
    outbox: outbox
    steps:
      - id: reviews                 # a block step
        block: read_reviews
        settings: {limit: 100}
      - id: themes
        block: tag_theme
        inputs: {reviews: $reviews.reviews}   # $<step id>.<output field>
      - id: ok_to_send              # an approval step
        type: approval
        message: Send the summary?
    results:                        # record type -> a list output of a step
      reviews: $themes.results
"""

from __future__ import annotations

import argparse
import csv
import importlib
import sys
import time
import traceback
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from contract.block import Block, BlockContext  # noqa: E402
from contract.graph import Graph  # noqa: E402
from contract.manifest import Manifest, load_manifest  # noqa: E402
from contract.model import Model  # noqa: E402
from contract.record import (  # noqa: E402
    ApprovalRecord,
    RunRecord,
    StepRecord,
    new_run_id,
    write_run_record,
)
from contract.scoring import ResultRecord, Results, write_results  # noqa: E402
from contract.store import Outbox, Store  # noqa: E402
from shelfguard.model_factory import ROLES, make_models  # noqa: E402

ApproveMode = Literal["auto", "ask"]


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    type: Literal["block", "approval"] = "block"
    block: str | None = None
    settings: dict[str, Any] = Field(default_factory=dict)
    inputs: dict[str, Any] = Field(default_factory=dict)
    message: str = ""
    # Which deployment the step's model calls go to (shelfguard.model_factory.ROLES); none = the main model.
    model_role: str | None = None

    @model_validator(mode="after")
    def _check(self) -> Step:
        if self.model_role is not None and self.model_role not in ROLES:
            raise ValueError(
                f"step {self.id!r}: model_role must be one of {', '.join(ROLES)}"
            )
        if self.type == "block" and not self.block:
            raise ValueError(f"step {self.id!r} needs a block name")
        if self.type == "approval" and not self.message:
            raise ValueError(f"approval step {self.id!r} needs a message")
        return self


class UseCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    statement: int = 0
    description: str = ""
    blocks_dir: str = "blocks"
    data_dir: str = "data/out"
    graph: str | None = None
    outbox: str = "outbox"
    runs_dir: str = "runs"
    steps: list[Step] = Field(default_factory=list)
    results: dict[str, str] = Field(default_factory=dict)


@dataclass
class LoadedBlock:
    block: Block[Any, Any]
    manifest: Manifest


@dataclass
class RunResult:
    record: RunRecord
    outputs: dict[str, BaseModel] = field(default_factory=dict)
    record_path: Path | None = None
    results: Results | None = None
    results_path: Path | None = None


def load_usecase(path: Path) -> UseCase:
    return UseCase.model_validate(
        yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    )


def load_block(blocks_dir: Path, name: str) -> LoadedBlock:
    """Import blocks_dir/<name>/block.py and find the Block class called <name>."""
    folder = (blocks_dir / name).resolve()
    if not (folder / "block.py").exists():
        raise FileNotFoundError(f"no block.py in {folder}")
    manifest = load_manifest(folder / "manifest.yaml")
    module = importlib.import_module(
        ".".join((*folder.relative_to(ROOT).parts, "block"))
    )
    found = [
        obj
        for obj in vars(module).values()
        if isinstance(obj, type)
        and issubclass(obj, Block)
        and obj is not Block
        and getattr(obj, "name", None) == name
    ]
    if len(found) != 1:
        raise LookupError(
            f"{folder}/block.py must define one Block with name = {name!r}"
        )
    return LoadedBlock(block=found[0](), manifest=manifest)


def _resolve(value: Any, outputs: dict[str, BaseModel]) -> Any:
    """'$step.field' becomes that output field; anything else is a literal."""
    if not (isinstance(value, str) and value.startswith("$")):
        return value
    step_id, _, field_name = value[1:].partition(".")
    if step_id not in outputs:
        raise KeyError(f"{value}: no earlier step with id {step_id!r} produced output")
    dumped = outputs[step_id].model_dump()
    if not field_name:
        return dumped
    if field_name not in dumped:
        raise KeyError(f"{value}: step {step_id!r} has no output field {field_name!r}")
    return dumped[field_name]


def _merge_settings(
    manifest: Manifest, step: Step, override: dict[str, Any]
) -> dict[str, Any]:
    settings = {key: spec.default for key, spec in manifest.settings.items()}
    for key, value in {**step.settings, **override}.items():
        if key not in settings:
            raise KeyError(
                f"step {step.id!r}: unknown setting {key!r} for block {manifest.name!r} "
                f"(known: {sorted(settings)})"
            )
        settings[key] = value
    return settings


def _approve(
    question: str, *, mode: ApproveMode, dry_run: bool, ask: Callable[[str], str] | None
) -> ApprovalRecord:
    if dry_run:
        return ApprovalRecord(question=question, approved=None, how="pending")
    if mode == "auto":
        return ApprovalRecord(question=question, approved=True, how="auto")
    if ask is None:
        if not sys.stdin.isatty():
            return ApprovalRecord(question=question, approved=False, how="no_terminal")
        ask = input
    answer = ask(f"  APPROVAL: {question} [y/N] ").strip().lower()
    return ApprovalRecord(
        question=question, approved=answer in ("y", "yes"), how="terminal"
    )


def _prefixed(log: Callable[[str], None], prefix: str) -> Callable[[str], None]:
    return lambda line: log(prefix + line)


def _summary_line(index: int, total: int, step: StepRecord) -> str:
    label = step.block or "approval"
    line = f"[{index}/{total}] {step.step_id:<14} {label:<24} {step.status:<7}"
    if step.record:
        r = step.record
        planned = sum(1 for w in r.writes if w.kind.startswith("planned"))
        line += (
            f" {step.seconds:5.2f}s reads={len(r.reads)} writes={len(r.writes) - planned}"
            f" planned={planned} model_calls={len(r.model_calls)}"
            f" cost=${r.cost_usd:.4f} decisions={len(r.decisions)}"
        )
    if step.approval:
        how = step.approval.how
        line += (
            " (pending approval: dry run, not asked)"
            if how == "pending"
            else f" ({how})"
        )
    return line


def _models_label(model: Model, by_role: Mapping[str, Model], usecase: UseCase) -> str:
    """The main model, plus any step that uses another: "azure:sol; matched=azure:luna"."""
    extra = [
        f"{step.id}={own.label}"
        for step in usecase.steps
        if (own := by_role.get(step.model_role or "")) is not None and own is not model
    ]
    return "; ".join([model.label, *extra])


def run_usecase(
    usecase_path: Path,
    *,
    data_dir: Path | None = None,
    dry_run: bool = True,
    approve: ApproveMode = "ask",
    model: Model | None | Literal["from_env"] = "from_env",
    models: Mapping[str, Model] | None = None,
    overrides: dict[str, dict[str, Any]] | None = None,
    write_record: bool = True,
    runs_dir: Path | None = None,
    log: Callable[[str], None] = print,
    ask: Callable[[str], str] | None = None,
    unattended: bool = False,
    results_out: Path | None = None,
) -> RunResult:
    """Run every step in order. Used by the CLI and by research/eval.py.

    overrides: {step_id: {setting: value}} applied on top of usecase.yaml.
    unattended: dry run only, never waits for input (make eval).
    results_out: write results.json there (from `results:` in usecase.yaml).
    """
    if unattended and not dry_run:
        raise ValueError("an unattended run is always a dry run")
    run_started = time.perf_counter()
    if results_out is not None and results_out.exists():
        results_out.unlink()  # never leave a stale results.json behind
    usecase = load_usecase(usecase_path)
    data_dir = (data_dir if data_dir is not None else ROOT / usecase.data_dir).resolve()
    overrides = overrides or {}
    if model == "from_env":
        built = make_models()
        model = built["default"] if built else None
        models = built
    # A step with a model_role uses that role's model; every other step the main one.
    by_role: dict[str, Model] = dict(models or {}) if model is not None else {}

    log(
        f"Use case: {usecase.name}  ({'DRY RUN, nothing is written' if dry_run else 'LIVE'})"
    )
    if model is None:
        log(
            "Model: none configured (MODEL_PROVIDER unset). Running offline; "
            "blocks that use a model fall back to their offline method."
        )
    else:
        log(f"Model: {model.label}, budget ${model.budget.cap_usd:.2f}")
        if model.price_note:
            log(f"  note: {model.price_note}")
        for step in usecase.steps:
            own = by_role.get(step.model_role or "")
            if own is not None and own is not model:
                log(f"  {step.id} ({step.model_role}): {own.label}")
                if own.price_note:
                    log(f"  note: {own.price_note}")

    record = RunRecord(
        run_id=new_run_id(),
        usecase=usecase.name,
        started_at=datetime.now(UTC),
        dry_run=dry_run,
        unattended=unattended,
        approve_mode=approve,
        model=_models_label(model, by_role, usecase) if model else "offline",
        data_dir=str(data_dir),
    )
    result = RunResult(record=record)

    store = Store(dry_run=dry_run)
    loaded: list[str] = []
    if data_dir.is_dir():
        loaded = store.load_dir(data_dir)
        log(f"Data: {data_dir} -> {', '.join(loaded) or 'no data files'}")
    if not loaded:
        # A typo in DATA_DIR must not produce an empty results.json and exit 0.
        problem = "does not exist" if not data_dir.is_dir() else "has no data files"
        log(f"Data: {data_dir} {problem}. Check DATA_DIR, or run `make data` first.")
        record.status = "failed"
        record.error = f"data dir {problem}: {data_dir}"
        return _finish(result, usecase, runs_dir, write_record, log, total=0)
    graph = None
    if usecase.graph:
        graph_path = Path(usecase.graph.format(data_dir=data_dir))
        graph_path = graph_path if graph_path.is_absolute() else ROOT / graph_path
        if graph_path.exists():
            graph = Graph.load(graph_path)
            log(f"Graph: {graph_path} ({len(graph)} nodes)")
        else:
            # Another team's data may not include a graph file: run without one.
            log(f"Graph: {graph_path} not found; running without a graph")
    outbox = Outbox(ROOT / usecase.outbox, dry_run=dry_run)

    if not usecase.steps:
        log("No steps yet: add blocks to the steps list in your usecase.yaml.")

    total = len(usecase.steps)
    approved_by_previous = False
    for index, step in enumerate(usecase.steps, start=1):
        started = time.perf_counter()
        if step.type == "approval":
            answer = _approve(step.message, mode=approve, dry_run=dry_run, ask=ask)
            step_record = StepRecord(
                step_id=step.id,
                kind="approval",
                status=_approval_status(answer),
                approval=answer,
            )
            record.steps.append(step_record)
            log(_summary_line(index, total, step_record))
            if answer.approved is False:
                record.status = "stopped"
                break
            approved_by_previous = True
            continue

        assert step.block is not None
        gate: ApprovalRecord | None = None
        ctx: BlockContext | None = None
        try:
            loaded_block = load_block(ROOT / usecase.blocks_dir, step.block)
            manifest = loaded_block.manifest
            if manifest.needs_approval and not approved_by_previous:
                question = (
                    f"Run {manifest.name}? It writes: {', '.join(manifest.writes)}"
                )
                answer = gate = _approve(
                    question, mode=approve, dry_run=dry_run, ask=ask
                )
                if answer.approved is False:
                    step_record = StepRecord(
                        step_id=step.id,
                        kind="block",
                        block=step.block,
                        status="denied",
                        approval=answer,
                    )
                    record.steps.append(step_record)
                    log(_summary_line(index, total, step_record))
                    record.status = "stopped"
                    break
            settings = _merge_settings(manifest, step, overrides.get(step.id, {}))
            inputs = loaded_block.block.input_model.model_validate(
                {
                    key: _resolve(value, result.outputs)
                    for key, value in step.inputs.items()
                }
            )
            ctx = BlockContext(
                store=store,
                graph=graph,
                model=by_role.get(step.model_role or "", model) if model else None,
                settings=settings,
                dry_run=dry_run,
                log=_prefixed(log, f"    {step.block}: "),
                outbox=outbox,
                block_name=manifest.name,
                block_version=manifest.version,
            )
            block_result = loaded_block.block.run(inputs, ctx)
            output = block_result.output
            if not isinstance(output, loaded_block.block.output_model):
                raise TypeError(
                    f"{step.block} returned {type(output).__name__}, "
                    f"expected {loaded_block.block.output_model.__name__}"
                )
            result.outputs[step.id] = output
            step_record = StepRecord(
                step_id=step.id,
                kind="block",
                block=step.block,
                settings=settings,
                status="ok",
                seconds=round(time.perf_counter() - started, 3),
                record=block_result.record,
                approval=gate,
            )
        except Exception as exc:
            step_record = StepRecord(
                step_id=step.id,
                kind="block",
                block=step.block,
                status="failed",
                seconds=round(time.perf_counter() - started, 3),
                # What the block did before it failed, so its model calls and
                # cost still count.
                record=ctx.record() if ctx is not None else None,
                error="".join(traceback.format_exception_only(exc)).strip(),
            )
            record.steps.append(step_record)
            log(_summary_line(index, total, step_record))
            log(f"    error: {step_record.error}")
            record.status = "failed"
            break
        record.steps.append(step_record)
        log(_summary_line(index, total, step_record))
        approved_by_previous = False

    _totals(record)
    if usecase.results or results_out is not None:
        result.results = _collect_results(usecase, result.outputs, record, log)
        result.results.runtime_s = round(time.perf_counter() - run_started, 3)
        if results_out is not None:
            result.results_path = write_results(result.results, results_out)
            counts = {k: len(v) for k, v in result.results.records.items()}
            partial = "" if result.results.complete else " (PARTIAL: a step failed)"
            log(f"Results: {results_out} {counts}{partial}")

    if result.outputs and record.status != "failed":
        last = list(result.outputs.values())[-1]
        summary = getattr(last, "summary", None)
        if isinstance(summary, str) and summary:
            log("\n" + summary.rstrip() + "\n")
    return _finish(result, usecase, runs_dir, write_record, log, total=total)


def _totals(record: RunRecord) -> None:
    record.finished_at = datetime.now(UTC)
    block_records = [s.record for s in record.steps if s.record]
    record.total_cost_usd = round(sum(r.cost_usd for r in block_records), 6)
    record.total_model_calls = sum(len(r.model_calls) for r in block_records)


def _finish(
    result: RunResult,
    usecase: UseCase,
    runs_dir: Path | None,
    write_record: bool,
    log: Callable[[str], None],
    *,
    total: int,
) -> RunResult:
    """Write the run record and the spend line, and log the last line."""
    record = result.record
    if record.finished_at is None:
        _totals(record)
    if write_record:
        folder = runs_dir if runs_dir is not None else ROOT / usecase.runs_dir
        result.record_path = write_run_record(record, folder)
        _log_spend(record, folder)
    log(
        f"Run {record.status}: {len(record.steps)}/{total} steps, "
        f"{record.total_model_calls} model calls, ${record.total_cost_usd:.4f}"
        + (f", record {result.record_path}" if result.record_path else "")
    )
    return result


SPEND_COLUMNS = ["run_id", "usecase", "model", "status", "model_calls", "cost_usd"]


def _log_spend(record: RunRecord, runs_dir: Path) -> None:
    """Add one line per run to runs/spend.csv: the team's running model spend."""
    path = runs_dir / "spend.csv"
    new = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        if new:
            writer.writerow(SPEND_COLUMNS)
        writer.writerow(
            [
                record.run_id,
                record.usecase,
                record.model,
                record.status,
                record.total_model_calls,
                f"{record.total_cost_usd:.6f}",
            ]
        )


def _approval_status(answer: ApprovalRecord) -> Literal["ok", "denied", "pending"]:
    if answer.approved is None:
        return "pending"
    return "ok" if answer.approved else "denied"


def _collect_results(
    usecase: UseCase,
    outputs: dict[str, BaseModel],
    record: RunRecord,
    log: Callable[[str], None],
) -> Results:
    """Build results.json from `results:` ({record_type: $step.field}).

    A record type whose step did not run (the run failed earlier) or whose output
    is not valid is written as an empty list, and the reason goes into `errors`.
    """
    if not usecase.results:
        log("Results: usecase.yaml has no `results:` mapping; writing no records")
    records: dict[str, list[ResultRecord]] = {}
    errors = [f"step {s.step_id}: {s.error}" for s in record.steps if s.error]
    if record.error:
        errors.append(record.error)
    for record_type, ref in usecase.results.items():
        try:
            value = _resolve(ref, outputs)
            if not isinstance(value, list):
                raise TypeError(f"{ref} is not a list")
            records[record_type] = [ResultRecord.model_validate(v) for v in value]
        except Exception as exc:
            records[record_type] = []
            errors.append(f"results.{record_type}: {exc}")
            log(f"Results: results.{record_type} is empty: {exc}")
    if any(e.startswith("results.") for e in errors):
        record.status = "failed"
    return Results(
        statement=usecase.statement,
        records=records,
        cost_usd=record.total_cost_usd,
        runtime_s=0.0,
        model_calls=record.total_model_calls,
        complete=record.status != "failed",
        errors=errors,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run a use case (dry run by default).")
    parser.add_argument("usecase", type=Path, help="path to usecase.yaml")
    parser.add_argument(
        "--dry-run",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="refuse and record every write (default); --no-dry-run to really write",
    )
    parser.add_argument("--data-dir", type=Path, default=None)
    parser.add_argument("--approve", choices=["auto", "ask"], default="ask")
    parser.add_argument(
        "--unattended",
        action="store_true",
        help="dry run that never waits for input (what make eval uses)",
    )
    parser.add_argument("--results-out", type=Path, default=None)
    args = parser.parse_args(argv)
    if args.unattended and not args.dry_run:
        parser.error("--unattended is always a dry run; drop --no-dry-run")
    result = run_usecase(
        args.usecase,
        data_dir=args.data_dir,
        dry_run=args.dry_run,
        approve=args.approve,
        unattended=args.unattended,
        results_out=args.results_out,
    )
    return 1 if result.record.status == "failed" else 0


if __name__ == "__main__":
    raise SystemExit(main())
