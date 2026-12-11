"""check_evidence: confirm or drop each flag, quoting reviews as evidence.

A flag is a product problem when the recent complaints are about the product
itself (defect, safety), not about delivery, packaging or service.

Two methods:
  agent  an agent reads the recent complaints and walks the graph, then answers
         confirmed / dropped with quotes. Quotes must be real review text.
  rules  the share of product-problem complaints decides (offline fallback)
Either way the block notes other flagged products from the same supplier.
"""

from __future__ import annotations

from collections import Counter
from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, Field

from contract.agent import Agent, Tool
from contract.block import Block, BlockContext, BlockResult
from contract.scoring import Evidence

Verdict = Literal["confirmed", "dropped"]


class FlagIn(BaseModel):
    product_id: str
    product_name: str
    supplier_id: str
    recent_rate: float


class Review(BaseModel):
    review_id: str
    product_id: str
    created_at: date
    rating: int
    theme: str
    text: str


class CheckEvidenceInput(BaseModel):
    flags: list[FlagIn]
    reviews: list[Review]


class Finding(BaseModel):
    product_id: str
    product_name: str
    supplier_id: str
    verdict: Verdict
    reason: str
    evidence: list[Evidence]
    product_problem_share: float
    shared_supplier_with: list[str]
    method: Literal["agent", "rules"]


class ProductResult(BaseModel):
    """One record of type "products" in results.json: every product reviewed."""

    product_id: str
    problem: bool
    verdict: Literal["confirmed", "dropped", "not_flagged"]
    evidence: list[Evidence]


class CheckEvidenceOutput(BaseModel):
    findings: list[Finding]
    confirmed: list[str]
    dropped: list[str]
    results: list[ProductResult]


class CheckEvidenceSettings(BaseModel):
    method: Literal["agent", "rules"] = "agent"
    recent_weeks: int = Field(default=2, ge=1)
    product_themes: list[str] = Field(default_factory=lambda: ["defect", "safety"])
    unclear_themes: list[str] = Field(default_factory=lambda: ["other"])
    min_product_share: float = 0.5
    max_steps: int = Field(default=6, ge=1)


class AgentVerdict(BaseModel):
    verdict: Verdict
    reason: str
    quotes: list[str] = Field(description="Exact sentences copied from the reviews")


class ProductArgs(BaseModel):
    product_id: str


SYSTEM_PROMPT = (
    "You check whether a rise in complaints about a product is a product problem "
    "(the product is faulty or unsafe) or something else (delivery, packaging, "
    "service, price). Look at the recent complaints before you answer. Use the "
    "graph to see the product's supplier and its other products. Quote 1 to 3 "
    "reviews exactly as written."
)


def _evidence(reviews: list[Review], limit: int = 2) -> list[Evidence]:
    """The lowest-rated reviews as evidence, without repeated texts."""
    found: list[Evidence] = []
    for review in sorted(reviews, key=lambda r: (r.rating, r.review_id)):
        if all(e.quote != review.text for e in found):
            found.append(
                Evidence(source="reviews", id=review.review_id, quote=review.text)
            )
    return found[:limit]


