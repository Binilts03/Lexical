from dataclasses import dataclass
from typing import Literal

from app.domain.classification import LedgerRow

Severity = Literal["HARD_BLOCK", "WARNING", "INFO"]
PositiveConvention = Literal["DEBIT", "CREDIT"]


class ImportValidationError(ValueError):
    def __init__(
        self,
        message: str,
        *,
        code: str,
        severity: Severity = "HARD_BLOCK",
        difference: float | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.severity = severity
        self.difference = difference


@dataclass(frozen=True)
class ImportIssue:
    code: str
    severity: Severity
    message: str


@dataclass(frozen=True)
class TrialBalanceInputRow:
    ledger_name: str
    parent_group: str | None = None
    primary_group: str | None = None
    debit: float | None = None
    credit: float | None = None
    closing_balance: float | None = None
    opening_balance: float | None = None
    balance_type: Literal["Dr", "Cr", "DR", "CR"] | None = None


@dataclass(frozen=True)
class ValidatedTrialBalance:
    rows: list[LedgerRow]
    issues: list[ImportIssue]


def validate_trial_balance_import(
    rows: list[TrialBalanceInputRow],
    *,
    positive_values_represent: PositiveConvention | None = None,
    require_tally_check: bool = True,
) -> ValidatedTrialBalance:
    if not rows:
        raise ImportValidationError("Import file contains no ledger rows.", code="ZERO_ROW_IMPORT")

    issues: list[ImportIssue] = []
    normalised_rows: list[LedgerRow] = []
    total_debit = 0.0
    total_credit = 0.0
    used_debit_credit_columns = False

    for input_row in rows:
        ledger_name = input_row.ledger_name.strip()
        if not ledger_name:
            raise ImportValidationError(
                "Ledger name is mandatory for every imported row.",
                code="BLANK_LEDGER_NAME",
            )

        if input_row.debit is not None or input_row.credit is not None:
            used_debit_credit_columns = True
            debit = _amount(input_row.debit)
            credit = _amount(input_row.credit)
            if debit < 0 or credit < 0:
                raise ImportValidationError(
                    "Debit and credit column amounts must be positive or blank.",
                    code="NEGATIVE_DEBIT_CREDIT_AMOUNT",
                )
            if debit > 0 and credit > 0:
                raise ImportValidationError(
                    f"Ledger {ledger_name} has both debit and credit values.",
                    code="ROW_HAS_BOTH_DEBIT_AND_CREDIT",
                )
            total_debit += debit
            total_credit += credit
            closing_balance = credit - debit
        elif input_row.closing_balance is not None:
            if input_row.balance_type is not None:
                closing_balance = _from_balance_type(
                    input_row.closing_balance,
                    input_row.balance_type,
                )
            elif positive_values_represent is None:
                raise ImportValidationError(
                    "Signed balance imports must state whether positive values represent "
                    "debit or credit balances.",
                    code="SIGNED_BALANCE_CONVENTION_REQUIRED",
                )
            elif positive_values_represent == "DEBIT":
                closing_balance = -input_row.closing_balance
            else:
                closing_balance = input_row.closing_balance
        else:
            raise ImportValidationError(
                f"Ledger {ledger_name} has no debit, credit, or closing balance.",
                code="MISSING_BALANCE",
            )

        opening_balance = input_row.opening_balance
        normalised_rows.append(
            LedgerRow(
                ledger_name=ledger_name,
                parent_group=input_row.parent_group,
                primary_group=input_row.primary_group,
                closing_balance=closing_balance,
                opening_balance=opening_balance,
            )
        )

    if not normalised_rows:
        raise ImportValidationError("Import file contains no ledger rows.", code="ZERO_ROW_IMPORT")

    if used_debit_credit_columns and require_tally_check:
        difference = round(total_debit - total_credit, 2)
        if difference != 0:
            raise ImportValidationError(
                f"Trial balance does not tally by {abs(difference)}.",
                code="TRIAL_BALANCE_NOT_TALLY",
                difference=abs(difference),
            )

    merged_rows, duplicate_issues = _merge_duplicate_ledgers(normalised_rows)
    issues.extend(duplicate_issues)
    return ValidatedTrialBalance(rows=merged_rows, issues=issues)


def _from_balance_type(amount: float, balance_type: str) -> float:
    if balance_type.upper() == "DR":
        return -amount
    if balance_type.upper() == "CR":
        return amount
    raise ImportValidationError("Balance type must be Dr or Cr.", code="INVALID_BALANCE_TYPE")


def _merge_duplicate_ledgers(rows: list[LedgerRow]) -> tuple[list[LedgerRow], list[ImportIssue]]:
    merged: dict[str, LedgerRow] = {}
    order: list[str] = []
    issues: list[ImportIssue] = []

    for row in rows:
        key = " ".join(row.ledger_name.lower().split())
        existing = merged.get(key)
        if existing is None:
            merged[key] = row
            order.append(key)
            continue

        merged[key] = LedgerRow(
            ledger_name=existing.ledger_name,
            parent_group=existing.parent_group,
            primary_group=existing.primary_group,
            closing_balance=existing.closing_balance + row.closing_balance,
            opening_balance=_merge_optional_amount(existing.opening_balance, row.opening_balance),
        )
        if not any(issue.code == "DUPLICATE_LEDGER_MERGED" for issue in issues):
            issues.append(
                ImportIssue(
                    code="DUPLICATE_LEDGER_MERGED",
                    severity="WARNING",
                    message="Duplicate ledger names were merged and flagged for review.",
                )
            )

    return [merged[key] for key in order], issues


def _merge_optional_amount(left: float | None, right: float | None) -> float | None:
    if left is None and right is None:
        return None
    return _amount(left) + _amount(right)


def _amount(value: float | None) -> float:
    return 0.0 if value is None else value
