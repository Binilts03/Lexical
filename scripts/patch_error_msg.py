import re
with open("backend/app/domain/note_schedules.py", "r") as f:
    c = f.read()

target = """    errors = _reconciliation_errors(
        code="NOTE_17_RECONCILIATION_FAILED",
        message=(
            "Note 17 cash and bank balances must reconcile to classified cash and bank balances."
        ),
        scheduled_total=scheduled_total,
        classified_total=abs(_sum_balances(rows)),
    )"""

replacement = """    errors = _reconciliation_errors(
        code="NOTE_17_RECONCILIATION_FAILED",
        message=f"Note 17 cash and bank balances must reconcile. S={scheduled_total}, C={abs(_sum_balances(rows))}",
        scheduled_total=scheduled_total,
        classified_total=abs(_sum_balances(rows)),
    )"""

c = c.replace(target, replacement)
with open("backend/app/domain/note_schedules.py", "w") as f:
    f.write(c)
