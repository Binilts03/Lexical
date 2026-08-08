from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any


@dataclass(frozen=True)
class NoteScheduleInput:
    ledger_id: str
    ledger_name: str
    icai_note: str
    icai_subclassification: str | None
    closing_balance: Decimal
    requires_review: bool
    confirmed: bool
    previous_year_balance: Decimal | None = None


@dataclass(frozen=True)
class InventorySourceInput:
    item_name: str
    stock_group: str | None
    closing_value: Decimal | None
    opening_value: Decimal | None = None


@dataclass(frozen=True)
class ReceivableBillInput:
    party_name: str
    bill_number: str | None
    outstanding_amount: Decimal
    ageing_bucket: str
    is_secured: bool
    is_doubtful: bool
    bill_date: str | None = None
    due_date: str | None = None


@dataclass(frozen=True)
class PayableBillInput:
    party_name: str
    bill_number: str | None
    outstanding_amount: Decimal
    ageing_bucket: str
    is_msme: bool
    bill_date: str | None = None
    due_date: str | None = None


@dataclass(frozen=True)
class AssetSourceInput:
    asset_name: str
    asset_number: str | None
    purchase_price: Decimal | None
    current_value: Decimal | None
    purchase_date: str | None
    depreciation_type: str | None
    asset_account_id: str | None


NOTE_TITLES: dict[int, str] = {
    3: "Owners'/Partners' Capital and Current Accounts",
    4: "Reserves and Surplus",
    5: "Borrowings",
    6: "Deferred Tax",
    7: "Other Long-Term Liabilities",
    8: "Provisions",
    9: "Trade Payables",
    10: "Other Current Liabilities",
    11: "Property, Plant and Equipment and Intangible Assets",
    12: "Investments",
    13: "Loans and Advances",
    14: "Other Non-Current Assets",
    15: "Inventories",
    16: "Trade Receivables",
    17: "Cash and Bank Balances",
    18: "Other Current Assets",
    19: "Revenue from Operations",
    20: "Other Income",
    21: "Cost of Material Consumed / Purchases of Stock-in-Trade",
    22: "Changes in Inventories",
    23: "Employee Benefits Expense",
    24: "Finance Costs",
    25: "Depreciation and Amortization Expense",
    26: "Other Expenses",
    27: "Contingent Liabilities and Commitments",
    28: "Related Party Disclosures",
    29: "Events After the Reporting Period",
    30: "Segment Reporting",
}

MANDATORY_MANUAL_FIELDS: dict[int, tuple[str, ...]] = {
    6: ("deferred_tax_schedule",),
    5: ("security_terms", "repayment_terms"),
    9: ("msmed_details",),
    11: ("ppe_schedule",),
    27: ("contingent_liabilities_details",),
    28: ("related_party_details",),
    29: ("events_after_reporting_period",),
    30: ("segment_information",),
}


def build_note_schedules(
    classifications: list[NoteScheduleInput],
    manual_schedules: dict,
    *,
    inventory_items: list[InventorySourceInput] | None = None,
    receivable_bills: list[ReceivableBillInput] | None = None,
    payable_bills: list[PayableBillInput] | None = None,
    asset_sources: list[AssetSourceInput] | None = None,
    period_start: date | None = None,
    period_end: date | None = None,
) -> dict[str, dict]:
    payable_bills = payable_bills or []
    asset_sources = asset_sources or []
    grouped: dict[int, list[NoteScheduleInput]] = defaultdict(list)
    for classification in classifications:
        note_number = note_number_from_code(classification.icai_note)
        if note_number is not None and 3 <= note_number <= 30:
            grouped[note_number].append(classification)

    schedules: dict[str, dict] = {}
    for number in range(3, 31):
        manual_schedule = manual_schedules.get(f"note_{number}", {})
        manual_fields = dict(manual_schedule.get("manual_fields", {}))
        required_fields = _required_fields(number, grouped[number])
        missing_fields = [
            field for field in required_fields if not str(manual_fields.get(field, "")).strip()
        ]
        rows = [_schedule_row(row) for row in grouped[number]]
        schedule_payload = {
            "title": NOTE_TITLES[number],
            "visible": bool(rows) or bool(manual_fields) or bool(manual_schedule),
            "rows": rows,
            "total_cy": float(_sum_balances(grouped[number])),
            "total_py": _optional_sum_previous_year(grouped[number]),
            "required_manual_fields": list(required_fields),
            "manual_fields": manual_fields,
            "missing_manual_fields": missing_fields,
            "validation_errors": [],
        }
        if number == 3:
            schedule_payload.update(_note_3_payload(manual_schedule, grouped[number]))
        if number == 4:
            schedule_payload.update(_note_4_payload(manual_schedule, grouped[number]))
        if number == 5:
            note_5 = _note_5_payload(manual_schedule, grouped[number])
            schedule_payload.update(note_5)
        if number == 6:
            schedule_payload.update(_note_6_payload(manual_schedule, grouped[number]))
        if number == 7:
            schedule_payload.update(_note_7_payload(manual_schedule, grouped[number]))
        if number == 8:
            schedule_payload.update(_note_8_payload(manual_schedule, grouped[number]))
        if number == 9:
            schedule_payload.update(
                _note_9_payload(manual_schedule, grouped[number], payable_bills)
            )
        if number == 10:
            note_5_schedule = note_5 if "note_5" in locals() else {}
            schedule_payload.update(
                _note_10_payload(
                    manual_schedule,
                    grouped[number],
                    note_5_schedule=note_5_schedule,
                )
            )
        if number == 11:
            schedule_payload.update(
                _note_11_payload(
                    manual_schedule,
                    grouped[number],
                    asset_sources,
                    period_start=period_start,
                    period_end=period_end,
                )
            )
        if number == 12:
            schedule_payload.update(_note_12_payload(manual_schedule, grouped[number]))
        if number == 13:
            schedule_payload.update(_note_13_payload(manual_schedule, grouped[number]))
        if number == 14:
            schedule_payload.update(_note_14_payload(manual_schedule, grouped[number]))
        if number == 15:
            schedule_payload.update(
                _note_15_payload(
                    manual_schedule,
                    grouped[number],
                    inventory_items or [],
                )
            )
        if number == 16:
            schedule_payload.update(
                _note_16_payload(
                    manual_schedule,
                    grouped[number],
                    receivable_bills or [],
                )
            )
        if number == 17:
            schedule_payload.update(_note_17_payload(manual_schedule, grouped[number]))
        if number == 18:
            schedule_payload.update(_note_18_payload(manual_schedule, grouped[number]))
        if number == 19:
            schedule_payload.update(_note_19_payload(manual_schedule, grouped[number]))
        if number == 20:
            schedule_payload.update(_note_20_payload(manual_schedule, grouped[number]))
        if number == 21:
            schedule_payload.update(_note_21_payload(manual_schedule, grouped[number]))
        if number == 22:
            schedule_payload.update(
                _note_22_payload(
                    manual_schedule,
                    grouped[number],
                    inventory_items or [],
                )
            )
        if number == 23:
            schedule_payload.update(_note_23_payload(manual_schedule, grouped[number]))
        if number == 24:
            schedule_payload.update(_note_24_payload(manual_schedule, grouped[number]))
        if number == 25:
            schedule_payload.update(_note_25_payload(manual_schedule, grouped[number]))
        if number == 26:
            schedule_payload.update(
                _note_26_payload(
                    manual_schedule,
                    grouped[number],
                    revenue_total=abs(_sum_balances(grouped[19])),
                )
            )
        if number == 27:
            schedule_payload.update(_note_27_payload(manual_schedule))
        if number == 28:
            schedule_payload.update(_note_28_payload(manual_schedule))
        if number == 29:
            schedule_payload.update(_note_29_payload(manual_schedule))
        if number == 30:
            schedule_payload.update(_note_30_payload(manual_schedule))
        schedules[f"note_{number}"] = schedule_payload
    return schedules


def note_number_from_code(icai_note: str) -> int | None:
    if not icai_note.startswith("NOTE_"):
        return None
    suffix = icai_note.removeprefix("NOTE_")
    digits = ""
    for character in suffix:
        if character.isdigit():
            digits += character
        else:
            break
    return int(digits) if digits else None


def _required_fields(number: int, rows: list[NoteScheduleInput]) -> tuple[str, ...]:
    if not rows:
        return ()
    return MANDATORY_MANUAL_FIELDS.get(number, ())


def _schedule_row(row: NoteScheduleInput) -> dict:
    return {
        "ledger_id": row.ledger_id,
        "ledger_name": row.ledger_name,
        "icai_note": row.icai_note,
        "icai_subclassification": row.icai_subclassification,
        "current_year": float(row.closing_balance),
        "previous_year": (
            float(row.previous_year_balance) if row.previous_year_balance is not None else None
        ),
        "confirmed": row.confirmed,
        "requires_review": row.requires_review,
    }


BORROWING_CLASSIFICATIONS = {"long_term", "short_term"}


def _note_4_payload(manual_schedule: dict, rows: list[NoteScheduleInput]) -> dict:
    manual_rows = manual_schedule.get("reserves", [])
    categories, details = _ledger_category_payload(
        rows,
        categories=(
            "revaluation_reserve",
            "capital_reserve",
            "general_reserve",
            "revenue_reserve",
            "undistributed_surplus",
            "others",
        ),
        classifier=_note_4_category,
        manual_rows=manual_rows,
        manual_category="others",
    )
    errors = _reconciliation_errors(
        code="NOTE_4_RESERVES_RECONCILIATION_FAILED",
        message="Note 4 reserves and surplus must reconcile to classified reserve balances.",
        scheduled_total=_category_total(categories),
        classified_total=_sum_balances(rows),
    )
    errors.extend(
        _manual_detail_description_errors(
            manual_rows,
            note_number=4,
            row_label="reserve",
        )
    )
    return {
        "categories": categories,
        "details": details,
        "validation_errors": errors,
    }


def _note_4_category(row: NoteScheduleInput) -> str:
    text = _classification_text(row)
    if "revaluation" in text:
        return "revaluation_reserve"
    if "capital reserve" in text:
        return "capital_reserve"
    if "general reserve" in text:
        return "general_reserve"
    if "revenue reserve" in text:
        return "revenue_reserve"
    if "profit" in text or "surplus" in text:
        return "undistributed_surplus"
    return "others"


def _note_5_payload(manual_schedule: dict, rows: list[NoteScheduleInput]) -> dict:
    manual_fields = dict(manual_schedule.get("manual_fields", {}))
    borrowings = [
        _borrowing_row(row)
        for row in manual_schedule.get("borrowings", [])
        if isinstance(row, dict)
    ]
    long_term_total = sum(
        (_decimal(row["amount_cy"]) for row in borrowings if row["classification"] == "long_term"),
        Decimal("0.00"),
    )
    short_term_total = sum(
        (_decimal(row["amount_cy"]) for row in borrowings if row["classification"] == "short_term"),
        Decimal("0.00"),
    )
    scheduled_total = long_term_total + short_term_total
    classified_total = _sum_balances(rows)
    missing_fields: list[str] = []
    errors: list[dict[str, str]] = []
    if rows and not borrowings:
        missing_fields.extend(
            field
            for field in ("security_terms", "repayment_terms")
            if not str(manual_fields.get(field, "")).strip()
        )
        errors.append(
            {
                "code": "NOTE_5_BORROWING_SCHEDULE_REQUIRED",
                "message": (
                    "Note 5 classified borrowings require a borrowing schedule before final export."
                ),
            }
        )
    for index, row in enumerate(borrowings, start=1):
        if _decimal(row["amount_cy"]) and not row["lender_name"]:
            errors.append(
                {
                    "code": "NOTE_5_LENDER_NAME_REQUIRED",
                    "message": f"Note 5 borrowing row {index} requires lender name.",
                }
            )
        if row["classification"] not in BORROWING_CLASSIFICATIONS:
            errors.append(
                {
                    "code": "NOTE_5_BORROWING_CLASSIFICATION_INVALID",
                    "message": f"Note 5 borrowing row {index} must be long_term or short_term.",
                }
            )
        if row["security_status"] == "secured" and not row["security_terms"]:
            errors.append(
                {
                    "code": "NOTE_5_SECURITY_TERMS_REQUIRED",
                    "message": f"Note 5 secured borrowing row {index} requires security terms.",
                }
            )
        if row["classification"] == "long_term" and not row["repayment_terms"]:
            errors.append(
                {
                    "code": "NOTE_5_REPAYMENT_TERMS_REQUIRED",
                    "message": f"Note 5 long-term borrowing row {index} requires repayment terms.",
                }
            )
    if borrowings and not _is_decimal_close(scheduled_total, classified_total):
        errors.append(
            {
                "code": "NOTE_5_BORROWING_RECONCILIATION_FAILED",
                "message": (
                    "Note 5 borrowing schedule must reconcile to classified borrowing balances."
                ),
            }
        )
    lease_workings = [
        _lease_working_row(row)
        for row in manual_schedule.get("lease_workings", [])
        if isinstance(row, dict)
    ]
    errors.extend(_lease_working_errors(lease_workings))
    lease_closing_total = sum(
        (_decimal(row["closing_liability_cy"]) for row in lease_workings),
        Decimal("0.00"),
    )
    finance_lease_borrowing_total = sum(
        (
            _decimal(row["amount_cy"])
            for row in borrowings
            if row["borrowing_kind"] == "finance_lease_obligation"
        ),
        Decimal("0.00"),
    )
    lease_current_maturity_total = sum(
        (_decimal(row["current_maturity_cy"]) for row in lease_workings),
        Decimal("0.00"),
    )
    non_lease_current_maturity_total = sum(
        (
            _decimal(row["current_maturity_amount_cy"])
            for row in borrowings
            if row["borrowing_kind"] != "finance_lease_obligation"
        ),
        Decimal("0.00"),
    )
    current_maturity_total_cy = (
        non_lease_current_maturity_total + lease_current_maturity_total
        if lease_workings
        else sum(
            (_decimal(row["current_maturity_amount_cy"]) for row in borrowings),
            Decimal("0.00"),
        )
    )
    if lease_workings and not _is_decimal_close(
        lease_closing_total,
        finance_lease_borrowing_total,
    ):
        errors.append(
            {
                "code": "NOTE_5_LEASE_RECONCILIATION_FAILED",
                "message": (
                    "Finance-lease working closing liabilities must reconcile to the "
                    "finance-lease obligation rows in Note 5."
                ),
            }
        )
    return {
        "borrowings": borrowings,
        "lease_workings": lease_workings,
        "lease_closing_total_cy": float(lease_closing_total),
        "long_term_total_cy": float(long_term_total),
        "short_term_total_cy": float(short_term_total),
        "current_maturity_total_cy": float(current_maturity_total_cy),
        "missing_manual_fields": missing_fields,
        "validation_errors": errors,
    }


def _lease_working_row(row: dict) -> dict:
    opening = _decimal(row.get("opening_liability_cy"))
    additions = _decimal(row.get("new_obligations_cy"))
    finance_charge = _decimal(row.get("finance_charge_cy"))
    payments = _decimal(row.get("payments_cy"))
    closing = opening + additions + finance_charge - payments
    current_maturity = _decimal(row.get("current_maturity_cy"))
    return {
        "lease_name": str(row.get("lease_name", "")).strip(),
        "lessor_name": str(row.get("lessor_name", "")).strip(),
        "interest_rate_percent": float(_decimal(row.get("interest_rate_percent"))),
        "opening_liability_cy": float(opening),
        "new_obligations_cy": float(additions),
        "finance_charge_cy": float(finance_charge),
        "payments_cy": float(payments),
        "closing_liability_cy": float(closing),
        "current_maturity_cy": float(current_maturity),
        "non_current_liability_cy": float(closing - current_maturity),
        "repayment_terms": str(row.get("repayment_terms", "")).strip(),
        "working_reference": str(row.get("working_reference", "")).strip(),
    }


