from __future__ import annotations

from collections import Counter
from decimal import Decimal

from .models import AnalysisIssue, CandidateFact, CandidateLedger, IssueSeverity


def validate_trial_balance(ledgers: tuple[CandidateLedger, ...]) -> tuple[AnalysisIssue, ...]:
    difference = sum((row.closing_balance for row in ledgers), Decimal("0"))
    if difference == 0:
        return ()
    return (
        AnalysisIssue(
            code="TRIAL_BALANCE_NOT_TALLIED",
            severity=IssueSeverity.HARD_BLOCK,
            message=f"The imported trial balance differs by {difference}.",
            difference=difference,
        ),
    )


def validate_comparative_facts(facts: tuple[CandidateFact, ...]) -> tuple[AnalysisIssue, ...]:
    issues: list[AnalysisIssue] = []
    counts = Counter(fact.key for fact in facts)
    duplicate_keys = sorted(key for key, count in counts.items() if count > 1)
    if duplicate_keys:
        issues.append(
            AnalysisIssue(
                code="DUPLICATE_COMPARATIVE_MAPPING",
                severity=IssueSeverity.HARD_BLOCK,
                message="More than one source line maps to: " + ", ".join(duplicate_keys),
            )
        )
    values = {fact.key: fact.amount for fact in facts}
    _check_equation(
        issues,
        values,
        code="BALANCE_SHEET_NOT_TALLIED",
        left="BS_TOTAL_ASSETS",
        right="BS_TOTAL_OWNERS_FUNDS_AND_LIABILITIES",
        message="Total assets do not equal owners' funds and liabilities.",
    )
    if {
        "PNL_TOTAL_INCOME",
        "PNL_TOTAL_EXPENSES",
        "PNL_PROFIT_BEFORE_TAX",
    } <= values.keys():
        difference = (
            values["PNL_TOTAL_INCOME"]
            - values["PNL_TOTAL_EXPENSES"]
            - values["PNL_PROFIT_BEFORE_TAX"]
        )
        if difference:
            issues.append(
                AnalysisIssue(
                    code="PROFIT_BEFORE_TAX_MISMATCH",
                    severity=IssueSeverity.HARD_BLOCK,
                    message="Total income less total expenses does not equal profit before tax.",
                    difference=difference,
                )
            )
    if {
        "PNL_PROFIT_BEFORE_TAX",
        "PNL_TAX_EXPENSE",
        "PNL_PROFIT_FOR_YEAR",
    } <= values.keys():
        difference = (
            values["PNL_PROFIT_BEFORE_TAX"]
            - values["PNL_TAX_EXPENSE"]
            - values["PNL_PROFIT_FOR_YEAR"]
        )
        if difference:
            issues.append(
                AnalysisIssue(
                    code="PROFIT_AFTER_TAX_MISMATCH",
                    severity=IssueSeverity.HARD_BLOCK,
                    message=(
                        "Profit before tax less tax expense does not equal profit for the year."
                    ),
                    difference=difference,
                )
            )
    _check_equation(
        issues,
        values,
        code="CASH_FLOW_BALANCE_SHEET_MISMATCH",
        left="CF_CLOSING_CASH",
        right="BS_CASH_AND_CASH_EQUIVALENTS",
        message="Closing cash in the cash-flow statement does not agree to the balance sheet.",
    )
    _check_equation(
        issues,
        values,
        code="NOTE_17_FACE_MISMATCH",
        left="NOTE_17_TOTAL",
        right="BS_CASH_AND_CASH_EQUIVALENTS",
        message="Note 17 does not agree to cash and cash equivalents on the balance sheet.",
    )
    income_note_keys = {"NOTE_19_TOTAL", "NOTE_20_TOTAL"}
    if income_note_keys <= values.keys() and "PNL_TOTAL_INCOME" in values:
        difference = (
            sum((values[key] for key in income_note_keys), Decimal("0"))
            - values["PNL_TOTAL_INCOME"]
        )
        if difference:
            issues.append(
                AnalysisIssue(
                    code="INCOME_NOTES_FACE_MISMATCH",
                    severity=IssueSeverity.HARD_BLOCK,
                    message="Income notes 19 and 20 do not agree to total income.",
                    difference=difference,
                )
            )
    expense_note_keys = {f"NOTE_{number}_TOTAL" for number in range(21, 27)}
    if expense_note_keys <= values.keys() and "PNL_TOTAL_EXPENSES" in values:
        difference = (
            sum((values[key] for key in expense_note_keys), Decimal("0"))
            - values["PNL_TOTAL_EXPENSES"]
        )
        if difference:
            issues.append(
                AnalysisIssue(
                    code="EXPENSE_NOTES_FACE_MISMATCH",
                    severity=IssueSeverity.HARD_BLOCK,
                    message="Expense notes 21 to 26 do not agree to total expenses.",
                    difference=difference,
                )
            )
    return tuple(issues)


def _check_equation(
    issues: list[AnalysisIssue],
    values: dict[str, Decimal],
    *,
    code: str,
    left: str,
    right: str,
    message: str,
) -> None:
    if left not in values or right not in values:
        return
    difference = values[left] - values[right]
    if difference:
        issues.append(
            AnalysisIssue(
                code=code,
                severity=IssueSeverity.HARD_BLOCK,
                message=message,
                difference=difference,
            )
        )
