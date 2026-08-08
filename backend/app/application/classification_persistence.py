from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.application.engagement_state import invalidate_note_review_approvals
from app.domain.classification import ClassificationResult, LedgerRow, classify_trial_balance
from app.domain.exceptions import DomainValidationError, EntityNotFoundError
from app.domain.note_schedules import note_number_from_code
from app.persistence.models import (
    ClassificationConfidence,
    ClassificationSource,
    Engagement,
    EngagementStateRecord,
    EngagementStatus,
    LedgerClassification,
    NormalizedLedger,
    RawIngestion,
    User,
)


@dataclass(frozen=True)
class ClassificationPersistenceSummary:
    classifications: list[LedgerClassification]
    unclassified_balance: Decimal


def list_classification_review_queue(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
) -> list[LedgerClassification]:
    return list(
        session.scalars(
            select(LedgerClassification)
            .where(
                LedgerClassification.tenant_id == tenant_id,
                LedgerClassification.engagement_id == engagement_id,
                (
                    LedgerClassification.requires_review.is_(True)
                    | LedgerClassification.confirmed.is_(False)
                ),
            )
            .order_by(LedgerClassification.ledger_name)
        )
    )


def classify_engagement_ledgers(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
) -> ClassificationPersistenceSummary:
    ledger_rows = session.execute(
        select(NormalizedLedger, RawIngestion.source_channel)
        .join(RawIngestion, RawIngestion.ingestion_id == NormalizedLedger.ingestion_id)
        .where(
            NormalizedLedger.tenant_id == tenant_id,
            NormalizedLedger.engagement_id == engagement_id,
            RawIngestion.tenant_id == tenant_id,
            RawIngestion.engagement_id == engagement_id,
        )
        .order_by(NormalizedLedger.ledger_name)
    ).all()
    current_ledger_ids = {ledger.ledger_id for ledger, _source_channel in ledger_rows}

    summary = classify_trial_balance(
        [
            LedgerRow(
                ledger_name=ledger.ledger_name,
                parent_group=ledger.source_parent_group,
                primary_group=ledger.source_parent_group,
                source_account_type=ledger.source_account_type,
                source_channel=source_channel.value,
                closing_balance=float(ledger.closing_balance),
                opening_balance=float(ledger.opening_balance)
                if ledger.opening_balance is not None
                else None,
            )
            for ledger, source_channel in ledger_rows
        ]
    )
    by_name = {mapping.ledger_name: mapping for mapping in summary.mappings}

    # G4: Prior-year classification roll-forward
    engagement = session.scalar(
        select(Engagement).where(
            Engagement.tenant_id == tenant_id,
            Engagement.engagement_id == engagement_id,
        )
    )
    if engagement and engagement.prior_engagement_id:
        prior_classifications = session.scalars(
            select(LedgerClassification).where(
                LedgerClassification.tenant_id == tenant_id,
                LedgerClassification.engagement_id == engagement.prior_engagement_id,
                LedgerClassification.confirmed.is_(True),
            )
        )
        prior_by_name = {c.ledger_name.strip().lower(): c for c in prior_classifications}
        for ledger_name, current_mapping in by_name.items():
            prior = prior_by_name.get(ledger_name.strip().lower())
            if prior:
                by_name[ledger_name] = ClassificationResult(
                    ledger_name=ledger_name,
                    icai_note=prior.icai_note,
                    icai_subclassification=prior.icai_subclassification,
                    confidence=prior.confidence.value,
                    classification_source=ClassificationSource.PRIOR_YEAR.value,
                    confirmed=True,
                    closing_balance=current_mapping.closing_balance,
                    balance_nature=current_mapping.balance_nature,
                    reason="Carried forward from confirmed prior-year classification.",
                )

    persisted: list[LedgerClassification] = []
    invalidated_notes: set[int] = set()
    for ledger, _source_channel in ledger_rows:
        mapping = by_name[ledger.ledger_name]
        classification = session.scalar(
            select(LedgerClassification).where(
                LedgerClassification.tenant_id == tenant_id,
                LedgerClassification.engagement_id == engagement_id,
                LedgerClassification.ledger_id == ledger.ledger_id,
            )
        )
        if classification is None:
            classification = LedgerClassification(
                ledger_id=ledger.ledger_id,
                tenant_id=tenant_id,
                engagement_id=engagement_id,
                ledger_name=ledger.ledger_name,
                icai_note=mapping.icai_note,
                icai_subclassification=mapping.icai_subclassification,
                confidence=ClassificationConfidence(mapping.confidence),
                classification_source=ClassificationSource(mapping.classification_source),
                confirmed=mapping.confirmed,
                requires_review=not mapping.confirmed,
                reason=mapping.reason,
                closing_balance=ledger.closing_balance,
                balance_nature=mapping.balance_nature,
            )
            session.add(classification)
            invalidated_notes.update(_affected_note_numbers(classification.icai_note))
        elif classification.classification_source not in {
            ClassificationSource.USER_MANUAL,
            ClassificationSource.PRIOR_YEAR,
        }:
            previous_note = classification.icai_note
            previous_subclassification = classification.icai_subclassification
            previous_balance = classification.closing_balance
            classification.icai_note = mapping.icai_note
            classification.icai_subclassification = mapping.icai_subclassification
            classification.confidence = ClassificationConfidence(mapping.confidence)
            classification.classification_source = ClassificationSource(
                mapping.classification_source
            )
            classification.confirmed = mapping.confirmed
            classification.requires_review = not mapping.confirmed
            classification.reason = mapping.reason
            classification.closing_balance = ledger.closing_balance
            classification.balance_nature = mapping.balance_nature
            if (
                previous_note != classification.icai_note
                or previous_subclassification != classification.icai_subclassification
                or previous_balance != classification.closing_balance
            ):
                invalidated_notes.update(
                    _affected_note_numbers(previous_note, classification.icai_note)
                )
        else:
            previous_balance = classification.closing_balance
            previous_ledger_name = classification.ledger_name
            classification.ledger_name = ledger.ledger_name
            classification.closing_balance = ledger.closing_balance
            if (
                previous_balance != classification.closing_balance
                or previous_ledger_name != classification.ledger_name
            ):
                invalidated_notes.update(_affected_note_numbers(classification.icai_note))
        persisted.append(classification)

    stale_classifications = list(
        session.scalars(
            select(LedgerClassification).where(
                LedgerClassification.tenant_id == tenant_id,
                LedgerClassification.engagement_id == engagement_id,
                ~LedgerClassification.ledger_id.in_(current_ledger_ids),
            )
        )
    )
    for stale_classification in stale_classifications:
        invalidated_notes.update(_affected_note_numbers(stale_classification.icai_note))
        session.delete(stale_classification)

    if invalidated_notes:
        _invalidate_review_after_classification_change(
            session,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            actor_id=None,
            note_numbers=invalidated_notes,
        )
    # Flush only: the caller owns the transaction boundary so classification
    # persistence can be composed into a single-commit pipeline.
    session.flush()
    for classification in persisted:
        session.refresh(classification)

    return ClassificationPersistenceSummary(
        classifications=persisted,
        unclassified_balance=Decimal(str(summary.unclassified_balance)),
    )


