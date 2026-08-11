from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from openpyxl import Workbook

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


def test_current_trial_balance_xlsx_inspects_all_sheets_and_detects_table_header() -> None:
    workbook = Workbook()
    instructions = workbook.active
    instructions.title = "Instructions"
    instructions.sheet_state = "hidden"
    instructions.append(["This workbook contains a final trial balance"])
    trial_balance = workbook.create_sheet("Final TB")
    trial_balance.append(["Example & Co"])
    trial_balance.append(["For the year ended 31 March 2026"])
    trial_balance.append([])
    trial_balance.append(["Ledger Name", "Parent Group", "Debit", "Credit"])
    trial_balance.append(["Cash", "Cash-in-hand", 1000, None])
    trial_balance.append(["Capital", "Capital account", None, 1000])

    analysis = analyze_source(
        _workbook_bytes(workbook),
        purpose=SourcePurpose.CURRENT_TRIAL_BALANCE,
        source_format=SourceFormat.XLSX,
        context=CONTEXT,
    )

    assert [(sheet.name, sheet.state) for sheet in analysis.sheets] == [
        ("Instructions", "hidden"),
        ("Final TB", "visible"),
    ]
    assert [(row.ledger_name, str(row.closing_balance)) for row in analysis.ledgers] == [
        ("Cash", "-1000"),
        ("Capital", "1000"),
    ]
    assert not [issue for issue in analysis.issues if issue.severity == "HARD_BLOCK"]
    assert analysis.raw_file_retained is False


def test_xlsx_rejects_formula_amount_cells_external_links_and_embedded_content() -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["Ledger Name", "Debit", "Credit"])
    sheet.append(["Cash", "=500+500", None])
    sheet.append(["Capital", None, 1000])

    with pytest.raises(AnalysisError, match="FORMULA_AMOUNT_NOT_ALLOWED"):
        analyze_source(
            _workbook_bytes(workbook),
            purpose=SourcePurpose.CURRENT_TRIAL_BALANCE,
            source_format=SourceFormat.XLSX,
            context=CONTEXT,
        )

    safe = Workbook()
    safe.active.append(["Ledger Name", "Debit", "Credit"])
    safe.active.append(["Cash", 1, None])
    safe.active.append(["Capital", None, 1])
    safe_bytes = _workbook_bytes(safe)
    for member, code in (
        ("xl/externalLinks/externalLink1.xml", "EXTERNAL_LINK_NOT_ALLOWED"),
        ("xl/embeddings/oleObject1.bin", "EMBEDDED_CONTENT_NOT_ALLOWED"),
        ("xl/vbaProject.bin", "MACRO_NOT_ALLOWED"),
    ):
        with pytest.raises(AnalysisError, match=code):
            analyze_source(
                _add_zip_member(safe_bytes, member, b"unsafe"),
                purpose=SourcePurpose.CURRENT_TRIAL_BALANCE,
                source_format=SourceFormat.XLSX,
                context=CONTEXT,
            )


def test_xlsx_rejects_unsafe_archive_metadata() -> None:
    workbook = Workbook()
    workbook.active.append(["Ledger Name", "Debit", "Credit"])
    workbook.active.append(["Cash", 1, None])
    workbook.active.append(["Capital", None, 1])
    safe_bytes = _workbook_bytes(workbook)

    with pytest.raises(AnalysisError, match="XLSX_ARCHIVE_PATH_NOT_ALLOWED"):
        analyze_source(
            _add_zip_member(safe_bytes, "../escape.xml", b"unsafe"),
            purpose=SourcePurpose.CURRENT_TRIAL_BALANCE,
            source_format=SourceFormat.XLSX,
            context=CONTEXT,
        )

    with pytest.raises(AnalysisError, match="XLSX_COMPRESSION_RATIO_LIMIT"):
        analyze_source(
            _add_zip_member(safe_bytes, "xl/media/repeated.bin", b"0" * 1_000_000),
            purpose=SourcePurpose.CURRENT_TRIAL_BALANCE,
            source_format=SourceFormat.XLSX,
            context=CONTEXT,
        )

    with pytest.raises(AnalysisError, match="ENCRYPTED_XLSX_NOT_ALLOWED"):
        analyze_source(
            _mark_first_zip_member_encrypted(safe_bytes),
            purpose=SourcePurpose.CURRENT_TRIAL_BALANCE,
            source_format=SourceFormat.XLSX,
            context=CONTEXT,
        )


