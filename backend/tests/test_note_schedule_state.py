from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.auth import create_access_token
from app.domain.note_schedules import NoteScheduleInput, build_note_schedules
from app.main import app
from app.persistence.models import (
    Base,
    BillOutstandingRecord,
    ClassificationConfidence,
    ClassificationSource,
    ClientEntity,
    Engagement,
    LedgerClassification,
    NormalizedLedger,
    RawIngestion,
    SourceChannel,
    StockSummaryRecord,
    Tenant,
    User,
    ZohoAssetReferenceRecord,
)
from app.persistence.session import get_session


def test_engagement_state_computes_note_schedules_and_blocks_missing_manual_schedules() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_note_schedule_engagement(session)
    access_token = create_access_token(user)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).get(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            params={"tenant_id": str(tenant_id)},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    assert payload["notes"]["note_5"]["title"] == "Borrowings"
    assert payload["notes"]["note_3"]["title"] == "Proprietor's Capital Account"
    assert payload["notes"]["note_3"]["total_cy"] == 50000.0
    assert payload["notes"]["note_4"]["categories"]["general_reserve"] == 12000.0
    assert payload["notes"]["note_5"]["total_cy"] == 75000.0
    assert payload["notes"]["note_5"]["rows"][0]["ledger_name"] == "Secured Term Loan"
    assert "security_terms" in payload["notes"]["note_5"]["required_manual_fields"]
    assert payload["notes"]["note_6"]["net_deferred_tax_liability_cy"] == 0.0
    assert "deferred_tax_schedule" in payload["notes"]["note_6"]["missing_manual_fields"]
    assert payload["notes"]["note_7"]["categories"]["advances_from_customers"] == 5000.0
    assert payload["notes"]["note_8"]["buckets"]["short_term"]["income_tax"] == 3000.0
    assert payload["notes"]["note_8"]["buckets"]["long_term"]["gratuity"] == 4000.0
    assert payload["notes"]["note_9"]["title"] == "Trade Payables"
    assert payload["notes"]["note_9"]["total_cy"] == 25000.0
    assert "msmed_details" in payload["notes"]["note_9"]["required_manual_fields"]
    payables = payload["notes"]["note_9"]["trade_payables"]
    assert payables["msme_total_cy"] == 12000.0
    assert payables["other_creditors_total_cy"] == 13000.0
    assert payables["total_trade_payables_cy"] == 25000.0
    assert payables["source_bill_count"] == 2
    assert payables["payable_workings"][0]["party_name"] == "MSME Supplier"
    assert payables["payable_workings"][0]["working_reference"] == (
        "Imported bill-wise payable evidence"
    )

    assert (
        payload["notes"]["note_11"]["title"]
        == "Property, Plant and Equipment and Intangible Assets"
    )
    assert payload["notes"]["note_11"]["total_cy"] == -100000.0
    assert "ppe_schedule" in payload["notes"]["note_11"]["required_manual_fields"]
    assert payload["notes"]["note_15"]["inventory_breakup"]["total_cy"] == 1200.0
    assert (
        payload["notes"]["note_15"]["inventory_breakup"]["categories"]["stock_in_trade"][
            "current_year"
        ]
        == 1200.0
    )
    assert payload["notes"]["note_15"]["source_item_count"] == 1
    assert payload["notes"]["note_16"]["ageing"]["gross_total_cy"] == 3300.0
    assert payload["notes"]["note_16"]["net_total_cy"] == 3300.0
    assert (
        payload["notes"]["note_16"]["ageing"]["sections"]["not_due_over_six_months"][
            "unsecured_considered_good"
        ]
        == 1800.0
    )
    assert (
        payload["notes"]["note_16"]["ageing"]["sections"]["over_six_months"]["doubtful"] == 1500.0
    )
    assert payload["notes"]["note_16"]["source_bill_count"] == 2
    assert payload["notes"]["note_10"]["categories"]["gst_payable"] == 3000.0
    assert (
        payload["notes"]["note_10"]["categories"]["current_maturities_of_long_term_debt"] == 4000.0
    )
    assert (
        payload["notes"]["note_13"]["buckets"]["short_term_unsecured"]["advance_tax_tds"] == 2500.0
    )
    assert (
        payload["notes"]["note_13"]["buckets"]["short_term_unsecured"]["gst_input_credit"] == 1500.0
    )
    assert payload["notes"]["note_14"]["categories"]["security_deposits"] == 2000.0
    assert payload["notes"]["note_12"]["section_totals"]["non_current"]["unquoted"] == 8000.0
    assert payload["notes"]["note_12"]["section_totals"]["non_current"]["total_cy"] == 8000.0
    assert payload["notes"]["note_12"]["aggregate_disclosures"]["unquoted_amount_cy"] == 8000.0
    assert payload["notes"]["note_12"]["investments"][0]["category"] == "mutual_funds"
    assert (
        payload["notes"]["note_17"]["cash_and_cash_equivalents"]["categories"]["current_accounts"]
        == 227000.0
    )
    assert payload["notes"]["note_18"]["categories"]["interest_accrued_but_not_due"] == 1000.0
    assert payload["notes"]["note_19"]["net_total_cy"] == 368900.0
    assert payload["notes"]["note_20"]["categories"]["interest_income"] == 500.0
    assert (
        payload["notes"]["note_21"]["purchases_of_stock_in_trade"]["categories"]["stock_in_trade"]
        == 10000.0
    )
    assert payload["notes"]["note_22"]["change_in_inventory_cy"] == -200.0
    assert payload["notes"]["note_23"]["categories"]["salaries_wages_bonus"] == 6000.0
    assert payload["notes"]["note_24"]["categories"]["bank_loans_interest"] == 1200.0
    assert payload["notes"]["note_25"]["categories"]["tangible_assets"] == 10000.0
    assert payload["notes"]["note_26"]["categories"]["auditors_remuneration"] == 150000.0
    assert payload["notes"]["note_26"]["threshold_for_separate_disclosure_cy"] == 100000.0
    assert payload["notes"]["note_26"]["threshold_items"][0]["ledger_name"] == "Audit Fees"
    blocker_codes = {blocker["code"] for blocker in payload["validations"]["hard_blockers"]}
    final_blocker_codes = {blocker["code"] for blocker in payload["export"]["final_blockers"]}
    assert {
        "NOTE_3_OWNER_CAPITAL_SCHEDULE_REQUIRED",
        "NOTE_5_SECURITY_TERMS_REQUIRED",
        "NOTE_6_DEFERRED_TAX_SCHEDULE_REQUIRED",
        "NOTE_9_MSMED_DETAILS_REQUIRED",
        "NOTE_11_PPE_SCHEDULE_REQUIRED",
    } <= final_blocker_codes
    assert "NOTE_4_RESERVES_RECONCILIATION_FAILED" not in blocker_codes
    assert "NOTE_7_RECONCILIATION_FAILED" not in blocker_codes
    assert "NOTE_8_PROVISIONS_RECONCILIATION_FAILED" not in blocker_codes
    assert "NOTE_9_TRADE_PAYABLES_RECONCILIATION_FAILED" not in blocker_codes
    assert "NOTE_15_INVENTORY_RECONCILIATION_FAILED" not in blocker_codes
    assert "NOTE_16_RECEIVABLES_RECONCILIATION_FAILED" not in blocker_codes
    assert "NOTE_10_RECONCILIATION_FAILED" not in blocker_codes
    assert "NOTE_13_RECONCILIATION_FAILED" not in blocker_codes
    assert "NOTE_14_RECONCILIATION_FAILED" not in blocker_codes
    assert "NOTE_12_INVESTMENT_RECONCILIATION_FAILED" not in blocker_codes
    assert "NOTE_17_RECONCILIATION_FAILED" not in blocker_codes
    assert "NOTE_18_RECONCILIATION_FAILED" not in blocker_codes
    assert "NOTE_19_REVENUE_RECONCILIATION_FAILED" not in blocker_codes
    assert "NOTE_20_OTHER_INCOME_RECONCILIATION_FAILED" not in blocker_codes
    assert "NOTE_21_PURCHASES_RECONCILIATION_FAILED" not in blocker_codes
    assert "NOTE_22_INVENTORY_CHANGE_RECONCILIATION_FAILED" not in blocker_codes
    assert "NOTE_23_EMPLOYEE_BENEFITS_RECONCILIATION_FAILED" not in blocker_codes
    assert "NOTE_24_FINANCE_COSTS_RECONCILIATION_FAILED" not in blocker_codes
    assert "NOTE_25_DEPRECIATION_RECONCILIATION_FAILED" not in blocker_codes
    assert "NOTE_26_OTHER_EXPENSES_RECONCILIATION_FAILED" not in blocker_codes
    assert "NOTE_26_AUDITORS_REMUNERATION_REQUIRED" in final_blocker_codes
    assert payload["export"]["ready_for_draft"] is False


def test_asset_workings_calculate_depreciation_and_build_icai_note_11_matrix() -> None:
    schedules = build_note_schedules(
        [
            NoteScheduleInput(
                ledger_id="ppe",
                ledger_name="Plant and machinery",
                icai_note="NOTE_11_PPE",
                icai_subclassification=None,
                closing_balance=Decimal("-104680.00"),
                requires_review=False,
                confirmed=True,
            )
        ],
        {
            "note_11": {
                "asset_workings": [
                    {
                        "asset_name": "Production equipment",
                        "asset_kind": "tangible",
                        "asset_class": "plant_and_equipment",
                        "depreciation_method": "SLM",
                        "depreciation_rate_percent": 10,
                        "gross_block_opening_cy": 100000,
                        "gross_block_additions_cy": 36500,
                        "addition_date": "2024-10-01",
                        "depn_opening_cy": 20000,
                        "working_reference": "FAR-01",
                    }
                ]
            }
        },
        period_start=date(2024, 4, 1),
        period_end=date(2025, 3, 31),
    )

    note = schedules["note_11"]
    row = note["asset_workings"][0]
    assert row["calculated_depn_charge_cy"] == 11820.0
    assert row["net_block_cy"] == 104680.0
    assert note["tangible_assets"]["plant_and_equipment"]["net_block_cy"] == 104680.0
    assert note["validation_errors"] == []


def test_manual_payable_workings_must_reconcile_without_billwise_xml() -> None:
    note = build_note_schedules(
        [
            NoteScheduleInput(
                ledger_id="creditors",
                ledger_name="Sundry Creditors",
                icai_note="NOTE_9_TRADE_PAYABLES",
                icai_subclassification=None,
                closing_balance=Decimal("1000.00"),
                requires_review=False,
                confirmed=True,
            )
        ],
        {
            "note_9": {
                "payable_workings": [
                    {
                        "party_name": "Supplier A",
                        "outstanding_amount": 600,
                        "working_reference": "AP-01",
                    }
                ]
            }
        },
    )["note_9"]

    assert "NOTE_9_TRADE_PAYABLES_RECONCILIATION_FAILED" in {
        error["code"] for error in note["validation_errors"]
    }


def test_receivable_allowance_rows_cannot_disagree_with_published_allowance() -> None:
    note = build_note_schedules(
        [
            NoteScheduleInput(
                ledger_id="debtors",
                ledger_name="Sundry Debtors",
                icai_note="NOTE_16_TRADE_RECEIVABLES",
                icai_subclassification=None,
                closing_balance=Decimal("-900.00"),
                requires_review=False,
                confirmed=True,
            )
        ],
        {
            "note_16": {
                "allowance_for_doubtful_receivables": 0,
                "receivable_workings": [
                    {
                        "party_name": "Customer A",
                        "outstanding_amount": 1000,
                        "allowance_amount": 100,
                        "working_reference": "AR-01",
                    }
                ],
            }
        },
    )["note_16"]

    assert "NOTE_16_ALLOWANCE_WORKINGS_RECONCILIATION_FAILED" in {
        error["code"] for error in note["validation_errors"]
    }


def test_note_11_prefills_asset_rows_from_classified_trial_balance_ledgers() -> None:
    note = build_note_schedules(
        [
            NoteScheduleInput(
                ledger_id="building",
                ledger_name="Building 5%-Residential",
                icai_note="NOTE_11_PPE",
                icai_subclassification=None,
                closing_balance=Decimal("-4408586.15"),
                requires_review=False,
                confirmed=True,
            )
        ],
        {},
        period_start=date(2025, 4, 1),
        period_end=date(2026, 3, 31),
    )["note_11"]

    row = note["asset_workings"][0]
    assert row["asset_name"] == "Building 5%-Residential"
    assert row["asset_class"] == "buildings"
    assert row["depreciation_rate_percent"] == 5.0
    assert row["current_value_reference"] == 4408586.15
    assert row["source"] == "CLASSIFIED_TRIAL_BALANCE"


def test_lease_workings_reconcile_opening_finance_charge_payments_and_maturity() -> None:
    note = build_note_schedules(
        [],
        {
            "note_5": {
                "lease_workings": [
                    {
                        "lease_name": "Packaging machine",
                        "opening_liability_cy": 100000,
                        "new_obligations_cy": 20000,
                        "finance_charge_cy": 10000,
                        "payments_cy": 30000,
                        "current_maturity_cy": 25000,
                        "working_reference": "Lease calculation LC-01",
                    }
                ]
            }
        },
    )["note_5"]

    assert note["lease_workings"][0]["closing_liability_cy"] == 100000.0
    assert note["lease_workings"][0]["non_current_liability_cy"] == 75000.0


def test_note_6_deferred_tax_reconciles_signed_asset_and_liability_balances() -> None:
    dta = build_note_schedules(
        [
            NoteScheduleInput(
                ledger_id="dta",
                ledger_name="Deferred tax asset",
                icai_note="NOTE_6_DEFERRED_TAX",
                icai_subclassification=None,
                closing_balance=Decimal("-3000.00"),
                requires_review=False,
                confirmed=True,
            )
        ],
        {
            "note_6": {
                "deferred_tax_schedule": {
                    "assets": {"others": {"closing_cy": 3000}},
                    "liabilities": {},
                }
            }
        },
    )["note_6"]
    dtl = build_note_schedules(
        [
            NoteScheduleInput(
                ledger_id="dtl",
                ledger_name="Deferred tax liability",
                icai_note="NOTE_6_DEFERRED_TAX",
                icai_subclassification=None,
                closing_balance=Decimal("3000.00"),
                requires_review=False,
                confirmed=True,
            )
        ],
        {
            "note_6": {
                "deferred_tax_schedule": {
                    "assets": {},
                    "liabilities": {"others": {"closing_cy": 3000}},
                }
            }
        },
    )["note_6"]

    assert dta["validation_errors"] == []
    assert dta["net_deferred_tax_liability_cy"] == -3000.0
    assert dtl["validation_errors"] == []
    assert dtl["net_deferred_tax_liability_cy"] == 3000.0


def test_manual_note_schedules_clear_related_note_blockers() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_note_schedule_engagement(session)
    access_token = create_access_token(user)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        response = client.put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "schedules": {
                    "note_3": {
                        "note_3a": {
                            "partners": [
                                {
                                    "name": "Ram Kumar",
                                    "profit_share_pct": 100,
                                    "closing_balance": 50000,
                                }
                            ],
                            "total_closing_cy": 50000,
                        }
                    },
                    "note_5": {
                        "manual_fields": {
                            "security_terms": "Secured by hypothecation of machinery.",
                            "repayment_terms": "Repayable in 36 monthly instalments.",
                        }
                    },
                    "note_9": {
                        "msmed_details": {
                            "no_amounts_due": True,
                            "principal_outstanding": 0,
                            "interest_outstanding": 0,
                            "interest_paid": 0,
                            "payments_beyond_appointed_day": 0,
                            "interest_accrued_unpaid": 0,
                            "further_interest_due": 0,
                        }
                    },
                    "note_11": {
                        "tangible_assets": {
                            "plant_and_equipment": {
                                "gross_block_opening_cy": 120000,
                                "gross_block_additions_cy": 0,
                                "gross_block_deductions_cy": 0,
                                "depn_opening_cy": 10000,
                                "depn_charge_cy": 10000,
                                "depn_deductions_cy": 0,
                            }
                        }
                    },
                },
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    blocker_codes = {blocker["code"] for blocker in response.json()["export"]["final_blockers"]}
    assert "NOTE_3_OWNER_CAPITAL_SCHEDULE_REQUIRED" not in blocker_codes
    assert "NOTE_3_PROFIT_SHARE_TOTAL_INVALID" not in blocker_codes
    assert "NOTE_3_CLOSING_RECONCILIATION_FAILED" not in blocker_codes
    assert "NOTE_5_SECURITY_TERMS_REQUIRED" not in blocker_codes
    assert "NOTE_9_MSMED_DETAILS_REQUIRED" not in blocker_codes
    assert "NOTE_11_PPE_SCHEDULE_REQUIRED" not in blocker_codes
    assert "NOTE_11_PPE_RECONCILIATION_FAILED" not in blocker_codes
    assert response.json()["notes"]["note_9"]["msmed_details"]["no_amounts_due"] is True
    assert (
        response.json()["notes"]["note_11"]["tangible_assets"]["total"]["net_block_cy"] == 100000.0
    )


def test_manual_disclosure_string_booleans_do_not_become_truthy() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_note_schedule_engagement(session)
    access_token = create_access_token(user)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "schedules": {
                    "note_9": {"msmed_details": {"no_amounts_due": "false"}},
                    "note_27": {
                        "contingent_liabilities_details": {
                            "applicable": "false",
                            "no_items": "false",
                        }
                    },
                    "note_28": {
                        "related_party_details": {
                            "applicable": "false",
                            "as18_exempt": "false",
                            "no_transactions": "false",
                        }
                    },
                    "note_29": {
                        "events_after_reporting_period": {
                            "applicable": "false",
                            "no_events": "false",
                        }
                    },
                    "note_30": {
                        "segment_information": {
                            "applicable": "false",
                            "as17_exempt": "false",
                        }
                    },
                },
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    notes = response.json()["notes"]
    assert notes["note_9"]["msmed_details"]["no_amounts_due"] is False
    assert notes["note_27"]["contingent_liabilities_details"]["applicable"] is False
    assert notes["note_27"]["contingent_liabilities_details"]["no_items"] is False
    assert notes["note_28"]["related_party_details"]["applicable"] is False
    assert notes["note_28"]["related_party_details"]["as18_exempt"] is False
    assert notes["note_28"]["related_party_details"]["no_transactions"] is False
    assert notes["note_29"]["events_after_reporting_period"]["applicable"] is False
    assert notes["note_29"]["events_after_reporting_period"]["no_events"] is False
    assert notes["note_30"]["segment_information"]["applicable"] is False
    assert notes["note_30"]["segment_information"]["as17_exempt"] is False


def test_note_15_and_note_22_closing_inventory_must_agree() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_note_schedule_engagement(session)
    access_token = create_access_token(user)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "schedules": {
                    "note_15": {
                        "inventory_breakup": {
                            "categories": {
                                "stock_in_trade": {"current_year": 1200},
                            },
                        },
                    },
                    "note_22": {
                        "inventory_change": {
                            "stock_in_trade_opening_cy": 700,
                            "stock_in_trade_closing_cy": 900,
                        },
                    },
                },
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    blocker_codes = {blocker["code"] for blocker in response.json()["export"]["final_blockers"]}
    assert "NOTE_15_INVENTORY_RECONCILIATION_FAILED" not in blocker_codes
    assert "NOTE_22_INVENTORY_CHANGE_RECONCILIATION_FAILED" not in blocker_codes
    assert "NOTE_15_22_INVENTORY_LINKAGE_FAILED" in blocker_codes


def test_note_15_manual_inventory_breakup_must_match_stock_summary_source() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_note_schedule_engagement(session)
    access_token = create_access_token(user)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "schedules": {
                    "note_15": {
                        "inventory_breakup": {
                            "categories": {
                                "raw_materials": {"current_year": 1200},
                                "work_in_progress": {"current_year": 0},
                                "finished_goods": {"current_year": 0},
                                "stock_in_trade": {"current_year": 0},
                                "stores_and_spares": {"current_year": 0},
                                "loose_tools": {"current_year": 0},
                                "others": {"current_year": 0},
                            },
                        },
                    },
                },
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    note_15 = payload["notes"]["note_15"]
    assert note_15["inventory_breakup"]["total_cy"] == 1200.0
    assert note_15["inventory_breakup"]["items"][0]["category"] == "stock_in_trade"
    blocker_codes = {blocker["code"] for blocker in payload["validations"]["hard_blockers"]}
    assert "NOTE_15_SOURCE_INVENTORY_CONFLICT" in blocker_codes
    assert "NOTE_15_INVENTORY_RECONCILIATION_FAILED" not in blocker_codes


def test_note_22_manual_inventory_change_must_match_stock_summary_source() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_note_schedule_engagement(session)
    access_token = create_access_token(user)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "schedules": {
                    "note_22": {
                        "inventory_change": {
                            "stock_in_trade_opening_cy": 0,
                            "stock_in_trade_closing_cy": 0,
                            "work_in_progress_opening_cy": 1000,
                            "work_in_progress_closing_cy": 1200,
                            "finished_goods_opening_cy": 0,
                            "finished_goods_closing_cy": 0,
                        },
                    },
                },
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    note_22 = payload["notes"]["note_22"]
    assert note_22["change_in_inventory_cy"] == -200.0
    blocker_codes = {blocker["code"] for blocker in payload["validations"]["hard_blockers"]}
    assert "NOTE_22_SOURCE_INVENTORY_CHANGE_CONFLICT" in blocker_codes
    assert "NOTE_22_INVENTORY_CHANGE_RECONCILIATION_FAILED" not in blocker_codes


def test_note_21_material_purchase_ledgers_require_consumption_schedule() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_note_schedule_engagement(session)
    ingestion_id = session.scalar(
        select(RawIngestion.ingestion_id).where(
            RawIngestion.tenant_id == tenant_id,
            RawIngestion.engagement_id == engagement_id,
        )
    )
    assert ingestion_id is not None
    ledger = NormalizedLedger(
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion_id,
        ledger_name="Raw Material Purchases",
        source_parent_group="Raw Material Purchases",
        source_account_type=None,
        closing_balance=Decimal("-5000.00"),
    )
    session.add(ledger)
    session.flush()
    session.add(
        LedgerClassification(
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            ledger_id=ledger.ledger_id,
            ledger_name=ledger.ledger_name,
            icai_note="NOTE_21_OR_26_PURCHASES_REVIEW",
            icai_subclassification=None,
            confidence=ClassificationConfidence.HIGH,
            classification_source=ClassificationSource.USER_MANUAL,
            confirmed=True,
            requires_review=False,
            reason="Raw material purchase classification.",
            closing_balance=ledger.closing_balance,
            balance_nature="debit",
        )
    )
    session.commit()
    access_token = create_access_token(user)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).get(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            params={"tenant_id": str(tenant_id)},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    note_21 = payload["notes"]["note_21"]
    assert note_21["material_purchase_source_totals"]["raw_material"] == 5000.0
    assert note_21["purchases_of_stock_in_trade"]["categories"]["raw_material"] == 0.0
    assert "raw_material_consumption" in note_21["missing_manual_fields"]
    blocker_codes = {blocker["code"] for blocker in payload["validations"]["hard_blockers"]}
    final_blocker_codes = {blocker["code"] for blocker in payload["export"]["final_blockers"]}
    assert "NOTE_21_RAW_MATERIAL_CONSUMPTION_REQUIRED" in final_blocker_codes
    assert "NOTE_21_PURCHASES_RECONCILIATION_FAILED" in blocker_codes


def test_note_2_contextual_accounting_policies_are_required_when_notes_exist() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_note_schedule_engagement(session)
    access_token = create_access_token(user)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "note_2": {
                    "basis_of_preparation": (
                        "Prepared on historical cost basis in accordance with ICAI guidance."
                    )
                },
                "schedules": {
                    "note_24": {
                        "finance_costs": [
                            {
                                "description": "Finance lease interest",
                                "category": "finance_lease_interest",
                                "amount_cy": 1,
                            },
                            {
                                "description": "Foreign exchange finance cost",
                                "category": "foreign_exchange_finance_cost",
                                "amount_cy": 1,
                            },
                        ]
                    },
                    "note_28": {
                        "related_party_details": {
                            "applicable": True,
                            "parties": [{"name": "Ram Kumar", "relationship": "Proprietor"}],
                            "transactions": [
                                {
                                    "party_name": "Ram Kumar",
                                    "nature": "Capital introduced",
                                    "amount_cy": 100000,
                                }
                            ],
                        }
                    },
                },
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    blocker_codes = {blocker["code"] for blocker in response.json()["export"]["final_blockers"]}
    assert "NOTE_2_REVENUE_RECOGNITION_POLICY_REQUIRED" in blocker_codes
    assert "NOTE_2_USE_OF_ESTIMATES_POLICY_REQUIRED" in blocker_codes
    assert "NOTE_2_INVENTORY_POLICY_REQUIRED" in blocker_codes
    assert "NOTE_2_PPE_POLICY_REQUIRED" in blocker_codes
    assert "NOTE_2_DEPRECIATION_POLICY_REQUIRED" in blocker_codes
    assert "NOTE_2_INVESTMENTS_POLICY_REQUIRED" in blocker_codes
    assert "NOTE_2_EMPLOYEE_BENEFITS_POLICY_REQUIRED" in blocker_codes
    assert "NOTE_2_BORROWING_COSTS_POLICY_REQUIRED" in blocker_codes
    assert "NOTE_2_FOREIGN_CURRENCY_POLICY_REQUIRED" in blocker_codes
    assert "NOTE_2_TAX_POLICY_REQUIRED" in blocker_codes
    assert "NOTE_2_PROVISIONS_POLICY_REQUIRED" in blocker_codes
    assert "NOTE_2_RELATED_PARTY_POLICY_REQUIRED" in blocker_codes
    assert "NOTE_2_LEASES_POLICY_REQUIRED" in blocker_codes


def test_note_11_and_note_25_depreciation_charge_must_agree() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_note_schedule_engagement(session)
    access_token = create_access_token(user)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "schedules": {
                    "note_11": {
                        "tangible_assets": {
                            "plant_and_equipment": {
                                "gross_block_opening_cy": 118000,
                                "gross_block_additions_cy": 0,
                                "gross_block_deductions_cy": 0,
                                "depn_opening_cy": 10000,
                                "depn_charge_cy": 8000,
                                "depn_deductions_cy": 0,
                            }
                        }
                    },
                },
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    blocker_codes = {blocker["code"] for blocker in response.json()["export"]["final_blockers"]}
    assert "NOTE_11_PPE_RECONCILIATION_FAILED" not in blocker_codes
    assert "NOTE_25_DEPRECIATION_RECONCILIATION_FAILED" not in blocker_codes
    assert "NOTE_11_25_DEPRECIATION_LINKAGE_FAILED" in blocker_codes


def test_note_11_manual_ppe_schedule_must_match_source_asset_register() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_note_schedule_engagement(session)
    ingestion_id = session.scalar(
        select(RawIngestion.ingestion_id).where(
            RawIngestion.tenant_id == tenant_id,
            RawIngestion.engagement_id == engagement_id,
        )
    )
    assert ingestion_id is not None
    session.add(
        ZohoAssetReferenceRecord(
            ingestion_id=ingestion_id,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            asset_name="Plant Register Total",
            asset_number="FA-PLANT",
            purchase_price=Decimal("120000.00"),
            current_value=Decimal("90000.00"),
            purchase_date=date(2025, 4, 1),
            depreciation_type="SLM",
            asset_account_id="fixed-assets",
        )
    )
    session.commit()
    access_token = create_access_token(user)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "schedules": {
                    "note_11": {
                        "tangible_assets": {
                            "plant_and_equipment": {
                                "gross_block_opening_cy": 120000,
                                "gross_block_additions_cy": 0,
                                "gross_block_deductions_cy": 0,
                                "depn_opening_cy": 10000,
                                "depn_charge_cy": 10000,
                                "depn_deductions_cy": 0,
                            }
                        }
                    },
                },
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    note_11 = payload["notes"]["note_11"]
    assert note_11["source_asset_count"] == 1
    assert note_11["source_assets"][0]["asset_name"] == "Plant Register Total"
    blocker_codes = {blocker["code"] for blocker in payload["validations"]["hard_blockers"]}
    assert "NOTE_11_SOURCE_ASSET_REGISTER_CONFLICT" in blocker_codes
    assert "NOTE_11_PPE_RECONCILIATION_FAILED" not in blocker_codes


def test_note_16_manual_ageing_must_agree_with_source_bills_when_present() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_note_schedule_engagement(session)
    access_token = create_access_token(user)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "schedules": {
                    "note_16": {
                        "ageing": {
                            "not_due_over_six_months": {
                                "secured_considered_good": 0,
                                "unsecured_considered_good": 3300,
                                "doubtful": 0,
                            },
                            "over_six_months": {
                                "secured_considered_good": 0,
                                "unsecured_considered_good": 0,
                                "doubtful": 0,
                            },
                        },
                    },
                },
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    blocker_codes = {blocker["code"] for blocker in response.json()["validations"]["hard_blockers"]}
    assert "NOTE_16_RECEIVABLES_RECONCILIATION_FAILED" not in blocker_codes
    assert "NOTE_16_SOURCE_AGEING_CONFLICT" in blocker_codes


def test_note_26_material_threshold_items_require_disclosure_particulars() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_note_schedule_engagement(session)
    access_token = create_access_token(user)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        missing_response = client.get(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            params={"tenant_id": str(tenant_id)},
        )
        completed_response = client.put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "schedules": {
                    "note_26": {
                        "threshold_disclosures": [
                            {
                                "ledger_name": "Audit Fees",
                                "particulars": (
                                    "Audit fees exceed the separate disclosure threshold."
                                ),
                                "amount_cy": 150000,
                            }
                        ],
                    },
                },
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert missing_response.status_code == 200
    missing_fields = missing_response.json()["notes"]["note_26"]["missing_manual_fields"]
    assert "threshold_disclosures.Audit Fees" in missing_fields
    assert completed_response.status_code == 200
    note_26 = completed_response.json()["notes"]["note_26"]
    assert note_26["threshold_disclosures"][0]["ledger_name"] == "Audit Fees"
    assert "threshold_disclosures.Audit Fees" not in note_26["missing_manual_fields"]


def test_note_26_generic_manual_field_builds_threshold_disclosure() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_note_schedule_engagement(session)
    access_token = create_access_token(user)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "schedules": {
                    "note_26": {
                        "manual_fields": {
                            "threshold_disclosures.Audit Fees": (
                                "Audit fees exceed the separate disclosure threshold."
                            )
                        }
                    }
                },
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    note_26 = response.json()["notes"]["note_26"]
    assert note_26["threshold_disclosures"] == [
        {
            "ledger_name": "Audit Fees",
            "particulars": "Audit fees exceed the separate disclosure threshold.",
            "amount_cy": 150000.0,
        }
    ]
    assert "threshold_disclosures.Audit Fees" not in note_26["missing_manual_fields"]


def test_note_9_requires_complete_msmed_details_when_msme_amounts_are_due() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_note_schedule_engagement(session)
    access_token = create_access_token(user)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "schedules": {
                    "note_9": {
                        "msmed_details": {
                            "no_amounts_due": False,
                            "principal_outstanding": 12000,
                        }
                    }
                },
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    blocker_codes = {blocker["code"] for blocker in response.json()["export"]["final_blockers"]}
    assert "NOTE_9_MSMED_DETAILS_REQUIRED" in blocker_codes
    note_9 = response.json()["notes"]["note_9"]
    assert note_9["msmed_details"]["principal_outstanding"] == 12000.0
    assert "interest_outstanding" in note_9["missing_manual_fields"]


def test_note_9_manual_msme_split_overrides_source_suggestion() -> None:
    # Imported bills suggest MSME 12000 / other 13000, but the MSME flag is only
    # a suggestion: the user-confirmed split wins as long as the combined total
    # still agrees with the bill-wise payable evidence (25000).
    session = _session()
    tenant_id, user, engagement_id = _seed_note_schedule_engagement(session)
    access_token = create_access_token(user)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "schedules": {
                    "note_9": {
                        "trade_payables": {
                            "msme_total_cy": 13000,
                            "other_creditors_total_cy": 12000,
                        },
                        "msmed_details": {"no_amounts_due": True},
                    }
                },
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    note_9 = payload["notes"]["note_9"]
    assert note_9["trade_payables"]["msme_total_cy"] == 13000.0
    assert note_9["trade_payables"]["other_creditors_total_cy"] == 12000.0
    assert note_9["trade_payables"]["source_bill_count"] == 2
    blocker_codes = {blocker["code"] for blocker in payload["validations"]["hard_blockers"]}
    assert "NOTE_9_SOURCE_PAYABLES_CONFLICT" not in blocker_codes
    assert "NOTE_9_TRADE_PAYABLES_RECONCILIATION_FAILED" not in blocker_codes


def test_note_9_manual_trade_payables_total_must_match_source_bills() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_note_schedule_engagement(session)
    access_token = create_access_token(user)
    reviewer = User(
        user_id=uuid4(),
        tenant_id=tenant_id,
        email="note9-reviewer@example.test",
        name="Reviewer",
        role="reviewer",
    )
    session.add(reviewer)
    engagement = session.get(Engagement, engagement_id)
    assert engagement is not None
    engagement.assigned_reviewer_id = reviewer.user_id
    session.commit()
    reviewer_token = create_access_token(reviewer)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "schedules": {
                    "note_9": {
                        "trade_payables": {
                            "msme_total_cy": 13000,
                            "other_creditors_total_cy": 13000,
                        },
                        "msmed_details": {"no_amounts_due": True},
                    }
                },
            },
        )
        override_response = TestClient(app).post(
            f"/engine/engagements/{engagement_id}/validations/"
            "NOTE_9_SOURCE_PAYABLES_CONFLICT/override",
            headers={"Authorization": f"Bearer {reviewer_token}"},
            json={
                "tenant_id": str(tenant_id),
                "reason": "Trying to bypass source-detail contradiction.",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    note_9 = payload["notes"]["note_9"]
    assert note_9["trade_payables"]["msme_total_cy"] == 13000.0
    assert note_9["trade_payables"]["source_bill_count"] == 2
    assert note_9["trade_payables"]["source_bills"][0]["party_name"] == "MSME Supplier"
    blocker_codes = {blocker["code"] for blocker in payload["validations"]["hard_blockers"]}
    assert "NOTE_9_SOURCE_PAYABLES_CONFLICT" in blocker_codes
    assert override_response.status_code == 422
    assert "cannot be overridden" in override_response.json()["detail"]


def test_disclosure_notes_require_structured_rows_when_marked_applicable() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_note_schedule_engagement(session)
    access_token = create_access_token(user)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "is_msme": False,
                "as18_as28_exempt": False,
                "schedules": {
                    "note_27": {"contingent_liabilities_details": {"applicable": True}},
                    "note_28": {"related_party_details": {"applicable": True}},
                    "note_29": {"events_after_reporting_period": {"applicable": True}},
                    "note_30": {"segment_information": {"applicable": True}},
                },
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    assert payload["applicability"]["note_27"] is True
    assert payload["applicability"]["note_28"] is True
    assert payload["applicability"]["note_29"] is True
    assert payload["applicability"]["note_30"] is True
    blocker_codes = {blocker["code"] for blocker in payload["export"]["final_blockers"]}
    assert "NOTE_27_CONTINGENCIES_REQUIRED" in blocker_codes
    assert "NOTE_28_RELATED_PARTIES_REQUIRED" in blocker_codes
    assert "NOTE_28_RELATED_PARTY_TRANSACTIONS_REQUIRED" in blocker_codes
    assert "NOTE_29_EVENTS_REQUIRED" in blocker_codes
    assert "NOTE_30_SEGMENT_INFORMATION_REQUIRED" in blocker_codes


def test_disclosure_note_rows_require_descriptive_fields() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_note_schedule_engagement(session)
    access_token = create_access_token(user)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "is_msme": False,
                "as18_as28_exempt": False,
                "note_2": {
                    "related_party_policy": "Related party disclosures are made as required."
                },
                "schedules": {
                    "note_27": {
                        "contingent_liabilities_details": {
                            "applicable": True,
                            "claims_not_acknowledged": [{"description": "", "amount_cy": 25000}],
                        }
                    },
                    "note_28": {
                        "related_party_details": {
                            "applicable": True,
                            "parties": [{"name": "", "relationship": "Proprietor"}],
                            "transactions": [
                                {
                                    "party_name": "Ram Kumar",
                                    "nature": "",
                                    "amount_cy": 100000,
                                }
                            ],
                        }
                    },
                    "note_29": {
                        "events_after_reporting_period": {
                            "applicable": True,
                            "non_adjusting_events": [
                                {"description": "", "financial_effect": "Disclosed only"}
                            ],
                        }
                    },
                    "note_30": {
                        "segment_information": {
                            "applicable": True,
                            "primary_basis": "",
                            "segments": [
                                {
                                    "name": "",
                                    "revenue_cy": 250000,
                                    "result_cy": 35000,
                                    "assets_cy": 500000,
                                    "liabilities_cy": 125000,
                                }
                            ],
                        }
                    },
                },
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    blocker_codes = {blocker["code"] for blocker in response.json()["validations"]["hard_blockers"]}
    assert "NOTE_27_CLAIMS_NOT_ACKNOWLEDGED_ROW_INCOMPLETE" in blocker_codes
    assert "NOTE_28_RELATED_PARTY_ROW_INCOMPLETE" in blocker_codes
    assert "NOTE_28_TRANSACTION_ROW_INCOMPLETE" in blocker_codes
    assert "NOTE_29_EVENT_ROW_INCOMPLETE" in blocker_codes
    assert "NOTE_30_PRIMARY_BASIS_REQUIRED" in blocker_codes
    assert "NOTE_30_SEGMENT_ROW_INCOMPLETE" in blocker_codes


def test_completed_disclosure_note_payloads_clear_related_blockers() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_note_schedule_engagement(session)
    access_token = create_access_token(user)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "is_msme": False,
                "as18_as28_exempt": False,
                "schedules": {
                    "note_27": {
                        "contingent_liabilities_details": {
                            "applicable": True,
                            "claims_not_acknowledged": [
                                {"description": "Tax demand disputed", "amount_cy": 25000}
                            ],
                            "capital_commitments": [
                                {"description": "Machinery order", "amount_cy": 50000}
                            ],
                        }
                    },
                    "note_28": {
                        "related_party_details": {
                            "applicable": True,
                            "parties": [{"name": "Ram Kumar", "relationship": "Proprietor"}],
                            "transactions": [
                                {
                                    "party_name": "Ram Kumar",
                                    "nature": "Capital introduced",
                                    "amount_cy": 100000,
                                }
                            ],
                            "outstanding_balances": [
                                {"description": "Capital balance", "amount_cy": 50000}
                            ],
                        }
                    },
                    "note_29": {
                        "events_after_reporting_period": {
                            "applicable": True,
                            "non_adjusting_events": [
                                {
                                    "description": "New branch opened after year end",
                                    "financial_effect": "Disclosed only",
                                }
                            ],
                        }
                    },
                    "note_30": {
                        "segment_information": {
                            "applicable": True,
                            "primary_basis": "business",
                            "segments": [
                                {
                                    "name": "Trading",
                                    "revenue_cy": 250000,
                                    "result_cy": 35000,
                                    "assets_cy": 500000,
                                    "liabilities_cy": 125000,
                                }
                            ],
                        }
                    },
                },
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    blocker_codes = {blocker["code"] for blocker in payload["validations"]["hard_blockers"]}
    assert "NOTE_27_CONTINGENCIES_REQUIRED" not in blocker_codes
    assert "NOTE_28_RELATED_PARTIES_REQUIRED" not in blocker_codes
    assert "NOTE_28_RELATED_PARTY_TRANSACTIONS_REQUIRED" not in blocker_codes
    assert "NOTE_29_EVENTS_REQUIRED" not in blocker_codes
    assert "NOTE_30_SEGMENT_INFORMATION_REQUIRED" not in blocker_codes
    assert (
        payload["notes"]["note_27"]["contingent_liabilities_details"]["claims_not_acknowledged"][0][
            "amount_cy"
        ]
        == 25000.0
    )
    assert payload["notes"]["note_28"]["related_party_details"]["parties"][0]["name"] == "Ram Kumar"
    assert (
        payload["notes"]["note_29"]["events_after_reporting_period"]["non_adjusting_events"][0][
            "description"
        ]
        == "New branch opened after year end"
    )
    assert payload["notes"]["note_30"]["segment_information"]["segments"][0]["name"] == "Trading"


def test_disclosure_exemptions_require_documented_basis() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_note_schedule_engagement(session)
    access_token = create_access_token(user)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "is_msme": True,
                "as18_as28_exempt": True,
                "schedules": {
                    "note_28": {
                        "related_party_details": {
                            "applicable": True,
                            "as18_exempt": True,
                        }
                    },
                    "note_30": {
                        "segment_information": {
                            "applicable": True,
                            "as17_exempt": True,
                        }
                    },
                },
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    blocker_codes = {blocker["code"] for blocker in response.json()["validations"]["hard_blockers"]}
    assert "NOTE_28_AS18_EXEMPTION_BASIS_REQUIRED" in blocker_codes
    assert "NOTE_30_AS17_EXEMPTION_BASIS_REQUIRED" in blocker_codes


def test_disclosure_exemptions_with_basis_clear_required_row_blockers() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_note_schedule_engagement(session)
    access_token = create_access_token(user)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "is_msme": True,
                "as18_as28_exempt": True,
                "schedules": {
                    "note_28": {
                        "related_party_details": {
                            "applicable": True,
                            "as18_exempt": True,
                            "as18_exemption_basis": (
                                "Entity qualifies for the MSME AS 18 exemption."
                            ),
                        }
                    },
                    "note_30": {
                        "segment_information": {
                            "applicable": True,
                            "as17_exempt": True,
                            "as17_exemption_basis": (
                                "Entity has no reportable segment under AS 17."
                            ),
                        }
                    },
                },
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    blocker_codes = {blocker["code"] for blocker in payload["validations"]["hard_blockers"]}
    assert "NOTE_28_AS18_EXEMPTION_BASIS_REQUIRED" not in blocker_codes
    assert "NOTE_30_AS17_EXEMPTION_BASIS_REQUIRED" not in blocker_codes
    assert "NOTE_28_RELATED_PARTIES_REQUIRED" not in blocker_codes
    assert "NOTE_28_RELATED_PARTY_TRANSACTIONS_REQUIRED" not in blocker_codes
    assert "NOTE_30_SEGMENT_INFORMATION_REQUIRED" not in blocker_codes
    assert (
        payload["notes"]["note_28"]["related_party_details"]["as18_exemption_basis"]
        == "Entity qualifies for the MSME AS 18 exemption."
    )
    assert (
        payload["notes"]["note_30"]["segment_information"]["as17_exemption_basis"]
        == "Entity has no reportable segment under AS 17."
    )


def test_note_5_structured_borrowings_require_terms_and_reconciliation() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_note_schedule_engagement(session)
    access_token = create_access_token(user)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "schedules": {
                    "note_5": {
                        "borrowings": [
                            {
                                "lender_name": "State Bank Term Loan",
                                "classification": "long_term",
                                "security_status": "secured",
                                "amount_cy": 70000,
                                "repayment_terms": "",
                            }
                        ]
                    }
                },
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    note_5 = response.json()["notes"]["note_5"]
    assert note_5["long_term_total_cy"] == 70000.0
    assert note_5["short_term_total_cy"] == 0.0
    blocker_codes = {blocker["code"] for blocker in response.json()["validations"]["hard_blockers"]}
    assert "NOTE_5_SECURITY_TERMS_REQUIRED" in blocker_codes
    assert "NOTE_5_REPAYMENT_TERMS_REQUIRED" in blocker_codes
    assert "NOTE_5_BORROWING_RECONCILIATION_FAILED" in blocker_codes


def test_pending_classification_review_is_included_in_draft_statement_notes() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_note_schedule_engagement(session)
    ingestion = RawIngestion(
        ingestion_id=uuid4(),
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        source_channel=SourceChannel.TALLY_XML,
        status="VALIDATED",
        file_name="trial-balance.xml",
        object_key="raw/trial-balance.xml",
        sha256_hex="0" * 64,
        byte_size=128,
        imported_by=user.user_id,
    )
    ledger = NormalizedLedger(
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion.ingestion_id,
        ledger_name="Salary expense",
        source_parent_group="Direct Expenses",
        source_account_type=None,
        opening_balance=Decimal("0.00"),
        closing_balance=Decimal("-25000.00"),
    )
    session.add_all([ingestion, ledger])
    session.flush()
    session.add(
        LedgerClassification(
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            ledger_id=ledger.ledger_id,
            ledger_name=ledger.ledger_name,
            icai_note="NOTE_23_EMPLOYEE_BENEFITS",
            icai_subclassification=None,
            confidence=ClassificationConfidence.MEDIUM,
            classification_source=ClassificationSource.KEYWORD,
            confirmed=False,
            requires_review=True,
            reason="Mapped from ledger-name keyword fallback; user review is required.",
            closing_balance=ledger.closing_balance,
            balance_nature="debit",
        )
    )
    session.commit()
    access_token = create_access_token(user)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            json={"tenant_id": str(tenant_id)},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    note_23_rows = payload["notes"]["note_23"]["rows"]
    assert "Salary expense" in {row["ledger_name"] for row in note_23_rows}
    assert payload["notes"]["note_23"]["total_cy"] == -31000.0
    blocker_codes = {blocker["code"] for blocker in payload["validations"]["hard_blockers"]}
    assert "CLASSIFICATION_REVIEW_PENDING" not in blocker_codes
    final_blocker_codes = {blocker["code"] for blocker in payload["export"]["final_blockers"]}
    assert "CLASSIFICATION_REVIEW_PENDING" in final_blocker_codes


def test_note_5_structured_borrowings_clear_manual_field_blockers_when_reconciled() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_note_schedule_engagement(session)
    access_token = create_access_token(user)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "schedules": {
                    "note_5": {
                        "borrowings": [
                            {
                                "lender_name": "State Bank Term Loan",
                                "classification": "long_term",
                                "security_status": "secured",
                                "borrowing_kind": "term_loan",
                                "lender_type": "banks",
                                "amount_cy": 75000,
                                "security_terms": "Secured by hypothecation of machinery.",
                                "repayment_terms": "Repayable in 36 monthly instalments.",
                                "guaranteed_by_owners_amount": 75000,
                            }
                        ]
                    }
                },
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    note_5 = response.json()["notes"]["note_5"]
    assert note_5["borrowings"][0]["lender_name"] == "State Bank Term Loan"
    assert note_5["borrowings"][0]["borrowing_kind"] == "term_loan"
    assert note_5["borrowings"][0]["lender_type"] == "banks"
    assert note_5["long_term_total_cy"] == 75000.0
    blocker_codes = {blocker["code"] for blocker in response.json()["validations"]["hard_blockers"]}
    assert "NOTE_5_SECURITY_TERMS_REQUIRED" not in blocker_codes
    assert "NOTE_5_REPAYMENT_TERMS_REQUIRED" not in blocker_codes
    assert "NOTE_5_BORROWING_RECONCILIATION_FAILED" not in blocker_codes


def test_structured_financial_schedule_rows_require_identifiers() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_note_schedule_engagement(session)
    access_token = create_access_token(user)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "schedules": {
                    "note_3": {
                        "note_3a": {
                            "partners": [
                                {
                                    "name": "",
                                    "profit_share_pct": 100,
                                    "closing_balance": 50000,
                                }
                            ],
                            "total_closing_cy": 50000,
                        }
                    },
                    "note_5": {
                        "borrowings": [
                            {
                                "lender_name": "",
                                "classification": "long_term",
                                "security_status": "unsecured",
                                "borrowing_kind": "term_loan",
                                "lender_type": "banks",
                                "amount_cy": 75000,
                                "repayment_terms": "Repayable in 36 monthly instalments.",
                            }
                        ]
                    },
                    "note_12": {
                        "investments": [
                            {
                                "description": "",
                                "section": "non_current",
                                "category": "mutual_funds",
                                "quotation": "unquoted",
                                "book_value_cy": 8000,
                            }
                        ]
                    },
                    "note_13": {
                        "loans_and_advances": [
                            {
                                "description": "",
                                "bucket": "short_term_unsecured",
                                "category": "advance_tax_tds",
                                "amount_cy": 4000,
                            }
                        ]
                    },
                },
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    blocker_codes = {blocker["code"] for blocker in response.json()["validations"]["hard_blockers"]}
    assert "NOTE_3_OWNER_NAME_REQUIRED" in blocker_codes
    assert "NOTE_5_LENDER_NAME_REQUIRED" in blocker_codes
    assert "NOTE_12_INVESTMENT_DESCRIPTION_REQUIRED" in blocker_codes
    assert "NOTE_13_LOAN_ADVANCE_DESCRIPTION_REQUIRED" in blocker_codes
    assert "NOTE_3_CLOSING_RECONCILIATION_FAILED" not in blocker_codes
    assert "NOTE_5_BORROWING_RECONCILIATION_FAILED" not in blocker_codes
    assert "NOTE_12_INVESTMENT_RECONCILIATION_FAILED" not in blocker_codes


def test_generic_manual_note_rows_require_descriptions() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_note_schedule_engagement(session)
    access_token = create_access_token(user)

    def override_session() -> Iterator[Session]:
        yield session

    blank_row = {"description": "", "category": "others", "amount_cy": 1}
    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "schedules": {
                    "note_4": {"reserves": [blank_row]},
                    "note_7": {"other_long_term_liabilities": [blank_row]},
                    "note_10": {"other_payables": [blank_row]},
                    "note_14": {"other_non_current_assets": [blank_row]},
                    "note_18": {"other_current_assets": [blank_row]},
                    "note_19": {"revenue_lines": [blank_row]},
                    "note_20": {"other_income": [blank_row]},
                    "note_21": {"purchase_lines": [blank_row]},
                    "note_23": {"employee_benefits": [blank_row]},
                    "note_24": {"finance_costs": [blank_row]},
                    "note_25": {"depreciation_amortization": [blank_row]},
                    "note_26": {"other_expenses": [blank_row]},
                },
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    blocker_codes = {blocker["code"] for blocker in response.json()["validations"]["hard_blockers"]}
    assert {
        "NOTE_4_MANUAL_ROW_DESCRIPTION_REQUIRED",
        "NOTE_7_MANUAL_ROW_DESCRIPTION_REQUIRED",
        "NOTE_10_MANUAL_ROW_DESCRIPTION_REQUIRED",
        "NOTE_14_MANUAL_ROW_DESCRIPTION_REQUIRED",
        "NOTE_18_MANUAL_ROW_DESCRIPTION_REQUIRED",
        "NOTE_19_MANUAL_ROW_DESCRIPTION_REQUIRED",
        "NOTE_20_MANUAL_ROW_DESCRIPTION_REQUIRED",
        "NOTE_21_MANUAL_ROW_DESCRIPTION_REQUIRED",
        "NOTE_23_MANUAL_ROW_DESCRIPTION_REQUIRED",
        "NOTE_24_MANUAL_ROW_DESCRIPTION_REQUIRED",
        "NOTE_25_MANUAL_ROW_DESCRIPTION_REQUIRED",
        "NOTE_26_MANUAL_ROW_DESCRIPTION_REQUIRED",
    } <= blocker_codes


def test_manual_current_non_current_buckets_are_required_for_split_notes() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_note_schedule_engagement(session)
    access_token = create_access_token(user)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "schedules": {
                    "note_8": {
                        "provisions": [
                            {
                                "category": "others",
                                "amount_cy": 0,
                            }
                        ]
                    },
                    "note_12": {
                        "investments": [
                            {
                                "description": "Mutual Fund Units",
                                "category": "mutual_funds",
                                "quotation": "unquoted",
                                "book_value_cy": 8000,
                            }
                        ]
                    },
                    "note_13": {
                        "loans_and_advances": [
                            {
                                "category": "others",
                                "amount_cy": 0,
                            }
                        ]
                    },
                },
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    blocker_codes = {blocker["code"] for blocker in response.json()["validations"]["hard_blockers"]}
    assert "NOTE_8_PROVISION_BUCKET_REQUIRED" in blocker_codes
    assert "NOTE_12_INVESTMENT_SECTION_REQUIRED" in blocker_codes
    assert "NOTE_13_LOAN_ADVANCE_BUCKET_REQUIRED" in blocker_codes
    assert "NOTE_8_PROVISIONS_RECONCILIATION_FAILED" not in blocker_codes
    assert "NOTE_12_INVESTMENT_RECONCILIATION_FAILED" not in blocker_codes
    assert "NOTE_13_RECONCILIATION_FAILED" not in blocker_codes


def test_note_11_ppe_schedule_must_reconcile_to_classified_fixed_assets() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_note_schedule_engagement(session)
    access_token = create_access_token(user)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "schedules": {
                    "note_11": {
                        "tangible_assets": {
                            "plant_and_equipment": {
                                "gross_block_opening_cy": 80000,
                                "gross_block_additions_cy": 0,
                                "gross_block_deductions_cy": 0,
                                "depn_opening_cy": 10000,
                                "depn_charge_cy": 10000,
                                "depn_deductions_cy": 0,
                            }
                        },
                        "intangible_assets": {
                            "computer_software": {
                                "gross_block_opening_cy": 10000,
                                "gross_block_additions_cy": 5000,
                                "gross_block_deductions_cy": 0,
                                "depn_opening_cy": 1000,
                                "depn_charge_cy": 500,
                                "depn_deductions_cy": 0,
                            }
                        },
                        "cwip": {
                            "opening_cy": 1000,
                            "additions_cy": 500,
                            "capitalized_cy": 250,
                        },
                        "intangible_assets_under_development": {
                            "opening_cy": 2000,
                            "additions_cy": 700,
                            "capitalized_cy": 300,
                        },
                    }
                },
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    note_11 = response.json()["notes"]["note_11"]
    assert note_11["tangible_assets"]["total"]["net_block_cy"] == 60000.0
    assert note_11["intangible_assets"]["total"]["net_block_cy"] == 13500.0
    assert note_11["cwip"]["closing_cy"] == 1250.0
    assert note_11["intangible_assets_under_development"]["closing_cy"] == 2400.0
    blocker_codes = {blocker["code"] for blocker in response.json()["validations"]["hard_blockers"]}
    assert "NOTE_11_PPE_RECONCILIATION_FAILED" in blocker_codes


def test_note_3_partner_capital_schedule_requires_profit_share_and_reconciliation() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_note_schedule_engagement(session)
    access_token = create_access_token(user)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "schedules": {
                    "note_3": {
                        "note_3a": {
                            "partners": [
                                {
                                    "name": "Ram Kumar",
                                    "profit_share_pct": 60,
                                    "closing_balance": 25000,
                                },
                                {
                                    "name": "Shyam Kumar",
                                    "profit_share_pct": 30,
                                    "closing_balance": 10000,
                                },
                            ],
                            "total_closing_cy": 35000,
                        }
                    }
                },
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    note_3 = response.json()["notes"]["note_3"]
    assert note_3["note_3a"]["partners"][0]["name"] == "Ram Kumar"
    blocker_codes = {blocker["code"] for blocker in response.json()["validations"]["hard_blockers"]}
    assert "NOTE_3_PROFIT_SHARE_TOTAL_INVALID" in blocker_codes
    assert "NOTE_3_CLOSING_RECONCILIATION_FAILED" in blocker_codes


def _seed_note_schedule_engagement(session: Session) -> tuple[UUID, User, UUID]:
    tenant_id = uuid4()
    user_id = uuid4()
    entity_id = uuid4()
    engagement_id = uuid4()
    ingestion_id = uuid4()
    session.add(Tenant(tenant_id=tenant_id, firm_name="NCE Test Firm"))
    user = User(
        user_id=user_id,
        tenant_id=tenant_id,
        email="ca-note@example.test",
        name="CA Note",
        role="firm_admin",
    )
    session.add(user)
    session.add(
        ClientEntity(
            entity_id=entity_id,
            tenant_id=tenant_id,
            name="M/s Note Traders",
            constitution="PROPRIETORSHIP",
            nature_of_business="Trading",
        )
    )
    session.add(
        Engagement(
            engagement_id=engagement_id,
            tenant_id=tenant_id,
            entity_id=entity_id,
            period_start=date(2025, 4, 1),
            period_end=date(2026, 3, 31),
            created_by=user_id,
        )
    )
    session.add(
        RawIngestion(
            ingestion_id=ingestion_id,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            source_channel=SourceChannel.TALLY_XML,
            status="VALIDATED",
            file_name="trial-balance.xml",
            object_key="raw/trial-balance.xml",
            sha256_hex="2" * 64,
            byte_size=256,
            imported_by=user_id,
        )
    )
    rows = [
        ("Capital Account", "NOTE_3A_CAPITAL", Decimal("50000.00")),
        ("General Reserve", "NOTE_4_RESERVES", Decimal("12000.00")),
        ("Secured Term Loan", "NOTE_5_LT_BORROWINGS", Decimal("75000.00")),
        ("Deferred Tax Liability", "NOTE_6_DEFERRED_TAX", Decimal("3000.00")),
        ("Customer Advance Long Term", "NOTE_7_OTHER_LONG_TERM_LIABILITIES", Decimal("5000.00")),
        ("Provision for Income Tax", "NOTE_8_PROVISIONS", Decimal("3000.00")),
        ("Long Term Provision for Gratuity", "NOTE_8_PROVISIONS", Decimal("4000.00")),
        ("Trade Creditors", "NOTE_9_TRADE_PAYABLES", Decimal("25000.00")),
        ("Plant and Machinery", "NOTE_11_PPE", Decimal("-100000.00")),
        ("Unquoted Mutual Fund Investment", "NOTE_12_INVESTMENTS", Decimal("-8000.00")),
        ("GST Payable", "NOTE_10_OTHER_CURRENT_LIABILITIES", Decimal("3000.00")),
        (
            "Current Maturity of Term Loan",
            "NOTE_10_OTHER_CURRENT_LIABILITIES",
            Decimal("4000.00"),
        ),
        ("Advance Tax", "NOTE_13_LOANS_ADVANCES", Decimal("-2500.00")),
        ("GST Input Credit", "NOTE_13_LOANS_ADVANCES", Decimal("-1500.00")),
        ("Security Deposit", "NOTE_14_OTHER_NON_CURRENT_ASSETS", Decimal("-2000.00")),
        ("Inventory", "NOTE_15_INVENTORIES", Decimal("-1200.00")),
        ("Trade Debtors", "NOTE_16_TRADE_RECEIVABLES", Decimal("-3300.00")),
        ("Interest Accrued But Not Due", "NOTE_18_OTHER_CURRENT_ASSETS", Decimal("-1000.00")),
        ("Revenue", "NOTE_19_REVENUE_FROM_OPERATIONS", Decimal("368900.00")),
        ("Interest Income", "NOTE_20_OTHER_INCOME", Decimal("500.00")),
        ("Purchases", "NOTE_21_OR_26_PURCHASES_REVIEW", Decimal("-10000.00")),
        ("Increase in Stock", "NOTE_22_CHANGES_IN_INVENTORIES", Decimal("-200.00")),
        ("Salary Expense", "NOTE_23_EMPLOYEE_BENEFITS", Decimal("-6000.00")),
        ("Bank Loan Interest", "NOTE_24_FINANCE_COSTS", Decimal("-1200.00")),
        (
            "Depreciation Expense",
            "NOTE_25_DEPRECIATION_AND_AMORTIZATION",
            Decimal("-10000.00"),
        ),
        ("Rent Expense", "NOTE_26_OTHER_EXPENSES", Decimal("-2500.00")),
        ("Audit Fees", "NOTE_26_OTHER_EXPENSES", Decimal("-150000.00")),
        ("Cash at Bank", "NOTE_17_CASH_AND_BANK", Decimal("-227000.00")),
    ]
    for ledger_name, icai_note, amount in rows:
        ledger = NormalizedLedger(
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            ingestion_id=ingestion_id,
            ledger_name=ledger_name,
            source_parent_group=None,
            source_account_type=None,
            opening_balance=None,
            closing_balance=amount,
        )
        session.add(ledger)
        session.flush()
        session.add(
            LedgerClassification(
                tenant_id=tenant_id,
                engagement_id=engagement_id,
                ledger_id=ledger.ledger_id,
                ledger_name=ledger.ledger_name,
                icai_note=icai_note,
                icai_subclassification=None,
                confidence=ClassificationConfidence.HIGH,
                classification_source=ClassificationSource.TALLY_GROUP,
                confirmed=True,
                requires_review=False,
                reason="Test classification.",
                closing_balance=ledger.closing_balance,
                balance_nature="credit" if ledger.closing_balance > 0 else "debit",
            )
        )
    session.add(
        StockSummaryRecord(
            ingestion_id=ingestion_id,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            item_name="Finished Goods - Trading",
            stock_group="Trading Stock",
            opening_qty=Decimal("10.00"),
            opening_value=Decimal("1000.00"),
            closing_qty=Decimal("12.00"),
            closing_value=Decimal("1200.00"),
        )
    )
    session.add_all(
        [
            BillOutstandingRecord(
                ingestion_id=ingestion_id,
                tenant_id=tenant_id,
                engagement_id=engagement_id,
                direction="RECEIVABLE",
                party_name="Alpha Customer",
                bill_number="A-1",
                outstanding_amount=Decimal("1800.00"),
                source_channel="TALLY_XML",
                ageing_days=120,
                ageing_bucket="LESS_THAN_OR_EQUAL_6_MONTHS",
            ),
            BillOutstandingRecord(
                ingestion_id=ingestion_id,
                tenant_id=tenant_id,
                engagement_id=engagement_id,
                direction="RECEIVABLE",
                party_name="Beta Customer",
                bill_number="B-1",
                outstanding_amount=Decimal("1500.00"),
                source_channel="TALLY_XML",
                ageing_days=220,
                ageing_bucket="MORE_THAN_6_MONTHS",
                is_doubtful=True,
            ),
            BillOutstandingRecord(
                ingestion_id=ingestion_id,
                tenant_id=tenant_id,
                engagement_id=engagement_id,
                direction="PAYABLE",
                party_name="MSME Supplier",
                bill_number="S-1",
                outstanding_amount=Decimal("12000.00"),
                source_channel="TALLY_XML",
                ageing_days=120,
                ageing_bucket="LESS_THAN_OR_EQUAL_6_MONTHS",
                is_msme=True,
            ),
            BillOutstandingRecord(
                ingestion_id=ingestion_id,
                tenant_id=tenant_id,
                engagement_id=engagement_id,
                direction="PAYABLE",
                party_name="Other Supplier",
                bill_number="S-2",
                outstanding_amount=Decimal("13000.00"),
                source_channel="TALLY_XML",
                ageing_days=220,
                ageing_bucket="MORE_THAN_6_MONTHS",
                is_msme=False,
            ),
        ]
    )
    session.commit()
    return tenant_id, user, engagement_id


def _session() -> Session:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()
