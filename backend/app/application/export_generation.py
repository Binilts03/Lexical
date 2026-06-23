from __future__ import annotations

import hashlib
import json
import warnings
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from uuid import UUID, uuid4

from openpyxl import load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.worksheet import Worksheet
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, StyleSheet1, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.application.engagement_state import build_engagement_state
from app.application.ingestion import ObjectStorage
from app.application.official_workbook_sections import write_official_workbook_note_sections
from app.domain.schema_registry import validate_engagement_state
from app.persistence.models import (
    ClientEntity,
    Engagement,
    EngagementComplianceProfile,
    EngagementStateRecord,
    EngagementStatus,
    ExportFormat,
    ExportMode,
    ExportStatus,
    GeneratedExport,
    LedgerClassification,
)

MANDATORY_IMPORT_NOTICE = (
    "Important Notice to Preparers: This engine prepares financial statements from accounting "
    "data exported from your ERP or accounting software. All books of account must be finalised, "
    "all year-end adjustments must be passed, and all ledger balances must be verified and "
    "reconciled before importing data."
)

OFFICIAL_ICAI_TEMPLATE_CANDIDATES = (
    Path("docs/handoff/75640asb61187a.xlsx"),
    Path("D:/NCE_FS_Engine/75640asb61187a.xlsx"),
)

NOTE_2_POLICY_LABELS = (
    ("basis_of_preparation", "Basis of preparation"),
    ("use_of_estimates", "Use of estimates"),
    ("revenue_recognition", "Revenue recognition"),
    ("ppe_policy", "Property, plant and equipment"),
    ("depreciation_policy", "Depreciation and amortisation"),
    ("inventory_policy", "Inventories"),
    ("investments_policy", "Investments"),
    ("employee_benefits_policy", "Employee benefits"),
    ("borrowing_costs_policy", "Borrowing costs"),
    ("foreign_currency_policy", "Foreign currency transactions"),
    ("tax_policy", "Taxes on income"),
    ("provisions_policy", "Provisions and contingencies"),
    ("impairment_policy", "Impairment of assets"),
    ("related_party_policy", "Related party disclosures"),
    ("leases_policy", "Leases"),
    ("msme_disclosure", "MSME disclosures"),
    ("going_concern_disclosure", "Going concern"),
    ("changes_in_policies", "Changes in accounting policies"),
    ("other_policies", "Other significant policies"),
)


@dataclass(frozen=True)
class ExportValidation:
    passed: bool
    messages: list[str]


@dataclass(frozen=True)
class ExportGateRow:
    gate: str
    status: str
    detail: str


class CanonicalStateValidationError(RuntimeError):
    pass


def generate_engagement_export(
    session: Session,
    *,
    storage: ObjectStorage,
    tenant_id: UUID,
    engagement_id: UUID,
    export_format: ExportFormat,
    mode: ExportMode,
    generated_by: UUID,
) -> GeneratedExport:
    engagement = _lock_engagement_for_export(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )
    final_export_statuses = {EngagementStatus.APPROVED, EngagementStatus.EXPORTED}
    if mode == ExportMode.FINAL and engagement.status not in final_export_statuses:
        raise ValueError("Final export requires an approved engagement.")
    entity = _get_entity(session, tenant_id=tenant_id, entity_id=engagement.entity_id)
    compliance_profile = session.get(EngagementComplianceProfile, engagement_id)
    canonical_state = _validated_canonical_state(
        build_engagement_state(
            session,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
        )
    )
    classifications = _classifications(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )
    validation = validate_export_readiness(
        classifications=classifications,
        compliance_profile=compliance_profile,
        mode=mode,
        state_blockers=_state_error_blockers(canonical_state),
        note_review_blockers=_note_review_blockers(canonical_state, mode=mode),
    )
    if not validation.passed:
        raise ValueError("; ".join(validation.messages))
    if export_format == ExportFormat.XLSX:
        content = _build_xlsx_export(
            entity=entity,
            engagement=engagement,
            classifications=classifications,
            canonical_state=canonical_state,
            compliance_profile=compliance_profile,
            mode=mode,
            generated_by=generated_by,
        )
        extension = "xlsx"
    elif export_format == ExportFormat.PDF:
        content = _build_pdf_export(
            entity=entity,
            engagement=engagement,
            classifications=classifications,
            canonical_state=canonical_state,
            compliance_profile=compliance_profile,
            mode=mode,
            generated_by=generated_by,
        )
        extension = "pdf"
    else:
        raise ValueError(f"Unsupported export format: {export_format.value}.")
    export_id = uuid4()
    canonical_state_sha256 = _canonical_state_sha256(canonical_state)
    source_package_sha256 = _source_package_sha256(canonical_state)
    file_name = (
        f"{_safe_filename(entity.name)}_{engagement.period_end.isoformat()}_{mode.value}."
        f"{extension}"
    )
    object_key = (
        f"tenants/{tenant_id}/engagements/{engagement_id}/exports/{export_id}/{file_name}"
    )
    storage.put_bytes(object_key, content)
    export = GeneratedExport(
        export_id=export_id,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        export_format=export_format,
        mode=mode,
        status=ExportStatus.GENERATED,
        file_name=file_name,
        object_key=object_key,
        sha256_hex=hashlib.sha256(content).hexdigest(),
        canonical_state_sha256=canonical_state_sha256,
        source_package_sha256=source_package_sha256,
        byte_size=len(content),
        validation_summary="; ".join(validation.messages),
        generated_by=generated_by,
    )
    session.add(export)
    if mode == ExportMode.FINAL:
        engagement.status = EngagementStatus.EXPORTED
    session.commit()
    session.refresh(export)
    return export


def _canonical_state_sha256(canonical_state: dict) -> str:
    auditable_state = {
        key: value
        for key, value in canonical_state.items()
        if key != "export"
    }
    return _stable_payload_sha256(auditable_state)


def _source_package_sha256(canonical_state: dict) -> str:
    return _stable_payload_sha256(canonical_state.get("source_data", {}))


def _stable_payload_sha256(payload: object) -> str:
    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        default=str,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _lock_engagement_for_export(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
) -> Engagement:
    lock_supported = session.get_bind().dialect.name != "sqlite"
    engagement_stmt = select(Engagement).where(
        Engagement.tenant_id == tenant_id,
        Engagement.engagement_id == engagement_id,
    )
    state_stmt = select(EngagementStateRecord).where(
        EngagementStateRecord.tenant_id == tenant_id,
        EngagementStateRecord.engagement_id == engagement_id,
    )
    if lock_supported:
        engagement_stmt = engagement_stmt.with_for_update()
        state_stmt = state_stmt.with_for_update()
    engagement = session.scalar(engagement_stmt)
    if engagement is None:
        raise ValueError("Engagement not found.")
    session.scalar(state_stmt)
    return engagement


def _validated_canonical_state(canonical_state: dict) -> dict:
    try:
        return validate_engagement_state(canonical_state)
    except Exception as exc:
        raise CanonicalStateValidationError(
            "Canonical engagement state failed internal schema validation."
        ) from exc


