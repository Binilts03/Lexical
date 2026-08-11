from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import tempfile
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
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.application.engagement_state import build_engagement_state
from app.application.export_hashes import canonical_state_sha256, source_package_sha256
from app.application.ingestion import ObjectStorage
from app.application.official_workbook_sections import write_official_workbook_note_sections
from app.application.reporting_frameworks import (
    ExportRenderContext,
    framework_for_constitution,
    render_export,
)
from app.domain.engagement_setup import (
    RoundingBasis,
    apply_rounding,
    terminology_for_constitution,
)
from app.domain.exceptions import EntityNotFoundError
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
    "data exported from your ERP or accounting software. The quality and accuracy of the "
    "financial statements are directly dependent on the completeness and correctness of the "
    "source data. All books of account must be finalised, all year-end adjustments must be "
    "passed, and all ledger balances must be verified and reconciled before importing data into "
    "this system. Importing unfinalised or unadjusted data will produce sub-optimal or incorrect "
    "output. The CA firm is responsible for verifying the source data before importing."
)

MODULE_PATH = Path(__file__).resolve()
REPO_ROOT = MODULE_PATH.parents[3]
RUNTIME_ROOT = MODULE_PATH.parents[2]
OFFICIAL_ICAI_TEMPLATE_CANDIDATES = tuple(
    dict.fromkeys(
        root / "docs" / "handoff" / "75640asb61187a.xlsx" for root in (REPO_ROOT, RUNTIME_ROOT)
    )
)

OFFICIAL_LLP_TEMPLATE_CANDIDATES = (
    MODULE_PATH.parents[1] / "templates" / "llp_icai_template.xlsx",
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
    framework_for_constitution(entity.constitution)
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
        canonical_state=canonical_state,
        compliance_profile=compliance_profile,
        mode=mode,
        state_blockers=_state_error_blockers(canonical_state, mode=mode),
        note_review_blockers=_note_review_blockers(canonical_state, mode=mode),
    )
    if not validation.passed:
        raise ValueError("; ".join(validation.messages))
    rendered = render_export(
        ExportRenderContext(
            entity=entity,
            engagement=engagement,
            classifications=classifications,
            canonical_state=canonical_state,
            compliance_profile=compliance_profile,
            mode=mode,
            export_format=export_format,
            generated_by=generated_by,
        )
    )
    content = rendered.content
    extension = rendered.extension
    export_id = uuid4()
    export_canonical_sha256 = canonical_state_sha256(canonical_state)
    export_source_sha256 = source_package_sha256(canonical_state)
    file_name = (
        f"{_safe_filename(entity.name)}_{engagement.period_end.isoformat()}_"
        f"{engagement.statement_basis.value}_{mode.value}."
        f"{extension}"
    )
    object_key = f"tenants/{tenant_id}/engagements/{engagement_id}/exports/{export_id}/{file_name}"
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
        canonical_state_sha256=export_canonical_sha256,
        source_package_sha256=export_source_sha256,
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
        raise EntityNotFoundError("Engagement not found.")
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
    canonical_state: dict | None = None,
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
            f"Final export blocked by unconfirmed classifications: {', '.join(unconfirmed[:5])}."
        )
    if mode == ExportMode.FINAL:
        entity_state = (canonical_state or {}).get("entity", {})
        if (
            entity_state.get("special_format_required") is True
            and entity_state.get("nce_format_confirmed") is not True
        ):
            blockers.append(
                "Final export blocked: confirm that no specific statutory or NPO format "
                "overrides the NCE Guidance Note format."
            )
        blockers.extend(_final_compliance_blockers(compliance_profile))
        blockers.extend(note_review_blockers or [])
    blockers.extend(state_blockers or [])
    if blockers:
        return ExportValidation(passed=False, messages=blockers)
    return ExportValidation(passed=True, messages=["All export gates passed."])


