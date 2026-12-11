"""flag_rising_complaints: flag products whose complaint rate rose recently.

For each product, compare the complaint rate in the recent weeks with the rate in
the weeks before (a two-proportion z-test). A product is flagged when the rise is
large enough, significant enough and based on enough complaints. It does not ask
why: delivery complaints count too. check_evidence decides what is a product problem.
"""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import date, timedelta

from pydantic import BaseModel, Field

from contract.block import Block, BlockContext, BlockResult


class Review(BaseModel):
    review_id: str
    product_id: str
    product_name: str
    supplier_id: str
    created_at: date
    theme: str


class FlagInput(BaseModel):
    reviews: list[Review]


class Flag(BaseModel):
    product_id: str
    product_name: str
    supplier_id: str
    base_reviews: int
    base_rate: float
    recent_reviews: int
    recent_complaints: int
    recent_rate: float
    z: float


class FlagOutput(BaseModel):
    flags: list[Flag]
    products_checked: int
    recent_from: date | None


class FlagSettings(BaseModel):
    recent_weeks: int = Field(default=2, ge=1)
    z_threshold: float = 2.0
    min_rate_increase: float = 0.15
    min_recent_complaints: int = 6
    complaint_themes: list[str] = Field(
        default_factory=lambda: [
            "defect",
            "safety",
            "delivery",
            "packaging",
            "price",
            "service",
            "other",
        ]
    )


def two_proportion_z(hits_a: int, n_a: int, hits_b: int, n_b: int) -> float:
    """z for 'rate b is higher than rate a'. 0 when there is no data."""
    if n_a == 0 or n_b == 0:
        return 0.0
    pooled = (hits_a + hits_b) / (n_a + n_b)
    spread = math.sqrt(pooled * (1 - pooled) * (1 / n_a + 1 / n_b))
    return 0.0 if spread == 0 else (hits_b / n_b - hits_a / n_a) / spread


class FlagRisingComplaints(Block[FlagInput, FlagOutput]):
    name = "flag_rising_complaints"
    input_model = FlagInput
    output_model = FlagOutput
    settings_model = FlagSettings

    def run(self, inputs: FlagInput, ctx: BlockContext) -> BlockResult[FlagOutput]:
        settings = FlagSettings.model_validate(ctx.settings)
        if not inputs.reviews:
            return ctx.result(
                FlagOutput(flags=[], products_checked=0, recent_from=None)
            )

        first = min(r.created_at for r in inputs.reviews)
        last_week = max((r.created_at - first).days // 7 for r in inputs.reviews)
        recent_start = max(1, last_week - settings.recent_weeks + 1)
        complaint = set(settings.complaint_themes)

        # [base reviews, base complaints, recent reviews, recent complaints]
        counts: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0, 0])
        about: dict[str, Review] = {}
        for review in inputs.reviews:
            week = (review.created_at - first).days // 7
            slot = 2 if week >= recent_start else 0
            counts[review.product_id][slot] += 1
            counts[review.product_id][slot + 1] += review.theme in complaint
            about[review.product_id] = review

        flags = []
        for pid, (n_base, c_base, n_recent, c_recent) in sorted(counts.items()):
            z = two_proportion_z(c_base, n_base, c_recent, n_recent)
            base_rate = c_base / n_base if n_base else 0.0
            recent_rate = c_recent / n_recent if n_recent else 0.0
            if (
                z >= settings.z_threshold
                and recent_rate - base_rate >= settings.min_rate_increase
                and c_recent >= settings.min_recent_complaints
            ):
                flags.append(
                    Flag(
                        product_id=pid,
                        product_name=about[pid].product_name,
                        supplier_id=about[pid].supplier_id,
                        base_reviews=n_base,
                        base_rate=round(base_rate, 3),
                        recent_reviews=n_recent,
                        recent_complaints=c_recent,
                        recent_rate=round(recent_rate, 3),
                        z=round(z, 2),
                    )
                )
                ctx.decide(
                    pid,
                    "flagged",
                    f"complaint rate {base_rate:.0%} -> {recent_rate:.0%} "
                    f"({c_recent} of {n_recent} recent reviews), z={z:.1f}",
                )
        recent_from = first + timedelta(days=7 * recent_start)
        ctx.note(f"checked {len(counts)} products, flagged {len(flags)}")
        return ctx.result(
            FlagOutput(
                flags=flags, products_checked=len(counts), recent_from=recent_from
            )
        )