def test_prior_xlsx_selects_only_exact_previous_period_and_validates_statements() -> None:
    workbook = _prior_statement_workbook()

    analysis = analyze_source(
        _workbook_bytes(workbook),
        purpose=SourcePurpose.PRIOR_FINANCIAL_STATEMENTS,
        source_format=SourceFormat.XLSX,
        context=CONTEXT,
    )

    facts = {fact.key: fact.amount for fact in analysis.facts}
    assert str(facts["BS_TOTAL_ASSETS"]) == "1000"
    assert str(facts["BS_TOTAL_OWNERS_FUNDS_AND_LIABILITIES"]) == "1000"
    assert str(facts["PNL_PROFIT_FOR_YEAR"]) == "120"
    assert analysis.selected_period is not None
    assert analysis.selected_period.start == date(2024, 4, 1)
    assert analysis.selected_period.end == date(2025, 3, 31)
    assert analysis.period_expansion_confirmation_required is True
    assert "FY 2023-24" in analysis.ignored_period_labels
    assert not [issue for issue in analysis.issues if issue.severity == "HARD_BLOCK"]
    serialized = json.dumps(analysis.to_dict())
    assert "FY 2023-24" in serialized
    returned_amounts = {fact.amount for fact in analysis.facts} | {
        line.amount for line in analysis.unmapped_lines
    }
    assert Decimal("666") not in returned_amounts
    assert Decimal("90") not in returned_amounts


def test_prior_xlsx_hard_blocks_wrong_or_ambiguous_periods() -> None:
    wrong = _prior_statement_workbook(current_header="FY 2023-24", older_header="FY 2022-23")
    with pytest.raises(AnalysisError, match="EXPECTED_PERIOD_NOT_FOUND"):
        analyze_source(
            _workbook_bytes(wrong),
            purpose=SourcePurpose.PRIOR_FINANCIAL_STATEMENTS,
            source_format=SourceFormat.XLSX,
            context=CONTEXT,
        )


def test_prior_xlsx_accepts_exact_full_date_range_and_rejects_wrong_pnl_period() -> None:
    workbook = _prior_statement_workbook()
    workbook["Balance Sheet"]["C4"] = "1 April 2024 to 31 March 2025"
    workbook["Balance Sheet"]["D4"] = "1 April 2023 to 31 March 2024"
    pnl = workbook["Statement of P&L"]
    pnl["C4"] = "1 April 2024 to 31 March 2025"
    pnl["D4"] = "1 April 2023 to 31 March 2024"

    analysis = analyze_source(
        _workbook_bytes(workbook),
        purpose=SourcePurpose.PRIOR_FINANCIAL_STATEMENTS,
        source_format=SourceFormat.XLSX,
        context=CONTEXT,
    )
    assert {fact.key for fact in analysis.facts} >= {
        "BS_TOTAL_ASSETS",
        "PNL_PROFIT_FOR_YEAR",
    }
    assert analysis.period_expansion_confirmation_required is False

    pnl["C4"] = "1 April 2023 to 31 March 2024"
    pnl["D4"] = "1 April 2022 to 31 March 2023"
    with pytest.raises(AnalysisError, match="EXPECTED_PERIOD_NOT_FOUND_FOR_SECTION"):
        analyze_source(
            _workbook_bytes(workbook),
            purpose=SourcePurpose.PRIOR_FINANCIAL_STATEMENTS,
            source_format=SourceFormat.XLSX,
            context=CONTEXT,
        )

    ambiguous = _prior_statement_workbook(older_header="FY 2024-25")
    with pytest.raises(AnalysisError, match="AMBIGUOUS_EXPECTED_PERIOD"):
        analyze_source(
            _workbook_bytes(ambiguous),
            purpose=SourcePurpose.PRIOR_FINANCIAL_STATEMENTS,
            source_format=SourceFormat.XLSX,
            context=CONTEXT,
        )


def test_prior_xlsx_reports_balance_sheet_and_profit_chain_differences() -> None:
    workbook = _prior_statement_workbook()
    workbook["Balance Sheet"]["C7"] = 999
    workbook["Statement of P&L"]["C9"] = 119

    analysis = analyze_source(
        _workbook_bytes(workbook),
        purpose=SourcePurpose.PRIOR_FINANCIAL_STATEMENTS,
        source_format=SourceFormat.XLSX,
        context=CONTEXT,
    )

    issues = {issue.code: issue for issue in analysis.issues}
    assert issues["BALANCE_SHEET_NOT_TALLIED"].difference is not None
    assert issues["PROFIT_AFTER_TAX_MISMATCH"].difference is not None
    assert issues["BALANCE_SHEET_NOT_TALLIED"].severity == "HARD_BLOCK"