def _lease_working_errors(rows: list[dict]) -> list[dict[str, str]]:
    errors: list[dict[str, str]] = []
    for index, row in enumerate(rows, start=1):
        if not row["lease_name"]:
            errors.append(
                {
                    "code": "NOTE_5_LEASE_NAME_REQUIRED",
                    "message": f"Finance-lease working row {index} requires a lease name.",
                }
            )
        if _decimal(row["current_maturity_cy"]) > _decimal(row["closing_liability_cy"]):
            errors.append(
                {
                    "code": "NOTE_5_LEASE_CURRENT_MATURITY_INVALID",
                    "message": (
                        f"Finance-lease working row {index} current maturity cannot exceed "
                        "the closing obligation."
                    ),
                }
            )
        if not row["working_reference"]:
            errors.append(
                {
                    "code": "NOTE_5_LEASE_WORKING_REFERENCE_REQUIRED",
                    "message": (
                        f"Finance-lease working row {index} requires a calculation or "
                        "agreement reference."
                    ),
                }
            )
    return errors


def _borrowing_row(row: dict) -> dict:
    classification = str(row.get("classification", "")).strip().lower()
    security_status = str(row.get("security_status", "unsecured")).strip().lower()
    borrowing_kind = str(row.get("borrowing_kind", "term_loan")).strip().lower()
    lender_type = str(row.get("lender_type", "other_parties")).strip().lower()
    if borrowing_kind not in {
        "term_loan",
        "loan_repayable_on_demand",
        "deferred_payment_liability",
        "related_party_loan",
        "finance_lease_obligation",
        "other_loan",
    }:
        borrowing_kind = "other_loan"
    if lender_type not in {"banks", "other_parties"}:
        lender_type = "other_parties"
    return {
        "lender_name": str(row.get("lender_name", "")).strip(),
        "classification": classification,
        "security_status": security_status,
        "borrowing_kind": borrowing_kind,
        "lender_type": lender_type,
        "amount_cy": float(_decimal(row.get("amount_cy"))),
        "amount_py": _optional_float(row.get("amount_py")),
        "security_terms": str(row.get("security_terms", "")).strip(),
        "repayment_terms": str(row.get("repayment_terms", "")).strip(),
        "guaranteed_by_owners_amount": float(_decimal(row.get("guaranteed_by_owners_amount"))),
        "current_maturity_amount_cy": float(_decimal(row.get("current_maturity_amount_cy"))),
    }


DEFERRED_TAX_ASSET_CATEGORIES = (
    "expenses_allowable_on_payment",
    "provision_for_doubtful_debts",
    "depreciation_timing_difference",
    "others",
)

DEFERRED_TAX_LIABILITY_CATEGORIES = (
    "depreciation_timing_difference",
    "others",
)


def _note_6_payload(manual_schedule: dict, rows: list[NoteScheduleInput]) -> dict:
    raw_schedule = manual_schedule.get("deferred_tax_schedule")
    missing_fields: list[str] = []
    errors: list[dict[str, str]] = []
    if rows and not isinstance(raw_schedule, dict):
        missing_fields.append("deferred_tax_schedule")
        raw_schedule = {}
    elif not isinstance(raw_schedule, dict):
        raw_schedule = {}
    assets = _deferred_tax_section(
        raw_schedule.get("assets", {}),
        DEFERRED_TAX_ASSET_CATEGORIES,
    )
    liabilities = _deferred_tax_section(
        raw_schedule.get("liabilities", {}),
        DEFERRED_TAX_LIABILITY_CATEGORIES,
    )
    asset_closing = _deferred_tax_closing_total(assets)
    liability_closing = _deferred_tax_closing_total(liabilities)
    net_closing = liability_closing - asset_closing
    if rows and not missing_fields:
        errors = _signed_reconciliation_errors(
            code="NOTE_6_DEFERRED_TAX_RECONCILIATION_FAILED",
            message=(
                "Note 6 deferred tax schedule must reconcile to classified deferred tax balances."
            ),
            scheduled_total=net_closing,
            classified_total=_sum_balances(rows),
        )
    return {
        "deferred_tax_assets": assets,
        "deferred_tax_liabilities": liabilities,
        "gross_deferred_tax_asset_cy": float(asset_closing),
        "gross_deferred_tax_liability_cy": float(liability_closing),
        "net_deferred_tax_liability_cy": float(net_closing),
        "missing_manual_fields": missing_fields,
        "validation_errors": errors,
    }


def _deferred_tax_section(raw_section: Any, categories: tuple[str, ...]) -> dict:
    if not isinstance(raw_section, dict):
        raw_section = {}
    return {category: _deferred_tax_row(raw_section.get(category, {})) for category in categories}


def _deferred_tax_row(raw_row: Any) -> dict:
    if not isinstance(raw_row, dict):
        raw_row = {}
    opening = _decimal(raw_row.get("opening_cy"))
    charge = _decimal(raw_row.get("charge_benefit_cy"))
    closing = raw_row.get("closing_cy")
    if closing in {None, ""}:
        closing = opening + charge
    return {
        "opening_cy": float(opening),
        "charge_benefit_cy": float(charge),
        "closing_cy": float(_decimal(closing)),
    }


def _deferred_tax_closing_total(section: dict) -> Decimal:
    return sum(
        (_decimal(row["closing_cy"]) for row in section.values()),
        Decimal("0.00"),
    )


def _note_7_payload(manual_schedule: dict, rows: list[NoteScheduleInput]) -> dict:
    manual_rows = manual_schedule.get("other_long_term_liabilities", [])
    categories, details = _ledger_category_payload(
        rows,
        categories=("advances_from_customers", "others"),
        classifier=_note_7_category,
        manual_rows=manual_rows,
        manual_category="others",
    )
    errors = _reconciliation_errors(
        code="NOTE_7_RECONCILIATION_FAILED",
        message=(
            "Note 7 other long-term liabilities must reconcile to classified "
            "other long-term liability balances."
        ),
        scheduled_total=_category_total(categories),
        classified_total=_sum_balances(rows),
    )
    errors.extend(
        _manual_detail_description_errors(
            manual_rows,
            note_number=7,
            row_label="other long-term liability",
        )
    )
    return {
        "categories": categories,
        "details": details,
        "validation_errors": errors,
    }


def _note_7_category(row: NoteScheduleInput) -> str:
    text = _classification_text(row)
    if "customer" in text or "advance" in text:
        return "advances_from_customers"
    return "others"


PROVISION_CATEGORIES = (
    "gratuity",
    "leave_encashment",
    "income_tax",
    "warranties",
    "sales_return",
    "others",
)


def _note_8_payload(manual_schedule: dict, rows: list[NoteScheduleInput]) -> dict:
    buckets = {
        "long_term": _empty_provision_categories(),
        "short_term": _empty_provision_categories(),
    }
    details: list[dict] = []
    errors: list[dict[str, str]] = []
    for row in rows:
        bucket = _provision_bucket(row)
        category = _provision_category(row)
        amount = row.closing_balance
        buckets[bucket][category] += amount
        details.append(_classified_detail(row, category=category, bucket=bucket))
    for index, manual_row in enumerate(
        _manual_rows(manual_schedule.get("provisions", [])),
        start=1,
    ):
        raw_bucket = str(manual_row.get("bucket", "")).strip()
        bucket = raw_bucket or "short_term"
        if bucket not in buckets:
            errors.append(
                {
                    "code": "NOTE_8_PROVISION_BUCKET_REQUIRED",
                    "message": (
                        f"Note 8 provision row {index} must specify long_term or short_term."
                    ),
                }
            )
            bucket = "short_term"
        elif not raw_bucket:
            errors.append(
                {
                    "code": "NOTE_8_PROVISION_BUCKET_REQUIRED",
                    "message": (
                        f"Note 8 provision row {index} must specify long_term or short_term."
                    ),
                }
            )
        category = str(manual_row.get("category", "others"))
        if category not in PROVISION_CATEGORIES:
            category = "others"
        amount = _decimal(manual_row.get("amount_cy"))
        buckets[bucket][category] += amount
        details.append(_manual_detail(manual_row, category=category, bucket=bucket))
    payload_buckets = {
        bucket: {category: float(amount) for category, amount in categories.items()}
        for bucket, categories in buckets.items()
    }
    scheduled_total = sum(
        (
            _decimal(amount)
            for categories in payload_buckets.values()
            for amount in categories.values()
        ),
        Decimal("0.00"),
    )
    errors.extend(
        _reconciliation_errors(
            code="NOTE_8_PROVISIONS_RECONCILIATION_FAILED",
            message="Note 8 provisions must reconcile to classified provision balances.",
            scheduled_total=scheduled_total,
            classified_total=_sum_balances(rows),
        )
    )
    return {
        "buckets": payload_buckets,
        "details": details,
        "validation_errors": errors,
    }


def _empty_provision_categories() -> dict[str, Decimal]:
    return {category: Decimal("0.00") for category in PROVISION_CATEGORIES}


def _provision_bucket(row: NoteScheduleInput) -> str:
    text = _classification_text(row)
    if "long" in text or "non-current" in text:
        return "long_term"
    return "short_term"


def _provision_category(row: NoteScheduleInput) -> str:
    text = _classification_text(row)
    if "gratuity" in text:
        return "gratuity"
    if "leave" in text:
        return "leave_encashment"
    if "income tax" in text or "tax provision" in text:
        return "income_tax"
    if "warrant" in text:
        return "warranties"
    if "sales return" in text:
        return "sales_return"
    return "others"


MSMED_AMOUNT_FIELDS = (
    "principal_outstanding",
    "interest_outstanding",
    "interest_paid",
    "payments_beyond_appointed_day",
    "interest_accrued_unpaid",
    "further_interest_due",
)


def _note_9_payload(
    manual_schedule: dict,
    rows: list[NoteScheduleInput],
    payable_bills: list[PayableBillInput],
) -> dict:
    msmed_details = _msmed_details_payload(manual_schedule.get("msmed_details", {}))
    trade_payables = _trade_payables_payload(manual_schedule, payable_bills)
    scheduled_total = _decimal(trade_payables["total_trade_payables_cy"])
    classified_total = abs(_sum_balances(rows))
    errors: list[dict[str, str]] = []
    has_manual_payable_detail = isinstance(manual_schedule.get("trade_payables"), dict) or (
        isinstance(manual_schedule.get("payable_workings"), list)
        and bool(manual_schedule.get("payable_workings"))
    )
    if (
        rows
        and (payable_bills or has_manual_payable_detail)
        and not _is_decimal_close(scheduled_total, classified_total)
    ):
        errors.append(
            {
                "code": "NOTE_9_TRADE_PAYABLES_RECONCILIATION_FAILED",
                "message": (
                    "Note 9 trade payable workings must reconcile to classified trade "
                    "payable balances."
                ),
            }
        )
    if isinstance(manual_schedule.get("trade_payables"), dict) or isinstance(
        manual_schedule.get("payable_workings"), list
    ):
        errors.extend(_manual_trade_payables_source_errors(trade_payables, payable_bills))
    for index, row in enumerate(trade_payables["payable_workings"], start=1):
        if _decimal(row["outstanding_amount"]) and not row["party_name"]:
            errors.append(
                {
                    "code": "NOTE_9_PAYABLE_PARTY_REQUIRED",
                    "message": f"Trade-payable working row {index} requires a supplier name.",
                }
            )
        if _decimal(row["outstanding_amount"]) and not row["working_reference"]:
            errors.append(
                {
                    "code": "NOTE_9_PAYABLE_WORKING_REFERENCE_REQUIRED",
                    "message": (
                        f"Trade-payable working row {index} requires a bill or "
                        "reconciliation reference."
                    ),
                }
            )
    missing_fields: list[str] = []
    if rows:
        if not isinstance(manual_schedule.get("msmed_details"), dict):
            missing_fields.append("msmed_details")
        elif not msmed_details["no_amounts_due"]:
            missing_fields.extend(
                field
                for field in MSMED_AMOUNT_FIELDS
                if field not in manual_schedule["msmed_details"]
                or manual_schedule["msmed_details"].get(field) in {None, ""}
            )
    return {
        "trade_payables": trade_payables,
        "payable_workings": trade_payables["payable_workings"],
        "msmed_details": msmed_details,
        "missing_manual_fields": missing_fields,
        "validation_errors": errors,
    }


def _trade_payables_payload(
    manual_schedule: dict,
    payable_bills: list[PayableBillInput],
) -> dict:
    raw_breakup = manual_schedule.get("trade_payables")
    imported_rows = [
        {
            "party_name": bill.party_name,
            "bill_number": bill.bill_number or "",
            "bill_date": bill.bill_date,
            "due_date": bill.due_date,
            "ageing_bucket": bill.ageing_bucket,
            "is_msme": bill.is_msme,
            "outstanding_amount": float(_decimal(bill.outstanding_amount)),
            "working_reference": "Imported bill-wise payable evidence",
        }
        for bill in payable_bills
    ]
    manual_rows = [
        _payable_working_row(row)
        for row in manual_schedule.get("payable_workings", [])
        if isinstance(row, dict)
    ]
    working_rows = manual_rows or imported_rows
    if manual_rows:
        msme_total = sum(
            (_decimal(row["outstanding_amount"]) for row in manual_rows if row["is_msme"]),
            Decimal("0.00"),
        )
        other_total = sum(
            (_decimal(row["outstanding_amount"]) for row in manual_rows if not row["is_msme"]),
            Decimal("0.00"),
        )
    elif isinstance(raw_breakup, dict):
        msme_total = _decimal(
            raw_breakup.get("msme_total_cy")
            or raw_breakup.get("msme")
            or raw_breakup.get("micro_small_medium_enterprises")
        )
        other_total = _decimal(
            raw_breakup.get("other_creditors_total_cy")
            or raw_breakup.get("other_creditors")
            or raw_breakup.get("creditors_other_than_msme")
        )
    else:
        msme_total = sum(
            (_decimal(bill.outstanding_amount) for bill in payable_bills if bill.is_msme),
            Decimal("0.00"),
        )
        other_total = sum(
            (_decimal(bill.outstanding_amount) for bill in payable_bills if not bill.is_msme),
            Decimal("0.00"),
        )
    return {
        "msme_total_cy": float(msme_total),
        "other_creditors_total_cy": float(other_total),
        "total_trade_payables_cy": float(msme_total + other_total),
        "source_bill_count": len(payable_bills),
        "source_bills": imported_rows,
        "payable_workings": working_rows,
    }


def _payable_working_row(row: dict) -> dict:
    return {
        "party_name": str(row.get("party_name", "")).strip(),
        "bill_number": str(row.get("bill_number", "")).strip(),
        "bill_date": str(row.get("bill_date") or "").strip() or None,
        "due_date": str(row.get("due_date") or "").strip() or None,
        "ageing_bucket": str(row.get("ageing_bucket", "")).strip(),
        "is_msme": _bool(row.get("is_msme", False)),
        "outstanding_amount": float(_decimal(row.get("outstanding_amount"))),
        "working_reference": str(row.get("working_reference", "")).strip(),
    }


def _manual_trade_payables_source_errors(
    trade_payables: dict,
    payable_bills: list[PayableBillInput],
) -> list[dict[str, str]]:
    if not payable_bills:
        return []
    # Parsed MSME flags are only a suggestion: the user confirms the MSME/other
    # split manually, so the split itself is never a conflict. The combined
    # total must still agree with the imported bill-wise payable evidence.
    source_total = sum(
        (_decimal(bill.outstanding_amount) for bill in payable_bills),
        Decimal("0.00"),
    )
    manual_total = _decimal(trade_payables.get("msme_total_cy")) + _decimal(
        trade_payables.get("other_creditors_total_cy")
    )
    if _is_decimal_close(manual_total, source_total):
        return []
    return [
        {
            "code": "NOTE_9_SOURCE_PAYABLES_CONFLICT",
            "message": (
                "Manual Note 9 MSME and other creditor totals must add up to the imported "
                "bill-wise payable evidence."
            ),
        }
    ]


def _msmed_details_payload(raw_details: Any) -> dict:
    if not isinstance(raw_details, dict):
        raw_details = {}
    return {
        "no_amounts_due": _bool(raw_details.get("no_amounts_due", False)),
        **{field: float(_decimal(raw_details.get(field))) for field in MSMED_AMOUNT_FIELDS},
    }


