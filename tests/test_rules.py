"""Hand-worked cases for the eight endings and the boundaries the statement fixes."""

from datetime import date

from shelfguard.models import AgreementView, Deduction, Visit
from shelfguard.rules import decide_all

STORES = frozenset({"S001", "S002", "S003", "S004"})


def agreement(**overrides) -> AgreementView:
    base = dict(
        agreement_id="A001",
        retailer_id="R01",
        promo_code="PC-1001",
        mechanic="display",
        start=date(2026, 1, 1),
        end=date(2026, 6, 30),
        fee=100_000,
        threshold_pct=80,
        shelf_share=None,
        stores=STORES,
        products=(),
        cluster="R01-NORTH-01",
        file_for={
            "end_date": "A001",
            "start_date": "A001",
            "stores": "A001",
            "monthly_fee_inr": "A001",
            "compliance_threshold_pct": "A001",
        },
        quotes={
            "end_date": "- end_date: 2026-06-30",
            "start_date": "- start_date: 2026-01-01",
            "stores": "- stores: S001|S002|S003|S004",
            "monthly_fee_inr": "- monthly_fee_inr: 100000",
            "compliance_threshold_pct": "- compliance_threshold_pct: 80",
            "promo_code": "- promo_code: PC-1001",
        },
    )
    base.update(overrides)
    return AgreementView(**base)


def deduction(**overrides) -> Deduction:
    base = dict(
        deduction_id="D010",
        retailer_id="R01",
        invoice_id="INV100010",
        day=date(2026, 3, 8),
        period_start=date(2026, 3, 1),
        period_end=date(2026, 3, 31),
        amount=100_000,
        stores_cited=("S001", "S002", "S003", "S004"),
        reference_text="A001 PC-1001 March",
    )
    base.update(overrides)
    return Deduction(**base)


def visit(
    store: str,
    day: int,
    *,
    shown: bool = True,
    notes: str = "",
    oos: bool = False,
    n: int = 1,
) -> Visit:
    return Visit(
        visit_id=f"V{store}-{day}-{n}",
        store_id=store,
        day=date(2026, 3, day),
        display_present=shown,
        shelf_share_pct=40.0,
        promo_price_seen=shown,
        out_of_stock=oos,
        rep_notes=notes,
    )


def good_visits() -> list[Visit]:
    rows: list[Visit] = []
    for store in sorted(STORES):
        for day in (4, 14, 24):
            rows.append(visit(store, day, n=day))
    return rows


def one(deductions, visits, agreements, limit=200_000):
    found = decide_all(
        deductions,
        {item.deduction_id: [agreements[0].agreement_id] for item in deductions},
        agreements,
        visits,
        limit,
    )
    return {item.deduction_id: item for item in found}


def test_valid_when_every_check_passes():
    decision = one([deduction()], good_visits(), [agreement()])["D010"]
    assert decision.finding == "valid"
    assert decision.reason == ""
    assert decision.disputable_amount == 0
    assert decision.route == "none"


def test_duplicate_is_the_later_date_even_if_its_id_is_lower():
    keeper = deduction(deduction_id="D020", day=date(2026, 3, 5), amount=100_000)
    later = deduction(deduction_id="D001", day=date(2026, 3, 22), amount=80_000)
    found = one([later, keeper], good_visits(), [agreement()])
    assert found["D020"].finding == "valid"
    assert found["D001"].finding == "invalid"
    assert found["D001"].reason == "duplicate"
    assert found["D001"].disputable_amount == 80_000
    assert found["D001"].route == "auto_filed"
    assert any(
        item.id == "D020" and item.source == "deductions"
        for item in found["D001"].evidence
    )


def test_same_day_duplicate_is_the_higher_id():
    first = deduction(deduction_id="D002", day=date(2026, 3, 8))
    second = deduction(deduction_id="D003", day=date(2026, 3, 8), amount=90_000)
    found = one([second, first], good_visits(), [agreement()])
    assert found["D002"].finding == "valid"
    assert found["D003"].reason == "duplicate"
    assert found["D003"].disputable_amount == 90_000


def test_outside_dates_disputes_the_full_amount():
    row = deduction(
        period_start=date(2026, 8, 1),
        period_end=date(2026, 8, 31),
        day=date(2026, 8, 10),
        amount=250_000,
    )
    decision = one([row], [], [agreement()])["D010"]
    assert decision.reason == "outside_dates"
    assert decision.disputable_amount == 250_000
    assert decision.route == "analyst"


