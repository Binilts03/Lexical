from __future__ import annotations

import re
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.application.comparative_requirements import applicable_comparative_targets
from app.application.export_hashes import canonical_state_sha256, source_package_sha256
from app.application.reporting_frameworks import (
    framework_for_constitution,
    supported_formats_for_framework,
)
from app.application.review_findings import build_review_findings
from app.domain.engagement_setup import (
    ComparativeSource,
    DomainValidationError,
    RoundingBasis,
    apply_rounding,
    requires_special_format_confirmation,
    terminology_for_constitution,
    validate_comparative_source,
    validate_reporting_period,
    validate_rounding_basis,
)
from app.domain.exceptions import EntityNotFoundError
from app.domain.note_applicability import (
    DisclosureTrigger,
    NoteApplicabilityContext,
    build_note_applicability,
)
from app.domain.note_schedules import (
    AssetSourceInput,
    InventorySourceInput,
    NoteScheduleInput,
    PayableBillInput,
    ReceivableBillInput,
    build_note_schedules,
)
from app.domain.source_analysis import (
    COMPARATIVE_FACTS,
    AnalysisError,
    EngagementContext,
    expected_comparative_period,
)
from app.domain.source_analysis.validation import comparative_fact_completeness
from app.persistence.models import (
    BillOutstandingRecord,
    ClientEntity,
    ComparativeSourceVersion,
    ComparativeVersionStatus,
    Engagement,
    EngagementComplianceProfile,
    EngagementStateRecord,
    EngagementStatus,
    EngagementWorkflowEvent,
    GeneratedExport,
    ImportIssueRecord,
    LedgerClassification,
    NormalizedLedger,
    RawIngestion,
    StockSummaryRecord,
    ZohoAssetReferenceRecord,
)

DEFAULT_NOTE_1 = {
    "brief_about_entity": "",
    "constitution_text": "",
    "principal_activity": "",
    "address": "",
    "pan": None,
    "registration_details_narrative": None,
    "reporting_period_text": "",
}

DEFAULT_NOTE_2 = {
    "basis_of_preparation": (
        "Prepared on historical cost basis in accordance with the ICAI Guidance Note "
        "on Financial Statements of Non-Corporate Entities."
    ),
    "use_of_estimates": "",
    "revenue_recognition": "",
    "ppe_policy": None,
    "depreciation_policy": None,
    "inventory_policy": None,
    "investments_policy": None,
    "employee_benefits_policy": None,
    "borrowing_costs_policy": None,
    "foreign_currency_policy": None,
    "tax_policy": "",
    "provisions_policy": "",
    "impairment_policy": None,
    "related_party_policy": None,
    "leases_policy": None,
    "msme_disclosure": None,
    "going_concern_disclosure": None,
    "changes_in_policies": None,
    "other_policies": None,
}


NOTE_REVIEW_STATUSES = {"DRAFT", "SUBMITTED", "APPROVED", "CHANGES_REQUESTED"}
OVERRIDABLE_VALIDATION_CODES = {
    "BALANCE_SHEET_NOT_BALANCED",
}
NON_OVERRIDABLE_VALIDATION_CATEGORIES = [
    "missing_required_schedules",
    "missing_accounting_policies",
    "missing_source_lineage",
    "missing_note_approval",
    "missing_signatory_or_udin",
    "note_validation_errors",
    "source_detail_reconciliation_conflicts",
]
_COMPARATIVE_FACT_LABELS = {
    definition.key: definition.aliases[0].title() for definition in COMPARATIVE_FACTS
}


def override_validation_blocker(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
    actor_id: UUID,
    blocker_code: str,
    reason: str,
) -> dict:
    cleaned_code = _normalise_validation_code(blocker_code)
    cleaned_reason = reason.strip()
    if not cleaned_reason:
        raise ValueError("Validation override reason is required.")
    if cleaned_code not in OVERRIDABLE_VALIDATION_CODES:
        raise ValueError(
            f"Validation '{cleaned_code}' cannot be overridden; the underlying data must be fixed."
        )
    _scoped_engagement(session, tenant_id=tenant_id, engagement_id=engagement_id)
    state = _state_record(session, tenant_id=tenant_id, engagement_id=engagement_id)
    notes_json = dict(state.notes_json or {})
    overrides = dict(notes_json.get("validation_overrides", {}))
    now = datetime.now(UTC).isoformat()
    overrides[cleaned_code] = {
        "check_id": cleaned_code,
        "status": "OVERRIDDEN",
        "override_reason": cleaned_reason,
        "overridden_by": str(actor_id),
        "overridden_at": now,
    }
    notes_json["validation_overrides"] = overrides
    state.notes_json = notes_json
    state.updated_by = actor_id
    session.add(
        EngagementWorkflowEvent(
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            action="VALIDATION_OVERRIDE",
            actor_id=actor_id,
            comment=f"{cleaned_code}: {cleaned_reason}",
        )
    )
    session.commit()
    return build_engagement_state(session, tenant_id=tenant_id, engagement_id=engagement_id)


def _require_note_ready_for_approval(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
    note_number: int,
) -> None:
    canonical_state = build_engagement_state(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )
    note_key = f"note_{note_number}"
    if not canonical_state.get("applicability", {}).get(note_key):
        raise ValueError(f"Note {note_number} is not applicable and cannot be approved.")
    blockers = _note_approval_blockers(canonical_state, note_number)
    if blockers:
        details = _note_approval_blocker_details(canonical_state, note_number, blockers)
        raise ValueError(
            f"Note {note_number} cannot be approved until validation blockers are resolved: "
            f"{' '.join(details[:10])}"
        )


def _note_approval_blockers(canonical_state: dict, note_number: int) -> list[str]:
    note_key = f"note_{note_number}"
    note = canonical_state.get("notes", {}).get(note_key, {})
    blockers: list[str] = []
    blockers.extend(str(field) for field in note.get("missing_manual_fields", []))
    blockers.extend(
        str(error.get("code"))
        for error in note.get("validation_errors", [])
        if isinstance(error, dict) and error.get("code")
    )
    note_prefix = f"NOTE_{note_number}_"
    blockers.extend(
        str(blocker.get("code"))
        for blocker in canonical_state.get("validations", {}).get("hard_blockers", [])
        if isinstance(blocker, dict) and str(blocker.get("code", "")).startswith(note_prefix)
    )
    return sorted(set(blockers))


def _note_approval_blocker_details(
    canonical_state: dict,
    note_number: int,
    blocker_codes: list[str],
) -> list[str]:
    note_key = f"note_{note_number}"
    note = canonical_state.get("notes", {}).get(note_key, {})
    messages = {
        str(field): f"{str(field).replace('_', ' ').capitalize()} is required."
        for field in note.get("missing_manual_fields", [])
    }
    for error in note.get("validation_errors", []):
        if isinstance(error, dict) and error.get("code") and error.get("message"):
            messages[str(error["code"])] = str(error["message"])
    note_prefix = f"NOTE_{note_number}_"
    for blocker in canonical_state.get("validations", {}).get("hard_blockers", []):
        if not isinstance(blocker, dict):
            continue
        code = str(blocker.get("code", ""))
        if code.startswith(note_prefix) and blocker.get("message"):
            messages[code] = str(blocker["message"])
    return [
        f"{messages[code].rstrip()} [{code}]" if code in messages else code
        for code in blocker_codes
    ]


def _normalise_validation_code(blocker_code: str) -> str:
    cleaned = blocker_code.strip().upper()
    if not cleaned or any(character in cleaned for character in {"/", "\\", "."}):
        raise ValueError("Validation blocker code must be a non-empty path-safe value.")
    return cleaned


def update_note_review_status(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
    note_number: int,
    actor_id: UUID,
    status_value: str,
    comment: str | None = None,
    section_key: str | None = None,
) -> dict:
    if note_number < 1 or note_number > 30:
        raise ValueError("Note number must be between 1 and 30.")
    if status_value not in NOTE_REVIEW_STATUSES:
        raise ValueError("Unsupported note review status.")
    _scoped_engagement(session, tenant_id=tenant_id, engagement_id=engagement_id)
    state = _state_record(session, tenant_id=tenant_id, engagement_id=engagement_id)
    if status_value == "APPROVED":
        _require_note_ready_for_approval(
            session,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            note_number=note_number,
        )
    notes_json = dict(state.notes_json or {})
    review = dict(notes_json.get("review", {}))
    note_key = f"note_{note_number}"
    current = dict(review.get(note_key, {}))
    now = datetime.now(UTC).isoformat()
    if section_key is None:
        _apply_review_status(current, status_value, actor_id=actor_id, now=now, comment=comment)
    else:
        section_key = _normalise_review_section_key(section_key)
        sections = dict(current.get("sections", {}))
        section = dict(sections.get(section_key, {}))
        section["section_key"] = section_key
        _apply_review_status(section, status_value, actor_id=actor_id, now=now, comment=comment)
        sections[section_key] = section
        current["sections"] = sections
    review[note_key] = current
    notes_json["review"] = review
    state.notes_json = notes_json
    state.updated_by = actor_id
    if status_value != "DRAFT":
        # NOTE_DRAFT/SECTION_DRAFT are not valid workflow-event actions in the
        # canonical engagement-state schema; DRAFT is the implicit baseline.
        session.add(
            EngagementWorkflowEvent(
                tenant_id=tenant_id,
                engagement_id=engagement_id,
                action=f"{'SECTION' if section_key else 'NOTE'}_{status_value}",
                actor_id=actor_id,
                comment=_review_workflow_comment(note_number, section_key, comment),
            )
        )
    session.commit()
    return build_engagement_state(session, tenant_id=tenant_id, engagement_id=engagement_id)


def submit_ready_notes(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
    actor_id: UUID,
    comment: str | None = None,
) -> dict:
    canonical_state = build_engagement_state(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )
    state = _state_record(session, tenant_id=tenant_id, engagement_id=engagement_id)
    notes_json = dict(state.notes_json or {})
    review = dict(notes_json.get("review", {}))
    now = datetime.now(UTC).isoformat()
    submitted: list[int] = []
    for note_number in range(1, 31):
        note_key = f"note_{note_number}"
        if not canonical_state.get("applicability", {}).get(note_key):
            continue
        current = dict(review.get(note_key, {}))
        if current.get("status", "DRAFT") not in {"DRAFT", "CHANGES_REQUESTED"}:
            continue
        if _note_approval_blockers(canonical_state, note_number):
            continue
        _apply_review_status(
            current,
            "SUBMITTED",
            actor_id=actor_id,
            now=now,
            comment=comment,
        )
        review[note_key] = current
        submitted.append(note_number)
        session.add(
            EngagementWorkflowEvent(
                tenant_id=tenant_id,
                engagement_id=engagement_id,
                action="NOTE_SUBMITTED",
                actor_id=actor_id,
                comment=_review_workflow_comment(note_number, None, comment),
            )
        )
    if not submitted:
        raise ValueError(
            "No notes are ready to submit. Open the outstanding-information queue to "
            "resolve the remaining requirements."
        )
    notes_json["review"] = review
    state.notes_json = notes_json
    state.updated_by = actor_id
    session.commit()
    return build_engagement_state(session, tenant_id=tenant_id, engagement_id=engagement_id)


def _apply_review_status(
    target: dict,
    status_value: str,
    *,
    actor_id: UUID,
    now: str,
    comment: str | None,
) -> None:
    target["status"] = status_value
    target["updated_by"] = str(actor_id)
    target["updated_at"] = now
    if comment is not None:
        target["comment"] = comment
    if status_value == "SUBMITTED":
        target["submitted_by"] = str(actor_id)
        target["submitted_at"] = now
    if status_value == "APPROVED":
        target["approved_by"] = str(actor_id)
        target["approved_at"] = now
    if status_value == "CHANGES_REQUESTED":
        target["returned_by"] = str(actor_id)
        target["returned_at"] = now


def _normalise_review_section_key(section_key: str) -> str:
    cleaned = section_key.strip().lower().replace(" ", "_")
    if not cleaned or any(character in cleaned for character in {"/", "\\", "."}):
        raise ValueError("Section key must be a non-empty path-safe value.")
    return cleaned


def _review_workflow_comment(
    note_number: int,
    section_key: str | None,
    comment: str | None,
) -> str:
    target = f"Note {note_number}"
    if section_key:
        target = f"{target} section {section_key}"
    return f"{target}: {comment}" if comment else target


