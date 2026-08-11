from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Any, cast
from uuid import UUID, uuid4


class SourcePurpose(StrEnum):
    CURRENT_TRIAL_BALANCE = "CURRENT_TRIAL_BALANCE"
    PRIOR_FINANCIAL_STATEMENTS = "PRIOR_FINANCIAL_STATEMENTS"


class SourceFormat(StrEnum):
    XLSX = "XLSX"
    PDF = "PDF"
    TALLY_XML = "TALLY_XML"
    TALLY_NCE_XML = "TALLY_NCE_XML"


class IssueSeverity(StrEnum):
    HARD_BLOCK = "HARD_BLOCK"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    INFORMATION = "INFORMATION"


class AnalysisError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


@dataclass(frozen=True)
class ReportingPeriod:
    start: date
    end: date

    def to_dict(self) -> dict[str, str]:
        return {"start": self.start.isoformat(), "end": self.end.isoformat()}


@dataclass(frozen=True)
class EngagementContext:
    period_start: date
    period_end: date
    entity_name: str
    pan: str | None = None
    entity_constitution: str = "OTHER"
    comparative_period_start: date | None = None
    comparative_period_end: date | None = None
    currency: str = "INR"
    presentation_unit: str = "FULL_RUPEES"

    def fingerprint(self) -> str:
        payload = {
            "comparative_period_end": _date_text(self.comparative_period_end),
            "comparative_period_start": _date_text(self.comparative_period_start),
            "currency": self.currency,
            "entity_constitution": self.entity_constitution,
            "entity_name": self.entity_name,
            "pan": self.pan,
            "period_end": self.period_end.isoformat(),
            "period_start": self.period_start.isoformat(),
            "presentation_unit": self.presentation_unit,
        }
        return hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()


@dataclass(frozen=True)
class AnalysisIssue:
    code: str
    severity: IssueSeverity
    message: str
    difference: Decimal | None = None

    def to_dict(self) -> dict[str, str | None]:
        return {
            "code": self.code,
            "severity": self.severity.value,
            "message": self.message,
            "difference": _decimal_text(self.difference),
        }


@dataclass(frozen=True)
class CandidateLedger:
    ledger_name: str
    closing_balance: Decimal
    opening_balance: Decimal | None = None
    source_parent_group: str | None = None
    source_account_type: str | None = None
    source_locator: str | None = None

    def to_dict(self) -> dict[str, str | None]:
        return {
            "ledger_name": self.ledger_name,
            "closing_balance": _decimal_text(self.closing_balance),
            "opening_balance": _decimal_text(self.opening_balance),
            "source_parent_group": self.source_parent_group,
            "source_account_type": self.source_account_type,
            "source_locator": self.source_locator,
        }


@dataclass(frozen=True)
class CandidateFact:
    key: str
    amount: Decimal
    source_label: str
    source_locator: str

    def to_dict(self) -> dict[str, str]:
        return {
            "key": self.key,
            "amount": _decimal_text(self.amount) or "0",
            "source_label": self.source_label,
            "source_locator": self.source_locator,
        }


@dataclass(frozen=True)
class UnmappedLine:
    source_label: str
    amount: Decimal
    source_locator: str

    def to_dict(self) -> dict[str, str]:
        return {
            "source_label": self.source_label,
            "amount": _decimal_text(self.amount) or "0",
            "source_locator": self.source_locator,
        }


@dataclass(frozen=True)
class SheetInfo:
    name: str
    state: str

    def to_dict(self) -> dict[str, str]:
        return {"name": self.name, "state": self.state}


@dataclass(frozen=True)
class SourceAnalysis:
    purpose: SourcePurpose
    source_format: SourceFormat
    analysis_id: str = field(default_factory=lambda: str(uuid4()))
    expected_period: ReportingPeriod | None = None
    selected_period: ReportingPeriod | None = None
    ignored_period_labels: tuple[str, ...] = ()
    period_expansion_confirmation_required: bool = False
    ledgers: tuple[CandidateLedger, ...] = ()
    facts: tuple[CandidateFact, ...] = ()
    unmapped_lines: tuple[UnmappedLine, ...] = ()
    issues: tuple[AnalysisIssue, ...] = ()
    sheets: tuple[SheetInfo, ...] = ()
    detected_unit: str | None = None
    context_fingerprint: str = "UNBOUND"
    raw_file_retained: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "analysis_id": self.analysis_id,
            "purpose": self.purpose.value,
            "source_format": self.source_format.value,
            "expected_period": (
                None if self.expected_period is None else self.expected_period.to_dict()
            ),
            "selected_period": (
                None if self.selected_period is None else self.selected_period.to_dict()
            ),
            "ignored_period_labels": list(self.ignored_period_labels),
            "period_expansion_confirmation_required": (self.period_expansion_confirmation_required),
            "ledgers": [ledger.to_dict() for ledger in self.ledgers],
            "facts": [fact.to_dict() for fact in self.facts],
            "unmapped_lines": [line.to_dict() for line in self.unmapped_lines],
            "issues": [issue.to_dict() for issue in self.issues],
            "sheets": [sheet.to_dict() for sheet in self.sheets],
            "detected_unit": self.detected_unit,
            "context_fingerprint": self.context_fingerprint,
            "raw_file_retained": self.raw_file_retained,
        }

    @classmethod
    def from_dict(cls, value: object) -> SourceAnalysis:
        try:
            payload = _strict_mapping(
                value,
                {
                    "analysis_id",
                    "purpose",
                    "source_format",
                    "expected_period",
                    "selected_period",
                    "ignored_period_labels",
                    "period_expansion_confirmation_required",
                    "ledgers",
                    "facts",
                    "unmapped_lines",
                    "issues",
                    "sheets",
                    "detected_unit",
                    "context_fingerprint",
                    "raw_file_retained",
                },
            )
            analysis_id = _required_string(payload["analysis_id"])
            UUID(analysis_id)
            retained = payload["raw_file_retained"]
            if retained is not False:
                raise ValueError("raw_file_retained must be false")
            return cls(
                analysis_id=analysis_id,
                purpose=SourcePurpose(_required_string(payload["purpose"])),
                source_format=SourceFormat(_required_string(payload["source_format"])),
                expected_period=_period_from_payload(payload["expected_period"]),
                selected_period=_period_from_payload(payload["selected_period"]),
                ignored_period_labels=tuple(
                    _required_string(item)
                    for item in _strict_list(payload["ignored_period_labels"])
                ),
                period_expansion_confirmation_required=_required_bool(
                    payload["period_expansion_confirmation_required"]
                ),
                ledgers=tuple(
                    _ledger_from_payload(item) for item in _strict_list(payload["ledgers"])
                ),
                facts=tuple(_fact_from_payload(item) for item in _strict_list(payload["facts"])),
                unmapped_lines=tuple(
                    _unmapped_from_payload(item) for item in _strict_list(payload["unmapped_lines"])
                ),
                issues=tuple(_issue_from_payload(item) for item in _strict_list(payload["issues"])),
                sheets=tuple(_sheet_from_payload(item) for item in _strict_list(payload["sheets"])),
                detected_unit=_optional_string(payload["detected_unit"]),
                context_fingerprint=_required_string(payload["context_fingerprint"]),
                raw_file_retained=False,
            )
        except (InvalidOperation, KeyError, TypeError, ValueError) as exc:
            raise AnalysisError(
                "INVALID_ANALYSIS_PAYLOAD",
                "The submitted source analysis payload has an invalid or unknown field.",
            ) from exc


