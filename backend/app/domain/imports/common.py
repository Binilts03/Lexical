from __future__ import annotations

import math
import re
from collections.abc import Iterable
from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import NoReturn

from app.domain.imports.models import (
    AgeingBucket,
    BillOutstanding,
    ImportHardBlock,
    ImportIssue,
    NormalizedLedger,
    Severity,
    SourceChannel,
)

PREPROCESSING_NOTICE = (
    "All year-end adjustments must be posted, all year-end journals must be complete, "
    "and all ledger balances must be verified and reconciled in your ERP before importing. "
    "This engine prepares financial statements from imported data and does not correct "
    "accounting entries."
)


def hard_block(code: str, message: str, *, difference: float | None = None) -> NoReturn:
    raise ImportHardBlock(
        ImportIssue(
            code=code,
            severity=Severity.HARD_BLOCK,
            message=message,
            difference=difference,
        )
    )


def require_preprocessing_acknowledgement(acknowledged: bool) -> None:
    if not acknowledged:
        hard_block(
            "PREPROCESSING_NOTICE_NOT_ACKNOWLEDGED",
            "The import preprocessing notice must be acknowledged before importing data.",
        )


def require_non_empty_ledgers(ledgers: list[NormalizedLedger]) -> None:
    if not ledgers:
        hard_block("ZERO_ROW_IMPORT", "Import file contains no ledger rows.")


def parse_amount(value: object | None) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, int | float | Decimal):
        numeric_decimal = _decimal_from_value(value)
        if numeric_decimal is None:
            return None
        return float(numeric_decimal)

    text = str(value).strip()
    if not text:
        return None

    lowered = text.lower()
    has_dr = bool(re.search(r"\bdr\b", lowered))
    has_cr = bool(re.search(r"\bcr\b", lowered))
    negative_parentheses = text.startswith("(") and text.endswith(")")
    cleaned = re.sub(r"[^0-9.\-]", "", text)
    if cleaned in {"", "-", ".", "-."}:
        return None

    amount_decimal = _decimal_from_value(cleaned)
    if amount_decimal is None:
        return None
    amount = float(amount_decimal)
    if negative_parentheses:
        amount = -abs(amount)
    if has_dr:
        return -abs(amount)
    if has_cr:
        return abs(amount)
    return amount


def amount_or_zero(value: object | None) -> float:
    return parse_amount(value) or 0.0


def parse_source_date(value: object | None) -> date | None:
    if value is None:
        return None
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()

    text = str(value).strip()
    if not text:
        return None

    for fmt in (
        "%Y-%m-%d",
        "%d-%m-%Y",
        "%d/%m/%Y",
        "%d-%b-%Y",
        "%d-%B-%Y",
        "%Y%m%d",
    ):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def calculate_ageing(source_date: date | None, period_end: date) -> tuple[int, AgeingBucket]:
    if source_date is None:
        return 0, AgeingBucket.LESS_THAN_OR_EQUAL_6_MONTHS
    days = max((period_end - source_date).days + 1, 0)
    bucket = (
        AgeingBucket.LESS_THAN_OR_EQUAL_6_MONTHS
        if days <= 183
        else AgeingBucket.MORE_THAN_6_MONTHS
    )
    return days, bucket


def make_bill_outstanding(
    *,
    party_name: str,
    bill_number: str | None,
    bill_date: date | None,
    due_date: date | None,
    outstanding_amount: float,
    source_channel: SourceChannel,
    period_end: date,
    is_msme: bool = False,
) -> BillOutstanding:
    ageing_days, bucket = calculate_ageing(due_date or bill_date, period_end)
    return BillOutstanding(
        party_name=party_name,
        bill_number=bill_number,
        bill_date=bill_date,
        due_date=due_date,
        outstanding_amount=outstanding_amount,
        source_channel=source_channel,
        ageing_days=ageing_days,
        ageing_bucket=bucket,
        is_msme=is_msme,
    )


def merge_duplicate_ledgers(
    ledgers: Iterable[NormalizedLedger],
) -> tuple[list[NormalizedLedger], list[ImportIssue]]:
    merged: dict[str, NormalizedLedger] = {}
    order: list[str] = []
    issues: list[ImportIssue] = []

    for ledger in ledgers:
        key = " ".join(ledger.ledger_name.lower().split())
        existing = merged.get(key)
        if existing is None:
            merged[key] = ledger
            order.append(key)
            continue

        merged[key] = replace(
            existing,
            closing_balance=existing.closing_balance + ledger.closing_balance,
            opening_balance=_merge_optional_amount(
                existing.opening_balance,
                ledger.opening_balance,
            ),
            source_parent_group=existing.source_parent_group or ledger.source_parent_group,
            source_account_type=existing.source_account_type or ledger.source_account_type,
        )
        if not any(issue.code == "DUPLICATE_LEDGER_MERGED" for issue in issues):
            issues.append(
                ImportIssue(
                    code="DUPLICATE_LEDGER_MERGED",
                    severity=Severity.WARNING,
                    message="Duplicate ledger names were merged and flagged for review.",
                )
            )

    result = [merged[key] for key in order]
    require_non_empty_ledgers(result)
    return result, issues


def validate_trial_balance_total(ledgers: list[NormalizedLedger]) -> None:
    difference = sum(
        (Decimal(str(ledger.closing_balance)) for ledger in ledgers),
        Decimal("0.00"),
    ).quantize(Decimal("0.01"))
    if difference != Decimal("0.00"):
        hard_block(
            "TRIAL_BALANCE_NOT_TALLY",
            f"Trial balance does not tally by {abs(difference)}.",
            difference=float(abs(difference)),
        )


def _merge_optional_amount(left: float | None, right: float | None) -> float | None:
    if left is None and right is None:
        return None
    return (left or 0.0) + (right or 0.0)


def _decimal_from_value(value: object) -> Decimal | None:
    if isinstance(value, bool):
        return Decimal(int(value))
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return None
        value = str(value)
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    if not parsed.is_finite():
        return None
    return parsed
