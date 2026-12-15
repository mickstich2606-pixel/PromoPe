"""check_proof: apply the finding rules, then investigate the lines a person must see.

The rules decide every line: the same input always gives the same finding, and
no model is needed for that. On top of the rules:

- the data-quality gate (setting) holds a line built on bad data for REVIEW DATA;
- weekly sales are joined as supporting evidence, and a month where the till
  and the visits disagree is flagged;
- an investigation agent (when a model is configured) takes the lines routed to
  a person, calls read-only tools to pull the deal, the visits, the sales and
  the data-quality issues, recomputes coverage and compliance, and writes the
  analyst brief. It cannot change a finding; a disagreement is flagged.
  With no model, the brief is written from the rule trace.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from contract.agent import Tool
from contract.block import Block, BlockContext, BlockResult
from contract.scoring import Evidence
from shelfguard.agent import NotingAgent
from shelfguard.agreements import agreements_in_store
from shelfguard.csvdata import deductions_from_rows, visits_from_rows
from shelfguard.matching import names_incomplete
from shelfguard.models import AgreementView, Deduction, Visit
from shelfguard.notes import mechanic_shown, visit_out_of_stock
from shelfguard.quality import held_deductions
from shelfguard.rules import (
    REVIEW_DATA,
    _index_visits,
    _visits_by_store,
    coverage_and_compliance,
    decide_all,
    hold_incomplete,
)
from shelfguard.ruleset import RuleSet


class MatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    deduction_id: str
    agreement_ids: list[str]


class QualityIssueIn(BaseModel):
    file: str
    line: int | None = None
    id: str = ""
    kind: str
    severity: str
    detail: str = ""
    impact: str = ""
    agreement_ids: str = ""
    store_id: str = ""
    month: str = ""
    route: str = ""


class CheckProofInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    matches: list[MatchIn]
    quality_issues: list[QualityIssueIn] = Field(default_factory=list)


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    deduction_id: str
    agreement_ids: list[str]
    finding: str
    reason: str
    disputable_amount: int | float
    route: str
    evidence: list[Evidence]
    sales_context: str = ""
    data_quality: str = ""
    signals: list[str] = Field(default_factory=list)
    analyst_brief: str = ""


class AgentStats(BaseModel):
    """How the investigations ended, for the scorecard."""

    investigated: int = 0
    answered: int = 0
    step_cap: int = 0
    budget: int = 0
    model_error: int = 0
    failed: int = 0
    disagreed: int = 0


class CheckProofOutput(BaseModel):
    decisions: list[Decision]
    agent_checks: int
    agent: AgentStats = Field(default_factory=AgentStats)
    summary: str


class CheckProofSettings(BaseModel):
    method: Literal["agent", "rules"] = "agent"
    agent_case_cap: int = Field(default=12, ge=0)
    agent_step_cap: int = Field(default=6, ge=1)
    auto_file_limit_inr: int | None = Field(default=None, ge=0)
    rules: dict[str, Any] = Field(default_factory=dict)
    data_quality_gate: bool = False
    date_order: str = "DMY"
    hold_severities: list[str] = Field(default_factory=lambda: ["error"])


def _limit(ctx: BlockContext, settings: CheckProofSettings) -> int:
    if settings.auto_file_limit_inr is not None:
        return settings.auto_file_limit_inr
    params = ctx.store.meta.get("params")
    if not isinstance(params, dict) or "auto_file_limit_inr" not in params:
        raise RuntimeError("meta.json params.auto_file_limit_inr is missing")
    return int(params["auto_file_limit_inr"])


def _sales_lift(ctx: BlockContext) -> dict[tuple[str, str], dict[str, Any]]:
    if "kpi.sales_lift" not in ctx.store.tables():
        return {}
    return {
        (str(row["agreement_id"]), str(row["month"])): row
        for row in ctx.store.query("SELECT * FROM kpi.sales_lift")
    }


def sales_context(
    agreement_ids: list[str],
    month: str,
    lift: dict[tuple[str, str], dict[str, Any]],
) -> tuple[str, float | None]:
    parts: list[str] = []
    values: list[float] = []
    for agreement_id in agreement_ids:
        row = lift.get((agreement_id, month))
        if row is None:
            continue
        pct = row.get("lift_pct")
        if pct is None:
            parts.append(f"{agreement_id} {month}: {row['units']} units, no baseline")
            continue
        values.append(float(pct))
        parts.append(
            f"{agreement_id} {month}: {row['units_per_week']} units/week vs "
            f"{row['baseline_per_week']} before the deal ({float(pct):+.0f}%)"
        )
    return "; ".join(parts), (min(values) if values else None)


def _store_lift(ctx: BlockContext) -> dict[tuple[str, str, str], float]:
    if "kpi.store_sales_lift" not in ctx.store.tables():
        return {}
    return {
        (str(row["agreement_id"]), str(row["store_id"]), str(row["month"])): float(
            row["lift_pct"]
        )
        for row in ctx.store.query("SELECT * FROM kpi.store_sales_lift")
        if row["lift_pct"] is not None
    }


def _failing_stores(
    agreement: AgreementView, month: str, index: Any, ruleset: RuleSet
) -> list[str]:
    from shelfguard.notes import store_complies

    grouped = _visits_by_store(agreement, month, index)
    return [
        store_id
        for store_id, rows in sorted(grouped.items())
        if rows
        and not store_complies(rows, agreement.mechanic, agreement.shelf_share, ruleset)
    ]


def _signals(
    decision: Decision, lift: float | None, failing_lift: list[tuple[str, float]]
) -> list[str]:
    signals: list[str] = []
    strong = [(store, pct) for store, pct in failing_lift if pct >= 30]
    if decision.reason == "below_compliance" and strong:
        shops = ", ".join(f"{store} {pct:+.0f}%" for store, pct in strong[:3])
        signals.append(
            f"sales_contradict_visits: visits say the deal was not kept, yet sales rose at {shops}"
        )
    if lift is None:
        return signals
    if decision.finding == "valid" and lift < 10:
        signals.append(
            "no_sales_lift: visits say the deal was kept, the till shows no lift"
        )
    return signals


class CheckProof(Block[CheckProofInput, CheckProofOutput]):
    name = "check_proof"
    input_model = CheckProofInput
    output_model = CheckProofOutput
    settings_model = CheckProofSettings

    def run(
        self, inputs: CheckProofInput, ctx: BlockContext
    ) -> BlockResult[CheckProofOutput]:
        settings = CheckProofSettings.model_validate(ctx.settings)
        ruleset = RuleSet.from_mapping(settings.rules)
        limit = _limit(ctx, settings)
        read = agreements_in_store(ctx.store, settings.date_order)
        agreements = read.views
        deductions = deductions_from_rows(
            ctx.store.query("SELECT * FROM raw.deductions")
        )
        visits = visits_from_rows(ctx.store.query("SELECT * FROM raw.visits"))
        by_id = {item.deduction_id: item.agreement_ids for item in inputs.matches}
        issues = [issue.model_dump() for issue in inputs.quality_issues]
        quality_notes = held_deductions(
            issues,
            deductions,
            by_id,
            {item.agreement_id: item.stores for item in agreements},
            settings.hold_severities,
        )
        held = quality_notes if settings.data_quality_gate else None
        ruled = decide_all(
            deductions,
            by_id,
            agreements,
            visits,
            limit,
            ruleset=ruleset,
            held=held,
        )
        by_deduction = {item.deduction_id: item for item in deductions}
        for index_, item in enumerate(ruled):
            if item.agreement_ids:
                continue
            named = names_incomplete(by_deduction[item.deduction_id], read.incomplete)
            if named is not None:
                ruled[index_] = hold_incomplete(
                    item, named.agreement_id, ", ".join(named.missing)
                )
        lift = _sales_lift(ctx)
        store_lift = _store_lift(ctx)
        index = _index_visits(visits)
        agreement_by_id = {item.agreement_id: item for item in agreements}
        month_of = {item.deduction_id: item.month for item in deductions}
        decisions: list[Decision] = []
        for item in ruled:
            context, low = sales_context(
                list(item.agreement_ids), month_of[item.deduction_id], lift
            )
            decision = Decision(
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
                sales_context=context,
                data_quality=quality_notes.get(item.deduction_id, ""),
            )
            failing_lift: list[tuple[str, float]] = []
            if decision.reason == "below_compliance":
                month = month_of[item.deduction_id]
                for agreement_id in decision.agreement_ids:
                    agreement = agreement_by_id.get(agreement_id)
                    if agreement is None:
                        continue
                    for store_id in _failing_stores(agreement, month, index, ruleset):
                        pct = store_lift.get((agreement_id, store_id, month))
                        if pct is not None:
                            failing_lift.append((store_id, pct))
            decision.signals = _signals(decision, low, failing_lift)
            decisions.append(decision)

        links = (
            ctx.store.query("SELECT source, target, type FROM kpi.links")
            if "kpi.links" in ctx.store.tables()
            else []
        )
        toolbox = Toolbox(
            deductions, agreements, visits, decisions, lift, issues, ruleset, links
        )
        for decision in decisions:
            if _needs_person(decision):
                decision.analyst_brief = toolbox.rule_brief(decision.deduction_id)

        checks = 0
        agent_stats = AgentStats()
        if settings.method == "agent" and ctx.model is not None:
            checks = _investigate(
                ctx,
                toolbox,
                decisions,
                settings.agent_case_cap,
                settings.agent_step_cap,
                agent_stats,
            )
            if agent_stats.step_cap:
                ctx.note(
                    f"agent: {agent_stats.step_cap} of {agent_stats.investigated} "
                    f"investigations hit the {settings.agent_step_cap}-step cap"
                )
        filed = sum(1 for item in decisions if item.route == "auto_filed")
        review = sum(1 for item in decisions if item.route == REVIEW_DATA)
        flagged = sum(1 for item in decisions if item.data_quality)
        ctx.note(
            f"{len(decisions)} findings, {filed} within the filing limit; "
            f"{flagged} rest on data with issues"
            + (
                f", {review} held for REVIEW DATA"
                if settings.data_quality_gate
                else " (gate off)"
            )
        )
        return ctx.result(
            CheckProofOutput(
                decisions=decisions,
                agent_checks=checks,
                agent=agent_stats,
                summary=f"{filed} deductions are within the filing limit",
            )
        )


def _needs_person(decision: Decision) -> bool:
    return decision.route in ("analyst", REVIEW_DATA) or bool(decision.signals)


# ---------- the investigation tools (read-only, bounded) ----------


class _DeductionArgs(BaseModel):
    deduction_id: str


class _AgreementArgs(BaseModel):
    agreement_id: str


class _LinkArgs(BaseModel):
    entity_id: str = Field(description="a shop, deal, retailer, cluster or product id")


class _MonthArgs(BaseModel):
    agreement_id: str
    month: str = Field(description="YYYY-MM")


class Toolbox:
    """The facts an investigator may read. Every tool returns a short text."""

    def __init__(
        self,
        deductions: list[Deduction],
        agreements: list[AgreementView],
        visits: list[Visit],
        decisions: list[Decision],
        lift: dict[tuple[str, str], dict[str, Any]],
        issues: list[dict[str, Any]],
        ruleset: RuleSet,
        links: list[dict[str, Any]] | None = None,
    ) -> None:
        self.deductions = {item.deduction_id: item for item in deductions}
        self.agreements = {item.agreement_id: item for item in agreements}
        self.index = _index_visits(visits)
        self.decisions = {item.deduction_id: item for item in decisions}
        self.lift = lift
        self.ruleset = ruleset
        self.issues_by_agreement: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for issue in issues:
            for agreement_id in str(issue.get("agreement_ids") or "").split("|"):
                if agreement_id:
                    self.issues_by_agreement[agreement_id].append(issue)
        # The links graph (build_graph): shop - retailer, shop - cluster,
        # deal - retailer, deal - shop, deal - product, both directions.
        self.neighbours: dict[str, list[tuple[str, str]]] = defaultdict(list)
        for link in links or []:
            source, target = str(link["source"]), str(link["target"])
            kind = str(link["type"])
            self.neighbours[source].append((kind, target))
            self.neighbours[target].append((f"{kind} (from)", source))
        self.calls: list[str] = []

    def tools(self) -> list[Tool]:
        return [
            Tool(
                "get_deduction",
                "The deduction line and the rule finding.",
                _DeductionArgs,
                self.get_deduction,
            ),
            Tool(
                "get_agreement",
                "Effective terms of one deal after amendments, and which file set each term.",
                _AgreementArgs,
                self.get_agreement,
            ),
            Tool(
                "get_visits",
                "Per shop: visits that month, how many showed the mechanic, out of stock, a sample note.",
                _MonthArgs,
                self.get_visits,
            ),
            Tool(
                "compute_coverage",
                "Visited shops, complying shops and the threshold test for a deal and month.",
                _MonthArgs,
                self.compute_coverage,
            ),
            Tool(
                "get_sales",
                "Units per week that month against the weekly baseline before the deal.",
                _MonthArgs,
                self.get_sales,
            ),
            Tool(
                "get_data_quality",
                "Data-quality issues recorded against this deal.",
                _AgreementArgs,
                self.get_data_quality,
            ),
            Tool(
                "get_links",
                "What an id is linked to in the graph: a shop's retailer, cluster and deals; "
                "a deal's shops and products; a retailer's shops and deals. At most 30 links.",
                _LinkArgs,
                self.get_links,
            ),
        ]

    def get_links(self, args: _LinkArgs) -> str:
        self.calls.append("get_links")
        key = args.entity_id.strip().upper()
        found = self.neighbours.get(key) or self.neighbours.get(args.entity_id.strip())
        if not found:
            return f"no links recorded for {args.entity_id}"
        grouped: dict[str, list[str]] = defaultdict(list)
        for kind, other in found:
            grouped[kind].append(other)
        lines = [
            f"{kind}: {', '.join(sorted(others)[:30])}"
            + (f" (+{len(others) - 30} more)" if len(others) > 30 else "")
            for kind, others in sorted(grouped.items())
        ]
        return f"{key} -> " + "; ".join(lines)

    def get_deduction(self, args: _DeductionArgs) -> str:
        self.calls.append("get_deduction")
        deduction = self.deductions.get(args.deduction_id)
        decision = self.decisions.get(args.deduction_id)
        if deduction is None or decision is None:
            return "unknown deduction"
        return (
            f"{deduction.deduction_id} retailer {deduction.retailer_id} month {deduction.month} "
            f"amount {deduction.amount} cited {'|'.join(deduction.stores_cited)}; "
            f"reference: {deduction.reference_text[:300]}; "
            f"rule: {decision.finding}/{decision.reason or '-'} disputable {decision.disputable_amount} "
            f"route {decision.route} agreements {','.join(decision.agreement_ids) or 'none'}"
        )

    def get_agreement(self, args: _AgreementArgs) -> str:
        self.calls.append("get_agreement")
        agreement = self.agreements.get(args.agreement_id.upper())
        if agreement is None:
            return f"no parsed agreement {args.agreement_id}"
        amended = sorted(
            {file for file in agreement.file_for.values() if "_amend_" in file}
        )
        return (
            f"{agreement.agreement_id} {agreement.promo_code} retailer {agreement.retailer_id} "
            f"mechanic {agreement.mechanic} {agreement.start}..{agreement.end} fee {agreement.fee} "
            f"threshold {agreement.threshold_pct}% shelf {agreement.shelf_share} "
            f"stores {'|'.join(sorted(agreement.stores))}; amended by {','.join(amended) or 'none'}"
        )

    def get_visits(self, args: _MonthArgs) -> str:
        self.calls.append("get_visits")
        agreement = self.agreements.get(args.agreement_id.upper())
        if agreement is None:
            return "unknown agreement"
        grouped = _visits_by_store(agreement, args.month, self.index)
        lines = []
        for store_id in sorted(agreement.stores):
            rows = grouped.get(store_id, [])
            shown = sum(
                1
                for visit in rows
                if mechanic_shown(
                    agreement.mechanic,
                    visit.display_present,
                    visit.shelf_share_pct,
                    visit.promo_price_seen,
                    agreement.shelf_share,
                    visit.rep_notes,
                    self.ruleset,
                )
            )
            oos = sum(1 for visit in rows if visit_out_of_stock(visit, self.ruleset))
            note = rows[0].rep_notes[:80] if rows else ""
            lines.append(
                f"{store_id}: {len(rows)} visits, {shown} shown, {oos} out of stock; {note}"
            )
        return "\n".join(lines) or "no shops"

    def compute_coverage(self, args: _MonthArgs) -> str:
        self.calls.append("compute_coverage")
        agreement = self.agreements.get(args.agreement_id.upper())
        if agreement is None:
            return "unknown agreement"
        visited, complying, count, bad = coverage_and_compliance(
            agreement, args.month, self.index, self.ruleset
        )
        rate = 100 * complying / visited if visited else 0.0
        return (
            f"visited {visited} of {count} shops (need at least {self.ruleset.coverage_min} of them); "
            f"complying {complying} of {visited} = {rate:.0f}% vs threshold {agreement.threshold_pct}%; "
            f"first failing visit {bad or 'none'}"
        )

    def get_sales(self, args: _MonthArgs) -> str:
        self.calls.append("get_sales")
        text, _low = sales_context([args.agreement_id.upper()], args.month, self.lift)
        return text or "no sales rows for that deal and month"

    def get_data_quality(self, args: _AgreementArgs) -> str:
        self.calls.append("get_data_quality")
        rows = self.issues_by_agreement.get(args.agreement_id.upper(), [])
        if not rows:
            return "no data-quality issues recorded against this deal"
        return "\n".join(
            f"{row['severity']} {row['kind']} in {row['file']}: {row['detail']}"
            for row in rows[:6]
        )

    def rule_brief(self, deduction_id: str) -> str:
        """The brief without a model: the rule trace in plain words."""

        decision = self.decisions[deduction_id]
        deduction = self.deductions[deduction_id]
        parts = [
            f"{deduction_id}: {decision.finding}"
            + (f" ({decision.reason})" if decision.reason else "")
            + f", route {decision.route}."
        ]
        if not decision.agreement_ids:
            parts.append(
                "No signed deal matches the reference; ask the retailer which promotion this is."
            )
        for agreement_id in decision.agreement_ids:
            agreement = self.agreements.get(agreement_id)
            if agreement is None:
                continue
            visited, complying, count, _bad = coverage_and_compliance(
                agreement, deduction.month, self.index, self.ruleset
            )
            parts.append(
                f"{agreement_id}: {visited}/{count} shops visited in {deduction.month}, "
                f"{complying} complied (threshold {agreement.threshold_pct}%)."
            )
        if decision.route == "analyst" and decision.disputable_amount:
            parts.append("Above the auto-file limit: approve the dispute pack by hand.")
        if decision.finding == "insufficient_evidence":
            parts.append(
                "Too few shops were visited to prove or disprove the deal; schedule visits or ask for proof of performance."
            )
        if decision.data_quality:
            parts.append(f"Data issue: {decision.data_quality}.")
        if decision.sales_context:
            parts.append(f"Sales: {decision.sales_context}.")
        parts += [
            signal.split(": ", 1)[-1].capitalize() + "." for signal in decision.signals
        ]
        return " ".join(parts)[:900]


class _Brief(BaseModel):
    agrees_with_rule: bool
    suggested_finding: str = ""
    brief: str = Field(
        description="what the analyst should know, at most 600 characters"
    )
    next_action: str = ""


def _investigate(
    ctx: BlockContext,
    toolbox: Toolbox,
    decisions: list[Decision],
    cap: int,
    steps: int,
    stats: AgentStats | None = None,
) -> int:
    """The agent investigates the lines a person must see, highest stake first."""

    assert ctx.model is not None
    queue = sorted(
        (item for item in decisions if _needs_person(item)),
        key=lambda item: (
            -len(item.signals),
            -int(bool(item.data_quality)),
            -item.disputable_amount,
        ),
    )[:cap]
    agent: NotingAgent[_Brief] = NotingAgent(
        ctx.model,
        system=(
            "You are a trade-promotion analyst investigating one retailer deduction for a colleague. "
            "The rule finding is already computed and stands; your job is to check it with the tools "
            "and write a short brief: what happened, whether the deal, the visits and the sales agree, "
            "any data problem, and the next action. Call only the tools you need. "
            "Never invent numbers: quote only what a tool returned."
        ),
        tools=toolbox.tools(),
        answer_model=_Brief,
        max_steps=steps,
        max_tokens=900,
        observation_chars=1500,
    )
    stats = stats if stats is not None else AgentStats()
    checked = 0
    for item in queue:
        try:
            result = agent.run(
                f"Investigate {item.deduction_id}. Rule: {item.finding}/{item.reason or '-'}, "
                f"route {item.route}, agreements {','.join(item.agreement_ids) or 'none'}."
            )
        except Exception as exc:  # the rule brief stays
            ctx.note(
                f"{item.deduction_id}: agent failed ({type(exc).__name__}); kept the rule brief"
            )
            stats.failed += 1
            continue
        checked += 1
        stats.investigated += 1
        if result.stop_reason != "answer":
            setattr(stats, result.stop_reason, getattr(stats, result.stop_reason) + 1)
        if result.answer is None:
            ctx.note(
                f"{item.deduction_id}: agent stopped ({result.stop_reason}); kept the rule brief"
            )
            continue
        tools_used = ",".join(
            step.tool for step in result.transcript if step.tool != "final_answer"
        )
        item.analyst_brief = (
            f"{result.answer.brief[:600]} Next: {result.answer.next_action[:200]} "
            f"[agent, tools: {tools_used or 'none'}]"
        ).strip()
        stats.answered += 1
        if not result.answer.agrees_with_rule:
            stats.disagreed += 1
            item.signals.append(
                f"agent_disagrees: agent suggests {result.answer.suggested_finding or 'another finding'}; the rule stands"
            )
            ctx.decide(
                item.deduction_id,
                "keep rule finding",
                "agent disagreed; flagged for the analyst",
            )
    return checked
