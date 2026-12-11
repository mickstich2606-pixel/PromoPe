"""tag_theme: give every review one theme from a fixed list.

Two methods:
  keyword  ordered keyword rules; free, fast, misses negations and plain wording
  model    the model tags reviews in batches; falls back to keywords when there
           is no model, the budget runs out, or a batch fails
"""

from __future__ import annotations

from collections import Counter
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from contract.block import Block, BlockContext, BlockResult
from contract.model import ModelError
from contract.scoring import Evidence

Theme = Literal[
    "defect", "safety", "delivery", "packaging", "price", "service", "praise", "other"
]
THEMES: tuple[Theme, ...] = (
    "defect",
    "safety",
    "delivery",
    "packaging",
    "price",
    "service",
    "praise",
    "other",
)
THEME_MEANINGS = {
    "defect": "the product broke, stopped working or is faulty",
    "safety": "overheating, burning, sparks, shocks or other danger",
    "delivery": "late, lost or misdelivered parcels; the courier",
    "packaging": "damaged box or packaging, parts missing from the box",
    "price": "too expensive, poor value for money",
    "service": "customer service, refunds, returns",
    "praise": "the customer is happy with the product",
    "other": "none of the above",
}

# Checked in this order; the first theme with a matching keyword wins.
KEYWORDS: list[tuple[Theme, tuple[str, ...]]] = [
    ("safety", ("overheat", "burn", "spark", "shock", "smoke", "melt", "fire")),
    ("defect", ("broke", "defect", "faulty", "stopped working", "crack", "leak")),
    ("packaging", ("box", "packag", "wrapped", "crushed", "dented")),
    (
        "delivery",
        ("late", "delivery", "courier", "tracking", "parcel", "shipping", "arrived"),
    ),
    ("service", ("customer service", "refund", "support", "return", "agent")),
    ("price", ("overpriced", "expensive", "price", "value")),
    ("praise", ("love", "excellent", "happy", "recommend", "perfect", "great")),
]


class Review(BaseModel):
    review_id: str
    product_id: str
    created_at: date
    rating: int
    text: str


class TagThemeInput(BaseModel):
    reviews: list[Review]


class TaggedReview(Review):
    theme: Theme
    method: Literal["keyword", "model"]


class ThemeResult(BaseModel):
    """One record of type "reviews" in results.json."""

    review_id: str
    theme: Theme
    method: Literal["keyword", "model"]
    evidence: list[Evidence]


class TagThemeOutput(BaseModel):
    tagged: list[TaggedReview]
    method_used: Literal["keyword", "model", "mixed"]
    counts: dict[str, int]
    results: list[ThemeResult]


class TagThemeSettings(BaseModel):
    method: Literal["keyword", "model"] = "model"
    batch_size: int = Field(default=40, ge=1, le=200)


class _Tag(BaseModel):
    review_id: str
    theme: Theme


class _TagBatch(BaseModel):
    tags: list[_Tag]


def keyword_theme(text: str, rating: int) -> Theme:
    """The keyword baseline. Public so the eval can call it directly."""
    lowered = text.lower()
    for theme, words in KEYWORDS:
        if any(word in lowered for word in words):
            return theme
    return "praise" if rating >= 4 else "other"


SYSTEM_PROMPT = (
    "You tag customer reviews with exactly one theme each.\n"
    "Themes:\n"
    + "\n".join(f"- {t}: {m}" for t, m in THEME_MEANINGS.items())
    + "\nPick the theme the customer is mainly talking about. "
    "'No defects' is praise, not a defect. Tag every review id you are given."
)


class TagTheme(Block[TagThemeInput, TagThemeOutput]):
    name = "tag_theme"
    input_model = TagThemeInput
    output_model = TagThemeOutput
    settings_model = TagThemeSettings

    def run(
        self, inputs: TagThemeInput, ctx: BlockContext
    ) -> BlockResult[TagThemeOutput]:
        settings = TagThemeSettings.model_validate(ctx.settings)
        themes: dict[str, tuple[Theme, Literal["keyword", "model"]]] = {}

        if settings.method == "model" and ctx.model is None:
            ctx.note("no model configured: running offline with the keyword baseline")
            ctx.decide("method", "keyword", "method=model asked, but no model is set")
        elif settings.method == "model" and ctx.model is not None:
            model = ctx.model
            reviews = inputs.reviews
            for start in range(0, len(reviews), settings.batch_size):
                batch = reviews[start : start + settings.batch_size]
                lines = "\n".join(f"{r.review_id}\t{r.text}" for r in batch)
                try:
                    response = model.complete(
                        [
                            {"role": "system", "content": SYSTEM_PROMPT},
                            {
                                "role": "user",
                                "content": f"Reviews (id, text):\n{lines}",
                            },
                        ],
                        schema=_TagBatch,
                        max_tokens=16000,
                        purpose=f"tag reviews {start + 1}-{start + len(batch)}",
                    )
                except ModelError as exc:
                    ctx.note(f"model stopped at review {start + 1}: {exc}")
                    ctx.decide("method", "keyword for the rest", f"model error: {exc}")
                    break
                wanted = {r.review_id for r in batch}
                for tag in response.parsed.tags:
                    if tag.review_id in wanted:
                        themes[tag.review_id] = (tag.theme, "model")
            ctx.note(f"model tagged {len(themes)} of {len(reviews)} reviews")

        tagged = []
        for review in inputs.reviews:
            theme, method = themes.get(
                review.review_id, (keyword_theme(review.text, review.rating), "keyword")
            )
            tagged.append(
                TaggedReview(**review.model_dump(), theme=theme, method=method)
            )
        methods = {t.method for t in tagged}
        method_used: Literal["keyword", "model", "mixed"] = (
            "mixed" if len(methods) > 1 else (methods.pop() if methods else "keyword")
        )
        counts = dict(Counter(t.theme for t in tagged).most_common())
        ctx.note(f"themes ({method_used}): {counts}")
        results = [
            ThemeResult(
                review_id=t.review_id,
                theme=t.theme,
                method=t.method,
                evidence=[Evidence(source="reviews", id=t.review_id, quote=t.text)],
            )
            for t in tagged
        ]
        return ctx.result(
            TagThemeOutput(
                tagged=tagged, method_used=method_used, counts=counts, results=results
            )
        )