def upsert_engagement_state(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
    updated_by: UUID,
    comparative_source: str | None = None,
    comparative_balances: dict | None = None,
    rounding_basis: str | None = None,
    is_first_year: bool | None = None,
    is_msme: bool | None = None,
    as18_as28_exempt: bool | None = None,
    as22_deferred_tax_exemption_availed: bool | None = None,
    cash_flow_included: bool | None = None,
    cash_flow_decline_reason: str | None = None,
    cash_flow_statement: dict | None = None,
    nce_format_confirmed: bool | None = None,
    msme_exemptions_availed: list[str] | None = None,
    preparation_profile: dict | None = None,
    firm_templates: dict | None = None,
    basis_details: dict | None = None,
    note_1: dict | None = None,
    note_2: dict | None = None,
    schedules: dict | None = None,
) -> dict:
    engagement = _scoped_engagement(session, tenant_id=tenant_id, engagement_id=engagement_id)
    if engagement.status in {EngagementStatus.APPROVED, EngagementStatus.EXPORTED}:
        # Direct state changes invalidate the approval, consistent with the
        # import and classification write paths.
        engagement.status = EngagementStatus.DRAFT
        engagement.approved_by = None
        engagement.approved_at = None
    state = _state_record(session, tenant_id=tenant_id, engagement_id=engagement_id)
    previous_comparative_source = state.comparative_source
    if comparative_source is not None:
        state.comparative_source = comparative_source
    if rounding_basis is not None:
        state.rounding_basis = rounding_basis
    if is_first_year is not None:
        state.is_first_year = is_first_year
    if is_msme is not None:
        state.is_msme = is_msme
    if as18_as28_exempt is not None:
        state.as18_as28_exempt = as18_as28_exempt
    if as22_deferred_tax_exemption_availed is not None:
        state.as22_deferred_tax_exemption_availed = as22_deferred_tax_exemption_availed
    if cash_flow_included is not None:
        state.cash_flow_included = cash_flow_included

    notes_json = dict(state.notes_json or {})
    invalidated_notes: set[int] = set()
    clears_imported_comparatives = is_first_year is True or comparative_source in {
        "MANUAL_ENTRY",
        "NONE",
        "ZERO_FIRST_YEAR",
    }
    if clears_imported_comparatives:
        active_version = _active_comparative_version(
            session,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            notes_json=notes_json,
        )
        if active_version is not None:
            active_version.status = ComparativeVersionStatus.SUPERSEDED
        for key in (
            "comparative_facts",
            "comparative_source_complete",
            "comparative_source_status",
            "comparative_source_version_id",
        ):
            notes_json.pop(key, None)
        if is_first_year is True or comparative_source == "ZERO_FIRST_YEAR":
            notes_json.pop("comparative_balances", None)
            notes_json.pop("prior_engagement_source", None)
        elif comparative_source == "MANUAL_ENTRY" and previous_comparative_source != "MANUAL_ENTRY":
            notes_json.pop("comparative_balances", None)
        invalidated_notes.update(range(3, 31))
    if comparative_balances is not None:
        existing_balances = dict(notes_json.get("comparative_balances", {}))
        updated_balances = _normalised_comparative_balances(comparative_balances)
        if updated_balances != existing_balances:
            invalidated_notes.update(range(3, 31))
        notes_json["comparative_balances"] = updated_balances
    if cash_flow_decline_reason is not None:
        notes_json["cash_flow_decline_reason"] = cash_flow_decline_reason.strip()
    if cash_flow_statement is not None:
        notes_json["cash_flow_statement"] = _normalised_cash_flow_statement(
            cash_flow_statement,
        )
    if nce_format_confirmed is not None:
        notes_json["nce_format_confirmed"] = bool(nce_format_confirmed)
    if msme_exemptions_availed is not None:
        notes_json["msme_exemptions_availed"] = _normalised_msme_exemptions(msme_exemptions_availed)
    if preparation_profile is not None:
        existing_profile = dict(notes_json.get("preparation_profile", {}))
        updated_profile = _normalised_preparation_profile(preparation_profile)
        if updated_profile != existing_profile:
            invalidated_notes.update({1, 2, 3, 15, 19, 21, 22})
        notes_json["preparation_profile"] = updated_profile
    if firm_templates is not None:
        notes_json["firm_templates"] = _normalised_firm_templates(firm_templates)
    if basis_details is not None:
        notes_json["basis_details"] = _normalised_basis_details(basis_details)
    if note_1 is not None:
        existing_note_1 = dict(notes_json.get("note_1", {}))
        updated_note_1 = {**existing_note_1, **note_1}
        if updated_note_1 != existing_note_1:
            invalidated_notes.add(1)
        notes_json["note_1"] = updated_note_1
    if note_2 is not None:
        existing_note_2 = dict(notes_json.get("note_2", {}))
        updated_note_2 = {**existing_note_2, **note_2}
        if updated_note_2 != existing_note_2:
            invalidated_notes.add(2)
        notes_json["note_2"] = updated_note_2
    if schedules is not None:
        existing_schedules = dict(notes_json.get("schedules", {}))
        updated_schedules = {**existing_schedules, **schedules}
        for schedule_key, schedule_value in schedules.items():
            note_number = _note_key_number(str(schedule_key))
            if note_number is not None and existing_schedules.get(schedule_key) != schedule_value:
                invalidated_notes.add(note_number)
        notes_json["schedules"] = updated_schedules
    if invalidated_notes:
        invalidate_note_review_approvals(
            notes_json,
            note_numbers=invalidated_notes,
            actor_id=updated_by,
        )
    state.notes_json = notes_json
    state.updated_by = updated_by
    session.commit()
    return build_engagement_state(session, tenant_id=tenant_id, engagement_id=engagement_id)


def invalidate_note_review_approvals(
    notes_json: dict,
    *,
    note_numbers: set[int] | frozenset[int],
    actor_id: UUID,
) -> None:
    review = dict(notes_json.get("review", {}))
    now = datetime.now(UTC).isoformat()
    for note_number in sorted(note_numbers):
        note_key = f"note_{note_number}"
        current = dict(review.get(note_key, {}))
        if current.get("status") != "APPROVED":
            continue
        current["status"] = "DRAFT"
        current["updated_by"] = str(actor_id)
        current["updated_at"] = now
        current["comment"] = "Review approval invalidated because note content changed."
        current.pop("approved_by", None)
        current.pop("approved_at", None)
        sections = current.get("sections")
        if isinstance(sections, dict):
            updated_sections = dict(sections)
            for section_key, section in sections.items():
                if not isinstance(section, dict) or section.get("status") != "APPROVED":
                    continue
                reset_section = dict(section)
                reset_section["status"] = "DRAFT"
                reset_section["updated_by"] = str(actor_id)
                reset_section["updated_at"] = now
                reset_section["comment"] = (
                    "Review approval invalidated because note content changed."
                )
                reset_section.pop("approved_by", None)
                reset_section.pop("approved_at", None)
                updated_sections[section_key] = reset_section
            current["sections"] = updated_sections
        review[note_key] = current
    notes_json["review"] = review


def _note_key_number(value: str) -> int | None:
    if not value.startswith("note_"):
        return None
    suffix = value.removeprefix("note_")
    return int(suffix) if suffix.isdigit() else None


def build_engagement_state(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
) -> dict:
    engagement = _scoped_engagement(session, tenant_id=tenant_id, engagement_id=engagement_id)
    entity = _scoped_entity(session, tenant_id=tenant_id, entity_id=engagement.entity_id)
    state = _state_record(session, tenant_id=tenant_id, engagement_id=engagement_id)
    ingestions = list(
        session.scalars(
            select(RawIngestion)
            .where(
                RawIngestion.tenant_id == tenant_id,
                RawIngestion.engagement_id == engagement_id,
            )
            .order_by(RawIngestion.imported_at)
        )
    )
    latest_comparative_version = _active_comparative_version(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        notes_json=state.notes_json or {},
    )
    ledgers = list(
        session.scalars(
            select(NormalizedLedger)
            .where(
                NormalizedLedger.tenant_id == tenant_id,
                NormalizedLedger.engagement_id == engagement_id,
            )
            .order_by(NormalizedLedger.ledger_name)
        )
    )
    classifications = list(
        session.scalars(
            select(LedgerClassification)
            .where(
                LedgerClassification.tenant_id == tenant_id,
                LedgerClassification.engagement_id == engagement_id,
            )
            .order_by(LedgerClassification.ledger_name)
        )
    )
    latest_ingestion_id = ingestions[-1].ingestion_id if ingestions else None
    issues = (
        list(
            session.scalars(
                select(ImportIssueRecord)
                .where(
                    ImportIssueRecord.tenant_id == tenant_id,
                    ImportIssueRecord.engagement_id == engagement_id,
                    ImportIssueRecord.ingestion_id == latest_ingestion_id,
                )
                .order_by(ImportIssueRecord.created_at)
            )
        )
        if latest_ingestion_id is not None
        else []
    )
    receivable_bills = _bill_rows(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        direction="RECEIVABLE",
    )
    payable_bills = _bill_rows(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        direction="PAYABLE",
    )
    stock_summary = list(
        session.scalars(
            select(StockSummaryRecord)
            .where(
                StockSummaryRecord.tenant_id == tenant_id,
                StockSummaryRecord.engagement_id == engagement_id,
            )
            .order_by(StockSummaryRecord.item_name)
        )
    )
    zoho_asset_references = list(
        session.scalars(
            select(ZohoAssetReferenceRecord)
            .where(
                ZohoAssetReferenceRecord.tenant_id == tenant_id,
                ZohoAssetReferenceRecord.engagement_id == engagement_id,
            )
            .order_by(ZohoAssetReferenceRecord.asset_name)
        )
    )
    compliance = session.get(EngagementComplianceProfile, engagement_id)
    exports = list(
        session.scalars(
            select(GeneratedExport)
            .where(
                GeneratedExport.tenant_id == tenant_id,
                GeneratedExport.engagement_id == engagement_id,
            )
            .order_by(GeneratedExport.generated_at)
        )
    )
    workflow_events = list(
        session.scalars(
            select(EngagementWorkflowEvent)
            .where(
                EngagementWorkflowEvent.tenant_id == tenant_id,
                EngagementWorkflowEvent.engagement_id == engagement_id,
            )
            .order_by(EngagementWorkflowEvent.created_at, EngagementWorkflowEvent.event_id)
        )
    )
    notes = _notes_payload(
        entity,
        engagement,
        state,
        classifications,
        stock_summary=stock_summary,
        receivable_bills=receivable_bills,
        payable_bills=payable_bills,
        zoho_asset_references=zoho_asset_references,
    )
    statements = _statements_payload(
        notes,
        cash_flow_included=state.cash_flow_included,
        cash_flow_statement=(state.notes_json or {}).get("cash_flow_statement"),
        rounding_basis=state.rounding_basis,
    )
    _apply_comparative_face_facts(statements, state.notes_json or {})
    applicability = _applicability_payload(entity, state, classifications, notes)
    note_review = _note_review_payload(state, notes)
    raw_hard_blockers = _hard_blockers(
        classifications,
        notes,
        statements,
        compliance,
        state,
        statement_basis=engagement.statement_basis.value,
    )
    raw_hard_blockers.extend(_comparative_period_blockers(engagement, state))
    raw_hard_blockers = [_with_validation_remediation(blocker) for blocker in raw_hard_blockers]
    validation_overrides = _validation_overrides(state.notes_json or {})
    validation_checks = _validation_checks(raw_hard_blockers, validation_overrides)
    hard_blockers = _effective_hard_blockers(raw_hard_blockers, validation_overrides)
    final_blockers = _final_readiness_blockers(
        engagement_status=engagement.status.value,
        hard_blockers=hard_blockers,
        detail_blockers=_detail_completion_blockers(notes),
        classifications=classifications,
        compliance=compliance,
        applicability=applicability,
        note_review=note_review,
    )
    comparative_balances = _manual_comparative_balances(state.notes_json or {})
    review_findings = build_review_findings(
        {"notes": notes, "statements": statements},
        classifications,
    )
    framework_id = framework_for_constitution(entity.constitution)
    payload = {
        "meta": {
            "engagement_id": str(engagement.engagement_id),
            "entity_id": str(engagement.entity_id),
            "tenant_id": str(engagement.tenant_id),
            "status": engagement.status.value,
            "statement_basis": engagement.statement_basis.value,
            "prior_engagement_id": (
                str(engagement.prior_engagement_id) if engagement.prior_engagement_id else None
            ),
            "created_at": _iso(engagement.created_at),
            "updated_at": _iso(state.updated_at),
            "created_by": str(engagement.created_by),
            "assigned_processor_id": (
                str(engagement.assigned_processor_id) if engagement.assigned_processor_id else None
            ),
            "assigned_reviewer_id": (
                str(engagement.assigned_reviewer_id) if engagement.assigned_reviewer_id else None
            ),
            "approved_by": str(engagement.approved_by) if engagement.approved_by else None,
            "approved_at": _iso(engagement.approved_at),
            "schema_version": "1.0",
        },
        "workflow": [_workflow_event_payload(row) for row in workflow_events],
        "note_review": note_review,
        "entity": _entity_payload(entity, engagement, state, compliance),
        "period": {
            "start": engagement.period_start.isoformat(),
            "end": engagement.period_end.isoformat(),
        },
        "source_data": {
            "import_log": [_ingestion_payload(row) for row in ingestions],
            "trial_balance_summary": _trial_balance_summary_payload(ledgers, ingestions),
            "trial_balance": [
                _ledger_payload(row, comparative_balances=comparative_balances) for row in ledgers
            ],
            "stock_summary": [_stock_summary_payload(row) for row in stock_summary],
            "trade_payables_billwise": [_payable_bill_payload(row) for row in payable_bills],
            "trade_receivables_billwise": [
                _receivable_bill_payload(row) for row in receivable_bills
            ],
            "zoho_asset_references": [
                _zoho_asset_reference_payload(row) for row in zoho_asset_references
            ],
            "prior_engagement_source": _prior_engagement_source_payload(state),
            "comparative_source_version": _comparative_version_payload(
                latest_comparative_version,
                required_targets=applicable_comparative_targets(
                    session,
                    tenant_id=tenant_id,
                    engagement_id=engagement_id,
                ),
            ),
        },
        "classification": {
            "mappings": [_classification_payload(row) for row in classifications],
            "unclassified_balance": float(
                sum(
                    (
                        row.closing_balance
                        for row in classifications
                        if row.icai_note == "UNCLASSIFIED"
                    ),
                    Decimal("0.00"),
                )
            ),
        },
        "applicability": applicability,
        "notes": notes,
        "validations": {
            "hard_blockers": hard_blockers,
            "warnings": [_issue_payload(issue) for issue in issues if issue.severity == "WARNING"],
            "review_findings": review_findings,
            "import_issues": [_issue_payload(issue) for issue in issues],
            "checks": validation_checks,
            "override_policy": _validation_override_policy_payload(),
        },
        "statements": statements,
        "export": {
            "reporting_framework_id": framework_id,
            "supported_formats": _supported_export_formats(framework_id),
            "ready_for_draft": not any(blocker["severity"] == "ERROR" for blocker in hard_blockers),
            "ready_for_final": not final_blockers,
            "final_blockers": final_blockers,
            "exports": [_export_payload(row) for row in exports],
            "version_summary": _version_summary(exports),
        },
        "firm_templates": _firm_templates_payload(state.notes_json or {}),
        "basis_details": _normalised_basis_details(
            (state.notes_json or {}).get("basis_details", {})
        ),
    }
    # Staleness flags hash the canonical state; the "export" section is
    # excluded from that hash, so enriching it here is safe.
    payload["export"]["version_summary"] = _version_summary(exports, current_state=payload)
    return payload


def _state_record(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
) -> EngagementStateRecord:
    state = session.get(EngagementStateRecord, engagement_id)
    if state is not None:
        return state
    state = EngagementStateRecord(
        engagement_id=engagement_id,
        tenant_id=tenant_id,
        comparative_source="NONE",
        rounding_basis="FULL_RUPEES",
        is_first_year=False,
        is_msme=False,
        as18_as28_exempt=False,
        as22_deferred_tax_exemption_availed=False,
        cash_flow_included=False,
        notes_json={},
    )
    session.add(state)
    session.flush()
    return state


