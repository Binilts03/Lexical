from __future__ import annotations

import base64
import hashlib
import json
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.application.classification_persistence import classify_engagement_ledgers
from app.application.comparative_requirements import applicable_comparative_targets
from app.application.engagement_state import invalidate_note_review_approvals
from app.application.import_persistence import persist_normalized_ledgers
from app.application.ingestion_processing import _persist_import_issues
from app.domain.imports.models import (
    ImportIssue,
    ImportResult,
    NormalizedLedger,
    Severity,
)
from app.domain.imports.models import (
    SourceChannel as ImportSourceChannel,
)
from app.domain.source_analysis import (
    COMPARATIVE_FACTS,
    AnalysisError,
    CandidateFact,
    EngagementContext,
    IssueSeverity,
    SourceAnalysis,
    SourcePurpose,
    expected_comparative_period,
    sign_analysis,
    verify_analysis_signature,
)
from app.domain.source_analysis.validation import (
    comparative_fact_completeness,
    validate_comparative_facts,
    validate_trial_balance,
)
from app.persistence.models import (
    ComparativeSourceVersion,
    ComparativeVersionStatus,
    Engagement,
    EngagementStateRecord,
    EngagementWorkflowEvent,
    IngestionStatus,
    RawIngestion,
    SourceChannel,
)

_PARSER_VERSION = "source-analysis-v1"
_COMPARATIVE_FACT_KEYS = {definition.key for definition in COMPARATIVE_FACTS}


def encode_analysis_token(
    analysis: SourceAnalysis,
    *,
    secret: str,
    tenant_id: UUID,
    engagement_id: UUID,
    user_id: UUID,
    expires_at: datetime,
) -> str:
    payload = {
        "analysis": analysis.to_dict(),
        "expires_at": _as_utc(expires_at).isoformat(),
    }
    encoded = base64.urlsafe_b64encode(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).rstrip(b"=")
    signature = sign_analysis(
        analysis,
        secret=secret,
        tenant_id=str(tenant_id),
        engagement_id=str(engagement_id),
        user_id=str(user_id),
        expires_at=expires_at,
    )
    return f"{encoded.decode('ascii')}.{signature}"


def decode_analysis_token(
    token: str,
    *,
    secret: str,
    tenant_id: UUID,
    engagement_id: UUID,
    user_id: UUID,
) -> SourceAnalysis:
    try:
        encoded, signature = token.rsplit(".", 1)
        padding = "=" * (-len(encoded) % 4)
        payload = json.loads(base64.urlsafe_b64decode(encoded + padding))
        expires_at = datetime.fromisoformat(payload["expires_at"])
        analysis = SourceAnalysis.from_dict(payload["analysis"])
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise AnalysisError(
            "INVALID_ANALYSIS_TOKEN", "The source analysis token is invalid."
        ) from exc
    return verify_analysis_signature(
        analysis,
        signature,
        secret=secret,
        tenant_id=str(tenant_id),
        engagement_id=str(engagement_id),
        user_id=str(user_id),
        expires_at=expires_at,
    )