def test_amendment_is_the_date_citation():
    amended = agreement(
        end=date(2026, 3, 31),
        file_for={
            "end_date": "A001_amend_1",
            "stores": "A001",
            "monthly_fee_inr": "A001",
            "compliance_threshold_pct": "A001",
        },
    )
    row = deduction(
        period_start=date(2026, 4, 1),
        period_end=date(2026, 4, 30),
        day=date(2026, 4, 10),
    )
    decision = one([row], [], [amended])["D010"]
    assert decision.reason == "outside_dates"
    assert any(item.id == "A001_amend_1" for item in decision.evidence)


def test_wrong_stores_is_the_full_amount():
    row = deduction(stores_cited=("S001", "S999"), amount=120_000)
    decision = one([row], good_visits(), [agreement()])["D010"]
    assert decision.reason == "wrong_stores"
    assert decision.disputable_amount == 120_000
    assert decision.route == "auto_filed"


def test_half_the_stores_visited_is_enough_evidence():
    # 2 of 4 is exactly half, which is not fewer than half.
    visits = [
        visit("S001", 4),
        visit("S001", 14),
        visit("S001", 24),
        visit("S002", 4),
        visit("S002", 14),
        visit("S002", 24),
    ]
    decision = one([deduction()], visits, [agreement()])["D010"]
    assert decision.finding == "valid"

    thin = [visit("S001", 4), visit("S001", 14), visit("S001", 24)]
    decision = one([deduction()], thin, [agreement()])["D010"]
    assert decision.finding == "insufficient_evidence"
    assert decision.disputable_amount == 0
    assert decision.route == "analyst"


def test_compliance_boundary_and_notes():
    # 4 of 4 stores comply → 100% is not below 80.
    assert one([deduction()], good_visits(), [agreement()])["D010"].finding == "valid"

    # Exactly the threshold is not below: 4 stores, all visited, but use a 4-store case
    # where 4 of 5 would be the interesting one. Here 2 of 4 = 50% is below 80.
    visits: list[Visit] = []
    for store in ("S001", "S002"):
        for day in (4, 14, 24):
            visits.append(visit(store, day, shown=True))
    for store in ("S003", "S004"):
        for day in (4, 14, 24):
            visits.append(visit(store, day, shown=False))
    decision = one([deduction()], visits, [agreement()])["D010"]
    assert decision.reason == "below_compliance"
    assert decision.disputable_amount == 100_000
    assert any(item.source == "visits" for item in decision.evidence)


def test_exactly_eighty_percent_is_not_below():
    # 4 complying out of 5 visited, threshold 80. 4*100 < 80*5 is 400 < 400, false.
    stores = frozenset({"S001", "S002", "S003", "S004", "S005"})
    agr = agreement(stores=stores)
    visits: list[Visit] = []
    for store in ("S001", "S002", "S003", "S004"):
        for day in (4, 14, 24):
            visits.append(visit(store, day, shown=True))
    for day in (4, 14, 24):
        visits.append(visit("S005", day, shown=False))
    row = deduction(stores_cited=tuple(sorted(stores)))
    decision = decide_all([row], {"D010": ["A001"]}, [agr], visits, 200_000)[0]
    assert decision.finding == "valid"


def test_notes_cancel_a_true_display_checkbox():
    visits: list[Visit] = []
    for store in sorted(STORES):
        for day in (4, 14, 24):
            notes = (
                "no end-cap set up"
                if store == "S004"
                else "End-cap in place at the entrance."
            )
            # S004 is cancelled on every visit, so that store fails. 3 of 4 = 75% < 80.
            shown = True
            visits.append(visit(store, day, shown=shown, notes=notes))
    decision = one([deduction()], visits, [agreement()])["D010"]
    assert decision.reason == "below_compliance"


def test_notes_do_not_override_shelf_share_or_a_false_checkbox():
    stores = STORES
    shelf = agreement(mechanic="shelf_placement", shelf_share=30, stores=stores)
    visits = []
    for store in sorted(stores):
        for day in (4, 14, 24):
            visits.append(
                Visit(
                    visit_id=f"V{store}{day}",
                    store_id=store,
                    day=date(2026, 3, day),
                    display_present=False,
                    shelf_share_pct=45,
                    promo_price_seen=False,
                    out_of_stock=False,
                    rep_notes="no end-cap set up",
                )
            )
    decision = one([deduction()], visits, [shelf])["D010"]
    assert decision.finding == "valid"

    # A false display checkbox stays false even if the note is silent.
    blank = [
        visit(store, day, shown=False)
        for store in sorted(STORES)
        for day in (4, 14, 24)
    ]
    assert one([deduction()], blank, [agreement()])["D010"].reason == "below_compliance"


