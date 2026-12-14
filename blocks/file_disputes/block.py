"""file_disputes: write an evidence pack, or leave the line for the analyst.

There is no approval step. A pack is filed on its own only when the finding is
invalid or partial and the disputable amount is within the limit from meta.json.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from contract.block import Block, BlockContext, BlockResult, NoSettings
from contract.scoring import Evidence


class DecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    deduction_id: str
    agreement_ids: list[str]
    finding: str
    reason: str
    disputable_amount: float
    route: str
    evidence: list[Evidence]


class FileDisputesInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decisions: list[DecisionIn]


class FileDisputesOutput(BaseModel):
    filed: int
    analyst: int
    left_alone: int
    summary: str


def _pack(item: DecisionIn) -> str:
    lines = [
        f"# {item.deduction_id}",
        "",
        f"Finding: {item.finding}",
        f"Reason: {item.reason or item.finding}",
        f"Disputable amount: INR {item.disputable_amount}",
        f"Route: {item.route}",
        "",
    ]
    for quote in item.evidence:
        text = quote.quote or ""
        lines.append(f"- {quote.source} {quote.id}: {text}".rstrip())
    return "\n".join(lines) + "\n"


class FileDisputes(Block[FileDisputesInput, FileDisputesOutput]):
    name = "file_disputes"
    input_model = FileDisputesInput
    output_model = FileDisputesOutput
    settings_model = NoSettings

    def run(
        self, inputs: FileDisputesInput, ctx: BlockContext
    ) -> BlockResult[FileDisputesOutput]:
        filed = analyst = left = 0
        for item in inputs.decisions:
            if item.route == "none":
                left += 1
                continue
            name = f"{'dispute' if item.route == 'auto_filed' else 'analyst'}-{item.deduction_id}.md"
            if item.route == "auto_filed":
                filed += 1
            else:
                analyst += 1
            ctx.decide(item.deduction_id, item.route, item.reason or item.finding)
            if ctx.outbox is None:
                continue
            ctx.outbox.write(name, _pack(item))
        if ctx.dry_run:
            ctx.note("dry run: evidence packs were recorded, not written")
        summary = f"Filed {filed}. Analyst queue {analyst}. Left alone {left}."
        return ctx.result(
            FileDisputesOutput(
                filed=filed, analyst=analyst, left_alone=left, summary=summary
            )
        )