NOTE_10_CATEGORIES = (
    "current_maturities_of_long_term_debt",
    "interest_accrued_but_not_due",
    "interest_accrued_and_due",
    "income_received_in_advance",
    "unearned_revenue",
    "gst_payable",
    "tds_payable",
    "other_payables",
)


def _note_10_payload(
    manual_schedule: dict,
    rows: list[NoteScheduleInput],
    note_5_schedule: dict | None = None,
) -> dict:
    manual_rows = manual_schedule.get("other_payables", [])
    categories, other_rows = _ledger_category_payload(
        rows,
        categories=NOTE_10_CATEGORIES,
        classifier=_note_10_category,
        manual_rows=manual_rows,
        manual_category="other_payables",
    )

    if note_5_schedule and note_5_schedule.get("current_maturity_total_cy"):
        categories["current_maturities_of_long_term_debt"] = (
            categories.get(
                "current_maturities_of_long_term_debt",
                0.0,
            )
            + note_5_schedule["current_maturity_total_cy"]
        )

    scheduled_total = _category_total(categories)

    # We must add current maturity to classified total to avoid reconciliation errors
    # because it comes from Note 5 borrowings, not Note 10 ledgers.
    classified_total = _sum_balances(rows)
    if note_5_schedule and note_5_schedule.get("current_maturity_total_cy"):
        classified_total += Decimal(str(note_5_schedule["current_maturity_total_cy"]))

    errors = _reconciliation_errors(
        code="NOTE_10_RECONCILIATION_FAILED",
        message=(
            "Note 10 other current liabilities must reconcile to classified "
            "other current liability balances (plus current maturity of long-term debt)."
        ),
        scheduled_total=scheduled_total,
        classified_total=classified_total,
    )
    errors.extend(
        _manual_detail_description_errors(
            manual_rows,
            note_number=10,
            row_label="other payable",
        )
    )
    return {
        "categories": categories,
        "other_payables": other_rows,
        "validation_errors": errors,
    }


def _note_10_category(row: NoteScheduleInput) -> str:
    text = _classification_text(row)
    if "current maturit" in text or "maturity" in text:
        return "current_maturities_of_long_term_debt"
    if "accrued but not due" in text:
        return "interest_accrued_but_not_due"
    if "accrued and due" in text:
        return "interest_accrued_and_due"
    if "income received in advance" in text or "advance income" in text:
        return "income_received_in_advance"
    if "unearned" in text:
        return "unearned_revenue"
    if "gst" in text or "goods and service" in text:
        return "gst_payable"
    if "tds" in text or "tax deducted" in text:
        return "tds_payable"
    return "other_payables"


LOAN_ADVANCE_CATEGORIES = (
    "capital_advances",
    "partners_or_relatives",
    "prepaid_expenses",
    "advance_tax_tds",
    "gst_input_credit",
    "security_deposits",
    "government_balances",
    "others",
)


def _note_13_payload(manual_schedule: dict, rows: list[NoteScheduleInput]) -> dict:
    buckets = {
        "long_term_secured": _empty_loan_advance_categories(),
        "long_term_unsecured": _empty_loan_advance_categories(),
        "short_term_secured": _empty_loan_advance_categories(),
        "short_term_unsecured": _empty_loan_advance_categories(),
    }
    details: list[dict] = []
    errors: list[dict[str, str]] = []
    for row in rows:
        bucket = _loan_advance_bucket(row)
        category = _loan_advance_category(row)
        amount = row.closing_balance * Decimal("-1.00")
        buckets[bucket][category] += amount
        details.append(
            _classified_detail(
                row,
                category=category,
                bucket=bucket,
                multiplier=Decimal("-1.00"),
            )
        )
    for index, manual_row in enumerate(
        _manual_rows(manual_schedule.get("loans_and_advances", [])),
        start=1,
    ):
        raw_bucket = str(manual_row.get("bucket", "")).strip()
        bucket = raw_bucket or "short_term_unsecured"
        category = str(manual_row.get("category", "others"))
        if bucket not in buckets:
            errors.append(
                {
                    "code": "NOTE_13_LOAN_ADVANCE_BUCKET_REQUIRED",
                    "message": (
                        "Note 13 loan/advance row "
                        f"{index} must specify a valid current/non-current bucket."
                    ),
                }
            )
            bucket = "short_term_unsecured"
        elif not raw_bucket:
            errors.append(
                {
                    "code": "NOTE_13_LOAN_ADVANCE_BUCKET_REQUIRED",
                    "message": (
                        "Note 13 loan/advance row "
                        f"{index} must specify a valid current/non-current bucket."
                    ),
                }
            )
        if category not in LOAN_ADVANCE_CATEGORIES:
            category = "others"
        amount = _decimal(manual_row.get("amount_cy"))
        if amount and not str(manual_row.get("description", "")).strip():
            errors.append(
                {
                    "code": "NOTE_13_LOAN_ADVANCE_DESCRIPTION_REQUIRED",
                    "message": (f"Note 13 loan/advance row {index} requires description."),
                }
            )
        buckets[bucket][category] += amount
        details.append(_manual_detail(manual_row, category=category, bucket=bucket))
    payload_buckets = {
        bucket: {category: float(amount) for category, amount in categories.items()}
        for bucket, categories in buckets.items()
    }
    scheduled_total = sum(
        (
            _decimal(amount)
            for categories in payload_buckets.values()
            for amount in categories.values()
        ),
        Decimal("0.00"),
    )
    errors.extend(
        _reconciliation_errors(
            code="NOTE_13_RECONCILIATION_FAILED",
            message=(
                "Note 13 loans and advances must reconcile to classified loan and advance balances."
            ),
            scheduled_total=scheduled_total,
            classified_total=_sum_balances(rows) * Decimal("-1.00"),
        )
    )
    return {
        "buckets": payload_buckets,
        "details": details,
        "validation_errors": errors,
    }


def _empty_loan_advance_categories() -> dict[str, Decimal]:
    return {category: Decimal("0.00") for category in LOAN_ADVANCE_CATEGORIES}


def _loan_advance_bucket(row: NoteScheduleInput) -> str:
    text = _classification_text(row)
    term = "long_term" if "long" in text or "non-current" in text else "short_term"
    security = "secured" if "secured" in text else "unsecured"
    return f"{term}_{security}"


def _loan_advance_category(row: NoteScheduleInput) -> str:
    text = _classification_text(row)
    if "capital advance" in text:
        return "capital_advances"
    if "partner" in text or "relative" in text:
        return "partners_or_relatives"
    if "prepaid" in text:
        return "prepaid_expenses"
    if "advance tax" in text or "tds" in text:
        return "advance_tax_tds"
    if "gst" in text or "input credit" in text:
        return "gst_input_credit"
    if "deposit" in text:
        return "security_deposits"
    if "government" in text or "authority" in text:
        return "government_balances"
    return "others"


def _note_14_payload(manual_schedule: dict, rows: list[NoteScheduleInput]) -> dict:
    manual_rows = manual_schedule.get("other_non_current_assets", [])
    categories, details = _ledger_category_payload(
        rows,
        categories=("security_deposits", "prepaid_expenses", "others"),
        classifier=_note_14_category,
        manual_rows=manual_rows,
        manual_category="others",
        multiplier=Decimal("-1.00"),
    )
    errors = _reconciliation_errors(
        code="NOTE_14_RECONCILIATION_FAILED",
        message=(
            "Note 14 other non-current assets must reconcile to classified "
            "other non-current asset balances."
        ),
        scheduled_total=_category_total(categories),
        classified_total=abs(_sum_balances(rows)),
    )
    errors.extend(
        _manual_detail_description_errors(
            manual_rows,
            note_number=14,
            row_label="other non-current asset",
        )
    )
    return {
        "categories": categories,
        "details": details,
        "validation_errors": errors,
    }


def _note_14_category(row: NoteScheduleInput) -> str:
    text = _classification_text(row)
    if "deposit" in text:
        return "security_deposits"
    if "prepaid" in text:
        return "prepaid_expenses"
    return "others"


ASSET_CLASS_FIELDS = (
    "freehold_land",
    "buildings",
    "plant_and_equipment",
    "office_equipment",
    "furniture_and_fixtures",
    "vehicles",
)

INTANGIBLE_ASSET_CLASS_FIELDS = (
    "goodwill",
    "brands_trademarks",
    "computer_software",
    "mining_rights",
    "masthead_publishing_title",
    "copyrights_patents",
    "recipes_formulae",
    "licenses_franchise",
)


def _note_11_payload(
    manual_schedule: dict,
    rows: list[NoteScheduleInput],
    asset_sources: list[AssetSourceInput],
    *,
    period_start: date | None,
    period_end: date | None,
) -> dict:
    manual_workings = manual_schedule.get("asset_workings")
    if isinstance(manual_workings, list):
        asset_workings = [
            _asset_working_row(
                row,
                period_start=period_start,
                period_end=period_end,
            )
            for row in manual_workings
            if isinstance(row, dict)
        ]
        tangible_assets, intangible_assets = _asset_schedules_from_workings(asset_workings)
    else:
        asset_workings = (
            _asset_workings_from_sources(
                asset_sources,
                period_start=period_start,
                period_end=period_end,
            )
            if asset_sources
            else _asset_workings_from_classifications(
                rows,
                period_start=period_start,
                period_end=period_end,
            )
        )
        tangible_assets = _asset_schedule_payload(
            manual_schedule.get("tangible_assets", {}),
            asset_classes=ASSET_CLASS_FIELDS,
        )
        intangible_assets = _asset_schedule_payload(
            manual_schedule.get("intangible_assets", {}),
            asset_classes=INTANGIBLE_ASSET_CLASS_FIELDS,
        )
    cwip = _capital_work_in_progress_payload(manual_schedule.get("cwip", {}))
    intangible_under_development = _capital_work_in_progress_payload(
        manual_schedule.get("intangible_assets_under_development", {}),
    )
    expected_net_block = abs(_sum_balances(rows))
    scheduled_net_block = (
        _decimal(tangible_assets["total"]["net_block_cy"])
        + _decimal(intangible_assets["total"]["net_block_cy"])
        + _decimal(cwip["closing_cy"])
        + _decimal(intangible_under_development["closing_cy"])
    )
    missing_fields: list[str] = []
    errors: list[dict[str, str]] = []
    has_manual_schedule = isinstance(manual_schedule.get("tangible_assets"), dict) or isinstance(
        manual_workings,
        list,
    )
    if rows and not has_manual_schedule:
        missing_fields.append("ppe_schedule")
    elif rows and not _is_decimal_close(scheduled_net_block, expected_net_block):
        errors.append(
            {
                "code": "NOTE_11_PPE_RECONCILIATION_FAILED",
                "message": (
                    "Note 11 PPE net block must reconcile to classified fixed asset balances."
                ),
            }
        )
    if asset_sources and (
        isinstance(manual_schedule.get("tangible_assets"), dict)
        or isinstance(manual_workings, list)
    ):
        errors.extend(_manual_ppe_source_errors(scheduled_net_block, asset_sources))
    errors.extend(_asset_working_errors(asset_workings))
    return {
        "tangible_assets": tangible_assets,
        "intangible_assets": intangible_assets,
        "asset_workings": asset_workings,
        "cwip": cwip,
        "intangible_assets_under_development": intangible_under_development,
        "source_asset_count": len(asset_sources),
        "source_ledger_count": len(rows) if not asset_sources else 0,
        "source_assets": _asset_source_payload(asset_sources),
        "missing_manual_fields": missing_fields,
        "validation_errors": errors,
    }


def _asset_workings_from_sources(
    assets: list[AssetSourceInput],
    *,
    period_start: date | None,
    period_end: date | None,
) -> list[dict]:
    return [
        _asset_working_row(
            {
                "asset_name": asset.asset_name,
                "asset_number": asset.asset_number,
                "purchase_price": asset.purchase_price,
                "current_value_reference": asset.current_value,
                "purchase_date": asset.purchase_date,
                "depreciation_method": asset.depreciation_type,
                "asset_account_id": asset.asset_account_id,
                "asset_class": _asset_class_from_text(
                    f"{asset.asset_name} {asset.depreciation_type or ''}"
                ),
                "source": "IMPORTED_ASSET_REGISTER",
                "working_reference": "Imported fixed-asset register",
            },
            period_start=period_start,
            period_end=period_end,
        )
        for asset in assets
    ]


def _asset_workings_from_classifications(
    rows: list[NoteScheduleInput],
    *,
    period_start: date | None,
    period_end: date | None,
) -> list[dict]:
    workings = [
        _asset_working_row(
            {
                "asset_name": row.ledger_name,
                "asset_class": _asset_class_from_text(
                    f"{row.ledger_name} {row.icai_subclassification or ''}"
                ),
                "depreciation_rate_percent": _depreciation_rate_from_text(row.ledger_name),
                "current_value_reference": abs(row.closing_balance),
                "source": "CLASSIFIED_TRIAL_BALANCE",
                "working_reference": f"Trial balance ledger: {row.ledger_name}",
            },
            period_start=period_start,
            period_end=period_end,
        )
        for row in rows
    ]
    return sorted(
        workings,
        key=lambda item: (
            item["asset_kind"],
            item["asset_class"],
            item["asset_name"].casefold(),
        ),
    )


def _depreciation_rate_from_text(value: str) -> Decimal:
    match = re.search(r"(?<!\d)(\d+(?:\.\d+)?)\s*%", value)
    return _decimal(match.group(1)) if match else Decimal("0.00")


def _asset_working_row(
    row: dict,
    *,
    period_start: date | None,
    period_end: date | None,
) -> dict:
    purchase_date = _date_value(row.get("purchase_date"))
    purchase_price = _decimal(row.get("purchase_price"))
    opening_input = row.get("gross_block_opening_cy")
    additions_input = row.get("gross_block_additions_cy")
    opening = (
        _decimal(opening_input)
        if opening_input not in {None, ""}
        else purchase_price
        if purchase_date and period_start and purchase_date < period_start
        else Decimal("0.00")
    )
    additions = (
        _decimal(additions_input)
        if additions_input not in {None, ""}
        else purchase_price
        if purchase_date
        and period_start
        and period_end
        and period_start <= purchase_date <= period_end
        else Decimal("0.00")
    )
    deductions = _decimal(row.get("gross_block_deductions_cy"))
    depn_opening = _decimal(row.get("depn_opening_cy"))
    depn_deductions = _decimal(row.get("depn_deductions_cy"))
    rate = _decimal(row.get("depreciation_rate_percent"))
    method = str(row.get("depreciation_method") or "SLM").strip().upper()
    if method not in {"SLM", "WDV"}:
        method = "SLM"
    calculated_charge = _calculated_depreciation_charge(
        method=method,
        rate=rate,
        residual_value=_decimal(row.get("residual_value")),
        opening=opening,
        additions=additions,
        deductions=deductions,
        depn_opening=depn_opening,
        addition_date=_date_value(row.get("addition_date") or row.get("purchase_date")),
        disposal_date=_date_value(row.get("disposal_date")),
        period_start=period_start,
        period_end=period_end,
    )
    override = row.get("depn_charge_override_cy")
    charge = _decimal(override) if override not in {None, ""} else calculated_charge
    gross_closing = opening + additions - deductions
    depn_closing = depn_opening + charge - depn_deductions
    asset_class = str(row.get("asset_class") or "others").strip().lower()
    known_classes = set(ASSET_CLASS_FIELDS) | set(INTANGIBLE_ASSET_CLASS_FIELDS) | {"others"}
    if asset_class not in known_classes:
        asset_class = "others"
    asset_kind = str(row.get("asset_kind") or "").strip().lower()
    if asset_kind not in {"tangible", "intangible"}:
        asset_kind = "intangible" if asset_class in INTANGIBLE_ASSET_CLASS_FIELDS else "tangible"
    return {
        "asset_name": str(row.get("asset_name", "")).strip(),
        "asset_number": str(row.get("asset_number") or "").strip() or None,
        "asset_account_id": str(row.get("asset_account_id") or "").strip() or None,
        "asset_kind": asset_kind,
        "asset_class": asset_class,
        "other_class_name": str(row.get("other_class_name", "")).strip(),
        "purchase_date": purchase_date.isoformat() if purchase_date else None,
        "addition_date": (
            _date_value(row.get("addition_date") or row.get("purchase_date")).isoformat()
            if _date_value(row.get("addition_date") or row.get("purchase_date"))
            else None
        ),
        "disposal_date": (
            _date_value(row.get("disposal_date")).isoformat()
            if _date_value(row.get("disposal_date"))
            else None
        ),
        "depreciation_method": method,
        "depreciation_rate_percent": float(rate),
        "residual_value": float(_decimal(row.get("residual_value"))),
        "gross_block_opening_cy": float(opening),
        "gross_block_additions_cy": float(additions),
        "gross_block_deductions_cy": float(deductions),
        "gross_block_closing_cy": float(gross_closing),
        "depn_opening_cy": float(depn_opening),
        "calculated_depn_charge_cy": float(calculated_charge),
        "depn_charge_override_cy": (
            float(_decimal(override)) if override not in {None, ""} else None
        ),
        "depn_charge_cy": float(charge),
        "depn_deductions_cy": float(depn_deductions),
        "depn_closing_cy": float(depn_closing),
        "net_block_cy": float(gross_closing - depn_closing),
        "has_leased_assets": _bool(row.get("has_leased_assets", False)),
        "override_reason": str(row.get("override_reason", "")).strip(),
        "working_reference": str(row.get("working_reference", "")).strip(),
        "current_value_reference": _optional_float(row.get("current_value_reference")),
        "source": str(row.get("source", "MANUAL")).strip() or "MANUAL",
    }


