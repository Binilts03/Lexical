import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

BalanceNature = Literal["CREDIT", "DEBIT", "ZERO"]
Confidence = Literal["HIGH", "MEDIUM", "LOW"]
ClassificationSource = Literal[
    "PRIOR_YEAR",
    "TALLY_GROUP",
    "ZOHO_ACCOUNT_TYPE",
    "KEYWORD",
    "USER_MANUAL",
    "UNCLASSIFIED",
]


@dataclass(frozen=True)
class LedgerRow:
    ledger_name: str
    parent_group: str | None
    primary_group: str | None
    closing_balance: float
    opening_balance: float | None = None
    source_account_type: str | None = None
    source_channel: str | None = None


@dataclass(frozen=True)
class ClassificationResult:
    ledger_name: str
    icai_note: str
    confidence: Confidence
    classification_source: ClassificationSource
    confirmed: bool
    closing_balance: float
    balance_nature: BalanceNature
    reason: str
    icai_subclassification: str | None = None


@dataclass(frozen=True)
class ClassificationSummary:
    mappings: list[ClassificationResult]
    unclassified_balance: float


@dataclass(frozen=True)
class MappingRule:
    note: str
    subclassification: str | None = None
    confidence: Confidence = "HIGH"
    requires_review: bool = False


LEDGER_NAME_RULES: dict[str, MappingRule] = {
    # Trialbalance.xml edge-case overrides: specific ledger names that should
    # win over group-level mappings so they land in real notes.
    "purchase of rubble": MappingRule("NOTE_21_COST_OF_MATERIALS"),
    "purchase of granite rubble": MappingRule("NOTE_21_COST_OF_MATERIALS"),
    "purchase of quarry waste": MappingRule("NOTE_21_COST_OF_MATERIALS"),
    "wages": MappingRule("NOTE_23_EMPLOYEE_BENEFITS"),
    "opening stock": MappingRule("NOTE_18_OTHER_CURRENT_ASSETS"),
    "ksfe chitty": MappingRule("NOTE_18_OTHER_CURRENT_ASSETS"),
    "ict available": MappingRule("NOTE_18_OTHER_CURRENT_ASSETS"),
    "deposits (asset)": MappingRule("NOTE_17_CASH_AND_BANK", "FIXED_DEPOSITS_REVIEW"),
    "depreciation": MappingRule("NOTE_25_DEPRECIATION_AND_AMORTIZATION"),
    "rental (plant and machinery)": MappingRule("NOTE_19_REVENUE_FROM_OPERATIONS"),
    "gst payable": MappingRule("NOTE_10_OTHER_CURRENT_LIABILITIES"),
    "tds collection": MappingRule("NOTE_10_OTHER_CURRENT_LIABILITIES"),
}