def _note_review_payload(state: EngagementStateRecord, notes: dict) -> dict:
    notes_json = state.notes_json or {}
    review = notes_json.get("review", {})
    if not isinstance(review, dict):
        review = {}
    payload: dict[str, dict] = {}
    for number in range(1, 31):
        note_key = f"note_{number}"
        stored = review.get(note_key, {})
        if not isinstance(stored, dict):
            stored = {}
        payload[note_key] = {
            "note_number": number,
            "title": notes.get(note_key, {}).get("title") or _default_note_title(number),
            "status": stored.get("status", "DRAFT"),
            "comment": stored.get("comment"),
            "submitted_by": stored.get("submitted_by"),
            "submitted_at": stored.get("submitted_at"),
            "approved_by": stored.get("approved_by"),
            "approved_at": stored.get("approved_at"),
            "returned_by": stored.get("returned_by"),
            "returned_at": stored.get("returned_at"),
            "updated_by": stored.get("updated_by"),
            "updated_at": stored.get("updated_at"),
            "sections": _note_review_sections_payload(stored.get("sections", {})),
        }
    return payload


def _note_review_sections_payload(sections: object) -> dict:
    if not isinstance(sections, dict):
        return {}
    payload = {}
    for section_key, raw_section in sections.items():
        if not isinstance(raw_section, dict):
            continue
        payload[str(section_key)] = {
            "section_key": raw_section.get("section_key", str(section_key)),
            "status": raw_section.get("status", "DRAFT"),
            "comment": raw_section.get("comment"),
            "submitted_by": raw_section.get("submitted_by"),
            "submitted_at": raw_section.get("submitted_at"),
            "approved_by": raw_section.get("approved_by"),
            "approved_at": raw_section.get("approved_at"),
            "returned_by": raw_section.get("returned_by"),
            "returned_at": raw_section.get("returned_at"),
            "updated_by": raw_section.get("updated_by"),
            "updated_at": raw_section.get("updated_at"),
        }
    return payload


def _default_note_title(number: int) -> str:
    if number == 1:
        return "Brief about the entity"
    if number == 2:
        return "Summary of significant accounting policies"
    return ""


def _notes_payload(
    entity: ClientEntity,
    engagement: Engagement,
    state: EngagementStateRecord,
    classifications: list[LedgerClassification],
    *,
    stock_summary: list[StockSummaryRecord],
    receivable_bills: list[BillOutstandingRecord],
    payable_bills: list[BillOutstandingRecord],
    zoho_asset_references: list[ZohoAssetReferenceRecord],
) -> dict:
    notes_json = state.notes_json or {}
    note_1 = {
        **DEFAULT_NOTE_1,
        "brief_about_entity": entity.name,
        "constitution_text": entity.constitution,
        "principal_activity": entity.nature_of_business or "",
        "address": entity.address or "",
        "pan": entity.pan,
        "reporting_period_text": (
            f"{engagement.period_start:%d/%m/%Y} to {engagement.period_end:%d/%m/%Y}"
        ),
        **notes_json.get("note_1", {}),
    }
    note_2 = {**_default_note_2(entity), **notes_json.get("note_2", {})}
    if state.is_msme:
        exemptions = _msme_exemptions_payload(state, notes_json)
        suffix = f" Exemptions/relaxations availed: {', '.join(exemptions)}." if exemptions else ""
        note_2["msme_disclosure"] = (
            "The entity is a Micro, Small and Medium Sized Entity as defined by ICAI "
            "and has complied with Accounting Standards insofar as they are applicable."
            f"{suffix}"
        )
    comparative_balances = _manual_comparative_balances(notes_json)
    statement_classifications = _statement_ready_classifications(classifications)
    schedules = build_note_schedules(
        [
            NoteScheduleInput(
                ledger_id=str(classification.ledger_id),
                ledger_name=classification.ledger_name,
                icai_note=classification.icai_note,
                icai_subclassification=classification.icai_subclassification,
                closing_balance=classification.closing_balance,
                requires_review=classification.requires_review,
                confirmed=classification.confirmed,
                previous_year_balance=_manual_comparative_balance_for(
                    ledger_id=str(classification.ledger_id),
                    ledger_name=classification.ledger_name,
                    comparative_balances=comparative_balances,
                ),
            )
            for classification in statement_classifications
        ],
        notes_json.get("schedules", {}),
        inventory_items=[
            InventorySourceInput(
                item_name=row.item_name,
                stock_group=row.stock_group,
                opening_value=row.opening_value,
                closing_value=row.closing_value,
            )
            for row in stock_summary
        ],
        receivable_bills=[
            ReceivableBillInput(
                party_name=row.party_name,
                bill_number=row.bill_number,
                outstanding_amount=row.outstanding_amount,
                ageing_bucket=row.ageing_bucket,
                is_secured=row.is_secured,
                is_doubtful=row.is_doubtful,
                bill_date=row.bill_date.isoformat() if row.bill_date else None,
                due_date=row.due_date.isoformat() if row.due_date else None,
            )
            for row in receivable_bills
        ],
        payable_bills=[
            PayableBillInput(
                party_name=row.party_name,
                bill_number=row.bill_number,
                outstanding_amount=row.outstanding_amount,
                ageing_bucket=row.ageing_bucket,
                is_msme=row.is_msme,
                bill_date=row.bill_date.isoformat() if row.bill_date else None,
                due_date=row.due_date.isoformat() if row.due_date else None,
            )
            for row in payable_bills
        ],
        asset_sources=[
            AssetSourceInput(
                asset_name=row.asset_name,
                asset_number=row.asset_number,
                purchase_price=row.purchase_price,
                current_value=row.current_value,
                purchase_date=row.purchase_date.isoformat() if row.purchase_date else None,
                depreciation_type=row.depreciation_type,
                asset_account_id=row.asset_account_id,
            )
            for row in zoho_asset_references
        ],
        period_start=engagement.period_start,
        period_end=engagement.period_end,
    )
    payload = {"note_1": note_1, "note_2": note_2}
    for number in range(3, 31):
        payload[f"note_{number}"] = schedules[f"note_{number}"]
    _apply_preparation_profile_to_notes(
        payload,
        _preparation_profile_payload(entity, notes_json),
    )
    _apply_comparative_note_facts(payload, notes_json)
    return payload


def _apply_comparative_note_facts(notes: dict, notes_json: dict) -> None:
    facts = notes_json.get("comparative_facts", {})
    if not isinstance(facts, dict):
        return
    for number in range(3, 31):
        value = facts.get(f"NOTE_{number}_TOTAL")
        if value is not None:
            notes[f"note_{number}"]["total_py"] = _decimal_text(_decimal_value(value))


def _apply_comparative_face_facts(statements: dict, notes_json: dict) -> None:
    facts = notes_json.get("comparative_facts", {})
    if not isinstance(facts, dict):
        return
    balance_sheet = statements.get("balance_sheet", {})
    profit_and_loss = statements.get("profit_and_loss", {})
    mapping = {
        "BS_TOTAL_ASSETS": (balance_sheet, "total_assets_py"),
        "BS_TOTAL_OWNERS_FUNDS_AND_LIABILITIES": (
            balance_sheet,
            "total_owners_funds_and_liabilities_py",
        ),
        "PNL_REVENUE_FROM_OPERATIONS": (profit_and_loss, "revenue_from_operations_py"),
        "PNL_OTHER_INCOME": (profit_and_loss, "other_income_py"),
        "PNL_TOTAL_INCOME": (profit_and_loss, "total_income_py"),
        "PNL_TOTAL_EXPENSES": (profit_and_loss, "total_expenses_py"),
        "PNL_PROFIT_BEFORE_TAX": (profit_and_loss, "profit_before_tax_py"),
        "PNL_TAX_EXPENSE": (profit_and_loss, "tax_expense_py"),
        "PNL_PROFIT_FOR_YEAR": (profit_and_loss, "profit_loss_for_year_py"),
    }
    for key, (section, target) in mapping.items():
        if key in facts:
            section[target] = _decimal_text(_decimal_value(facts[key]))


def _default_note_2(entity: ClientEntity) -> dict:
    note_2 = dict(DEFAULT_NOTE_2)
    if entity.constitution in {"LLP", "LIMITED_LIABILITY_PARTNERSHIP"}:
        note_2["basis_of_preparation"] = (
            "Prepared on historical cost basis in accordance with the applicable "
            "accounting standards and ICAI guidance for financial statements of LLPs."
        )
    return note_2


def _applicability_payload(
    entity: ClientEntity,
    state: EngagementStateRecord,
    classifications: list[LedgerClassification],
    notes: dict,
) -> dict:
    notes_json = state.notes_json or {}
    disclosure_triggers = _disclosure_triggers(notes_json.get("schedules", {}))
    visible_notes = {1, 2}
    for classification in _statement_ready_classifications(classifications):
        note_number = _note_number(classification.icai_note)
        if note_number is not None:
            visible_notes.add(note_number)
    applicability = build_note_applicability(
        NoteApplicabilityContext(
            is_msme=state.is_msme,
            as18_as28_exempt=state.as18_as28_exempt,
            as22_deferred_tax_exemption_availed=state.as22_deferred_tax_exemption_availed,
            additional_disclosures=frozenset(disclosure_triggers),
        )
    )
    payload: dict[str, bool] = {}
    for number, definition in applicability.by_number.items():
        payload[f"note_{number}"] = definition.visible or number in visible_notes
    for number in range(3, 31):
        note = notes.get(f"note_{number}", {})
        if note.get("visible") is True:
            payload[f"note_{number}"] = True
        elif note.get("visible") is False and not note.get("rows"):
            payload[f"note_{number}"] = False
    if state.is_msme and state.as22_deferred_tax_exemption_availed:
        payload["note_6"] = False
    payload["cash_flow"] = state.cash_flow_included
    payload["partners_remuneration_pnl"] = terminology_for_constitution(
        entity.constitution
    ).partners_remuneration_applicable
    payload["deferred_tax_pnl"] = payload.get("note_6", False)
    return payload


def _disclosure_triggers(schedules: dict) -> frozenset[DisclosureTrigger]:
    triggers: set[DisclosureTrigger] = set()
    note_27 = schedules.get("note_27", {})
    if _manual_disclosure_applicable(note_27.get("contingent_liabilities_details")):
        triggers.add(DisclosureTrigger.CONTINGENCIES)
    note_28 = schedules.get("note_28", {})
    if _manual_disclosure_applicable(note_28.get("related_party_details")):
        triggers.add(DisclosureTrigger.RELATED_PARTIES)
    note_29 = schedules.get("note_29", {})
    if _manual_disclosure_applicable(note_29.get("events_after_reporting_period")):
        triggers.add(DisclosureTrigger.EVENTS_AFTER_REPORTING_PERIOD)
    note_30 = schedules.get("note_30", {})
    if _manual_disclosure_applicable(note_30.get("segment_information")):
        triggers.add(DisclosureTrigger.SEGMENTS)
    return frozenset(triggers)


def _manual_disclosure_applicable(value: object) -> bool:
    return isinstance(value, dict) and bool(value.get("applicable"))


PARTNERSHIP_CONSTITUTIONS = {"PARTNERSHIP_REGISTERED", "PARTNERSHIP_UNREGISTERED"}
OWNERSHIP_MODELS = {"PROPRIETOR", "PARTNERS", "KARTA", "TRUSTEES", "MEMBERS", "OWNERS"}
PREPARATION_OPERATION_KEYS = (
    "sells_goods",
    "provides_services",
    "has_inventory",
    "manufactures_goods",
)


def _optional_bool(value: object) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalised = value.strip().lower()
        if normalised in {"true", "1", "yes", "y", "on"}:
            return True
        if normalised in {"false", "0", "no", "n", "off"}:
            return False
    return None


def _normalised_preparation_profile(profile: dict) -> dict:
    operations = profile.get("operations", {})
    if not isinstance(operations, dict):
        operations = {}
    normalised_operations = {}
    for key in PREPARATION_OPERATION_KEYS:
        if key in operations:
            parsed_value = _optional_bool(operations[key])
            if parsed_value is not None:
                normalised_operations[key] = parsed_value
    ownership = profile.get("ownership", {})
    if not isinstance(ownership, dict):
        ownership = {}
    normalised_ownership = {}
    model = ownership.get("model")
    if model is not None:
        model_value = str(model).strip().upper()
        if model_value in OWNERSHIP_MODELS:
            normalised_ownership["model"] = model_value
    if "has_current_accounts" in ownership:
        parsed_value = _optional_bool(ownership["has_current_accounts"])
        if parsed_value is not None:
            normalised_ownership["has_current_accounts"] = parsed_value
    return {
        "operations": normalised_operations,
        "ownership": normalised_ownership,
    }


def _normalised_firm_templates(raw_templates: object) -> dict:
    if not isinstance(raw_templates, dict):
        return {}
    allowed = (
        "accounting_policies",
        "note_wording",
        "report_format",
        "footer_signature_block",
        "rounding",
        "terminology",
        "grouping_preferences",
    )
    return {
        key: str(raw_templates.get(key, "") or "").strip()
        for key in allowed
        if str(raw_templates.get(key, "") or "").strip()
    }


def _firm_templates_payload(notes_json: dict) -> dict:
    return _normalised_firm_templates(notes_json.get("firm_templates", {}))


def _normalised_basis_details(raw_details: object) -> dict:
    if not isinstance(raw_details, dict):
        return {}
    result: dict[str, dict] = {}
    actual = raw_details.get("actual")
    if isinstance(actual, dict):
        result["actual"] = {
            "balances_finalised": bool(actual.get("balances_finalised", False)),
            "reconciliation_reference": str(
                actual.get("reconciliation_reference", "") or ""
            ).strip(),
        }
    provisional = raw_details.get("provisional")
    if isinstance(provisional, dict):
        status = str(provisional.get("adjustment_status", "NONE") or "NONE").upper()
        result["provisional"] = {
            "adjustment_status": status if status in {"NONE", "OUTSTANDING"} else "NONE",
            "outstanding_adjustments": _normalised_evidence_items(
                provisional.get("outstanding_adjustments")
            ),
            "limitation_statement": str(provisional.get("limitation_statement", "") or "").strip(),
        }
    projected = raw_details.get("projected")
    if isinstance(projected, dict):
        result["projected"] = {
            "projection_horizon": str(projected.get("projection_horizon", "") or "").strip(),
            "methodology": str(projected.get("methodology", "") or "").strip(),
            "assumptions": _normalised_evidence_items(projected.get("assumptions")),
            "limitation_statement": str(projected.get("limitation_statement", "") or "").strip(),
        }
    return result