def _calculated_depreciation_charge(
    *,
    method: str,
    rate: Decimal,
    residual_value: Decimal,
    opening: Decimal,
    additions: Decimal,
    deductions: Decimal,
    depn_opening: Decimal,
    addition_date: date | None,
    disposal_date: date | None,
    period_start: date | None,
    period_end: date | None,
) -> Decimal:
    if rate <= 0:
        return Decimal("0.00")
    addition_fraction = _period_fraction(addition_date, period_end, period_start, period_end)
    disposal_fraction = _period_fraction(period_start, disposal_date, period_start, period_end)
    disposed_cost = min(max(deductions, Decimal("0.00")), max(opening, Decimal("0.00")))
    if method == "WDV":
        opening_net = max(opening - depn_opening, Decimal("0.00"))
        disposed_ratio = disposed_cost / opening if opening > 0 else Decimal("0.00")
        disposed_base = opening_net * disposed_ratio
        retained_base = max(opening_net - disposed_base - residual_value, Decimal("0.00"))
    else:
        disposed_base = disposed_cost
        retained_base = max(opening - disposed_cost - residual_value, Decimal("0.00"))
    addition_base = max(additions, Decimal("0.00"))
    weighted_base = (
        retained_base + disposed_base * disposal_fraction + addition_base * addition_fraction
    )
    return (weighted_base * rate / Decimal("100.00")).quantize(Decimal("0.01"))


def _period_fraction(
    start: date | None,
    end: date | None,
    period_start: date | None,
    period_end: date | None,
) -> Decimal:
    if period_start is None or period_end is None:
        return Decimal("1.00")
    effective_start = max(start or period_start, period_start)
    effective_end = min(end or period_end, period_end)
    if effective_end < effective_start:
        return Decimal("0.00")
    period_days = Decimal((period_end - period_start).days + 1)
    return Decimal((effective_end - effective_start).days + 1) / period_days


def _date_value(value: Any) -> date | None:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)) if value else None
    except ValueError:
        return None


def _asset_class_from_text(value: str) -> str:
    text = value.casefold()
    rules = (
        ("goodwill", ("goodwill",)),
        ("brands_trademarks", ("brand", "trademark")),
        ("computer_software", ("software",)),
        ("mining_rights", ("mining",)),
        ("copyrights_patents", ("copyright", "patent")),
        ("licenses_franchise", ("license", "licence", "franchise")),
        ("freehold_land", ("land",)),
        ("buildings", ("building",)),
        ("plant_and_equipment", ("plant", "machinery", "machine")),
        ("office_equipment", ("office", "computer", "laptop", "printer")),
        ("furniture_and_fixtures", ("furniture", "fixture")),
        ("vehicles", ("vehicle", "car", "truck")),
    )
    for asset_class, terms in rules:
        if any(term in text for term in terms):
            return asset_class
    return "others"


def _asset_schedules_from_workings(rows: list[dict]) -> tuple[dict, dict]:
    tangible_raw: dict[str, Any] = {}
    intangible_raw: dict[str, Any] = {}
    for kind, target, classes in (
        ("tangible", tangible_raw, ASSET_CLASS_FIELDS),
        ("intangible", intangible_raw, INTANGIBLE_ASSET_CLASS_FIELDS),
    ):
        grouped = defaultdict(_empty_asset_block)
        other_names: dict[str, dict] = {}
        for row in rows:
            if row["asset_kind"] != kind:
                continue
            block = _asset_block_payload(row)
            if row["asset_class"] in classes:
                grouped[row["asset_class"]] = _add_asset_blocks(grouped[row["asset_class"]], block)
            else:
                name = row["other_class_name"] or row["asset_name"] or "Other assets"
                other_names[name] = _add_asset_blocks(
                    other_names.get(name, _empty_asset_block()), block
                )
        target.update(grouped)
        target["others"] = [{"name": name, "block": block} for name, block in other_names.items()]
    return (
        _asset_schedule_payload(tangible_raw, asset_classes=ASSET_CLASS_FIELDS),
        _asset_schedule_payload(intangible_raw, asset_classes=INTANGIBLE_ASSET_CLASS_FIELDS),
    )


def _asset_working_errors(rows: list[dict]) -> list[dict[str, str]]:
    errors: list[dict[str, str]] = []
    for index, row in enumerate(rows, start=1):
        if not row["asset_name"]:
            errors.append(
                {
                    "code": "NOTE_11_ASSET_NAME_REQUIRED",
                    "message": f"Asset working row {index} requires an asset description.",
                }
            )
        if not 0 <= _decimal(row["depreciation_rate_percent"]) <= 100:
            errors.append(
                {
                    "code": "NOTE_11_DEPRECIATION_RATE_INVALID",
                    "message": f"Asset working row {index} depreciation rate must be 0% to 100%.",
                }
            )
        if _decimal(row["gross_block_closing_cy"]) < 0:
            errors.append(
                {
                    "code": "NOTE_11_NEGATIVE_GROSS_BLOCK",
                    "message": (
                        f"Asset working row {index} deductions exceed available gross block."
                    ),
                }
            )
        if (
            _decimal(row["gross_block_opening_cy"]) or _decimal(row["gross_block_additions_cy"])
        ) and not row["working_reference"]:
            errors.append(
                {
                    "code": "NOTE_11_ASSET_WORKING_REFERENCE_REQUIRED",
                    "message": (
                        f"Asset working row {index} requires a fixed-asset register or "
                        "calculation reference."
                    ),
                }
            )
        if row["depn_charge_override_cy"] is not None and not row["override_reason"]:
            errors.append(
                {
                    "code": "NOTE_11_DEPRECIATION_OVERRIDE_REASON_REQUIRED",
                    "message": (
                        f"Asset working row {index} requires a reason for overriding "
                        "calculated depreciation."
                    ),
                }
            )
    return errors


def _asset_source_payload(asset_sources: list[AssetSourceInput]) -> list[dict]:
    return [
        {
            "asset_name": asset.asset_name,
            "asset_number": asset.asset_number,
            "purchase_price": _optional_float(asset.purchase_price),
            "current_value": _optional_float(asset.current_value),
            "purchase_date": asset.purchase_date,
            "depreciation_type": asset.depreciation_type,
            "asset_account_id": asset.asset_account_id,
        }
        for asset in asset_sources
    ]


def _manual_ppe_source_errors(
    scheduled_net_block: Decimal,
    asset_sources: list[AssetSourceInput],
) -> list[dict[str, str]]:
    source_current_total = sum(
        (
            _decimal(asset.current_value)
            for asset in asset_sources
            if asset.current_value is not None
        ),
        Decimal("0.00"),
    )
    if _is_decimal_close(scheduled_net_block, source_current_total):
        return []
    return [
        {
            "code": "NOTE_11_SOURCE_ASSET_REGISTER_CONFLICT",
            "message": (
                "Manual Note 11 net block must agree with imported fixed-asset "
                "register current values."
            ),
        }
    ]


INVESTMENT_SECTIONS = ("non_current", "current")
INVESTMENT_QUOTATION_TYPES = ("quoted", "unquoted")
INVESTMENT_CATEGORIES = (
    "other_entities",
    "partnership_firms",
    "preference_shares",
    "equity_instruments",
    "government_trust_securities",
    "debentures_bonds",
    "mutual_funds",
    "investment_property",
    "others",
)


def _note_12_payload(manual_schedule: dict, rows: list[NoteScheduleInput]) -> dict:
    manual_investment_rows = _manual_rows(manual_schedule.get("investments", []))
    errors: list[dict[str, str]] = []
    investments = []
    for index, row in enumerate(manual_investment_rows, start=1):
        raw_section = str(row.get("section", "")).strip().lower()
        if (
            _decimal(row.get("book_value_cy")) or _decimal(row.get("provision_for_diminution_cy"))
        ) and not str(row.get("description", "")).strip():
            errors.append(
                {
                    "code": "NOTE_12_INVESTMENT_DESCRIPTION_REQUIRED",
                    "message": f"Note 12 investment row {index} requires description.",
                }
            )
        if raw_section not in INVESTMENT_SECTIONS:
            errors.append(
                {
                    "code": "NOTE_12_INVESTMENT_SECTION_REQUIRED",
                    "message": (
                        f"Note 12 investment row {index} must specify current or non_current."
                    ),
                }
            )
        investments.append(_investment_row(row))
    if rows and not investments:
        investments = [_investment_row_from_classification(row) for row in rows]
    section_totals = _investment_section_totals(investments)
    aggregate_disclosures = _investment_aggregate_disclosures(
        manual_schedule,
        investments,
    )
    scheduled_total = sum(
        (
            _decimal(row["book_value_cy"]) - _decimal(row["provision_for_diminution_cy"])
            for row in investments
        ),
        Decimal("0.00"),
    )
    errors.extend(
        _reconciliation_errors(
            code="NOTE_12_INVESTMENT_RECONCILIATION_FAILED",
            message=("Note 12 investments must reconcile to classified investment balances."),
            scheduled_total=scheduled_total,
            classified_total=abs(_sum_balances(rows)),
        )
    )
    missing_fields: list[str] = []
    if rows and not investments:
        missing_fields.append("investments")
    return {
        "investments": investments,
        "section_totals": section_totals,
        "aggregate_disclosures": aggregate_disclosures,
        "missing_manual_fields": missing_fields,
        "validation_errors": errors,
    }


def _investment_row(row: dict) -> dict:
    section = str(row.get("section", "non_current")).strip().lower()
    if section not in INVESTMENT_SECTIONS:
        section = "non_current"
    quotation = str(row.get("quotation", "unquoted")).strip().lower()
    if quotation not in INVESTMENT_QUOTATION_TYPES:
        quotation = "unquoted"
    category = str(row.get("category", "others")).strip().lower()
    if category not in INVESTMENT_CATEGORIES:
        category = "others"
    return {
        "description": str(row.get("description", "")).strip(),
        "section": section,
        "quotation": quotation,
        "category": category,
        "face_value": _optional_float(row.get("face_value")),
        "units_cy": _optional_float(row.get("units_cy")),
        "units_py": _optional_float(row.get("units_py")),
        "book_value_cy": float(_decimal(row.get("book_value_cy"))),
        "book_value_py": _optional_float(row.get("book_value_py")),
        "market_value_cy": _optional_float(row.get("market_value_cy")),
        "provision_for_diminution_cy": float(_decimal(row.get("provision_for_diminution_cy"))),
        "partnership_firm_details": row.get("partnership_firm_details") or None,
        "source": str(row.get("source", "manual")),
    }


def _investment_row_from_classification(row: NoteScheduleInput) -> dict:
    text = _classification_text(row)
    quotation = "quoted" if "quoted" in text and "unquoted" not in text else "unquoted"
    section = "current" if "current" in text and "non-current" not in text else "non_current"
    category = _investment_category(row)
    return _investment_row(
        {
            "description": row.ledger_name,
            "section": section,
            "quotation": quotation,
            "category": category,
            "book_value_cy": abs(row.closing_balance),
            "source": "classification",
        }
    )


def _investment_category(row: NoteScheduleInput) -> str:
    text = _classification_text(row)
    if "partnership" in text or "firm" in text:
        return "partnership_firms"
    if "preference" in text:
        return "preference_shares"
    if "equity" in text or "share" in text:
        return "equity_instruments"
    if "government" in text or "trust" in text or "security" in text:
        return "government_trust_securities"
    if "debenture" in text or "bond" in text:
        return "debentures_bonds"
    if "mutual fund" in text or "mf" in text:
        return "mutual_funds"
    if "property" in text:
        return "investment_property"
    if "entity" in text:
        return "other_entities"
    return "others"


def _investment_section_totals(investments: list[dict]) -> dict:
    totals: dict[str, dict[str, float]] = {}
    for section in INVESTMENT_SECTIONS:
        totals[section] = {}
        for quotation in INVESTMENT_QUOTATION_TYPES:
            section_total = sum(
                (
                    _decimal(row["book_value_cy"]) - _decimal(row["provision_for_diminution_cy"])
                    for row in investments
                    if row["section"] == section and row["quotation"] == quotation
                ),
                Decimal("0.00"),
            )
            totals[section][quotation] = float(section_total)
        totals[section]["total_cy"] = float(
            _decimal(totals[section]["quoted"]) + _decimal(totals[section]["unquoted"])
        )
    totals["total_cy"] = float(
        sum(
            (_decimal(totals[section]["total_cy"]) for section in INVESTMENT_SECTIONS),
            Decimal("0.00"),
        )
    )
    return totals


def _investment_aggregate_disclosures(
    manual_schedule: dict,
    investments: list[dict],
) -> dict:
    raw_disclosures = manual_schedule.get("aggregate_disclosures", {})
    if not isinstance(raw_disclosures, dict):
        raw_disclosures = {}
    quoted_amount = sum(
        (_decimal(row["book_value_cy"]) for row in investments if row["quotation"] == "quoted"),
        Decimal("0.00"),
    )
    quoted_market_value = sum(
        (
            _decimal(row.get("market_value_cy"))
            for row in investments
            if row["quotation"] == "quoted"
        ),
        Decimal("0.00"),
    )
    unquoted_amount = sum(
        (_decimal(row["book_value_cy"]) for row in investments if row["quotation"] == "unquoted"),
        Decimal("0.00"),
    )
    diminution = sum(
        (_decimal(row["provision_for_diminution_cy"]) for row in investments),
        Decimal("0.00"),
    )
    return {
        "quoted_amount_cy": float(_decimal(raw_disclosures.get("quoted_amount_cy", quoted_amount))),
        "quoted_market_value_cy": float(
            _decimal(raw_disclosures.get("quoted_market_value_cy", quoted_market_value))
        ),
        "unquoted_amount_cy": float(
            _decimal(raw_disclosures.get("unquoted_amount_cy", unquoted_amount))
        ),
        "provision_for_diminution_cy": float(
            _decimal(raw_disclosures.get("provision_for_diminution_cy", diminution))
        ),
    }


INVENTORY_CATEGORIES = (
    "raw_materials",
    "work_in_progress",
    "finished_goods",
    "stock_in_trade",
    "stores_and_spares",
    "loose_tools",
    "others",
)