def commit_current_trial_balance(
    session: Session,
    *,
    analysis: SourceAnalysis,
    tenant_id: UUID,
    engagement: Engagement,
    actor_id: UUID,
    declaration: str,
    ledger_decisions: list[dict[str, Any]],
) -> RawIngestion:
    _require_purpose(analysis, SourcePurpose.CURRENT_TRIAL_BALANCE)
    _require_no_hard_blocks(analysis)
    if validate_trial_balance(analysis.ledgers):
        raise AnalysisError(
            "ANALYSIS_HAS_HARD_BLOCKS",
            "The trial balance no longer tallies and cannot be confirmed.",
        )
    expected_period = (engagement.period_start, engagement.period_end)
    if (
        analysis.selected_period is None
        or (
            analysis.selected_period.start,
            analysis.selected_period.end,
        )
        != expected_period
    ):
        raise AnalysisError(
            "CURRENT_PERIOD_MISMATCH",
            "The analyzed trial balance must state the engagement reporting period.",
        )
    _require_declaration(
        declaration,
        engagement.period_start,
        engagement.period_end,
        label="final trial balance",
    )
    expected_ids = {str(index) for index, _row in enumerate(analysis.ledgers)}
    decisions = {str(row["row_id"]): row for row in ledger_decisions}
    if decisions.keys() != expected_ids or any(
        not row.get("accepted") for row in decisions.values()
    ):
        raise AnalysisError(
            "ALL_TRIAL_BALANCE_ROWS_REQUIRED",
            "Every analyzed trial-balance row must be accepted without omission.",
        )
    analysis_id = UUID(analysis.analysis_id)
    if _analysis_id_exists(session, analysis_id):
        raise AnalysisError("ANALYSIS_REPLAYED", "This source analysis was already committed.")

    normalized = [
        {
            "ledger_name": row.ledger_name,
            "source_parent_group": row.source_parent_group,
            "source_account_type": row.source_account_type,
            "opening_balance": _decimal_text(row.opening_balance),
            "closing_balance": _decimal_text(row.closing_balance),
        }
        for row in analysis.ledgers
    ]
    now = datetime.now(UTC)
    ingestion = RawIngestion(
        tenant_id=tenant_id,
        engagement_id=engagement.engagement_id,
        source_channel=_persistence_source_channel(analysis),
        status=IngestionStatus.VALIDATED,
        analysis_id=analysis_id,
        source_purpose=analysis.purpose.value,
        source_format=analysis.source_format.value,
        parser_version=_PARSER_VERSION,
        normalized_sha256_hex=_canonical_sha256(normalized),
        raw_purged_at=now,
        confirmed_by=actor_id,
        confirmed_at=now,
        imported_by=actor_id,
    )
    session.add(ingestion)
    session.flush()
    import_source_channel = _import_source_channel(analysis)
    result = ImportResult(
        source_channel=import_source_channel,
        ledgers=[
            NormalizedLedger(
                ledger_name=row.ledger_name,
                source_parent_group=row.source_parent_group,
                source_account_type=row.source_account_type,
                opening_balance=(row.opening_balance if row.opening_balance is not None else None),
                closing_balance=row.closing_balance,
                source_channel=import_source_channel,
            )
            for row in analysis.ledgers
        ],
        issues=[
            ImportIssue(
                code=issue.code,
                severity=(
                    Severity.HARD_BLOCK
                    if issue.severity == IssueSeverity.HARD_BLOCK
                    else Severity.WARNING
                ),
                message=issue.message,
                difference=issue.difference,
            )
            for issue in analysis.issues
        ],
        preprocessing_notice_acknowledgement_required=False,
    )
    persist_normalized_ledgers(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement.engagement_id,
        ingestion_id=ingestion.ingestion_id,
        result=result,
    )
    classify_engagement_ledgers(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement.engagement_id,
    )
    _persist_import_issues(session, ingestion, result.issues)
    session.add(
        EngagementWorkflowEvent(
            tenant_id=tenant_id,
            engagement_id=engagement.engagement_id,
            action="SOURCE_ANALYSIS_CONFIRMED",
            actor_id=actor_id,
            comment="Confirmed normalized current-period source; original file not retained.",
        )
    )
    session.commit()
    session.refresh(ingestion)
    return ingestion