def _normalised_evidence_items(raw_items: object) -> list[str]:
    if not isinstance(raw_items, list):
        return []
    return [item for value in raw_items if (item := str(value or "").strip())]


def _preparation_profile_payload(entity: ClientEntity, notes_json: dict) -> dict:
    stored = _normalised_preparation_profile(notes_json.get("preparation_profile", {}))
    ownership = dict(stored.get("ownership", {}))
    operations = dict(stored.get("operations", {}))
    if "model" not in ownership:
        ownership["model"] = _default_ownership_model(entity.constitution)
    if "has_current_accounts" not in ownership:
        ownership["has_current_accounts"] = entity.constitution in PARTNERSHIP_CONSTITUTIONS
    required_questions = _preparation_profile_required_questions(notes_json)
    return {
        "ownership": ownership,
        "operations": operations,
        "required_questions": required_questions,
        "complete": not required_questions,
    }


def _preparation_profile_required_questions(notes_json: dict) -> list[str]:
    stored = _normalised_preparation_profile(notes_json.get("preparation_profile", {}))
    operations = dict(stored.get("operations", {}))
    return [key for key in PREPARATION_OPERATION_KEYS if key not in operations]


def _default_ownership_model(constitution: str) -> str:
    if constitution == "PROPRIETORSHIP":
        return "PROPRIETOR"
    if constitution in PARTNERSHIP_CONSTITUTIONS:
        return "PARTNERS"
    if constitution == "HUF":
        return "KARTA"
    if constitution in {"TRUST_REGISTERED", "TRUST_UNREGISTERED"}:
        return "TRUSTEES"
    if constitution in {"SOCIETY_REGISTERED", "AOP", "BOI"}:
        return "MEMBERS"
    return "OWNERS"


def _apply_preparation_profile_to_notes(notes: dict, profile: dict) -> None:
    ownership = profile.get("ownership", {})
    operations = profile.get("operations", {})
    note_3 = notes["note_3"]
    model = ownership.get("model", "OWNERS")
    note_3["ownership_model"] = model
    note_3["title"] = _note_3_title(model, bool(ownership.get("has_current_accounts")))
    note_3["note_3a"]["label"] = _note_3a_label(model)
    note_3["note_3b"]["visible"] = bool(ownership.get("has_current_accounts"))
    if not note_3["note_3b"]["visible"] and not note_3["note_3b"].get("partners"):
        note_3["note_3b"]["hidden_reason"] = "Current account schedule is not applicable."

    if operations.get("has_inventory") is True:
        notes["note_15"]["visible"] = True
        notes["note_15"].pop("hidden_reason", None)
        notes["note_22"]["visible"] = True
        notes["note_22"].pop("hidden_reason", None)
    elif operations.get("has_inventory") is False and _decimal_note_total(notes["note_15"]) == 0:
        notes["note_15"]["visible"] = False
        notes["note_15"]["hidden_reason"] = "User confirmed that inventory is not applicable."
    if operations.get("has_inventory") is False and _decimal_note_total(notes["note_22"]) == 0:
        notes["note_22"]["visible"] = False
        notes["note_22"]["hidden_reason"] = (
            "User confirmed that inventory movements are not applicable."
        )
    if (
        operations.get("sells_goods") is False
        and operations.get("manufactures_goods") is False
        and _decimal_note_total(notes["note_21"]) == 0
    ):
        notes["note_21"]["visible"] = False
        notes["note_21"]["hidden_reason"] = (
            "User confirmed that goods/material purchase schedules are not applicable."
        )
    notes["note_19"]["line_item_applicability"] = {
        "sale_of_products": operations.get("sells_goods"),
        "sale_of_services": operations.get("provides_services"),
    }


def _note_3_title(model: str, has_current_accounts: bool) -> str:
    if model == "PROPRIETOR":
        return "Proprietor's Capital Account"
    if model == "PARTNERS":
        suffix = " and Current Accounts" if has_current_accounts else ""
        return f"Partners' Capital{suffix}"
    if model == "KARTA":
        return "HUF Capital Account"
    if model == "TRUSTEES":
        return "Trust Corpus / Capital Fund"
    if model == "MEMBERS":
        return "Members' Funds"
    return "Owners' Capital Account"


def _note_3a_label(model: str) -> str:
    return {
        "PROPRIETOR": "Proprietor's Capital Account",
        "PARTNERS": "Partners' Capital Account",
        "KARTA": "HUF Capital Account",
        "TRUSTEES": "Trust Corpus / Capital Fund",
        "MEMBERS": "Members' Funds",
    }.get(model, "Owners' Capital Account")


def _decimal_note_total(note: dict) -> Decimal:
    return Decimal(str(note.get("total_cy") or 0)).copy_abs()


def _statement_ready_classifications(
    classifications: list[LedgerClassification],
) -> list[LedgerClassification]:
    return [
        classification
        for classification in classifications
        if classification.icai_note != "UNCLASSIFIED"
    ]


def _entity_payload(
    entity: ClientEntity,
    engagement: Engagement,
    state: EngagementStateRecord,
    compliance: EngagementComplianceProfile | None,
) -> dict:
    comparative_start, comparative_end = _display_comparative_period(engagement)
    special_format_required = requires_special_format_confirmation(entity.constitution)
    return {
        "name": entity.name,
        "trade_name": None,
        "address": entity.address or "",
        "pan": entity.pan,
        "constitution": entity.constitution,
        "special_format_required": special_format_required,
        "nce_format_confirmed": bool((state.notes_json or {}).get("nce_format_confirmed", False)),
        "nature_of_business": entity.nature_of_business or "",
        "preparation_profile": _preparation_profile_payload(entity, state.notes_json or {}),
        "registration_details": {
            "gst_number": None,
            "partnership_deed_date": None,
            "trust_registration_number": None,
            "society_registration_number": None,
            "other": None,
        },
        "reporting_period": {
            "start": engagement.period_start.isoformat(),
            "end": engagement.period_end.isoformat(),
            "is_first_year": state.is_first_year,
            "is_short_period": validate_reporting_period(
                engagement.period_start,
                engagement.period_end,
            ).is_short_period,
        },
        "comparative_period": {
            "start": comparative_start.isoformat() if comparative_start else None,
            "end": comparative_end.isoformat() if comparative_end else None,
            "source": state.comparative_source,
            "review_status": (state.notes_json or {}).get("comparative_source_status"),
        },
        "rounding_basis": state.rounding_basis,
        "rounding_display_label": _rounding_label(state.rounding_basis),
        "msme_determination": {
            "is_msme": state.is_msme,
            "criteria_answers": {},
            "as18_as28_exempt": state.as18_as28_exempt,
            "as22_deferred_tax_availed": state.as22_deferred_tax_exemption_availed,
            "exemptions_availed": _msme_exemptions_payload(state, state.notes_json or {}),
        },
        "cash_flow_included": state.cash_flow_included,
        "cash_flow_decline_reason": (state.notes_json or {}).get("cash_flow_decline_reason"),
        "signatories": [] if compliance is None else [_signatory_payload(compliance)],
        "ca_details": {} if compliance is None else _ca_payload(compliance),
    }


def _display_comparative_period(engagement: Engagement) -> tuple[date | None, date | None]:
    try:
        period = expected_comparative_period(_engagement_source_context(engagement))
    except AnalysisError:
        return None, None
    return period.start, period.end


def _engagement_source_context(engagement: Engagement) -> EngagementContext:
    return EngagementContext(
        period_start=engagement.period_start,
        period_end=engagement.period_end,
        comparative_period_start=engagement.comparative_period_start,
        comparative_period_end=engagement.comparative_period_end,
        entity_name="Engagement entity",
    )


def _comparative_period_blockers(
    engagement: Engagement,
    state: EngagementStateRecord,
) -> list[dict]:
    if state.is_first_year:
        return []
    try:
        expected_comparative_period(_engagement_source_context(engagement))
    except AnalysisError as exc:
        return [
            {
                "code": exc.code,
                "severity": "ERROR",
                "message": exc.message,
            }
        ]
    return []


def _hard_blockers(
    classifications: list[LedgerClassification],
    notes: dict,
    statements: dict,
    compliance: EngagementComplianceProfile | None,
    state: EngagementStateRecord,
    *,
    statement_basis: str,
) -> list[dict]:
    blockers: list[dict] = []
    blockers.extend(_setup_state_blockers(state, statements))
    blockers.extend(_basis_details_blockers(statement_basis, state.notes_json or {}))
    blockers.extend(_comparative_source_blockers(state, classifications))
    blockers.extend(_rounding_basis_blockers(state, notes))
    if not classifications:
        blockers.append(
            {
                "code": "NO_CLASSIFICATIONS",
                "severity": "ERROR",
                "message": "No classifications are available.",
            }
        )
    difference = sum((row.closing_balance for row in classifications), Decimal("0.00"))
    if classifications and difference != Decimal("0.00"):
        blockers.append(
            {
                "code": "TRIAL_BALANCE_NOT_TALLY",
                "severity": "ERROR",
                "message": f"Classified trial balance differs by {difference:.2f}.",
            }
        )
    if any(row.icai_note == "UNCLASSIFIED" for row in classifications):
        blockers.append(
            {
                "code": "UNCLASSIFIED_LEDGERS",
                "severity": "ERROR",
                "message": "Unclassified ledgers remain.",
            }
        )
    if not notes["note_1"]["principal_activity"]:
        blockers.append(
            {
                "code": "NOTE_1_ACTIVITY_REQUIRED",
                "severity": "ERROR",
                "message": "Note 1 principal activity is required.",
            }
        )
    if not notes["note_2"]["basis_of_preparation"]:
        blockers.append(
            {
                "code": "NOTE_2_BASIS_REQUIRED",
                "severity": "ERROR",
                "message": "Note 2 basis of preparation is required.",
            }
        )
    required_profile_questions = _preparation_profile_required_questions(state.notes_json or {})
    if required_profile_questions:
        blockers.append(
            {
                "code": "PREPARATION_PROFILE_REQUIRED",
                "severity": "ERROR",
                "message": (
                    "Entity operation profile is incomplete. Answer required preparation "
                    f"questions: {', '.join(str(item) for item in required_profile_questions)}."
                ),
            }
        )
    for number in range(3, 31):
        note = notes.get(f"note_{number}", {})
        for validation_error in note.get("validation_errors", []):
            if _is_detail_completion_code(str(validation_error.get("code", ""))):
                continue
            blockers.append(
                {
                    "code": validation_error["code"],
                    "severity": "ERROR",
                    "message": validation_error["message"],
                }
            )
    blockers.extend(_cross_note_inventory_blockers(notes))
    blockers.extend(_cross_note_depreciation_blockers(notes))
    balance_difference = _decimal_value(
        statements.get("balance_sheet", {}).get("balance_difference_cy"),
    )
    if abs(balance_difference) > Decimal("0.01"):
        blockers.append(
            {
                "code": "BALANCE_SHEET_NOT_BALANCED",
                "severity": "ERROR",
                "message": (
                    "Prepared balance sheet totals do not balance; difference is "
                    f"{balance_difference:.2f}."
                ),
            }
        )
    return blockers


def _basis_details_blockers(statement_basis: str, notes_json: dict) -> list[dict]:
    details = _normalised_basis_details(notes_json.get("basis_details", {}))
    basis = statement_basis.upper()
    if basis == "ACTUAL":
        if details.get("actual", {}).get("balances_finalised") is True:
            return []
        return [
            {
                "code": "ACTUAL_BALANCES_FINALISATION_REQUIRED",
                "severity": "ERROR",
                "message": (
                    "Confirm that all year-end entries are posted and the reporting-period "
                    "trial balance is final."
                ),
            }
        ]
    if basis == "PROVISIONAL":
        provisional = details.get("provisional", {})
        blockers: list[dict] = []
        if not provisional.get("limitation_statement"):
            blockers.append(
                {
                    "code": "PROVISIONAL_LIMITATION_REQUIRED",
                    "severity": "ERROR",
                    "message": "Provisional statements require the limitation shown to readers.",
                }
            )
        if provisional.get("adjustment_status") == "OUTSTANDING" and not provisional.get(
            "outstanding_adjustments"
        ):
            blockers.append(
                {
                    "code": "PROVISIONAL_ADJUSTMENTS_REQUIRED",
                    "severity": "ERROR",
                    "message": (
                        "List each outstanding year-end adjustment for provisional statements."
                    ),
                }
            )
        return blockers
    projected = details.get("projected", {})
    requirements = {
        "projection_horizon": "Projection period is required.",
        "methodology": "Projection methodology is required.",
        "assumptions": "At least one projection assumption is required.",
        "limitation_statement": "Projected statements require the limitation shown to readers.",
    }
    return [
        {
            "code": f"PROJECTED_{field.upper()}_REQUIRED",
            "severity": "ERROR",
            "message": message,
        }
        for field, message in requirements.items()
        if not projected.get(field)
    ]


def _detail_completion_blockers(notes: dict) -> list[dict]:
    blockers = _note_2_policy_blockers(notes)
    for number in range(3, 31):
        note = notes.get(f"note_{number}", {})
        for field_name in note.get("missing_manual_fields", []):
            blockers.append(
                {
                    "code": _manual_field_blocker_code(number, field_name),
                    "severity": "ERROR",
                    "message": (
                        f"Note {number} requires manual field '{field_name}' before final export."
                    ),
                }
            )
        for validation_error in note.get("validation_errors", []):
            code = str(validation_error.get("code", ""))
            if _is_detail_completion_code(code):
                blockers.append(
                    {
                        "code": code,
                        "severity": "ERROR",
                        "message": str(validation_error.get("message", "")),
                    }
                )
    return blockers


def _is_detail_completion_code(code: str) -> bool:
    return code.endswith("_SCHEDULE_REQUIRED")