def validate_export_readiness(
    *,
    classifications: list[LedgerClassification],
    compliance_profile: EngagementComplianceProfile | None = None,
    mode: ExportMode,
    state_blockers: list[str] | None = None,
    note_review_blockers: list[str] | None = None,
) -> ExportValidation:
    blockers: list[str] = []
    if not classifications:
        blockers.append("No classifications are available for export.")
    trial_balance_difference = sum(
        (row.closing_balance for row in classifications),
        Decimal("0.00"),
    )
    if classifications and trial_balance_difference != Decimal("0.00"):
        blockers.append(
            "Trial balance does not tally after classification; difference is "
            f"{trial_balance_difference:.2f}."
        )
    unclassified = [row.ledger_name for row in classifications if row.icai_note == "UNCLASSIFIED"]
    if unclassified:
        blockers.append(f"Unclassified ledgers remain: {', '.join(unclassified[:5])}.")
    pending_review = [row.ledger_name for row in classifications if row.requires_review]
    if mode == ExportMode.FINAL and pending_review:
        blockers.append(
            f"Final export blocked by pending reviews: {', '.join(pending_review[:5])}."
        )
    unconfirmed = [row.ledger_name for row in classifications if not row.confirmed]
    if mode == ExportMode.FINAL and unconfirmed:
        blockers.append(
            "Final export blocked by unconfirmed classifications: "
            f"{', '.join(unconfirmed[:5])}."
        )
    if mode == ExportMode.FINAL:
        blockers.extend(_final_compliance_blockers(compliance_profile))
        blockers.extend(note_review_blockers or [])
    blockers.extend(state_blockers or [])
    if blockers:
        return ExportValidation(passed=False, messages=blockers)
    return ExportValidation(passed=True, messages=["All export gates passed."])


def _state_error_blockers(state: dict) -> list[str]:
    return [
        f"{blocker['code']}: {blocker['message']}"
        for blocker in state["validations"]["hard_blockers"]
        if blocker["severity"] == "ERROR"
    ]


def _final_compliance_blockers(
    profile: EngagementComplianceProfile | None,
) -> list[str]:
    if profile is None:
        return ["Final export blocked: signatory, CA, and UDIN details are missing."]
    missing: list[str] = []
    required_fields = [
        ("entity signatory name", profile.entity_signatory_name),
        ("entity signatory designation", profile.entity_signatory_designation),
        ("entity signing place", profile.entity_signing_place),
        ("entity signing date", profile.entity_signing_date),
        ("CA name", profile.ca_name),
        ("CA membership number", profile.ca_membership_number),
        ("CA signing place", profile.ca_signing_place),
        ("CA signing date", profile.ca_signing_date),
        ("UDIN", profile.udin),
    ]
    for label, value in required_fields:
        if value is None or value == "":
            missing.append(label)
    if profile.ca_membership_number and not profile.ca_membership_number.isdigit():
        missing.append("valid 6-digit CA membership number")
    if profile.ca_membership_number and len(profile.ca_membership_number) != 6:
        missing.append("valid 6-digit CA membership number")
    if missing:
        return [f"Final export blocked: missing {', '.join(sorted(set(missing)))}."]
    return []


def _note_review_blockers(canonical_state: dict, *, mode: ExportMode) -> list[str]:
    if mode != ExportMode.FINAL:
        return []
    applicability = canonical_state.get("applicability", {})
    note_review = canonical_state.get("note_review", {})
    pending_notes: list[str] = []
    for number in range(1, 31):
        note_key = f"note_{number}"
        if not applicability.get(note_key):
            continue
        review = note_review.get(note_key, {})
        if not isinstance(review, dict) or review.get("status") != "APPROVED":
            pending_notes.append(str(number))
            continue
        sections = review.get("sections", {})
        if isinstance(sections, dict) and any(
            isinstance(section, dict) and section.get("status") != "APPROVED"
            for section in sections.values()
        ):
            pending_notes.append(str(number))
    if not pending_notes:
        return []
    return [
        "Final export blocked: applicable notes require reviewer approval: "
        f"{', '.join(pending_notes[:10])}."
    ]


def _build_xlsx_export(
    *,
    entity: ClientEntity,
    engagement: Engagement,
    classifications: list[LedgerClassification],
    canonical_state: dict,
    compliance_profile: EngagementComplianceProfile | None,
    mode: ExportMode,
    generated_by: UUID,
) -> bytes:
    workbook = _load_official_icai_template()
    _sanitize_official_template_workbook(workbook)
    note = workbook["Note"]
    balance_sheet = workbook["Balance Sheet"]
    profit_loss = workbook["Statement of P&L"]
    note_1_to_3 = workbook["Note 1 to 3"]
    note_detail = review = validations = None
    if mode == ExportMode.DRAFT:
        note_detail = _fresh_internal_sheet(workbook, "Canonical Note Detail")
        review = _fresh_internal_sheet(workbook, "Classification Review")
        validations = _fresh_internal_sheet(workbook, "Validation Gates")
    _write_note_landing_sheet(
        note,
        entity=entity,
        engagement=engagement,
        compliance_profile=compliance_profile,
        mode=mode,
        generated_by=generated_by,
    )
    _write_balance_sheet_face(
        balance_sheet,
        entity=entity,
        engagement=engagement,
        canonical_notes=canonical_state["notes"],
        statement=canonical_state["statements"]["balance_sheet"],
    )
    _write_profit_loss_face(
        profit_loss,
        entity=entity,
        engagement=engagement,
        canonical_notes=canonical_state["notes"],
        statement=canonical_state["statements"]["profit_and_loss"],
    )
    _write_note_1_to_3_sheet(
        note_1_to_3,
        entity=entity,
        engagement=engagement,
        compliance_profile=compliance_profile,
        canonical_notes=canonical_state["notes"],
    )
    write_official_workbook_note_sections(workbook, canonical_state["notes"])
    _apply_preparation_profile_visibility(
        workbook,
        canonical_state.get("entity", {}).get("preparation_profile", {}),
        canonical_state["notes"],
    )
    _apply_period_labels(workbook, engagement)
    if mode == ExportMode.DRAFT:
        assert note_detail is not None
        assert review is not None
        assert validations is not None
        _write_canonical_note_bucket_sheet(
            note_detail,
            "Canonical Note Detail",
            canonical_state["notes"],
            tuple(range(3, 31)),
        )
        _write_review_sheet(review, classifications)
        _write_validation_sheet(validations, classifications, compliance_profile, mode)
        note_detail.sheet_state = "hidden"
        review.sheet_state = "hidden"
        validations.sheet_state = "hidden"

    for sheet in (note_detail, review, validations):
        if sheet is None:
            continue
        sheet.freeze_panes = "A2"
        sheet.sheet_view.showGridLines = False
        for column in ("A", "B", "C", "D", "E", "F"):
            sheet.column_dimensions[column].width = 24

    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _load_official_icai_template():
    for candidate in OFFICIAL_ICAI_TEMPLATE_CANDIDATES:
        if candidate.exists():
            with warnings.catch_warnings():
                warnings.filterwarnings(
                    "ignore",
                    message=r"Print area cannot be set to Defined name: 'Balance Sheet'!\$A:\$F\.",
                    category=UserWarning,
                    module="openpyxl.reader.workbook",
                )
                return load_workbook(candidate, keep_links=False)
    searched = ", ".join(str(path) for path in OFFICIAL_ICAI_TEMPLATE_CANDIDATES)
    raise ValueError(
        f"Official ICAI illustrative workbook template is missing. Checked: {searched}."
    )


OFFICIAL_PRINT_AREAS = {
    "Balance Sheet": "$A$1:$F$46",
    "Statement of P&L": "$B$1:$F$48",
    "Note 1 to 3": "$A$2:$J$28",
    "Notes to BS 4 to 6": "$A$2:$L$67",
    "Notes to BS 7 to 10": "$A$1:$H$49",
    "Notes to BS 11": "$A$2:$L$66",
    "Notes to BS 12 to 18": "$A$1:$K$184",
    "Notes to P & L 19 to 26": "$A$1:$H$117",
}


def _sanitize_official_template_workbook(workbook) -> None:
    for name in list(workbook.defined_names):
        del workbook.defined_names[name]
    for sheet_name, print_area in OFFICIAL_PRINT_AREAS.items():
        if sheet_name in workbook.sheetnames:
            workbook[sheet_name].print_area = print_area