def commit_comparative_source(
    session: Session,
    *,
    analysis: SourceAnalysis,
    tenant_id: UUID,
    engagement: Engagement,
    actor_id: UUID,
    declaration: str,
    fact_decisions: list[dict[str, Any]],
    period_expansion_confirmed: bool,
    currency: str,
    presentation_unit: str,
) -> ComparativeSourceVersion:
    _require_purpose(analysis, SourcePurpose.PRIOR_FINANCIAL_STATEMENTS)
    _require_no_hard_blocks(analysis)
    if analysis.expected_period is None or analysis.selected_period is None:
        raise AnalysisError(
            "COMPARATIVE_PERIOD_REQUIRED", "The exact comparative period is required."
        )
    if analysis.expected_period != analysis.selected_period:
        raise AnalysisError(
            "COMPARATIVE_PERIOD_MISMATCH", "Only the exact predecessor period may be committed."
        )
    if analysis.period_expansion_confirmation_required and not period_expansion_confirmed:
        raise AnalysisError(
            "PERIOD_EXPANSION_CONFIRMATION_REQUIRED",
            "Confirm the exact dates inferred from the source financial-year label "
            "before continuing.",
        )
    _require_declaration(
        declaration,
        analysis.expected_period.start,
        analysis.expected_period.end,
        label="corresponding figures",
    )
    analysis_id = UUID(analysis.analysis_id)
    if _analysis_id_exists(session, analysis_id):
        raise AnalysisError("ANALYSIS_REPLAYED", "This source analysis was already committed.")

    proposed = {_fact_id(index, fact): fact for index, fact in enumerate(analysis.facts)}
    unmapped = {f"unmapped:{index}": line for index, line in enumerate(analysis.unmapped_lines)}
    decisions = {str(row["fact_id"]): row for row in fact_decisions}
    if decisions.keys() != proposed.keys() | unmapped.keys():
        raise AnalysisError(
            "ALL_COMPARATIVE_FACTS_REQUIRED",
            "Every proposed comparative fact must be accepted or explicitly excluded.",
        )
    accepted_facts: list[CandidateFact] = []
    facts_json: list[dict[str, Any]] = []
    edits_json: list[dict[str, Any]] = []
    for fact_id, original in proposed.items():
        decision = decisions[fact_id]
        excluded = bool(decision.get("excluded"))
        reason = str(decision.get("reason") or "").strip()
        if excluded:
            if not reason:
                raise AnalysisError("EDIT_REASON_REQUIRED", "An exclusion requires a reason.")
            edits_json.append(
                {
                    "fact_id": fact_id,
                    "action": "EXCLUDED",
                    "target_code": original.key,
                    "proposed_amount": _decimal_text(original.amount),
                    "reason": reason,
                }
            )
            continue
        if decision.get("accepted_amount") is None:
            raise AnalysisError("ACCEPTED_AMOUNT_REQUIRED", "An accepted fact needs an amount.")
        target_code = str(decision.get("target_code") or original.key)
        if target_code != original.key:
            raise AnalysisError(
                "MAPPED_TARGET_CANNOT_CHANGE",
                "An automatically mapped fact cannot be reassigned during confirmation.",
            )
        accepted = _accepted_decimal(decision["accepted_amount"])
        if accepted != original.amount and not reason:
            raise AnalysisError("EDIT_REASON_REQUIRED", "Every edited amount requires a reason.")
        accepted_fact = CandidateFact(
            original.key, accepted, original.source_label, original.source_locator
        )
        accepted_facts.append(accepted_fact)
        facts_json.append(
            {"fact_id": fact_id, "key": original.key, "amount": _decimal_text(accepted)}
        )
        edits_json.append(
            {
                "fact_id": fact_id,
                "action": "AMOUNT_EDITED" if accepted != original.amount else "ACCEPTED",
                "target_code": original.key,
                "proposed_amount": _decimal_text(original.amount),
                "accepted_amount": _decimal_text(accepted),
                "reason": reason or None,
            }
        )
    for fact_id, unmapped_line in unmapped.items():
        decision = decisions[fact_id]
        excluded = bool(decision.get("excluded"))
        reason = str(decision.get("reason") or "").strip()
        if not reason:
            raise AnalysisError(
                "EDIT_REASON_REQUIRED",
                "Every mapped or excluded source line requires a reason.",
            )
        if excluded:
            edits_json.append(
                {
                    "fact_id": fact_id,
                    "action": "EXCLUDED",
                    "target_code": None,
                    "proposed_amount": _decimal_text(unmapped_line.amount),
                    "reason": reason,
                }
            )
            continue
        target_code = str(decision.get("target_code") or "")
        if target_code not in _COMPARATIVE_FACT_KEYS:
            raise AnalysisError(
                "COMPARATIVE_TARGET_REQUIRED",
                "Every included source line needs a supported statement target.",
            )
        if decision.get("accepted_amount") is None:
            raise AnalysisError("ACCEPTED_AMOUNT_REQUIRED", "An accepted fact needs an amount.")
        accepted = _accepted_decimal(decision["accepted_amount"])
        accepted_fact = CandidateFact(
            target_code,
            accepted,
            unmapped_line.source_label,
            unmapped_line.source_locator,
        )
        accepted_facts.append(accepted_fact)
        facts_json.append(
            {"fact_id": fact_id, "key": target_code, "amount": _decimal_text(accepted)}
        )
        edits_json.append(
            {
                "fact_id": fact_id,
                "action": "MAPPED",
                "target_code": target_code,
                "proposed_amount": _decimal_text(unmapped_line.amount),
                "accepted_amount": _decimal_text(accepted),
                "reason": reason,
            }
        )
    accepted_keys = [fact.key for fact in accepted_facts]
    if len(accepted_keys) != len(set(accepted_keys)):
        raise AnalysisError(
            "DUPLICATE_COMPARATIVE_TARGET",
            "Each comparative statement target may be populated only once.",
        )
    validation_issues = validate_comparative_facts(tuple(accepted_facts))
    if any(issue.severity == IssueSeverity.HARD_BLOCK for issue in validation_issues):
        raise AnalysisError(
            "COMPARATIVE_VALIDATION_FAILED",
            "Edited comparative figures fail the accounting validation checks.",
        )

    previous = session.scalar(
        select(ComparativeSourceVersion)
        .where(
            ComparativeSourceVersion.tenant_id == tenant_id,
            ComparativeSourceVersion.engagement_id == engagement.engagement_id,
            ComparativeSourceVersion.status != ComparativeVersionStatus.SUPERSEDED,
        )
        .order_by(ComparativeSourceVersion.version_number.desc())
        .with_for_update()
    )
    next_number = (
        int(
            session.scalar(
                select(func.coalesce(func.max(ComparativeSourceVersion.version_number), 0)).where(
                    ComparativeSourceVersion.tenant_id == tenant_id,
                    ComparativeSourceVersion.engagement_id == engagement.engagement_id,
                )
            )
            or 0
        )
        + 1
    )
    if previous is not None:
        previous.status = ComparativeVersionStatus.SUPERSEDED
    version = ComparativeSourceVersion(
        analysis_id=analysis_id,
        tenant_id=tenant_id,
        engagement_id=engagement.engagement_id,
        version_number=next_number,
        source_format=analysis.source_format.value,
        parser_version=_PARSER_VERSION,
        normalized_sha256_hex=_canonical_sha256(facts_json),
        expected_period_start=analysis.expected_period.start,
        expected_period_end=analysis.expected_period.end,
        selected_period_start=analysis.selected_period.start,
        selected_period_end=analysis.selected_period.end,
        currency=currency,
        presentation_unit=presentation_unit,
        facts_json=facts_json,
        edits_json=edits_json,
        validations_json=[issue.to_dict() for issue in (*analysis.issues, *validation_issues)],
        declaration=declaration.strip(),
        prepared_by=actor_id,
        supersedes_version_id=previous.version_id if previous is not None else None,
    )
    session.add(version)
    session.flush()
    state = session.scalar(
        select(EngagementStateRecord)
        .where(
            EngagementStateRecord.tenant_id == tenant_id,
            EngagementStateRecord.engagement_id == engagement.engagement_id,
        )
        .with_for_update()
    )
    if state is None:
        state = EngagementStateRecord(
            tenant_id=tenant_id,
            engagement_id=engagement.engagement_id,
            updated_by=actor_id,
        )
        session.add(state)
    state.comparative_source = "STATEMENT_IMPORT"
    state.updated_by = actor_id
    notes_json = dict(state.notes_json or {})
    notes_json["comparative_source_version_id"] = str(version.version_id)
    notes_json["comparative_facts"] = {row["key"]: row["amount"] for row in facts_json}
    notes_json["comparative_source_status"] = ComparativeVersionStatus.PREPARER_CONFIRMED.value
    notes_json["comparative_source_complete"] = _comparative_facts_complete(
        facts_json,
        edits_json,
        required_targets=applicable_comparative_targets(
            session,
            tenant_id=tenant_id,
            engagement_id=engagement.engagement_id,
        ),
    )
    notes_json.pop("comparative_balances", None)
    notes_json.pop("prior_engagement_source", None)
    invalidate_note_review_approvals(
        notes_json,
        note_numbers=set(range(1, 31)),
        actor_id=actor_id,
    )
    state.notes_json = notes_json
    engagement.approved_by = None
    engagement.approved_at = None
    session.add(
        EngagementWorkflowEvent(
            tenant_id=tenant_id,
            engagement_id=engagement.engagement_id,
            action=("COMPARATIVE_SUPERSEDED" if previous is not None else "COMPARATIVE_CONFIRMED"),
            actor_id=actor_id,
            comment=(
                f"Confirmed comparative source version {next_number}; original file not retained."
            ),
        )
    )
    session.commit()
    session.refresh(version)
    return version


