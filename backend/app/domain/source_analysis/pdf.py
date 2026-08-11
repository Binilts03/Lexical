from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation
from io import BytesIO

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from .facts import canonical_fact_for_label
from .models import (
    AnalysisError,
    AnalysisIssue,
    CandidateFact,
    EngagementContext,
    IssueSeverity,
    ReportingPeriod,
    SourceAnalysis,
    SourceFormat,
    SourcePurpose,
    UnmappedLine,
)
from .periods import expected_comparative_period
from .text_evidence import detect_presentation_unit, validate_inr_currency
from .validation import validate_comparative_facts

_ACTIVE_TOKENS = (
    b"/javascript",
    b"/aa",
    b"/openaction",
    b"/launch",
    b"/embeddedfile",
    b"/richmedia",
    b"/submitform",
    b"/xfa",
)
_AMOUNT_RE = re.compile(r"\(\s*[₹]?\s*\d[\d,]*(?:\.\d+)?\s*\)|-?[₹]?\s*\d[\d,]*(?:\.\d+)?")
_FY_RE = re.compile(r"(?:FY\s*)?(20\d{2})\s*[-/]\s*(\d{2,4})", re.IGNORECASE)
_DATE_RE = re.compile(r"(\d{1,2})\s+([A-Za-z]+)\s+(20\d{2})")
_RANGE_RE = re.compile(
    r"(\d{1,2})\s+([A-Za-z]+)\s+(20\d{2})\s+(?:to|[-–—])\s+"
    r"(\d{1,2})\s+([A-Za-z]+)\s+(20\d{2})",
    re.IGNORECASE,
)


def analyze_pdf(
    content: bytes,
    *,
    purpose: SourcePurpose,
    context: EngagementContext,
    max_pages: int,
) -> SourceAnalysis:
    if purpose != SourcePurpose.PRIOR_FINANCIAL_STATEMENTS:
        raise AnalysisError(
            "UNSUPPORTED_PDF_PURPOSE",
            "PDF is supported only for prior financial statements.",
        )
    if not content.startswith(b"%PDF-"):
        raise AnalysisError("INVALID_PDF", "The upload does not have a PDF signature.")
    lowered = content.lower()
    if any(token in lowered for token in _ACTIVE_TOKENS):
        raise AnalysisError(
            "ACTIVE_PDF_CONTENT_NOT_ALLOWED",
            "PDF JavaScript, actions, or embedded content are not accepted.",
        )
    try:
        reader = PdfReader(BytesIO(content), strict=True)
    except (PdfReadError, OSError, ValueError) as exc:
        raise AnalysisError("INVALID_PDF", "The upload is not a readable PDF.") from exc
    if reader.is_encrypted:
        raise AnalysisError("ENCRYPTED_PDF_NOT_ALLOWED", "Encrypted PDFs are not accepted.")
    if len(reader.pages) > max_pages:
        raise AnalysisError(
            "PDF_PAGE_LIMIT_EXCEEDED",
            f"The PDF exceeds the configured {max_pages} page limit.",
        )
    lines: list[tuple[int, int, str]] = []
    for page_number, page in enumerate(reader.pages, start=1):
        if "/Contents" not in page:
            continue
        try:
            text = page.extract_text(extraction_mode="layout") or ""
        except (PdfReadError, TypeError, ValueError) as exc:
            raise AnalysisError(
                "PDF_TEXT_EXTRACTION_FAILED", "PDF text extraction failed."
            ) from exc
        for line_number, line in enumerate(text.splitlines(), start=1):
            if stripped := " ".join(line.split()):
                lines.append((page_number, line_number, stripped))
    if not lines:
        raise AnalysisError(
            "IMAGE_ONLY_PDF_NOT_SUPPORTED",
            "This PDF contains no extractable text; scanned-PDF OCR is not enabled.",
        )
    expected = expected_comparative_period(context)
    facts, unmapped, ignored, period_confirmation_required = _extract_lines(lines, expected)
    plain_text = " ".join(line for _, _, line in lines)
    detected_unit, unit_factor, unit_issues = detect_presentation_unit(plain_text)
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
                message=f"{len(unmapped)} non-zero PDF lines require mapping or exclusion.",
            )
        )
    issues.extend(_entity_issues(plain_text, context))
    issues.extend(unit_issues)
    issues.extend(validate_inr_currency(plain_text))
    return SourceAnalysis(
        purpose=purpose,
        source_format=SourceFormat.PDF,
        expected_period=expected,
        selected_period=expected,
        ignored_period_labels=tuple(sorted(ignored)),
        period_expansion_confirmation_required=period_confirmation_required,
        facts=facts,
        unmapped_lines=unmapped,
        issues=tuple(issues),
        detected_unit=detected_unit,
    )