def _fresh_internal_sheet(workbook, title: str) -> Worksheet:
    if title in workbook.sheetnames:
        del workbook[title]
    return workbook.create_sheet(title)


def _build_pdf_export(
    *,
    entity: ClientEntity,
    engagement: Engagement,
    classifications: list[LedgerClassification],
    canonical_state: dict,
    compliance_profile: EngagementComplianceProfile | None,
    mode: ExportMode,
    generated_by: UUID,
) -> bytes:
    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=16 * mm,
        leftMargin=16 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title="NCE Financial Statements",
    )
    styles = getSampleStyleSheet()
    normal = styles["BodyText"]
    heading = styles["Heading1"]
    heading.fontName = "Times-Bold"
    heading.fontSize = 16
    heading.leading = 20
    styles["Heading2"].fontName = "Times-Bold"
    styles["Heading2"].fontSize = 11
    styles["Heading2"].leading = 14
    styles["Heading2"].spaceBefore = 8
    styles["Heading2"].spaceAfter = 4
    normal.fontName = "Helvetica"
    normal.fontSize = 9
    normal.leading = 12
    small = ParagraphStyle(
        "Small",
        parent=normal,
        fontSize=8,
        leading=10,
        textColor=colors.HexColor("#4A453D"),
    )
    notice = ParagraphStyle(
        "DraftNotice",
        parent=small,
        borderColor=colors.HexColor("#7A1F1F"),
        borderPadding=6,
        borderWidth=0.5,
        textColor=colors.HexColor("#7A1F1F"),
        leading=10,
    )
    story: list[object] = [
        Paragraph("NCE Financial Statement Pack", heading),
        Paragraph("Financial statements for non-corporate entities", small),
        Spacer(1, 8),
        Paragraph(f"Entity: {entity.name}", normal),
        Paragraph(f"Constitution: {entity.constitution}", normal),
        Paragraph(
            f"Period: {engagement.period_start.isoformat()} to {engagement.period_end.isoformat()}",
            normal,
        ),
        Paragraph(f"Export mode: {mode.value}", normal),
        Paragraph(f"Generated by: {generated_by}", small),
        Spacer(1, 8),
    ]
    if mode == ExportMode.DRAFT:
        story.extend([Paragraph(MANDATORY_IMPORT_NOTICE, notice), Spacer(1, 8)])
    story.extend(
        [
            PageBreak(),
            Paragraph("Balance Sheet", styles["Heading1"]),
            _pdf_balance_sheet_table(canonical_state["statements"]["balance_sheet"]),
            PageBreak(),
            Paragraph("Statement of Profit and Loss", styles["Heading1"]),
            _pdf_profit_loss_table(canonical_state["statements"]["profit_and_loss"]),
            PageBreak(),
            Paragraph("Notes Forming Part of the Financial Statements", styles["Heading1"]),
            _pdf_note_status_table(canonical_state["notes"]),
        ]
    )
    story.extend(_pdf_detailed_notes_story(canonical_state["notes"], styles))
    story.extend([PageBreak(), *_pdf_signoff_story(compliance_profile, styles)])
    if mode == ExportMode.DRAFT:
        story.extend(
            [
                PageBreak(),
                Paragraph("Draft Validation Gates", styles["Heading1"]),
                _pdf_validation_table(classifications, compliance_profile, mode),
            ]
        )
    document.build(
        story,
        onFirstPage=_pdf_page_frame(entity.name),
        onLaterPages=_pdf_page_frame(entity.name),
    )
    return buffer.getvalue()


def _pdf_page_frame(entity_name: str):
    def draw_page(canvas, document) -> None:  # noqa: ANN001
        canvas.saveState()
        canvas.setStrokeColor(colors.HexColor("#D6D0C4"))
        canvas.setLineWidth(0.25)
        canvas.line(document.leftMargin, 14 * mm, A4[0] - document.rightMargin, 14 * mm)
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor("#6B6258"))
        canvas.drawString(document.leftMargin, 9 * mm, entity_name[:72])
        canvas.drawRightString(A4[0] - document.rightMargin, 9 * mm, f"Page {document.page}")
        canvas.restoreState()

    return draw_page


def _write_note_landing_sheet(
    sheet: Worksheet,
    *,
    entity: ClientEntity,
    engagement: Engagement,
    compliance_profile: EngagementComplianceProfile | None,
    mode: ExportMode,
    generated_by: UUID,
) -> None:
    _title(sheet, "A1", "Illustrative Financial Statements for Non-Corporate Entity")
    rows = [
        ("Entity", entity.name),
        ("Constitution", entity.constitution),
        ("Period", f"{engagement.period_start.isoformat()} to {engagement.period_end.isoformat()}"),
        ("Export mode", mode.value),
        ("Generated at", datetime.now(UTC).isoformat()),
        ("Generated by", str(generated_by)),
    ]
    for index, row in enumerate(rows, start=3):
        sheet.cell(row=index, column=1, value=row[0])
        sheet.cell(row=index, column=2, value=row[1])
    sheet["A10"] = "Workbook basis"
    sheet["B10"] = (
        "Generated in the sheet structure of the ICAI illustrative format for NCE "
        "financial statements."
    )
    sheet["A11"] = "Draft notice" if mode == ExportMode.DRAFT else "Final export basis"
    sheet["B11"] = MANDATORY_IMPORT_NOTICE if mode == ExportMode.DRAFT else "Final export."
    sheet["B10"].alignment = Alignment(wrap_text=True, vertical="top")
    sheet["B11"].alignment = Alignment(wrap_text=True, vertical="top")
    sheet.row_dimensions[10].height = 48
    sheet.row_dimensions[11].height = 72
    signoff_rows = _signoff_rows(compliance_profile)
    start_row = 13
    sheet.cell(row=start_row, column=1, value="Sign-off details")
    sheet.cell(row=start_row, column=1).font = Font(bold=True)
    for offset, (label, value) in enumerate(signoff_rows, start=1):
        sheet.cell(row=start_row + offset, column=1, value=label)
        sheet.cell(row=start_row + offset, column=2, value=value)
    _style_header_row(sheet, 1, 2)