def _note_2_policy_blockers(notes: dict) -> list[dict]:
    note_2 = notes.get("note_2", {})
    policy_requirements = {
        "use_of_estimates": (
            True,
            "NOTE_2_USE_OF_ESTIMATES_POLICY_REQUIRED",
            "Note 2 use of estimates policy is required.",
        ),
        "revenue_recognition": (
            _decimal_value(notes.get("note_19", {}).get("total_cy")) != Decimal("0.00"),
            "NOTE_2_REVENUE_RECOGNITION_POLICY_REQUIRED",
            "Note 2 revenue recognition policy is required when revenue is present.",
        ),
        "inventory_policy": (
            _decimal_value(notes.get("note_15", {}).get("inventory_breakup", {}).get("total_cy"))
            != Decimal("0.00")
            or _decimal_value(notes.get("note_22", {}).get("change_in_inventory_cy"))
            != Decimal("0.00"),
            "NOTE_2_INVENTORY_POLICY_REQUIRED",
            "Note 2 inventory policy is required when inventory notes are present.",
        ),
        "ppe_policy": (
            _note_11_net_block(notes.get("note_11", {})) != Decimal("0.00")
            or _decimal_value(notes.get("note_11", {}).get("total_cy")) != Decimal("0.00"),
            "NOTE_2_PPE_POLICY_REQUIRED",
            "Note 2 property, plant and equipment policy is required when Note 11 is present.",
        ),
        "depreciation_policy": (
            _decimal_value(notes.get("note_25", {}).get("total_cy")) != Decimal("0.00"),
            "NOTE_2_DEPRECIATION_POLICY_REQUIRED",
            "Note 2 depreciation policy is required when depreciation expense is present.",
        ),
        "investments_policy": (
            _abs_note_total(notes.get("note_12", {})) != Decimal("0.00"),
            "NOTE_2_INVESTMENTS_POLICY_REQUIRED",
            "Note 2 investments policy is required when investments are present.",
        ),
        "employee_benefits_policy": (
            _abs_note_total(notes.get("note_23", {})) != Decimal("0.00"),
            "NOTE_2_EMPLOYEE_BENEFITS_POLICY_REQUIRED",
            "Note 2 employee benefits policy is required when employee costs are present.",
        ),
        "borrowing_costs_policy": (
            _note_5_has_borrowings(notes.get("note_5", {}))
            or _abs_note_total(notes.get("note_24", {})) != Decimal("0.00"),
            "NOTE_2_BORROWING_COSTS_POLICY_REQUIRED",
            (
                "Note 2 borrowing costs policy is required when borrowings or finance "
                "costs are present."
            ),
        ),
        "foreign_currency_policy": (
            _note_24_category_amount(notes.get("note_24", {}), "foreign_exchange_finance_cost")
            != Decimal("0.00")
            or _note_26_category_amount(notes.get("note_26", {}), "foreign_exchange_loss")
            != Decimal("0.00"),
            "NOTE_2_FOREIGN_CURRENCY_POLICY_REQUIRED",
            "Note 2 foreign currency policy is required when foreign exchange items are present.",
        ),
        "tax_policy": (
            True,
            "NOTE_2_TAX_POLICY_REQUIRED",
            "Note 2 taxes on income policy is required.",
        ),
        "provisions_policy": (
            True,
            "NOTE_2_PROVISIONS_POLICY_REQUIRED",
            "Note 2 provisions and contingencies policy is required.",
        ),
        "related_party_policy": (
            _manual_disclosure_applicable(
                notes.get("note_28", {}).get("related_party_details"),
            ),
            "NOTE_2_RELATED_PARTY_POLICY_REQUIRED",
            "Note 2 related-party policy is required when related-party disclosures apply.",
        ),
        "leases_policy": (
            _note_5_has_finance_lease(notes.get("note_5", {}))
            or _note_24_category_amount(notes.get("note_24", {}), "finance_lease_interest")
            != Decimal("0.00")
            or _note_11_has_leased_assets(notes.get("note_11", {})),
            "NOTE_2_LEASES_POLICY_REQUIRED",
            "Note 2 leases policy is required when lease balances or lease costs are present.",
        ),
    }
    blockers = []
    for policy_key, (is_required, code, message) in policy_requirements.items():
        if is_required and not str(note_2.get(policy_key) or "").strip():
            blockers.append({"code": code, "severity": "ERROR", "message": message})
    return blockers


def _note_5_has_borrowings(note_5: dict) -> bool:
    return any(isinstance(row, dict) for row in note_5.get("borrowings", []))


def _note_5_has_finance_lease(note_5: dict) -> bool:
    return any(
        isinstance(row, dict) and row.get("borrowing_kind") == "finance_lease_obligation"
        for row in note_5.get("borrowings", [])
    )


def _note_11_has_leased_assets(note_11: dict) -> bool:
    return _asset_section_has_leased_assets(note_11.get("tangible_assets", {})) or (
        _asset_section_has_leased_assets(note_11.get("intangible_assets", {}))
    )


def _asset_section_has_leased_assets(section: object) -> bool:
    if not isinstance(section, dict):
        return False
    return any(
        isinstance(block, dict) and bool(block.get("has_leased_assets"))
        for asset_class, block in section.items()
        if asset_class != "total"
    )


def _note_24_category_amount(note_24: dict, category: str) -> Decimal:
    return _decimal_value(note_24.get("categories", {}).get(category))


def _note_26_category_amount(note_26: dict, category: str) -> Decimal:
    return _decimal_value(note_26.get("categories", {}).get(category))


def _note_11_net_block(note_11: dict) -> Decimal:
    return (
        _decimal_value(note_11.get("tangible_assets", {}).get("total", {}).get("net_block_cy"))
        + _decimal_value(note_11.get("intangible_assets", {}).get("total", {}).get("net_block_cy"))
        + _decimal_value(note_11.get("cwip", {}).get("closing_cy"))
        + _decimal_value(note_11.get("intangible_assets_under_development", {}).get("closing_cy"))
    )


def _validation_overrides(notes_json: dict) -> dict[str, dict]:
    raw_overrides = notes_json.get("validation_overrides", {})
    if not isinstance(raw_overrides, dict):
        return {}
    overrides: dict[str, dict] = {}
    for raw_code, raw_override in raw_overrides.items():
        if not isinstance(raw_override, dict):
            continue
        code = _normalise_validation_code(str(raw_override.get("check_id") or raw_code))
        reason = str(raw_override.get("override_reason", "")).strip()
        overridden_by = str(raw_override.get("overridden_by", "")).strip()
        overridden_at = str(raw_override.get("overridden_at", "")).strip()
        if not reason or not overridden_by or not overridden_at:
            continue
        overrides[code] = {
            "check_id": code,
            "status": "OVERRIDDEN",
            "override_reason": reason,
            "overridden_by": overridden_by,
            "overridden_at": overridden_at,
        }
    return overrides


def _validation_override_policy_payload() -> dict:
    return {
        "allowed_codes": sorted(OVERRIDABLE_VALIDATION_CODES),
        "reason_required": True,
        "actor_audit_required": True,
        "stale_override_detection": True,
        "export_readiness_effect": (
            "Only listed validation codes may be reviewer/admin overridden. Stored overrides "
            "remove the matching effective hard blocker while the same code is still present; "
            "stored overrides become stale, non-authoritative checks when the blocker is absent."
        ),
        "non_overridable_categories": NON_OVERRIDABLE_VALIDATION_CATEGORIES,
    }


def _effective_hard_blockers(
    raw_blockers: list[dict],
    validation_overrides: dict[str, dict],
) -> list[dict]:
    return [
        blocker
        for blocker in raw_blockers
        if _normalise_validation_code(str(blocker.get("code", ""))) not in validation_overrides
    ]


def _validation_checks(
    raw_blockers: list[dict],
    validation_overrides: dict[str, dict],
) -> list[dict]:
    checks: list[dict] = []
    active_codes: set[str] = set()
    for blocker in raw_blockers:
        code = _normalise_validation_code(str(blocker.get("code", "")))
        active_codes.add(code)
        override = validation_overrides.get(code)
        checks.append(
            {
                "check_id": code,
                "check_name": code.replace("_", " ").title(),
                "severity": blocker.get("severity", "ERROR"),
                "status": "OVERRIDDEN" if override else "FAIL",
                "message": blocker.get("message"),
                "override_reason": None if override is None else override["override_reason"],
                "overridden_by": None if override is None else override["overridden_by"],
                "overridden_at": None if override is None else override["overridden_at"],
            }
        )
    for code, override in sorted(validation_overrides.items()):
        if code in active_codes:
            continue
        checks.append(
            {
                "check_id": code,
                "check_name": code.replace("_", " ").title(),
                "severity": "INFO",
                "status": "NOT_APPLICABLE",
                "message": "Stored validation override is not applicable to current state.",
                "override_reason": override["override_reason"],
                "overridden_by": override["overridden_by"],
                "overridden_at": override["overridden_at"],
            }
        )
    return checks


def _rounding_basis_blockers(state: EngagementStateRecord, notes: dict) -> list[dict]:
    # Validate against the unrounded income: presentation scaling must not
    # change which rounding bases are permitted for the entity.
    total_income = _abs_note_total(notes["note_19"]) + _abs_note_total(notes["note_20"])
    try:
        validate_rounding_basis(float(total_income), RoundingBasis(state.rounding_basis))
    except (DomainValidationError, ValueError) as exc:
        return [
            {
                "code": "ROUNDING_BASIS_INVALID",
                "severity": "ERROR",
                "message": str(exc),
            }
        ]
    return []


def _comparative_source_blockers(
    state: EngagementStateRecord,
    classifications: list[LedgerClassification],
) -> list[dict]:
    try:
        source = ComparativeSource(state.comparative_source)
        validate_comparative_source(
            is_first_year=state.is_first_year,
            source=source,
        )
    except (DomainValidationError, ValueError) as exc:
        return [
            {
                "code": "COMPARATIVE_SOURCE_INVALID",
                "severity": "ERROR",
                "message": str(exc),
            }
        ]
    if state.is_first_year:
        return []
    notes_json = state.notes_json or {}
    if source == ComparativeSource.STATEMENT_IMPORT:
        blockers = []
        if notes_json.get("comparative_source_status") != "REVIEWER_APPROVED":
            blockers.append(
                {
                    "code": "COMPARATIVE_REVIEW_APPROVAL_REQUIRED",
                    "severity": "ERROR",
                    "message": (
                        "Imported corresponding figures require independent reviewer approval."
                    ),
                }
            )
        if notes_json.get("comparative_source_complete") is not True:
            blockers.append(
                {
                    "code": "COMPARATIVE_DETAIL_INCOMPLETE",
                    "severity": "ERROR",
                    "message": (
                        "The previous statements do not contain complete mapped note figures; "
                        "complete or explain every material line before final export."
                    ),
                }
            )
        return blockers
    if source == ComparativeSource.PRIOR_ENGAGEMENT and not isinstance(
        notes_json.get("prior_engagement_source"), dict
    ):
        return [
            {
                "code": "COMPARATIVE_DATA_REQUIRED",
                "severity": "ERROR",
                "message": "The selected prior engagement has no comparative source evidence.",
            }
        ]
    balances = _manual_comparative_balances(notes_json)
    missing = [
        row.ledger_name
        for row in classifications
        if str(row.ledger_id) not in balances["by_ledger_id"]
        and row.ledger_name not in balances["by_ledger_name"]
    ]
    if not missing:
        return []
    return [
        {
            "code": "COMPARATIVE_DATA_REQUIRED",
            "severity": "ERROR",
            "message": (
                "Established entities require a comparative balance for every ledger; "
                f"missing: {', '.join(missing[:5])}."
            ),
        }
    ]


def _normalised_cash_flow_statement(raw_statement: dict) -> dict:
    return {
        "operating_activities": float(
            _decimal_value(raw_statement.get("operating_activities")),
        ),
        "investing_activities": float(
            _decimal_value(raw_statement.get("investing_activities")),
        ),
        "financing_activities": float(
            _decimal_value(raw_statement.get("financing_activities")),
        ),
        "net_change_in_cash": float(_decimal_value(raw_statement.get("net_change_in_cash"))),
    }


MSME_EXEMPTION_CODES = (
    "AS3",
    "AS10_PARTIAL",
    "AS11_PARTIAL",
    "AS15_PARTIAL",
    "AS17",
    "AS18",
    "AS19_PARTIAL",
    "AS20",
    "AS22",
    "AS24",
    "AS26_PARTIAL",
    "AS28",
    "AS28_PARTIAL",
    "AS29_PARTIAL",
)


def _normalised_msme_exemptions(raw_exemptions: list[str]) -> list[str]:
    selected = {
        str(exemption).strip().upper() for exemption in raw_exemptions if str(exemption).strip()
    }
    cleaned = [exemption for exemption in MSME_EXEMPTION_CODES if exemption in selected]
    invalid = [exemption for exemption in cleaned if exemption not in MSME_EXEMPTION_CODES]
    invalid.extend(sorted(selected - set(MSME_EXEMPTION_CODES)))
    if invalid:
        raise ValueError(f"Unsupported MSME exemption election(s): {', '.join(invalid)}.")
    return cleaned


def _msme_exemptions_payload(state: EngagementStateRecord, notes_json: dict) -> list[str]:
    if not state.is_msme:
        return []
    exemptions = list(notes_json.get("msme_exemptions_availed", []))
    if state.as22_deferred_tax_exemption_availed:
        exemptions.append("AS22")
    selected = {
        str(exemption).strip().upper() for exemption in exemptions if str(exemption).strip()
    }
    return [exemption for exemption in MSME_EXEMPTION_CODES if exemption in selected]