TALLY_GROUP_RULES: dict[str, MappingRule] = {
    "capital account": MappingRule("NOTE_3A_CAPITAL"),
    "partners' capital account": MappingRule("NOTE_3A_CAPITAL"),
    "partners current account": MappingRule("NOTE_3B_CURRENT"),
    "partners' current account": MappingRule("NOTE_3B_CURRENT"),
    "partners current a/c": MappingRule("NOTE_3B_CURRENT"),
    "partners' current a/c": MappingRule("NOTE_3B_CURRENT"),
    "reserves & surplus": MappingRule("NOTE_4_RESERVES"),
    "profit & loss a/c": MappingRule("NOTE_4_UNDISTRIBUTED_SURPLUS"),
    "bank od accounts": MappingRule("NOTE_5_ST_BORROWINGS", "LOANS_REPAYABLE_ON_DEMAND_BANKS"),
    "secured loans": MappingRule(
        "NOTE_5_LT_BORROWINGS",
        "TERM_LOANS_SECURED_REVIEW",
        "MEDIUM",
        True,
    ),
    "unsecured loans": MappingRule("NOTE_5_BORROWINGS", "UNSECURED_REVIEW", "MEDIUM", True),
    "loans (liability)": MappingRule("NOTE_5_BORROWINGS", "UNSECURED_REVIEW", "MEDIUM", True),
    "duties & taxes": MappingRule("NOTE_10_OTHER_CURRENT_LIABILITIES"),
    "provisions": MappingRule("NOTE_8_PROVISIONS"),
    "sundry creditors": MappingRule("NOTE_9_TRADE_PAYABLES"),
    # G2: User-defined current liability group names common in Tally books
    "expense payable": MappingRule(
        "NOTE_10_OTHER_CURRENT_LIABILITIES", "EXPENSE_PAYABLE", "MEDIUM", True
    ),
    "expenses payable": MappingRule(
        "NOTE_10_OTHER_CURRENT_LIABILITIES", "EXPENSE_PAYABLE", "MEDIUM", True
    ),
    "accrued liabilities": MappingRule(
        "NOTE_10_OTHER_CURRENT_LIABILITIES", "ACCRUED_LIABILITIES", "MEDIUM", True
    ),
    "outstanding expenses": MappingRule(
        "NOTE_10_OTHER_CURRENT_LIABILITIES", "EXPENSE_PAYABLE", "MEDIUM", True
    ),
    "current maturities": MappingRule(
        "NOTE_10_OTHER_CURRENT_LIABILITIES", "CURRENT_MATURITIES", "MEDIUM", True
    ),
    "statutory liabilities": MappingRule(
        "NOTE_10_OTHER_CURRENT_LIABILITIES", "STATUTORY_PAYABLE", "MEDIUM", True
    ),
    "fixed assets": MappingRule("NOTE_11_PPE"),
    "accumulated depreciation": MappingRule("NOTE_11_PPE_ACCUMULATED_DEPRECIATION"),
    "capital work-in-progress": MappingRule("NOTE_11_CWIP"),
    # G3: Construction Expenses is a user-defined asset group often used for CWIP in Tally
    "construction expenses": MappingRule("NOTE_11_CWIP", None, "MEDIUM", True),
    "construction work in progress": MappingRule("NOTE_11_CWIP", None, "MEDIUM", True),
    "investments": MappingRule("NOTE_12_INVESTMENTS"),
    "cash-in-hand": MappingRule("NOTE_17_CASH_AND_BANK", "CASH_ON_HAND"),
    "bank accounts": MappingRule("NOTE_17_CASH_AND_BANK", "CURRENT_ACCOUNTS"),
    "fixed deposits": MappingRule("NOTE_17_CASH_AND_BANK", "FIXED_DEPOSITS_REVIEW", "MEDIUM", True),
    "stock-in-hand": MappingRule("NOTE_15_INVENTORIES"),
    "sundry debtors": MappingRule("NOTE_16_TRADE_RECEIVABLES"),
    "loans & advances (asset)": MappingRule("NOTE_13_LOANS_AND_ADVANCES"),
    "deposits (asset)": MappingRule("NOTE_14_OR_17_DEPOSITS_REVIEW", None, "MEDIUM", True),
    "advance tax": MappingRule("NOTE_13_LOANS_AND_ADVANCES", "ADVANCE_TAX"),
    "tds receivable": MappingRule("NOTE_13_LOANS_AND_ADVANCES", "TDS_RECEIVABLE"),
    "gst input credit": MappingRule("NOTE_13_LOANS_AND_ADVANCES", "GST_INPUT_CREDIT"),
    "sales accounts": MappingRule("NOTE_19_REVENUE_FROM_OPERATIONS"),
    "direct income": MappingRule("NOTE_19_REVENUE_FROM_OPERATIONS"),
    "direct incomes": MappingRule("NOTE_19_REVENUE_FROM_OPERATIONS"),
    "indirect income": MappingRule("NOTE_20_OTHER_INCOME"),
    "indirect incomes": MappingRule("NOTE_20_OTHER_INCOME"),
    "suspense a/c": MappingRule("NOTE_18_OTHER_CURRENT_ASSETS"),
    "purchase accounts": MappingRule("NOTE_21_OR_26_PURCHASES_REVIEW", None, "MEDIUM", True),
    "direct expenses": MappingRule("NOTE_21_23_OR_26_EXPENSES_REVIEW", None, "MEDIUM", True),
    "salaries": MappingRule("NOTE_23_EMPLOYEE_BENEFITS"),
    "interest on loan": MappingRule("NOTE_24_FINANCE_COSTS"),
    "depreciation": MappingRule("NOTE_25_DEPRECIATION_AND_AMORTIZATION"),
    "indirect expenses": MappingRule("NOTE_26_OTHER_EXPENSES"),
    "miscellaneous expenses (asset)": MappingRule("NOTE_18_OTHER_CURRENT_ASSETS"),
    "misc. expenses (asset)": MappingRule("NOTE_18_OTHER_CURRENT_ASSETS"),
}