def submit_comparative_version(
    session: Session,
    *,
    version: ComparativeSourceVersion,
    actor_id: UUID,
    comment: str,
) -> ComparativeSourceVersion:
    version = _locked_version(session, version)
    _require_active_version(session, version)
    if version.prepared_by != actor_id:
        raise AnalysisError(
            "PREPARER_MISMATCH", "Only the preparing actor may submit this version."
        )
    if version.status != ComparativeVersionStatus.PREPARER_CONFIRMED:
        raise AnalysisError("INVALID_COMPARATIVE_STATUS", "This version cannot be submitted.")
    _require_current_expected_period(session, version)
    if not _comparative_facts_complete(
        version.facts_json,
        version.edits_json,
        required_targets=applicable_comparative_targets(
            session,
            tenant_id=version.tenant_id,
            engagement_id=version.engagement_id,
        ),
    ):
        raise AnalysisError(
            "INCOMPLETE_COMPARATIVE_SET",
            "Balance Sheet, Profit and Loss, and note comparatives must be complete before review.",
        )
    version.status = ComparativeVersionStatus.SUBMITTED
    _record_version_status(session, version)
    _add_version_event(session, version, actor_id, "COMPARATIVE_SUBMITTED", comment)
    session.commit()
    session.refresh(version)
    return version


