from __future__ import annotations

import csv
import re
from collections.abc import Sequence
from io import BytesIO, StringIO
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

from app.core.config import get_settings
from app.domain.imports.common import (
    amount_or_zero,
    hard_block,
    merge_duplicate_ledgers,
    parse_amount,
    require_non_empty_ledgers,
    validate_trial_balance_total,
)
from app.domain.imports.models import (
    BalanceConvention,
    ImportResult,
    NormalizedLedger,
    SourceChannel,
)

ACCEPTED_EXTENSIONS = {".xlsx", ".xlsm", ".csv", ".tsv"}

HEADER_ALIASES = {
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


def parse_excel_csv_import(
    filename: str,
    file_bytes: bytes,
    *,
    positive_values_represent: BalanceConvention | None = None,
) -> ImportResult:
    rows = _load_rows(filename, file_bytes)
    ledgers = _rows_to_ledgers(rows, positive_values_represent=positive_values_represent)
    merged_ledgers, duplicate_issues = merge_duplicate_ledgers(ledgers)
    return ImportResult(
        source_channel=SourceChannel.EXCEL_CSV,
        ledgers=merged_ledgers,
        issues=duplicate_issues,
    )


def _load_rows(filename: str, file_bytes: bytes) -> list[dict[str, object]]:
    extension = Path(filename).suffix.lower()
    if extension not in ACCEPTED_EXTENSIONS:
        hard_block(
            "UNRECOGNISED_FILE_FORMAT",
            "Unrecognised file format. Accepted formats are .xlsx, .xlsm, .csv, .tsv.",
        )

    if extension in {".csv", ".tsv"}:
        return _load_delimited(file_bytes, delimiter="\t" if extension == ".tsv" else ",")
    if extension in {".xlsx", ".xlsm"}:
        return _load_openpyxl(file_bytes)
    raise AssertionError("unreachable")


def _load_delimited(file_bytes: bytes, *, delimiter: str) -> list[dict[str, object]]:
    text = _decode_text(file_bytes)
    reader = csv.DictReader(StringIO(text), delimiter=delimiter)
    if not reader.fieldnames:
        hard_block("ZERO_ROW_IMPORT", "Import file contains no header row.")
    data: list[dict[str, object]] = []
    for row in reader:
        if _is_blank_row(row.values()):
            continue
        data.append(dict(row))
        _enforce_row_limit(len(data))
    return data


def _load_openpyxl(file_bytes: bytes) -> list[dict[str, object]]:
    workbook = load_workbook(BytesIO(file_bytes), read_only=True, data_only=True)
    sheet = workbook.active
    iterator = sheet.iter_rows(values_only=True)
    try:
        header_row = next(iterator)
    except StopIteration as exc:
        hard_block("ZERO_ROW_IMPORT", "Import workbook contains no rows.")
        raise AssertionError("unreachable") from exc
    headers = ["" if cell is None else str(cell) for cell in header_row]
    data: list[dict[str, object]] = []
    for row in iterator:
        if _is_blank_row(row):
            continue
        data.append(dict(zip(headers, row, strict=False)))
        _enforce_row_limit(len(data))
    return data


def _enforce_row_limit(row_count: int) -> None:
    max_rows = get_settings().max_spreadsheet_rows
    if row_count > max_rows:
        hard_block(
            "SPREADSHEET_ROW_LIMIT_EXCEEDED",
            f"Import file exceeds the configured {max_rows} row limit.",
        )


def _rows_to_ledgers(
    rows: list[dict[str, object]],
    *,
    positive_values_represent: BalanceConvention | None,
) -> list[NormalizedLedger]:
    require_non_empty_raw_rows(rows)
    ledgers: list[NormalizedLedger] = []
    used_debit_credit = False

    for row in rows:
        normalised = _normalise_row(row)
        ledger_name = str(normalised.get("ledger_name") or "").strip()
        if not ledger_name:
            hard_block("BLANK_LEDGER_NAME", "Ledger name is mandatory for every imported row.")

        debit_present = "debit" in normalised
        credit_present = "credit" in normalised
        closing_present = "closing_balance" in normalised

        if debit_present or credit_present:
            if not debit_present or not credit_present:
                hard_block(
                    "MISSING_DEBIT_CREDIT_COLUMN",
                    "Debit and Credit columns must both be present when using Dr/Cr import.",
                )
            used_debit_credit = True
            closing_balance = _closing_from_debit_credit(normalised, ledger_name)
        elif closing_present:
            closing_balance = _closing_from_signed_balance(
                normalised.get("closing_balance"),
                positive_values_represent=positive_values_represent,
            )
        else:
            hard_block(
                "MISSING_BALANCE",
                f"Ledger {ledger_name} has no debit, credit, or closing balance.",
            )

        ledgers.append(
            NormalizedLedger(
                ledger_name=ledger_name,
                source_parent_group=_optional_text(normalised.get("source_parent_group")),
                source_account_type=_optional_text(normalised.get("source_account_type")),
                opening_balance=_optional_import_amount(
                    normalised.get("opening_balance"),
                    ledger_name=ledger_name,
                    column="opening balance",
                ),
                closing_balance=closing_balance,
                source_channel=SourceChannel.EXCEL_CSV,
            )
        )

    require_non_empty_ledgers(ledgers)
    if used_debit_credit:
        validate_trial_balance_total(ledgers)
    return ledgers


def require_non_empty_raw_rows(rows: list[dict[str, object]]) -> None:
    if not rows:
        hard_block("ZERO_ROW_IMPORT", "Import file contains no ledger rows.")


def _closing_from_debit_credit(row: dict[str, object], ledger_name: str) -> float:
    for column in ("debit", "credit"):
        value = row.get(column)
        if not _is_blank_amount(value) and (
            isinstance(value, bool) or parse_amount(value) is None
        ):
            hard_block(
                "INVALID_AMOUNT",
                f"Ledger {ledger_name} has a non-numeric {column} amount.",
            )
    debit = amount_or_zero(row.get("debit"))
    credit = amount_or_zero(row.get("credit"))
    if debit < 0 or credit < 0:
        hard_block(
            "NEGATIVE_DEBIT_CREDIT_AMOUNT",
            "Debit and credit column amounts must be positive or blank.",
        )
    if debit > 0 and credit > 0:
        hard_block(
            "ROW_HAS_BOTH_DEBIT_AND_CREDIT",
            f"Ledger {ledger_name} has both debit and credit values.",
        )
    return credit - debit


def _closing_from_signed_balance(
    value: object,
    *,
    positive_values_represent: BalanceConvention | None,
) -> float:
    amount = parse_amount(value)
    if amount is None:
        hard_block("MISSING_BALANCE", "Signed closing balance is blank.")
    if positive_values_represent is None:
        hard_block(
            "SIGNED_BALANCE_CONVENTION_REQUIRED",
            "Signed balance imports must state whether positive values represent debit "
            "or credit balances.",
        )
    if positive_values_represent == BalanceConvention.DEBIT:
        return -amount
    return amount


def _normalise_row(row: dict[str, object]) -> dict[str, object]:
    normalised: dict[str, object] = {}
    for header, value in row.items():
        canonical = HEADER_ALIASES.get(_normalise_header(header))
        if canonical is None:
            continue
        normalised[canonical] = value
    return normalised


def _normalise_header(header: object) -> str:
    return re.sub(r"[^a-z0-9]", "", str(header).strip().lower())


def _optional_text(value: object | None) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _is_blank_row(values: Sequence[object] | Any) -> bool:
    return all(value is None or str(value).strip() == "" for value in values)


def _is_blank_amount(value: object | None) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _optional_import_amount(
    value: object | None,
    *,
    ledger_name: str,
    column: str,
) -> float | None:
    if _is_blank_amount(value):
        return None
    amount = None if isinstance(value, bool) else parse_amount(value)
    if amount is None:
        hard_block(
            "INVALID_AMOUNT",
            f"Ledger {ledger_name} has a non-numeric {column} amount.",
        )
    return amount


def _decode_text(file_bytes: bytes) -> str:
    if file_bytes.startswith((b"\xff\xfe", b"\xfe\xff")):
        return file_bytes.decode("utf-16")
    for encoding in ("utf-8-sig", "utf-8", "cp1252"):
        try:
            return file_bytes.decode(encoding)
        except UnicodeDecodeError:
            continue
    return file_bytes.decode("utf-8", errors="replace")
