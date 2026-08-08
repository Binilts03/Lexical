import re
from pathlib import Path

file_path = Path("backend/app/domain/note_schedules.py")
content = file_path.read_text()

# 1. Update `_ledger_category_payload` signature
content = content.replace(
"""def _ledger_category_payload(
    rows: list[NoteScheduleInput],
    *,
    categories: tuple[str, ...],
    classifier,
    manual_rows: Any,
    manual_category: str,
) -> tuple[dict[str, float], list[dict]]:""",
"""def _ledger_category_payload(
    rows: list[NoteScheduleInput],
    *,
    categories: tuple[str, ...],
    classifier,
    manual_rows: Any,
    manual_category: str,
    multiplier: Decimal = Decimal("1.00"),
) -> tuple[dict[str, float], list[dict]]:"""
)

# Update `_ledger_category_payload` body
content = content.replace(
"""        if category not in totals:
            category = manual_category
        totals[category] += abs(row.closing_balance)
        details.append(_classified_detail(row, category=category))""",
"""        if category not in totals:
            category = manual_category
        amount = row.closing_balance * multiplier
        totals[category] += amount
        details.append(_classified_detail(row, category=category, multiplier=multiplier))"""
)

# 2. Update `_classified_detail` signature
content = content.replace(
"""def _classified_detail(
    row: NoteScheduleInput,
    *,
    category: str,
    bucket: str | None = None,
) -> dict:""",
"""def _classified_detail(
    row: NoteScheduleInput,
    *,
    category: str,
    bucket: str | None = None,
    multiplier: Decimal = Decimal("1.00"),
) -> dict:"""
)

# Update `_classified_detail` body
content = content.replace(
"""        "bucket": bucket,
        "amount_cy": float(abs(row.closing_balance)),
    }""",
"""        "bucket": bucket,
        "amount_cy": float(row.closing_balance * multiplier),
    }"""
)

# 3. Add multiplier to specific notes using Regex to be precise
# Note 14
content = re.sub(
    r'(classifier=_note_14_category,\s+manual_rows=manual_rows,\s+manual_category="others",)',
    r'\1\n        multiplier=Decimal("-1.00"),',
    content
)

# Note 18
content = re.sub(
    r'(classifier=_note_18_category,\s+manual_rows=manual_rows,\s+manual_category="others",)',
    r'\1\n        multiplier=Decimal("-1.00"),',
    content
)

# Note 21
content = re.sub(
    r'(classifier=_note_21_category,\s+manual_rows=manual_purchase_rows,\s+manual_category="stock_in_trade",)',
    r'\1\n        multiplier=Decimal("-1.00"),',
    content
)
content = re.sub(
    r'(classifier=_note_21_category,\s+manual_rows=manual_schedule.get\("other_materials", \[\]\),\s+manual_category="others",)',
    r'\1\n        multiplier=Decimal("-1.00"),',
    content
)

# Note 23
content = re.sub(
    r'(classifier=_note_23_category,\s+manual_rows=manual_rows,\s+manual_category="others",)',
    r'\1\n        multiplier=Decimal("-1.00"),',
    content
)

# Note 24
content = re.sub(
    r'(classifier=_note_24_category,\s+manual_rows=manual_rows,\s+manual_category="others",)',
    r'\1\n        multiplier=Decimal("-1.00"),',
    content
)

# Note 25
content = re.sub(
    r'(classifier=_note_25_category,\s+manual_rows=manual_rows,\s+manual_category="others",)',
    r'\1\n        multiplier=Decimal("-1.00"),',
    content
)

# Note 26
content = re.sub(
    r'(classifier=_note_26_category,\s+manual_rows=manual_rows,\s+manual_category="others",)',
    r'\1\n        multiplier=Decimal("-1.00"),',
    content
)

# Note 8 (provisions) has a custom logic block for details
content = content.replace(
"""        amount = abs(row.closing_balance)
        buckets[bucket][category] += amount
        details.append(_classified_detail(row, category=category, bucket=bucket))""",
"""        amount = row.closing_balance
        buckets[bucket][category] += amount
        details.append(_classified_detail(row, category=category, bucket=bucket))"""
)


# 4. Note 10 Reconciliation Fix
content = content.replace(
"""    # Note 10 may contain debit-balance overdrafts and credit liabilities; compare
    # against the sum of absolute classified balances.
    classified_total = sum((abs(row.closing_balance) for row in rows), Decimal("0.00"))""",
"""    # Note 10 may contain debit-balance overdrafts and credit liabilities; compare
    # against the sum of classified balances.
    classified_total = _sum_balances(rows)"""
)

# 5. Note 17 Payload Fix
content = content.replace(
"""    for row in rows:
        section, category = _cash_bank_category(row)
        amount = abs(row.closing_balance)
        if section == "cash_and_cash_equivalents":
            cash_equivalents[category] += amount
        else:
            other_bank_balances[category] += amount
        details.append(_classified_detail(row, category=category, bucket=section))""",
"""    for row in rows:
        section, category = _cash_bank_category(row)
        amount = row.closing_balance * Decimal("-1.00")
        if section == "cash_and_cash_equivalents":
            cash_equivalents[category] += amount
        else:
            other_bank_balances[category] += amount
        details.append(_classified_detail(row, category=category, bucket=section, multiplier=Decimal("-1.00")))"""
)

# Note 17 Reconciliation Fix
content = content.replace(
"""    cash_equivalent_total = sum(cash_equivalents.values(), Decimal("0.00"))
    other_bank_total = sum(other_bank_balances.values(), Decimal("0.00"))
    scheduled_total = cash_equivalent_total + other_bank_total
    classified_total = sum((abs(row.closing_balance) for row in rows), Decimal("0.00"))""",
"""    cash_equivalent_total = sum(cash_equivalents.values(), Decimal("0.00"))
    other_bank_total = sum(other_bank_balances.values(), Decimal("0.00"))
    scheduled_total = cash_equivalent_total + other_bank_total
    classified_total = _sum_balances(rows) * Decimal("-1.00")"""
)

file_path.write_text(content)
print("Updated note_schedules.py successfully!")