def _note_15_payload(
    manual_schedule: dict,
    rows: list[NoteScheduleInput],
    inventory_items: list[InventorySourceInput],
) -> dict:
    inventory_breakup = _inventory_breakup_payload(manual_schedule, inventory_items)
    expected_total = abs(_sum_balances(rows))
    scheduled_total = _decimal(inventory_breakup["total_cy"])
    missing_fields: list[str] = []
    errors: list[dict[str, str]] = []
    raw_breakup = manual_schedule.get("inventory_breakup")
    has_manual_breakup = isinstance(raw_breakup, dict) and isinstance(
        raw_breakup.get("categories"), dict
    )
    if rows and not inventory_items and not has_manual_breakup:
        missing_fields.append("inventory_breakup")
    elif rows and not _is_decimal_close(scheduled_total, expected_total):
        errors.append(
            {
                "code": "NOTE_15_INVENTORY_RECONCILIATION_FAILED",
                "message": (
                    "Note 15 inventory breakup must reconcile to classified inventory balances."
                ),
            }
        )
    if inventory_items and has_manual_breakup:
        errors.extend(_manual_inventory_source_errors(inventory_breakup, inventory_items))
    if (
        _decimal(inventory_breakup["categories"]["others"]["current_year"]) != 0
        and not inventory_breakup["other_description"]
    ):
        missing_fields.append("inventory_breakup.other_description")
    return {
        "inventory_breakup": inventory_breakup,
        "source_item_count": len(inventory_items),
        "missing_manual_fields": missing_fields,
        "validation_errors": errors,
    }


def _inventory_breakup_payload(
    manual_schedule: dict,
    inventory_items: list[InventorySourceInput],
) -> dict:
    raw_breakup = manual_schedule.get("inventory_breakup")
    items = [
        {
            "item_name": item.item_name,
            "stock_group": item.stock_group,
            "category": _inventory_category(item.stock_group, item.item_name),
            "closing_value": float(_decimal(item.closing_value)),
            "opening_value": _optional_float(item.opening_value),
        }
        for item in inventory_items
    ]
    raw_categories = raw_breakup.get("categories") if isinstance(raw_breakup, dict) else None
    if isinstance(raw_categories, dict):
        categories = {
            category: {
                "current_year": float(
                    _decimal(
                        raw_categories.get(category, {}).get("current_year")
                        if isinstance(raw_categories.get(category), dict)
                        else None
                    )
                ),
                "previous_year": _optional_float(
                    raw_categories.get(category, {}).get("previous_year")
                    if isinstance(raw_categories.get(category), dict)
                    else None
                ),
            }
            for category in INVENTORY_CATEGORIES
        }
    else:
        totals = {category: Decimal("0.00") for category in INVENTORY_CATEGORIES}
        for item in items:
            totals[item["category"]] += _decimal(item["closing_value"])
        categories = {
            category: {"current_year": float(amount), "previous_year": None}
            for category, amount in totals.items()
        }
    total_cy = sum(
        (_decimal(row["current_year"]) for row in categories.values()),
        Decimal("0.00"),
    )
    previous_values = [
        _decimal(row["previous_year"])
        for row in categories.values()
        if row["previous_year"] is not None
    ]
    return {
        "categories": categories,
        "items": items,
        "other_description": (
            str(raw_breakup.get("other_description") or "").strip()
            if isinstance(raw_breakup, dict)
            else ""
        ),
        "total_cy": float(total_cy),
        "total_py": float(sum(previous_values, Decimal("0.00"))) if previous_values else None,
    }


def _manual_inventory_source_errors(
    manual_inventory: dict,
    inventory_items: list[InventorySourceInput],
) -> list[dict[str, str]]:
    source_inventory = _inventory_breakup_payload({}, inventory_items)
    mismatches = [
        category
        for category, source_amounts in source_inventory["categories"].items()
        if not _is_decimal_close(
            _decimal(manual_inventory.get("categories", {}).get(category, {}).get("current_year")),
            _decimal(source_amounts.get("current_year")),
        )
    ]
    if not mismatches:
        return []
    return [
        {
            "code": "NOTE_15_SOURCE_INVENTORY_CONFLICT",
            "message": (
                "Manual Note 15 inventory breakup must agree with imported stock "
                f"summary evidence for: {', '.join(mismatches)}."
            ),
        }
    ]


def _inventory_category(stock_group: str | None, item_name: str) -> str:
    text = f"{stock_group or ''} {item_name}".lower()
    if "trading" in text or "stock-in-trade" in text or "stock in trade" in text:
        return "stock_in_trade"
    if "raw" in text:
        return "raw_materials"
    if "work in progress" in text or "wip" in text:
        return "work_in_progress"
    if "finished" in text:
        return "finished_goods"
    if "store" in text or "spare" in text:
        return "stores_and_spares"
    if "loose tool" in text:
        return "loose_tools"
    return "others"


RECEIVABLE_BUCKETS = {
    "LESS_THAN_OR_EQUAL_6_MONTHS": "not_due_over_six_months",
    "MORE_THAN_6_MONTHS": "over_six_months",
}


def _note_16_payload(
    manual_schedule: dict,
    rows: list[NoteScheduleInput],
    receivable_bills: list[ReceivableBillInput],
) -> dict:
    ageing = _receivables_ageing_payload(manual_schedule, receivable_bills)
    allowance_input = manual_schedule.get("allowance_for_doubtful_receivables")
    workings_allowance = _decimal(ageing.get("allowance_total_cy"))
    allowance = (
        _decimal(allowance_input) if allowance_input not in {None, ""} else workings_allowance
    )
    expected_total = abs(_sum_balances(rows))
    scheduled_total = _decimal(ageing["gross_total_cy"]) - allowance
    missing_fields: list[str] = []
    errors: list[dict[str, str]] = []
    has_manual_ageing = isinstance(manual_schedule.get("ageing"), dict) or isinstance(
        manual_schedule.get("receivable_workings"), list
    )
    if (
        isinstance(manual_schedule.get("receivable_workings"), list)
        and manual_schedule.get("receivable_workings")
        and allowance_input not in {None, ""}
        and not _is_decimal_close(allowance, workings_allowance)
    ):
        errors.append(
            {
                "code": "NOTE_16_ALLOWANCE_WORKINGS_RECONCILIATION_FAILED",
                "message": (
                    "Note 16 allowance for doubtful receivables must equal the allowance "
                    "recorded in the receivable workings."
                ),
            }
        )
    if rows and not receivable_bills and not has_manual_ageing:
        missing_fields.append("receivables_ageing")
    elif rows and not _is_decimal_close(scheduled_total, expected_total):
        errors.append(
            {
                "code": "NOTE_16_RECEIVABLES_RECONCILIATION_FAILED",
                "message": (
                    "Note 16 receivables ageing must reconcile to classified "
                    "trade receivable balances."
                ),
            }
        )
    if receivable_bills and has_manual_ageing:
        errors.extend(_manual_receivable_ageing_source_errors(ageing, receivable_bills))
    for index, row in enumerate(ageing["bills"], start=1):
        if _decimal(row["outstanding_amount"]) and not row["party_name"] and not row["is_unbilled"]:
            errors.append(
                {
                    "code": "NOTE_16_RECEIVABLE_PARTY_REQUIRED",
                    "message": f"Trade-receivable working row {index} requires a customer name.",
                }
            )
        if _decimal(row["outstanding_amount"]) and not row["working_reference"]:
            errors.append(
                {
                    "code": "NOTE_16_RECEIVABLE_WORKING_REFERENCE_REQUIRED",
                    "message": (
                        f"Trade-receivable working row {index} requires a bill or "
                        "reconciliation reference."
                    ),
                }
            )
        if _decimal(row["allowance_amount"]) > _decimal(row["outstanding_amount"]):
            errors.append(
                {
                    "code": "NOTE_16_ALLOWANCE_EXCEEDS_BALANCE",
                    "message": (
                        f"Trade-receivable working row {index} allowance cannot exceed "
                        "the outstanding amount."
                    ),
                }
            )
    return {
        "ageing": ageing,
        "receivable_workings": ageing["bills"],
        "allowance_for_doubtful_receivables": float(allowance),
        "net_total_cy": float(scheduled_total),
        "source_bill_count": len(receivable_bills),
        "missing_manual_fields": missing_fields,
        "validation_errors": errors,
    }


def _receivables_ageing_payload(
    manual_schedule: dict,
    receivable_bills: list[ReceivableBillInput],
) -> dict:
    raw_ageing = manual_schedule.get("ageing")
    raw_workings = manual_schedule.get("receivable_workings")
    if isinstance(raw_workings, list):
        bills = [_receivable_working_row(row) for row in raw_workings if isinstance(row, dict)]
        sections = {bucket: _empty_receivable_section() for bucket in RECEIVABLE_BUCKETS.values()}
        unbilled = Decimal("0.00")
        for bill in bills:
            amount = _decimal(bill["outstanding_amount"])
            if bill["is_unbilled"]:
                unbilled += amount
                continue
            sections[bill["ageing_bucket"]][bill["classification"]] += amount
        sections = {
            bucket: {key: float(value) for key, value in section.items()}
            for bucket, section in sections.items()
        }
    elif isinstance(raw_ageing, dict):
        sections = {
            bucket: _receivable_section_payload(raw_ageing.get(bucket, {}))
            for bucket in RECEIVABLE_BUCKETS.values()
        }
        bills: list[dict] = []
        unbilled = _decimal(raw_ageing.get("unbilled_receivables"))
    else:
        sections = {bucket: _empty_receivable_section() for bucket in RECEIVABLE_BUCKETS.values()}
        bills = []
        unbilled = Decimal("0.00")
        for bill in receivable_bills:
            bucket = RECEIVABLE_BUCKETS.get(
                bill.ageing_bucket,
                "over_six_months",
            )
            amount = _decimal(bill.outstanding_amount)
            if bill.is_doubtful:
                classification = "doubtful"
            elif bill.is_secured:
                classification = "secured_considered_good"
            else:
                classification = "unsecured_considered_good"
            sections[bucket][classification] += amount
            bills.append(
                {
                    "party_name": bill.party_name,
                    "bill_number": bill.bill_number or "",
                    "bill_date": bill.bill_date,
                    "due_date": bill.due_date,
                    "ageing_bucket": bucket,
                    "classification": classification,
                    "is_secured": bill.is_secured,
                    "is_doubtful": bill.is_doubtful,
                    "is_unbilled": False,
                    "allowance_amount": 0.0,
                    "outstanding_amount": float(amount),
                    "working_reference": "Imported bill-wise receivable evidence",
                }
            )
        sections = {
            bucket: {key: float(value) for key, value in section.items()}
            for bucket, section in sections.items()
        }
    gross_total = unbilled + sum(
        (
            _decimal(section["secured_considered_good"])
            + _decimal(section["unsecured_considered_good"])
            + _decimal(section["doubtful"])
            for section in sections.values()
        ),
        Decimal("0.00"),
    )
    return {
        "sections": sections,
        "bills": bills,
        "unbilled_receivables_cy": float(unbilled),
        "allowance_total_cy": float(
            sum((_decimal(row.get("allowance_amount")) for row in bills), Decimal("0.00"))
        ),
        "gross_total_cy": float(gross_total),
        "gross_total_py": None,
    }


def _receivable_working_row(row: dict) -> dict:
    bucket = str(row.get("ageing_bucket", "not_due_over_six_months")).strip()
    bucket = RECEIVABLE_BUCKETS.get(bucket, bucket)
    if bucket not in RECEIVABLE_BUCKETS.values():
        bucket = "over_six_months"
    is_secured = _bool(row.get("is_secured", False))
    is_doubtful = _bool(row.get("is_doubtful", False))
    classification = (
        "doubtful"
        if is_doubtful
        else "secured_considered_good"
        if is_secured
        else "unsecured_considered_good"
    )
    return {
        "party_name": str(row.get("party_name", "")).strip(),
        "bill_number": str(row.get("bill_number", "")).strip(),
        "bill_date": str(row.get("bill_date") or "").strip() or None,
        "due_date": str(row.get("due_date") or "").strip() or None,
        "ageing_bucket": bucket,
        "classification": classification,
        "is_secured": is_secured,
        "is_doubtful": is_doubtful,
        "is_unbilled": _bool(row.get("is_unbilled", False)),
        "allowance_amount": float(_decimal(row.get("allowance_amount"))),
        "outstanding_amount": float(_decimal(row.get("outstanding_amount"))),
        "working_reference": str(row.get("working_reference", "")).strip(),
    }


def _manual_receivable_ageing_source_errors(
    manual_ageing: dict,
    receivable_bills: list[ReceivableBillInput],
) -> list[dict[str, str]]:
    source_ageing = _receivables_ageing_payload({}, receivable_bills)
    mismatches: list[str] = []
    for bucket, source_section in source_ageing["sections"].items():
        manual_section = manual_ageing.get("sections", {}).get(bucket, {})
        if not isinstance(manual_section, dict):
            manual_section = {}
        for classification, source_amount in source_section.items():
            manual_amount = _decimal(manual_section.get(classification))
            if not _is_decimal_close(manual_amount, _decimal(source_amount)):
                mismatches.append(f"{bucket}.{classification}")
    if not mismatches:
        return []
    return [
        {
            "code": "NOTE_16_SOURCE_AGEING_CONFLICT",
            "message": (
                "Manual Note 16 receivables ageing must agree with imported bill-wise "
                f"receivable evidence for: {', '.join(mismatches)}."
            ),
        }
    ]


def _receivable_section_payload(raw_section: Any) -> dict:
    if not isinstance(raw_section, dict):
        raw_section = {}
    return {
        "secured_considered_good": float(_decimal(raw_section.get("secured_considered_good"))),
        "unsecured_considered_good": float(_decimal(raw_section.get("unsecured_considered_good"))),
        "doubtful": float(_decimal(raw_section.get("doubtful"))),
    }


def _empty_receivable_section() -> dict[str, Decimal]:
    return {
        "secured_considered_good": Decimal("0.00"),
        "unsecured_considered_good": Decimal("0.00"),
        "doubtful": Decimal("0.00"),
    }


CASH_EQUIVALENT_CATEGORIES = (
    "current_accounts",
    "cash_credit_debit_balance",
    "fixed_deposits_less_than_three_months",
    "cheques_drafts_on_hand",
    "cash_on_hand",
)

OTHER_BANK_BALANCE_CATEGORIES = (
    "earmarked_deposits",
    "deposits_more_than_three_months",
    "margin_money_or_lien_deposits",
    "others",
)


def _note_17_payload(manual_schedule: dict, rows: list[NoteScheduleInput]) -> dict:
    cash_equivalents = {category: Decimal("0.00") for category in CASH_EQUIVALENT_CATEGORIES}
    other_bank_balances = {category: Decimal("0.00") for category in OTHER_BANK_BALANCE_CATEGORIES}
    details: list[dict] = []
    for row in rows:
        section, category = _cash_bank_category(row)
        amount = row.closing_balance * Decimal("-1.00")
        if section == "cash_and_cash_equivalents":
            cash_equivalents[category] += amount
        else:
            other_bank_balances[category] += amount
        details.append(
            _classified_detail(
                row,
                category=category,
                bucket=section,
                multiplier=Decimal("-1.00"),
            )
        )
    for manual_row in _manual_rows(manual_schedule.get("cash_and_bank_balances", [])):
        section = str(manual_row.get("section", "other_bank_balances"))
        amount = _decimal(manual_row.get("amount_cy"))
        if section == "cash_and_cash_equivalents":
            category = str(manual_row.get("category", "current_accounts"))
            if category not in CASH_EQUIVALENT_CATEGORIES:
                category = "current_accounts"
            cash_equivalents[category] += amount
        else:
            section = "other_bank_balances"
            category = str(manual_row.get("category", "others"))
            if category not in OTHER_BANK_BALANCE_CATEGORIES:
                category = "others"
            other_bank_balances[category] += amount
        details.append(_manual_detail(manual_row, category=category, bucket=section))
    cash_equivalent_total = sum(cash_equivalents.values(), Decimal("0.00"))
    other_bank_total = sum(other_bank_balances.values(), Decimal("0.00"))
    scheduled_total = cash_equivalent_total + other_bank_total
    errors = _reconciliation_errors(
        code="NOTE_17_RECONCILIATION_FAILED",
        message=(
            "Note 17 cash and bank balances must reconcile. "
            f"S={scheduled_total}, C={abs(_sum_balances(rows))}"
        ),
        scheduled_total=scheduled_total,
        classified_total=abs(_sum_balances(rows)),
    )
    return {
        "cash_and_cash_equivalents": {
            "categories": {
                category: float(amount) for category, amount in cash_equivalents.items()
            },
            "total_cy": float(cash_equivalent_total),
        },
        "other_bank_balances": {
            "categories": {
                category: float(amount) for category, amount in other_bank_balances.items()
            },
            "total_cy": float(other_bank_total),
        },
        "details": details,
        "validation_errors": errors,
    }


