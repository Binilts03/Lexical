import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from jsonschema import Draft7Validator

SCHEMA_PATH = Path(__file__).resolve().parents[1] / "schemas" / "engagement_state.schema.json"


@lru_cache
def canonical_schema() -> dict[str, Any]:
    with SCHEMA_PATH.open("r", encoding="utf-8") as schema_file:
        schema: dict[str, Any] = json.load(schema_file)

    Draft7Validator.check_schema(schema)
    return schema


def canonical_schema_id() -> str:
    schema_id = canonical_schema().get("$id")
    if not isinstance(schema_id, str):
        raise ValueError("Canonical engagement schema is missing a string $id")
    return schema_id


def validate_engagement_state(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        from jsonschema.exceptions import ValidationError
        from jsonschema.validators import Draft7Validator

        Draft7Validator(canonical_schema()).validate(payload)
    except ValidationError as e:
        path = " -> ".join(str(p) for p in e.path)
        raise ValueError(f"Schema validation error: {path}: {e.message}") from e
    return payload
