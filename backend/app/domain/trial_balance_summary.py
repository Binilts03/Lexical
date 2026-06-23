from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal


def trial_balance_summary(
    signed_balances: Iterable[object],
    *,
    source_channel: str | None = None,
    primary_file_name: str | None = None,
    primary_file_sha256: str | None = None,
) -> dict:
    balances = [_decimal(balance) for balance in signed_balances]
    debit_total = sum((abs(balance) for balance in balances if balance < 0), Decimal("0.00"))
    credit_total = sum((balance for balance in balances if balance > 0), Decimal("0.00"))
    difference = (debit_total - credit_total).quantize(Decimal("0.01"))
    return {
        "debit_total_cy": float(debit_total.quantize(Decimal("0.01"))),
        "credit_total_cy": float(credit_total.quantize(Decimal("0.01"))),
        "difference_cy": float(difference),
        "is_tallied": abs(difference) <= Decimal("0.01"),
        "ledger_count": len(balances),
        "source_channel": source_channel,
        "primary_file_name": primary_file_name,
        "primary_file_sha256": primary_file_sha256,
    }


def _decimal(value: object) -> Decimal:
    return Decimal(str(value or 0))