def _cash_bank_category(row: NoteScheduleInput) -> tuple[str, str]:
    text = _classification_text(row)
    if "cash credit" in text or "cc account" in text:
        return "cash_and_cash_equivalents", "cash_credit_debit_balance"
    if "fixed deposit" in text or "fd" in text:
        if "3 month" in text or "three month" in text or "short" in text:
            return "cash_and_cash_equivalents", "fixed_deposits_less_than_three_months"
        return "other_bank_balances", "deposits_more_than_three_months"
    if "bank" in text or "current account" in text:
        return "cash_and_cash_equivalents", "current_accounts"
    if "cheque" in text or "draft" in text:
        return "cash_and_cash_equivalents", "cheques_drafts_on_hand"
    if "cash" in text:
        return "cash_and_cash_equivalents", "cash_on_hand"
    if "earmarked" in text:
        return "other_bank_balances", "earmarked_deposits"
    if "margin" in text or "lien" in text:
        return "other_bank_balances", "margin_money_or_lien_deposits"
    return "other_bank_balances", "others"


def _note_18_payload(manual_schedule: dict, rows: list[NoteScheduleInput]) -> dict:
    manual_rows = manual_schedule.get("other_current_assets", [])
    categories, details = _ledger_category_payload(
        rows,
        categories=(
            "interest_accrued_but_not_due",
            "interest_accrued_and_due",
            "insurance_claim_receivable",
            "employee_recoverables",
            "others",
        ),
        classifier=_note_18_category,
        manual_rows=manual_rows,
        manual_category="others",
        multiplier=Decimal("-1.00"),
    )
    errors = _reconciliation_errors(
        code="NOTE_18_RECONCILIATION_FAILED",
        message=(
            "Note 18 other current assets must reconcile to classified "
            "other current asset balances."
        ),
        scheduled_total=_category_total(categories),
        classified_total=abs(_sum_balances(rows)),
    )
    errors.extend(
        _manual_detail_description_errors(
            manual_rows,
            note_number=18,
            row_label="other current asset",
        )
    )
    return {
        "categories": categories,
        "details": details,
        "validation_errors": errors,
    }


def _note_18_category(row: NoteScheduleInput) -> str:
    text = _classification_text(row)
    if "accrued but not due" in text:
        return "interest_accrued_but_not_due"
    if "accrued and due" in text:
        return "interest_accrued_and_due"
    if "insurance claim" in text:
        return "insurance_claim_receivable"
    if "employee" in text or "staff" in text:
        return "employee_recoverables"
    return "others"


def _note_19_payload(manual_schedule: dict, rows: list[NoteScheduleInput]) -> dict:
    manual_rows = manual_schedule.get("revenue_lines", [])
    categories, details = _ledger_category_payload(
        rows,
        categories=(
            "sale_of_products",
            "sale_of_services",
            "grants_donations",
            "other_operating_revenue",
        ),
        classifier=_note_19_category,
        manual_rows=manual_rows,
        manual_category="other_operating_revenue",
    )
    gross_total = _category_total(categories)
    excise_duty = _decimal(manual_schedule.get("excise_duty_cy"))
    net_total = gross_total - excise_duty
    errors = _reconciliation_errors(
        code="NOTE_19_REVENUE_RECONCILIATION_FAILED",
        message="Note 19 revenue from operations must reconcile to classified revenue.",
        scheduled_total=net_total,
        classified_total=_sum_balances(rows),
    )
    errors.extend(
        _manual_detail_description_errors(
            manual_rows,
            note_number=19,
            row_label="revenue",
        )
    )
    return {
        "categories": categories,
        "gross_total_cy": float(gross_total),
        "excise_duty_cy": float(excise_duty),
        "net_total_cy": float(net_total),
        "details": details,
        "validation_errors": errors,
    }


def _note_19_category(row: NoteScheduleInput) -> str:
    text = _classification_text(row)
    if "service" in text or "professional" in text:
        return "sale_of_services"
    if "grant" in text or "donation" in text:
        return "grants_donations"
    if "other" in text:
        return "other_operating_revenue"
    return "sale_of_products"


def _note_20_payload(manual_schedule: dict, rows: list[NoteScheduleInput]) -> dict:
    manual_rows = manual_schedule.get("other_income", [])
    categories, details = _ledger_category_payload(
        rows,
        categories=("interest_income", "dividend_income", "gain_on_sale_of_investments", "others"),
        classifier=_note_20_category,
        manual_rows=manual_rows,
        manual_category="others",
    )
    errors = _reconciliation_errors(
        code="NOTE_20_OTHER_INCOME_RECONCILIATION_FAILED",
        message="Note 20 other income must reconcile to classified other income.",
        scheduled_total=_category_total(categories),
        classified_total=_sum_balances(rows),
    )
    errors.extend(
        _manual_detail_description_errors(
            manual_rows,
            note_number=20,
            row_label="other income",
        )
    )
    return {"categories": categories, "details": details, "validation_errors": errors}


def _note_20_category(row: NoteScheduleInput) -> str:
    text = _classification_text(row)
    if "interest" in text:
        return "interest_income"
    if "dividend" in text:
        return "dividend_income"
    if "investment" in text and ("gain" in text or "sale" in text):
        return "gain_on_sale_of_investments"
    return "others"


def _note_21_payload(manual_schedule: dict, rows: list[NoteScheduleInput]) -> dict:
    material_categories = ("raw_material", "packing_material", "other_materials")
    material_consumed = {
        category: _consumption_row(manual_schedule.get(category, {}))
        for category in material_categories
    }
    manual_purchase_rows = manual_schedule.get("purchase_lines", [])
    purchase_categories, purchase_details = _ledger_category_payload(
        rows,
        categories=("stock_in_trade", "raw_material", "packing_material", "other_materials"),
        classifier=_note_21_category,
        manual_rows=manual_purchase_rows,
        manual_category="stock_in_trade",
        multiplier=Decimal("-1.00"),
    )
    material_purchase_categories = {
        category: _decimal(purchase_categories[category]) for category in material_categories
    }
    stock_purchase_categories = dict(purchase_categories)
    for category in material_categories:
        stock_purchase_categories[category] = 0.0
    stock_purchase_details = [
        detail for detail in purchase_details if detail.get("category") not in material_categories
    ]
    material_total = sum(
        (_decimal(row["consumption_cy"]) for row in material_consumed.values()),
        Decimal("0.00"),
    )
    purchase_total = _category_total(stock_purchase_categories)
    scheduled_total = material_total + purchase_total
    errors = _reconciliation_errors(
        code="NOTE_21_PURCHASES_RECONCILIATION_FAILED",
        message="Note 21 material consumed and purchases must reconcile to classified purchases.",
        scheduled_total=scheduled_total,
        classified_total=abs(_sum_balances(rows)),
    )
    errors.extend(
        _manual_detail_description_errors(
            manual_purchase_rows,
            note_number=21,
            row_label="purchase",
        )
    )
    missing_fields = _missing_material_consumption_fields(
        manual_schedule,
        material_purchase_categories,
    )
    return {
        "material_consumed": material_consumed,
        "material_consumed_total_cy": float(material_total),
        "material_purchase_source_totals": {
            category: float(amount) for category, amount in material_purchase_categories.items()
        },
        "purchases_of_stock_in_trade": {
            "categories": stock_purchase_categories,
            "details": stock_purchase_details,
            "total_cy": float(purchase_total),
        },
        "total_cy": float(scheduled_total),
        "missing_manual_fields": missing_fields,
        "validation_errors": errors,
    }


def _missing_material_consumption_fields(
    manual_schedule: dict,
    material_purchase_categories: dict[str, Decimal],
) -> list[str]:
    missing_fields: list[str] = []
    required_fields = (
        "opening_inventory_cy",
        "purchases_cy",
        "closing_inventory_cy",
    )
    for category, amount in material_purchase_categories.items():
        if not amount:
            continue
        raw_schedule = manual_schedule.get(category)
        if not isinstance(raw_schedule, dict):
            missing_fields.append(f"{category}_consumption")
            continue
        if any(raw_schedule.get(field) in {None, ""} for field in required_fields):
            missing_fields.append(f"{category}_consumption")
    return missing_fields


def _note_21_category(row: NoteScheduleInput) -> str:
    text = _classification_text(row)
    if "raw" in text:
        return "raw_material"
    if "packing" in text:
        return "packing_material"
    if "component" in text or "material" in text:
        return "other_materials"
    return "stock_in_trade"


def _consumption_row(raw_row: Any) -> dict:
    if not isinstance(raw_row, dict):
        raw_row = {}
    opening = _decimal(raw_row.get("opening_inventory_cy"))
    purchases = _decimal(raw_row.get("purchases_cy"))
    closing = _decimal(raw_row.get("closing_inventory_cy"))
    return {
        "opening_inventory_cy": float(opening),
        "purchases_cy": float(purchases),
        "closing_inventory_cy": float(closing),
        "consumption_cy": float(opening + purchases - closing),
    }


def _note_22_payload(
    manual_schedule: dict,
    rows: list[NoteScheduleInput],
    inventory_items: list[InventorySourceInput],
) -> dict:
    inventories = _inventory_change_payload(manual_schedule, inventory_items)
    opening_total = _decimal(inventories["opening_total_cy"])
    closing_total = _decimal(inventories["closing_total_cy"])
    change_total = opening_total - closing_total
    errors: list[dict[str, str]] = []
    if rows and not _is_decimal_close(change_total, _sum_balances(rows)):
        errors.append(
            {
                "code": "NOTE_22_INVENTORY_CHANGE_RECONCILIATION_FAILED",
                "message": (
                    "Note 22 changes in inventories must reconcile to classified inventory change."
                ),
            }
        )
    if inventory_items and isinstance(manual_schedule.get("inventory_change"), dict):
        errors.extend(_manual_inventory_change_source_errors(inventories, inventory_items))
    return {
        "inventories": inventories,
        "change_in_inventory_cy": float(change_total),
        "validation_errors": errors,
    }


def _inventory_change_payload(
    manual_schedule: dict,
    inventory_items: list[InventorySourceInput],
) -> dict:
    raw_change = manual_schedule.get("inventory_change")
    categories = ("stock_in_trade", "work_in_progress", "finished_goods")
    if isinstance(raw_change, dict):
        opening = {
            category: _decimal(raw_change.get(f"{category}_opening_cy")) for category in categories
        }
        closing = {
            category: _decimal(raw_change.get(f"{category}_closing_cy")) for category in categories
        }
    else:
        opening = {category: Decimal("0.00") for category in categories}
        closing = {category: Decimal("0.00") for category in categories}
        for item in inventory_items:
            category = _inventory_category(item.stock_group, item.item_name)
            if category in categories:
                opening[category] += _decimal(item.opening_value)
                closing[category] += _decimal(item.closing_value)
    opening_total = sum(opening.values(), Decimal("0.00"))
    closing_total = sum(closing.values(), Decimal("0.00"))
    return {
        "opening": {category: float(value) for category, value in opening.items()},
        "closing": {category: float(value) for category, value in closing.items()},
        "opening_total_cy": float(opening_total),
        "closing_total_cy": float(closing_total),
    }


def _manual_inventory_change_source_errors(
    manual_change: dict,
    inventory_items: list[InventorySourceInput],
) -> list[dict[str, str]]:
    source_change = _inventory_change_payload({}, inventory_items)
    mismatches: list[str] = []
    for section in ("opening", "closing"):
        for category, source_amount in source_change[section].items():
            manual_amount = _decimal(manual_change.get(section, {}).get(category))
            if not _is_decimal_close(manual_amount, _decimal(source_amount)):
                mismatches.append(f"{section}.{category}")
    if not mismatches:
        return []
    return [
        {
            "code": "NOTE_22_SOURCE_INVENTORY_CHANGE_CONFLICT",
            "message": (
                "Manual Note 22 opening/closing inventory values must agree with "
                f"imported stock-summary evidence for: {', '.join(mismatches)}."
            ),
        }
    ]


def _note_23_payload(manual_schedule: dict, rows: list[NoteScheduleInput]) -> dict:
    manual_rows = manual_schedule.get("employee_benefits", [])
    categories, details = _ledger_category_payload(
        rows,
        categories=(
            "salaries_wages_bonus",
            "provident_and_other_funds",
            "gratuity",
            "staff_welfare",
            "contract_labour",
        ),
        classifier=_note_23_category,
        manual_rows=manual_rows,
        manual_category="salaries_wages_bonus",
        multiplier=Decimal("-1.00"),
    )
    errors = _reconciliation_errors(
        code="NOTE_23_EMPLOYEE_BENEFITS_RECONCILIATION_FAILED",
        message="Note 23 employee benefits must reconcile to classified employee costs.",
        scheduled_total=_category_total(categories),
        classified_total=abs(_sum_balances(rows)),
    )
    errors.extend(
        _manual_detail_description_errors(
            manual_rows,
            note_number=23,
            row_label="employee benefit",
        )
    )
    return {"categories": categories, "details": details, "validation_errors": errors}


def _note_23_category(row: NoteScheduleInput) -> str:
    text = _classification_text(row)
    if "provident" in text or "pf" in text or "fund" in text:
        return "provident_and_other_funds"
    if "gratuity" in text:
        return "gratuity"
    if "welfare" in text:
        return "staff_welfare"
    if "contract" in text or "labour" in text or "labor" in text:
        return "contract_labour"
    return "salaries_wages_bonus"


def _note_24_payload(manual_schedule: dict, rows: list[NoteScheduleInput]) -> dict:
    manual_rows = manual_schedule.get("finance_costs", [])
    categories, details = _ledger_category_payload(
        rows,
        categories=(
            "bank_loans_interest",
            "finance_lease_interest",
            "owners_capital_interest",
            "other_borrowing_costs",
            "foreign_exchange_finance_cost",
        ),
        classifier=_note_24_category,
        manual_rows=manual_rows,
        manual_category="other_borrowing_costs",
        multiplier=Decimal("-1.00"),
    )
    errors = _reconciliation_errors(
        code="NOTE_24_FINANCE_COSTS_RECONCILIATION_FAILED",
        message="Note 24 finance costs must reconcile to classified finance costs.",
        scheduled_total=_category_total(categories),
        classified_total=abs(_sum_balances(rows)),
    )
    errors.extend(
        _manual_detail_description_errors(
            manual_rows,
            note_number=24,
            row_label="finance cost",
        )
    )
    return {"categories": categories, "details": details, "validation_errors": errors}


def _note_24_category(row: NoteScheduleInput) -> str:
    text = _classification_text(row)
    if "lease" in text:
        return "finance_lease_interest"
    if "partner" in text or "member" in text or "capital" in text:
        return "owners_capital_interest"
    if "foreign exchange" in text or "forex" in text:
        return "foreign_exchange_finance_cost"
    if "bank" in text or "loan" in text:
        return "bank_loans_interest"
    return "other_borrowing_costs"


def _note_25_payload(manual_schedule: dict, rows: list[NoteScheduleInput]) -> dict:
    manual_rows = manual_schedule.get("depreciation_amortization", [])
    categories, details = _ledger_category_payload(
        rows,
        categories=("tangible_assets", "intangible_assets"),
        classifier=_note_25_category,
        manual_rows=manual_rows,
        manual_category="tangible_assets",
        multiplier=Decimal("-1.00"),
    )
    errors = _reconciliation_errors(
        code="NOTE_25_DEPRECIATION_RECONCILIATION_FAILED",
        message="Note 25 depreciation and amortization must reconcile to classified expense.",
        scheduled_total=_category_total(categories),
        classified_total=abs(_sum_balances(rows)),
    )
    errors.extend(
        _manual_detail_description_errors(
            manual_rows,
            note_number=25,
            row_label="depreciation/amortization",
        )
    )
    return {"categories": categories, "details": details, "validation_errors": errors}


