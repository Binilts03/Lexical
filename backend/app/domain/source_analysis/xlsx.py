from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO
from typing import Any, cast
from zipfile import BadZipFile, ZipFile

from openpyxl import load_workbook
from openpyxl.cell import Cell
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from .facts import canonical_fact_for_label
from .models import (
    AnalysisError,
    AnalysisIssue,
    CandidateFact,
    CandidateLedger,
    EngagementContext,
    IssueSeverity,
    ReportingPeriod,
    SheetInfo,
    SourceAnalysis,
    SourceFormat,
    SourcePurpose,
    UnmappedLine,
)
from .periods import expected_comparative_period
from .text_evidence import detect_presentation_unit, validate_inr_currency
from .validation import validate_comparative_facts, validate_trial_balance

_MAX_ARCHIVE_MEMBERS = 2_000
_MAX_UNCOMPRESSED_BYTES = 100_000_000
_MAX_COMPRESSION_RATIO = 200
_MAX_SHEET_ROWS = 5_000
_MAX_SHEET_COLUMNS = 256
_MAX_HEADER_SCAN_ROWS = 50

_CURRENT_HEADER_ALIASES = {
    "ledgername": "ledger_name",
    "accountname": "ledger_name",
    "particulars": "ledger_name",
    "parentgroup": "source_parent_group",
    "group": "source_parent_group",
    "accounttype": "source_account_type",
    "debit": "debit",
    "dr": "debit",
    "credit": "credit",
    "cr": "credit",
    "closingbalance": "closing_balance",
    "balance": "closing_balance",
    "openingbalance": "opening_balance",
}


def analyze_xlsx(
    content: bytes,
    *,
    purpose: SourcePurpose,
    context: EngagementContext,
    positive_values_represent: str | None = None,
) -> SourceAnalysis:
    _inspect_package(content)
    try:
        workbook = load_workbook(BytesIO(content), data_only=False, keep_links=False)
    except (BadZipFile, KeyError, OSError, ValueError) as exc:
        raise AnalysisError("INVALID_XLSX", "The upload is not a readable .xlsx workbook.") from exc
    sheets = tuple(SheetInfo(sheet.title, sheet.sheet_state) for sheet in workbook.worksheets)
    _enforce_sheet_bounds(workbook.worksheets)
    if purpose == SourcePurpose.CURRENT_TRIAL_BALANCE:
        current_period = ReportingPeriod(context.period_start, context.period_end)
        ledgers = _extract_trial_balance(
            workbook.worksheets,
            positive_values_represent=positive_values_represent,
        )
        _require_current_period_evidence(workbook.worksheets, current_period)
        detected_unit, unit_factor, unit_issues = detect_presentation_unit(
            _source_header_text(workbook.worksheets)
        )
        ledgers = tuple(
            CandidateLedger(
                ledger_name=row.ledger_name,
                closing_balance=row.closing_balance * unit_factor,
                opening_balance=(
                    None if row.opening_balance is None else row.opening_balance * unit_factor
                ),
                source_parent_group=row.source_parent_group,
                source_account_type=row.source_account_type,
                source_locator=row.source_locator,
            )
            for row in ledgers
        )
        return SourceAnalysis(
            purpose=purpose,
            source_format=SourceFormat.XLSX,
            expected_period=current_period,
            selected_period=current_period,
            ledgers=ledgers,
            issues=(
                *validate_trial_balance(ledgers),
                *unit_issues,
                *validate_inr_currency(_source_header_text(workbook.worksheets)),
            ),
            sheets=sheets,
            detected_unit=detected_unit,
        )
    expected = expected_comparative_period(context)
    facts, unmapped, ignored, period_confirmation_required = _extract_comparative_facts(
        workbook.worksheets, expected
    )
    detected_unit, unit_factor, unit_issues = detect_presentation_unit(
        _source_header_text(workbook.worksheets)
    )
    facts = tuple(
        CandidateFact(row.key, row.amount * unit_factor, row.source_label, row.source_locator)
        for row in facts
    )
    unmapped = tuple(
        UnmappedLine(row.source_label, row.amount * unit_factor, row.source_locator)
        for row in unmapped
    )
    issues = [*validate_comparative_facts(facts)]
    if unmapped:
        issues.append(
            AnalysisIssue(
                code="UNMAPPED_COMPARATIVE_LINES",
                severity=IssueSeverity.REVIEW_REQUIRED,
                message=f"{len(unmapped)} non-zero source lines require mapping or exclusion.",
            )
        )
    issues.extend(_entity_issues(workbook.worksheets, context))
    issues.extend(unit_issues)
    issues.extend(validate_inr_currency(_source_header_text(workbook.worksheets)))
    return SourceAnalysis(
        purpose=purpose,
        source_format=SourceFormat.XLSX,
        expected_period=expected,
        selected_period=expected,
        ignored_period_labels=tuple(sorted(ignored)),
        period_expansion_confirmation_required=period_confirmation_required,
        facts=facts,
        unmapped_lines=unmapped,
        issues=tuple(issues),
        sheets=sheets,
        detected_unit=detected_unit,
    )


