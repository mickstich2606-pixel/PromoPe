"""Read agreement markdown, including amendments, into effective terms."""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import Any

from shelfguard.models import AgreementView

_TERM = re.compile(r"^-\s+([a-z0-9_]+):\s*(.*)$", re.IGNORECASE)
_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")


def _parse_date(value: str) -> date | None:
    match = _DATE.search(value or "")
    if not match:
        return None
    return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))


def _parse_int(value: str) -> int | None:
    digits = re.sub(r"[^\d]", "", value or "")
    if not digits:
        return None
    return int(digits)


_PROMO_SKIP = {
    "INV",
    "JAN",
    "FEB",
    "MAR",
    "APR",
    "MAY",
    "JUN",
    "JUL",
    "AUG",
    "SEP",
    "OCT",
    "NOV",
    "DEC",
}


def _put(
    data: dict[str, str], quotes: dict[str, str], key: str, value: str, quote: str
) -> None:
    data[key] = value
    quotes[key] = quote.strip()


def _parse_prose(text: str) -> tuple[dict[str, str], dict[str, str]]:
    """Read one agreement or amendment written in the statement schema's prose."""

    data: dict[str, str] = {}
    quotes: dict[str, str] = {}
    retailer = re.search(r"\b(R\d{2})\b", text)
    if retailer:
        _put(data, quotes, "retailer_id", retailer.group(1), retailer.group(0))
    for promo in re.finditer(r"\b([A-Z]{3})-?(\d{4})\b", text):
        if promo.group(1) in _PROMO_SKIP:
            continue
        _put(
            data,
            quotes,
            "promo_code",
            f"{promo.group(1)}{promo.group(2)}",
            promo.group(0),
        )
        break
    lowered = text.lower()
    if "shelf placement" in lowered or "shelf_placement" in lowered:
        _put(data, quotes, "mechanic", "shelf_placement", "shelf placement")
    elif (
        "price cut" in lowered
        or "price_cut" in lowered
        or "temporary price reduction" in lowered
        or re.search(r"\bTPR\b", text)
    ):
        _put(data, quotes, "mechanic", "price_cut", "price cut")
    elif re.search(r"\bdisplay\b|end-cap|gondola end|floor stand", lowered):
        _put(data, quotes, "mechanic", "display", "display")
    span = re.search(r"from (\d{4}-\d{2}-\d{2}) to (\d{4}-\d{2}-\d{2})", text)
    if span:
        _put(data, quotes, "start_date", span.group(1), span.group(0))
        _put(data, quotes, "end_date", span.group(2), span.group(0))
    else:
        start = re.search(r"start date is now (\d{4}-\d{2}-\d{2})", text, re.I)
        end = re.search(r"end date is now (\d{4}-\d{2}-\d{2})", text, re.I)
        if start:
            _put(data, quotes, "start_date", start.group(1), start.group(0))
        if end:
            _put(data, quotes, "end_date", end.group(1), end.group(0))
    fee = re.search(r"(?:Rs\.?|INR|₹)\s*([\d,]+)", text)
    if fee:
        _put(
            data,
            quotes,
            "monthly_fee_inr",
            re.sub(r"[^\d]", "", fee.group(1)),
            fee.group(0),
        )
    shelf = re.search(r"shelf share is (\d+)\s*%", text, re.I)
    if shelf:
        _put(data, quotes, "shelf_share_pct", shelf.group(1), shelf.group(0))
    threshold = re.search(
        r"(?:at least|compliance threshold is now) (\d+)\s*%", text, re.I
    )
    if threshold:
        _put(
            data,
            quotes,
            "compliance_threshold_pct",
            threshold.group(1),
            threshold.group(0),
        )
    named_stores = re.search(r"stores are now ([^\n.]+)", text, re.I)
    listed = re.search(r"in stores ([^\n.]+)", text, re.I)
    cluster = re.search(r"cluster (R\d{2}-[NSEWC]\d+)", text)
    if named_stores:
        _put(
            data,
            quotes,
            "stores",
            "|".join(re.findall(r"S\d{3}", named_stores.group(1))),
            named_stores.group(0),
        )
    elif listed and cluster is None:
        _put(
            data,
            quotes,
            "stores",
            "|".join(re.findall(r"S\d{3}", listed.group(1))),
            listed.group(0),
        )
    elif cluster:
        _put(data, quotes, "cluster", cluster.group(1), cluster.group(0))
    products = list(dict.fromkeys(re.findall(r"\bP\d{3}\b", text)))
    if products:
        _put(data, quotes, "products", "|".join(products), " ".join(products))
    return data, quotes


