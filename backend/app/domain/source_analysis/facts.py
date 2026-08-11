from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class ComparativeFactDefinition:
    key: str
    aliases: tuple[str, ...]
    statement: str
    note_number: int | None = None


_FACE_FACTS = (
    ComparativeFactDefinition(
        "BS_OWNERS_FUNDS",
        ("owners funds", "owner's funds", "proprietors funds", "partners funds"),
        "BALANCE_SHEET",
    ),
    ComparativeFactDefinition(
        "BS_TOTAL_LIABILITIES",
        ("liabilities", "total liabilities"),
        "BALANCE_SHEET",
    ),
    ComparativeFactDefinition(
        "BS_ASSETS_BEFORE_TOTAL",
        ("assets",),
        "BALANCE_SHEET",
    ),
    ComparativeFactDefinition(
        "BS_TOTAL_ASSETS",
        ("total assets", "total assets application of funds"),
        "BALANCE_SHEET",
    ),
    ComparativeFactDefinition(
        "BS_TOTAL_OWNERS_FUNDS_AND_LIABILITIES",
        (
            "total owners funds and liabilities",
            "total equity and liabilities",
            "total liabilities and owners funds",
            "total liabilities and equity",
            "total sources of funds",
        ),
        "BALANCE_SHEET",
    ),
    ComparativeFactDefinition(
        "BS_CASH_AND_CASH_EQUIVALENTS",
        ("cash and cash equivalents", "cash cash equivalents and bank balances"),
        "BALANCE_SHEET",
        17,
    ),
    ComparativeFactDefinition(
        "PNL_REVENUE_FROM_OPERATIONS",
        ("revenue from operations", "revenue from operation", "revenue"),
        "PROFIT_AND_LOSS",
        19,
    ),
    ComparativeFactDefinition(
        "PNL_OTHER_INCOME",
        ("other income",),
        "PROFIT_AND_LOSS",
        20,
    ),
    ComparativeFactDefinition(
        "PNL_TOTAL_INCOME",
        ("total income", "total revenue"),
        "PROFIT_AND_LOSS",
    ),
    ComparativeFactDefinition(
        "PNL_TOTAL_EXPENSES",
        ("total expenses", "total expense", "expenses"),
        "PROFIT_AND_LOSS",
    ),
    ComparativeFactDefinition(
        "PNL_PROFIT_BEFORE_TAX",
        ("profit before tax", "profit before taxation"),
        "PROFIT_AND_LOSS",
    ),
    ComparativeFactDefinition(
        "PNL_TAX_EXPENSE",
        ("tax expense", "tax expenses", "taxation"),
        "PROFIT_AND_LOSS",
    ),
    ComparativeFactDefinition(
        "PNL_PROFIT_FOR_YEAR",
        (
            "profit for the year",
            "profit for the period",
            "profit after tax",
            "net profit after tax",
        ),
        "PROFIT_AND_LOSS",
    ),
    ComparativeFactDefinition(
        "CF_CLOSING_CASH",
        (
            "cash and cash equivalents at end of year",
            "cash and cash equivalents at the end of the year",
            "closing cash and cash equivalents",
        ),
        "CASH_FLOW",
    ),
)

_NOTE_ALIASES: dict[int, tuple[str, ...]] = {
    3: ("owners capital", "owners capital accounts", "capital accounts"),
    4: ("reserves and surplus", "reserves surplus"),
    5: ("borrowings",),
    6: ("deferred tax assets liabilities net", "deferred tax liability net"),
    7: ("other long term liabilities", "other non current liabilities"),
    8: ("provisions",),
    9: ("trade payables",),
    10: ("other current liabilities",),
    11: ("property plant and equipment", "tangible and intangible assets"),
    12: ("investments",),
    13: ("loans and advances",),
    14: ("other non current assets",),
    15: ("inventories",),
    16: ("trade receivables",),
    17: ("cash and bank balances",),
    18: ("other current assets",),
    19: ("revenue from operations note",),
    20: ("other income note",),
    21: ("cost of materials consumed and purchases",),
    22: ("changes in inventories",),
    23: ("employee benefits expense",),
    24: ("finance costs",),
    25: ("depreciation and amortisation expense", "depreciation and amortization expense"),
    26: ("other expenses",),
    27: ("contingent liabilities and commitments",),
    28: ("related party disclosures",),
    29: ("events after reporting period",),
    30: ("segment information",),
}

COMPARATIVE_FACTS: tuple[ComparativeFactDefinition, ...] = _FACE_FACTS + tuple(
    ComparativeFactDefinition(
        f"NOTE_{number}_TOTAL",
        (
            f"note {number} total",
            f"total note {number}",
            *_NOTE_ALIASES[number],
        ),
        "NOTES",
        number,
    )
    for number in range(3, 31)
)


def _normalize_label(value: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", value.casefold()).split())


_BY_ALIAS = {
    _normalize_label(alias): definition
    for definition in COMPARATIVE_FACTS
    for alias in definition.aliases
}


def canonical_fact_for_label(label: str) -> ComparativeFactDefinition | None:
    return _BY_ALIAS.get(_normalize_label(label))