def _inspect_package(content: bytes) -> None:
    if not content.startswith(b"PK"):
        raise AnalysisError("INVALID_XLSX", "An .xlsx upload must be an OOXML ZIP package.")
    try:
        with ZipFile(BytesIO(content)) as archive:
            members = archive.infolist()
            names = {member.filename.replace("\\", "/").casefold() for member in members}
            if "[content_types].xml" not in names or "xl/workbook.xml" not in names:
                raise AnalysisError("INVALID_XLSX", "The OOXML workbook parts are missing.")
            if len(members) > _MAX_ARCHIVE_MEMBERS:
                raise AnalysisError("XLSX_ARCHIVE_LIMIT", "The workbook contains too many parts.")
            if sum(member.file_size for member in members) > _MAX_UNCOMPRESSED_BYTES:
                raise AnalysisError(
                    "XLSX_ARCHIVE_LIMIT", "The expanded workbook exceeds the safety limit."
                )
            if any(member.flag_bits & 0x1 for member in members):
                raise AnalysisError(
                    "ENCRYPTED_XLSX_NOT_ALLOWED",
                    "Encrypted or password-protected workbooks are not accepted.",
                )
            if any(
                member.file_size > 0
                and member.file_size / max(member.compress_size, 1) > _MAX_COMPRESSION_RATIO
                for member in members
            ):
                raise AnalysisError(
                    "XLSX_COMPRESSION_RATIO_LIMIT",
                    "The workbook contains an unsafe compressed part.",
                )
            if any(
                member.filename.startswith(("/", "\\"))
                or ".." in member.filename.replace("\\", "/").split("/")
                for member in members
            ):
                raise AnalysisError(
                    "XLSX_ARCHIVE_PATH_NOT_ALLOWED",
                    "The workbook contains an unsafe archive path.",
                )
            if any(name.endswith("vbaproject.bin") for name in names):
                raise AnalysisError(
                    "MACRO_NOT_ALLOWED", "Macro-enabled workbooks are not accepted."
                )
            if any(name.startswith("xl/externallinks/") for name in names):
                raise AnalysisError(
                    "EXTERNAL_LINK_NOT_ALLOWED", "External workbook links are not accepted."
                )
            embedded_prefixes = (
                "xl/embeddings/",
                "xl/activex/",
                "xl/querytables/",
                "customui/",
            )
            if any(name.startswith(embedded_prefixes) for name in names) or any(
                name == "xl/connections.xml" for name in names
            ):
                raise AnalysisError(
                    "EMBEDDED_CONTENT_NOT_ALLOWED",
                    "Embedded or connected active content is not accepted.",
                )
    except BadZipFile as exc:
        raise AnalysisError("INVALID_XLSX", "The upload is not a valid ZIP package.") from exc


def _enforce_sheet_bounds(sheets: list[Worksheet]) -> None:
    for sheet in sheets:
        if sheet.max_row > _MAX_SHEET_ROWS or sheet.max_column > _MAX_SHEET_COLUMNS:
            raise AnalysisError(
                "XLSX_DIMENSION_LIMIT",
                f"Worksheet {sheet.title} exceeds the supported dimensions.",
            )