def _state_error_blockers(state: dict, *, mode: ExportMode) -> list[str]:
    source = (
        state["export"].get("final_blockers", [])
        if mode == ExportMode.FINAL
        else state["validations"]["hard_blockers"]
    )
    return [
        f"{blocker['code']}: {blocker['message']}"
        for blocker in source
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


def _output_rounding_label(canonical_state: dict) -> str:
    label = canonical_state.get("entity", {}).get("rounding_display_label")
    return str(label or "Amount in Rs.")


def _framework_title(entity: ClientEntity) -> str:
    constitution = getattr(entity, "constitution", "")
    return "LLP" if constitution in {"LLP", "LIMITED_LIABILITY_PARTNERSHIP"} else "NCE"


def _framework_subtitle(entity: ClientEntity) -> str:
    if _framework_title(entity) == "LLP":
        return "Financial statements for limited liability partnerships"
    return "Financial statements for non-corporate entities"


def _entity_caption(entity: ClientEntity) -> str:
    if _framework_title(entity) == "LLP":
        return f"Name of the Limited Liability Partnership {entity.name}"
    return f"Name of the Non-Corporate Entity {entity.name}"


def _terminology_labels(entity: ClientEntity) -> dict[str, str | bool | None]:
    terminology = terminology_for_constitution(getattr(entity, "constitution", "OTHER"))
    return {
        "owners_funds": terminology.owners_funds_label,
        "capital": terminology.partners_capital_label,
        "has_partners_remuneration": terminology.partners_remuneration_applicable,
    }


def _amount_heading(label: str) -> str:
    return f"({label})"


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
    rounding_label = _output_rounding_label(canonical_state)
    rounding_basis = str(canonical_state.get("entity", {}).get("rounding_basis") or "FULL_RUPEES")
    terminology = _terminology_labels(entity)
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
        rounding_label=rounding_label,
        terminology=terminology,
        profit_loss=canonical_state["statements"]["profit_and_loss"],
        rounding_basis=rounding_basis,
    )
    _write_profit_loss_face(
        profit_loss,
        entity=entity,
        engagement=engagement,
        canonical_notes=canonical_state["notes"],
        statement=canonical_state["statements"]["profit_and_loss"],
        rounding_label=rounding_label,
        terminology=terminology,
        rounding_basis=rounding_basis,
    )
    cash_flow = canonical_state.get("statements", {}).get("cash_flow")
    if isinstance(cash_flow, dict):
        _write_cash_flow_sheet(
            workbook,
            entity=entity,
            engagement=engagement,
            cash_flow=cash_flow,
            rounding_label=rounding_label,
        )
    _write_note_1_to_3_sheet(
        note_1_to_3,
        entity=entity,
        engagement=engagement,
        compliance_profile=compliance_profile,
        canonical_notes=canonical_state["notes"],
    )
    write_official_workbook_note_sections(workbook, canonical_state["notes"])
    if mode == ExportMode.DRAFT:
        # The memo is an internal working paper; FINAL deliverables carry only
        # the official ICAI sheets.
        _write_compliance_exception_memo(workbook, canonical_state)
    _apply_preparation_profile_visibility(
        workbook,
        canonical_state.get("entity", {}).get("preparation_profile", {}),
        canonical_state["notes"],
    )
    _apply_period_labels(workbook, engagement)
    _apply_template_text_replacements(workbook, entity, engagement)
    if mode == ExportMode.DRAFT:
        note_detail = _fresh_internal_sheet(workbook, "Canonical Note Detail")
        review = _fresh_internal_sheet(workbook, "Classification Review")
        validations = _fresh_internal_sheet(workbook, "Validation Gates")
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

    if mode == ExportMode.DRAFT:
        _apply_draft_page_marking(workbook)

    for sheet in (note_detail, review, validations):
        if sheet is None:
            continue
        sheet.freeze_panes = "A2"
        sheet.sheet_view.showGridLines = False
        for column in ("A", "B", "C", "D", "E", "F"):
            sheet.column_dimensions[column].width = 24

    return _workbook_bytes(workbook)


def _build_llp_xlsx_export(
    *,
    entity: ClientEntity,
    engagement: Engagement,
    classifications: list[LedgerClassification],
    canonical_state: dict,
    compliance_profile: EngagementComplianceProfile | None,
    mode: ExportMode,
    generated_by: UUID,
) -> bytes:
    workbook = _load_official_llp_template()
    _sanitize_llp_template_workbook(workbook)
    rounding_label = _output_rounding_label(canonical_state)
    rounding_basis = str(canonical_state.get("entity", {}).get("rounding_basis") or "FULL_RUPEES")
    _write_llp_balance_sheet_face(
        workbook["Balance Sheet"],
        entity=entity,
        engagement=engagement,
        canonical_notes=canonical_state["notes"],
        statement=canonical_state["statements"]["balance_sheet"],
        rounding_label=rounding_label,
        profit_loss=canonical_state["statements"]["profit_and_loss"],
        rounding_basis=rounding_basis,
    )
    _write_llp_profit_loss_face(
        workbook["Statement of P&L"],
        entity=entity,
        engagement=engagement,
        statement=canonical_state["statements"]["profit_and_loss"],
        rounding_label=rounding_label,
        canonical_notes=canonical_state["notes"],
        rounding_basis=rounding_basis,
    )
    cash_flow = canonical_state.get("statements", {}).get("cash_flow")
    if isinstance(cash_flow, dict):
        _write_cash_flow_sheet(
            workbook,
            entity=entity,
            engagement=engagement,
            cash_flow=cash_flow,
            rounding_label=rounding_label,
        )
    _apply_template_text_replacements(workbook, entity, engagement)
    if mode == ExportMode.DRAFT:
        notice = _fresh_internal_sheet(workbook, "Draft Notice")
        notice["A1"] = MANDATORY_IMPORT_NOTICE
        notice["A1"].alignment = Alignment(wrap_text=True, vertical="top")
        notice.column_dimensions["A"].width = 110
        notice.row_dimensions[1].height = 120
        workbook.move_sheet(notice, offset=-(len(workbook.worksheets) - 1))
        review = _fresh_internal_sheet(workbook, "Classification Review")
        validations = _fresh_internal_sheet(workbook, "Validation Gates")
        _write_review_sheet(review, classifications)
        _write_validation_sheet(validations, classifications, compliance_profile, mode)
        review.sheet_state = "hidden"
        validations.sheet_state = "hidden"
        _apply_draft_page_marking(workbook)
    return _workbook_bytes(workbook)


def _apply_draft_page_marking(workbook) -> None:
    for sheet in workbook.worksheets:
        sheet.oddHeader.center.text = "DRAFT"
        sheet.oddFooter.center.text = "DRAFT — verify source data and reviewer approval before use"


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


