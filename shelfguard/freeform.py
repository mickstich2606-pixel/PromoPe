"""Extract canonical promotion terms from the supplied prose and table documents.

The extractor reads terms, never the answer key. It also accepts the structured
``- key: value`` documents used by the project's own generator.
"""

from __future__ import annotations

import calendar
import re
from datetime import date, datetime

from shelfguard.normalization import parse_date

_MONTH_NAME = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
_DATE_TOKEN = re.compile(
    r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4}|"
    rf"\d{{1,2}}(?:st|nd|rd|th)?\s+{_MONTH_NAME}\s+\d{{4}}|"
    rf"{_MONTH_NAME}\s+\d{{1,2}},?\s+\d{{4}}|{_MONTH_NAME}\s+\d{{4}})\b",
    re.I,
)
_STORE = re.compile(r"\bS\d{3,4}\b", re.I)
_PRODUCT = re.compile(r"\bP\d{3,4}\b", re.I)
_CLUSTER = re.compile(r"\bR\d{2,3}-[A-Za-z0-9-]+\b", re.I)
_PROMO = re.compile(r"\b(?:NV-R\d{3}-\d{2}-\d{4}|PC-\d{4})\b", re.I)
_MONEY = re.compile(r"(?:INR|Rs\.?|₹)\s*([\d,.]+)\s*(lakh)?", re.I)
_PERCENT = re.compile(r"(\d+(?:\.\d+)?)\s*(?:%|percent|per\s+cent)", re.I)


def _month(value: str) -> tuple[int, int] | None:
    token = re.sub(r"(?<=\d)(?:st|nd|rd|th)\b", "", value.strip(), flags=re.I)
    parsed_full = parse_date(token)
    if parsed_full is not None:
        return parsed_full.year, parsed_full.month
    if "/" in token:
        return None
    for fmt in (
        "%d %b %Y",
        "%d %B %Y",
        "%b %d, %Y",
        "%B %d, %Y",
        "%b %d %Y",
        "%B %d %Y",
        "%b %Y",
        "%B %Y",
    ):
        try:
            parsed = datetime.strptime(token, fmt)
            return parsed.year, parsed.month
        except ValueError:
            continue
    return None


def _boundary(value: tuple[int, int], end: bool) -> str:
    year, month = value
    return date(
        year, month, calendar.monthrange(year, month)[1] if end else 1
    ).isoformat()


def _range(line: str) -> tuple[str, str] | None:
    months = [
        parsed for token in _DATE_TOKEN.findall(line) if (parsed := _month(token))
    ]
    if len(months) < 2:
        return None
    return _boundary(months[0], False), _boundary(months[1], True)


def prose_terms(
    text: str, *, amendment: bool = False
) -> tuple[dict[str, str], dict[str, str]]:
    """Return extracted fields and the source line for each field."""
    data: dict[str, str] = {}
    quotes: dict[str, str] = {}

    def put(key: str, value: str, line: str) -> None:
        data[key] = value
        quotes[key] = line.strip()

    for raw in text.splitlines():
        line = raw.strip()
        low = line.lower()
        if not line:
            continue
        # Dates on signatures are not promotion dates.
        if re.search(r"signed|signature|issued|dated|date of issue", low):
            continue
        if re.search(r"\b(start date|end date)\b", low):
            tokens = [
                parsed
                for token in _DATE_TOKEN.findall(line)
                if (parsed := _month(token))
            ]
            if tokens:
                if "start date" in low:
                    put("start_date", _boundary(tokens[0], False), line)
                if "end date" in low:
                    put("end_date", _boundary(tokens[0], True), line)
        elif re.search(r"\b(term|valid|validity|period|runs|dates)\b", low):
            period = _range(line)
            if period:
                put("start_date", period[0], line)
                put("end_date", period[1], line)

        if "fee" in low or "consideration" in low:
            amount = _MONEY.search(line)
            if amount:
                number = float(amount.group(1).replace(",", ""))
                put(
                    "monthly_fee_inr",
                    str(round(number * (100_000 if amount.group(2) else 1))),
                    line,
                )
        if re.search(r"compliance|visited stores|compliance target", low):
            pct = _PERCENT.search(line)
            if pct:
                put("compliance_threshold_pct", str(round(float(pct.group(1)))), line)
        if re.search(r"share|facings|category space", low):
            pct = _PERCENT.search(line)
            if pct:
                put("shelf_share_pct", str(round(float(pct.group(1)))), line)

        if re.search(r"\b(stores|outlets|store coverage|cluster)\b", low):
            stores = _STORE.findall(line)
            cluster = _CLUSTER.search(line)
            if stores:
                put("stores", "|".join(store.upper() for store in stores), line)
            elif cluster:
                put("cluster", cluster.group(0), line)
                # A changed cluster replaces a former explicit list.
                if amendment:
                    put("stores", "", line)
        if not amendment:
            if re.search(r"\b(products|skus)\b", low):
                products = _PRODUCT.findall(line)
                if products:
                    put(
                        "products",
                        "|".join(product.upper() for product in products),
                        line,
                    )
            if re.search(
                r"\b(retailer|counterparty|customer|retail partner|agreed with|between)\b",
                low,
            ):
                retailer = re.search(r"\bR\d{2,3}\b", line, re.I)
                if retailer:
                    put("retailer_id", retailer.group(0).upper(), line)
            code = _PROMO.search(line)
            if code:
                put("promo_code", code.group(0).upper(), line)
            if re.search(
                r"price[_ ]cut|price reduction|promotional price|promo price|price tag",
                low,
            ):
                put("mechanic", "price_cut", line)
            elif re.search(r"display|end.?cap", low):
                put("mechanic", "display", line)
            elif re.search(r"shelf placement|facings|planogram", low):
                put("mechanic", "shelf_placement", line)
    if not amendment and "retailer_id" not in data:
        code = data.get("promo_code", "")
        retailer = re.search(r"\bR\d{2,3}\b", code)
        if retailer:
            put("retailer_id", retailer.group(0), quotes.get("promo_code", code))
    return data, quotes