def approve_classification_mapping(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
    ledger_id: UUID,
    reviewer_id: UUID,
    reason: str,
) -> LedgerClassification:
    _validate_reviewer(session, tenant_id=tenant_id, reviewer_id=reviewer_id)
    classification = _classification_for_ledger(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ledger_id=ledger_id,
    )
    if classification.icai_note == "UNCLASSIFIED":
        raise DomainValidationError(
            "Unclassified ledger mappings must be overridden, not approved."
        )
    affected_notes = _affected_note_numbers(classification.icai_note)
    changed = not classification.confirmed or classification.requires_review
    classification.confirmed = True
    classification.requires_review = False
    classification.override_reason = reason
    classification.reviewed_by = reviewer_id
    classification.reviewed_at = datetime.now(UTC)
    if changed:
        _invalidate_review_after_classification_change(
            session,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            actor_id=reviewer_id,
            note_numbers=affected_notes,
        )
    session.commit()
    session.refresh(classification)
    return classification


def apply_classification_override(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
    ledger_id: UUID,
    changed_by: UUID,
    icai_note: str,
    icai_subclassification: str | None,
    reason: str,
) -> LedgerClassification:
    _validate_actor(session, tenant_id=tenant_id, actor_id=changed_by)
    classification = _classification_for_ledger(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ledger_id=ledger_id,
    )

    _validate_icai_note_code(icai_note)
    previous_note = classification.icai_note
    previous_subclassification = classification.icai_subclassification
    classification.icai_note = icai_note
    classification.icai_subclassification = icai_subclassification
    classification.confidence = ClassificationConfidence.HIGH
    classification.classification_source = ClassificationSource.USER_MANUAL
    classification.confirmed = False
    classification.requires_review = True
    classification.override_reason = reason
    classification.reviewed_by = None
    classification.reviewed_at = None
    if previous_note != icai_note or previous_subclassification != icai_subclassification:
        _invalidate_review_after_classification_change(
            session,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            actor_id=changed_by,
            note_numbers=_affected_note_numbers(previous_note, icai_note),
        )
    session.commit()
    session.refresh(classification)
    return classification