TALLY_REPORT_GROUP_RULES: dict[str, MappingRule] = {
    "current liabilities": MappingRule(
        "NOTE_10_OR_8_CURRENT_LIABILITY_REVIEW",
        confidence="MEDIUM",
        requires_review=True,
    ),
    "current assets": MappingRule(
        "NOTE_13_OR_18_OTHER_CURRENT_ASSET_REVIEW",
        confidence="MEDIUM",
        requires_review=True,
    ),
}

ZOHO_ACCOUNT_TYPE_RULES: dict[str, MappingRule] = {
    "equity": MappingRule("NOTE_3A_CAPITAL", confidence="MEDIUM", requires_review=True),
    "accounts_payable": MappingRule(
        "NOTE_9_TRADE_PAYABLES",
        confidence="MEDIUM",
        requires_review=True,
    ),
    "other_current_liability": MappingRule(
        "NOTE_10_OR_8_CURRENT_LIABILITY_REVIEW",
        confidence="LOW",
        requires_review=True,
    ),
    "long_term_liability": MappingRule(
        "NOTE_7_OTHER_LONG_TERM_LIABILITIES",
        confidence="MEDIUM",
        requires_review=True,
    ),
    "loans_and_borrowing": MappingRule(
        "NOTE_5_BORROWINGS",
        confidence="MEDIUM",
        requires_review=True,
    ),
    "lease_liability": MappingRule(
        "NOTE_5_OR_10_LEASE_LIABILITY_REVIEW",
        confidence="LOW",
        requires_review=True,
    ),
    "fixed_asset": MappingRule("NOTE_11_PPE", confidence="MEDIUM", requires_review=True),
    "intangible_asset": MappingRule(
        "NOTE_11_INTANGIBLES",
        confidence="MEDIUM",
        requires_review=True,
    ),
    "accounts_receivable": MappingRule(
        "NOTE_16_TRADE_RECEIVABLES",
        confidence="MEDIUM",
        requires_review=True,
    ),
    "other_current_asset": MappingRule(
        "NOTE_13_OR_18_OTHER_CURRENT_ASSET_REVIEW",
        confidence="LOW",
        requires_review=True,
    ),
    "cash": MappingRule("NOTE_17_CASH_AND_BANK", confidence="MEDIUM", requires_review=True),
    "bank": MappingRule("NOTE_17_CASH_AND_BANK", confidence="MEDIUM", requires_review=True),
    "other_asset": MappingRule("NOTE_14_OTHER_ASSETS", confidence="LOW", requires_review=True),
    "financial_asset": MappingRule(
        "NOTE_12_INVESTMENTS",
        confidence="MEDIUM",
        requires_review=True,
    ),
    "income": MappingRule(
        "NOTE_19_REVENUE_FROM_OPERATIONS",
        confidence="MEDIUM",
        requires_review=True,
    ),
    "other_income": MappingRule("NOTE_20_OTHER_INCOME", confidence="MEDIUM", requires_review=True),
    "expense": MappingRule("NOTE_26_OTHER_EXPENSES", confidence="LOW", requires_review=True),
    "cost_of_goods_sold": MappingRule(
        "NOTE_21_COST_OF_MATERIALS",
        confidence="MEDIUM",
        requires_review=True,
    ),
    "other_expense": MappingRule(
        "NOTE_26_OTHER_EXPENSES_REVIEW",
        confidence="LOW",
        requires_review=True,
    ),
    "employee_benefit_expense": MappingRule(
        "NOTE_23_EMPLOYEE_BENEFITS",
        confidence="MEDIUM",
        requires_review=True,
    ),
    "finance_expense": MappingRule(
        "NOTE_24_FINANCE_COSTS",
        confidence="MEDIUM",
        requires_review=True,
    ),
    "depreciation_expense": MappingRule(
        "NOTE_25_DEPRECIATION_AND_AMORTIZATION",
        confidence="MEDIUM",
        requires_review=True,
    ),
    "tax_expense": MappingRule("PNL_TAX_LINE", confidence="MEDIUM", requires_review=True),
}

