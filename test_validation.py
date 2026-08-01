import json
from pathlib import Path
from jsonschema import Draft7Validator

SCHEMA_PATH = Path("backend/app/schemas/engagement_state.schema.json")
with SCHEMA_PATH.open("r", encoding="utf-8") as f:
    schema = json.load(f)

validator = Draft7Validator(schema)
payload = {
    "notes_json": {
        "schedules": {
            "note_5": {
                "manual_fields": {
                    "security_terms": "Test data",
                    "repayment_terms": "Test data"
                }
            }
        }
    }
}
errors = list(validator.iter_errors(payload))
for e in errors:
    print(f"Error: {e.message} at {list(e.absolute_path)}")