def _write_note_1_to_3_sheet(
    sheet: Worksheet,
    *,
    entity: ClientEntity,
    engagement: Engagement,
    compliance_profile: EngagementComplianceProfile | None,
    canonical_notes: dict,
) -> None:
    current_date = _display_date(engagement.period_end)
    previous_date = _display_date(_previous_period_end(engagement))
    opening_date = _display_date(engagement.period_start)
    note_1 = canonical_notes["note_1"]
    note_2 = canonical_notes["note_2"]
    note_3 = canonical_notes["note_3"]

    sheet["A2"] = entity.name
    sheet["A3"] = (
        "Notes forming part of the Financial Statements for the year ended, "
        f"{current_date}"
    )
    sheet["A5"] = "Note - 1 Brief about the entity"
    _merge_row_for_note_text(sheet, 6)
    sheet["A6"] = _brief_entity_text(entity, note_1)
    sheet["A7"] = "Note - 2 Significant Accounting Policies"
    _merge_row_for_note_text(sheet, 8)
    sheet["A8"] = _compact_policy_text(note_2)
    note_3_title = note_3.get("title", "Owners' Capital Account")
    sheet["A9"] = f"Note - 3 {note_3_title}"
    sheet["A10"] = note_3.get("note_3a", {}).get("label", "Owners' Capital Account")
    sheet["D12"] = f"As at {opening_date} (Opening Balance)"
    sheet["J12"] = f"As at {current_date} (Closing Balance)"
    sheet["D18"] = f"As at {previous_date}"

    for row_number in range(13, 17):
        for column in range(2, 10):
            sheet.cell(row=row_number, column=column, value=None)
    partners = (
        note_3.get("note_3a", {}).get("partners", [])
        if isinstance(note_3.get("note_3a"), dict)
        else []
    )
    for row_number, partner in enumerate(partners[:4], start=13):
        if not isinstance(partner, dict):
            continue
        sheet.cell(row=row_number, column=1, value=row_number - 12)
        sheet.cell(row=row_number, column=2, value=partner.get("name"))
        sheet.cell(row=row_number, column=3, value=_amount(partner.get("profit_share_pct")))
        sheet.cell(row=row_number, column=4, value=_amount(partner.get("opening_balance")))
        sheet.cell(row=row_number, column=5, value=_amount(partner.get("capital_introduced")))
        sheet.cell(row=row_number, column=6, value=_amount(partner.get("remuneration_cy")))
        sheet.cell(row=row_number, column=7, value=_amount(partner.get("interest_cy")))
        sheet.cell(row=row_number, column=8, value=_amount(partner.get("withdrawals_cy")))
        sheet.cell(row=row_number, column=9, value=_amount(partner.get("share_of_profit_loss_cy")))
        sheet.cell(
            row=row_number,
            column=10,
            value=(
                f"=D{row_number}+E{row_number}+F{row_number}+G{row_number}"
                f"-H{row_number}+I{row_number}"
            ),
        )

    sheet["A18"] = f"As at {previous_date}"
    if note_3.get("note_3b", {}).get("visible") is False:
        for row_number in range(20, 29):
            sheet.row_dimensions[row_number].hidden = True
    else:
        sheet["D22"] = f"As at {opening_date} (Opening Balance)"
        sheet["J22"] = f"As at {current_date} (Closing Balance)"
        sheet["A28"] = f"As at {previous_date}"
    _style_open_note_sheet(sheet)


def _write_canonical_note_bucket_sheet(
    sheet: Worksheet,
    title: str,
    canonical_notes: dict,
    note_numbers: tuple[int, ...],
) -> None:
    _title(sheet, "A1", title)
    sheet["A2"] = "Notes forming part of the Financial Statements"
    row_number = 4
    for note_number in note_numbers:
        note = canonical_notes[f"note_{note_number}"]
        row_number = _write_canonical_note_rows(
            sheet,
            start_row=row_number,
            note_number=note_number,
            note=note,
        )
        row_number += 2
    _style_open_note_sheet(sheet)


def _display_date(value: date) -> str:
    return value.strftime("%d-%m-%Y")


def _merge_row_for_note_text(sheet: Worksheet, row_number: int) -> None:
    range_string = f"A{row_number}:J{row_number}"
    if range_string not in {str(merged_range) for merged_range in sheet.merged_cells.ranges}:
        sheet.merge_cells(range_string)
    cell = sheet.cell(row=row_number, column=1)
    cell.alignment = Alignment(wrap_text=True, vertical="top")
    sheet.row_dimensions[row_number].height = 45 if row_number == 6 else 120


def _previous_period_end(engagement: Engagement) -> date:
    period_start = getattr(engagement, "period_start", None)
    if period_start is not None:
        return period_start - timedelta(days=1)
    period_end = engagement.period_end
    return date(period_end.year - 1, period_end.month, period_end.day)


def _brief_entity_text(entity: ClientEntity, note_1: dict) -> str:
    parts = [
        f"{entity.name} is a {entity.constitution} engaged in {entity.nature_of_business}.",
        str(note_1.get("principal_activity") or "").strip(),
        str(note_1.get("registration_details_narrative") or "").strip(),
    ]
    return " ".join(part for part in parts if part).strip()


def _compact_policy_text(note_2: dict) -> str:
    policies = []
    for label, disclosure in _note_2_policy_rows(note_2):
        if not disclosure:
            continue
        policies.append(f"{label}: {disclosure}")
    return " | ".join(policies)


def _apply_preparation_profile_visibility(workbook, profile: dict, notes: dict) -> None:
    operations = profile.get("operations", {}) if isinstance(profile, dict) else {}
    if not isinstance(operations, dict):
        return
    pl_notes = workbook["Notes to P & L 19 to 26"]
    statement = workbook["Statement of P&L"]
    bs_notes = workbook["Notes to BS 12 to 18"]
    balance_sheet = workbook["Balance Sheet"]

    if operations.get("sells_goods") is False and _note_category_amount(
        notes["note_19"],
        "sale_of_products",
    ) == 0:
        pl_notes.row_dimensions[6].hidden = True
    if operations.get("provides_services") is False and _note_category_amount(
        notes["note_19"],
        "sale_of_services",
    ) == 0:
        pl_notes.row_dimensions[7].hidden = True
    if operations.get("has_inventory") is False and _amount(
        notes["note_15"].get("inventory_breakup", {}).get("total_cy")
    ) == 0:
        for row_number in range(131, 141):
            bs_notes.row_dimensions[row_number].hidden = True
        balance_sheet.row_dimensions[40].hidden = True
    if operations.get("has_inventory") is False and _amount(
        notes["note_22"].get("change_in_inventory_cy")
    ) == 0:
        for row_number in range(50, 64):
            pl_notes.row_dimensions[row_number].hidden = True
        statement.row_dimensions[13].hidden = True
    if (
        operations.get("sells_goods") is False
        and operations.get("trades_goods") is False
        and operations.get("manufactures_goods") is False
        and _amount(notes["note_21"].get("total_cy")) == 0
    ):
        for row_number in range(21, 49):
            pl_notes.row_dimensions[row_number].hidden = True
        statement.row_dimensions[11].hidden = True
        statement.row_dimensions[12].hidden = True


def _note_category_amount(note: dict, category: str) -> Decimal:
    return _amount(note.get("categories", {}).get(category))


def _apply_period_labels(workbook, engagement: Engagement) -> None:
    current_date = _display_date(engagement.period_end)
    previous_date = _display_date(_previous_period_end(engagement))
    opening_date = _display_date(engagement.period_start)
    replacements = (
        ("31st March, 20XX", current_date),
        ("31st March 20XX", current_date),
        ("31 March 20XX", current_date),
        ("31-March-20XX", current_date),
        ("31 March 20X2", current_date),
        ("31 March 20X1", previous_date),
        ("1st April 20XX", opening_date),
        ("1 April 20X1", opening_date),
        (
            "1 April 20X0",
            _display_date(engagement.period_start.replace(year=engagement.period_start.year - 1)),
        ),
        ("Previous Year (PY)", f"As at {previous_date}"),
        ("Previous year", previous_date),
    )
    for sheet in workbook.worksheets:
        for row in sheet.iter_rows():
            for cell in row:
                value = cell.value
                if not isinstance(value, str):
                    continue
                updated = value
                if "31-March-20XX" in updated and cell.column in {10, 11}:
                    updated = updated.replace("31-March-20XX", previous_date)
                for old, new in replacements:
                    updated = updated.replace(old, new)
                cell.value = updated