KEYWORD_RULES: tuple[tuple[tuple[str, ...], MappingRule], ...] = (
    (
        ("salary", "salaries", "wages", "bonus"),
        MappingRule("NOTE_23_EMPLOYEE_BENEFITS", confidence="MEDIUM", requires_review=True),
    ),
    (("rent", "rental", "rentals"), MappingRule("NOTE_26_OTHER_EXPENSES", "RENT", "MEDIUM", True)),
    (
        ("depreciation", "amortisation", "amortization"),
        MappingRule(
            "NOTE_25_DEPRECIATION_AND_AMORTIZATION",
            confidence="MEDIUM",
            requires_review=True,
        ),
    ),
    (
        ("interest", "finance cost"),
        MappingRule("NOTE_24_FINANCE_COSTS", confidence="MEDIUM", requires_review=True),
    ),
    (
        ("sales", "revenue"),
        MappingRule(
            "NOTE_19_REVENUE_FROM_OPERATIONS",
            confidence="MEDIUM",
            requires_review=True,
        ),
    ),
    (
        ("purchase", "purchases"),
        MappingRule(
            "NOTE_21_OR_26_PURCHASES_REVIEW",
            confidence="LOW",
            requires_review=True,
        ),
    ),
    (
        ("gst", "tds payable", "tax payable"),
        MappingRule(
            "NOTE_10_OTHER_CURRENT_LIABILITIES",
            confidence="MEDIUM",
            requires_review=True,
        ),
    ),
    (
        ("cash", "bank"),
        MappingRule("NOTE_17_CASH_AND_BANK", confidence="MEDIUM", requires_review=True),
    ),
    (
        ("debtor", "debtors", "receivable", "receivables"),
        MappingRule(
            "NOTE_16_TRADE_RECEIVABLES",
            confidence="MEDIUM",
            requires_review=True,
        ),
    ),
    (
        ("creditor", "creditors"),
        MappingRule("NOTE_9_TRADE_PAYABLES", confidence="MEDIUM", requires_review=True),
    ),
    (
        ("stock", "inventory", "inventories"),
        MappingRule("NOTE_15_INVENTORIES", confidence="MEDIUM", requires_review=True),
    ),
    (
        ("fixed asset", "fixed assets", "plant", "machinery", "equipment", "vehicle", "vehicles"),
        MappingRule("NOTE_11_PPE", confidence="MEDIUM", requires_review=True),
    ),
    # G2: Accrued / outstanding expense sub-ledger names
    (
        ("accrued", "outstanding", "expense payable", "expenses payable"),
        MappingRule("NOTE_10_OTHER_CURRENT_LIABILITIES", "EXPENSE_PAYABLE", "MEDIUM", True),
    ),
    # G3: Partner current account sub-ledger names (TB report shape has no PARENT tag)
    # Match "(current)" inside a name or suffix "current a/c"
    (
        ("(current)", "current a/c"),
        MappingRule("NOTE_3B_CURRENT", confidence="LOW", requires_review=True),
    ),
    # G3: Round Off — common single-cent rounding ledger in Indirect Expenses
    (
        ("round off", "rounding off", "rounding"),
        MappingRule("NOTE_26_OTHER_EXPENSES", "ROUND_OFF", "HIGH", False),
    ),
    # G3: Construction / civil work expenses parked under Current Assets as CWIP
    (
        ("construction", "civil work", "work in progress", "wip"),
        MappingRule("NOTE_11_CWIP", None, "MEDIUM", True),
    ),
)


_TALLY_DERIVED_CHANNELS = {"TALLY_XML", "TALLY_NCE_XML", "EXCEL_CSV"}


def balance_nature(closing_balance: float) -> BalanceNature:
    if closing_balance > 0:
        return "CREDIT"
    if closing_balance < 0:
        return "DEBIT"
    return "ZERO"