def _extract_trial_balance(
    sheets: list[Worksheet],
    *,
    positive_values_represent: str | None,
) -> tuple[CandidateLedger, ...]:
    candidates: list[tuple[Worksheet, int, dict[str, int]]] = []
    for sheet in sheets:
        for row_number in range(1, min(sheet.max_row, _MAX_HEADER_SCAN_ROWS) + 1):
            mapping = _current_header_mapping(sheet, row_number)
            if "ledger_name" in mapping and (
                {"debit", "credit"} <= mapping.keys() or "closing_balance" in mapping
            ):
                candidates.append((sheet, row_number, mapping))
                break
    if not candidates:
        raise AnalysisError(
            "TRIAL_BALANCE_TABLE_NOT_FOUND",
            "No worksheet contains a recognizable trial-balance table.",
        )
    if len(candidates) > 1:
        raise AnalysisError(
            "AMBIGUOUS_TRIAL_BALANCE_TABLE",
            "More than one worksheet contains a possible trial-balance table.",
        )
    sheet, header_row, mapping = candidates[0]
    use_dr_cr = {"debit", "credit"} <= mapping.keys()
    if not use_dr_cr and positive_values_represent not in {"DEBIT", "CREDIT"}:
        raise AnalysisError(
            "SIGNED_BALANCE_CONVENTION_REQUIRED",
            "State whether positive signed balances represent debits or credits.",
        )
    ledgers: list[CandidateLedger] = []
    for row_number in range(header_row + 1, sheet.max_row + 1):
        ledger_name = _cell_text(sheet.cell(row_number, mapping["ledger_name"]))
        if not ledger_name and all(
            sheet.cell(row_number, column).value in {None, ""} for column in mapping.values()
        ):
            continue
        if not ledger_name:
            raise AnalysisError("BLANK_LEDGER_NAME", "Every imported row needs a ledger name.")
        if use_dr_cr:
            debit = _amount_cell(sheet.cell(row_number, mapping["debit"]), allow_blank=True)
            credit = _amount_cell(sheet.cell(row_number, mapping["credit"]), allow_blank=True)
            debit = debit or Decimal("0")
            credit = credit or Decimal("0")
            if debit < 0 or credit < 0:
                raise AnalysisError(
                    "NEGATIVE_DEBIT_CREDIT_AMOUNT",
                    "Debit and credit columns must contain positive values or blanks.",
                )
            if debit and credit:
                raise AnalysisError(
                    "ROW_HAS_BOTH_DEBIT_AND_CREDIT",
                    f"Ledger {ledger_name} has both debit and credit values.",
                )
            closing = credit - debit
        else:
            closing = cast(
                Decimal,
                _amount_cell(sheet.cell(row_number, mapping["closing_balance"])),
            )
            if positive_values_represent == "DEBIT":
                closing = -closing
        ledgers.append(
            CandidateLedger(
                ledger_name=ledger_name,
                closing_balance=closing,
                opening_balance=(
                    _amount_cell(
                        sheet.cell(row_number, mapping["opening_balance"]), allow_blank=True
                    )
                    if "opening_balance" in mapping
                    else None
                ),
                source_parent_group=(
                    _cell_text(sheet.cell(row_number, mapping["source_parent_group"])) or None
                    if "source_parent_group" in mapping
                    else None
                ),
                source_account_type=(
                    _cell_text(sheet.cell(row_number, mapping["source_account_type"])) or None
                    if "source_account_type" in mapping
                    else None
                ),
                source_locator=f"{sheet.title}!{get_column_letter(mapping['ledger_name'])}{row_number}",
            )
        )
    if not ledgers:
        raise AnalysisError("ZERO_ROW_IMPORT", "The trial balance contains no ledger rows.")
    return tuple(ledgers)


def _current_header_mapping(sheet: Worksheet, row_number: int) -> dict[str, int]:
    mapping: dict[str, int] = {}
    for column in range(1, sheet.max_column + 1):
        alias = _CURRENT_HEADER_ALIASES.get(_normalize_header(sheet.cell(row_number, column).value))
        if alias is not None:
            mapping[alias] = column
    return mapping