def review_comparative_version(
    session: Session,
    *,
    version: ComparativeSourceVersion,
    actor_id: UUID,
    approve: bool,
    comment: str,
) -> ComparativeSourceVersion:
    version = _locked_version(session, version)
    _require_active_version(session, version)
    if version.prepared_by == actor_id:
        raise AnalysisError(
            "SELF_REVIEW_NOT_ALLOWED", "A preparer cannot review their own version."
        )
    if version.status != ComparativeVersionStatus.SUBMITTED:
        raise AnalysisError(
            "INVALID_COMPARATIVE_STATUS", "Only a submitted version can be reviewed."
        )
    if approve:
        _require_current_expected_period(session, version)
        _require_complete_review_evidence(session, version)
    version.status = (
        ComparativeVersionStatus.REVIEWER_APPROVED
        if approve
        else ComparativeVersionStatus.CHANGES_REQUESTED
    )
    version.reviewed_by = actor_id
    version.reviewed_at = datetime.now(UTC)
    version.review_comment = comment.strip()
    _record_version_status(session, version)
    _add_version_event(
        session,
        version,
        actor_id,
        "COMPARATIVE_APPROVED" if approve else "COMPARATIVE_RETURNED",
        comment,
    )
    session.commit()
    session.refresh(version)
    return version


