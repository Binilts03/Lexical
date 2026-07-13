from __future__ import annotations


def build_management_representation_letter(canonical_state: dict) -> str:
    entity = canonical_state.get("entity", {})
    period = canonical_state.get("period", {})
    notes = canonical_state.get("notes", {})
    name = str(entity.get("name") or "the entity")
    period_end = str(period.get("end") or "the reporting date")
    paragraphs = [
        "Management Representation Letter",
        "",
        f"On the letterhead of {name}",
        "",
        "To",
        "The Statutory Auditor / Practitioner",
        "",
        (
            "Subject: Representation in connection with the financial statements of "
            f"{name} for the period ended {period_end}."
        ),
        "",
        (
            "Management confirms, to the best of its knowledge and belief after making "
            "appropriate enquiries, that it is responsible for the preparation and fair "
            "presentation of the financial statements in accordance with the applicable "
            "financial reporting framework."
        ),
        (
            "Management has provided complete books of account, trial balance, supporting "
            "schedules, records, documents, explanations, and unrestricted access to persons "
            "and information relevant to the engagement."
        ),
        (
            "All transactions have been recorded in the accounting records and reflected in "
            "the financial statements. Accounting policies, estimates, and judgements used in "
            "preparing the financial statements are reasonable and consistently applied."
        ),
        (
            "Management has disclosed all known actual or possible non-compliance with laws "
            "and regulations, contractual defaults, fraud or suspected fraud, and allegations "
            "of fraud that may affect the financial statements."
        ),
        (
            "All known actual or possible litigation and claims have been disclosed and "
            "appropriately considered in the financial statements."
        ),
        (
            "All events after the reporting date that require adjustment or disclosure have "
            "been adjusted or disclosed as subsequent events."
        ),
        (
            "Management has assessed the entity's ability to continue as a going concern and "
            "has disclosed all matters that may cast significant doubt on that assessment."
        ),
    ]
    if _has_inventory(notes):
        paragraphs.append(
            "Management confirms that inventory quantities and valuation records have been "
            "reviewed and are stated at the lower of cost and net realisable value where "
            "applicable."
        )
    if _has_cash(notes):
        paragraphs.append(
            "Management confirms that cash and bank balances are supported by books, bank "
            "statements, and cash records available to the entity."
        )
    if _has_related_party(notes):
        paragraphs.append(
            "Management confirms that related party relationships, transactions, balances, "
            "and terms have been disclosed to the preparer."
        )
    paragraphs.extend(
        [
            (
                "Management confirms that assets are owned or controlled by the entity, "
                "liabilities and obligations known to management have been recorded or "
                "disclosed, and commitments and contingencies have been communicated for "
                "appropriate disclosure."
            ),
            (
                "This draft is generated from engagement data for management confirmation "
                "and is not an audit opinion."
            ),
            "",
            f"For {name}",
            "",
            "Management signatory",
            "Name:",
            "Designation:",
            "Date:",
            "Place:",
        ]
    )
    return "\n".join(paragraphs) + "\n"


def _has_inventory(notes: dict) -> bool:
    note = notes.get("note_15", {}) if isinstance(notes, dict) else {}
    if _amount(note.get("total_cy")):
        return True
    return any(
        _amount(value)
        for key, value in (note.get("inventory_breakup") or {}).items()
        if key != "total_py"
    )


def _has_cash(notes: dict) -> bool:
    note = notes.get("note_17", {}) if isinstance(notes, dict) else {}
    return bool(
        _amount((note.get("cash_and_cash_equivalents") or {}).get("total_cy"))
        or _amount((note.get("other_bank_balances") or {}).get("total_cy"))
        or _amount(note.get("total_cy"))
    )


def _has_related_party(notes: dict) -> bool:
    details = (notes.get("note_28", {}) if isinstance(notes, dict) else {}).get(
        "related_party_details",
        {},
    )
    return isinstance(details, dict) and (
        bool(details.get("applicable"))
        or bool(details.get("parties"))
        or bool(details.get("transactions"))
    )


def _amount(value: object) -> bool:
    try:
        return float(value or 0) != 0
    except (TypeError, ValueError):
        return False