def classify_ledger(row: LedgerRow) -> ClassificationResult:
    zoho_account_type = _normalise_group(row.source_account_type)
    if row.source_channel == "ZOHO_API" and zoho_account_type:
        rule = ZOHO_ACCOUNT_TYPE_RULES.get(zoho_account_type)
        if rule is None:
            return _apply_reclassifications(
                ClassificationResult(
                    ledger_name=row.ledger_name,
                    icai_note="UNCLASSIFIED",
                    confidence="LOW",
                    classification_source="UNCLASSIFIED",
                    confirmed=False,
                    closing_balance=row.closing_balance,
                    balance_nature=balance_nature(row.closing_balance),
                    reason="Unknown Zoho account type; user review is required.",
                )
            )
        return _apply_reclassifications(
            ClassificationResult(
                ledger_name=row.ledger_name,
                icai_note=rule.note,
                icai_subclassification=rule.subclassification,
                confidence=rule.confidence,
                classification_source="ZOHO_ACCOUNT_TYPE",
                confirmed=not rule.requires_review,
                closing_balance=row.closing_balance,
                balance_nature=balance_nature(row.closing_balance),
                reason="Mapped from Zoho Books account_type; user review is required.",
            )
        )

    # Ledger-name overrides take precedence over group/keyword fallbacks.
    ledger_name_rule = LEDGER_NAME_RULES.get(_normalise_group(row.ledger_name))
    if ledger_name_rule is not None:
        return _apply_reclassifications(
            ClassificationResult(
                ledger_name=row.ledger_name,
                icai_note=ledger_name_rule.note,
                icai_subclassification=ledger_name_rule.subclassification,
                confidence=ledger_name_rule.confidence,
                classification_source="USER_MANUAL",
                confirmed=not ledger_name_rule.requires_review,
                closing_balance=row.closing_balance,
                balance_nature=balance_nature(row.closing_balance),
                reason="Mapped from explicit ledger-name rule.",
            )
        )

    lookup_keys = [
        _normalise_group(row.parent_group),
        _normalise_group(row.primary_group),
    ]
    tally_derived_channel = row.source_channel in _TALLY_DERIVED_CHANNELS
    rule = next((TALLY_GROUP_RULES[key] for key in lookup_keys if key in TALLY_GROUP_RULES), None)
    if rule is None and tally_derived_channel:
        rule = TALLY_GROUP_RULES.get(_normalise_group(row.ledger_name))
    if rule is None:
        rule = next(
            (
                TALLY_REPORT_GROUP_RULES[key]
                for key in lookup_keys
                if key in TALLY_REPORT_GROUP_RULES
            ),
            None,
        )
    if rule is None and tally_derived_channel:
        report_group = _normalise_group(row.ledger_name)
        rule = TALLY_REPORT_GROUP_RULES.get(report_group)

    if rule is None:
        keyword_rule = _keyword_rule(row.ledger_name)
        if keyword_rule is not None:
            result = ClassificationResult(
                ledger_name=row.ledger_name,
                icai_note=keyword_rule.note,
                icai_subclassification=keyword_rule.subclassification,
                confidence=keyword_rule.confidence,
                classification_source="KEYWORD",
                confirmed=False,
                closing_balance=row.closing_balance,
                balance_nature=balance_nature(row.closing_balance),
                reason="Mapped from ledger-name keyword fallback; user review is required.",
            )
            return _apply_reclassifications(result)

    if rule is None:
        return _apply_reclassifications(
            ClassificationResult(
                ledger_name=row.ledger_name,
                icai_note="UNCLASSIFIED",
                confidence="LOW",
                classification_source="UNCLASSIFIED",
                confirmed=False,
                closing_balance=row.closing_balance,
                balance_nature=balance_nature(row.closing_balance),
                reason="No direct Tally group mapping found; user review is required.",
            )
        )

    result = ClassificationResult(
        ledger_name=row.ledger_name,
        icai_note=rule.note,
        icai_subclassification=rule.subclassification,
        confidence=rule.confidence,
        classification_source="TALLY_GROUP",
        confirmed=not rule.requires_review,
        closing_balance=row.closing_balance,
        balance_nature=balance_nature(row.closing_balance),
        reason="Mapped from Tally parent or primary group.",
    )
    return _apply_reclassifications(result)


