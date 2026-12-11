"""Run matching and the finding rules. Blocks and the generator both call this."""

from __future__ import annotations

from shelfguard.matching import match_all
from shelfguard.models import AgreementView, Decision, Deduction, Visit
from shelfguard.rules import decide_all


def classify(
    deductions: list[Deduction],
    agreements: list[AgreementView],
    visits: list[Visit],
    limit: int,
    *,
    method: str = "normalized",
    guard: bool = True,
) -> list[Decision]:
    matches = match_all(deductions, agreements, method=method, guard=guard)
    return decide_all(deductions, matches, agreements, visits, limit)