def _write_canonical_note_rows(
    sheet: Worksheet,
    *,
    start_row: int,
    note_number: int,
    note: dict,
) -> int:
    sheet.cell(row=start_row, column=1, value=f"Note - {note_number} {note['title']}")
    sheet.cell(row=start_row, column=1).font = Font(bold=True)
    header_row = start_row + 1
    headers = ("Section", "Line item", "Current year", "Previous year", "Source / Status")
    for column, header in enumerate(headers, start=1):
        sheet.cell(row=header_row, column=column, value=header)
    payload_rows = _canonical_note_payload_rows(note)
    for row_number, row in enumerate(payload_rows, start=header_row + 1):
        sheet.cell(row=row_number, column=1, value=row["section"])
        sheet.cell(row=row_number, column=2, value=row["line_item"])
        sheet.cell(row=row_number, column=3, value=row["current_year"])
        sheet.cell(row=row_number, column=4, value=row["previous_year"])
        sheet.cell(row=row_number, column=5, value=row["status"])
    if not payload_rows:
        sheet.cell(row=header_row + 1, column=1, value="Schedule")
        sheet.cell(row=header_row + 1, column=2, value="No applicable rows")
        sheet.cell(row=header_row + 1, column=5, value="Not applicable")
    total_row = header_row + max(1, len(payload_rows)) + 1
    sheet.cell(row=total_row, column=1, value=f"Total Note {note_number}")
    sheet.cell(row=total_row, column=3, value=float(note.get("total_cy") or 0))
    sheet.cell(row=total_row, column=4, value=note.get("total_py"))
    sheet.cell(row=total_row, column=5, value=_canonical_note_status(note))
    _style_table(sheet, header_row=header_row, total_row=total_row)
    return total_row


def _canonical_note_payload_rows(note: dict) -> list[dict]:
    rows: list[dict] = []
    for missing_field in note.get("missing_manual_fields", []):
        rows.append(
            _canonical_row(
                section="Missing manual data",
                line_item=missing_field,
                status="Required",
            )
        )
    for error in note.get("validation_errors", []):
        rows.append(
            _canonical_row(
                section="Validation",
                line_item=f"{error.get('code', '')}: {error.get('message', '')}".strip(": "),
                status="Blocked",
            )
        )
    for key, value in note.items():
        if key in {
            "title",
            "visible",
            "rows",
            "required_manual_fields",
            "manual_fields",
            "missing_manual_fields",
            "validation_errors",
            "total_cy",
            "total_py",
        }:
            continue
        _append_canonical_payload(rows, _human_label(key), value)
    for row in note.get("rows", []):
        rows.append(
            _canonical_row(
                section="Classified ledgers",
                line_item=str(row.get("ledger_name", "")),
                current=row.get("closing_balance"),
                status="Pending review" if row.get("requires_review") else "Mapped",
            )
        )
    return rows


def _append_canonical_payload(rows: list[dict], section: str, value: object) -> None:
    if isinstance(value, dict):
        if any(isinstance(item, dict | list) for item in value.values()):
            for key, nested_value in value.items():
                _append_canonical_payload(
                    rows,
                    f"{section} - {_human_label(str(key))}",
                    nested_value,
                )
            return
        row = _row_from_dict(section, value)
        if row is not None:
            rows.append(row)
            return
        if value and all(_is_number_like(item) for item in value.values()):
            for key, amount in value.items():
                rows.append(
                    _canonical_row(
                        section=section,
                        line_item=_human_label(str(key)),
                        current=amount,
                        status="Computed",
                    )
                )
            return
        for key, nested_value in value.items():
            _append_canonical_payload(rows, f"{section} - {_human_label(str(key))}", nested_value)
        return
    if isinstance(value, list):
        for index, item in enumerate(value, start=1):
            _append_canonical_payload(rows, f"{section} #{index}", item)
        return
    if _is_number_like(value):
        rows.append(
            _canonical_row(
                section=section,
                line_item="Amount",
                current=value,
                status="Computed",
            )
        )
        return
    if isinstance(value, str) and value.strip():
        rows.append(
            _canonical_row(
                section=section,
                line_item=value.strip(),
                status="Disclosure",
            )
        )
        return
    if isinstance(value, bool):
        rows.append(
            _canonical_row(
                section=section,
                line_item="Yes" if value else "No",
                status="Disclosure",
            )
        )


def _row_from_dict(section: str, value: dict) -> dict | None:
    amount_keys = (
        "amount_cy",
        "closing_balance",
        "total_closing_cy",
        "net_block_cy",
        "closing_cy",
        "closing_value",
        "book_value",
        "principal_outstanding",
    )
    current_key = next((key for key in amount_keys if key in value), None)
    if current_key is None:
        return None
    label = _row_label_from_dict(section, value)
    return _canonical_row(
        section=section,
        line_item=label,
        current=value.get(current_key),
        previous=(
            value.get("amount_py")
            or value.get("total_closing_py")
            or value.get("py_closing_balance")
        ),
        status=str(value.get("source", "Schedule")),
    )


def _row_label_from_dict(section: str, value: dict) -> str:
    primary = next(
        (
            str(value[key]).strip()
            for key in (
                "ledger_name",
                "description",
                "name",
                "lender_name",
                "party_name",
                "item_name",
                "category",
                "segment_name",
            )
            if value.get(key)
        ),
        _human_label(section.rsplit(" - ", maxsplit=1)[-1]),
    )
    qualifiers = [
        str(value[key]).strip()
        for key in ("relationship", "nature", "financial_effect")
        if value.get(key) and str(value[key]).strip() != primary
    ]
    if qualifiers:
        return f"{primary} - {' - '.join(qualifiers)}"
    return primary


def _canonical_row(
    *,
    section: str,
    line_item: str,
    current: object | None = None,
    previous: object | None = None,
    status: str,
) -> dict:
    return {
        "section": section,
        "line_item": line_item,
        "current_year": _xlsx_amount(current),
        "previous_year": _xlsx_amount(previous),
        "status": status,
    }


def _canonical_note_status(note: dict) -> str:
    if note.get("validation_errors"):
        return "Blocked by validation"
    if note.get("missing_manual_fields"):
        return "Manual data required"
    if note.get("visible"):
        return "Prepared"
    return "Not applicable"


def _xlsx_amount(value: object | None) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, dict | list | tuple | set):
        return None
    if isinstance(value, int | float | Decimal):
        return float(value)
    try:
        return float(str(value))
    except ValueError:
        return None


def _is_number_like(value: object) -> bool:
    return _xlsx_amount(value) is not None


def _human_label(value: str) -> str:
    return value.replace("_", " ").strip().title()


def _write_note_rows(
    sheet: Worksheet,
    *,
    start_row: int,
    classifications: list[LedgerClassification],
    note_prefixes: tuple[str, ...],
) -> int:
    sheet.cell(row=start_row, column=1, value="ICAI note")
    sheet.cell(row=start_row, column=2, value="Ledger / line item")
    sheet.cell(row=start_row, column=3, value="Current year")
    sheet.cell(row=start_row, column=4, value="Previous year")
    sheet.cell(row=start_row, column=5, value="Review status")
    rows = [
        classification
        for classification in classifications
        if classification.icai_note.startswith(note_prefixes)
    ]
    for row_number, classification in enumerate(rows, start=start_row + 1):
        sheet.cell(row=row_number, column=1, value=classification.icai_note)
        sheet.cell(row=row_number, column=2, value=classification.ledger_name)
        sheet.cell(row=row_number, column=3, value=float(classification.closing_balance))
        sheet.cell(row=row_number, column=4, value=0)
        sheet.cell(
            row=row_number,
            column=5,
            value="Pending review" if classification.requires_review else "Mapped",
        )
    total_row = max(start_row + 1, start_row + 1 + len(rows))
    sheet.cell(row=total_row, column=1, value="Total")
    sheet.cell(row=total_row, column=3, value=f"=SUM(C{start_row + 1}:C{total_row - 1})")
    sheet.cell(row=total_row, column=4, value=f"=SUM(D{start_row + 1}:D{total_row - 1})")
    _style_table(sheet, header_row=start_row, total_row=total_row)
    return total_row


def _style_open_note_sheet(sheet: Worksheet) -> None:
    for column in ("A", "B", "C", "D", "E"):
        sheet.column_dimensions[column].width = 24
    for row in sheet.iter_rows():
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)


