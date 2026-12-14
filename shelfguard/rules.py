"""Finding rules, in the order the statement fixes. The first rule that applies wins."""

from __future__ import annotations

from collections import defaultdict

from shelfguard.models import AgreementView, Decision, Deduction, Evidence, Visit
from shelfguard.notes import store_complies


def _route(finding: str, disputable: int, limit: int) -> str:
    if finding == "valid":
        return "none"
    if finding in ("no_agreement", "insufficient_evidence"):
        return "analyst"
    if finding in ("invalid", "partial"):
        return "auto_filed" if disputable <= limit else "analyst"
    return "analyst"


def _evidence(*items: Evidence) -> tuple[Evidence, ...]:
    seen: set[tuple[str, str]] = set()
    kept: list[Evidence] = []
    for item in items:
        key = (item.source, item.id)
        if key in seen:
            continue
        seen.add(key)
        kept.append(item)
    return tuple(kept)


def _agreement_evidence(agreements: list[AgreementView]) -> list[Evidence]:
    items: list[Evidence] = []
    for agreement in agreements:
        quote = agreement.quotes.get("promo_code") or agreement.quotes.get(
            "agreement_id"
        )
        items.append(Evidence("agreements", agreement.agreement_id, quote))
    return items


def _index_visits(visits: list[Visit]) -> dict[tuple[str, str], list[Visit]]:
    index: dict[tuple[str, str], list[Visit]] = defaultdict(list)
    for visit in visits:
        index[(visit.store_id, visit.day.strftime("%Y-%m"))].append(visit)
    return index


def _visits_by_store(
    agreement: AgreementView,
    month: str,
    index: dict[tuple[str, str], list[Visit]],
) -> dict[str, list[Visit]]:
    grouped: dict[str, list[Visit]] = defaultdict(list)
    for store_id in agreement.stores:
        for visit in index.get((store_id, month), []):
            grouped[store_id].append(visit)
    return grouped


def coverage_and_compliance(
    agreement: AgreementView,
    month: str,
    index: dict[tuple[str, str], list[Visit]],
) -> tuple[int, int, int, str | None]:
    """Return visited stores, complying stores, store count, and one non-complying visit id."""

    grouped = _visits_by_store(agreement, month, index)
    visited = [
        store_id for store_id in sorted(agreement.stores) if grouped.get(store_id)
    ]
    complying = [
        store_id
        for store_id in visited
        if store_complies(grouped[store_id], agreement.mechanic, agreement.shelf_share)
    ]
    bad_visit: str | None = None
    for store_id in visited:
        if store_id in complying:
            continue
        if grouped[store_id]:
            bad_visit = grouped[store_id][0].visit_id
            break
    return len(visited), len(complying), len(agreement.stores), bad_visit


def below_threshold(complying: int, visited: int, threshold_pct: int) -> bool:
    if visited == 0:
        return False
    return complying * 100 < threshold_pct * visited


def insufficient_coverage(visited: int, store_count: int) -> bool:
    if store_count == 0:
        return True
    return visited * 2 < store_count


