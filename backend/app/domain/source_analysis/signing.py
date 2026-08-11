from __future__ import annotations

import hashlib
import hmac
import json
from datetime import UTC, datetime

from .models import AnalysisError, SourceAnalysis

_SIGNING_CONTEXT = b"lexical-source-analysis-v1\0"


def sign_analysis(
    analysis: SourceAnalysis,
    *,
    secret: str,
    tenant_id: str,
    engagement_id: str,
    user_id: str,
    expires_at: datetime,
) -> str:
    return hmac.new(
        secret.encode("utf-8"),
        _signature_message(
            analysis,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            user_id=user_id,
            expires_at=expires_at,
        ),
        hashlib.sha256,
    ).hexdigest()


def verify_analysis_signature(
    analysis: SourceAnalysis,
    signature: str,
    *,
    secret: str,
    tenant_id: str,
    engagement_id: str,
    user_id: str,
    expires_at: datetime,
    now: datetime | None = None,
) -> SourceAnalysis:
    current_time = now or datetime.now(UTC)
    normalized_expiry = _as_utc(expires_at)
    if current_time >= normalized_expiry:
        raise AnalysisError("ANALYSIS_EXPIRED", "The source analysis has expired; re-upload it.")
    expected = sign_analysis(
        analysis,
        secret=secret,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        user_id=user_id,
        expires_at=normalized_expiry,
    )
    if not hmac.compare_digest(signature, expected):
        raise AnalysisError(
            "INVALID_ANALYSIS_SIGNATURE",
            "The source analysis does not match its signed engagement context.",
        )
    return analysis


def _signature_message(
    analysis: SourceAnalysis,
    *,
    tenant_id: str,
    engagement_id: str,
    user_id: str,
    expires_at: datetime,
) -> bytes:
    envelope = {
        "analysis": analysis.to_dict(),
        "engagement_id": engagement_id,
        "expires_at": _as_utc(expires_at).isoformat(),
        "tenant_id": tenant_id,
        "user_id": user_id,
    }
    return _SIGNING_CONTEXT + json.dumps(
        envelope,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
