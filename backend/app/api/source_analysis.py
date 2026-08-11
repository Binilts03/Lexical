from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from functools import partial
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.api.auth import get_current_user, resolve_tenant_id
from app.api.upload_utils import read_limited_request_stream
from app.api.workflow_auth import (
    require_mutable_engagement,
    require_preparer_action,
    require_reviewer_action,
)
from app.application.engagement_state import build_engagement_state
from app.application.source_analysis import (
    commit_comparative_source,
    commit_current_trial_balance,
    decode_analysis_token,
    encode_analysis_token,
    review_comparative_version,
    submit_comparative_version,
)
from app.core.config import get_settings
from app.domain.source_analysis import (
    COMPARATIVE_FACTS,
    AnalysisError,
    EngagementContext,
    ReportingPeriod,
    SourceAnalysis,
    SourceFormat,
    SourcePurpose,
    analyze_source,
)
from app.persistence.models import (
    ClientEntity,
    ComparativeSourceVersion,
    Engagement,
    EngagementStateRecord,
    User,
)
from app.persistence.session import get_session

router = APIRouter(prefix="/engine/engagements/{engagement_id}", tags=["source-analysis"])


class LedgerDecision(BaseModel):
    row_id: str
    accepted: bool
    reason: str | None = None


class FactDecision(BaseModel):
    fact_id: str
    accepted_amount: Decimal | None = None
    excluded: bool = False
    target_code: str | None = None
    reason: str | None = None


class SourceAnalysisCommitRequest(BaseModel):
    analysis_token: str = Field(min_length=32, max_length=2_000_000)
    declaration: str = Field(min_length=1, max_length=2_000)
    ledger_decisions: list[LedgerDecision] = Field(default_factory=list)
    fact_decisions: list[FactDecision] = Field(default_factory=list)
    period_expansion_confirmed: bool = False


class VersionActionRequest(BaseModel):
    comment: str = Field(default="", max_length=2_000)


@router.post("/source-analysis")
async def analyze_engagement_source(
    engagement_id: UUID,
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
    purpose: Annotated[str, Query()],
    source_format: Annotated[str, Query()],
    preprocessing_acknowledged: Annotated[bool, Query()] = False,
    positive_values_represent: Annotated[Literal["DEBIT", "CREDIT"] | None, Query()] = None,
) -> dict[str, object]:
    tenant_id = resolve_tenant_id(current_user)
    engagement = require_preparer_action(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    require_mutable_engagement(session, tenant_id=tenant_id, engagement_id=engagement_id)
    if not preprocessing_acknowledged:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Confirm that source preprocessing limitations are understood.",
        )
    parsed_purpose = _source_purpose(purpose)
    parsed_format = _source_format(source_format)
    if parsed_format == SourceFormat.PDF:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "code": "PDF_ANALYSIS_UNAVAILABLE",
                "message": (
                    "PDF analysis is temporarily unavailable until isolated, sandboxed "
                    "document processing is enabled. Upload an Excel workbook instead."
                ),
            },
        )
    context = _source_context(session, tenant_id, engagement)
    content = await read_limited_request_stream(request)
    try:
        # ponytail: this protects the event loop and bounds response time, but the parser still
        # shares worker-process memory. Move it to a resource-limited subprocess if hostile-file
        # profiling reaches the configured 25 MB input ceiling or causes worker recycling.
        analysis = await asyncio.wait_for(
            run_in_threadpool(
                partial(
                    analyze_source,
                    content,
                    purpose=parsed_purpose,
                    source_format=parsed_format,
                    context=context,
                    positive_values_represent=positive_values_represent,
                    max_pdf_pages=get_settings().max_pdf_pages,
                )
            ),
            timeout=get_settings().source_analysis_timeout_seconds,
        )
    except TimeoutError as exc:
        raise HTTPException(
            status_code=status.HTTP_408_REQUEST_TIMEOUT,
            detail="Source analysis exceeded the safety time limit; re-upload a smaller source.",
        ) from exc
    except AnalysisError as exc:
        raise _analysis_http_error(exc) from exc
    expires_at = datetime.now(UTC) + timedelta(
        minutes=get_settings().source_analysis_expire_minutes
    )
    token = encode_analysis_token(
        analysis,
        secret=get_settings().secret_key,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        user_id=current_user.user_id,
        expires_at=expires_at,
    )
    if len(token) > 1_900_000:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="The normalized analysis is too large to review safely; split the source.",
        )
    return {
        "analysis_token": token,
        "analysis": _analysis_response(
            analysis,
            entity_name=context.entity_name,
            currency="INR",
            expires_at=expires_at,
            current_period=(engagement.period_start, engagement.period_end),
        ),
    }