def _signoff_rows(
    profile: EngagementComplianceProfile | None,
) -> list[tuple[str, str]]:
    if profile is None:
        return [("Status", "Sign-off profile not captured")]
    return [
        ("Entity signatory", profile.entity_signatory_name or ""),
        ("Entity designation", profile.entity_signatory_designation or ""),
        ("Entity signing place", profile.entity_signing_place or ""),
        ("Entity signing date", str(profile.entity_signing_date or "")),
        ("CA name", profile.ca_name or ""),
        ("CA membership number", profile.ca_membership_number or ""),
        ("Firm registration number", profile.firm_registration_number or ""),
        ("CA signing place", profile.ca_signing_place or ""),
        ("CA signing date", str(profile.ca_signing_date or "")),
        ("UDIN", profile.udin or ""),
        ("No MSME amounts due", "Yes" if profile.msme_no_amounts_due else "No"),
        ("MSME principal outstanding", _format_decimal(profile.msme_principal_outstanding)),
        ("MSME interest outstanding", _format_decimal(profile.msme_interest_outstanding)),
    ]


def _pdf_signoff_story(
    profile: EngagementComplianceProfile | None,
    styles: StyleSheet1,
) -> list[object]:
    rows = [["Field", "Value"], *[list(row) for row in _signoff_rows(profile)]]
    return [
        Paragraph("Sign-off Details", styles["Heading2"]),
        _styled_pdf_table(rows),
        Spacer(1, 10),
    ]


def _pdf_balance_sheet_table(statement: dict) -> Table:
    rows = [
        ["Line item", "Current year", "Previous year", "Status"],
        [
            "Owners' funds",
            _format_decimal(_decimal_amount(statement.get("owners_funds_total_cy"))),
            "-",
            "Prepared from notes",
        ],
        [
            "Non-current liabilities",
            _format_decimal(_decimal_amount(statement.get("non_current_liabilities_total_cy"))),
            "-",
            "Prepared from notes",
        ],
        [
            "Current liabilities",
            _format_decimal(_decimal_amount(statement.get("current_liabilities_total_cy"))),
            "-",
            "Prepared from notes",
        ],
        [
            "Total liabilities",
            _format_decimal(_decimal_amount(statement.get("total_liabilities_cy"))),
            "-",
            "Computed",
        ],
        [
            "Non-current assets",
            _format_decimal(_decimal_amount(statement.get("non_current_assets_total_cy"))),
            "-",
            "Prepared from notes",
        ],
        [
            "Current assets",
            _format_decimal(_decimal_amount(statement.get("current_assets_total_cy"))),
            "-",
            "Prepared from notes",
        ],
        [
            "Total assets",
            _format_decimal(_decimal_amount(statement.get("total_assets_cy"))),
            "-",
            "Computed",
        ],
        [
            "Balance difference",
            _format_decimal(_decimal_amount(statement.get("balance_difference_cy"))),
            "-",
            "Validation input",
        ],
    ]
    return _styled_pdf_table(rows)


def _pdf_profit_loss_table(statement: dict) -> Table:
    rows = [
        ["Line item", "Current year", "Previous year", "Status"],
        [
            "Revenue from operations",
            _format_decimal(_decimal_amount(statement.get("revenue_from_operations_cy"))),
            "-",
            "Prepared from notes",
        ],
        [
            "Other income",
            _format_decimal(_decimal_amount(statement.get("other_income_cy"))),
            "-",
            "Prepared from notes",
        ],
        [
            "Total income",
            _format_decimal(_decimal_amount(statement.get("total_income_cy"))),
            "-",
            "Computed",
        ],
        [
            "Total expenses",
            _format_decimal(_decimal_amount(statement.get("total_expenses_cy"))),
            "-",
            "Prepared from notes",
        ],
        [
            "Profit before tax",
            _format_decimal(_decimal_amount(statement.get("profit_before_tax_cy"))),
            "-",
            "Computed",
        ],
        [
            "Profit/(loss) for the year",
            _format_decimal(_decimal_amount(statement.get("profit_loss_for_year_cy"))),
            "-",
            "Computed",
        ],
    ]
    return _styled_pdf_table(rows)


def _pdf_note_status_table(notes: dict) -> Table:
    rows = [["Note", "Current year", "Previous year", "Status"]]
    rows.append(["Note 1 - Brief about the entity", "-", "-", "Prepared"])
    rows.append(["Note 2 - Summary of significant accounting policies", "-", "-", "Prepared"])
    for number in range(3, 31):
        note = notes[f"note_{number}"]
        if not note.get("visible") and not note.get("missing_manual_fields"):
            continue
        rows.append(
            [
                f"Note {number} - {note['title']}",
                _format_decimal(_decimal_amount(note.get("total_cy"))),
                "-",
                _canonical_note_status(note),
            ]
        )
    if len(rows) == 1:
        rows.append(["No applicable notes", "-", "-", "Not applicable"])
    return _styled_pdf_table(rows)


def _pdf_detailed_notes_story(notes: dict, styles: StyleSheet1) -> list[object]:
    story: list[object] = []
    note_1 = notes["note_1"]
    note_2 = notes["note_2"]
    story.extend(
        [
            Spacer(1, 10),
            Paragraph("Note 1 - Brief about the entity", styles["Heading2"]),
            _styled_pdf_table(
                [
                    ["Field", "Value"],
                    ["Brief about entity", str(note_1.get("brief_about_entity", ""))],
                    ["Constitution", str(note_1.get("constitution_text", ""))],
                    ["Principal activity", str(note_1.get("principal_activity", ""))],
                    [
                        "Registration details",
                        str(note_1.get("registration_details_narrative", "")),
                    ],
                ]
            ),
            Spacer(1, 10),
            Paragraph("Note 2 - Summary of significant accounting policies", styles["Heading2"]),
            _styled_pdf_table([["Policy", "Disclosure"], *_note_2_policy_rows(note_2)]),
        ]
    )
    for number in range(3, 31):
        note = notes[f"note_{number}"]
        if not note.get("visible") and not note.get("missing_manual_fields"):
            continue
        if number in {11, 17, 27}:
            story.append(PageBreak())
        story.extend(
            [
                Spacer(1, 10),
                Paragraph(f"Note {number} - {note['title']}", styles["Heading2"]),
                _pdf_note_detail_table(note),
            ]
        )
    return story


def _note_2_policy_rows(note_2: dict) -> list[list[str]]:
    rows: list[list[str]] = []
    for key, label in NOTE_2_POLICY_LABELS:
        value = note_2.get(key)
        if value is None:
            continue
        disclosure = str(value).strip()
        if not disclosure:
            continue
        rows.append([label, disclosure])
    if rows:
        return rows
    return [["Basis of preparation", "Pending preparer accounting policy disclosure."]]


def _pdf_note_detail_table(note: dict) -> Table:
    rows = [["Section", "Line item", "Current year", "Status"]]
    for row in _canonical_note_payload_rows(note):
        rows.append(
            [
                str(row["section"]),
                str(row["line_item"]),
                _format_optional_amount(row["current_year"]),
                str(row["status"]),
            ]
        )
    if len(rows) == 1:
        rows.append(["Schedule", "No applicable rows", "-", _canonical_note_status(note)])
    rows.append(
        [
            "Total",
            str(note["title"]),
            _format_decimal(_decimal_amount(note.get("total_cy"))),
            _canonical_note_status(note),
        ]
    )
    return _styled_pdf_table(rows)


def _pdf_validation_table(
    classifications: list[LedgerClassification],
    compliance_profile: EngagementComplianceProfile | None,
    mode: ExportMode,
) -> Table:
    rows = [["Gate", "Status", "Detail"]]
    rows.extend(
        [
            [gate.gate, gate.status, gate.detail]
            for gate in _validation_gate_rows(classifications, compliance_profile, mode)
        ]
    )
    return _styled_pdf_table(rows)