def _load_official_llp_template():
    for candidate in OFFICIAL_LLP_TEMPLATE_CANDIDATES:
        if candidate.exists():
            return load_workbook(candidate, keep_links=False)
    searched = ", ".join(str(path) for path in OFFICIAL_LLP_TEMPLATE_CANDIDATES)
    raise ValueError(
        f"Official ICAI LLP illustrative workbook template is missing. Checked: {searched}."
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


LLP_PRINT_AREAS = {
    "Balance Sheet": "$B$1:$F$52",
    "Statement of P&L": "$B$1:$F$48",
    "Note 3": "$A$2:$K$15",
}


def _sanitize_official_template_workbook(workbook) -> None:
    for name in list(workbook.defined_names):
        del workbook.defined_names[name]
    for sheet_name, print_area in OFFICIAL_PRINT_AREAS.items():
        if sheet_name in workbook.sheetnames:
            workbook[sheet_name].print_area = print_area


def _sanitize_llp_template_workbook(workbook) -> None:
    for name in list(workbook.defined_names):
        del workbook.defined_names[name]
    if "Notes to BS 7 to 10" in workbook.sheetnames:
        workbook["Notes to BS 7 to 10"]["A23"] = "17"
    if "Statement of P&L" in workbook.sheetnames:
        workbook["Statement of P&L"]["F38"] = "=F30-F36"
    for sheet_name, print_area in LLP_PRINT_AREAS.items():
        if sheet_name in workbook.sheetnames:
            workbook[sheet_name].print_area = print_area


def _fresh_internal_sheet(workbook, title: str) -> Worksheet:
    if title in workbook.sheetnames:
        del workbook[title]
    return workbook.create_sheet(title)


def _convert_xlsx_bytes_to_pdf_bytes(xlsx_content: bytes) -> bytes:
    soffice = _find_soffice_executable()
    if soffice is None:
        raise RuntimeError(
            "PDF export requires LibreOffice/soffice because PDFs must be converted "
            "from the generated Excel workbook."
        )
    with tempfile.TemporaryDirectory(prefix="nce-xlsx-pdf-") as tmp:
        workdir = Path(tmp)
        xlsx_path = workdir / "financial-statements.xlsx"
        pdf_path = workdir / "financial-statements.pdf"
        profile_path = workdir / "libreoffice-profile"
        xlsx_path.write_bytes(xlsx_content)
        environment = {
            **os.environ,
            "HOME": str(workdir),
            "XDG_CACHE_HOME": str(workdir / "cache"),
            "XDG_CONFIG_HOME": str(workdir / "config"),
        }
        completed = subprocess.run(
            [
                soffice,
                "--headless",
                f"-env:UserInstallation={profile_path.as_uri()}",
                "--convert-to",
                "pdf",
                "--outdir",
                str(workdir),
                str(xlsx_path),
            ],
            cwd=workdir,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
            env=environment,
        )
        if completed.returncode != 0 or not pdf_path.exists():
            detail = (completed.stderr or completed.stdout or "").strip()
            message = "LibreOffice failed to convert the generated Excel workbook to PDF."
            if detail:
                message = f"{message} {detail}"
            raise RuntimeError(message)
        return pdf_path.read_bytes()


def _find_soffice_executable() -> str | None:
    for command in ("soffice", "libreoffice"):
        resolved = shutil.which(command)
        if resolved:
            return resolved
    return None


def _write_note_landing_sheet(
    sheet: Worksheet,
    *,
    entity: ClientEntity,
    engagement: Engagement,
    compliance_profile: EngagementComplianceProfile | None,
    mode: ExportMode,
    generated_by: UUID,
) -> None:
    basis_label = _statement_basis_label(engagement)
    title = (
        "Illustrative Financial Statements for Non-Corporate Entity"
        if _statement_basis_value(engagement) == "ACTUAL"
        else f"{basis_label} Financial Statements for Non-Corporate Entity"
    )
    sheet.merge_cells("A1:H2")
    sheet["A1"] = title
    sheet["A1"].font = Font(size=18, bold=True, color="FFFFFF")
    sheet["A1"].fill = PatternFill("solid", fgColor="173F3A")
    sheet["A1"].alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    rows = [
        ("Entity", entity.name),
        ("Constitution", entity.constitution),
        (
            "Period",
            f"{_display_date(engagement.period_start)} to {_display_date(engagement.period_end)}",
        ),
        ("Statement basis", basis_label),
        ("Export mode", mode.value),
        ("Generated on", _display_date(datetime.now(UTC).date())),
        (
            "Workflow",
            "Working draft generated in Lexical"
            if mode == ExportMode.DRAFT
            else "Prepared and approved in Lexical",
        ),
    ]
    for index, row in enumerate(rows, start=3):
        sheet.cell(row=index, column=1, value=row[0])
        sheet.cell(row=index, column=2, value=row[1])
        sheet.merge_cells(start_row=index, start_column=2, end_row=index, end_column=8)
        sheet.cell(row=index, column=1).font = Font(bold=True, color="35524E")
    sheet["A10"] = "Workbook basis"
    sheet["B10"] = (
        "Generated in the sheet structure of the ICAI illustrative format for NCE "
        "financial statements."
    )
    sheet["A11"] = "Draft notice" if mode == ExportMode.DRAFT else "Final export basis"
    sheet["B11"] = (
        MANDATORY_IMPORT_NOTICE
        if mode == ExportMode.DRAFT
        else "Final export generated after preparer submission and reviewer approval."
    )
    sheet["A12"] = "Basis notice"
    sheet["B12"] = _statement_basis_notice(engagement)
    for row_number in (10, 11, 12):
        sheet.merge_cells(
            start_row=row_number,
            start_column=2,
            end_row=row_number,
            end_column=8,
        )
        sheet.cell(row=row_number, column=1).font = Font(bold=True, color="35524E")
    sheet["B10"].alignment = Alignment(wrap_text=True, vertical="top")
    sheet["B11"].alignment = Alignment(wrap_text=True, vertical="top")
    sheet["B12"].alignment = Alignment(wrap_text=True, vertical="top")
    sheet.row_dimensions[10].height = 48
    sheet.row_dimensions[11].height = 72
    sheet.row_dimensions[12].height = 48
    signoff_rows = _signoff_rows(compliance_profile)
    start_row = 14
    sheet.cell(row=start_row, column=1, value="Sign-off details")
    sheet.cell(row=start_row, column=1).font = Font(bold=True)
    for offset, (label, value) in enumerate(signoff_rows, start=1):
        sheet.cell(row=start_row + offset, column=1, value=label)
        sheet.cell(row=start_row + offset, column=2, value=value)
        sheet.merge_cells(
            start_row=start_row + offset,
            start_column=2,
            end_row=start_row + offset,
            end_column=8,
        )
        sheet.cell(row=start_row + offset, column=1).font = Font(bold=True, color="35524E")
    sheet.column_dimensions["A"].width = 26
    for column in ("B", "C", "D", "E", "F", "G", "H"):
        sheet.column_dimensions[column].width = 13
    for row in sheet.iter_rows(min_row=1, max_row=start_row + len(signoff_rows), max_col=8):
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)
    sheet.sheet_view.showGridLines = False
    sheet.freeze_panes = "A3"
    sheet.print_area = f"$A$1:$H${start_row + len(signoff_rows)}"
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 1
    sheet.page_margins.left = 0.45
    sheet.page_margins.right = 0.45
    sheet.page_margins.top = 0.5
    sheet.page_margins.bottom = 0.5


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
        f"Notes forming part of the Financial Statements for the year ended, {current_date}"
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
    return value.strftime("%d/%m/%Y")


