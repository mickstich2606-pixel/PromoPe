"""The run record: what every block did, written to runs/<timestamp>.json.

A block never writes the record itself. The store, the model and the outbox log
what happens; `BlockContext.result()` collects that into a `BlockRecord`, and the
runner gathers the block records into one `RunRecord` per run.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field


class ModelCall(BaseModel):
    """One call to a language model."""

    provider: str
    model_id: str
    purpose: str = ""
    input_tokens: int
    output_tokens: int
    cost_usd: float
    repaired: bool = False


class StoreEvent(BaseModel):
    """One read or write against the store or the outbox."""

    kind: Literal[
        "load", "read", "write", "planned_write", "file_write", "planned_file_write"
    ]
    target: str
    rows: int | None = None
    detail: str = ""


class Decision(BaseModel):
    """A choice the block made that a reviewer may want to check."""

    subject: str
    decision: str
    reason: str


class BlockRecord(BaseModel):
    """What one block did during one run."""

    block: str
    version: str = ""
    dry_run: bool
    reads: list[StoreEvent] = Field(default_factory=list)
    writes: list[StoreEvent] = Field(default_factory=list)
    model_calls: list[ModelCall] = Field(default_factory=list)
    cost_usd: float = 0.0
    decisions: list[Decision] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class ApprovalRecord(BaseModel):
    """The answer to an approval step."""

    question: str
    approved: bool | None = Field(description="None: pending (dry run, not asked)")
    how: Literal["terminal", "auto", "pending", "no_terminal"]


class StepRecord(BaseModel):
    """One step of a use case run."""

    step_id: str
    kind: Literal["block", "approval"]
    block: str | None = None
    settings: dict[str, Any] = Field(default_factory=dict)
    status: Literal["ok", "failed", "denied", "pending", "skipped"]
    seconds: float = 0.0
    record: BlockRecord | None = None
    approval: ApprovalRecord | None = None
    error: str | None = None


class RunRecord(BaseModel):
    """Everything one run of a use case did."""

    run_id: str
    usecase: str
    started_at: datetime
    finished_at: datetime | None = None
    dry_run: bool
    unattended: bool = False
    approve_mode: Literal["auto", "ask"]
    model: str
    data_dir: str
    status: Literal["ok", "stopped", "failed"] = "ok"
    error: str | None = None
    steps: list[StepRecord] = Field(default_factory=list)
    total_cost_usd: float = 0.0
    total_model_calls: int = 0


def new_run_id() -> str:
    """A timestamp id, safe to use in a file name."""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H-%M-%S-%fZ")


def write_run_record(record: RunRecord, runs_dir: Path) -> Path:
    """Write the record to runs_dir/<run_id>.json and return the path."""
    runs_dir.mkdir(parents=True, exist_ok=True)
    path = runs_dir / f"{record.run_id}.json"
    path.write_text(record.model_dump_json(indent=2), encoding="utf-8")
    return path