def _setup_state_blockers(state: EngagementStateRecord, statements: dict) -> list[dict]:
    blockers: list[dict] = []
    if not state.is_msme and state.as18_as28_exempt:
        blockers.append(
            {
                "code": "AS18_AS28_EXEMPTION_INVALID",
                "severity": "ERROR",
                "message": "AS 18/AS 28 MSME exemption cannot be availed by a non-MSME entity.",
            }
        )
    if not state.is_msme and state.as22_deferred_tax_exemption_availed:
        blockers.append(
            {
                "code": "AS22_EXEMPTION_INVALID",
                "severity": "ERROR",
                "message": "AS 22 deferred tax exemption cannot be availed by a non-MSME entity.",
            }
        )
    if not state.is_msme and not state.cash_flow_included:
        decline_reason = str((state.notes_json or {}).get("cash_flow_decline_reason", "")).strip()
        if not decline_reason:
            blockers.append(
                {
                    "code": "CASH_FLOW_DECLINE_REASON_REQUIRED",
                    "severity": "ERROR",
                    "message": (
                        "Non-MSME engagements must include a cash flow statement or "
                        "record the reason for declining AS 3 cash flow preparation."
                    ),
                }
            )
    if state.cash_flow_included:
        cash_flow_statement = (state.notes_json or {}).get("cash_flow_statement")
        if not isinstance(cash_flow_statement, dict):
            cash_flow = statements.get("cash_flow") if isinstance(statements, dict) else None
            if not _has_nonzero_cash_flow(cash_flow):
                blockers.append(
                    {
                        "code": "CASH_FLOW_STATEMENT_REQUIRED",
                        "severity": "ERROR",
                        "message": (
                            "Cash flow statement data is required when cash flow is included."
                        ),
                    }
                )
        else:
            operating = _decimal_value(cash_flow_statement.get("operating_activities"))
            investing = _decimal_value(cash_flow_statement.get("investing_activities"))
            financing = _decimal_value(cash_flow_statement.get("financing_activities"))
            net_change = _decimal_value(cash_flow_statement.get("net_change_in_cash"))
            if abs((operating + investing + financing) - net_change) > Decimal("0.01"):
                blockers.append(
                    {
                        "code": "CASH_FLOW_NET_CHANGE_MISMATCH",
                        "severity": "ERROR",
                        "message": (
                            "Cash flow net change must equal operating, investing, "
                            "and financing cash flows."
                        ),
                    }
                )
    return blockers


def _has_nonzero_cash_flow(cash_flow: object) -> bool:
    if not isinstance(cash_flow, dict):
        return False
    return any(
        _decimal_value(cash_flow.get(key)) != 0
        for key in (
            "operating_activities",
            "investing_activities",
            "financing_activities",
            "net_change_in_cash",
        )
    )


def _cross_note_inventory_blockers(notes: dict) -> list[dict]:
    note_15_categories = notes.get("note_15", {}).get("inventory_breakup", {}).get("categories", {})
    note_22_closing = notes.get("note_22", {}).get("inventories", {}).get("closing", {})
    if not isinstance(note_15_categories, dict) or not isinstance(note_22_closing, dict):
        return []
    mismatches: list[str] = []
    for category in ("stock_in_trade", "work_in_progress", "finished_goods"):
        note_15_value = _decimal_value(
            note_15_categories.get(category, {}).get("current_year")
            if isinstance(note_15_categories.get(category), dict)
            else None
        )
        note_22_value = _decimal_value(note_22_closing.get(category))
        if not _decimal_close(note_15_value, note_22_value):
            mismatches.append(category.replace("_", " "))
    if not mismatches:
        return []
    return [
        {
            "code": "NOTE_15_22_INVENTORY_LINKAGE_FAILED",
            "severity": "ERROR",
            "message": (
                f"Note 22 closing inventories must agree with Note 15 for: {', '.join(mismatches)}."
            ),
        }
    ]


def _cross_note_depreciation_blockers(notes: dict) -> list[dict]:
    note_11 = notes.get("note_11", {})
    note_25 = notes.get("note_25", {})
    note_11_tangible = _decimal_value(
        note_11.get("tangible_assets", {}).get("total", {}).get("depn_charge_cy")
        if isinstance(note_11.get("tangible_assets"), dict)
        else None
    )
    note_11_intangible = _decimal_value(
        note_11.get("intangible_assets", {}).get("total", {}).get("depn_charge_cy")
        if isinstance(note_11.get("intangible_assets"), dict)
        else None
    )
    note_25_categories = note_25.get("categories", {})
    if not isinstance(note_25_categories, dict):
        return []
    note_25_tangible = _decimal_value(note_25_categories.get("tangible_assets"))
    note_25_intangible = _decimal_value(note_25_categories.get("intangible_assets"))
    if (
        note_11_tangible == Decimal("0.00")
        and note_11_intangible == Decimal("0.00")
        and note_25_tangible == Decimal("0.00")
        and note_25_intangible == Decimal("0.00")
    ):
        return []
    mismatches: list[str] = []
    if not _decimal_close(note_11_tangible, note_25_tangible):
        mismatches.append("tangible assets")
    if not _decimal_close(note_11_intangible, note_25_intangible):
        mismatches.append("intangible assets")
    if not mismatches:
        return []
    return [
        {
            "code": "NOTE_11_25_DEPRECIATION_LINKAGE_FAILED",
            "severity": "ERROR",
            "message": (
                "Note 25 depreciation and amortization expense must agree with "
                f"Note 11 current-year depreciation/amortization for: {', '.join(mismatches)}."
            ),
        }
    ]


def _final_readiness_blockers(
    *,
    engagement_status: str,
    hard_blockers: list[dict],
    detail_blockers: list[dict],
    classifications: list[LedgerClassification],
    compliance: EngagementComplianceProfile | None,
    applicability: dict,
    note_review: dict,
) -> list[dict]:
    blockers = list(hard_blockers)
    blockers.extend(detail_blockers)
    pending_review = [row.ledger_name for row in classifications if row.requires_review]
    if pending_review:
        blockers.append(
            {
                "code": "CLASSIFICATION_REVIEW_PENDING",
                "severity": "ERROR",
                "message": f"Classification review pending for {', '.join(pending_review[:5])}.",
            }
        )
    unconfirmed = [row.ledger_name for row in classifications if not row.confirmed]
    if unconfirmed:
        blockers.append(
            {
                "code": "UNCONFIRMED_CLASSIFICATIONS",
                "severity": "ERROR",
                "message": f"Unconfirmed classifications remain for {', '.join(unconfirmed[:5])}.",
            }
        )
    if engagement_status not in {"APPROVED", "EXPORTED"}:
        blockers.append(
            {
                "code": "ENGAGEMENT_APPROVAL_REQUIRED",
                "severity": "ERROR",
                "message": "Final export requires reviewer approval of the engagement.",
            }
        )
    if compliance is None:
        blockers.append(
            {
                "code": "COMPLIANCE_PROFILE_REQUIRED",
                "severity": "ERROR",
                "message": "Final export requires signatory, CA, and UDIN details.",
            }
        )
    pending_notes = _pending_final_note_reviews(applicability, note_review)
    if pending_notes:
        blockers.append(
            {
                "code": "NOTE_REVIEW_APPROVAL_REQUIRED",
                "severity": "ERROR",
                "message": (
                    "Final export requires reviewer approval for applicable notes: "
                    f"{', '.join(pending_notes[:10])}."
                ),
            }
        )
    return [_with_validation_remediation(blocker) for blocker in blockers]


def _with_validation_remediation(blocker: dict) -> dict:
    if isinstance(blocker.get("remediation"), dict):
        return blocker
    code = str(blocker.get("code", "")).upper()
    target: dict[str, object]
    if code in {"NO_CLASSIFICATIONS", "TRIAL_BALANCE_NOT_TALLY"} or any(
        marker in code for marker in ("SOURCE", "IMPORT", "COMPARATIVE_PERIOD", "OPENING_BALANCE")
    ):
        target = {
            "surface": "SOURCES",
            "focus": "source_summary",
            "label": "Open source balances",
        }
    elif code in {
        "UNCLASSIFIED_LEDGERS",
        "CLASSIFICATION_REVIEW_PENDING",
        "UNCONFIRMED_CLASSIFICATIONS",
    }:
        target = {
            "surface": "MAPPING",
            "focus": "classification_queue",
            "label": "Open ledger mapping exceptions",
        }
    elif code == "PREPARATION_PROFILE_REQUIRED" or "ROUNDING_BASIS" in code:
        target = {
            "surface": "PREPARATION",
            "focus": "entity_profile",
            "label": "Open entity facts",
        }
    elif code == "BALANCE_SHEET_NOT_BALANCED":
        target = {
            "surface": "PREPARATION",
            "focus": "preparation_summary",
            "label": "Review the notes contributing to the balance sheet",
        }
    elif code in {
        "ENGAGEMENT_APPROVAL_REQUIRED",
        "COMPLIANCE_PROFILE_REQUIRED",
        "NOTE_REVIEW_APPROVAL_REQUIRED",
    }:
        target = {
            "surface": "FINALISE",
            "focus": "approval_summary",
            "label": "Open finalisation requirements",
        }
    elif code.startswith("NOTE_"):
        parts = code.split("_")
        note_number = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else None
        if note_number is None:
            target = {
                "surface": "PREPARATION",
                "focus": "preparation_summary",
                "label": "Open preparation",
            }
        else:
            manual_fields = {
                "NOTE_1_ACTIVITY_REQUIRED": "principal_activity",
                "NOTE_2_BASIS_REQUIRED": "basis_of_preparation",
                "NOTE_2_USE_OF_ESTIMATES_POLICY_REQUIRED": "use_of_estimates",
                "NOTE_2_REVENUE_RECOGNITION_POLICY_REQUIRED": "revenue_recognition",
                "NOTE_2_INVENTORY_POLICY_REQUIRED": "inventory_policy",
                "NOTE_2_PPE_POLICY_REQUIRED": "ppe_policy",
                "NOTE_2_DEPRECIATION_POLICY_REQUIRED": "depreciation_policy",
                "NOTE_2_INVESTMENTS_POLICY_REQUIRED": "investments_policy",
                "NOTE_2_EMPLOYEE_BENEFITS_POLICY_REQUIRED": "employee_benefits_policy",
                "NOTE_2_BORROWING_COSTS_POLICY_REQUIRED": "borrowing_costs_policy",
                "NOTE_2_FOREIGN_CURRENCY_POLICY_REQUIRED": "foreign_currency_policy",
                "NOTE_2_TAX_POLICY_REQUIRED": "tax_policy",
                "NOTE_2_PROVISIONS_POLICY_REQUIRED": "provisions_policy",
                "NOTE_2_RELATED_PARTY_POLICY_REQUIRED": "related_party_policy",
                "NOTE_2_LEASES_POLICY_REQUIRED": "leases_policy",
            }
            field_key = manual_fields.get(code)
            target = {
                "surface": "PREPARATION",
                "focus": "manual_field" if field_key else "note_schedule",
                "label": (
                    f"Open Note {note_number} {field_key.replace('_', ' ')}"
                    if field_key
                    else f"Open Note {note_number} schedule"
                ),
                "note_key": f"note_{note_number}",
            }
            if field_key:
                target["field_key"] = field_key
    else:
        target = {
            "surface": "PREPARATION",
            "focus": "preparation_summary",
            "label": "Open preparation requirements",
        }
    return {**blocker, "remediation": target}


def _pending_final_note_reviews(applicability: dict, note_review: dict) -> list[str]:
    pending: list[str] = []
    for number in range(1, 31):
        note_key = f"note_{number}"
        if not applicability.get(note_key):
            continue
        review = note_review.get(note_key, {})
        if not isinstance(review, dict) or review.get("status") != "APPROVED":
            pending.append(str(number))
            continue
        sections = review.get("sections", {})
        if isinstance(sections, dict) and any(
            isinstance(section, dict) and section.get("status") != "APPROVED"
            for section in sections.values()
        ):
            pending.append(str(number))
    return pending