@router.post("/source-analysis/commit")
def commit_engagement_source(
    engagement_id: UUID,
    payload: SourceAnalysisCommitRequest,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> dict[str, object]:
    tenant_id = resolve_tenant_id(current_user)
    engagement = require_preparer_action(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    require_mutable_engagement(session, tenant_id=tenant_id, engagement_id=engagement_id)
    try:
        analysis = decode_analysis_token(
            payload.analysis_token,
            secret=get_settings().secret_key,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            user_id=current_user.user_id,
        )
        if (
            analysis.context_fingerprint
            != _source_context(session, tenant_id, engagement).fingerprint()
        ):
            raise AnalysisError(
                "STALE_ANALYSIS_CONTEXT",
                "The engagement entity, period, or presentation context changed; "
                "re-upload the source.",
            )
        if analysis.purpose == SourcePurpose.CURRENT_TRIAL_BALANCE:
            commit_current_trial_balance(
                session,
                analysis=analysis,
                tenant_id=tenant_id,
                engagement=engagement,
                actor_id=current_user.user_id,
                declaration=payload.declaration,
                ledger_decisions=[row.model_dump() for row in payload.ledger_decisions],
            )
        else:
            commit_comparative_source(
                session,
                analysis=analysis,
                tenant_id=tenant_id,
                engagement=engagement,
                actor_id=current_user.user_id,
                declaration=payload.declaration,
                fact_decisions=[row.model_dump() for row in payload.fact_decisions],
                period_expansion_confirmed=payload.period_expansion_confirmed,
                currency="INR",
                presentation_unit=analysis.detected_unit or "FULL_RUPEES_ASSUMED",
            )
    except AnalysisError as exc:
        raise _analysis_http_error(exc) from exc
    return build_engagement_state(session, tenant_id=tenant_id, engagement_id=engagement_id)


@router.post("/comparative-source-versions/{version_id}/submit")
def submit_version(
    engagement_id: UUID,
    version_id: UUID,
    payload: VersionActionRequest,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> dict[str, object]:
    tenant_id = resolve_tenant_id(current_user)
    require_preparer_action(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    version = _scoped_version(session, tenant_id, engagement_id, version_id)
    try:
        return _version_response(
            submit_comparative_version(
                session,
                version=version,
                actor_id=current_user.user_id,
                comment=payload.comment,
            )
        )
    except AnalysisError as exc:
        raise _analysis_http_error(exc) from exc


@router.post("/comparative-source-versions/{version_id}/approve")
def approve_version(
    engagement_id: UUID,
    version_id: UUID,
    payload: VersionActionRequest,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> dict[str, object]:
    tenant_id = resolve_tenant_id(current_user)
    require_reviewer_action(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    version = _scoped_version(session, tenant_id, engagement_id, version_id)
    try:
        return _version_response(
            review_comparative_version(
                session,
                version=version,
                actor_id=current_user.user_id,
                approve=True,
                comment=payload.comment,
            )
        )
    except AnalysisError as exc:
        raise _analysis_http_error(exc) from exc


@router.post("/comparative-source-versions/{version_id}/return")
def return_version(
    engagement_id: UUID,
    version_id: UUID,
    payload: VersionActionRequest,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> dict[str, object]:
    if not payload.comment.strip():
        raise HTTPException(status_code=422, detail="A return-for-changes reason is required.")
    tenant_id = resolve_tenant_id(current_user)
    require_reviewer_action(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    version = _scoped_version(session, tenant_id, engagement_id, version_id)
    try:
        return _version_response(
            review_comparative_version(
                session,
                version=version,
                actor_id=current_user.user_id,
                approve=False,
                comment=payload.comment,
            )
        )
    except AnalysisError as exc:
        raise _analysis_http_error(exc) from exc


def _analysis_response(
    analysis: SourceAnalysis,
    *,
    entity_name: str,
    currency: str,
    expires_at: datetime,
    current_period: tuple[date, date],
) -> dict[str, object]:
    debit_total = sum(
        (-row.closing_balance for row in analysis.ledgers if row.closing_balance < 0), Decimal("0")
    )
    credit_total = sum(
        (row.closing_balance for row in analysis.ledgers if row.closing_balance > 0), Decimal("0")
    )
    difference = debit_total - credit_total
    fact_definitions = {definition.key: definition for definition in COMPARATIVE_FACTS}
    entity_issue_codes = {
        issue.code for issue in analysis.issues if issue.code.startswith("ENTITY_")
    }
    entity_match_status = "MATCHED" if not entity_issue_codes else "MISMATCH"
    return {
        "purpose": analysis.purpose.value,
        "source_format": analysis.source_format.value,
        "expected_period": _period_response(analysis.expected_period)
        or _date_period_response(*current_period),
        "selected_period": _period_response(analysis.selected_period),
        "ignored_period_labels": list(analysis.ignored_period_labels),
        "period_expansion_confirmation_required": (analysis.period_expansion_confirmation_required),
        "entity": {"name": entity_name, "match_status": entity_match_status},
        "currency": currency,
        "unit": analysis.detected_unit,
        "issues": [issue.to_dict() for issue in analysis.issues],
        "tb_summary": (
            {
                "debit_total": _decimal_text(debit_total),
                "credit_total": _decimal_text(credit_total),
                "difference": _decimal_text(difference),
                "is_tallied": difference == 0,
                "ledger_count": len(analysis.ledgers),
            }
            if analysis.ledgers
            else None
        ),
        "ledgers": [
            {
                "row_id": str(index),
                "ledger_name": row.ledger_name,
                "parent_group": row.source_parent_group,
                "opening_balance": _decimal_text(row.opening_balance),
                "closing_balance": _decimal_text(row.closing_balance),
            }
            for index, row in enumerate(analysis.ledgers)
        ],
        "facts": [
            {
                "fact_id": f"{index}:{row.key}",
                "statement": fact_definitions[row.key].statement,
                "target_code": row.key,
                "target_label": fact_definitions[row.key].aliases[0].title(),
                "proposed_amount": _decimal_text(row.amount),
                "source_label": row.source_label,
                "source_location": row.source_locator,
                "validation_status": "REVIEW_REQUIRED",
            }
            for index, row in enumerate(analysis.facts)
        ],
        "unmapped_lines": [
            {
                "fact_id": f"unmapped:{index}",
                "source_label": row.source_label,
                "source_location": row.source_locator,
                "proposed_amount": _decimal_text(row.amount),
            }
            for index, row in enumerate(analysis.unmapped_lines)
        ],
        "available_targets": [
            {
                "target_code": definition.key,
                "target_label": definition.aliases[0].title(),
                "statement": definition.statement,
            }
            for definition in COMPARATIVE_FACTS
        ],
        "sheets": [{"name": row.name, "state": row.state} for row in analysis.sheets],
        "raw_file_retained": False,
        "expires_at": expires_at.isoformat(),
    }


def _period_response(period: ReportingPeriod | None) -> dict[str, str] | None:
    if period is None:
        return None
    return {
        "start": period.start.isoformat(),
        "end": period.end.isoformat(),
        "label": f"{period.start.isoformat()} to {period.end.isoformat()}",
    }


def _date_period_response(start: date, end: date) -> dict[str, str]:
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "label": f"{start.isoformat()} to {end.isoformat()}",
    }


def _decimal_text(value: Decimal | None) -> str | None:
    return None if value is None else format(value, "f")


def _source_purpose(value: str) -> SourcePurpose:
    try:
        return SourcePurpose(value)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Unsupported source purpose.") from exc


def _source_format(value: str) -> SourceFormat:
    normalized = "XLSX" if value == "EXCEL" else value
    try:
        return SourceFormat(normalized)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Unsupported source format.") from exc


def _scoped_version(
    session: Session,
    tenant_id: UUID,
    engagement_id: UUID,
    version_id: UUID,
) -> ComparativeSourceVersion:
    version = session.scalar(
        select(ComparativeSourceVersion).where(
            ComparativeSourceVersion.version_id == version_id,
            ComparativeSourceVersion.tenant_id == tenant_id,
            ComparativeSourceVersion.engagement_id == engagement_id,
        )
    )
    if version is None:
        raise HTTPException(status_code=404, detail="Comparative source version not found.")
    return version


def _source_context(
    session: Session,
    tenant_id: UUID,
    engagement: Engagement,
) -> EngagementContext:
    entity = session.scalar(
        select(ClientEntity).where(
            ClientEntity.tenant_id == tenant_id,
            ClientEntity.entity_id == engagement.entity_id,
        )
    )
    if entity is None:
        raise HTTPException(status_code=404, detail="Client entity not found.")
    state = session.scalar(
        select(EngagementStateRecord).where(
            EngagementStateRecord.tenant_id == tenant_id,
            EngagementStateRecord.engagement_id == engagement.engagement_id,
        )
    )
    return EngagementContext(
        period_start=engagement.period_start,
        period_end=engagement.period_end,
        comparative_period_start=engagement.comparative_period_start,
        comparative_period_end=engagement.comparative_period_end,
        entity_name=entity.name,
        entity_constitution=entity.constitution,
        pan=entity.pan,
        presentation_unit=state.rounding_basis if state is not None else "FULL_RUPEES",
    )


def _version_response(version: ComparativeSourceVersion) -> dict[str, object]:
    return {
        "version_id": str(version.version_id),
        "version_number": version.version_number,
        "status": version.status.value,
        "reviewed_by": str(version.reviewed_by) if version.reviewed_by else None,
        "reviewed_at": version.reviewed_at.isoformat() if version.reviewed_at else None,
        "review_comment": version.review_comment,
    }


def _analysis_http_error(exc: AnalysisError) -> HTTPException:
    code_to_status = {
        "ANALYSIS_REPLAYED": status.HTTP_409_CONFLICT,
        "PREPARER_MISMATCH": status.HTTP_403_FORBIDDEN,
        "SELF_REVIEW_NOT_ALLOWED": status.HTTP_403_FORBIDDEN,
        "INVALID_COMPARATIVE_STATUS": status.HTTP_409_CONFLICT,
    }
    return HTTPException(
        status_code=code_to_status.get(exc.code, status.HTTP_422_UNPROCESSABLE_CONTENT),
        detail={"code": exc.code, "message": exc.message},
    )
