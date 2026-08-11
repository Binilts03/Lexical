from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from io import BytesIO

import pytest
from pypdf import PdfWriter
from reportlab.pdfgen import canvas

from app.domain.source_analysis import (
    AnalysisError,
    EngagementContext,
    SourceFormat,
    SourcePurpose,
    analyze_source,
)

CONTEXT = EngagementContext(
    period_start=date(2025, 4, 1),
    period_end=date(2026, 3, 31),
    entity_name="Example & Co",
    pan="ABCDE1234F",
)


def test_born_digital_pdf_extracts_only_exact_previous_period() -> None:
    content = _text_pdf(
        [
            "Example & Co",
            "Amounts in INR",
            "Balance Sheet as at 31 March 2025",
            "Particulars FY 2024-25 FY 2023-24",
            "Total assets 1,000 666",
            "Cash and cash equivalents 100 90",
            "Total owners' funds and liabilities 1,000 666",
            "Statement of Profit and Loss for the year ended 31 March 2025",
            "Particulars FY 2024-25 FY 2023-24",
            "Total income 500 400",
            "Total expenses 350 300",
            "Profit before tax 150 100",
            "Tax expense 30 20",
            "Profit for the year 120 80",
        ]
    )

    analysis = analyze_source(
        content,
        purpose=SourcePurpose.PRIOR_FINANCIAL_STATEMENTS,
        source_format=SourceFormat.PDF,
        context=CONTEXT,
    )

    facts = {fact.key: fact.amount for fact in analysis.facts}
    assert str(facts["BS_TOTAL_ASSETS"]) == "1000"
    assert str(facts["PNL_PROFIT_FOR_YEAR"]) == "120"
    assert "FY 2023-24" in analysis.ignored_period_labels
    assert not [issue for issue in analysis.issues if issue.severity == "HARD_BLOCK"]
    serialized = json.dumps(analysis.to_dict())
    assert "FY 2023-24" in serialized
    returned_amounts = {fact.amount for fact in analysis.facts} | {
        line.amount for line in analysis.unmapped_lines
    }
    assert Decimal("666") not in returned_amounts
    assert Decimal("90") not in returned_amounts


def test_pdf_rejects_encryption_active_content_image_only_and_page_limit() -> None:
    encrypted = PdfWriter()
    encrypted.add_blank_page(width=200, height=200)
    encrypted.encrypt("secret")
    with pytest.raises(AnalysisError, match="ENCRYPTED_PDF_NOT_ALLOWED"):
        analyze_source(
            _writer_bytes(encrypted),
            purpose=SourcePurpose.PRIOR_FINANCIAL_STATEMENTS,
            source_format=SourceFormat.PDF,
            context=CONTEXT,
        )

    active = PdfWriter()
    active.add_blank_page(width=200, height=200)
    active.add_js("app.alert('unsafe')")
    with pytest.raises(AnalysisError, match="ACTIVE_PDF_CONTENT_NOT_ALLOWED"):
        analyze_source(
            _writer_bytes(active),
            purpose=SourcePurpose.PRIOR_FINANCIAL_STATEMENTS,
            source_format=SourceFormat.PDF,
            context=CONTEXT,
        )

    blank = PdfWriter()
    blank.add_blank_page(width=200, height=200)
    with pytest.raises(AnalysisError, match="IMAGE_ONLY_PDF_NOT_SUPPORTED"):
        analyze_source(
            _writer_bytes(blank),
            purpose=SourcePurpose.PRIOR_FINANCIAL_STATEMENTS,
            source_format=SourceFormat.PDF,
            context=CONTEXT,
        )

    many_pages = PdfWriter()
    for _ in range(3):
        many_pages.add_blank_page(width=200, height=200)
    with pytest.raises(AnalysisError, match="PDF_PAGE_LIMIT_EXCEEDED"):
        analyze_source(
            _writer_bytes(many_pages),
            purpose=SourcePurpose.PRIOR_FINANCIAL_STATEMENTS,
            source_format=SourceFormat.PDF,
            context=CONTEXT,
            max_pdf_pages=2,
        )


def test_pdf_rejects_wrong_period_in_a_detected_statement_section() -> None:
    content = _text_pdf(
        [
            "Example & Co",
            "Amounts in INR",
            "Balance Sheet as at 31 March 2025",
            "Particulars FY 2024-25 FY 2023-24",
            "Total assets 1,000 666",
            "Total owners' funds and liabilities 1,000 666",
            "Statement of Profit and Loss for the year ended 31 March 2024",
            "Particulars FY 2023-24 FY 2022-23",
            "Profit for the year 80 70",
        ]
    )

    with pytest.raises(AnalysisError, match="EXPECTED_PERIOD_NOT_FOUND_FOR_SECTION"):
        analyze_source(
            content,
            purpose=SourcePurpose.PRIOR_FINANCIAL_STATEMENTS,
            source_format=SourceFormat.PDF,
            context=CONTEXT,
        )


def test_pdf_layout_coordinates_keep_older_column_out_when_stream_order_is_reversed() -> None:
    content = _positioned_statement_pdf()

    analysis = analyze_source(
        content,
        purpose=SourcePurpose.PRIOR_FINANCIAL_STATEMENTS,
        source_format=SourceFormat.PDF,
        context=CONTEXT,
    )

    facts = {fact.key: fact.amount for fact in analysis.facts}
    assert facts["BS_TOTAL_ASSETS"] == Decimal("1000")
    assert facts["PNL_PROFIT_FOR_YEAR"] == Decimal("120")
    assert Decimal("987654") not in facts.values()


def test_pdf_is_not_accepted_as_a_current_trial_balance() -> None:
    with pytest.raises(AnalysisError, match="UNSUPPORTED_PDF_PURPOSE"):
        analyze_source(
            _text_pdf(["Final trial balance"]),
            purpose=SourcePurpose.CURRENT_TRIAL_BALANCE,
            source_format=SourceFormat.PDF,
            context=CONTEXT,
        )


def _text_pdf(lines: list[str]) -> bytes:
    output = BytesIO()
    document = canvas.Canvas(output, pagesize=(700, 900), pageCompression=0)
    y = 860
    for line in lines:
        document.drawString(30, y, line)
        y -= 24
    document.save()
    return output.getvalue()


def _writer_bytes(writer: PdfWriter) -> bytes:
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def _positioned_statement_pdf() -> bytes:
    output = BytesIO()
    document = canvas.Canvas(output, pagesize=(700, 900), pageCompression=0)
    y = 860

    def line(label: str, current: str | None = None, older: str | None = None) -> None:
        nonlocal y
        document.drawString(30, y, label)
        if older is not None:
            document.drawString(430, y, older)
        if current is not None:
            document.drawString(280, y, current)
        y -= 24

    line("Example & Co")
    line("Amounts in INR")
    line("Balance Sheet as at 31 March 2025")
    line("Particulars", "FY 2024-25", "FY 2023-24")
    line("Total assets", "1,000", "987,654")
    line("Total owners' funds and liabilities", "1,000", "987,654")
    line("Cash and cash equivalents", "100", "90")
    line("Statement of Profit and Loss for the year ended 31 March 2025")
    line("Particulars", "FY 2024-25", "FY 2023-24")
    line("Total income", "500", "400")
    line("Total expenses", "350", "300")
    line("Profit before tax", "150", "100")
    line("Tax expense", "30", "20")
    line("Profit for the year", "120", "80")
    document.save()
    return output.getvalue()
