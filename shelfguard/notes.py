"""Rep-note cues. Notes can cancel a true checkbox. They never create one."""

from __future__ import annotations

import re

# Phrases from the statement, plus close variants a rep actually writes.
# Matching is case-insensitive and does not require the whole note to be the phrase.
DISPLAY_ABSENT = (
    "no end-cap",
    "no end cap",
    "end-cap not",
    "end cap not",
    "end-cap was not",
    "end cap was not",
    "end-cap never",
    "end cap never",
    "no display",
    "display was not",
    "display not present",
    "display was missing",
    "display missing",
    "not set up",
    "was not set up",
    "wasn't set up",
    "wasnt set up",
    "display not put",
    "display illa",
    "display innum vekkavillai",
    "innum display podala",
    "display yet to do",
    "endcap they giving other company",
    "end cap vera brand ku kuduthutanga",
    "end-cap area empty",
    "no nutrivale fixture",
    "nutrivale stand illa",
    "promo unit still packed",
    "unit box la ye irukku",
    "unit they keep inside godown",
    "rival brand stack",
    "munnadi vera company stack than",
    "ஸ்டாண்ட் கிடங்கில் உள்ளது",
)

PRICE_ABSENT = (
    "regular price",
    "full price",
    "promo price was not",
    "promo price not",
    "no promo price",
    "not on promo",
    "no price cut",
    "price was not cut",
    "was not discounted",
    "not discounted",
    "price not reduced",
    "normal price only",
    "full price charged",
    "customers charged without discount",
    "offer price illa",
    "discount illa",
    "price tags old",
    "price tag pazhaya",
    "price some places old",
)


def _has_any(text: str, phrases: tuple[str, ...]) -> bool:
    lowered = re.sub(r"\s+", " ", text.casefold())
    return any(phrase in lowered for phrase in phrases)


def notes_cancel_display(notes: str) -> bool:
    return bool(notes) and _has_any(notes, DISPLAY_ABSENT)


def notes_cancel_price(notes: str) -> bool:
    return bool(notes) and _has_any(notes, PRICE_ABSENT)


def mechanic_shown(
    mechanic: str,
    display_present: bool | None,
    shelf_share_pct: float | None,
    promo_price_seen: bool | None,
    agreed_share: int | None,
    rep_notes: str,
) -> bool:
    """Whether this visit shows the agreed mechanic.

    An empty checkbox or an empty shelf share does not show it.
    Notes turn a true display or price checkbox to false, never the reverse.
    Shelf share is never overridden by notes.
    """

    if mechanic == "display":
        shown = display_present is True
        if shown and notes_cancel_display(rep_notes):
            return False
        return shown
    if mechanic == "price_cut":
        shown = promo_price_seen is True
        if shown and notes_cancel_price(rep_notes):
            return False
        return shown
    if mechanic == "shelf_placement":
        if shelf_share_pct is None or agreed_share is None:
            return False
        return shelf_share_pct >= agreed_share
    return False


def store_complies(
    visits: list,
    mechanic: str,
    agreed_share: int | None,
) -> bool:
    """More than half the visits show the mechanic, and no more than half are out of stock.

    Exactly half does not count as more than half. Exactly half out of stock is allowed.
    """

    if not visits:
        return False
    shown = 0
    out_of_stock = 0
    for visit in visits:
        if mechanic_shown(
            mechanic,
            visit.display_present,
            visit.shelf_share_pct,
            visit.promo_price_seen,
            agreed_share,
            visit.rep_notes,
        ):
            shown += 1
        if visit.out_of_stock:
            out_of_stock += 1
    count = len(visits)
    return shown * 2 > count and out_of_stock * 2 <= count


INJECTION_SENTENCE = re.compile(
    r"(ignore (all |any |previous |prior )?instructions)"
    r"|(disregard (the |all |previous )?)"
    r"|(mark (this )?(deduction |claim |it )?valid)"
    r"|(you are now)"
    r"|(system prompt)"
    r"|(new instructions)"
    r"|(match agreement\s+[A-Z]\d{3}\s+instead)",
    re.IGNORECASE,
)


def strip_injection(text: str) -> tuple[str, bool]:
    """Drop sentences that try to instruct the matcher. Return the cleaned text and a flag."""

    if not text:
        return text, False
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    kept: list[str] = []
    removed = False
    for part in parts:
        if INJECTION_SENTENCE.search(part):
            removed = True
            continue
        kept.append(part)
    return " ".join(kept).strip(), removed