def _decimal_text(value: Decimal | None) -> str | None:
    if value is None:
        return None
    return format(value, "f")


def _date_text(value: date | None) -> str | None:
    return None if value is None else value.isoformat()


def _strict_mapping(value: object, fields: set[str]) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != fields:
        raise ValueError("unexpected mapping fields")
    if not all(isinstance(key, str) for key in value):
        raise ValueError("mapping keys must be strings")
    return value


def _strict_list(value: object) -> list[Any]:
    if not isinstance(value, list):
        raise ValueError("expected list")
    return value


def _required_string(value: object) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError("expected non-empty string")
    return value


def _optional_string(value: object) -> str | None:
    if value is None:
        return None
    return _required_string(value)


def _required_bool(value: object) -> bool:
    if not isinstance(value, bool):
        raise ValueError("expected boolean")
    return value


def _decimal_from_payload(value: object, *, optional: bool = False) -> Decimal | None:
    if value is None and optional:
        return None
    if not isinstance(value, str):
        raise ValueError("decimal values must use JSON strings")
    parsed = Decimal(value)
    if not parsed.is_finite():
        raise ValueError("decimal must be finite")
    return parsed


def _period_from_payload(value: object) -> ReportingPeriod | None:
    if value is None:
        return None
    payload = _strict_mapping(value, {"start", "end"})
    start = date.fromisoformat(_required_string(payload["start"]))
    end = date.fromisoformat(_required_string(payload["end"]))
    if end < start:
        raise ValueError("period end precedes start")
    return ReportingPeriod(start, end)


def _ledger_from_payload(value: object) -> CandidateLedger:
    payload = _strict_mapping(
        value,
        {
            "ledger_name",
            "closing_balance",
            "opening_balance",
            "source_parent_group",
            "source_account_type",
            "source_locator",
        },
    )
    closing = cast(Decimal, _decimal_from_payload(payload["closing_balance"]))
    return CandidateLedger(
        ledger_name=_required_string(payload["ledger_name"]),
        closing_balance=closing,
        opening_balance=_decimal_from_payload(payload["opening_balance"], optional=True),
        source_parent_group=_optional_string(payload["source_parent_group"]),
        source_account_type=_optional_string(payload["source_account_type"]),
        source_locator=_optional_string(payload["source_locator"]),
    )


def _fact_from_payload(value: object) -> CandidateFact:
    payload = _strict_mapping(value, {"key", "amount", "source_label", "source_locator"})
    amount = cast(Decimal, _decimal_from_payload(payload["amount"]))
    return CandidateFact(
        key=_required_string(payload["key"]),
        amount=amount,
        source_label=_required_string(payload["source_label"]),
        source_locator=_required_string(payload["source_locator"]),
    )


def _unmapped_from_payload(value: object) -> UnmappedLine:
    payload = _strict_mapping(value, {"source_label", "amount", "source_locator"})
    amount = cast(Decimal, _decimal_from_payload(payload["amount"]))
    return UnmappedLine(
        source_label=_required_string(payload["source_label"]),
        amount=amount,
        source_locator=_required_string(payload["source_locator"]),
    )


def _issue_from_payload(value: object) -> AnalysisIssue:
    payload = _strict_mapping(value, {"code", "severity", "message", "difference"})
    return AnalysisIssue(
        code=_required_string(payload["code"]),
        severity=IssueSeverity(_required_string(payload["severity"])),
        message=_required_string(payload["message"]),
        difference=_decimal_from_payload(payload["difference"], optional=True),
    )


def _sheet_from_payload(value: object) -> SheetInfo:
    payload = _strict_mapping(value, {"name", "state"})
    return SheetInfo(
        name=_required_string(payload["name"]),
        state=_required_string(payload["state"]),
    )