def _note_25_category(row: NoteScheduleInput) -> str:
    text = _classification_text(row)
    if "amort" in text or "intangible" in text:
        return "intangible_assets"
    return "tangible_assets"


NOTE_26_CATEGORIES = (
    "stores_and_spares",
    "power_and_fuel",
    "rent",
    "repairs_buildings",
    "repairs_machinery",
    "insurance",
    "rates_and_taxes",
    "labour_charges",
    "travelling",
    "auditors_remuneration",
    "printing_stationery",
    "communication",
    "legal_professional",
    "advertisement_publicity",
    "business_promotion",
    "commission",
    "clearing_forwarding",
    "loss_on_sale_of_ppe",
    "foreign_exchange_loss",
    "forward_contract_loss",
    "loss_on_sale_of_investments",
    "investment_diminution_provision",
    "doubtful_debts_provision",
    "miscellaneous",
)


def _note_26_payload(
    manual_schedule: dict,
    rows: list[NoteScheduleInput],
    *,
    revenue_total: Decimal,
) -> dict:
    manual_rows = manual_schedule.get("other_expenses", [])
    categories, details = _ledger_category_payload(
        rows,
        categories=NOTE_26_CATEGORIES,
        classifier=_note_26_category,
        manual_rows=manual_rows,
        manual_category="miscellaneous",
        multiplier=Decimal("-1.00"),
    )
    threshold = max(revenue_total * Decimal("0.01"), Decimal("100000.00"))
    threshold_items = [detail for detail in details if _decimal(detail["amount_cy"]) > threshold]
    threshold_disclosures = _note_26_threshold_disclosures_payload(
        manual_schedule.get("threshold_disclosures", []),
    )
    threshold_disclosures = _merge_note_26_manual_field_disclosures(
        threshold_items,
        threshold_disclosures,
        manual_schedule.get("manual_fields", {}),
    )
    auditors_remuneration = _auditors_remuneration_payload(
        manual_schedule.get("auditors_remuneration", {})
    )
    errors = _reconciliation_errors(
        code="NOTE_26_OTHER_EXPENSES_RECONCILIATION_FAILED",
        message="Note 26 other expenses must reconcile to classified other expenses.",
        scheduled_total=_category_total(categories),
        classified_total=abs(_sum_balances(rows)),
    )
    errors.extend(
        _manual_detail_description_errors(
            manual_rows,
            note_number=26,
            row_label="other expense",
        )
    )
    missing_fields: list[str] = []
    if categories["auditors_remuneration"] and not auditors_remuneration["total_cy"]:
        missing_fields.append("auditors_remuneration")
    missing_fields.extend(
        _missing_note_26_threshold_disclosures(threshold_items, threshold_disclosures)
    )
    return {
        "categories": categories,
        "details": details,
        "threshold_for_separate_disclosure_cy": float(threshold),
        "threshold_items": threshold_items,
        "threshold_disclosures": threshold_disclosures,
        "auditors_remuneration": auditors_remuneration,
        "missing_manual_fields": missing_fields,
        "validation_errors": errors,
    }


def _note_26_threshold_disclosures_payload(raw_disclosures: Any) -> list[dict]:
    disclosures: list[dict] = []
    for row in _manual_rows(raw_disclosures):
        ledger_name = str(row.get("ledger_name", "")).strip()
        particulars = str(row.get("particulars", "")).strip()
        disclosures.append(
            {
                "ledger_name": ledger_name,
                "particulars": particulars,
                "amount_cy": float(_decimal(row.get("amount_cy"))),
            }
        )
    return disclosures


def _missing_note_26_threshold_disclosures(
    threshold_items: list[dict],
    threshold_disclosures: list[dict],
) -> list[str]:
    disclosures_by_ledger = {
        disclosure["ledger_name"].casefold(): disclosure
        for disclosure in threshold_disclosures
        if disclosure.get("ledger_name")
    }
    missing = []
    for item in threshold_items:
        ledger_name = str(item.get("ledger_name", "")).strip()
        disclosure = disclosures_by_ledger.get(ledger_name.casefold())
        if disclosure is None or not disclosure.get("particulars"):
            missing.append(f"threshold_disclosures.{ledger_name or 'item'}")
    return missing


def _merge_note_26_manual_field_disclosures(
    threshold_items: list[dict],
    threshold_disclosures: list[dict],
    raw_manual_fields: Any,
) -> list[dict]:
    manual_fields = raw_manual_fields if isinstance(raw_manual_fields, dict) else {}
    existing = {
        str(disclosure.get("ledger_name", "")).strip().casefold()
        for disclosure in threshold_disclosures
    }
    merged = list(threshold_disclosures)
    for item in threshold_items:
        ledger_name = str(item.get("ledger_name", "")).strip()
        if not ledger_name or ledger_name.casefold() in existing:
            continue
        particulars = str(manual_fields.get(f"threshold_disclosures.{ledger_name}", "")).strip()
        if not particulars:
            continue
        merged.append(
            {
                "ledger_name": ledger_name,
                "particulars": particulars,
                "amount_cy": float(_decimal(item.get("amount_cy"))),
            }
        )
    return merged


def _note_26_category(row: NoteScheduleInput) -> str:
    text = _classification_text(row)
    if "store" in text or "spare" in text:
        return "stores_and_spares"
    if "power" in text or "fuel" in text:
        return "power_and_fuel"
    if "rent" in text and "rate" not in text:
        return "rent"
    if "building" in text and "repair" in text:
        return "repairs_buildings"
    if ("machinery" in text or "machine" in text) and "repair" in text:
        return "repairs_machinery"
    if "insurance" in text:
        return "insurance"
    if "rate" in text or "tax" in text:
        return "rates_and_taxes"
    if "labour" in text or "labor" in text:
        return "labour_charges"
    if "travel" in text:
        return "travelling"
    if "audit" in text:
        return "auditors_remuneration"
    if "printing" in text or "stationery" in text:
        return "printing_stationery"
    if "communication" in text or "telephone" in text:
        return "communication"
    if "legal" in text or "professional" in text:
        return "legal_professional"
    if "advertisement" in text or "publicity" in text:
        return "advertisement_publicity"
    if "promotion" in text:
        return "business_promotion"
    if "commission" in text:
        return "commission"
    if "clearing" in text or "forwarding" in text:
        return "clearing_forwarding"
    if "ppe" in text or "fixed asset" in text:
        return "loss_on_sale_of_ppe"
    if "foreign exchange" in text or "forex" in text:
        return "foreign_exchange_loss"
    if "forward contract" in text:
        return "forward_contract_loss"
    if "investment" in text and "loss" in text:
        return "loss_on_sale_of_investments"
    if "diminution" in text:
        return "investment_diminution_provision"
    if "doubtful" in text or "bad debt" in text:
        return "doubtful_debts_provision"
    return "miscellaneous"


def _auditors_remuneration_payload(raw_details: Any) -> dict:
    if not isinstance(raw_details, dict):
        raw_details = {}
    fields = ("statutory_audit_fee", "tax_audit_fee", "other_services", "reimbursements")
    payload = {field: float(_decimal(raw_details.get(field))) for field in fields}
    payload["total_cy"] = float(
        sum((_decimal(payload[field]) for field in fields), Decimal("0.00"))
    )
    return payload


def _note_27_payload(manual_schedule: dict) -> dict:
    raw_details = manual_schedule.get("contingent_liabilities_details", {})
    details = _contingency_details_payload(raw_details)
    has_items = any(
        details[key]
        for key in (
            "claims_not_acknowledged",
            "guarantees_given",
            "other_contingent_liabilities",
            "capital_commitments",
            "other_commitments",
        )
    )
    missing_fields = []
    if details["applicable"] and not details["no_items"] and not has_items:
        missing_fields.append("contingent_liabilities_details")
    return {
        "contingent_liabilities_details": details,
        "missing_manual_fields": missing_fields,
        "validation_errors": _contingency_detail_errors(details),
    }


def _contingency_details_payload(raw_details: Any) -> dict:
    if not isinstance(raw_details, dict):
        raw_details = {}
    return {
        "applicable": _bool(raw_details.get("applicable", False)),
        "no_items": _bool(raw_details.get("no_items", False)),
        "claims_not_acknowledged": _amount_rows(raw_details.get("claims_not_acknowledged", [])),
        "guarantees_given": _amount_rows(raw_details.get("guarantees_given", [])),
        "other_contingent_liabilities": _amount_rows(
            raw_details.get("other_contingent_liabilities", [])
        ),
        "capital_commitments": _amount_rows(raw_details.get("capital_commitments", [])),
        "other_commitments": _amount_rows(raw_details.get("other_commitments", [])),
    }


def _contingency_detail_errors(details: dict) -> list[dict[str, str]]:
    if not details.get("applicable"):
        return []
    errors: list[dict[str, str]] = []
    if details.get("no_items") and any(
        details.get(key)
        for key in (
            "claims_not_acknowledged",
            "guarantees_given",
            "other_contingent_liabilities",
            "capital_commitments",
            "other_commitments",
        )
    ):
        errors.append(
            {
                "code": "NOTE_27_NO_ITEMS_CONFLICT",
                "message": "Note 27 cannot mark no items when disclosure rows are present.",
            }
        )
    for row_key, rows in (
        ("claims_not_acknowledged", details.get("claims_not_acknowledged", [])),
        ("guarantees_given", details.get("guarantees_given", [])),
        ("other_contingent_liabilities", details.get("other_contingent_liabilities", [])),
        ("capital_commitments", details.get("capital_commitments", [])),
        ("other_commitments", details.get("other_commitments", [])),
    ):
        errors.extend(_amount_row_description_errors(27, row_key, rows))
    return errors


def _note_28_payload(manual_schedule: dict) -> dict:
    raw_details = manual_schedule.get("related_party_details", {})
    details = _related_party_details_payload(raw_details)
    missing_fields = []
    if details["applicable"] and not details["as18_exempt"]:
        if not details["parties"]:
            missing_fields.append("related_party_parties")
        if not details["transactions"] and not details["no_transactions"]:
            missing_fields.append("related_party_transactions")
    return {
        "related_party_details": details,
        "missing_manual_fields": missing_fields,
        "validation_errors": _related_party_detail_errors(details),
    }


def _related_party_details_payload(raw_details: Any) -> dict:
    if not isinstance(raw_details, dict):
        raw_details = {}
    return {
        "applicable": _bool(raw_details.get("applicable", False)),
        "as18_exempt": _bool(raw_details.get("as18_exempt", False)),
        "as18_exemption_basis": str(raw_details.get("as18_exemption_basis", "")).strip(),
        "no_transactions": _bool(raw_details.get("no_transactions", False)),
        "parties": [
            {
                "name": str(row.get("name", "")).strip(),
                "relationship": str(row.get("relationship", "")).strip(),
            }
            for row in _manual_rows(raw_details.get("parties", []))
        ],
        "transactions": _related_party_transaction_rows(raw_details.get("transactions", [])),
        "outstanding_balances": _amount_rows(raw_details.get("outstanding_balances", [])),
        "doubtful_debt_provisions": _amount_rows(raw_details.get("doubtful_debt_provisions", [])),
        "write_offs": _amount_rows(raw_details.get("write_offs", [])),
    }


def _related_party_transaction_rows(value: Any) -> list[dict]:
    return [
        {
            "party_name": str(row.get("party_name", "")).strip(),
            "nature": str(row.get("nature", "")).strip(),
            "amount_cy": float(_decimal(row.get("amount_cy"))),
            "amount_py": _optional_float(row.get("amount_py")),
        }
        for row in _manual_rows(value)
    ]


def _related_party_detail_errors(details: dict) -> list[dict[str, str]]:
    if not details.get("applicable") or details.get("as18_exempt"):
        if (
            details.get("applicable")
            and details.get("as18_exempt")
            and not details.get("as18_exemption_basis")
        ):
            return [
                {
                    "code": "NOTE_28_AS18_EXEMPTION_BASIS_REQUIRED",
                    "message": "Note 28 AS 18 exemption requires a documented basis.",
                }
            ]
        return []
    errors: list[dict[str, str]] = []
    if details.get("no_transactions") and (
        details.get("transactions")
        or details.get("outstanding_balances")
        or details.get("doubtful_debt_provisions")
        or details.get("write_offs")
    ):
        errors.append(
            {
                "code": "NOTE_28_NO_TRANSACTIONS_CONFLICT",
                "message": (
                    "Note 28 cannot mark no transactions when transaction or "
                    "balance rows are present."
                ),
            }
        )
    for index, party in enumerate(details.get("parties", []), start=1):
        if not party.get("name") or not party.get("relationship"):
            errors.append(
                {
                    "code": "NOTE_28_RELATED_PARTY_ROW_INCOMPLETE",
                    "message": (
                        f"Note 28 related party row {index} requires name and relationship."
                    ),
                }
            )
    for index, transaction in enumerate(details.get("transactions", []), start=1):
        if not transaction.get("party_name") or not transaction.get("nature"):
            errors.append(
                {
                    "code": "NOTE_28_TRANSACTION_ROW_INCOMPLETE",
                    "message": (f"Note 28 transaction row {index} requires party name and nature."),
                }
            )
    for row_key, rows in (
        ("outstanding_balances", details.get("outstanding_balances", [])),
        ("doubtful_debt_provisions", details.get("doubtful_debt_provisions", [])),
        ("write_offs", details.get("write_offs", [])),
    ):
        errors.extend(_amount_row_description_errors(28, row_key, rows))
    return errors


def _note_29_payload(manual_schedule: dict) -> dict:
    raw_details = manual_schedule.get("events_after_reporting_period", {})
    details = _events_after_reporting_payload(raw_details)
    missing_fields = []
    if details["applicable"] and not details["no_events"]:
        if not details["adjusting_events"] and not details["non_adjusting_events"]:
            missing_fields.append("events_after_reporting_period")
    return {
        "events_after_reporting_period": details,
        "missing_manual_fields": missing_fields,
        "validation_errors": _events_after_reporting_errors(details),
    }


def _events_after_reporting_payload(raw_details: Any) -> dict:
    if not isinstance(raw_details, dict):
        raw_details = {}
    return {
        "applicable": _bool(raw_details.get("applicable", False)),
        "no_events": _bool(raw_details.get("no_events", False)),
        "adjusting_events": _event_rows(raw_details.get("adjusting_events", [])),
        "non_adjusting_events": _event_rows(raw_details.get("non_adjusting_events", [])),
    }


def _event_rows(value: Any) -> list[dict]:
    return [
        {
            "description": str(row.get("description", "")).strip(),
            "financial_effect": str(row.get("financial_effect", "")).strip(),
            "amount_cy": _optional_float(row.get("amount_cy")),
        }
        for row in _manual_rows(value)
    ]


def _events_after_reporting_errors(details: dict) -> list[dict[str, str]]:
    if not details.get("applicable"):
        return []
    errors: list[dict[str, str]] = []
    if details.get("no_events") and (
        details.get("adjusting_events") or details.get("non_adjusting_events")
    ):
        errors.append(
            {
                "code": "NOTE_29_NO_EVENTS_CONFLICT",
                "message": "Note 29 cannot mark no events when event rows are present.",
            }
        )
    for row_key, rows in (
        ("adjusting_events", details.get("adjusting_events", [])),
        ("non_adjusting_events", details.get("non_adjusting_events", [])),
    ):
        for index, row in enumerate(rows, start=1):
            if not row.get("description") or not row.get("financial_effect"):
                errors.append(
                    {
                        "code": "NOTE_29_EVENT_ROW_INCOMPLETE",
                        "message": (
                            f"Note 29 {row_key} row {index} requires description "
                            "and financial effect."
                        ),
                    }
                )
    return errors