def test_prior_xlsx_requires_exact_entity_evidence_and_discloses_unit_default() -> None:
    workbook = _prior_statement_workbook()
    workbook["Balance Sheet"]["A1"] = "Different Entity"
    workbook["Statement of P&L"]["A1"] = "Different Entity"
    workbook["Balance Sheet"]["D1"] = None
    workbook["Statement of P&L"]["D1"] = None

    analysis = analyze_source(
        _workbook_bytes(workbook),
        purpose=SourcePurpose.PRIOR_FINANCIAL_STATEMENTS,
        source_format=SourceFormat.XLSX,
        context=CONTEXT,
    )

    issues = {issue.code: issue for issue in analysis.issues}
    assert issues["ENTITY_EVIDENCE_NOT_FOUND"].severity == "HARD_BLOCK"
    assert issues["PRESENTATION_UNIT_NOT_DETECTED"].severity == "REVIEW_REQUIRED"


def test_prior_xlsx_scales_detected_lakh_figures_to_exact_rupees() -> None:
    workbook = _prior_statement_workbook()
    workbook["Balance Sheet"]["D1"] = "Amounts in INR lakhs"
    workbook["Statement of P&L"]["D1"] = "Amounts in INR lakhs"

    analysis = analyze_source(
        _workbook_bytes(workbook),
        purpose=SourcePurpose.PRIOR_FINANCIAL_STATEMENTS,
        source_format=SourceFormat.XLSX,
        context=CONTEXT,
    )

    facts = {fact.key: fact.amount for fact in analysis.facts}
    assert analysis.detected_unit == "LAKHS"
    assert facts["BS_TOTAL_ASSETS"] == Decimal("100000000")
    assert facts["PNL_PROFIT_FOR_YEAR"] == Decimal("12000000")


def _prior_statement_workbook(
    *,
    current_header: str = "FY 2024-25",
    older_header: str = "FY 2023-24",
) -> Workbook:
    workbook = Workbook()
    balance_sheet = workbook.active
    balance_sheet.title = "Balance Sheet"
    balance_sheet.append(["Example & Co"])
    balance_sheet["D1"] = "Amounts in INR"
    balance_sheet.append(["Balance Sheet as at 31 March 2025"])
    balance_sheet.append([])
    balance_sheet.append(["Particulars", "Note", current_header, older_header])
    balance_sheet.append(["Total assets", None, 1000, 666])
    balance_sheet.append(["Cash and cash equivalents", 17, 100, 90])
    balance_sheet.append(["Total owners' funds and liabilities", None, 1000, 666])

    profit_loss = workbook.create_sheet("Statement of P&L")
    profit_loss.append(["Example & Co"])
    profit_loss["D1"] = "Amounts in INR"
    profit_loss.append(["Statement of Profit and Loss for the year ended 31 March 2025"])
    profit_loss.append([])
    profit_loss.append(["Particulars", "Note", current_header, older_header])
    profit_loss.append(["Total income", None, 500, 400])
    profit_loss.append(["Total expenses", None, 350, 300])
    profit_loss.append(["Profit before tax", None, 150, 100])
    profit_loss.append(["Tax expense", None, 30, 20])
    profit_loss.append(["Profit for the year", None, 120, 80])
    return workbook


def _workbook_bytes(workbook: Workbook) -> bytes:
    stream = BytesIO()
    workbook.save(stream)
    return stream.getvalue()


def _add_zip_member(content: bytes, name: str, value: bytes) -> bytes:
    source = BytesIO(content)
    output = BytesIO()
    with ZipFile(source) as reader, ZipFile(output, "w", ZIP_DEFLATED) as writer:
        for member in reader.infolist():
            writer.writestr(member, reader.read(member.filename))
        writer.writestr(name, value)
    return output.getvalue()


def _mark_first_zip_member_encrypted(content: bytes) -> bytes:
    marked = bytearray(content)
    local_header = marked.index(b"PK\x03\x04")
    central_header = marked.index(b"PK\x01\x02")
    local_flags = int.from_bytes(marked[local_header + 6 : local_header + 8], "little") | 1
    central_flags = int.from_bytes(marked[central_header + 8 : central_header + 10], "little") | 1
    marked[local_header + 6 : local_header + 8] = local_flags.to_bytes(2, "little")
    marked[central_header + 8 : central_header + 10] = central_flags.to_bytes(2, "little")
    return bytes(marked)
