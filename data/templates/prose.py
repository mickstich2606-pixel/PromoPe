"""Three ways to say the same promotion terms. A seed picks one per agreement."""

from __future__ import annotations


def _stores(stores: list[str]) -> str:
    return ", ".join(stores)


def _terms_block(lines: list[tuple[str, str]]) -> str:
    body = "\n".join(f"- {key}: {value}" for key, value in lines)
    return f"## Terms\n{body}\n"


def _shelf_sentence(shelf: int | None) -> str:
    if shelf is None:
        return ""
    return f" The agreed shelf share is {shelf} percent."


def render_agreement(variant: int, fields: dict) -> str:
    """Prose plus a terms block. The terms block is what the parser reads; the prose states the same facts."""

    shelf = fields.get("shelf_share")
    shelf_line = [("shelf_share_pct", str(shelf))] if shelf is not None else []
    terms = _terms_block(
        [
            ("agreement_id", fields["agreement_id"]),
            ("retailer_id", fields["retailer_id"]),
            ("retailer_name", fields["retailer_name"]),
            ("promo_code", fields["promo_code"]),
            ("mechanic", fields["mechanic"]),
            ("start_date", fields["start"]),
            ("end_date", fields["end"]),
            ("monthly_fee_inr", str(fields["fee"])),
            ("compliance_threshold_pct", str(fields["threshold"])),
            *shelf_line,
            ("cluster", fields["cluster"]),
            ("stores", "|".join(fields["stores"])),
            ("products", "|".join(fields["products"])),
        ]
    )
    common = (
        f"{fields['agreement_id']} with {fields['retailer_name']} ({fields['retailer_id']}), "
        f"promo code {fields['promo_code']}, mechanic {fields['mechanic']}, "
        f"from {fields['start']} to {fields['end']}, monthly fee INR {fields['fee']}, "
        f"compliance threshold {fields['threshold']} percent, cluster {fields['cluster']}, "
        f"stores {_stores(fields['stores'])}, products {', '.join(fields['products'])}."
        f"{_shelf_sentence(shelf)}"
    )
    variant = variant % 3
    if variant == 0:
        prose = (
            f"# Promotion agreement {fields['agreement_id']}\n\n"
            f"{fields['retailer_name']} will run this promotion in cluster {fields['cluster']}. {common}\n\n"
        )
    elif variant == 1:
        prose = (
            f"# Trade promotion {fields['agreement_id']}\n\n"
            f"This schedule is the signed promotion for {fields['retailer_name']}. "
            f"The commercial team should settle it monthly. {common}\n\n"
        )
    else:
        prose = (
            f"# Agreement {fields['agreement_id']}\n\n"
            f"Key account plan for {fields['retailer_name']}. "
            f"Field sales executes the mechanic and finance settles the monthly fee. {common}\n\n"
        )
    return prose + terms


def render_amendment(
    variant: int,
    agreement_id: str,
    number: int,
    changes: list[tuple[str, str]],
    retailer_name: str,
) -> str:
    described = ", ".join(f"{key} is now {value}" for key, value in changes)
    variant = variant % 3
    if variant == 0:
        opening = (
            f"# Amendment {number} to {agreement_id}\n\n"
            f"This amendment replaces the stated terms of {agreement_id} with {retailer_name}. {described}.\n\n"
        )
    elif variant == 1:
        opening = (
            f"# Revised terms {agreement_id}, amendment {number}\n\n"
            f"{retailer_name} and the brand replace the following terms of {agreement_id}. {described}.\n\n"
        )
    else:
        opening = (
            f"# {agreement_id} amendment {number}\n\n"
            f"The earlier wording of {agreement_id} is withdrawn for the terms named here. {described}.\n\n"
        )
    terms = _terms_block(
        [("agreement_id", agreement_id), ("amendment", str(number)), *changes]
    )
    return opening + terms
