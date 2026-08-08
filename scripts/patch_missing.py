import re
from pathlib import Path

file_path = Path("backend/app/domain/note_schedules.py")
content = file_path.read_text()

# We need to add the multiplier to Note 23, Note 24, Note 25, Note 26 since we missed them earlier
notes = [23, 24, 25, 26]

for note in notes:
    pattern = rf'(classifier=_note_{note}_category,\s+manual_rows=[^,]+,\s+manual_category="[^"]+",)'
    replacement = r'\1\n        multiplier=Decimal("-1.00"),'
    content = re.sub(pattern, replacement, content)

file_path.write_text(content)
print("Patched missing notes!")
