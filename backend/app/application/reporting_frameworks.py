from __future__ import annotations

from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from app.persistence.models import (
    ClientEntity,
    Engagement,
    EngagementComplianceProfile,
    ExportFormat,
    ExportMode,
    LedgerClassification,
)

ReportingFrameworkId = Literal["NCE_ICAI_GN", "LLP_ICAI_GN"]

NCE_CONSTITUTIONS = frozenset(
    {
        "PROPRIETORSHIP",
        "PARTNERSHIP_REGISTERED",
        "PARTNERSHIP_UNREGISTERED",
        "HUF",
        "AOP",
        "BOI",
        "RESIDENT_WELFARE_ASSOC",
        "SOCIETY_REGISTERED",
        "TRUST_REGISTERED",
        "TRUST_UNREGISTERED",
        "STATUTORY_CORP",
        "OTHER",
    }
)

LLP_CONSTITUTIONS = frozenset({"LLP", "LIMITED_LIABILITY_PARTNERSHIP"})


@dataclass(frozen=True)
class ExportRenderContext:
    entity: ClientEntity
    engagement: Engagement
    classifications: list[LedgerClassification]
    canonical_state: dict
    compliance_profile: EngagementComplianceProfile | None
    mode: ExportMode
    export_format: ExportFormat
    generated_by: UUID


@dataclass(frozen=True)
class RenderedExport:
    content: bytes
    extension: str
    framework_id: ReportingFrameworkId


def framework_for_constitution(constitution: str) -> ReportingFrameworkId:
    if constitution in NCE_CONSTITUTIONS:
        return "NCE_ICAI_GN"
    if constitution in LLP_CONSTITUTIONS:
        return "LLP_ICAI_GN"
    raise ValueError(f"Unsupported reporting framework for constitution: {constitution}.")


def supported_formats_for_framework(framework_id: ReportingFrameworkId) -> list[str]:
    return [ExportFormat.XLSX.value, ExportFormat.PDF.value]


def render_export(context: ExportRenderContext) -> RenderedExport:
    framework_id = framework_for_constitution(context.entity.constitution)
    if framework_id == "LLP_ICAI_GN":
        if context.export_format == ExportFormat.PDF:
            return RenderedExport(
                content=_render_llp_pdf(context),
                extension="pdf",
                framework_id=framework_id,
            )
        if context.export_format != ExportFormat.XLSX:
            raise ValueError(f"Unsupported export format: {context.export_format.value}.")
        return RenderedExport(
            content=_render_llp_xlsx(context),
            extension="xlsx",
            framework_id=framework_id,
        )
    if context.export_format == ExportFormat.XLSX:
        content = _render_nce_xlsx(context)
        extension = "xlsx"
    elif context.export_format == ExportFormat.PDF:
        content = _render_nce_pdf(context)
        extension = "pdf"
    else:
        raise ValueError(f"Unsupported export format: {context.export_format.value}.")
    return RenderedExport(content=content, extension=extension, framework_id=framework_id)


def _render_nce_xlsx(context: ExportRenderContext) -> bytes:
    from app.application.export_generation import _build_xlsx_export

    return _build_xlsx_export(
        entity=context.entity,
        engagement=context.engagement,
        classifications=context.classifications,
        canonical_state=context.canonical_state,
        compliance_profile=context.compliance_profile,
        mode=context.mode,
        generated_by=context.generated_by,
    )


def _render_nce_pdf(context: ExportRenderContext) -> bytes:
    from app.application.export_generation import _convert_xlsx_bytes_to_pdf_bytes

    return _convert_xlsx_bytes_to_pdf_bytes(_render_nce_xlsx(context))


def _render_llp_xlsx(context: ExportRenderContext) -> bytes:
    from app.application.export_generation import _build_llp_xlsx_export

    return _build_llp_xlsx_export(
        entity=context.entity,
        engagement=context.engagement,
        classifications=context.classifications,
        canonical_state=context.canonical_state,
        compliance_profile=context.compliance_profile,
        mode=context.mode,
        generated_by=context.generated_by,
    )


def _render_llp_pdf(context: ExportRenderContext) -> bytes:
    from app.application.export_generation import _convert_xlsx_bytes_to_pdf_bytes

    return _convert_xlsx_bytes_to_pdf_bytes(_render_llp_xlsx(context))