def _styled_pdf_table(rows: list[list[str]]) -> Table:
    table = Table(rows, repeatRows=1, hAlign="LEFT", colWidths=_pdf_table_widths(rows))
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#26211B")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#FBF7EF")),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#D6D0C4")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("LEADING", (0, 0), (-1, -1), 10),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("ROWBACKGROUNDS", (0, 1), (-1, -2), [colors.white, colors.HexColor("#FBF7EF")]),
            ]
        )
    )
    return table


def _pdf_table_widths(rows: list[list[str]]) -> list[float] | None:
    if not rows:
        return None
    column_count = len(rows[0])
    if column_count == 2:
        return [45 * mm, 120 * mm]
    if column_count == 3:
        return [55 * mm, 55 * mm, 55 * mm]
    if column_count == 4:
        return [42 * mm, 72 * mm, 28 * mm, 28 * mm]
    return None


def _write_balance_sheet_face(
    sheet: Worksheet,
    *,
    entity: ClientEntity,
    engagement: Engagement,
    canonical_notes: dict,
    statement: dict,
) -> None:
    current_date = _display_date(engagement.period_end)
    previous_date = _display_date(_previous_period_end(engagement))
    sheet["A1"] = f"Name of the Non-Corporate Entity {entity.name}"
    sheet["A2"] = f"Balance Sheet as at {current_date}"
    sheet["D3"] = "(Amount in Rs.)"
    sheet["B4"] = "Particulars"
    sheet["C4"] = "Note"
    sheet["D4"] = current_date
    sheet["F4"] = previous_date

    values = {
        8: _abs_note_total(canonical_notes["note_3"].get("note_3a", {}), "total_closing_cy"),
        9: _abs_note_total(canonical_notes["note_3"].get("note_3b", {}), "total_closing_cy"),
        10: _abs_note_total(canonical_notes["note_4"], "total_cy"),
        13: _amount(statement.get("non_current_liabilities_total_cy"))
        - _amount(canonical_notes["note_6"].get("net_deferred_tax_liability_cy"))
        - _abs_note_total(canonical_notes["note_7"], "total_cy")
        - _bucket_amount(canonical_notes["note_8"], "long_term"),
        14: max(_amount(canonical_notes["note_6"].get("net_deferred_tax_liability_cy")), 0),
        15: _abs_note_total(canonical_notes["note_7"], "total_cy"),
        16: _bucket_amount(canonical_notes["note_8"], "long_term"),
        19: _amount(canonical_notes["note_5"].get("short_term_total_cy")),
        20: _abs_note_total(canonical_notes["note_9"], "total_cy"),
        21: _abs_note_total(canonical_notes["note_10"], "total_cy"),
        22: _bucket_amount(canonical_notes["note_8"], "short_term"),
        29: _amount(
            canonical_notes["note_11"]
            .get("tangible_assets", {})
            .get("total", {})
            .get("net_block_cy")
        ),
        30: _amount(
            canonical_notes["note_11"]
            .get("intangible_assets", {})
            .get("total", {})
            .get("net_block_cy")
        ),
        31: _amount(canonical_notes["note_11"].get("cwip", {}).get("closing_cy")),
        32: _amount(
            canonical_notes["note_11"]
            .get("intangible_assets_under_development", {})
            .get("closing_cy")
        ),
        33: _amount(
            canonical_notes["note_12"].get("section_totals", {}).get("non_current", {}).get(
                "total_cy"
            )
        ),
        34: abs(min(_amount(canonical_notes["note_6"].get("net_deferred_tax_liability_cy")), 0)),
        35: _loan_advance_amount(canonical_notes["note_13"], "long_term"),
        36: _abs_note_total(canonical_notes["note_14"], "total_cy"),
        39: _amount(
            canonical_notes["note_12"].get("section_totals", {}).get("current", {}).get(
                "total_cy"
            )
        ),
        40: _amount(canonical_notes["note_15"].get("inventory_breakup", {}).get("total_cy")),
        41: _amount(canonical_notes["note_16"].get("net_total_cy")),
        42: _amount(canonical_notes["note_17"].get("cash_and_cash_equivalents", {}).get("total_cy"))
        + _amount(canonical_notes["note_17"].get("other_bank_balances", {}).get("total_cy")),
        43: _loan_advance_amount(canonical_notes["note_13"], "short_term"),
        44: _abs_note_total(canonical_notes["note_18"], "total_cy"),
    }
    # Long-term borrowings are separately disclosed in Note 5.
    values[13] = _amount(canonical_notes["note_5"].get("long_term_total_cy"))
    for row_number, value in values.items():
        sheet.cell(row=row_number, column=4, value=float(value))
        sheet.cell(row=row_number, column=6, value=0)

    formulas = {
        11: "=SUM(D8:D10)",
        17: "=SUM(D13:D16)",
        23: "=SUM(D19:D22)",
        24: "=D11+D17+D23",
        37: "=SUM(D29:D36)",
        45: "=SUM(D39:D44)",
        46: "=D37+D45",
    }
    for row_number, formula in formulas.items():
        sheet.cell(row=row_number, column=4, value=formula)
        sheet.cell(row=row_number, column=6, value=formula.replace("D", "F"))


def _write_profit_loss_face(
    sheet: Worksheet,
    *,
    entity: ClientEntity,
    engagement: Engagement,
    canonical_notes: dict,
    statement: dict,
) -> None:
    current_date = _display_date(engagement.period_end)
    previous_date = _display_date(_previous_period_end(engagement))
    sheet["A1"] = f"Name of the Non-Corporate Entity {entity.name}"
    sheet["A2"] = (
        "Statement of Profit and Loss for the year ended "
        f"{current_date}"
    )
    sheet["D4"] = "(Amount in Rs.)"
    sheet["B5"] = "Particulars"
    sheet["C5"] = "Note"
    sheet["D5"] = current_date
    sheet["F5"] = previous_date
    values = {
        6: _abs_note_total(canonical_notes["note_19"], "total_cy"),
        7: _abs_note_total(canonical_notes["note_20"], "total_cy"),
        11: _amount(canonical_notes["note_21"].get("material_consumed_total_cy")),
        12: _amount(
            canonical_notes["note_21"].get("purchases_of_stock_in_trade", {}).get("total_cy")
        ),
        13: _amount(canonical_notes["note_22"].get("change_in_inventory_cy")),
        14: _abs_note_total(canonical_notes["note_23"], "total_cy"),
        15: _abs_note_total(canonical_notes["note_24"], "total_cy"),
        16: _abs_note_total(canonical_notes["note_25"], "total_cy"),
        17: _abs_note_total(canonical_notes["note_26"], "total_cy"),
        22: 0,
        26: 0,
        30: _amount(statement.get("partners_remuneration_cy")),
        33: _amount(statement.get("current_tax_cy")),
        34: 0,
        35: _amount(statement.get("deferred_tax_cy")),
        39: 0,
        40: 0,
    }
    for row_number, value in values.items():
        sheet.cell(row=row_number, column=4, value=float(value))
        sheet.cell(row=row_number, column=6, value=0)
    formulas = {
        8: "=D6+D7",
        18: "=SUM(D11:D17)",
        20: "=D8-D18",
        24: "=D20-D22",
        28: "=D24-D26",
        31: "=D28-D30",
        36: "=SUM(D33:D35)",
        38: "=D31-D36",
        42: "=D39-D40",
        44: "=D38+D42",
    }
    for row_number, formula in formulas.items():
        sheet.cell(row=row_number, column=4, value=formula)
        sheet.cell(row=row_number, column=6, value=formula.replace("D", "F"))


