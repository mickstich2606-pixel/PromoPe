"""The block contract.

A block is one step of a use case. It declares typed input, output and settings
models, and implements `run(inputs, ctx)`. Everything external comes in through
`ctx` (store, graph, model, settings, dry_run, log, outbox). A block never opens
a connection, never reads an environment variable and never imports another block.

    class MyBlock(Block[MyInput, MyOutput]):
        name = "my_block"
        input_model = MyInput
        output_model = MyOutput
        settings_model = MySettings

        def run(self, inputs: MyInput, ctx: BlockContext) -> BlockResult[MyOutput]:
            settings = MySettings.model_validate(ctx.settings)
            rows = ctx.store.query("SELECT ...")
            ctx.decide("P014", "flagged", "complaint rate rose from 8% to 41%")
            return ctx.result(MyOutput(...))
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, ClassVar, Generic, TypeVar

from pydantic import BaseModel

from contract.graph import Graph
from contract.model import Model
from contract.record import BlockRecord, Decision
from contract.store import Outbox, Store

InT = TypeVar("InT", bound=BaseModel)
OutT = TypeVar("OutT", bound=BaseModel)


class NoSettings(BaseModel):
    """For blocks without settings."""


class BlockResult(BaseModel, Generic[OutT]):
    """What a block returns: its output and the record of what it did."""

    output: OutT
    record: BlockRecord


@dataclass
class BlockContext:
    """Everything a block may use. The runner builds one per step."""

    store: Store
    graph: Graph | None = None
    model: Model | None = None
    settings: dict[str, Any] = field(default_factory=dict)
    dry_run: bool = True
    log: Callable[[str], None] = print
    outbox: Outbox | None = None
    block_name: str = ""
    block_version: str = ""
    decisions: list[Decision] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    _starts: tuple[int, int, int] = field(init=False, default=(0, 0, 0))

    def __post_init__(self) -> None:
        # Remember where the shared logs stood, so result() records only this step.
        self._starts = (
            len(self.store.events),
            len(self.model.calls) if self.model else 0,
            len(self.outbox.events) if self.outbox else 0,
        )

    def decide(self, subject: str, decision: str, reason: str) -> None:
        """Record a decision a reviewer may want to check."""
        self.decisions.append(
            Decision(subject=subject, decision=decision, reason=reason)
        )

    def note(self, text: str) -> None:
        """Log a line and keep it in the record."""
        self.notes.append(text)
        self.log(text)

    def result(self, output: OutT) -> BlockResult[OutT]:
        """Wrap the output with the record of this step."""
        return BlockResult(output=output, record=self.record())

    def record(self) -> BlockRecord:
        """The record of this step so far. The runner also uses it when a block
        fails, so model calls made before the failure are still counted."""
        store_start, model_start, outbox_start = self._starts
        events = self.store.events[store_start:]
        if self.outbox:
            events = events + self.outbox.events[outbox_start:]
        calls = self.model.calls[model_start:] if self.model else []
        record = BlockRecord(
            block=self.block_name,
            version=self.block_version,
            dry_run=self.dry_run,
            reads=[e for e in events if e.kind in ("read", "load")],
            writes=[e for e in events if e.kind not in ("read", "load")],
            model_calls=list(calls),
            cost_usd=round(sum(c.cost_usd for c in calls), 6),
            decisions=list(self.decisions),
            notes=list(self.notes),
        )
        return record


class Block(ABC, Generic[InT, OutT]):
    """Base class for every block. See the module docstring."""

    name: ClassVar[str]
    input_model: ClassVar[type[BaseModel]]
    output_model: ClassVar[type[BaseModel]]
    settings_model: ClassVar[type[BaseModel]] = NoSettings

    @abstractmethod
    def run(self, inputs: InT, ctx: BlockContext) -> BlockResult[OutT]:
        """Do the work. Read through ctx, write through ctx, return ctx.result(...)."""


def make_context(
    *,
    store: Store | None = None,
    graph: Graph | None = None,
    model: Model | None = None,
    settings: dict[str, Any] | None = None,
    dry_run: bool = True,
    outbox_dir: Path | None = None,
    block_name: str = "test",
) -> BlockContext:
    """A context for tests: an in-memory store, no model, quiet log."""
    store = store if store is not None else Store(dry_run=dry_run)
    store.dry_run = dry_run
    outbox = Outbox(outbox_dir, dry_run=dry_run) if outbox_dir is not None else None
    return BlockContext(
        store=store,
        graph=graph,
        model=model,
        settings=dict(settings or {}),
        dry_run=dry_run,
        log=lambda _line: None,
        outbox=outbox,
        block_name=block_name,
    )
