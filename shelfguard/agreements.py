"""Read agreement markdown, including amendments, into effective terms."""

from __future__ import annotations

import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from shelfguard.models import AgreementView

_TERM = re.compile(r"^-\s+([a-z0-9_]+):\s*(.*)$", re.IGNORECASE)
_KNOWN_TERMS = {
    "agreement_id",
    "retailer_id",
    "promo_code",
    "mechanic",
    "start_date",
    "end_date",
    "monthly_fee_inr",
    "compliance_threshold_pct",
    "shelf_share_pct",
    "cluster",
    "stores",
    "products",
    "amendment",
}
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


_MONTHS = {
    "january": 1,
    "jan": 1,
    "february": 2,
    "feb": 2,
    "march": 3,
    "mar": 3,
    "april": 4,
    "apr": 4,
    "may": 5,
    "june": 6,
    "jun": 6,
    "july": 7,
    "jul": 7,
    "august": 8,
    "aug": 8,
    "september": 9,
    "sept": 9,
    "sep": 9,
    "october": 10,
    "oct": 10,
    "november": 11,
    "nov": 11,
    "december": 12,
    "dec": 12,
}
_MONTH = "|".join(sorted(_MONTHS, key=len, reverse=True))
_DATE_TOKEN = (
    rf"(?:\d{{1,2}}\s+(?:{_MONTH})\s+\d{{4}}"
    rf"|(?:{_MONTH})\s+\d{{4}}"
    rf"|\d{{4}}-\d{{2}}-\d{{2}})"
)
_RETAILERS = (
    ("Amberwell Stores", "R01"),
    ("Brightcart Hypermarkets", "R02"),
    ("Coralbay Grocers", "R03"),
    ("Dunewick Daily", "R04"),
    ("Emberleaf Mart", "R05"),
    ("Fernway Superstores", "R06"),
    ("Gullmoor Fresh", "R07"),
    ("Hazelpoint Retail", "R08"),
)
_BRANDS = (
    "Tamarind Lane",
    "Pebblewood",
    "Crestmoor",
    "Ravenfield",
    "Orchidmere",
    "Sunvale",
)
_CATEGORIES = (
    ("personal care", "personal_care"),
    ("home care", "home_care"),
    ("confectionery", "confectionery"),
    ("breakfast", "breakfast"),
    ("beverages", "beverages"),
    ("biscuits", "biscuits"),
    ("snacks", "snacks"),
    ("dairy", "dairy"),
)
_MECHANICS = (
    (
        "shelf_placement",
        ("shelf placement", "shelf space", "planogram share", "planogram"),
    ),
    (
        "price_cut",
        ("temporary price reduction", "promotional price", "price cut", "tpr"),
    ),
    (
        "display",
        ("end-cap display", "end-cap", "gondola end", "floor stand", "display"),
    ),
)


def _month_last(year: int, month: int) -> date:
    if month == 12:
        return date(year, 12, 31)
    return date(year, month + 1, 1) - timedelta(days=1)


def _read_date(token: str, *, as_end: bool) -> str | None:
    """ISO, '1 March 2026', or 'March 2026'. A bare month is the first or last day."""

    iso = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", token)
    if iso:
        return f"{iso.group(1)}-{iso.group(2)}-{iso.group(3)}"
    day = re.fullmatch(rf"(\d{{1,2}})\s+({_MONTH})\s+(\d{{4}})", token, re.I)
    if day:
        found = date(
            int(day.group(3)), _MONTHS[day.group(2).lower()], int(day.group(1))
        )
        return found.isoformat()
    month = re.fullmatch(rf"({_MONTH})\s+(\d{{4}})", token, re.I)
    if month:
        year = int(month.group(2))
        number = _MONTHS[month.group(1).lower()]
        found = _month_last(year, number) if as_end else date(year, number, 1)
        return found.isoformat()
    return None


def _fee_amount(text: str) -> tuple[str, str] | None:
    lakh = re.search(r"(\d+(?:\.\d+)?)\s*lakh", text, re.I)
    if lakh:
        rupees = int(round(float(lakh.group(1)) * 100_000))
        return str(rupees), lakh.group(0)
    fee = re.search(
        r"(?:monthly fee is(?: now)?|fee becomes|fee is|fee of|fee(?:\s+per\s+month)?|may claim)"
        r"\s*:?\s*(?:₹|Rs\.?|INR)?\s*(\d[\d,]*(?:\.\d+)?)",
        text,
        re.I,
    )
    if not fee:
        return None
    rupees = int(round(float(fee.group(1).replace(",", ""))))
    return str(rupees), fee.group(0)


def _percent(text: str) -> str | None:
    match = re.search(r"(\d+)\s*(?:%|percent|per cent)", text, re.I)
    if not match:
        return None
    return match.group(1)


