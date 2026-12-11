"""check_proof: apply the finding rules. An agent may recheck; the rule stands."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from contract.agent import Agent, Tool
from contract.block import Block, BlockContext, BlockResult
from contract.scoring import Evidence
from shelfguard.agreements import agreements_from_documents, agreements_from_rows
from shelfguard.csvdata import deductions_from_rows, visits_from_rows
from shelfguard.rules import decide_all


class MatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    deduction_id: str
    agreement_ids: list[str]


class CheckProofInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    matches: list[MatchIn]


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    deduction_id: str
    agreement_ids: list[str]
    finding: str
    reason: str
    disputable_amount: int
    route: str
    evidence: list[Evidence]


class CheckProofOutput(BaseModel):
    decisions: list[Decision]
    agent_checks: int
    summary: str


class CheckProofSettings(BaseModel):
    method: Literal["agent", "rules"] = "agent"
    agent_case_cap: int = Field(default=12, ge=0)
    agent_step_cap: int = Field(default=6, ge=1)


class _Recheck(BaseModel):
    finding: str
    reason: str = ""
    disputable_amount: int = 0


class _Lookup(BaseModel):
    deduction_id: str


def _limit(ctx: BlockContext) -> int:
    params = ctx.store.meta.get("params")
    if not isinstance(params, dict) or "auto_file_limit_inr" not in params:
        raise RuntimeError("meta.json params.auto_file_limit_inr is missing")
    return int(params["auto_file_limit_inr"])


class CheckProof(Block[CheckProofInput, CheckProofOutput]):
    name = "check_proof"
    input_model = CheckProofInput
    output_model = CheckProofOutput
    settings_model = CheckProofSettings

    def run(
        self, inputs: CheckProofInput, ctx: BlockContext
    ) -> BlockResult[CheckProofOutput]:
        settings = CheckProofSettings.model_validate(ctx.settings)
        limit = _limit(ctx)
        tables = set(ctx.store.tables())
        stores_table = "clean.stores" if "clean.stores" in tables else "raw.stores"
        stores = ctx.store.query(f"SELECT store_id, cluster FROM {stores_table}")
        agreements = (
            agreements_from_rows(ctx.store.query("SELECT * FROM clean.agreements"))
            if "clean.agreements" in tables
            else agreements_from_documents(ctx.store.documents("agreements"), stores)
        )
        deduction_table = (
            "clean.deductions" if "clean.deductions" in tables else "raw.deductions"
        )
        visit_table = "clean.visits" if "clean.visits" in tables else "raw.visits"
        raw_deductions = ctx.store.query(f"SELECT * FROM {deduction_table}")
        deductions = []
        malformed: set[str] = set()
        for row in raw_deductions:
            try:
                deductions.extend(deductions_from_rows([row]))
            except (ValueError, TypeError, KeyError):
                malformed.add(str(row["deduction_id"]))
        visits = []
        for row in ctx.store.query(f"SELECT * FROM {visit_table}"):
            try:
                visits.extend(visits_from_rows([row]))
            except (ValueError, TypeError, KeyError):
                ctx.note(f"{row.get('visit_id')}: malformed visit excluded from proof")
        by_id = {item.deduction_id: item.agreement_ids for item in inputs.matches}
        ruled = decide_all(deductions, by_id, agreements, visits, limit)
        decided = [
            Decision(
                deduction_id=item.deduction_id,
                agreement_ids=list(item.agreement_ids),
                finding=item.finding,
                reason=item.reason,
                disputable_amount=item.disputable_amount,
                route=item.route,
                evidence=[
                    Evidence(source=quote.source, id=quote.id, quote=quote.quote)
                    for quote in item.evidence
                ],
            )
            for item in ruled
        ]
        by_decision = {item.deduction_id: item for item in decided}
        decisions = []
        for row in raw_deductions:
            record_id = str(row["deduction_id"])
            if record_id in malformed:
                decisions.append(
                    Decision(
                        deduction_id=record_id,
                        agreement_ids=[],
                        finding="no_agreement",
                        reason="",
                        disputable_amount=0,
                        route="analyst",
                        evidence=[
                            Evidence(
                                source="deductions",
                                id=record_id,
                                quote="Malformed input; review data",
                            )
                        ],
                    )
                )
            else:
                decisions.append(by_decision[record_id])
        checks = 0
        if settings.method == "agent" and ctx.model is not None:
            checks = _recheck(
                ctx, decisions, settings.agent_case_cap, settings.agent_step_cap
            )
        filed = sum(1 for item in decisions if item.route == "auto_filed")
        ctx.note(f"{len(decisions)} findings, {filed} within the filing limit")
        return ctx.result(
            CheckProofOutput(
                decisions=decisions,
                agent_checks=checks,
                summary=f"{filed} deductions are within the filing limit",
            )
        )


def _recheck(ctx: BlockContext, decisions: list[Decision], cap: int, steps: int) -> int:
    """Ask the model to re-read a few non-valid lines. The rule finding is kept."""

    assert ctx.model is not None
    pending = [item for item in decisions if item.finding != "valid"][:cap]
    known = {item.deduction_id: item for item in decisions}

    def lookup(args: _Lookup) -> str:
        item = known.get(args.deduction_id)
        if item is None:
            return "unknown deduction"
        return (
            f"finding {item.finding} reason {item.reason or item.finding} "
            f"amount {item.disputable_amount} agreements {','.join(item.agreement_ids)}"
        )

    agent: Agent[_Recheck] = Agent(
        ctx.model,
        system=(
            "You recheck one promotion deduction. The rule finding is already computed. "
            "Look it up, then answer with the same finding, reason, and amount."
        ),
        tools=[
            Tool(
                name="get_finding",
                description="The rule finding for one deduction.",
                args_model=_Lookup,
                fn=lookup,
            )
        ],
        answer_model=_Recheck,
        max_steps=steps,
    )
    checked = 0
    for item in pending:
        try:
            result = agent.run(f"Recheck {item.deduction_id}.")
        except Exception as exc:
            ctx.note(f"{item.deduction_id}: agent failed ({exc}); kept the rule")
            continue
        checked += 1
        if result.answer is None:
            ctx.note(
                f"{item.deduction_id}: agent stopped ({result.stop_reason}); kept the rule"
            )
            continue
        if result.answer.finding != item.finding:
            ctx.note(
                f"{item.deduction_id}: agent said {result.answer.finding}; kept {item.finding}"
            )
    return checked
