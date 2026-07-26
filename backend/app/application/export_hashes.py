"""Shared export hashing helpers.

Kept in a neutral module because both ``engagement_state`` (staleness flags in
``export.version_summary``) and ``export_generation`` (hashes stored on each
``GeneratedExport``) need them, and ``export_generation`` already imports
``engagement_state`` — importing the helpers from either side would create a
circular dependency.
"""

from __future__ import annotations

import hashlib
import json


def canonical_state_sha256(canonical_state: dict) -> str:
    auditable_state = {
        key: value
        for key, value in canonical_state.items()
        if key not in {"export", "firm_templates"}
    }
    # ``meta.status`` flips to EXPORTED only *after* the FINAL export hash is
    # recorded; including it would make every FINAL export look stale on the
    # very next state read.
    meta = dict(auditable_state.get("meta") or {})
    meta.pop("status", None)
    auditable_state["meta"] = meta
    return stable_payload_sha256(auditable_state)


def source_package_sha256(canonical_state: dict) -> str:
    return stable_payload_sha256(canonical_state.get("source_data", {}))


def stable_payload_sha256(payload: object) -> str:
    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        default=str,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()
