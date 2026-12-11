from __future__ import annotations

import json
from datetime import date

from contract.block import make_context
from contract.model import Budget, FakeModel

from .block import Review, TagTheme, TagThemeInput, keyword_theme


def _reviews() -> list[Review]:
    texts = [
        "The kettle broke after a week.",
        "Arrived a week late.",
        "No defects at all.",
    ]
    return [
        Review(
            review_id=f"R{i}",
            product_id="P1",
            created_at=date(2026, 11, 2),
            rating=5 if i == 2 else 1,
            text=text,
        )
        for i, text in enumerate(texts)
    ]


def test_keyword_baseline() -> None:
    assert keyword_theme("Sparks came out of the plug", 1) == "safety"
    assert keyword_theme("Arrived a week late.", 2) == "delivery"
    assert keyword_theme("Does exactly what it says.", 5) == "praise"
    # The known weakness: a negation still matches the keyword.
    assert keyword_theme("No defects at all, very happy.", 5) == "defect"


def test_offline_falls_back_to_keywords() -> None:
    ctx = make_context(settings={"method": "model"})
    result = TagTheme().run(TagThemeInput(reviews=_reviews()), ctx)
    assert result.output.method_used == "keyword"
    assert [t.theme for t in result.output.tagged] == ["defect", "delivery", "defect"]
    first = result.output.results[0]
    assert first.review_id == "R0" and first.evidence[0].id == "R0"
    assert result.record.decisions[0].decision == "keyword"


def test_model_method_with_fake_model() -> None:
    reply = json.dumps(
        {
            "tags": [
                {"review_id": "R0", "theme": "defect"},
                {"review_id": "R1", "theme": "delivery"},
                {"review_id": "R2", "theme": "praise"},
            ]
        }
    )
    model = FakeModel([reply])
    ctx = make_context(model=model, settings={"method": "model", "batch_size": 10})
    result = TagTheme().run(TagThemeInput(reviews=_reviews()), ctx)
    assert result.output.method_used == "model"
    assert result.output.tagged[2].theme == "praise"
    assert len(result.record.model_calls) == 1


def test_budget_exhausted_falls_back() -> None:
    model = FakeModel([], budget=Budget(cap_usd=0.0))
    ctx = make_context(model=model, settings={"method": "model"})
    result = TagTheme().run(TagThemeInput(reviews=_reviews()), ctx)
    assert result.output.method_used == "keyword"
    assert "budget" in result.record.decisions[0].reason
