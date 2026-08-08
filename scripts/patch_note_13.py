import re
from pathlib import Path

file_path = Path("backend/app/domain/note_schedules.py")
content = file_path.read_text()

# Fix Note 13 (Asset)
content = re.sub(
    r'(bucket = _loan_advance_bucket\(row\)\n\s+category = _loan_advance_category\(row\)\n\s+)amount = row.closing_balance\n(\s+buckets\[bucket\]\[category\] \+= amount\n\s+details\.append\(_classified_detail\(row, category=category, bucket=bucket)\)\)',
    r'\1amount = row.closing_balance * Decimal("-1.00")\n\2, multiplier=Decimal("-1.00"))\)',
    content
)

content = re.sub(
    r'(\s+scheduled_total=scheduled_total,\n\s+classified_total=)abs\(_sum_balances\(rows\)\)(,\n\s+\)\n\s+\))',
    r'\1_sum_balances(rows) * Decimal("-1.00")\2',
    content,
    count=1 # Note 13 reconciliation
)

file_path.write_text(content)
print("Patched Note 13!")