def test_exactly_half_the_visits_do_not_show_the_mechanic():
    # One store, two visits, one shown. Exactly half. The store does not comply.
    # Coverage: 1 of 4 stores is insufficient, so use all four stores with the same pattern
    # and a low threshold? 0 complying of 4 visited is below. The unit we want is the store rule.
    from shelfguard.notes import store_complies

    visits = [visit("S001", 4, shown=True, n=1), visit("S001", 14, shown=False, n=2)]
    assert store_complies(visits, "display", None) is False
    both = [
        visit("S001", 4, shown=True, n=1),
        visit("S001", 14, shown=True, oos=True, n=2),
    ]
    assert (
        store_complies(both, "display", None) is True
    )  # exactly half out of stock is allowed
    both_oos = [
        visit("S001", 4, shown=True, oos=True, n=1),
        visit("S001", 14, shown=True, oos=True, n=2),
    ]
    assert store_complies(both_oos, "display", None) is False


def test_over_fee_disputes_only_the_gap_and_cites_the_amendment():
    amended = agreement(
        fee=80_000,
        file_for={
            "monthly_fee_inr": "A001_amend_2",
            "end_date": "A001",
            "stores": "A001",
            "compliance_threshold_pct": "A001",
        },
    )
    row = deduction(amount=190_000)
    decision = one([row], good_visits(), [amended])["D010"]
    assert decision.finding == "partial"
    assert decision.reason == "over_fee"
    assert decision.disputable_amount == 110_000
    assert decision.route == "auto_filed"
    assert any(item.id == "A001_amend_2" for item in decision.evidence)


def test_gap_above_the_limit_goes_to_the_analyst():
    row = deduction(amount=400_000)
    decision = one([row], good_visits(), [agreement()])["D010"]
    assert decision.finding == "partial"
    assert decision.disputable_amount == 300_000
    assert decision.route == "analyst"


def test_two_promotions_sum_the_fees_and_the_store_lists():
    first = agreement()
    second = agreement(
        agreement_id="A002",
        promo_code="PC-1002",
        fee=70_000,
        stores=frozenset({"S011", "S012"}),
        quotes={
            "promo_code": "- promo_code: PC-1002",
            "monthly_fee_inr": "- monthly_fee_inr: 70000",
        },
        file_for={
            "monthly_fee_inr": "A002",
            "end_date": "A002",
            "stores": "A002",
            "compliance_threshold_pct": "A002",
        },
    )
    visits = good_visits()
    for store in ("S011", "S012"):
        for day in (4, 14, 24):
            visits.append(visit(store, day))
    row = deduction(amount=200_000, stores_cited=("S001", "S011"))
    decision = decide_all(
        [row], {"D010": ["A001", "A002"]}, [first, second], visits, 200_000
    )[0]
    assert decision.finding == "partial"
    assert decision.disputable_amount == 30_000  # 200000 - (100000 + 70000)

    valid_row = deduction(
        deduction_id="D011", amount=170_000, stores_cited=("S001", "S011")
    )
    decision = decide_all(
        [valid_row], {"D011": ["A001", "A002"]}, [first, second], visits, 200_000
    )[0]
    assert decision.finding == "valid"

    # A store in neither list fails the combined check.
    bad = deduction(
        deduction_id="D012", stores_cited=("S001", "S011", "S999"), amount=170_000
    )
    decision = decide_all(
        [bad], {"D012": ["A001", "A002"]}, [first, second], visits, 200_000
    )[0]
    assert decision.reason == "wrong_stores"


def test_outside_dates_wins_over_a_later_failure():
    first = agreement(end=date(2026, 2, 28))
    second = agreement(
        agreement_id="A002",
        promo_code="PC-1002",
        stores=frozenset({"S011"}),
        file_for={
            "end_date": "A002",
            "stores": "A002",
            "monthly_fee_inr": "A002",
            "compliance_threshold_pct": "A002",
        },
    )
    row = deduction(stores_cited=("S001", "S011"), amount=50_000)
    # No visits: A002 would be insufficient evidence, but A001 is outside the month, and that rule comes first.
    decision = decide_all(
        [row], {"D010": ["A001", "A002"]}, [first, second], [], 200_000
    )[0]
    assert decision.reason == "outside_dates"
    assert decision.disputable_amount == 50_000


def test_no_agreement_when_the_match_list_is_empty():
    decision = decide_all(
        [deduction()], {"D010": []}, [agreement()], good_visits(), 200_000
    )[0]
    assert decision.finding == "no_agreement"
    assert decision.reason == ""
    assert decision.disputable_amount == 0
    assert decision.route == "analyst"
