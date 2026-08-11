from __future__ import annotations

from dataclasses import replace

from .models import (
    AnalysisError,
    EngagementContext,
    SourceAnalysis,
    SourceFormat,
    SourcePurpose,
)
from .xlsx import analyze_xlsx


def analyze_source(
    content: bytes,
    *,
    purpose: SourcePurpose,
    source_format: SourceFormat,
    context: EngagementContext,
    positive_values_represent: str | None = None,
    max_pdf_pages: int = 200,
) -> SourceAnalysis:
    if source_format == SourceFormat.XLSX:
        analysis = analyze_xlsx(
            content,
            purpose=purpose,
            context=context,
            positive_values_represent=positive_values_represent,
        )
    elif source_format == SourceFormat.PDF:
        from .pdf import analyze_pdf

        analysis = analyze_pdf(
            content,
            purpose=purpose,
            context=context,
            max_pages=max_pdf_pages,
        )
    elif source_format in {SourceFormat.TALLY_XML, SourceFormat.TALLY_NCE_XML}:
        from .tally import analyze_tally_xml

        analysis = analyze_tally_xml(
            content,
            purpose=purpose,
            source_format=source_format,
            context=context,
        )
    else:
        raise AnalysisError(
            "UNSUPPORTED_SOURCE_FORMAT", "The selected source format is unsupported."
        )
    return replace(analysis, context_fingerprint=context.fingerprint())