def _statements_payload(
    notes: dict,
    *,
    cash_flow_included: bool,
    cash_flow_statement: dict | None = None,
    rounding_basis: str = "FULL_RUPEES",
) -> dict:
    basis = RoundingBasis(rounding_basis)
    note_3 = notes["note_3"]
    note_4 = notes["note_4"]
    note_5 = notes["note_5"]
    note_6 = notes["note_6"]
    note_7 = notes["note_7"]
    note_8 = notes["note_8"]
    note_9 = notes["note_9"]
    note_10 = notes["note_10"]
    note_11 = notes["note_11"]
    note_12 = notes["note_12"]
    note_13 = notes["note_13"]
    note_14 = notes["note_14"]
    note_15 = notes["note_15"]
    note_16 = notes["note_16"]
    note_17 = notes["note_17"]
    note_18 = notes["note_18"]

    deferred_tax_net = _decimal_value(note_6.get("net_deferred_tax_liability_cy"))
    long_term_provisions = _bucket_total(note_8, "long_term")
    short_term_provisions = _bucket_total(note_8, "short_term")
    note_5_long_term = _decimal_value(note_5.get("long_term_total_cy"))
    note_5_short_term = _decimal_value(note_5.get("short_term_total_cy"))
    if note_5_long_term == 0 and note_5_short_term == 0:
        note_5_long_term = _abs_note_total(note_5)
    note_11_net_block = (
        _asset_net_block(note_11, "tangible_assets")
        + _asset_net_block(note_11, "intangible_assets")
        + _decimal_value(note_11.get("cwip", {}).get("closing_cy"))
        + _decimal_value(note_11.get("intangible_assets_under_development", {}).get("closing_cy"))
    )
    if note_11_net_block == 0:
        note_11_net_block = _abs_note_total(note_11)
    note_16_net_total = _decimal_value(note_16.get("net_total_cy"))
    if note_16_net_total == 0:
        note_16_net_total = _abs_note_total(note_16)
    note_15_inventory_total = _decimal_value(note_15.get("inventory_breakup", {}).get("total_cy"))
    if note_15_inventory_total == 0:
        note_15_inventory_total = _abs_note_total(note_15)
    non_current_liabilities = (
        note_5_long_term
        + max(deferred_tax_net, Decimal("0.00"))
        + _abs_note_total(note_7)
        + long_term_provisions
    )
    current_liabilities = (
        note_5_short_term
        + short_term_provisions
        + _abs_note_total(note_9)
        + _abs_note_total(note_10)
    )

    non_current_assets = (
        note_11_net_block
        + _decimal_value(note_12.get("section_totals", {}).get("non_current", {}).get("total_cy"))
        + _loan_advance_bucket_total(note_13, "long_term")
        + _abs_note_total(note_14)
        + abs(min(deferred_tax_net, Decimal("0.00")))
    )
    current_assets = (
        _decimal_value(note_12.get("section_totals", {}).get("current", {}).get("total_cy"))
        + _loan_advance_bucket_total(note_13, "short_term")
        + note_15_inventory_total
        + note_16_net_total
        + _decimal_value(
            note_17.get("cash_and_cash_equivalents", {}).get("total_cy"),
        )
        + _decimal_value(note_17.get("other_bank_balances", {}).get("total_cy"))
        + _abs_note_total(note_18)
    )
    total_assets = non_current_assets + current_assets

    revenue = _abs_note_total(notes["note_19"])
    other_income = _abs_note_total(notes["note_20"])
    material_consumed = _decimal_value(notes["note_21"].get("total_cy"))
    inventory_change = _decimal_value(notes["note_22"].get("change_in_inventory_cy"))
    employee_benefits = _abs_note_total(notes["note_23"])
    finance_costs = _abs_note_total(notes["note_24"])
    depreciation = _abs_note_total(notes["note_25"])
    other_expenses = _abs_note_total(notes["note_26"])
    total_income = revenue + other_income
    total_expenses = (
        material_consumed
        + inventory_change
        + employee_benefits
        + finance_costs
        + depreciation
        + other_expenses
    )
    profit_before_partners_remuneration_and_tax = total_income - total_expenses
    # Partners' remuneration is only captured on the Note 3 owner/partner rows;
    # notes 23/26 carry no remuneration split.
    partners_remuneration = sum(
        (
            _decimal_value(partner.get("remuneration"))
            for section in (note_3.get("note_3a", {}), note_3.get("note_3b", {}))
            for partner in section.get("partners", [])
            if isinstance(partner, dict)
        ),
        Decimal("0.00"),
    )
    profit_before_tax = profit_before_partners_remuneration_and_tax - partners_remuneration
    # Current tax is the income-tax provision created for the year per Note 8;
    # it is the only current-tax data source in the model.
    current_tax = _decimal_value(
        note_8.get("buckets", {}).get("long_term", {}).get("income_tax")
    ) + _decimal_value(note_8.get("buckets", {}).get("short_term", {}).get("income_tax"))
    # Deferred tax is a flow: charge for the year is the movement in the net
    # deferred tax liability position (closing minus opening). When opening
    # balances are absent (first year), the charge equals the closing position.
    deferred_tax_opening = _deferred_tax_opening_net(note_6)
    deferred_tax_charge = max(deferred_tax_net - deferred_tax_opening, Decimal("0.00"))
    profit_loss_for_year = profit_before_tax - current_tax - deferred_tax_charge
    # NCE entities appropriate the current-year profit into owners' funds by
    # construction, so it is added unconditionally; any remaining difference
    # between assets and liabilities is a genuine imbalance, not a plug.
    owners_funds = _abs_note_total(note_3) + _abs_note_total(note_4) + profit_loss_for_year
    total_liabilities = owners_funds + non_current_liabilities + current_liabilities

    # Prior-year comparatives arrive per ledger (manual comparative balances or
    # roll-forward); notes aggregate them into total_py. This mirrors the export
    # workbook's PY columns: owners' funds PY is the note 3/4 comparative
    # balances (PY profit is already appropriated in those closing balances);
    # PY profit is comparative income minus comparative expenses. No PY tax
    # split exists in the comparative data, so the PY profit is pre-tax.
    note_3_total_py = _optional_note_total_py(note_3)
    note_4_total_py = _optional_note_total_py(note_4)
    owners_funds_py = (
        None
        if note_3_total_py is None and note_4_total_py is None
        else (note_3_total_py or Decimal("0.00")) + (note_4_total_py or Decimal("0.00"))
    )
    income_components_py = [
        _optional_note_total_py(notes["note_19"]),
        _optional_note_total_py(notes["note_20"]),
    ]
    expense_components_py = [
        _optional_note_total_py(notes["note_21"], absolute=False),
        _optional_note_total_py(notes["note_22"], absolute=False),
        _optional_note_total_py(notes["note_23"]),
        _optional_note_total_py(notes["note_24"]),
        _optional_note_total_py(notes["note_25"]),
        _optional_note_total_py(notes["note_26"]),
    ]
    profit_loss_for_year_py = None
    if any(component is not None for component in income_components_py + expense_components_py):
        income_py = sum(
            (component or Decimal("0.00") for component in income_components_py),
            Decimal("0.00"),
        )
        expenses_py = sum(
            (component or Decimal("0.00") for component in expense_components_py),
            Decimal("0.00"),
        )
        profit_loss_for_year_py = income_py - expenses_py

    def present(amount: Decimal) -> float:
        return float(apply_rounding(amount, basis))

    cash_flow = (
        _cash_flow_payload(cash_flow_statement or {}, note_17) if cash_flow_included else None
    )
    if cash_flow is not None:
        cash_flow = {
            key: (present(_decimal_value(value)) if isinstance(value, int | float) else value)
            for key, value in cash_flow.items()
        }

    return {
        "balance_sheet": {
            "owners_funds_total_cy": present(owners_funds),
            "owners_funds_total_py": (
                present(owners_funds_py) if owners_funds_py is not None else None
            ),
            "non_current_liabilities_total_cy": present(non_current_liabilities),
            "current_liabilities_total_cy": present(current_liabilities),
            "total_liabilities_cy": present(total_liabilities),
            "non_current_assets_total_cy": present(non_current_assets),
            "current_assets_total_cy": present(current_assets),
            "total_assets_cy": present(total_assets),
            # Imbalance is measured on unrounded totals so rounding can never
            # mask a genuinely unbalanced statement.
            "balance_difference_cy": float(total_assets - total_liabilities),
            "rounding_difference_cy": float(
                apply_rounding(total_assets, basis) - apply_rounding(total_liabilities, basis)
            ),
        },
        "profit_and_loss": {
            "revenue_from_operations_cy": present(revenue),
            "other_income_cy": present(other_income),
            "total_income_cy": present(total_income),
            "total_expenses_cy": present(total_expenses),
            "profit_before_partners_remuneration_and_tax_cy": present(
                profit_before_partners_remuneration_and_tax
            ),
            "partners_remuneration_cy": present(partners_remuneration),
            "profit_before_tax_cy": present(profit_before_tax),
            "current_tax_cy": present(current_tax),
            "deferred_tax_cy": present(deferred_tax_charge),
            "profit_loss_for_year_cy": present(profit_loss_for_year),
            "profit_loss_for_year_py": (
                present(profit_loss_for_year_py) if profit_loss_for_year_py is not None else None
            ),
        },
        "cash_flow": cash_flow,
    }


def _deferred_tax_opening_net(note_6: dict) -> Decimal:
    def opening_total(section: object) -> Decimal:
        if not isinstance(section, dict):
            return Decimal("0.00")
        return sum(
            (
                _decimal_value(row.get("opening_cy"))
                for row in section.values()
                if isinstance(row, dict)
            ),
            Decimal("0.00"),
        )

    return opening_total(note_6.get("deferred_tax_liabilities")) - opening_total(
        note_6.get("deferred_tax_assets")
    )


def _cash_flow_payload(raw_statement: dict, note_17: dict) -> dict:
    payload = _normalised_cash_flow_statement(raw_statement)
    has_user_components = any(
        _decimal_value(payload.get(key)) != Decimal("0.00")
        for key in ("operating_activities", "investing_activities", "financing_activities")
    )
    if has_user_components or _decimal_value(payload.get("net_change_in_cash")) != Decimal("0.00"):
        payload["net_change_in_cash_py"] = None
        return payload
    cash_total = _abs_note_total(note_17)
    return {
        "operating_activities": float(cash_total),
        "investing_activities": 0.0,
        "financing_activities": 0.0,
        "net_change_in_cash": float(cash_total),
        "net_change_in_cash_py": None,
    }


def _abs_note_total(note: dict) -> Decimal:
    return abs(_decimal_value(note.get("total_cy")))


def _optional_note_total_py(note: dict, *, absolute: bool = True) -> Decimal | None:
    value = note.get("total_py")
    if value is None:
        return None
    result = _decimal_value(value)
    return abs(result) if absolute else result


def _bucket_total(note: dict, bucket_name: str) -> Decimal:
    bucket = note.get("buckets", {}).get(bucket_name, {})
    if not isinstance(bucket, dict):
        return Decimal("0.00")
    return sum((_decimal_value(value) for value in bucket.values()), Decimal("0.00"))


def _loan_advance_bucket_total(note: dict, term_prefix: str) -> Decimal:
    buckets = note.get("buckets", {})
    if not isinstance(buckets, dict):
        return Decimal("0.00")
    return sum(
        (
            sum((_decimal_value(value) for value in bucket.values()), Decimal("0.00"))
            for name, bucket in buckets.items()
            if str(name).startswith(term_prefix) and isinstance(bucket, dict)
        ),
        Decimal("0.00"),
    )


def _asset_net_block(note: dict, section_name: str) -> Decimal:
    section = note.get(section_name, {})
    if not isinstance(section, dict):
        return Decimal("0.00")
    return _decimal_value(section.get("total", {}).get("net_block_cy"))


def _decimal_value(value: object) -> Decimal:
    if value in {None, ""}:
        return Decimal("0.00")
    return Decimal(str(value))


def _decimal_text(value: Decimal | None) -> str | None:
    return None if value is None else format(value, "f")


def _decimal_close(left: Decimal, right: Decimal) -> bool:
    return abs(left - right) <= Decimal("0.01")


def _ingestion_payload(row: RawIngestion) -> dict:
    return {
        "import_id": str(row.ingestion_id),
        "imported_at": _iso(row.imported_at),
        "format": row.source_channel.value,
        "source_purpose": row.source_purpose or "CURRENT_TRIAL_BALANCE",
        "source_format": row.source_format or row.source_channel.value,
        "parser_version": row.parser_version,
        "normalized_revision_sha256": row.normalized_sha256_hex,
        "raw_file_retained": bool(row.object_key and row.raw_purged_at is None),
        "confirmed_at": _iso(row.confirmed_at),
        "confirmed_by": str(row.confirmed_by) if row.confirmed_by else None,
        # The pipeline is CY-only: comparative/PY figures arrive via manual
        # comparative balances or roll-forward, not via a PY import channel
        # (documented deferral — the schema permits period="PY" but no PY
        # ingestion path exists yet).
        "period": "CY",
        "imported_by": str(row.imported_by),
    }


def _prior_engagement_source_payload(state: EngagementStateRecord) -> dict | None:
    payload = (state.notes_json or {}).get("prior_engagement_source")
    return payload if isinstance(payload, dict) else None


def _active_comparative_version(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
    notes_json: dict,
) -> ComparativeSourceVersion | None:
    raw_version_id = notes_json.get("comparative_source_version_id")
    if not raw_version_id:
        return None
    try:
        version_id = UUID(str(raw_version_id))
    except ValueError:
        return None
    return session.scalar(
        select(ComparativeSourceVersion).where(
            ComparativeSourceVersion.version_id == version_id,
            ComparativeSourceVersion.tenant_id == tenant_id,
            ComparativeSourceVersion.engagement_id == engagement_id,
        )
    )


def _comparative_version_payload(
    row: ComparativeSourceVersion | None,
    *,
    required_targets: set[str],
) -> dict | None:
    if row is None:
        return None
    facts = [dict(fact) for fact in (row.facts_json or []) if isinstance(fact, dict)]
    edits = [dict(edit) for edit in (row.edits_json or []) if isinstance(edit, dict)]
    edits_by_fact_id = {
        str(edit.get("fact_id")): edit for edit in edits if edit.get("fact_id") is not None
    }
    review_items = []
    for fact in facts:
        fact_id = str(fact.get("fact_id") or "")
        target_code = str(fact.get("key") or "")
        edit = edits_by_fact_id.get(fact_id, {})
        action = str(edit.get("action") or "ACCEPTED")
        accepted_amount = str(fact.get("amount"))
        review_items.append(
            {
                "fact_id": fact_id,
                "target_code": target_code,
                "target_label": _COMPARATIVE_FACT_LABELS.get(target_code, target_code),
                "proposed_amount": (
                    str(edit["proposed_amount"])
                    if edit.get("proposed_amount") is not None
                    else None
                ),
                "accepted_amount": accepted_amount,
                "action": action,
                "edited": action in {"AMOUNT_EDITED", "MAPPED"},
                "excluded": False,
                "reason": edit.get("reason"),
            }
        )
    accepted_fact_ids = {item["fact_id"] for item in review_items}
    for edit in edits:
        if edit.get("action") != "EXCLUDED" or str(edit.get("fact_id")) in accepted_fact_ids:
            continue
        target_code = str(edit.get("target_code") or "")
        review_items.append(
            {
                "fact_id": str(edit.get("fact_id") or ""),
                "target_code": target_code or None,
                "target_label": _COMPARATIVE_FACT_LABELS.get(target_code, target_code) or None,
                "accepted_amount": None,
                "proposed_amount": (
                    str(edit["proposed_amount"])
                    if edit.get("proposed_amount") is not None
                    else None
                ),
                "action": "EXCLUDED",
                "edited": False,
                "excluded": True,
                "reason": edit.get("reason"),
            }
        )
    complete, missing_targets = comparative_fact_completeness(
        facts,
        edits,
        required_targets,
    )
    validations = [dict(issue) for issue in (row.validations_json or []) if isinstance(issue, dict)]
    return {
        "version_id": str(row.version_id),
        "version_number": row.version_number,
        "status": row.status.value,
        "source_format": row.source_format,
        "currency": row.currency,
        "presentation_unit": row.presentation_unit,
        "normalized_revision_sha256": row.normalized_sha256_hex,
        "period_start": row.selected_period_start.isoformat(),
        "period_end": row.selected_period_end.isoformat(),
        "expected_period": {
            "start": row.expected_period_start.isoformat(),
            "end": row.expected_period_end.isoformat(),
        },
        "selected_period": {
            "start": row.selected_period_start.isoformat(),
            "end": row.selected_period_end.isoformat(),
        },
        "prepared_by": str(row.prepared_by),
        "prepared_at": _iso(row.prepared_at),
        "reviewed_by": str(row.reviewed_by) if row.reviewed_by else None,
        "reviewed_at": _iso(row.reviewed_at),
        "review_comment": row.review_comment,
        "facts": facts,
        "edits": edits,
        "validations": validations,
        "issues": validations,
        "review_items": review_items,
        "exceptions": [item for item in review_items if item["action"] != "ACCEPTED"],
        "completeness": {
            "is_complete": complete,
            "missing_targets": list(missing_targets),
        },
        "raw_file_retained": False,
    }


