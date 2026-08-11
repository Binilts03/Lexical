from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import StrEnum
from uuid import uuid4


class Severity(StrEnum):
    HARD_BLOCK = "HARD_BLOCK"
    WARNING = "WARNING"
    INFO = "INFO"


class SourceChannel(StrEnum):
    TALLY_XML = "TALLY_XML"
    TALLY_NCE_XML = "TALLY_NCE_XML"
    ZOHO_API = "ZOHO_API"
    EXCEL_CSV = "EXCEL_CSV"


class BalanceConvention(StrEnum):
    DEBIT = "DEBIT"
    CREDIT = "CREDIT"


class AgeingBucket(StrEnum):
    LESS_THAN_OR_EQUAL_6_MONTHS = "LESS_THAN_OR_EQUAL_6_MONTHS"
    MORE_THAN_6_MONTHS = "MORE_THAN_6_MONTHS"


@dataclass(frozen=True)
class ImportIssue:
    code: str
    severity: Severity
    message: str
    difference: Decimal | float | None = None


class ImportHardBlock(ValueError):
    def __init__(self, issue: ImportIssue) -> None:
        super().__init__(issue.message)
        self.issue = issue


@dataclass(frozen=True)
class NormalizedLedger:
    ledger_name: str
    source_parent_group: str | None
    source_account_type: str | None
    opening_balance: Decimal | float | None
    closing_balance: Decimal | float
    source_channel: SourceChannel
    import_id: str = field(default_factory=lambda: str(uuid4()))


@dataclass(frozen=True)
class BillOutstanding:
    party_name: str
    bill_number: str | None
    bill_date: date | None
    due_date: date | None
    outstanding_amount: float
    source_channel: SourceChannel
    ageing_days: int
    ageing_bucket: AgeingBucket
    is_msme: bool = False


@dataclass(frozen=True)
class StockSummaryRow:
    item_name: str
    stock_group: str | None
    opening_qty: float | None
    opening_value: float | None
    closing_qty: float | None
    closing_value: float | None


@dataclass(frozen=True)
class ZohoAssetReference:
    asset_name: str
    asset_number: str | None
    purchase_price: float | None
    current_value: float | None
    purchase_date: date | None = None
    depreciation_type: str | None = None
    asset_account_id: str | None = None


@dataclass(frozen=True)
class ImportResult:
    source_channel: SourceChannel
    ledgers: list[NormalizedLedger]
    issues: list[ImportIssue]
    trade_receivables: list[BillOutstanding] = field(default_factory=list)
    trade_payables: list[BillOutstanding] = field(default_factory=list)
    stock_summary: list[StockSummaryRow] = field(default_factory=list)
    asset_references: list[ZohoAssetReference] = field(default_factory=list)
    preprocessing_notice_acknowledgement_required: bool = True