def _validate_actor(session: Session, *, tenant_id: UUID, actor_id: UUID) -> None:
    actor = session.scalar(
        select(User).where(User.user_id == actor_id, User.tenant_id == tenant_id)
    )
    if actor is None:
        raise DomainValidationError("User does not belong to tenant.")


def _validate_reviewer(session: Session, *, tenant_id: UUID, reviewer_id: UUID) -> None:
    reviewer = session.scalar(
        select(User).where(User.user_id == reviewer_id, User.tenant_id == tenant_id)
    )
    if reviewer is None:
        raise DomainValidationError("Reviewer does not belong to tenant.")


def _validate_icai_note_code(icai_note: str) -> None:
    note_number = note_number_from_code(icai_note)
    if note_number is None or not 3 <= note_number <= 30 or "_OR_" in icai_note:
        raise DomainValidationError(f"Unsupported ICAI note code: {icai_note}.")


def _classification_for_ledger(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
    ledger_id: UUID,
) -> LedgerClassification:
    classification = session.scalar(
        select(LedgerClassification).where(
            LedgerClassification.tenant_id == tenant_id,
            LedgerClassification.engagement_id == engagement_id,
            LedgerClassification.ledger_id == ledger_id,
        )
    )
    if classification is None:
        raise EntityNotFoundError("Ledger classification not found.")
    return classification


def _affected_note_numbers(*icai_notes: str) -> set[int]:
    return {
        note_number
        for note_number in (note_number_from_code(icai_note) for icai_note in icai_notes)
        if note_number is not None and 1 <= note_number <= 30
    }


def _invalidate_review_after_classification_change(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
    actor_id: UUID | None,
    note_numbers: set[int],
) -> None:
    engagement = session.scalar(
        select(Engagement).where(
            Engagement.tenant_id == tenant_id,
            Engagement.engagement_id == engagement_id,
        )
    )
    audit_actor_id = actor_id or (engagement.created_by if engagement is not None else None)
    if audit_actor_id is None:
        return
    state = session.get(EngagementStateRecord, engagement_id)
    if state is not None and state.tenant_id == tenant_id:
        notes_json = dict(state.notes_json or {})
        invalidate_note_review_approvals(
            notes_json,
            note_numbers=note_numbers,
            actor_id=audit_actor_id,
        )
        state.notes_json = notes_json
    if engagement is not None and engagement.status in {
        EngagementStatus.APPROVED,
        EngagementStatus.EXPORTED,
    }:
        engagement.status = EngagementStatus.DRAFT
        engagement.approved_by = None
        engagement.approved_at = None