def _ledger_payload(
    row: NormalizedLedger,
    *,
    comparative_balances: dict[str, dict[str, Decimal]] | None = None,
) -> dict:
    opening_balance = _decimal_text(row.opening_balance)
    previous_year_balance = _manual_comparative_balance_for(
        ledger_id=str(row.ledger_id),
        ledger_name=row.ledger_name,
        comparative_balances=comparative_balances or {},
    )
    return {
        "ledger_id": str(row.ledger_id),
        "ledger_name": row.ledger_name,
        "tally_parent_group": row.source_parent_group,
        "tally_primary_group": None,
        "opening_balance_cy": opening_balance,
        "closing_balance_cy": _decimal_text(row.closing_balance),
        "closing_balance_py": (
            _decimal_text(previous_year_balance) if previous_year_balance is not None else None
        ),
        "is_control_account": False,
    }


def _normalised_comparative_balances(value: dict) -> dict[str, dict[str, str]]:
    if not isinstance(value, dict):
        raise ValueError("Comparative balances must be grouped by ledger id or ledger name.")
    return {
        section: _normalised_comparative_balance_section(value.get(section, {}), section)
        for section in ("by_ledger_id", "by_ledger_name")
    }


def _normalised_comparative_balance_section(value: object, section: str) -> dict[str, str]:
    if value is None or value == "":
        return {}
    if not isinstance(value, dict):
        raise ValueError("Comparative balances must be grouped by ledger id or ledger name.")
    cleaned: dict[str, str] = {}
    for raw_key, raw_amount in value.items():
        key = str(raw_key).strip()
        if not key or raw_amount is None or raw_amount == "":
            continue
        cleaned[key] = (
            _decimal_text(_comparative_decimal(raw_amount, key=key, section=section)) or "0"
        )
    return cleaned


def _manual_comparative_balances(notes_json: dict) -> dict[str, dict[str, Decimal]]:
    raw_balances = notes_json.get("comparative_balances", {})
    if not isinstance(raw_balances, dict):
        return {"by_ledger_id": {}, "by_ledger_name": {}}
    return {
        section: {
            str(key): _comparative_decimal(amount, key=str(key), section=section)
            for key, amount in raw_section.items()
            if amount is not None and amount != ""
        }
        for section in ("by_ledger_id", "by_ledger_name")
        for raw_section in [raw_balances.get(section, {})]
        if isinstance(raw_section, dict)
    }


def _manual_comparative_balance_for(
    *,
    ledger_id: str,
    ledger_name: str,
    comparative_balances: dict[str, dict[str, Decimal]],
) -> Decimal | None:
    by_ledger_id = comparative_balances.get("by_ledger_id", {})
    if ledger_id in by_ledger_id:
        return by_ledger_id[ledger_id]
    by_ledger_name = comparative_balances.get("by_ledger_name", {})
    return by_ledger_name.get(ledger_name.strip())


def _comparative_decimal(value: object, *, key: str, section: str) -> Decimal:
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f"Comparative balance for {section}.{key} must be numeric.") from exc


def _trial_balance_summary_payload(
    ledgers: list[NormalizedLedger],
    ingestions: list[RawIngestion],
) -> dict:
    # Ingestions arrive ordered by imported_at ascending; the ledgers all
    # belong to the latest processed ingestion, so attribute the summary to
    # that ingestion rather than the oldest one.
    by_id = {ingestion.ingestion_id: ingestion for ingestion in ingestions}
    primary = (
        by_id.get(ledgers[0].ingestion_id) if ledgers else (ingestions[-1] if ingestions else None)
    )
    balances = [row.closing_balance for row in ledgers]
    debit_total = sum((abs(balance) for balance in balances if balance < 0), Decimal("0.00"))
    credit_total = sum((balance for balance in balances if balance > 0), Decimal("0.00"))
    difference = (debit_total - credit_total).quantize(Decimal("0.01"))
    return {
        "debit_total_cy": _decimal_text(debit_total.quantize(Decimal("0.01"))),
        "credit_total_cy": _decimal_text(credit_total.quantize(Decimal("0.01"))),
        "difference_cy": _decimal_text(difference),
        "is_tallied": abs(difference) <= Decimal("0.01"),
        "ledger_count": len(balances),
        "source_channel": primary.source_channel.value if primary is not None else None,
        "normalized_revision_sha256": (
            primary.normalized_sha256_hex if primary is not None else None
        ),
    }


def _bill_rows(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
    direction: str,
) -> list[BillOutstandingRecord]:
    return list(
        session.scalars(
            select(BillOutstandingRecord)
            .where(
                BillOutstandingRecord.tenant_id == tenant_id,
                BillOutstandingRecord.engagement_id == engagement_id,
                BillOutstandingRecord.direction == direction,
            )
            .order_by(BillOutstandingRecord.party_name, BillOutstandingRecord.bill_number)
        )
    )


def _payable_bill_payload(row: BillOutstandingRecord) -> dict:
    return {
        "party_name": row.party_name,
        "bill_number": row.bill_number or "",
        "bill_date": row.bill_date.isoformat() if row.bill_date else None,
        "due_date": row.due_date.isoformat() if row.due_date else None,
        "outstanding_amount": float(row.outstanding_amount),
        "is_msme": row.is_msme,
        "ageing_days": row.ageing_days,
        "ageing_bucket": row.ageing_bucket,
        "source_channel": row.source_channel,
    }


def _receivable_bill_payload(row: BillOutstandingRecord) -> dict:
    return {
        "party_name": row.party_name,
        "bill_number": row.bill_number or "",
        "bill_date": row.bill_date.isoformat() if row.bill_date else None,
        "due_date": row.due_date.isoformat() if row.due_date else None,
        "outstanding_amount": float(row.outstanding_amount),
        "is_secured": row.is_secured,
        "is_doubtful": row.is_doubtful,
        "ageing_days": row.ageing_days,
        "ageing_bucket": row.ageing_bucket,
        "source_channel": row.source_channel,
    }


def _stock_summary_payload(row: StockSummaryRecord) -> dict:
    return {
        "item_name": row.item_name,
        "stock_group": row.stock_group,
        "unit": row.unit or "",
        "opening_qty": _optional_float(row.opening_qty),
        "opening_value": _optional_float(row.opening_value),
        "closing_qty": _optional_float(row.closing_qty),
        "closing_value": _optional_float(row.closing_value),
    }


def _zoho_asset_reference_payload(row: ZohoAssetReferenceRecord) -> dict:
    return {
        "asset_name": row.asset_name,
        "asset_number": row.asset_number,
        "purchase_price": _optional_float(row.purchase_price),
        "current_value": _optional_float(row.current_value),
        "purchase_date": row.purchase_date.isoformat() if row.purchase_date else None,
        "depreciation_type": row.depreciation_type,
        "asset_account_id": row.asset_account_id,
    }


def _classification_payload(row: LedgerClassification) -> dict:
    return {
        "ledger_id": str(row.ledger_id),
        "ledger_name": row.ledger_name,
        "icai_note": row.icai_note,
        "icai_subclassification": row.icai_subclassification,
        "confidence": row.confidence.value,
        "classification_source": row.classification_source.value,
        "confirmed": row.confirmed,
        "requires_review": row.requires_review,
        "reason": row.reason,
        "closing_balance": float(row.closing_balance),
        "balance_nature": row.balance_nature,
        "confirmed_by": str(row.reviewed_by) if row.reviewed_by else None,
        "confirmed_at": _iso(row.reviewed_at),
        "override_reason": row.override_reason,
        "bifurcation": None,
    }


def _issue_payload(row: ImportIssueRecord) -> dict:
    return {
        "code": row.code,
        "severity": row.severity,
        "message": row.message,
        "difference": float(row.difference) if row.difference is not None else None,
        "remediation": {
            "surface": "SOURCES",
            "focus": "source_summary",
            "label": "Open source import findings",
        },
    }


def _export_payload(row: GeneratedExport) -> dict:
    return {
        "export_id": str(row.export_id),
        "format": row.export_format.value,
        "mode": row.mode.value,
        "status": row.status.value,
        "file_name": row.file_name,
        "object_key": row.object_key,
        "sha256_hex": row.sha256_hex,
        "canonical_state_sha256": row.canonical_state_sha256,
        "source_package_sha256": row.source_package_sha256,
        "byte_size": row.byte_size,
        "validation_summary": row.validation_summary,
        "generated_by": str(row.generated_by),
        "generated_at": _iso(row.generated_at),
    }


def _supported_export_formats(framework_id: str) -> list[str]:
    if framework_id == "LLP_ICAI_GN":
        return supported_formats_for_framework("LLP_ICAI_GN")
    return supported_formats_for_framework("NCE_ICAI_GN")


def _version_summary(
    exports: list[GeneratedExport],
    *,
    current_state: dict | None = None,
) -> dict:
    if not exports:
        return {
            "latest_export": None,
            "source_package_changed_since_latest_export": False,
            "canonical_state_changed_since_latest_export": False,
        }
    latest = sorted(
        exports,
        key=lambda row: (_iso(row.generated_at) or "", str(row.export_id)),
    )[-1]
    source_changed = False
    canonical_changed = False
    if current_state is not None:
        source_changed = bool(latest.source_package_sha256) and (
            latest.source_package_sha256 != source_package_sha256(current_state)
        )
        canonical_changed = bool(latest.canonical_state_sha256) and (
            latest.canonical_state_sha256 != canonical_state_sha256(current_state)
        )
    return {
        "latest_export": _export_payload(latest),
        "source_package_changed_since_latest_export": source_changed,
        "canonical_state_changed_since_latest_export": canonical_changed,
    }


def _workflow_event_payload(row: EngagementWorkflowEvent) -> dict:
    return {
        "event_id": str(row.event_id),
        "action": row.action,
        "actor_id": str(row.actor_id),
        "processor_id": str(row.processor_id) if row.processor_id else None,
        "reviewer_id": str(row.reviewer_id) if row.reviewer_id else None,
        "comment": row.comment,
        "created_at": _iso(row.created_at),
    }


def _signatory_payload(profile: EngagementComplianceProfile) -> dict:
    return {
        "name": profile.entity_signatory_name or "",
        "designation": profile.entity_signatory_designation or "",
        "place": profile.entity_signing_place or "",
        "date": profile.entity_signing_date.isoformat() if profile.entity_signing_date else None,
    }


def _ca_payload(profile: EngagementComplianceProfile) -> dict:
    return {
        "ca_name": profile.ca_name or "",
        "membership_number": profile.ca_membership_number or "",
        "firm_registration_number": profile.firm_registration_number,
        "place": profile.ca_signing_place or "",
        "date": profile.ca_signing_date.isoformat() if profile.ca_signing_date else None,
        "udin": profile.udin,
    }


def _scoped_engagement(session: Session, *, tenant_id: UUID, engagement_id: UUID) -> Engagement:
    engagement = session.scalar(
        select(Engagement).where(
            Engagement.tenant_id == tenant_id,
            Engagement.engagement_id == engagement_id,
        )
    )
    if engagement is None:
        raise EntityNotFoundError("Engagement not found.")
    return engagement


def _scoped_entity(session: Session, *, tenant_id: UUID, entity_id: UUID) -> ClientEntity:
    entity = session.scalar(
        select(ClientEntity).where(
            ClientEntity.tenant_id == tenant_id,
            ClientEntity.entity_id == entity_id,
        )
    )
    if entity is None:
        raise EntityNotFoundError("Entity not found.")
    return entity


def _note_number(icai_note: str) -> int | None:
    if not icai_note.startswith("NOTE_"):
        return None
    suffix = icai_note.removeprefix("NOTE_")
    digits = ""
    for character in suffix:
        if character.isdigit():
            digits += character
        else:
            break
    return int(digits) if digits else None


def _rounding_label(rounding_basis: str) -> str:
    labels = {
        "FULL_RUPEES": "Amount in Rs.",
        "HUNDREDS": "Amount in Rs. hundreds",
        "THOUSANDS": "Amount in Rs. thousands",
        "LAKHS": "Amount in Rs. lakhs",
        "MILLIONS": "Amount in Rs. millions",
        "CRORES": "Amount in Rs. crores",
    }
    return labels.get(rounding_basis, rounding_basis)


def _manual_field_blocker_code(note_number: int, field_name: str) -> str:
    labels = {
        (5, "security_terms"): "NOTE_5_SECURITY_TERMS_REQUIRED",
        (5, "repayment_terms"): "NOTE_5_REPAYMENT_TERMS_REQUIRED",
        (9, "msmed_details"): "NOTE_9_MSMED_DETAILS_REQUIRED",
        (9, "principal_outstanding"): "NOTE_9_MSMED_DETAILS_REQUIRED",
        (9, "interest_outstanding"): "NOTE_9_MSMED_DETAILS_REQUIRED",
        (9, "interest_paid"): "NOTE_9_MSMED_DETAILS_REQUIRED",
        (9, "payments_beyond_appointed_day"): "NOTE_9_MSMED_DETAILS_REQUIRED",
        (9, "interest_accrued_unpaid"): "NOTE_9_MSMED_DETAILS_REQUIRED",
        (9, "further_interest_due"): "NOTE_9_MSMED_DETAILS_REQUIRED",
        (11, "ppe_schedule"): "NOTE_11_PPE_SCHEDULE_REQUIRED",
        (6, "deferred_tax_schedule"): "NOTE_6_DEFERRED_TAX_SCHEDULE_REQUIRED",
        (27, "contingent_liabilities_details"): "NOTE_27_CONTINGENCIES_REQUIRED",
        (28, "related_party_parties"): "NOTE_28_RELATED_PARTIES_REQUIRED",
        (28, "related_party_transactions"): "NOTE_28_RELATED_PARTY_TRANSACTIONS_REQUIRED",
        (29, "events_after_reporting_period"): "NOTE_29_EVENTS_REQUIRED",
        (30, "segment_information"): "NOTE_30_SEGMENT_INFORMATION_REQUIRED",
    }
    return labels.get(
        (note_number, field_name),
        f"NOTE_{note_number}_{_path_safe_code_part(field_name)}_REQUIRED",
    )


def _path_safe_code_part(value: str) -> str:
    cleaned = re.sub(r"[^A-Z0-9]+", "_", value.upper()).strip("_")
    return cleaned or "FIELD"


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.isoformat()


def _optional_float(value: Decimal | None) -> float | None:
    return float(value) if value is not None else None
