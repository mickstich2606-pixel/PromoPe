"""Types shared by the generator, the blocks, and the scorer."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date


@dataclass(frozen=True)
class Evidence:
    source: str
    id: str
    quote: str | None = None

    def as_dict(self) -> dict:
        return {"source": self.source, "id": self.id, "quote": self.quote}


@dataclass(frozen=True)
class Visit:
    visit_id: str
    store_id: str
    day: date
    display_present: bool | None
    shelf_share_pct: float | None
    promo_price_seen: bool | None
    out_of_stock: bool
    rep_notes: str


@dataclass(frozen=True)
class Deduction:
    deduction_id: str
    retailer_id: str
    invoice_id: str
    day: date
    period_start: date
    period_end: date
    amount: float
    stores_cited: tuple[str, ...]
    reference_text: str

    @property
    def month(self) -> str:
        return self.period_start.strftime("%Y-%m")


@dataclass
class AgreementView:
    """Effective terms of one agreement, after amendments."""

    agreement_id: str
    retailer_id: str
    promo_code: str
    mechanic: str
    start: date
    end: date
    fee: int
    threshold_pct: int
    shelf_share: int | None
    stores: frozenset[str]
    products: tuple[str, ...] = ()
    cluster: str | None = None
    file_for: dict[str, str] = field(default_factory=dict)
    quotes: dict[str, str] = field(default_factory=dict)

    def covers(self, period_start: date, period_end: date) -> bool:
        return self.start <= period_start and period_end <= self.end

    def deciding(self, term: str) -> str:
        key = {
            "end": "end_date",
            "start": "start_date",
            "fee": "monthly_fee_inr",
            "stores": "stores",
            "threshold": "compliance_threshold_pct",
            "shelf": "shelf_share_pct",
        }.get(term, term)
        return self.file_for.get(key, self.agreement_id)


@dataclass(frozen=True)
class Decision:
    deduction_id: str
    agreement_ids: tuple[str, ...]
    finding: str
    reason: str
    disputable_amount: float
    route: str
    evidence: tuple[Evidence, ...]

    def as_dict(self) -> dict:
        return {
            "deduction_id": self.deduction_id,
            "agreement_ids": list(self.agreement_ids),
            "finding": self.finding,
            "reason": self.reason,
            "disputable_amount": self.disputable_amount,
            "route": self.route,
            "evidence": [item.as_dict() for item in self.evidence],
        }