def _add_version_event(
    session: Session,
    version: ComparativeSourceVersion,
    actor_id: UUID,
    action: str,
    comment: str,
) -> None:
    session.add(
        EngagementWorkflowEvent(
            tenant_id=version.tenant_id,
            engagement_id=version.engagement_id,
            action=action,
            actor_id=actor_id,
            comment=comment.strip() or None,
        )
    )


def _record_version_status(session: Session, version: ComparativeSourceVersion) -> None:
    state = session.scalar(
        select(EngagementStateRecord)
        .where(
            EngagementStateRecord.tenant_id == version.tenant_id,
            EngagementStateRecord.engagement_id == version.engagement_id,
        )
        .with_for_update()
    )
    if state is None:
        return
    notes_json = dict(state.notes_json or {})
    if notes_json.get("comparative_source_version_id") != str(version.version_id):
        raise AnalysisError(
            "STALE_COMPARATIVE_VERSION",
            "A newer comparative version is active; refresh before reviewing.",
        )
    notes_json["comparative_source_status"] = version.status.value
    state.notes_json = notes_json


def _locked_version(
    session: Session, version: ComparativeSourceVersion
) -> ComparativeSourceVersion:
    locked = session.scalar(
        select(ComparativeSourceVersion)
        .where(ComparativeSourceVersion.version_id == version.version_id)
        .with_for_update()
    )
    if locked is None:
        raise AnalysisError("COMPARATIVE_VERSION_NOT_FOUND", "Comparative version not found.")
    return locked


def _require_active_version(session: Session, version: ComparativeSourceVersion) -> None:
    state = session.scalar(
        select(EngagementStateRecord)
        .where(
            EngagementStateRecord.tenant_id == version.tenant_id,
            EngagementStateRecord.engagement_id == version.engagement_id,
        )
        .with_for_update()
    )
    active_id = (state.notes_json or {}).get("comparative_source_version_id") if state else None
    if active_id != str(version.version_id):
        raise AnalysisError(
            "STALE_COMPARATIVE_VERSION",
            "A newer comparative version is active; refresh before reviewing.",
        )


def _require_purpose(analysis: SourceAnalysis, expected: SourcePurpose) -> None:
    if analysis.purpose != expected:
        raise AnalysisError(
            "SOURCE_PURPOSE_MISMATCH", "The analysis purpose does not match this commit."
        )


def _require_no_hard_blocks(analysis: SourceAnalysis) -> None:
    if any(issue.severity == IssueSeverity.HARD_BLOCK for issue in analysis.issues):
        raise AnalysisError(
            "ANALYSIS_HAS_HARD_BLOCKS", "Resolve all hard blockers before confirmation."
        )


def _require_declaration(declaration: str, start: date, end: date, *, label: str) -> None:
    cleaned = declaration.strip().casefold()
    if not _declaration_contains_date(cleaned, start) or not _declaration_contains_date(
        cleaned, end
    ):
        raise AnalysisError(
            "EXACT_PERIOD_DECLARATION_REQUIRED",
            f"Confirm the {label} using the exact dates {_human_date(start)} "
            f"to {_human_date(end)}.",
        )


def _declaration_contains_date(declaration: str, value: date) -> bool:
    accepted = {
        _human_date(value),
        f"{value.day} {value.strftime('%b')} {value.year}",
        value.isoformat(),
    }
    return any(label.casefold() in declaration for label in accepted)


def _human_date(value: date) -> str:
    return f"{value.day} {value.strftime('%B')} {value.year}"


def _analysis_id_exists(session: Session, analysis_id: UUID) -> bool:
    return bool(
        session.scalar(
            select(RawIngestion.ingestion_id).where(RawIngestion.analysis_id == analysis_id)
        )
        or session.scalar(
            select(ComparativeSourceVersion.version_id).where(
                ComparativeSourceVersion.analysis_id == analysis_id
            )
        )
    )