def classify_trial_balance(rows: list[LedgerRow]) -> ClassificationSummary:
    mappings = [classify_ledger(row) for row in rows]
    unclassified_balance = float(
        sum(
            (
                Decimal(str(mapping.closing_balance))
                for mapping in mappings
                if mapping.icai_note == "UNCLASSIFIED"
            ),
            Decimal("0.00"),
        )
    )
    return ClassificationSummary(mappings=mappings, unclassified_balance=unclassified_balance)


def _normalise_group(group: str | None) -> str:
    return " ".join((group or "").strip().lower().split())


def _keyword_rule(ledger_name: str) -> MappingRule | None:
    normalised_name = _normalise_group(ledger_name)
    name_words = frozenset(re.findall(r"[a-z0-9]+", normalised_name))

    def matches(keyword: str) -> bool:
        keyword_words = tuple(re.findall(r"[a-z0-9]+", keyword))
        if not keyword_words:
            return False
        if len(keyword_words) == 1:
            # Whole-word matching so "rent" does not match "current".
            return keyword_words[0] in name_words
        phrase = r"\b" + r"\s+".join(re.escape(word) for word in keyword_words) + r"\b"
        return re.search(phrase, normalised_name) is not None

    return next(
        (rule for keywords, rule in KEYWORD_RULES if any(matches(keyword) for keyword in keywords)),
        None,
    )


def _reclassify_debit_balance_payable(result: ClassificationResult) -> ClassificationResult:
    """Reclassify a debit-balance trade payable as an advance to a supplier."""
    if result.icai_note == "NOTE_9_TRADE_PAYABLES" and result.balance_nature == "DEBIT":
        return ClassificationResult(
            ledger_name=result.ledger_name,
            icai_note="NOTE_13_LOANS_AND_ADVANCES",
            icai_subclassification="ADVANCE_TO_SUPPLIER",
            confidence="MEDIUM",
            classification_source=result.classification_source,
            confirmed=False,
            closing_balance=result.closing_balance,
            balance_nature=result.balance_nature,
            reason="Debit-balance creditor reclassified as advance to supplier; review required.",
        )
    return result


def _reclassify_by_sign(result: ClassificationResult) -> ClassificationResult:
    """Reclassify balances whose sign contradicts their mapped note category."""
    if result.icai_note == "NOTE_17_CASH_AND_BANK" and result.balance_nature == "CREDIT":
        return ClassificationResult(
            ledger_name=result.ledger_name,
            icai_note="NOTE_10_OTHER_CURRENT_LIABILITIES",
            icai_subclassification="BANK_OVERDRAFT",
            confidence="MEDIUM",
            classification_source=result.classification_source,
            confirmed=False,
            closing_balance=result.closing_balance,
            balance_nature=result.balance_nature,
            reason="Debit-balance bank account reclassified as bank overdraft; review required.",
        )
    if result.icai_note == "NOTE_10_OTHER_CURRENT_LIABILITIES" and result.balance_nature == "DEBIT":
        return ClassificationResult(
            ledger_name=result.ledger_name,
            icai_note="NOTE_18_OTHER_CURRENT_ASSETS",
            icai_subclassification="OTHER_ASSET_REVIEW",
            confidence="MEDIUM",
            classification_source=result.classification_source,
            confirmed=False,
            closing_balance=result.closing_balance,
            balance_nature=result.balance_nature,
            reason=(
                "Debit-balance current liability reclassified as other current asset; "
                "review required."
            ),
        )
    if result.icai_note == "NOTE_18_OTHER_CURRENT_ASSETS" and result.balance_nature == "CREDIT":
        return ClassificationResult(
            ledger_name=result.ledger_name,
            icai_note="NOTE_10_OTHER_CURRENT_LIABILITIES",
            icai_subclassification="OTHER_LIABILITY_REVIEW",
            confidence="MEDIUM",
            classification_source=result.classification_source,
            confirmed=False,
            closing_balance=result.closing_balance,
            balance_nature=result.balance_nature,
            reason=(
                "Credit-balance other current asset reclassified as current liability; "
                "review required."
            ),
        )
    return result


def _apply_reclassifications(result: ClassificationResult) -> ClassificationResult:
    return _reclassify_by_sign(_reclassify_debit_balance_payable(result))
