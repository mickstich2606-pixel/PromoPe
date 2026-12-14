"""track_outcomes: the ledger that becomes results.json."""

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


class TrackOutcomesInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decisions: list[DecisionIn]


class DeductionResult(BaseModel):
    """One record of type "deductions" in results.json."""

    deduction_id: str
    agreement_ids: list[str]
    finding: str
    reason: str
    disputable_amount: float
    route: str
    evidence: list[Evidence]


class TrackOutcomesOutput(BaseModel):
    results: list[DeductionResult]
    summary: str


class TrackOutcomes(Block[TrackOutcomesInput, TrackOutcomesOutput]):
    name = "track_outcomes"
    input_model = TrackOutcomesInput
    output_model = TrackOutcomesOutput
    settings_model = NoSettings

    def run(
        self, inputs: TrackOutcomesInput, ctx: BlockContext
    ) -> BlockResult[TrackOutcomesOutput]:
        results = [
            DeductionResult(
                deduction_id=item.deduction_id,
                agreement_ids=list(item.agreement_ids),
                finding=item.finding,
                reason=item.reason,
                disputable_amount=item.disputable_amount,
                route=item.route,
                evidence=list(item.evidence),
            )
            for item in sorted(inputs.decisions, key=lambda item: item.deduction_id)
        ]
        filed = sum(
            item.disputable_amount for item in results if item.route == "auto_filed"
        )
        filed_n = sum(1 for item in results if item.route == "auto_filed")
        analyst = sum(1 for item in results if item.route == "analyst")
        left = sum(1 for item in results if item.route == "none")
        ctx.store.write(
            "kpi.ledger",
            [
                {
                    "deduction_id": item.deduction_id,
                    "finding": item.finding,
                    "reason": item.reason,
                    "disputable_amount": item.disputable_amount,
                    "route": item.route,
                }
                for item in results
            ],
        )
        summary = (
            f"Filed automatically: {filed_n} deductions, INR {filed:,}. "
            f"Analyst queue: {analyst}. Valid, left alone: {left}."
        )
        ctx.note(summary)
        return ctx.result(TrackOutcomesOutput(results=results, summary=summary))