def _extract_lines(
    lines: list[tuple[int, int, str]],
    expected: ReportingPeriod,
) -> tuple[tuple[CandidateFact, ...], tuple[UnmappedLine, ...], set[str], bool]:
    section = "NOTES"
    active_periods: list[_PeriodToken] = []
    selected_index: int | None = None
    ignored: set[str] = set()
    facts: list[CandidateFact] = []
    unmapped: list[UnmappedLine] = []
    selected_sections: set[str] = set()
    period_confirmation_required = False
    for page_number, line_number, line in lines:
        detected_section = _section_from_line(line)
        if detected_section is not None:
            section = detected_section
            active_periods = []
            selected_index = None
        period_tokens = _period_tokens(line, expected)
        if period_tokens:
            matches = [
                index for index, token in enumerate(period_tokens) if token.period == expected
            ]
            if len(matches) > 1:
                raise AnalysisError(
                    "AMBIGUOUS_EXPECTED_PERIOD",
                    f"PDF page {page_number} contains duplicate expected-period columns.",
                )
            if section != "NOTES" and not matches:
                raise AnalysisError(
                    "EXPECTED_PERIOD_NOT_FOUND_FOR_SECTION",
                    f"The detected {section} section does not contain the expected period.",
                )
            ignored.update(token.label for token in period_tokens if token.period != expected)
            if matches:
                active_periods = period_tokens
                selected_index = matches[0]
                selected_sections.add(section)
                period_confirmation_required = (
                    period_confirmation_required or period_tokens[matches[0]].inferred_from_fy_label
                )
            continue
        if selected_index is None or not active_periods:
            continue
        amount_matches = list(_AMOUNT_RE.finditer(line))
        if len(amount_matches) < len(active_periods):
            continue
        value_matches = amount_matches[-len(active_periods) :]
        selected_match = value_matches[selected_index]
        amount = _parse_amount(selected_match.group())
        label = line[: value_matches[0].start()].strip(" :-–—")
        label = re.sub(r"\s+\d+(?:\.\d+)?\s*$", "", label).strip()
        if not label:
            continue
        locator = f"page {page_number}, line {line_number}"
        definition = canonical_fact_for_label(label)
        if definition is not None:
            facts.append(CandidateFact(definition.key, amount, label, locator))
        elif amount:
            unmapped.append(UnmappedLine(label, amount, locator))
    if not selected_sections:
        raise AnalysisError(
            "EXPECTED_PERIOD_NOT_FOUND",
            f"The PDF does not contain the exact period {expected.start} to {expected.end}.",
        )
    return tuple(facts), tuple(unmapped), ignored, period_confirmation_required


class _PeriodToken:
    def __init__(
        self,
        period: ReportingPeriod,
        label: str,
        start: int,
        *,
        inferred_from_fy_label: bool = False,
    ) -> None:
        self.period = period
        self.label = label
        self.start = start
        self.inferred_from_fy_label = inferred_from_fy_label


def _period_tokens(line: str, expected: ReportingPeriod) -> list[_PeriodToken]:
    tokens: list[_PeriodToken] = []
    occupied: list[tuple[int, int]] = []
    for match in _RANGE_RE.finditer(line):
        tokens.append(
            _PeriodToken(
                ReportingPeriod(
                    _date_from_parts(match.group(1), match.group(2), match.group(3)),
                    _date_from_parts(match.group(4), match.group(5), match.group(6)),
                ),
                match.group(),
                match.start(),
            )
        )
        occupied.append(match.span())
    for match in _FY_RE.finditer(line):
        if _overlaps(match.span(), occupied):
            continue
        year = int(match.group(1))
        tokens.append(
            _PeriodToken(
                ReportingPeriod(date(year, 4, 1), date(year + 1, 3, 31)),
                match.group(),
                match.start(),
                inferred_from_fy_label=True,
            )
        )
        occupied.append(match.span())
    for match in _DATE_RE.finditer(line):
        if _overlaps(match.span(), occupied):
            continue
        end = _date_from_parts(match.group(1), match.group(2), match.group(3))
        period = expected if end == expected.end else ReportingPeriod(date(end.year - 1, 4, 1), end)
        tokens.append(_PeriodToken(period, match.group(), match.start()))
    return sorted(tokens, key=lambda token: token.start)


def _overlaps(span: tuple[int, int], occupied: list[tuple[int, int]]) -> bool:
    return any(span[0] < other_end and other_start < span[1] for other_start, other_end in occupied)


def _section_from_line(line: str) -> str | None:
    normalized = line.casefold()
    if "balance sheet" in normalized or "statement of financial position" in normalized:
        return "BALANCE_SHEET"
    if "profit and loss" in normalized or "statement of p&l" in normalized:
        return "PROFIT_AND_LOSS"
    if "cash flow" in normalized:
        return "CASH_FLOW"
    return None


def _parse_amount(value: str) -> Decimal:
    text = value.strip().replace(",", "").replace("₹", "").replace(" ", "")
    if text.startswith("(") and text.endswith(")"):
        text = f"-{text[1:-1]}"
    try:
        return Decimal(text)
    except InvalidOperation as exc:
        raise AnalysisError("INVALID_AMOUNT", "A selected PDF amount is not numeric.") from exc


def _entity_issues(text: str, context: EngagementContext) -> list[AnalysisIssue]:
    normalized_text = _normalize_identity(text)
    normalized_name = _normalize_identity(context.entity_name)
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
    if normalized_name and normalized_name in normalized_text:
        return []
    return [
        AnalysisIssue(
            code="ENTITY_EVIDENCE_NOT_FOUND",
            severity=IssueSeverity.HARD_BLOCK,
            message="The source does not contain an exact entity name or matching PAN.",
        )
    ]


def _unit_issues(text: str) -> list[AnalysisIssue]:
    normalized = text.casefold()
    units = [
        token
        for token in ("crore", "lakh", "million", "thousand", "hundred", "inr", "rupee", "₹")
        if token in normalized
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


def _normalize_identity(value: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", value.casefold()).split())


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