def _note_30_payload(manual_schedule: dict) -> dict:
    raw_details = manual_schedule.get("segment_information", {})
    details = _segment_information_payload(raw_details)
    missing_fields = []
    if details["applicable"] and not details["as17_exempt"] and not details["segments"]:
        missing_fields.append("segment_information")
    return {
        "segment_information": details,
        "missing_manual_fields": missing_fields,
        "validation_errors": _segment_information_errors(details),
    }


def _segment_information_payload(raw_details: Any) -> dict:
    if not isinstance(raw_details, dict):
        raw_details = {}
    return {
        "applicable": _bool(raw_details.get("applicable", False)),
        "as17_exempt": _bool(raw_details.get("as17_exempt", False)),
        "as17_exemption_basis": str(raw_details.get("as17_exemption_basis", "")).strip(),
        "primary_basis": str(raw_details.get("primary_basis", "")).strip(),
        "segments": _segment_rows(raw_details.get("segments", [])),
    }


def _segment_rows(value: Any) -> list[dict]:
    return [
        {
            "name": str(row.get("name", "")).strip(),
            "revenue_cy": float(_decimal(row.get("revenue_cy"))),
            "result_cy": float(_decimal(row.get("result_cy"))),
            "assets_cy": float(_decimal(row.get("assets_cy"))),
            "liabilities_cy": float(_decimal(row.get("liabilities_cy"))),
        }
        for row in _manual_rows(value)
    ]


def _segment_information_errors(details: dict) -> list[dict[str, str]]:
    if not details.get("applicable") or details.get("as17_exempt"):
        if (
            details.get("applicable")
            and details.get("as17_exempt")
            and not details.get("as17_exemption_basis")
        ):
            return [
                {
                    "code": "NOTE_30_AS17_EXEMPTION_BASIS_REQUIRED",
                    "message": "Note 30 AS 17 exemption requires a documented basis.",
                }
            ]
        return []
    errors: list[dict[str, str]] = []
    if not details.get("primary_basis"):
        errors.append(
            {
                "code": "NOTE_30_PRIMARY_BASIS_REQUIRED",
                "message": "Note 30 segment information requires a primary reporting basis.",
            }
        )
    for index, row in enumerate(details.get("segments", []), start=1):
        if not row.get("name"):
            errors.append(
                {
                    "code": "NOTE_30_SEGMENT_ROW_INCOMPLETE",
                    "message": f"Note 30 segment row {index} requires a segment name.",
                }
            )
    return errors


def _amount_row_description_errors(
    note_number: int,
    row_key: str,
    rows: object,
) -> list[dict[str, str]]:
    if not isinstance(rows, list):
        return []
    return [
        {
            "code": f"NOTE_{note_number}_{row_key.upper()}_ROW_INCOMPLETE",
            "message": (f"Note {note_number} {row_key} row {index} requires a description."),
        }
        for index, row in enumerate(rows, start=1)
        if isinstance(row, dict) and not str(row.get("description") or "").strip()
    ]


def _amount_rows(value: Any) -> list[dict]:
    return [
        {
            "description": str(row.get("description", "")).strip(),
            "amount_cy": float(_decimal(row.get("amount_cy"))),
            "amount_py": _optional_float(row.get("amount_py")),
        }
        for row in _manual_rows(value)
    ]


def _asset_schedule_payload(raw_assets: Any, *, asset_classes: tuple[str, ...]) -> dict:
    if not isinstance(raw_assets, dict):
        raw_assets = {}
    payload: dict[str, dict] = {}
    total = _empty_asset_block()
    for asset_class in asset_classes:
        block = _asset_block_payload(raw_assets.get(asset_class, {}))
        payload[asset_class] = block
        total = _add_asset_blocks(total, block)
    others_total = _empty_asset_block()
    others = raw_assets.get("others", [])
    if isinstance(others, list):
        for row in others:
            if isinstance(row, dict):
                block = _asset_block_payload(row.get("block", {}))
                others_total = _add_asset_blocks(others_total, block)
    payload["others"] = others if isinstance(others, list) else []
    payload["total"] = _add_asset_blocks(total, others_total)
    return payload


def _capital_work_in_progress_payload(raw_row: Any) -> dict:
    if not isinstance(raw_row, dict):
        raw_row = {}
    opening = _decimal(raw_row.get("opening_cy"))
    additions = _decimal(raw_row.get("additions_cy"))
    capitalized = _decimal(raw_row.get("capitalized_cy"))
    closing = raw_row.get("closing_cy")
    if closing in {None, ""}:
        closing = opening + additions - capitalized
    return {
        "opening_cy": float(opening),
        "opening_py": _optional_float(raw_row.get("opening_py")),
        "additions_cy": float(additions),
        "additions_py": _optional_float(raw_row.get("additions_py")),
        "capitalized_cy": float(capitalized),
        "capitalized_py": _optional_float(raw_row.get("capitalized_py")),
        "closing_cy": float(_decimal(closing)),
        "closing_py": _optional_float(raw_row.get("closing_py")),
    }


def _asset_block_payload(raw_block: Any) -> dict:
    if not isinstance(raw_block, dict):
        raw_block = {}
    gross_opening = _decimal(raw_block.get("gross_block_opening_cy"))
    gross_additions = _decimal(raw_block.get("gross_block_additions_cy"))
    gross_deductions = _decimal(raw_block.get("gross_block_deductions_cy"))
    gross_closing = gross_opening + gross_additions - gross_deductions
    depn_opening = _decimal(raw_block.get("depn_opening_cy"))
    depn_charge = _decimal(raw_block.get("depn_charge_cy"))
    depn_deductions = _decimal(raw_block.get("depn_deductions_cy"))
    depn_closing = depn_opening + depn_charge - depn_deductions
    net_block = gross_closing - depn_closing
    return {
        "gross_block_opening_cy": float(gross_opening),
        "gross_block_additions_cy": float(gross_additions),
        "gross_block_deductions_cy": float(gross_deductions),
        "gross_block_closing_cy": float(gross_closing),
        "depn_opening_cy": float(depn_opening),
        "depn_charge_cy": float(depn_charge),
        "depn_deductions_cy": float(depn_deductions),
        "depn_closing_cy": float(depn_closing),
        "net_block_cy": float(net_block),
    }


def _empty_asset_block() -> dict:
    return _asset_block_payload({})


def _add_asset_blocks(left: dict, right: dict) -> dict:
    return {
        key: float(_decimal(left.get(key)) + _decimal(right.get(key)))
        for key in left
        if isinstance(left.get(key), int | float)
    }


def _note_3_payload(manual_schedule: dict, rows: list[NoteScheduleInput]) -> dict:
    note_3a = _owner_account_payload(manual_schedule.get("note_3a", {}))
    note_3b = _owner_account_payload(manual_schedule.get("note_3b", {}))
    capital_rows = [row for row in rows if row.icai_note.startswith("NOTE_3A")]
    current_rows = [row for row in rows if row.icai_note.startswith("NOTE_3B")]
    capital_total = _sum_balances(capital_rows)
    current_total = _sum_balances(current_rows)
    scheduled_capital_total = _owner_schedule_total(note_3a)
    scheduled_current_total = _owner_schedule_total(note_3b)
    errors: list[dict[str, str]] = []
    if capital_rows and not note_3a["partners"]:
        errors.append(
            {
                "code": "NOTE_3_OWNER_CAPITAL_SCHEDULE_REQUIRED",
                "message": "Note 3A capital accounts require owner/partner schedule rows.",
            }
        )
    if current_rows and not note_3b["partners"]:
        errors.append(
            {
                "code": "NOTE_3_OWNER_CURRENT_SCHEDULE_REQUIRED",
                "message": "Note 3B current accounts require owner/partner schedule rows.",
            }
        )
    for index, row in enumerate(note_3a["partners"], start=1):
        if not row["name"]:
            errors.append(
                {
                    "code": "NOTE_3_OWNER_NAME_REQUIRED",
                    "message": f"Note 3A owner/partner row {index} requires name.",
                }
            )
    for index, row in enumerate(note_3b["partners"], start=1):
        if not row["name"]:
            errors.append(
                {
                    "code": "NOTE_3_CURRENT_OWNER_NAME_REQUIRED",
                    "message": f"Note 3B owner/partner row {index} requires name.",
                }
            )
    if note_3a["partners"] and not _is_decimal_close(
        _profit_share_total(note_3a),
        Decimal("100.00"),
    ):
        errors.append(
            {
                "code": "NOTE_3_PROFIT_SHARE_TOTAL_INVALID",
                "message": "Note 3A owner/partner profit share percentages must total 100%.",
            }
        )
    if note_3b["partners"] and not _is_decimal_close(
        _profit_share_total(note_3b),
        Decimal("100.00"),
    ):
        errors.append(
            {
                "code": "NOTE_3_CURRENT_PROFIT_SHARE_TOTAL_INVALID",
                "message": "Note 3B owner/partner profit share percentages must total 100%.",
            }
        )
    if note_3a["partners"] and not _is_decimal_close(scheduled_capital_total, capital_total):
        errors.append(
            {
                "code": "NOTE_3_CLOSING_RECONCILIATION_FAILED",
                "message": (
                    "Note 3A owner/partner closing balances must reconcile "
                    "to classified capital accounts."
                ),
            }
        )
    if note_3b["partners"] and not _is_decimal_close(scheduled_current_total, current_total):
        errors.append(
            {
                "code": "NOTE_3_CURRENT_RECONCILIATION_FAILED",
                "message": (
                    "Note 3B owner/partner closing balances must reconcile "
                    "to classified current accounts."
                ),
            }
        )
    return {
        "note_3a": note_3a,
        "note_3b": note_3b,
        "validation_errors": errors,
    }


def _owner_account_payload(raw_schedule: Any) -> dict:
    if not isinstance(raw_schedule, dict):
        raw_schedule = {}
    partners = [
        _owner_row(row) for row in raw_schedule.get("partners", []) if isinstance(row, dict)
    ]
    total_closing_cy = raw_schedule.get("total_closing_cy")
    if total_closing_cy is None:
        total_closing_cy = sum(
            (_decimal(row.get("closing_balance")) for row in partners),
            Decimal("0.00"),
        )
    return {
        "partners": partners,
        "total_closing_cy": float(_decimal(total_closing_cy)),
        "total_closing_py": _optional_float(raw_schedule.get("total_closing_py")),
    }


def _owner_row(row: dict) -> dict:
    return {
        "name": str(row.get("name", "")).strip(),
        "profit_share_pct": float(_decimal(row.get("profit_share_pct"))),
        "opening_balance": float(_decimal(row.get("opening_balance"))),
        "capital_introduced": float(_decimal(row.get("capital_introduced"))),
        "remuneration": float(_decimal(row.get("remuneration"))),
        "interest": float(_decimal(row.get("interest"))),
        "withdrawals": float(_decimal(row.get("withdrawals"))),
        "share_of_profit_loss": float(_decimal(row.get("share_of_profit_loss"))),
        "closing_balance": float(_decimal(row.get("closing_balance"))),
        "py_opening_balance": _optional_float(row.get("py_opening_balance")),
        "py_capital_introduced": _optional_float(row.get("py_capital_introduced")),
        "py_remuneration": _optional_float(row.get("py_remuneration")),
        "py_interest": _optional_float(row.get("py_interest")),
        "py_withdrawals": _optional_float(row.get("py_withdrawals")),
        "py_share_of_profit_loss": _optional_float(row.get("py_share_of_profit_loss")),
        "py_closing_balance": _optional_float(row.get("py_closing_balance")),
    }


def _owner_schedule_total(schedule: dict) -> Decimal:
    return sum(
        (_decimal(row.get("closing_balance")) for row in schedule["partners"]),
        Decimal("0.00"),
    )


def _profit_share_total(schedule: dict) -> Decimal:
    return sum(
        (_decimal(row.get("profit_share_pct")) for row in schedule["partners"]),
        Decimal("0.00"),
    )


def _ledger_category_payload(
    rows: list[NoteScheduleInput],
    *,
    categories: tuple[str, ...],
    classifier,
    manual_rows: Any,
    manual_category: str,
    multiplier: Decimal = Decimal("1.00"),
) -> tuple[dict[str, float], list[dict]]:
    totals = {category: Decimal("0.00") for category in categories}
    details: list[dict] = []
    for row in rows:
        category = classifier(row)
        if category not in totals:
            category = manual_category
        amount = row.closing_balance * multiplier
        totals[category] += amount
        details.append(_classified_detail(row, category=category, multiplier=multiplier))
    for manual_row in _manual_rows(manual_rows):
        category = str(manual_row.get("category", manual_category))
        if category not in totals:
            category = manual_category
        totals[category] += _decimal(manual_row.get("amount_cy"))
        details.append(_manual_detail(manual_row, category=category))
    return {category: float(amount) for category, amount in totals.items()}, details


def _classification_text(row: NoteScheduleInput) -> str:
    return f"{row.icai_subclassification or ''} {row.ledger_name}".lower()


def _classified_detail(
    row: NoteScheduleInput,
    *,
    category: str,
    bucket: str | None = None,
    multiplier: Decimal = Decimal("1.00"),
) -> dict:
    return {
        "source": "classification",
        "ledger_id": row.ledger_id,
        "ledger_name": row.ledger_name,
        "category": category,
        "bucket": bucket,
        "amount_cy": float(row.closing_balance * multiplier),
    }


def _manual_detail_description_errors(
    manual_rows: Any,
    *,
    note_number: int,
    row_label: str,
) -> list[dict[str, str]]:
    errors: list[dict[str, str]] = []
    for index, row in enumerate(_manual_rows(manual_rows), start=1):
        if _decimal(row.get("amount_cy")) and not str(row.get("description", "")).strip():
            errors.append(
                {
                    "code": f"NOTE_{note_number}_MANUAL_ROW_DESCRIPTION_REQUIRED",
                    "message": f"Note {note_number} {row_label} row {index} requires description.",
                }
            )
    return errors


def _manual_detail(row: dict, *, category: str, bucket: str | None = None) -> dict:
    return {
        "source": "manual",
        "description": str(row.get("description", "")).strip(),
        "category": category,
        "bucket": bucket,
        "amount_cy": float(_decimal(row.get("amount_cy"))),
        "amount_py": _optional_float(row.get("amount_py")),
    }


def _manual_rows(value: Any) -> list[dict]:
    if not isinstance(value, list):
        return []
    return [row for row in value if isinstance(row, dict)]


def _category_total(categories: dict[str, float]) -> Decimal:
    return sum((_decimal(amount) for amount in categories.values()), Decimal("0.00"))


def _reconciliation_errors(
    *,
    code: str,
    message: str,
    scheduled_total: Decimal,
    classified_total: Decimal,
) -> list[dict[str, str]]:
    if not _is_decimal_close(scheduled_total, abs(classified_total)):
        return [{"code": code, "message": message}]
    return []


def _signed_reconciliation_errors(
    *,
    code: str,
    message: str,
    scheduled_total: Decimal,
    classified_total: Decimal,
) -> list[dict[str, str]]:
    if not _is_decimal_close(scheduled_total, classified_total):
        return [{"code": code, "message": message}]
    return []


def _sum_balances(rows: list[NoteScheduleInput]) -> Decimal:
    return sum((row.closing_balance for row in rows), Decimal("0.00"))


def _optional_sum_previous_year(rows: list[NoteScheduleInput]) -> float | None:
    values = [row.previous_year_balance for row in rows if row.previous_year_balance is not None]
    if not values:
        return None
    return float(sum(values, Decimal("0.00")))


def _is_decimal_close(left: Decimal, right: Decimal) -> bool:
    return abs(left - right) <= Decimal("0.01")


def _decimal(value: Any) -> Decimal:
    if value is None or value == "":
        return Decimal("0.00")
    return Decimal(str(value))


def _bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalised = value.strip().lower()
        if normalised in {"true", "1", "yes", "y", "on"}:
            return True
        if normalised in {"false", "0", "no", "n", "off", ""}:
            return False
    if isinstance(value, int | float | Decimal):
        return value != 0
    return False


def _optional_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    return float(_decimal(value))