def _parse_prose(text: str) -> tuple[dict[str, str], dict[str, str]]:
    """Read one agreement or amendment in the statement schema's allowed wording."""

    data: dict[str, str] = {}
    quotes: dict[str, str] = {}
    body = "\n".join(
        line
        for line in text.splitlines()
        if not re.match(r"Signed on\b", line.strip(), re.I)
    )
    retailer = re.search(r"\b(R\d{2})\b", body)
    if retailer:
        _put(data, quotes, "retailer_id", retailer.group(1), retailer.group(0))
    else:
        for name, retailer_id in _RETAILERS:
            if name.lower() in body.lower():
                _put(data, quotes, "retailer_id", retailer_id, name)
                break
    for promo in re.finditer(r"\b([A-Z]{3})-?(\d{4})\b", body):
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
    lowered = body.lower()
    for mechanic, phrases in _MECHANICS:
        if any(phrase in lowered for phrase in phrases):
            _put(data, quotes, "mechanic", mechanic, phrases[0])
            break
    span = re.search(
        rf"(?:from|(?:starts|begins) on)\s+({_DATE_TOKEN})\s+(?:to|until|and (?:ends|expires) on)\s+({_DATE_TOKEN})",
        body,
        re.I,
    )
    if span:
        start = _read_date(span.group(1), as_end=False)
        end = _read_date(span.group(2), as_end=True)
        if start:
            _put(data, quotes, "start_date", start, span.group(0))
        if end:
            _put(data, quotes, "end_date", end, span.group(0))
    if "start_date" not in data:
        start = re.search(
            rf"(?:start date is now|now starts on|starts on|begins on|start date\s*:)\s*({_DATE_TOKEN})",
            body,
            re.I,
        )
        if start:
            iso = _read_date(start.group(1), as_end=False)
            if iso:
                _put(data, quotes, "start_date", iso, start.group(0))
    if "end_date" not in data:
        end = re.search(
            rf"(?:end date is now|expires on|ends on|end date\s*:)\s*({_DATE_TOKEN})",
            body,
            re.I,
        )
        if end:
            iso = _read_date(end.group(1), as_end=True)
            if iso:
                _put(data, quotes, "end_date", iso, end.group(0))
    fee = _fee_amount(body)
    if fee:
        _put(data, quotes, "monthly_fee_inr", fee[0], fee[1])
    for sentence in re.split(r"(?<=[.])\s+|\n", body):
        if "shelf share" in sentence.lower():
            share = _percent(sentence)
            if share:
                _put(data, quotes, "shelf_share_pct", share, sentence.strip())
        elif re.search(r"compl|threshold|delivered|accepted", sentence, re.I):
            threshold = _percent(sentence)
            if threshold and "compliance_threshold_pct" not in data:
                _put(
                    data,
                    quotes,
                    "compliance_threshold_pct",
                    threshold,
                    sentence.strip(),
                )
    cluster = re.search(r"cluster\s+(R\d{2}-[NSEWC]\d+)", body, re.I)
    listed = re.search(
        r"(?:stores covered are now|complete list of stores is now|"
        r"participating stores are now|stores are now|stores is now|"
        r"participating stores|following stores|these stores|"
        r"stores taking part are|covers these stores|in stores)\s*:?\s*([^\n]+)",
        body,
        re.I,
    )
    if cluster:
        _put(data, quotes, "cluster", cluster.group(1).upper(), cluster.group(0))
        _put(data, quotes, "stores", "", cluster.group(0))
    elif listed:
        shops = re.findall(r"S\d{3}", listed.group(1))
        if shops:
            _put(data, quotes, "stores", "|".join(shops), listed.group(0))
    products = list(dict.fromkeys(re.findall(r"\bP\d{3}\b", body)))
    if products:
        _put(data, quotes, "products", "|".join(products), " ".join(products))
    else:
        brand = next((name for name in _BRANDS if name.lower() in lowered), None)
        category = next((key for label, key in _CATEGORIES if label in lowered), None)
        if brand:
            _put(data, quotes, "brand", brand, brand)
        if category:
            _put(data, quotes, "category", category, category)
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
    if any(key in _KNOWN_TERMS for key in data):
        return data, quotes
    return _parse_prose(text)


def _stores_from(value: str) -> list[str]:
    if not value:
        return []
    return [part.strip() for part in value.split("|") if part.strip()]


def load_agreements(
    folder: Path, stores: list[dict], products: list[dict] | None = None
) -> list[AgreementView]:
    """Load `agreements/*.md`. Amendments replace the terms they state; the highest number wins."""

    files = sorted(path for path in folder.glob("*.md") if path.is_file())
    return agreements_from_documents(
        [{"id": path.stem, "text": path.read_text(encoding="utf-8")} for path in files],
        stores,
        products,
    )


def agreements_from_documents(
    docs: list[dict[str, str]],
    stores: list[dict[str, Any]],
    products: list[dict[str, Any]] | None = None,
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
        products_ids = _stores_from(data.get("products", ""))
        if not products_ids and products:
            brand = data.get("brand", "")
            category = data.get("category", "")
            products_ids = [
                str(row.get("product_id") or "")
                for row in products
                if str(row.get("brand") or "") == brand
                and (not category or str(row.get("category") or "") == category)
                and row.get("product_id")
            ]
        products_tuple = tuple(products_ids)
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
                products=products_tuple,
                cluster=cluster,
                file_for=file_for,
                quotes=quotes,
            )
        )
    return views