def _amount(value: object) -> Decimal:
    if value in {None, ""}:
        return Decimal("0.00")
    return Decimal(str(value))


def _abs_note_total(note: dict, key: str) -> Decimal:
    return abs(_amount(note.get(key)))


def _bucket_amount(note: dict, bucket_name: str) -> Decimal:
    bucket = note.get("buckets", {}).get(bucket_name, {})
    if not isinstance(bucket, dict):
        return Decimal("0.00")
    return sum((_amount(value) for value in bucket.values()), Decimal("0.00"))


def _loan_advance_amount(note: dict, prefix: str) -> Decimal:
    buckets = note.get("buckets", {})
    if not isinstance(buckets, dict):
        return Decimal("0.00")
    return sum(
        (
            sum((_amount(value) for value in bucket.values()), Decimal("0.00"))
            for name, bucket in buckets.items()
            if str(name).startswith(prefix) and isinstance(bucket, dict)
        ),
        Decimal("0.00"),
    )


def _write_review_sheet(sheet: Worksheet, classifications: list[LedgerClassification]) -> None:
    _title(sheet, "A1", "Classification Review")
    sheet.append(["Ledger", "ICAI note", "Confidence", "Confirmed", "Requires review", "Balance"])
    for classification in classifications:
        sheet.append(
            [
                classification.ledger_name,
                classification.icai_note,
                classification.confidence.value,
                "Yes" if classification.confirmed else "No",
                "Yes" if classification.requires_review else "No",
                float(classification.closing_balance),
            ]
        )
    _style_table(sheet, header_row=2, total_row=2 + len(classifications))


def _write_validation_sheet(
    sheet: Worksheet,
    classifications: list[LedgerClassification],
    compliance_profile: EngagementComplianceProfile | None,
    mode: ExportMode,
) -> None:
    _title(sheet, "A1", "Validation Gates")
    sheet.append(["Gate", "Status", "Detail"])
    rows = _validation_gate_rows(classifications, compliance_profile, mode)
    for row in rows:
        sheet.append([row.gate, row.status, row.detail])
    _style_table(sheet, header_row=2, total_row=2 + len(rows))


def _validation_gate_rows(
    classifications: list[LedgerClassification],
    compliance_profile: EngagementComplianceProfile | None,
    mode: ExportMode,
) -> list[ExportGateRow]:
    rows: list[ExportGateRow] = []
    if classifications:
        rows.append(
            ExportGateRow(
                "Classification source",
                "PASS",
                f"{len(classifications)} classified ledger rows are available.",
            )
        )
    else:
        rows.append(
            ExportGateRow(
                "Classification source",
                "BLOCKED",
                "No classifications are available for export.",
            )
        )

    trial_balance_difference = sum(
        (row.closing_balance for row in classifications),
        Decimal("0.00"),
    )
    if classifications and trial_balance_difference != Decimal("0.00"):
        rows.append(
            ExportGateRow(
                "Trial balance tallies",
                "BLOCKED",
                f"Trial balance does not tally; difference is {trial_balance_difference:.2f}.",
            )
        )
    else:
        rows.append(
            ExportGateRow(
                "Trial balance tallies",
                "PASS",
                "Classified ledger balances net to zero.",
            )
        )

    unclassified = [row.ledger_name for row in classifications if row.icai_note == "UNCLASSIFIED"]
    if unclassified:
        rows.append(
            ExportGateRow(
                "Unclassified balance",
                "BLOCKED",
                f"Unclassified ledgers remain: {', '.join(unclassified[:5])}.",
            )
        )
    else:
        rows.append(
            ExportGateRow(
                "Unclassified balance",
                "PASS",
                "No unclassified ledgers remain.",
            )
        )

    pending_review = [row.ledger_name for row in classifications if row.requires_review]
    if mode == ExportMode.FINAL and pending_review:
        rows.append(
            ExportGateRow(
                "Reviewer queue",
                "BLOCKED",
                f"Pending reviews remain: {', '.join(pending_review[:5])}.",
            )
        )
    else:
        rows.append(
            ExportGateRow(
                "Reviewer queue",
                "PASS",
                "No final-export review blockers.",
            )
        )

    unconfirmed = [row.ledger_name for row in classifications if not row.confirmed]
    if mode == ExportMode.FINAL and unconfirmed:
        rows.append(
            ExportGateRow(
                "Classification confirmation",
                "BLOCKED",
                f"Unconfirmed classifications remain: {', '.join(unconfirmed[:5])}.",
            )
        )
    else:
        rows.append(
            ExportGateRow(
                "Classification confirmation",
                "PASS",
                "Classification confirmation gate is clear for this export mode.",
            )
        )

    if mode == ExportMode.FINAL:
        compliance_blockers = _final_compliance_blockers(compliance_profile)
        if compliance_blockers:
            rows.extend(
                ExportGateRow("Final compliance profile", "BLOCKED", blocker)
                for blocker in compliance_blockers
            )
        else:
            rows.append(
                ExportGateRow(
                    "Final compliance profile",
                    "PASS",
                    "Required signatory, CA, and UDIN fields are captured.",
                )
            )
    return rows


def _title(sheet: Worksheet, cell: str, value: str) -> None:
    sheet[cell] = value
    sheet[cell].font = Font(bold=True, size=15, color="0F172A")


def _style_header_row(sheet: Worksheet, row_number: int, max_column: int) -> None:
    for column in range(1, max_column + 1):
        cell = sheet.cell(row=row_number, column=column)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E5F")
        cell.alignment = Alignment(horizontal="center")


def _style_table(sheet: Worksheet, *, header_row: int, total_row: int) -> None:
    thin = Side(style="thin", color="CBD5E1")
    _style_header_row(sheet, header_row, sheet.max_column)
    for row in sheet.iter_rows(min_row=header_row, max_row=total_row, max_col=sheet.max_column):
        for cell in row:
            cell.border = Border(bottom=thin)
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            if isinstance(cell.value, int | float):
                cell.number_format = '#,##0.00;(#,##0.00);-'
    for cell in sheet[total_row]:
        cell.font = Font(bold=True)


def _get_engagement(session: Session, *, tenant_id: UUID, engagement_id: UUID) -> Engagement:
    engagement = session.scalar(
        select(Engagement).where(
            Engagement.tenant_id == tenant_id,
            Engagement.engagement_id == engagement_id,
        )
    )
    if engagement is None:
        raise ValueError("Engagement not found.")
    return engagement


def _get_entity(session: Session, *, tenant_id: UUID, entity_id: UUID) -> ClientEntity:
    entity = session.scalar(
        select(ClientEntity).where(
            ClientEntity.tenant_id == tenant_id,
            ClientEntity.entity_id == entity_id,
        )
    )
    if entity is None:
        raise ValueError("Entity not found.")
    return entity


def _classifications(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
) -> list[LedgerClassification]:
    return list(
        session.scalars(
            select(LedgerClassification).where(
                LedgerClassification.tenant_id == tenant_id,
                LedgerClassification.engagement_id == engagement_id,
            ).order_by(LedgerClassification.ledger_name)
        )
    )


def _safe_filename(value: str) -> str:
    cleaned = "".join(character if character.isalnum() else "_" for character in value).strip("_")
    return cleaned or "nce_financial_statements"


def _format_decimal(value: Decimal) -> str:
    if value == Decimal("0.00"):
        return "-"
    if value < Decimal("0.00"):
        return f"({abs(value):,.2f})"
    return f"{value:,.2f}"


def _format_optional_amount(value: object | None) -> str:
    amount = _decimal_amount(value)
    return _format_decimal(amount)


def _decimal_amount(value: object) -> Decimal:
    if value in {None, ""}:
        return Decimal("0.00")
    return Decimal(str(value))