def _statement_basis_label(engagement: Engagement) -> str:
    return _statement_basis_value(engagement).title()


def _statement_basis_value(engagement: Engagement) -> str:
    basis = getattr(engagement, "statement_basis", "ACTUAL")
    return getattr(basis, "value", basis)


def _statement_basis_prefix(engagement: Engagement) -> str:
    if _statement_basis_value(engagement) == "ACTUAL":
        return ""
    return f"{_statement_basis_label(engagement)} "


def _statement_basis_notice(engagement: Engagement) -> str:
    notices = {
        "ACTUAL": "Prepared from actual balances supplied for the reporting period.",
        "PROVISIONAL": (
            "Provisional financial statements are based on balances supplied before finalisation "
            "and remain subject to year-end adjustments and review."
        ),
        "PROJECTED": (
            "Projected financial statements are based on user-supplied assumptions and projected "
            "balances; actual results may differ materially."
        ),
    }
    return notices[_statement_basis_value(engagement)]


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


def _note_2_policy_rows(note_2: dict) -> list[tuple[str, str]]:
    return [(label, str(note_2.get(field) or "").strip()) for field, label in NOTE_2_POLICY_LABELS]


def _apply_preparation_profile_visibility(workbook, profile: dict, notes: dict) -> None:
    operations = profile.get("operations", {}) if isinstance(profile, dict) else {}
    if not isinstance(operations, dict):
        return
    pl_notes = workbook["Notes to P & L 19 to 26"]
    statement = workbook["Statement of P&L"]
    bs_notes = workbook["Notes to BS 12 to 18"]
    balance_sheet = workbook["Balance Sheet"]

    if (
        operations.get("sells_goods") is False
        and _note_category_amount(
            notes["note_19"],
            "sale_of_products",
        )
        == 0
    ):
        pl_notes.row_dimensions[6].hidden = True
    if (
        operations.get("provides_services") is False
        and _note_category_amount(
            notes["note_19"],
            "sale_of_services",
        )
        == 0
    ):
        pl_notes.row_dimensions[7].hidden = True
    if (
        operations.get("has_inventory") is False
        and _amount(notes["note_15"].get("inventory_breakup", {}).get("total_cy")) == 0
    ):
        for row_number in range(131, 141):
            bs_notes.row_dimensions[row_number].hidden = True
        balance_sheet.row_dimensions[40].hidden = True
    if (
        operations.get("has_inventory") is False
        and _amount(notes["note_22"].get("change_in_inventory_cy")) == 0
    ):
        for row_number in range(50, 64):
            pl_notes.row_dimensions[row_number].hidden = True
        statement.row_dimensions[13].hidden = True
    if (
        operations.get("sells_goods") is False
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


def _apply_template_text_replacements(
    workbook, entity: ClientEntity, engagement: Engagement
) -> None:
    current_date = _display_date(engagement.period_end)
    period_start = getattr(engagement, "period_start", None)
    opening_date = _display_date(period_start) if period_start is not None else current_date
    previous_date = _display_date(_previous_period_end(engagement))
    replacements = (
        ("Name of the Entity", f"Name of the Non-Corporate Entity {entity.name}"),
        (
            "Name of the Limited Liability Partnership …..............",
            f"Name of the Limited Liability Partnership {entity.name}",
        ),
        (
            "Name of the Limited Liability Partnership ..............",
            f"Name of the Limited Liability Partnership {entity.name}",
        ),
        ("31st March, 20XX", current_date),
        ("31st March 20XX", current_date),
        ("31 March 20XX", current_date),
        ("31-March-20XX", current_date),
        ("31- March- 20XX", current_date),
        ("31- March-20XX", current_date),
        ("31 March 20X2", current_date),
        ("31 March 20X1", previous_date),
        ("1st April 20XX", opening_date),
        ("1 April 20X1", opening_date),
        ("Rs.___", "Rs. as applicable"),
        ("entity Company:", "entity:"),
    )
    for sheet in workbook.worksheets:
        for row in sheet.iter_rows():
            for cell in row:
                value = cell.value
                if not isinstance(value, str) or value.startswith("="):
                    continue
                updated = value
                for old, new in replacements:
                    updated = updated.replace(old, new)
                cell.value = updated


def _workbook_bytes(workbook) -> bytes:
    workbook.calculation.calcMode = "auto"
    workbook.calculation.fullCalcOnLoad = True
    workbook.calculation.forceFullCalc = True
    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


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
    sheet.cell(
        row=total_row,
        column=4,
        value=_amount(note.get("total_py")) if note.get("total_py") is not None else None,
    )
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
                current=row.get("current_year"),
                previous=row.get("previous_year"),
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
        if _dict_has_descriptive_label(value):
            return _canonical_row(
                section=section,
                line_item=_row_label_from_dict(section, value),
                status=str(value.get("source", "Disclosure")),
            )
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


def _dict_has_descriptive_label(value: dict) -> bool:
    return any(
        bool(str(value.get(key, "")).strip())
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
        (
            "Entity signing date",
            _display_date(profile.entity_signing_date) if profile.entity_signing_date else "",
        ),
        ("CA name", profile.ca_name or ""),
        ("CA membership number", profile.ca_membership_number or ""),
        ("Firm registration number", profile.firm_registration_number or ""),
        ("CA signing place", profile.ca_signing_place or ""),
        (
            "CA signing date",
            _display_date(profile.ca_signing_date) if profile.ca_signing_date else "",
        ),
        ("UDIN", profile.udin or ""),
        ("No MSME amounts due", "Yes" if profile.msme_no_amounts_due else "No"),
        ("MSME principal outstanding", _format_decimal(profile.msme_principal_outstanding)),
        ("MSME interest outstanding", _format_decimal(profile.msme_interest_outstanding)),
    ]


def _write_balance_sheet_face(
    sheet: Worksheet,
    *,
    entity: ClientEntity,
    engagement: Engagement,
    canonical_notes: dict,
    statement: dict,
    rounding_label: str = "Amount in Rs.",
    terminology: dict[str, str | bool | None] | None = None,
    profit_loss: dict | None = None,
    rounding_basis: str = "FULL_RUPEES",
) -> None:
    labels = terminology or _terminology_labels(entity)
    basis = RoundingBasis(rounding_basis)
    current_date = _display_date(engagement.period_end)
    previous_date = _display_date(_previous_period_end(engagement))
    sheet["A1"] = f"Name of the Non-Corporate Entity {entity.name}"
    sheet["A2"] = f"{_statement_basis_prefix(engagement)}Balance Sheet as at {current_date}"
    sheet["D3"] = _amount_heading(rounding_label)
    sheet["B4"] = "Particulars"
    sheet["C4"] = "Note"
    sheet["D4"] = current_date
    sheet["F4"] = previous_date
    sheet["B6"] = str(labels["owners_funds"]).upper()

    values = {
        8: _abs_note_total(canonical_notes["note_3"].get("note_3a", {}), "total_closing_cy"),
        9: _abs_note_total(canonical_notes["note_3"].get("note_3b", {}), "total_closing_cy"),
        10: _abs_note_total(canonical_notes["note_4"], "total_cy"),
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
            canonical_notes["note_12"]
            .get("section_totals", {})
            .get("non_current", {})
            .get("total_cy")
        ),
        34: abs(min(_amount(canonical_notes["note_6"].get("net_deferred_tax_liability_cy")), 0)),
        35: _loan_advance_amount(canonical_notes["note_13"], "long_term"),
        36: _abs_note_total(canonical_notes["note_14"], "total_cy"),
        39: _amount(
            canonical_notes["note_12"].get("section_totals", {}).get("current", {}).get("total_cy")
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
    # Note-derived figures are raw ledger amounts; scale them to the
    # presentation basis. Statement-payload figures are already scaled.
    presented = {row_number: apply_rounding(value, basis) for row_number, value in values.items()}
    if _note_4_has_data(canonical_notes["note_4"]):
        # Reserves and surplus = the Note 4 balance plus the current-year
        # profit appropriated to owners' funds by construction.
        presented[10] = presented[10] + _amount((profit_loss or {}).get("profit_loss_for_year_cy"))
    elif "owners_funds_total_cy" in statement:
        # Fallback only when Note 4 carries no data at all.
        presented[10] = (
            _amount(statement.get("owners_funds_total_cy")) - presented[8] - presented[9]
        )
    values_py = {row_number: Decimal("0.00") for row_number in values}
    values_py.update(
        {
            8: _note_rows_total(canonical_notes["note_3"], prefix="NOTE_3A"),
            9: _note_rows_total(canonical_notes["note_3"], prefix="NOTE_3B"),
            10: _abs_note_total(canonical_notes["note_4"], "total_py"),
            13: _borrowing_amount_py(canonical_notes["note_5"], "long_term"),
            14: max(_amount(canonical_notes["note_6"].get("total_py")), 0),
            15: _abs_note_total(canonical_notes["note_7"], "total_py"),
            16: _note_rows_total_by_term(canonical_notes["note_8"], "long_term"),
            19: _borrowing_amount_py(canonical_notes["note_5"], "short_term"),
            20: _abs_note_total(canonical_notes["note_9"], "total_py"),
            21: _abs_note_total(canonical_notes["note_10"], "total_py"),
            22: _note_rows_total_by_term(canonical_notes["note_8"], "short_term"),
            29: _note_rows_total(canonical_notes["note_11"], prefix="NOTE_11_PPE"),
            30: _note_rows_total(canonical_notes["note_11"], prefix="NOTE_11_INTANGIBLES"),
            31: _note_rows_total(canonical_notes["note_11"], prefix="NOTE_11_CWIP"),
            33: _investment_section_amount_py(canonical_notes["note_12"], "non_current"),
            34: abs(min(_amount(canonical_notes["note_6"].get("total_py")), 0)),
            36: _abs_note_total(canonical_notes["note_14"], "total_py"),
            39: _investment_section_amount_py(canonical_notes["note_12"], "current"),
            40: _amount(canonical_notes["note_15"].get("inventory_breakup", {}).get("total_py")),
            41: _amount(canonical_notes["note_16"].get("total_py")),
            42: _abs_note_total(canonical_notes["note_17"], "total_py"),
            35: _loan_advance_amount_py(canonical_notes["note_13"], "long_term"),
            43: _loan_advance_amount_py(canonical_notes["note_13"], "short_term"),
            44: _abs_note_total(canonical_notes["note_18"], "total_py"),
        }
    )
    for row_number, value in presented.items():
        sheet.cell(row=row_number, column=4, value=float(value))
        sheet.cell(
            row=row_number,
            column=6,
            value=float(apply_rounding(values_py.get(row_number, Decimal("0.00")), basis)),
        )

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
    _hide_nil_amount_rows(
        sheet,
        (
            8,
            9,
            10,
            13,
            14,
            15,
            16,
            19,
            20,
            21,
            22,
            29,
            30,
            31,
            32,
            33,
            34,
            35,
            36,
            39,
            40,
            41,
            42,
            43,
            44,
        ),
    )


def _write_cash_flow_sheet(
    workbook,
    *,
    entity: ClientEntity,
    engagement: Engagement,
    cash_flow: dict,
    rounding_label: str,
) -> None:
    sheet = _fresh_internal_sheet(workbook, "Cash Flow Statement")
    sheet["A1"] = _entity_caption(entity)
    sheet["A2"] = (
        f"{_statement_basis_prefix(engagement)}Cash Flow Statement for the year ended "
        f"{engagement.period_end.strftime('%d %B %Y')}"
    )
    sheet["D3"] = _amount_heading(rounding_label)
    rows = [
        (5, "Particulars", "Current year"),
        (8, "Operating activities", cash_flow.get("operating_activities")),
        (9, "Investing activities", cash_flow.get("investing_activities")),
        (10, "Financing activities", cash_flow.get("financing_activities")),
        (11, "Net change in cash and cash equivalents", cash_flow.get("net_change_in_cash")),
    ]
    for row_number, label, value in rows:
        sheet.cell(row=row_number, column=2, value=label)
        sheet.cell(
            row=row_number,
            column=4,
            value=value if row_number == 5 else float(_amount(value)),
        )
    sheet.column_dimensions["B"].width = 46
    sheet.column_dimensions["D"].width = 18
    _bold_label_rows(sheet, (1, 2, 5, 11))


def _compliance_exception_rows(canonical_state: dict) -> list[tuple[str, str, str]]:
    rows: list[tuple[str, str, str]] = []
    for issue in canonical_state.get("validations", {}).get("hard_blockers", []):
        rows.append(("Hard blocker", str(issue.get("code", "")), str(issue.get("message", ""))))
    for issue in canonical_state.get("validations", {}).get("warnings", []):
        rows.append(("Warning", str(issue.get("code", "")), str(issue.get("message", ""))))
    for issue in canonical_state.get("export", {}).get("final_blockers", []):
        rows.append(("Final blocker", str(issue.get("code", "")), str(issue.get("message", ""))))
    return rows or [("Status", "CLEAR", "No compliance exceptions loaded.")]


def _write_compliance_exception_memo(workbook, canonical_state: dict) -> None:
    sheet = _fresh_internal_sheet(workbook, "Compliance Exception Memo")
    sheet["A1"] = "Compliance Exception Memo"
    sheet["A3"] = "Type"
    sheet["B3"] = "Code"
    sheet["C3"] = "Message"
    for row_number, (kind, code, message) in enumerate(
        _compliance_exception_rows(canonical_state),
        start=4,
    ):
        sheet.cell(row=row_number, column=1, value=kind)
        sheet.cell(row=row_number, column=2, value=code)
        sheet.cell(row=row_number, column=3, value=message)
    sheet.column_dimensions["A"].width = 22
    sheet.column_dimensions["B"].width = 28
    sheet.column_dimensions["C"].width = 90
    _bold_label_rows(sheet, (1, 3))


def _write_llp_balance_sheet_face(
    sheet: Worksheet,
    *,
    entity: ClientEntity,
    engagement: Engagement,
    canonical_notes: dict,
    statement: dict,
    rounding_label: str,
    profit_loss: dict | None = None,
    rounding_basis: str = "FULL_RUPEES",
) -> None:
    _write_balance_sheet_face(
        sheet,
        entity=entity,
        engagement=engagement,
        canonical_notes=canonical_notes,
        statement=statement,
        rounding_label=rounding_label,
        terminology={
            "owners_funds": "Partners' Funds",
            "capital": "Partners' Capital Account",
            "has_partners_remuneration": True,
        },
        profit_loss=profit_loss,
        rounding_basis=rounding_basis,
    )
    current_date = _display_date(engagement.period_end)
    sheet["A1"] = f"Name of the Limited Liability Partnership {entity.name}"
    sheet["A2"] = f"{_statement_basis_prefix(engagement)}Balance Sheet as at {current_date}"
    sheet["B6"] = "Partners' Funds"


def _write_llp_profit_loss_face(
    sheet: Worksheet,
    *,
    entity: ClientEntity,
    engagement: Engagement,
    statement: dict,
    rounding_label: str,
    canonical_notes: dict | None = None,
    rounding_basis: str = "FULL_RUPEES",
) -> None:
    basis = RoundingBasis(rounding_basis)
    current_date = _display_date(engagement.period_end)
    previous_date = _display_date(_previous_period_end(engagement))
    sheet["A1"] = f"Name of the Limited Liability Partnership {entity.name}"
    sheet["A2"] = (
        f"{_statement_basis_prefix(engagement)}Statement of Profit and Loss for the year ended "
        f"{current_date}"
    )
    sheet["D4"] = _amount_heading(rounding_label)
    sheet["D5"] = current_date
    sheet["F5"] = previous_date
    # Statement-payload figures are already scaled to the presentation basis.
    sheet["D6"] = float(_amount(statement.get("revenue_from_operations_cy")))
    sheet["D7"] = float(_amount(statement.get("other_income_cy")))
    sheet["D8"] = "=D6+D7"
    sheet["D15"] = float(_amount(statement.get("total_expenses_cy")))
    sheet["D16"] = "=SUM(D11:D15)"
    sheet["D18"] = "=D8-D16"
    sheet["D28"] = float(_amount(statement.get("profit_before_tax_cy")))
    sheet["D30"] = float(_amount(statement.get("partners_remuneration_cy")))
    sheet["D31"] = "=D28-D30"
    sheet["D36"] = (
        f"=SUM({float(_amount(statement.get('current_tax_cy')))},"
        f"{float(_amount(statement.get('deferred_tax_cy')))})"
    )
    sheet["D38"] = "=D31-D36"
    sheet["D44"] = float(_amount(statement.get("profit_loss_for_year_cy")))
    # Previous-year cells derive from the note comparatives, mirroring the
    # current-year rows; rows without comparative data stay zero.
    values_py = _llp_profit_loss_values_py(canonical_notes, basis)
    for row_number in (6, 7, 11, 12, 13, 14, 15, 28, 30, 33, 35, 44):
        sheet.cell(
            row=row_number,
            column=6,
            value=float(values_py.get(row_number, Decimal("0.00"))),
        )


def _llp_profit_loss_values_py(canonical_notes: dict | None, basis: RoundingBasis) -> dict:
    if not canonical_notes:
        return {}

    def presented(amount: Decimal) -> Decimal:
        return apply_rounding(amount, basis)

    total_expenses_py = (
        _abs_note_total(canonical_notes["note_21"], "total_py")
        + _abs_note_total(canonical_notes["note_22"], "total_py")
        + _abs_note_total(canonical_notes["note_23"], "total_py")
        + _abs_note_total(canonical_notes["note_24"], "total_py")
        + _abs_note_total(canonical_notes["note_25"], "total_py")
        + _abs_note_total(canonical_notes["note_26"], "total_py")
    )
    return {
        6: presented(_abs_note_total(canonical_notes["note_19"], "total_py")),
        7: presented(_abs_note_total(canonical_notes["note_20"], "total_py")),
        15: presented(total_expenses_py),
    }


def _write_profit_loss_face(
    sheet: Worksheet,
    *,
    entity: ClientEntity,
    engagement: Engagement,
    canonical_notes: dict,
    statement: dict,
    rounding_label: str = "Amount in Rs.",
    terminology: dict[str, str | bool | None] | None = None,
    rounding_basis: str = "FULL_RUPEES",
) -> None:
    labels = terminology or _terminology_labels(entity)
    basis = RoundingBasis(rounding_basis)
    current_date = _display_date(engagement.period_end)
    previous_date = _display_date(_previous_period_end(engagement))
    sheet["A1"] = f"Name of the Non-Corporate Entity {entity.name}"
    sheet["A2"] = (
        f"{_statement_basis_prefix(engagement)}Statement of Profit and Loss for the year ended "
        f"{current_date}"
    )
    sheet["D4"] = _amount_heading(rounding_label)
    sheet["B5"] = "Particulars"
    sheet["C5"] = "Note"
    sheet["D5"] = current_date
    sheet["F5"] = previous_date
    if not labels["has_partners_remuneration"]:
        sheet.row_dimensions[30].hidden = True
    # Note-derived figures are raw ledger amounts; scale them to the
    # presentation basis. Statement-payload figures are already scaled.
    note_values = {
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
    }
    values = {row_number: apply_rounding(value, basis) for row_number, value in note_values.items()}
    values.update(
        {
            22: Decimal("0.00"),
            26: Decimal("0.00"),
            30: _amount(statement.get("partners_remuneration_cy")),
            33: _amount(statement.get("current_tax_cy")),
            34: Decimal("0.00"),
            35: _amount(statement.get("deferred_tax_cy")),
            39: Decimal("0.00"),
            40: Decimal("0.00"),
        }
    )
    note_values_py = {
        6: _abs_note_total(canonical_notes["note_19"], "total_py"),
        7: _abs_note_total(canonical_notes["note_20"], "total_py"),
        11: _abs_note_total(canonical_notes["note_21"], "total_py"),
        12: _amount(
            canonical_notes["note_21"].get("purchases_of_stock_in_trade", {}).get("total_py")
        ),
        13: _amount(
            canonical_notes["note_22"].get(
                "change_in_inventory_py",
                canonical_notes["note_22"].get("total_py"),
            )
        ),
        14: _abs_note_total(canonical_notes["note_23"], "total_py"),
        15: _abs_note_total(canonical_notes["note_24"], "total_py"),
        16: _abs_note_total(canonical_notes["note_25"], "total_py"),
        17: _abs_note_total(canonical_notes["note_26"], "total_py"),
    }
    values_py = {
        row_number: apply_rounding(value, basis) for row_number, value in note_values_py.items()
    }
    for row_number, value in values.items():
        sheet.cell(row=row_number, column=4, value=float(value))
        sheet.cell(
            row=row_number,
            column=6,
            value=float(values_py.get(row_number, Decimal("0.00"))),
        )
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
    _hide_nil_amount_rows(
        sheet,
        (6, 7, 11, 12, 13, 14, 15, 16, 17, 22, 26, 30, 33, 34, 35, 39, 40),
    )


def _hide_nil_amount_rows(
    sheet: Worksheet,
    row_numbers: tuple[int, ...],
    *,
    current_col: int = 4,
    previous_col: int = 6,
    always_visible: tuple[int, ...] = (),
) -> None:
    for row_number in row_numbers:
        if row_number in always_visible:
            continue
        if sheet.row_dimensions[row_number].hidden:
            continue
        current = _amount(sheet.cell(row=row_number, column=current_col).value)
        previous = _amount(sheet.cell(row=row_number, column=previous_col).value)
        sheet.row_dimensions[row_number].hidden = current == 0 and previous == 0


def _amount(value: object) -> Decimal:
    if value in {None, ""}:
        return Decimal("0.00")
    return Decimal(str(value))


def _abs_note_total(note: dict, key: str) -> Decimal:
    return abs(_amount(note.get(key)))


def _note_4_has_data(note_4: dict) -> bool:
    return (
        bool(note_4.get("rows"))
        or bool(note_4.get("details"))
        or _abs_note_total(note_4, "total_cy") != 0
    )


def _note_rows_total(note: dict, *, prefix: str | None = None) -> Decimal:
    total = Decimal("0.00")
    for row in note.get("rows", []):
        if prefix is not None and not str(row.get("icai_note", "")).startswith(prefix):
            continue
        total += _amount(row.get("previous_year"))
    return abs(total)


def _note_rows_total_by_term(note: dict, term: str) -> Decimal:
    total = Decimal("0.00")
    for row in note.get("rows", []):
        text = f"{row.get('icai_subclassification') or ''} {row.get('ledger_name') or ''}".lower()
        row_term = "long_term" if "long" in text or "non-current" in text else "short_term"
        if row_term == term:
            total += _amount(row.get("previous_year"))
    return abs(total)


def _bucket_amount(note: dict, bucket_name: str) -> Decimal:
    bucket = note.get("buckets", {}).get(bucket_name, {})
    if not isinstance(bucket, dict):
        return Decimal("0.00")
    return sum((_amount(value) for value in bucket.values()), Decimal("0.00"))


def _borrowing_amount_py(note: dict, classification: str) -> Decimal:
    return sum(
        (
            _amount(row.get("amount_py"))
            for row in note.get("borrowings", [])
            if isinstance(row, dict) and row.get("classification") == classification
        ),
        Decimal("0.00"),
    )


def _investment_section_amount_py(note: dict, section: str) -> Decimal:
    return sum(
        (
            _amount(row.get("book_value_py")) - _amount(row.get("provision_for_diminution_py"))
            for row in note.get("investments", [])
            if isinstance(row, dict) and row.get("section") == section
        ),
        Decimal("0.00"),
    )


def _loan_advance_amount_py(note: dict, prefix: str) -> Decimal:
    return sum(
        (
            _amount(row.get("amount_py"))
            for row in note.get("details", [])
            if isinstance(row, dict) and str(row.get("bucket", "")).startswith(prefix)
        ),
        Decimal("0.00"),
    )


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


def _bold_label_rows(sheet: Worksheet, row_numbers: tuple[int, ...]) -> None:
    for row_number in row_numbers:
        for cell in sheet[row_number]:
            cell.font = Font(bold=True)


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
                cell.number_format = "#,##0.00;(#,##0.00);-"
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
        raise EntityNotFoundError("Engagement not found.")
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
            select(LedgerClassification)
            .where(
                LedgerClassification.tenant_id == tenant_id,
                LedgerClassification.engagement_id == engagement_id,
            )
            .order_by(LedgerClassification.ledger_name)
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
