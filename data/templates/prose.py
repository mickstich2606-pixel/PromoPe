"""Agreement documents in the statement schema's prose. Each term is stated once."""

from __future__ import annotations


def _fee(value: int | str) -> str:
    return f"Rs. {value}"


def _mechanic(name: str) -> str:
    return {
        "display": "display",
        "shelf_placement": "shelf placement",
        "price_cut": "price cut",
    }.get(name, name)


def render_agreement(variant: int, fields: dict) -> str:
    """One original agreement. variant is unused; the seed still picks a template number."""

    del variant
    if fields.get("as_cluster"):
        where = f"all stores in cluster {fields['cluster']}"
    else:
        where = "stores " + ", ".join(fields["stores"])
    products = ", ".join(fields["products"])
    shelf = ""
    if fields.get("shelf_share") is not None:
        shelf = f" The agreed shelf share is {fields['shelf_share']}%."
    body = (
        f"# Promotion agreement {fields['agreement_id']}\n\n"
        f"Halvora Consumer Products and {fields['retailer_name']} ({fields['retailer_id']}) "
        f"agree a {_mechanic(fields['mechanic'])} on {products} in {where}, "
        f"from {fields['start']} to {fields['end']}.\n\n"
        f"The fee is {_fee(fields['fee'])} per month. The promotion counts as delivered "
        f"when at least {fields['threshold']}% of visited stores comply. "
        f"Quote promo code {fields['promo_code']} on every claim.{shelf}\n\n"
        f"Signed on 2025-12-12\n"
    )
    return body


def render_amendment(
    variant: int,
    agreement_id: str,
    number: int,
    changes: list[tuple[str, str]],
    retailer_name: str,
) -> str:
    """An amendment states only the terms it changes, each with its new value."""

    del variant, retailer_name
    lines = [f"# Amendment {number} to {agreement_id}", ""]
    for key, value in changes:
        if key == "start_date":
            lines.append(f"The start date is now {value}.")
        elif key == "end_date":
            lines.append(f"The end date is now {value}.")
        elif key == "stores":
            shops = ", ".join(part for part in value.split("|") if part)
            lines.append(f"The stores are now {shops}.")
        elif key == "monthly_fee_inr":
            lines.append(f"The monthly fee is now {_fee(value)} per month.")
        elif key == "compliance_threshold_pct":
            lines.append(f"The compliance threshold is now {value}%.")
    lines.append("")
    lines.append("Signed on 2026-01-15")
    lines.append("")
    return "\n".join(lines)