def decide_all(
    deductions: list[Deduction],
    matches: dict[str, list[str]],
    agreements: list[AgreementView],
    visits: list[Visit],
    limit: int,
) -> list[Decision]:
    """Decide every deduction. Earlier means an earlier date, then a lower id."""

    by_id = {agreement.agreement_id: agreement for agreement in agreements}
    index = _index_visits(visits)
    ordered = sorted(deductions, key=lambda item: (item.day, item.deduction_id))
    seen: dict[tuple[frozenset[str], str], str] = {}
    decisions: dict[str, Decision] = {}

    for deduction in ordered:
        ids = tuple(matches.get(deduction.deduction_id, []))
        matched = [by_id[agreement_id] for agreement_id in ids if agreement_id in by_id]
        # A match that names an agreement we could not parse is not a match.
        if len(matched) != len(ids):
            matched = []
            ids = ()

        if not matched:
            decisions[deduction.deduction_id] = Decision(
                deduction_id=deduction.deduction_id,
                agreement_ids=(),
                finding="no_agreement",
                reason="",
                disputable_amount=0,
                route=_route("no_agreement", 0, limit),
                evidence=(),
            )
            continue

        key = (frozenset(ids), deduction.month)
        if key in seen:
            earlier_id = seen[key]
            evidence = _evidence(
                *_agreement_evidence(matched),
                Evidence(
                    "deductions",
                    earlier_id,
                    f"Earlier deduction {earlier_id} for the same agreements and month",
                ),
            )
            decisions[deduction.deduction_id] = Decision(
                deduction_id=deduction.deduction_id,
                agreement_ids=ids,
                finding="invalid",
                reason="duplicate",
                disputable_amount=deduction.amount,
                route=_route("invalid", deduction.amount, limit),
                evidence=evidence,
            )
            continue
        seen[key] = deduction.deduction_id

        base = _agreement_evidence(matched)
        outside = [
            agreement
            for agreement in matched
            if not agreement.covers(deduction.period_start, deduction.period_end)
        ]
        if outside:
            extra = [
                Evidence(
                    "agreements",
                    agreement.deciding("end"),
                    agreement.quotes.get("end_date")
                    or agreement.quotes.get("start_date"),
                )
                for agreement in outside
            ]
            decisions[deduction.deduction_id] = Decision(
                deduction_id=deduction.deduction_id,
                agreement_ids=ids,
                finding="invalid",
                reason="outside_dates",
                disputable_amount=deduction.amount,
                route=_route("invalid", deduction.amount, limit),
                evidence=_evidence(*base, *extra),
            )
            continue

        cited = set(deduction.stores_cited)
        covered: set[str] = set()
        for agreement in matched:
            covered |= set(agreement.stores)
        if cited - covered:
            extra = [
                Evidence(
                    "agreements",
                    agreement.deciding("stores"),
                    agreement.quotes.get("stores") or agreement.quotes.get("cluster"),
                )
                for agreement in matched
            ]
            decisions[deduction.deduction_id] = Decision(
                deduction_id=deduction.deduction_id,
                agreement_ids=ids,
                finding="invalid",
                reason="wrong_stores",
                disputable_amount=deduction.amount,
                route=_route("invalid", deduction.amount, limit),
                evidence=_evidence(*base, *extra),
            )
            continue

        # Dates, coverage, and compliance are checked per agreement.
        # The first rule that fails for either agreement decides.
        thin: AgreementView | None = None
        for agreement in matched:
            visited, _complying, store_count, _bad = coverage_and_compliance(
                agreement, deduction.month, index
            )
            if insufficient_coverage(visited, store_count):
                thin = agreement
                break
        if thin is not None:
            decisions[deduction.deduction_id] = Decision(
                deduction_id=deduction.deduction_id,
                agreement_ids=ids,
                finding="insufficient_evidence",
                reason="",
                disputable_amount=0,
                route=_route("insufficient_evidence", 0, limit),
                evidence=_evidence(*base),
            )
            continue

        weak: tuple[AgreementView, str] | None = None
        for agreement in matched:
            _visited, complying, _store_count, bad_visit = coverage_and_compliance(
                agreement, deduction.month, index
            )
            visited = _visited
            if below_threshold(complying, visited, agreement.threshold_pct):
                if bad_visit is None:
                    # Rate can only be below threshold when a visited store failed.
                    continue
                weak = (agreement, bad_visit)
                break
        if weak is not None:
            agreement, bad_visit = weak
            quote = next(
                (visit.rep_notes for visit in visits if visit.visit_id == bad_visit),
                None,
            )
            decisions[deduction.deduction_id] = Decision(
                deduction_id=deduction.deduction_id,
                agreement_ids=ids,
                finding="invalid",
                reason="below_compliance",
                disputable_amount=deduction.amount,
                route=_route("invalid", deduction.amount, limit),
                evidence=_evidence(
                    *base,
                    Evidence(
                        "agreements",
                        agreement.deciding("threshold"),
                        agreement.quotes.get("compliance_threshold_pct"),
                    ),
                    Evidence(
                        "visits",
                        bad_visit,
                        quote or "Visit did not show the agreed mechanic",
                    ),
                ),
            )
            continue

        fee = sum(agreement.fee for agreement in matched)
        if deduction.amount > fee:
            gap = round(deduction.amount - fee, 2)
            extra = [
                Evidence(
                    "agreements",
                    agreement.deciding("fee"),
                    agreement.quotes.get("monthly_fee_inr"),
                )
                for agreement in matched
            ]
            decisions[deduction.deduction_id] = Decision(
                deduction_id=deduction.deduction_id,
                agreement_ids=ids,
                finding="partial",
                reason="over_fee",
                disputable_amount=gap,
                route=_route("partial", gap, limit),
                evidence=_evidence(*base, *extra),
            )
            continue

        decisions[deduction.deduction_id] = Decision(
            deduction_id=deduction.deduction_id,
            agreement_ids=ids,
            finding="valid",
            reason="",
            disputable_amount=0,
            route=_route("valid", 0, limit),
            evidence=_evidence(*base),
        )

    return [decisions[deduction.deduction_id] for deduction in deductions]