def _extract_comparative_facts(
    sheets: list[Worksheet],
    expected: ReportingPeriod,
) -> tuple[tuple[CandidateFact, ...], tuple[UnmappedLine, ...], set[str], bool]:
    facts: list[CandidateFact] = []
    unmapped: list[UnmappedLine] = []
    ignored: set[str] = set()
    selected_sections = 0
    detected_periods = 0
    period_confirmation_required = False
    for sheet in sheets:
        section = _section_kind(sheet)
        selection = _find_period_header(sheet, expected, section)
        detected_periods += selection.detected_count
        ignored.update(selection.ignored_labels)
        if selection.column is None:
            if section != "NOTES" and selection.detected_count:
                raise AnalysisError(
                    "EXPECTED_PERIOD_NOT_FOUND_FOR_SECTION",
                    f"{sheet.title} does not contain the exact expected comparative period.",
                )
            continue
        selected_sections += 1
        period_confirmation_required = (
            period_confirmation_required or selection.expansion_confirmation_required
        )
        for row_number in range(selection.header_row + 1, sheet.max_row + 1):
            amount_cell = sheet.cell(row_number, selection.column)
            amount = _amount_cell(amount_cell, allow_blank=True)
            if amount is None:
                continue
            label = _source_label(sheet, row_number, selection.column)
            if not label:
                continue
            locator = f"{sheet.title}!{amount_cell.coordinate}"
            definition = canonical_fact_for_label(label)
            if definition is not None:
                facts.append(CandidateFact(definition.key, amount, label, locator))
            elif amount:
                unmapped.append(UnmappedLine(label, amount, locator))
    if not selected_sections:
        code = "EXPECTED_PERIOD_NOT_FOUND" if detected_periods else "PERIOD_EVIDENCE_NOT_FOUND"
        raise AnalysisError(
            code,
            f"No statement section contains the exact period {expected.start} to {expected.end}.",
        )
    return tuple(facts), tuple(unmapped), ignored, period_confirmation_required


class _PeriodSelection:
    def __init__(
        self,
        *,
        column: int | None,
        header_row: int,
        detected_count: int,
        ignored_labels: set[str],
        expansion_confirmation_required: bool = False,
    ) -> None:
        self.column = column
        self.header_row = header_row
        self.detected_count = detected_count
        self.ignored_labels = ignored_labels
        self.expansion_confirmation_required = expansion_confirmation_required


def _find_period_header(
    sheet: Worksheet,
    expected: ReportingPeriod,
    section: str,
) -> _PeriodSelection:
    matches: list[tuple[int, int, bool]] = []
    ignored: set[str] = set()
    detected_count = 0
    for row_number in range(1, min(sheet.max_row, _MAX_HEADER_SCAN_ROWS) + 1):
        for column in range(1, sheet.max_column + 1):
            value = sheet.cell(row_number, column).value
            detected = _period_header(value, section=section, expected=expected)
            if detected is None:
                continue
            period, label, inferred_from_fy_label = detected
            detected_count += 1
            if period == expected:
                matches.append((row_number, column, inferred_from_fy_label))
            else:
                ignored.add(label)
    if len(matches) > 1:
        raise AnalysisError(
            "AMBIGUOUS_EXPECTED_PERIOD",
            f"Worksheet {sheet.title} has more than one column for the expected period.",
        )
    if not matches:
        return _PeriodSelection(
            column=None,
            header_row=0,
            detected_count=detected_count,
            ignored_labels=ignored,
        )
    row, column, inferred_from_fy_label = matches[0]
    return _PeriodSelection(
        column=column,
        header_row=row,
        detected_count=detected_count,
        ignored_labels=ignored,
        expansion_confirmation_required=inferred_from_fy_label,
    )


def _require_current_period_evidence(sheets: list[Worksheet], expected: ReportingPeriod) -> None:
    detected: list[ReportingPeriod] = []
    for sheet in sheets:
        for row in range(1, min(sheet.max_row, _MAX_HEADER_SCAN_ROWS) + 1):
            for column in range(1, min(sheet.max_column, 12) + 1):
                parsed = _period_header(
                    sheet.cell(row, column).value,
                    section="PROFIT_AND_LOSS",
                    expected=expected,
                )
                if parsed is not None:
                    detected.append(parsed[0])
    if expected in detected:
        return
    if detected:
        raise AnalysisError(
            "CURRENT_PERIOD_MISMATCH",
            "The workbook period does not match the engagement reporting period.",
        )
    raise AnalysisError(
        "CURRENT_PERIOD_NOT_FOUND",
        "The workbook must state the engagement reporting period before figures can be proposed.",
    )


