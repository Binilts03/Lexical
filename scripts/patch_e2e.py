import re
with open("backend/tests/test_e2e_source_to_icai_workbook.py", "r") as f:
    c = f.read()

lines = c.split("\n")
for i, line in enumerate(lines):
    if "assert blocker_codes == set()" in line:
        indent = line[:len(line) - len(line.lstrip())]
        lines.insert(i, indent + 'print("\\n===NOTE10===\\n", canonical_state["notes"]["note_10"], "\\n==========\\n")')
        break

with open("backend/tests/test_e2e_source_to_icai_workbook.py", "w") as f:
    f.write("\n".join(lines))
