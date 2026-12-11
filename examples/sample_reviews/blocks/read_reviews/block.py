"""read_reviews: read customer reviews from the raw schema. Ready-made."""

from __future__ import annotations

import re
from datetime import date

from pydantic import BaseModel, Field

from contract.block import Block, BlockContext, BlockResult


class ReadReviewsInput(BaseModel):
    """No inputs: this block is the start of the chain."""


class Review(BaseModel):
    review_id: str
    product_id: str
    created_at: date
    rating: int
    text: str


class ReadReviewsOutput(BaseModel):
    reviews: list[Review]
    first_day: date | None
    last_day: date | None


class ReadReviewsSettings(BaseModel):
    table: str = Field(default="raw.reviews", pattern=r"^raw\.[a-z_][a-z0-9_]*$")
    limit: int | None = Field(default=None, ge=1)


class ReadReviews(Block[ReadReviewsInput, ReadReviewsOutput]):
    name = "read_reviews"
    input_model = ReadReviewsInput
    output_model = ReadReviewsOutput
    settings_model = ReadReviewsSettings

    def run(
        self, inputs: ReadReviewsInput, ctx: BlockContext
    ) -> BlockResult[ReadReviewsOutput]:
        settings = ReadReviewsSettings.model_validate(ctx.settings)
        assert re.fullmatch(r"raw\.[a-z_][a-z0-9_]*", settings.table)
        sql = (
            "SELECT review_id, product_id, CAST(created_at AS DATE) AS created_at, "
            f"rating, text FROM {settings.table} ORDER BY created_at, review_id"
        )
        if settings.limit:
            sql += f" LIMIT {int(settings.limit)}"
        reviews = [Review.model_validate(row) for row in ctx.store.query(sql)]
        days = [r.created_at for r in reviews]
        ctx.note(f"read {len(reviews)} reviews from {settings.table}")
        return ctx.result(
            ReadReviewsOutput(
                reviews=reviews,
                first_day=min(days) if days else None,
                last_day=max(days) if days else None,
            )
        )