def _period_header(
    value: Any,
    *,
    section: str,
    expected: ReportingPeriod,
) -> tuple[ReportingPeriod, str, bool] | None:
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        if value == expected.end:
            return expected, value.isoformat(), False
        return ReportingPeriod(date(value.year - 1, 4, 1), value), value.isoformat(), False
    text = str(value or "").strip()
    if not text:
        return None
    range_match = re.fullmatch(
        r"(\d{1,2})\s+([a-z]+)\s+(20\d{2})\s+(?:to|[-–—])\s+"
        r"(\d{1,2})\s+([a-z]+)\s+(20\d{2})",
        text,
        re.IGNORECASE,
    )
    if range_match:
        start = _date_from_parts(range_match.group(1), range_match.group(2), range_match.group(3))
        end = _date_from_parts(range_match.group(4), range_match.group(5), range_match.group(6))
        return ReportingPeriod(start, end), text, False
    fy_match = re.fullmatch(r"(?:fy\s*)?(20\d{2})\s*[-/]\s*(\d{2,4})", text, re.IGNORECASE)
    if fy_match:
        start_year = int(fy_match.group(1))
        return (
            ReportingPeriod(date(start_year, 4, 1), date(start_year + 1, 3, 31)),
            text,
            True,
        )
    date_match = re.fullmatch(
        r"(?:as at\s+|(?:for the )?year ended\s+)?(\d{1,2})\s+([a-z]+)\s+(20\d{2})",
        text,
        re.IGNORECASE,
    )
    if date_match:
        parsed = _text_date(date_match)
        if parsed == expected.end and section in {"BALANCE_SHEET", "PROFIT_AND_LOSS", "CASH_FLOW"}:
            return expected, text, False
        return ReportingPeriod(date(parsed.year - 1, 4, 1), parsed), text, False
    return None


def _text_date(match: re.Match[str]) -> date:
    return _date_from_parts(match.group(1), match.group(2), match.group(3))


def _date_from_parts(day_text: str, month_text: str, year_text: str) -> date:
    months = {
        "jan": 1,
        "january": 1,
        "feb": 2,
        "february": 2,
        "mar": 3,
        "march": 3,
        "apr": 4,
        "april": 4,
        "may": 5,
        "jun": 6,
        "june": 6,
        "jul": 7,
        "july": 7,
        "aug": 8,
        "august": 8,
        "sep": 9,
        "sept": 9,
        "september": 9,
        "oct": 10,
        "october": 10,
        "nov": 11,
        "november": 11,
        "dec": 12,
        "december": 12,
    }
    month = months.get(month_text.casefold())
    if month is None:
        raise AnalysisError("INVALID_PERIOD_LABEL", "A statement date has an unknown month.")
    return date(int(year_text), month, int(day_text))


def _section_kind(sheet: Worksheet) -> str:
    heading = " ".join(
        _cell_text(sheet.cell(row, column)).casefold()
        for row in range(1, min(sheet.max_row, 15) + 1)
        for column in range(1, min(sheet.max_column, 8) + 1)
    )
    if "balance sheet" in heading or "statement of financial position" in heading:
        return "BALANCE_SHEET"
    if "profit and loss" in heading or "statement of p&l" in heading:
        return "PROFIT_AND_LOSS"
    if "cash flow" in heading:
        return "CASH_FLOW"
    return "NOTES"


def _source_label(sheet: Worksheet, row_number: int, amount_column: int) -> str:
    candidates = [
        _cell_text(sheet.cell(row_number, column))
        for column in range(1, amount_column)
        if not isinstance(sheet.cell(row_number, column).value, int | float | Decimal)
    ]
    return max((value for value in candidates if value), key=len, default="")