def parse_terms(text: str) -> tuple[dict[str, str], dict[str, str]]:
    """Pull terms from a `- key: value` block, or from the schema's prose."""

    body = text
    if "## Terms" in text:
        body = text.split("## Terms", 1)[1]
    data: dict[str, str] = {}
    quotes: dict[str, str] = {}
    for raw in body.splitlines():
        match = _TERM.match(raw.strip())
        if not match:
            continue
        key = match.group(1).lower()
        value = match.group(2).strip()
        data[key] = value
        quotes[key] = raw.strip()
    if data:
        return data, quotes
    return _parse_prose(text)


def _stores_from(value: str) -> list[str]:
    if not value:
        return []
    return [part.strip() for part in value.split("|") if part.strip()]


def load_agreements(folder: Path, stores: list[dict]) -> list[AgreementView]:
    """Load `agreements/*.md`. Amendments replace the terms they state; the highest number wins."""

    files = sorted(path for path in folder.glob("*.md") if path.is_file())
    return agreements_from_documents(
        [{"id": path.stem, "text": path.read_text(encoding="utf-8")} for path in files],
        stores,
    )


def agreements_from_documents(
    docs: list[dict[str, str]], stores: list[dict[str, Any]]
) -> list[AgreementView]:
    """Same merge as `load_agreements`, from documents the store already read."""

    bases: dict[str, tuple[dict[str, str], dict[str, str]]] = {}
    amendments: dict[str, list[tuple[int, dict[str, str], dict[str, str]]]] = {}
    for doc in docs:
        stem = doc["id"]
        text = doc["text"]
        data, quotes = parse_terms(text)
        amend = re.fullmatch(r"(A\d{3})_amend_(\d+)", stem, re.IGNORECASE)
        if amend:
            agreement_id = amend.group(1).upper()
            number = int(amend.group(2))
            amendments.setdefault(agreement_id, []).append((number, data, quotes))
            continue
        if re.fullmatch(r"A\d{3}", stem, re.IGNORECASE):
            agreement_id = stem.upper()
            data.setdefault("agreement_id", agreement_id)
            bases[agreement_id] = (data, quotes)

    stores_by_cluster: dict[str, list[str]] = {}
    for row in stores:
        cluster = str(row.get("cluster") or "").strip()
        store_id = str(row.get("store_id") or "").strip()
        if cluster and store_id:
            stores_by_cluster.setdefault(cluster, []).append(store_id)

    views: list[AgreementView] = []
    for agreement_id in sorted(bases):
        data, quotes = dict(bases[agreement_id][0]), dict(bases[agreement_id][1])
        file_for = {
            "start_date": agreement_id,
            "end_date": agreement_id,
            "monthly_fee_inr": agreement_id,
            "stores": agreement_id,
            "compliance_threshold_pct": agreement_id,
            "shelf_share_pct": agreement_id,
            "mechanic": agreement_id,
            "promo_code": agreement_id,
        }
        for number, amend_data, amend_quotes in sorted(
            amendments.get(agreement_id, [])
        ):
            file_id = f"{agreement_id}_amend_{number}"
            for key, value in amend_data.items():
                if key in ("agreement_id", "amendment"):
                    continue
                data[key] = value
                quotes[key] = amend_quotes.get(key, f"{key}: {value}")
                if key in file_for or key in (
                    "start_date",
                    "end_date",
                    "monthly_fee_inr",
                    "stores",
                    "compliance_threshold_pct",
                    "shelf_share_pct",
                ):
                    file_for[key] = file_id

        start = _parse_date(data.get("start_date", ""))
        end = _parse_date(data.get("end_date", ""))
        fee = _parse_int(data.get("monthly_fee_inr", ""))
        threshold = _parse_int(data.get("compliance_threshold_pct", ""))
        if start is None or end is None or fee is None or threshold is None:
            continue
        mechanic = (data.get("mechanic") or "").strip()
        retailer_id = (data.get("retailer_id") or "").strip()
        promo = (data.get("promo_code") or "").strip()
        cluster = (data.get("cluster") or "").strip() or None
        store_ids = _stores_from(data.get("stores", ""))
        if not store_ids and cluster:
            store_ids = sorted(stores_by_cluster.get(cluster, []))
        shelf = (
            _parse_int(data.get("shelf_share_pct", ""))
            if data.get("shelf_share_pct")
            else None
        )
        products = tuple(_stores_from(data.get("products", "")))
        views.append(
            AgreementView(
                agreement_id=agreement_id,
                retailer_id=retailer_id,
                promo_code=promo,
                mechanic=mechanic,
                start=start,
                end=end,
                fee=fee,
                threshold_pct=threshold,
                shelf_share=shelf,
                stores=frozenset(store_ids),
                products=products,
                cluster=cluster,
                file_for=file_for,
                quotes=quotes,
            )
        )
    return views