class CheckEvidence(Block[CheckEvidenceInput, CheckEvidenceOutput]):
    name = "check_evidence"
    input_model = CheckEvidenceInput
    output_model = CheckEvidenceOutput
    settings_model = CheckEvidenceSettings

    def run(
        self, inputs: CheckEvidenceInput, ctx: BlockContext
    ) -> BlockResult[CheckEvidenceOutput]:
        settings = CheckEvidenceSettings.model_validate(ctx.settings)
        recent = self._recent_complaints(inputs.reviews, settings.recent_weeks)

        def complaints(args: ProductArgs) -> list[dict[str, str]]:
            return [
                {"review_id": r.review_id, "theme": r.theme, "text": r.text}
                for r in recent.get(args.product_id, [])[:15]
            ]

        def complaint_mix(args: ProductArgs) -> dict[str, int]:
            return dict(Counter(r.theme for r in recent.get(args.product_id, [])))

        agent: Agent[AgentVerdict] | None = None
        if settings.method == "agent" and ctx.model is None:
            ctx.note("no model configured: running offline with the rule-based check")
            ctx.decide("method", "rules", "method=agent asked, but no model is set")
        elif settings.method == "agent" and ctx.model is not None:
            tools = [
                Tool(
                    "recent_complaints",
                    "recent complaint reviews for a product",
                    ProductArgs,
                    complaints,
                ),
                Tool(
                    "complaint_mix",
                    "count of recent complaints by theme",
                    ProductArgs,
                    complaint_mix,
                ),
                *(ctx.graph.as_tools() if ctx.graph else []),
            ]
            agent = Agent(
                ctx.model,
                system=SYSTEM_PROMPT,
                tools=tools,
                answer_model=AgentVerdict,
                max_steps=settings.max_steps,
            )

        findings = []
        for flag in inputs.flags:
            product_reviews = recent.get(flag.product_id, [])
            share = self._product_share(product_reviews, settings)
            finding = None
            if agent is not None:
                finding = self._ask_agent(agent, flag, product_reviews, share, ctx)
            if finding is None:
                finding = self._rules(flag, product_reviews, share, settings)
            findings.append(finding)

        self._link_suppliers(findings, ctx)
        for f in findings:
            ctx.decide(f.product_id, f.verdict, f"{f.method}: {f.reason}")
        confirmed = [f.product_id for f in findings if f.verdict == "confirmed"]
        dropped = [f.product_id for f in findings if f.verdict == "dropped"]
        ctx.note(f"confirmed {confirmed}, dropped {dropped}")
        by_product = {f.product_id: f for f in findings}
        in_scope = sorted({r.product_id for r in inputs.reviews} | set(by_product))
        results = [
            ProductResult(
                product_id=pid,
                problem=pid in confirmed,
                verdict=by_product[pid].verdict if pid in by_product else "not_flagged",
                evidence=by_product[pid].evidence if pid in by_product else [],
            )
            for pid in in_scope
        ]
        return ctx.result(
            CheckEvidenceOutput(
                findings=findings, confirmed=confirmed, dropped=dropped, results=results
            )
        )

    @staticmethod
    def _recent_complaints(
        reviews: list[Review], weeks: int
    ) -> dict[str, list[Review]]:
        if not reviews:
            return {}
        cutoff = max(r.created_at for r in reviews) - timedelta(days=7 * weeks - 1)
        found: dict[str, list[Review]] = {}
        for r in reviews:
            if r.created_at >= cutoff and r.theme != "praise":
                found.setdefault(r.product_id, []).append(r)
        return found

    @staticmethod
    def _product_share(reviews: list[Review], settings: CheckEvidenceSettings) -> float:
        """Share of clear complaints (not 'other') that are about the product."""
        clear = [r for r in reviews if r.theme not in settings.unclear_themes]
        if not clear:
            return 0.0
        hits = sum(r.theme in settings.product_themes for r in clear)
        return round(hits / len(clear), 3)

    @staticmethod
    def _rules(
        flag: FlagIn,
        reviews: list[Review],
        share: float,
        settings: CheckEvidenceSettings,
    ) -> Finding:
        confirmed = share >= settings.min_product_share
        mix = Counter(r.theme for r in reviews).most_common(3)
        product = [r for r in reviews if r.theme in settings.product_themes]
        other = [r for r in reviews if r.theme not in settings.product_themes]
        if confirmed:
            evidence = _evidence(product)
            reason = f"{share:.0%} of recent complaints are about the product itself"
        else:
            evidence = _evidence(other)
            reason = (
                f"only {share:.0%} of recent complaints are about the product; "
                f"most are {', '.join(t for t, _ in mix)}"
            )
        return Finding(
            product_id=flag.product_id,
            product_name=flag.product_name,
            supplier_id=flag.supplier_id,
            verdict="confirmed" if confirmed else "dropped",
            reason=reason,
            evidence=evidence,
            product_problem_share=share,
            shared_supplier_with=[],
            method="rules",
        )

    @staticmethod
    def _ask_agent(
        agent: Agent[AgentVerdict],
        flag: FlagIn,
        reviews: list[Review],
        share: float,
        ctx: BlockContext,
    ) -> Finding | None:
        run = agent.run(
            f"Product {flag.product_id} ({flag.product_name}, supplier "
            f"{flag.supplier_id}) was flagged: {flag.recent_rate:.0%} of its recent "
            "reviews are complaints. Is this a product problem? Answer confirmed or "
            "dropped."
        )
        if run.answer is None:
            ctx.decide(
                flag.product_id,
                "fall back to rules",
                f"agent stopped without an answer ({run.stop_reason}) {run.error}".strip(),
            )
            return None
        evidence = []
        for quote in run.answer.quotes:
            source = next((r for r in reviews if quote.strip() in r.text), None)
            if source is None:
                ctx.note(f"{flag.product_id}: removed a quote that is in no review")
            else:
                evidence.append(
                    Evidence(source="reviews", id=source.review_id, quote=quote.strip())
                )
        return Finding(
            product_id=flag.product_id,
            product_name=flag.product_name,
            supplier_id=flag.supplier_id,
            verdict=run.answer.verdict,
            reason=run.answer.reason,
            evidence=evidence,
            product_problem_share=share,
            shared_supplier_with=[],
            method="agent",
        )

    @staticmethod
    def _link_suppliers(findings: list[Finding], ctx: BlockContext) -> None:
        """Note which confirmed products share a supplier (graph if there is one)."""
        confirmed = {f.product_id for f in findings if f.verdict == "confirmed"}
        for f in findings:
            if f.verdict != "confirmed":
                continue
            if ctx.graph is not None:
                siblings = {
                    n["id"]
                    for n in ctx.graph.neighbors(
                        f.supplier_id, edge_type="supplied_by", direction="in"
                    )
                }
            else:
                siblings = {
                    g.product_id for g in findings if g.supplier_id == f.supplier_id
                }
            f.shared_supplier_with = sorted((siblings & confirmed) - {f.product_id})
            if f.shared_supplier_with:
                f.evidence.append(
                    Evidence(source="graph", id=f.supplier_id, quote=None)
                )