def _persistence_source_channel(analysis: SourceAnalysis) -> SourceChannel:
    mapping = {
        "XLSX": SourceChannel.EXCEL,
        "TALLY_XML": SourceChannel.TALLY_XML,
        "TALLY_NCE_XML": SourceChannel.TALLY_NCE_XML,
    }
    try:
        return mapping[analysis.source_format.value]
    except KeyError as exc:
        raise AnalysisError(
            "INVALID_CURRENT_SOURCE_FORMAT", "This format cannot provide a trial balance."
        ) from exc


def _import_source_channel(analysis: SourceAnalysis) -> ImportSourceChannel:
    mapping = {
        "XLSX": ImportSourceChannel.EXCEL_CSV,
        "TALLY_XML": ImportSourceChannel.TALLY_XML,
        "TALLY_NCE_XML": ImportSourceChannel.TALLY_XML,
    }
    return mapping[analysis.source_format.value]


def _fact_id(index: int, fact: CandidateFact) -> str:
    return f"{index}:{fact.key}"


def _comparative_facts_complete(
    facts: list[dict[str, Any]],
    review_items: list[dict[str, Any]],
    *,
    required_targets: set[str],
) -> bool:
    complete, _missing = comparative_fact_completeness(
        facts,
        review_items,
        required_targets,
    )
    return complete


def _require_complete_review_evidence(
    session: Session,
    version: ComparativeSourceVersion,
) -> None:
    complete, _missing = comparative_fact_completeness(
        version.facts_json or [],
        version.edits_json or [],
        applicable_comparative_targets(
            session,
            tenant_id=version.tenant_id,
            engagement_id=version.engagement_id,
        ),
    )
    if not complete:
        raise AnalysisError(
            "INCOMPLETE_COMPARATIVE_SET",
            "The submitted comparative version is no longer complete and cannot be approved.",
        )
    if (
        version.expected_period_start != version.selected_period_start
        or version.expected_period_end != version.selected_period_end
    ):
        raise AnalysisError(
            "COMPARATIVE_PERIOD_MISMATCH",
            "Only the exact predecessor period may be approved.",
        )
    if any(
        isinstance(issue, dict) and issue.get("severity") == IssueSeverity.HARD_BLOCK.value
        for issue in (version.validations_json or [])
    ):
        raise AnalysisError(
            "COMPARATIVE_VALIDATION_FAILED",
            "The submitted comparative version has unresolved accounting validation errors.",
        )


def _require_current_expected_period(
    session: Session,
    version: ComparativeSourceVersion,
) -> None:
    engagement = session.scalar(
        select(Engagement).where(
            Engagement.tenant_id == version.tenant_id,
            Engagement.engagement_id == version.engagement_id,
        )
    )
    if engagement is None:
        raise AnalysisError("ENGAGEMENT_NOT_FOUND", "Engagement not found.")
    expected = expected_comparative_period(
        EngagementContext(
            period_start=engagement.period_start,
            period_end=engagement.period_end,
            comparative_period_start=engagement.comparative_period_start,
            comparative_period_end=engagement.comparative_period_end,
            entity_name="Engagement entity",
        )
    )
    current_period = (expected.start, expected.end)
    if (version.expected_period_start, version.expected_period_end) != current_period or (
        version.selected_period_start,
        version.selected_period_end,
    ) != current_period:
        raise AnalysisError(
            "COMPARATIVE_PERIOD_MISMATCH",
            "The comparative version does not match the engagement's current expected period.",
        )


def _canonical_sha256(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ).hexdigest()


def _decimal_text(value: Decimal | None) -> str | None:
    return None if value is None else format(value, "f")


def _accepted_decimal(value: object) -> Decimal:
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise AnalysisError("INVALID_ACCEPTED_AMOUNT", "Accepted amounts must be numeric.") from exc
    if not amount.is_finite():
        raise AnalysisError("INVALID_ACCEPTED_AMOUNT", "Accepted amounts must be finite.")
    return amount


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