def _amount_cell(cell: Cell, *, allow_blank: bool = False) -> Decimal | None:
    if cell.data_type == "f" or (isinstance(cell.value, str) and cell.value.startswith("=")):
        raise AnalysisError(
            "FORMULA_AMOUNT_NOT_ALLOWED",
            f"Formula amount cell {cell.parent.title}!{cell.coordinate} is not accepted.",
        )
    value = cell.value
    if value is None or (isinstance(value, str) and not value.strip()):
        if allow_blank:
            return None
        raise AnalysisError("MISSING_AMOUNT", f"Amount cell {cell.coordinate} is blank.")
    if isinstance(value, bool):
        raise AnalysisError("INVALID_AMOUNT", f"Amount cell {cell.coordinate} is not numeric.")
    if isinstance(value, str):
        text = value.strip().replace(",", "").replace("₹", "")
        if text in {"-", "–", "—"}:
            return Decimal("0")
        if text.startswith("(") and text.endswith(")"):
            text = f"-{text[1:-1]}"
    else:
        text = str(value)
    try:
        amount = Decimal(text)
    except InvalidOperation as exc:
        raise AnalysisError(
            "INVALID_AMOUNT", f"Amount cell {cell.parent.title}!{cell.coordinate} is not numeric."
        ) from exc
    if not amount.is_finite():
        raise AnalysisError(
            "INVALID_AMOUNT",
            f"Amount cell {cell.parent.title}!{cell.coordinate} must be finite.",
        )
    return amount


def _source_unit_issues(sheets: list[Worksheet]) -> list[AnalysisIssue]:
    text = " ".join(
        _cell_text(sheet.cell(row, column)).casefold()
        for sheet in sheets
        for row in range(1, min(sheet.max_row, 15) + 1)
        for column in range(1, min(sheet.max_column, 8) + 1)
    )
    units = [
        token
        for token in ("crore", "lakh", "million", "thousand", "hundred", "inr", "rupee", "₹")
        if token in text
    ]
    if not units:
        return [
            AnalysisIssue(
                code="PRESENTATION_UNIT_NOT_DETECTED",
                severity=IssueSeverity.REVIEW_REQUIRED,
                message=(
                    "The source does not state a unit; INR/full rupees is only a proposed default."
                ),
            )
        ]
    scaled = {unit for unit in units if unit not in {"inr", "rupee", "₹"}}
    if len(scaled) > 1:
        return [
            AnalysisIssue(
                code="AMBIGUOUS_PRESENTATION_UNIT",
                severity=IssueSeverity.HARD_BLOCK,
                message="More than one presentation unit was detected.",
            )
        ]
    return []


def _source_header_text(sheets: list[Worksheet]) -> str:
    return " ".join(
        _cell_text(sheet.cell(row, column)).casefold()
        for sheet in sheets
        for row in range(1, min(sheet.max_row, 15) + 1)
        for column in range(1, min(sheet.max_column, 8) + 1)
    )


def _entity_issues(
    sheets: list[Worksheet],
    context: EngagementContext,
) -> list[AnalysisIssue]:
    text = " ".join(
        _cell_text(sheet.cell(row, column))
        for sheet in sheets
        for row in range(1, min(sheet.max_row, 30) + 1)
        for column in range(1, min(sheet.max_column, 12) + 1)
    )
    pans = {match.group().upper() for match in re.finditer(r"[A-Z]{5}\d{4}[A-Z]", text.upper())}
    if context.pan and pans:
        if context.pan.upper() in pans:
            return []
        return [
            AnalysisIssue(
                code="ENTITY_PAN_MISMATCH",
                severity=IssueSeverity.HARD_BLOCK,
                message="The source PAN does not match the engagement entity.",
            )
        ]
    normalized_name = _normalize_identity(context.entity_name)
    if normalized_name and normalized_name in _normalize_identity(text):
        return []
    return [
        AnalysisIssue(
            code="ENTITY_EVIDENCE_NOT_FOUND",
            severity=IssueSeverity.HARD_BLOCK,
            message="The source does not contain an exact entity name or matching PAN.",
        )
    ]


def _normalize_header(value: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(value or "").casefold())


def _normalize_identity(value: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", value.casefold()).split())


def _cell_text(cell: Cell) -> str:
    return "" if cell.value is None else str(cell.value).strip()
