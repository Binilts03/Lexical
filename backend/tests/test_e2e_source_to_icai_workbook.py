from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, date, datetime
from io import BytesIO
from pathlib import Path
from uuid import UUID, uuid4
from zipfile import ZipFile

from openpyxl import load_workbook
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.application.classification_persistence import (
    apply_classification_override,
    approve_classification_mapping,
    classify_engagement_ledgers,
)
from app.application.connected_imports import persist_connected_zoho_import
from app.application.engagement_state import build_engagement_state, upsert_engagement_state
from app.application.export_generation import (
    _load_official_icai_template,
    generate_engagement_export,
)
from app.application.ingestion import (
    InMemoryObjectStorage,
    receive_tally_package_ingestion,
)
from app.application.ingestion_processing import process_raw_ingestion
from app.domain.imports.zoho import pull_zoho_import
from app.persistence.models import (
    Base,
    ClientEntity,
    Engagement,
    EngagementComplianceProfile,
    EngagementStateRecord,
    EngagementStatus,
    ExportFormat,
    ExportMode,
    GeneratedExport,
    Tenant,
    User,
)

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "e2e"


def test_tally_xml_package_processes_to_final_icai_xlsx_workbook() -> None:
    session = _session()
    tenant_id, user_id, engagement_id = _seed_engagement(session)
    storage = InMemoryObjectStorage()

    ingestion = receive_tally_package_ingestion(
        session,
        storage=storage,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        imported_by=user_id,
        files={
            "LEDGER_MASTER": (
                "tally-ledger-master.xml",
                _fixture_bytes("tally-ledger-master.xml"),
            ),
            "BILLS_RECEIVABLE": (
                "tally-bills-receivable.xml",
                _fixture_bytes("tally-bills-receivable.xml"),
            ),
            "BILLS_PAYABLE": (
                "tally-bills-payable.xml",
                _fixture_bytes("tally-bills-payable.xml"),
            ),
            "STOCK_SUMMARY": (
                "tally-stock-summary.xml",
                _fixture_bytes("tally-stock-summary.xml"),
            ),
        },
    )
    process_raw_ingestion(
        session,
        storage=storage,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion.ingestion_id,
    )
    classification_summary = classify_engagement_ledgers(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )
    assert {
        row.ledger_name: (row.icai_note, row.confirmed, row.requires_review)
        for row in classification_summary.classifications
    } == {
        "Capital Account": ("NOTE_3A_CAPITAL", True, False),
        "Cash in Hand": ("NOTE_17_CASH_AND_BANK", True, False),
        "Finished Goods": ("NOTE_15_INVENTORIES", True, False),
        "Trade Creditors": ("NOTE_9_TRADE_PAYABLES", True, False),
        "Trade Debtors": ("NOTE_16_TRADE_RECEIVABLES", True, False),
    }

    _complete_minimum_final_export_state(
        session,
        tenant_id=tenant_id,
        user_id=user_id,
        engagement_id=engagement_id,
        partner_name="Ram Kumar",
        source_label="Ordinary Tally XML package",
        msme_principal_outstanding=2500,
    )
    canonical_state = build_engagement_state(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )
    assert canonical_state["source_data"]["import_log"][0]["format"] == "TALLY_XML"
    assert "source_files" not in canonical_state["source_data"]["import_log"][0]
    assert canonical_state["source_data"]["trade_receivables_billwise"][0]["party_name"] == (
        "Alpha Customer"
    )
    assert canonical_state["source_data"]["stock_summary"][0]["item_name"] == "Finished Goods"
    assert canonical_state["source_data"]["trade_payables_billwise"][0]["is_msme"] is True
    assert canonical_state["notes"]["note_9"]["trade_payables"]["other_creditors_total_cy"] == (0.0)
    assert canonical_state["notes"]["note_9"]["trade_payables"]["msme_total_cy"] == 2500.0
    assert (
        canonical_state["notes"]["note_9"]["trade_payables"]["source_bills"][0]["party_name"]
        == "Beta Supplier"
    )

    export = generate_engagement_export(
        session,
        storage=storage,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        export_format=ExportFormat.XLSX,
        mode=ExportMode.FINAL,
        generated_by=user_id,
    )

    _assert_final_workbook(
        storage.objects[export.object_key],
        expected_partner="Ram Kumar",
        expected_note_9_msme=2500,
        expected_note_9_other_creditors=0,
        expected_note_9_msmed_principal=2500,
        expected_inventory_finished_goods=1200,
        expected_receivables_not_due_unsecured=1500,
        expected_cash_on_hand=99800,
    )
    assert len(export.sha256_hex) == 64
    assert len(export.canonical_state_sha256) == 64
    assert len(export.source_package_sha256) == 64
    assert session.scalar(select(GeneratedExport)).export_format == ExportFormat.XLSX
    assert session.get(Engagement, engagement_id).status == EngagementStatus.EXPORTED


def test_official_shape_tally_xml_package_produces_icai_xlsx_workbook() -> None:
    session = _session()
    tenant_id, user_id, engagement_id = _seed_engagement(session)
    storage = InMemoryObjectStorage()
    user_data = _fixture_json("tally-official-nce-full-user-data.json")

    ingestion = receive_tally_package_ingestion(
        session,
        storage=storage,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        imported_by=user_id,
        files={
            "LEDGER_MASTER": (
                "tally-official-nce-full-ledger-master.xml",
                _fixture_bytes("tally-official-nce-full-ledger-master.xml"),
            ),
            "BILLS_RECEIVABLE": (
                "tally-official-nce-full-bills-receivable.xml",
                _fixture_bytes("tally-official-nce-full-bills-receivable.xml"),
            ),
            "BILLS_PAYABLE": (
                "tally-official-nce-full-bills-payable.xml",
                _fixture_bytes("tally-official-nce-full-bills-payable.xml"),
            ),
            "STOCK_SUMMARY": (
                "tally-official-nce-full-stock-summary.xml",
                _fixture_bytes("tally-official-nce-full-stock-summary.xml"),
            ),
        },
    )
    process_raw_ingestion(
        session,
        storage=storage,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion.ingestion_id,
    )
    classification_summary = classify_engagement_ledgers(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )
    assert round(sum(row.closing_balance for row in classification_summary.classifications), 2) == 0
    assert {row.ledger_name for row in classification_summary.classifications} >= {
        "Capital Account",
        "Deferred Tax Liability",
        "Long-term Customer Advance",
        "Plant and Machinery",
        "Trade Debtors",
        "Trade Creditors",
        "Increase in Finished Goods",
        "Audit Fees",
    }

    _apply_fixture_review_actions(
        session,
        tenant_id=tenant_id,
        user_id=user_id,
        engagement_id=engagement_id,
        classification_summary=classification_summary,
        user_data=user_data,
    )
    _complete_official_tally_fixture_state(
        session,
        tenant_id=tenant_id,
        user_id=user_id,
        engagement_id=engagement_id,
        user_data=user_data,
    )

    canonical_state = build_engagement_state(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )
    blocker_codes = {blocker["code"] for blocker in canonical_state["validations"]["hard_blockers"]}
    print("\n===NOTE17===\n", canonical_state["notes"]["note_17"], "\n==========\n")
    assert blocker_codes == set()
    assert canonical_state["export"]["ready_for_final"] is True, canonical_state["export"][
        "final_blockers"
    ]
    assert canonical_state["source_data"]["import_log"][0]["format"] == "TALLY_XML"
    assert (
        canonical_state["source_data"]["trade_receivables_billwise"][0]["party_name"]
        == "Alpha Customer"
    )
    assert canonical_state["source_data"]["trade_payables_billwise"][0]["is_msme"] is True
    assert canonical_state["notes"]["note_5"]["long_term_total_cy"] == 70000.0
    assert canonical_state["notes"]["note_5"]["short_term_total_cy"] == 15000.0
    assert canonical_state["notes"]["note_6"]["net_deferred_tax_liability_cy"] == 2000.0
    assert canonical_state["notes"]["note_7"]["categories"]["advances_from_customers"] == 8000.0
    assert (
        canonical_state["notes"]["note_11"]["tangible_assets"]["total"]["net_block_cy"] == 80000.0
    )
    assert canonical_state["notes"]["note_22"]["change_in_inventory_cy"] == -200.0
    assert canonical_state["notes"]["note_26"]["auditors_remuneration"]["total_cy"] == 15000.0

    export = generate_engagement_export(
        session,
        storage=storage,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        export_format=ExportFormat.XLSX,
        mode=ExportMode.FINAL,
        generated_by=user_id,
    )

    _assert_final_workbook(
        storage.objects[export.object_key],
        expected_partner="Ram Kumar",
        expected_note_9_msme=8000,
        expected_note_9_other_creditors=22000,
        expected_note_9_msmed_principal=8000,
        expected_inventory_finished_goods=1200,
        expected_receivables_not_due_unsecured=20000,
        expected_cash_on_hand=99800,
    )
    _assert_generated_workbook_uses_icai_template_source(storage.objects[export.object_key])
    assert len(export.sha256_hex) == 64
    assert len(export.canonical_state_sha256) == 64
    assert len(export.source_package_sha256) == 64
    assert session.get(Engagement, engagement_id).status == EngagementStatus.EXPORTED


def test_zoho_mock_package_processes_to_final_icai_xlsx_after_review() -> None:
    session = _session()
    tenant_id, user_id, engagement_id = _seed_engagement(session)
    storage = InMemoryObjectStorage()
    source_payload = _fixture_json("zoho-books-package.json")
    result = pull_zoho_import(
        JsonZohoDataClient(source_payload),
        organization_id="org-1",
        period_start=date(2025, 4, 1),
        period_end=date(2026, 3, 31),
    )

    persist_connected_zoho_import(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        imported_by=user_id,
        result=result,
    )
    classification_summary = classify_engagement_ledgers(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )
    assert {
        row.ledger_name: (row.icai_note, row.confirmed, row.requires_review)
        for row in classification_summary.classifications
    } == {
        "Capital Account": ("NOTE_3A_CAPITAL", False, True),
        "Cash": ("NOTE_17_CASH_AND_BANK", False, True),
        "Trade Creditors": ("NOTE_9_TRADE_PAYABLES", False, True),
        "Trade Debtors": ("NOTE_16_TRADE_RECEIVABLES", False, True),
    }

    for classification in classification_summary.classifications:
        approve_classification_mapping(
            session,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            ledger_id=classification.ledger_id,
            reviewer_id=user_id,
            reason="Reviewed Zoho account-type mapping against source package.",
        )
    _complete_minimum_final_export_state(
        session,
        tenant_id=tenant_id,
        user_id=user_id,
        engagement_id=engagement_id,
        partner_name="Ram Kumar",
        source_label="Zoho Books connected package",
        msme_principal_outstanding=2500,
    )
    canonical_state = build_engagement_state(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )
    assert canonical_state["source_data"]["import_log"][0]["format"] == "ZOHO_API"
    assert "source_files" not in canonical_state["source_data"]["import_log"][0]
    assert canonical_state["source_data"]["trade_payables_billwise"][0]["is_msme"] is True
    assert canonical_state["source_data"]["zoho_asset_references"][0]["asset_name"] == "Laptop"
    assert canonical_state["notes"]["note_9"]["trade_payables"]["msme_total_cy"] == 2500.0
    assert canonical_state["notes"]["note_9"]["trade_payables"]["other_creditors_total_cy"] == 0.0

    export = generate_engagement_export(
        session,
        storage=storage,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        export_format=ExportFormat.XLSX,
        mode=ExportMode.FINAL,
        generated_by=user_id,
    )

    _assert_final_workbook(
        storage.objects[export.object_key],
        expected_partner="Ram Kumar",
        expected_note_9_msme=2500,
        expected_note_9_other_creditors=0,
        expected_note_9_msmed_principal=2500,
        expected_inventory_finished_goods=0,
        expected_receivables_not_due_unsecured=1500,
        expected_cash_on_hand=101000,
    )
    assert len(export.sha256_hex) == 64
    assert len(export.canonical_state_sha256) == 64
    assert len(export.source_package_sha256) == 64
    assert session.get(Engagement, engagement_id).status == EngagementStatus.EXPORTED


class JsonZohoDataClient:
    def __init__(self, payload: Mapping[str, object]) -> None:
        self.payload = payload

    def paginate(
        self,
        path: str,
        collection_key: str,
        params: dict[str, str | int],
    ) -> list[dict[str, object]]:
        value = self.payload.get(collection_key, [])
        assert isinstance(value, list)
        rows = [row for row in value if isinstance(row, dict)]
        if path in {"/invoices", "/bills"}:
            requested_status = params.get("status")
            return [row for row in rows if row.get("status") == requested_status]
        return rows

    def get(self, path: str, _params: dict[str, str | int]) -> dict[str, object]:
        if path == "/settings/openingbalances":
            value = self.payload.get("openingbalances", {})
            assert isinstance(value, dict)
            return value
        return {}


def _apply_fixture_review_actions(
    session: Session,
    *,
    tenant_id: UUID,
    user_id: UUID,
    engagement_id: UUID,
    classification_summary,
    user_data: Mapping[str, object],
) -> None:
    overrides = user_data.get("classification_overrides", {})
    assert isinstance(overrides, dict)
    approve_review_ledgers = user_data.get("approve_review_ledgers", [])
    assert isinstance(approve_review_ledgers, list)
    rows_by_name = {row.ledger_name: row for row in classification_summary.classifications}

    for ledger_name, override in overrides.items():
        assert isinstance(ledger_name, str)
        assert isinstance(override, dict)
        row = rows_by_name[ledger_name]
        apply_classification_override(
            session,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            ledger_id=row.ledger_id,
            changed_by=user_id,
            icai_note=str(override["icai_note"]),
            icai_subclassification=(
                str(override["icai_subclassification"])
                if override.get("icai_subclassification") is not None
                else None
            ),
            reason="Reviewed official-shape Tally fixture against note schedule.",
        )
        approve_classification_mapping(
            session,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            ledger_id=row.ledger_id,
            reviewer_id=user_id,
            reason="Approved corrected fixture classification.",
        )

    for ledger_name in approve_review_ledgers:
        assert isinstance(ledger_name, str)
        row = rows_by_name[ledger_name]
        approve_classification_mapping(
            session,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            ledger_id=row.ledger_id,
            reviewer_id=user_id,
            reason="Reviewed official-shape Tally fixture classification.",
        )


def _complete_official_tally_fixture_state(
    session: Session,
    *,
    tenant_id: UUID,
    user_id: UUID,
    engagement_id: UUID,
    user_data: Mapping[str, object],
) -> None:
    raw_state = user_data["state"]
    assert isinstance(raw_state, dict)
    upsert_engagement_state(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        updated_by=user_id,
        comparative_source=str(raw_state["comparative_source"]),
        rounding_basis=str(raw_state["rounding_basis"]),
        is_first_year=bool(raw_state["is_first_year"]),
        is_msme=bool(raw_state["is_msme"]),
        as18_as28_exempt=bool(raw_state["as18_as28_exempt"]),
        msme_criteria={
            "securities_not_listed": True,
            "not_bank_fi_insurance": True,
            "turnover_crore": 40 if bool(raw_state["is_msme"]) else 300,
            "borrowings_crore": 8,
            "not_holding_subsidiary_of_non_msme": True,
        },
        as22_deferred_tax_exemption_availed=bool(raw_state["as22_deferred_tax_exemption_availed"]),
        cash_flow_included=bool(raw_state["cash_flow_included"]),
        source_confirmation={
            "balances_finalised": True,
            "reconciliation_reference": "E2E official Tally fixture reconciliation",
        },
        preparation_profile={
            "ownership": {
                "model": "PROPRIETOR",
                "has_current_accounts": False,
            },
            "operations": {
                "sells_goods": True,
                "provides_services": False,
                "has_inventory": True,
                "manufactures_goods": False,
            },
        },
        note_1=raw_state["note_1"],
        note_2=raw_state["note_2"],
        schedules=raw_state["schedules"],
    )
    state = session.get(EngagementStateRecord, engagement_id)
    assert state is not None
    notes_json = dict(state.notes_json or {})
    note_review_numbers = user_data.get("note_review_numbers", [])
    assert isinstance(note_review_numbers, list)
    notes_json["review"] = _approved_note_review(
        *(int(note_number) for note_number in note_review_numbers)
    )
    state.notes_json = notes_json

    profile = user_data["compliance_profile"]
    assert isinstance(profile, dict)
    session.add(
        EngagementComplianceProfile(
            engagement_id=engagement_id,
            tenant_id=tenant_id,
            entity_signatory_name=str(profile["entity_signatory_name"]),
            entity_signatory_designation=str(profile["entity_signatory_designation"]),
            entity_signing_place=str(profile["entity_signing_place"]),
            entity_signing_date=date.fromisoformat(str(profile["entity_signing_date"])),
            ca_name=str(profile["ca_name"]),
            ca_membership_number=str(profile["ca_membership_number"]),
            firm_registration_number=str(profile["firm_registration_number"]),
            ca_signing_place=str(profile["ca_signing_place"]),
            ca_signing_date=date.fromisoformat(str(profile["ca_signing_date"])),
            udin=str(profile["udin"]),
            msme_no_amounts_due=bool(profile["msme_no_amounts_due"]),
            updated_by=user_id,
        )
    )
    engagement = session.get(Engagement, engagement_id)
    assert engagement is not None
    engagement.status = EngagementStatus.APPROVED
    engagement.approved_by = user_id
    engagement.approved_at = datetime.now(UTC)
    session.commit()


def _complete_minimum_final_export_state(
    session: Session,
    *,
    tenant_id: UUID,
    user_id: UUID,
    engagement_id: UUID,
    partner_name: str,
    source_label: str,
    msme_principal_outstanding: float,
) -> None:
    upsert_engagement_state(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        updated_by=user_id,
        comparative_source="ZERO_FIRST_YEAR",
        rounding_basis="FULL_RUPEES",
        is_first_year=True,
        is_msme=True,
        as18_as28_exempt=True,
        msme_criteria={
            "securities_not_listed": True,
            "not_bank_fi_insurance": True,
            "turnover_crore": 40,
            "borrowings_crore": 8,
            "not_holding_subsidiary_of_non_msme": True,
        },
        as22_deferred_tax_exemption_availed=True,
        cash_flow_included=False,
        source_confirmation={
            "balances_finalised": True,
            "reconciliation_reference": f"{source_label} reconciliation",
        },
        preparation_profile={
            "ownership": {
                "model": "PROPRIETOR",
                "has_current_accounts": False,
            },
            "operations": {
                "sells_goods": True,
                "provides_services": False,
                "has_inventory": True,
                "manufactures_goods": False,
            },
        },
        note_1={
            "principal_activity": "Trading",
            "registration_details_narrative": source_label,
        },
        note_2={
            "use_of_estimates": (
                "Estimates are based on management judgement and available evidence."
            ),
            "revenue_recognition": "Revenue is recognised on transfer of control.",
            "inventory_policy": (
                "Inventories are valued at the lower of cost and net realisable value."
            ),
            "tax_policy": "Current tax is provided as per applicable income-tax law.",
            "provisions_policy": (
                "Provisions are recognised when a present obligation can be reliably estimated."
            ),
        },
        schedules={
            "note_3": {
                "note_3a": {
                    "partners": [
                        {
                            "name": partner_name,
                            "profit_share_pct": 100,
                            "opening_balance": 0,
                            "capital_introduced": 100000,
                            "closing_balance": 100000,
                        }
                    ],
                    "total_closing_cy": 100000,
                }
            },
            "note_9": {
                "msmed_details": {
                    "no_amounts_due": msme_principal_outstanding == 0,
                    "principal_outstanding": msme_principal_outstanding,
                    "interest_outstanding": 0,
                    "interest_paid": 0,
                    "payments_beyond_appointed_day": 0,
                    "interest_accrued_unpaid": 0,
                    "further_interest_due": 0,
                }
            },
        },
    )
    state = session.get(EngagementStateRecord, engagement_id)
    assert state is not None
    notes_json = dict(state.notes_json or {})
    notes_json["review"] = _approved_note_review(1, 2, 3, 9, 15, 16, 17, 22)
    state.notes_json = notes_json
    session.add(
        EngagementComplianceProfile(
            engagement_id=engagement_id,
            tenant_id=tenant_id,
            entity_signatory_name=partner_name,
            entity_signatory_designation="Proprietor",
            entity_signing_place="Kochi",
            entity_signing_date=date(2026, 6, 5),
            ca_name="CA Reviewer",
            ca_membership_number="123456",
            firm_registration_number="654321W",
            ca_signing_place="Kochi",
            ca_signing_date=date(2026, 6, 5),
            udin="26012345BGABCDE1234",
            msme_no_amounts_due=True,
            updated_by=user_id,
        )
    )
    engagement = session.get(Engagement, engagement_id)
    assert engagement is not None
    engagement.status = EngagementStatus.APPROVED
    engagement.approved_by = user_id
    engagement.approved_at = datetime.now(UTC)
    session.commit()


def _approved_note_review(*note_numbers: int) -> dict:
    return {f"note_{note_number}": {"status": "APPROVED"} for note_number in note_numbers}


def _assert_final_workbook(
    content: bytes,
    *,
    expected_partner: str,
    expected_note_9_msme: float,
    expected_note_9_other_creditors: float,
    expected_note_9_msmed_principal: float,
    expected_inventory_finished_goods: float,
    expected_receivables_not_due_unsecured: float,
    expected_cash_on_hand: float,
) -> None:
    workbook = load_workbook(BytesIO(content), data_only=False)
    assert workbook.sheetnames[:9] == [
        "Note",
        "Balance Sheet",
        "Statement of P&L",
        "Note 1 to 3",
        "Notes to BS 4 to 6",
        "Notes to BS 7 to 10",
        "Notes to BS 11",
        "Notes to BS 12 to 18",
        "Notes to P & L 19 to 26",
    ]
    assert workbook["Note"]["A1"].value == (
        "Illustrative Financial Statements for Non-Corporate Entity"
    )
    assert "Canonical Note Detail" not in workbook.sheetnames
    assert "Classification Review" not in workbook.sheetnames
    assert "Validation Gates" not in workbook.sheetnames
    for official_sheet_name in (
        "Notes to BS 4 to 6",
        "Notes to BS 7 to 10",
        "Notes to BS 11",
        "Notes to BS 12 to 18",
        "Notes to P & L 19 to 26",
    ):
        _assert_official_sheet_has_no_generic_note_detail(workbook[official_sheet_name])
    assert workbook["Balance Sheet"]["B5"].value == "OWNERS' FUNDS AND LIABILITIES"
    assert workbook["Balance Sheet"]["D24"].value == "=D11+D17+D23"
    assert workbook["Balance Sheet"]["D46"].value == "=D37+D45"
    note_4_to_6 = workbook["Notes to BS 4 to 6"]
    assert note_4_to_6["B7"].value == "Reserves and surplus"
    assert note_4_to_6["G12"].value == "=SUM(G8:G11)"
    assert note_4_to_6["B15"].value == "Borrowings"
    assert note_4_to_6["G47"].value == "=G30+G45"
    assert note_4_to_6["J47"].value == "=J30+J45"
    assert note_4_to_6["B54"].value == "Deferred tax liabilities/(asset) (Net)"
    assert note_4_to_6["G56"].value == "=I56-E56"
    assert note_4_to_6["G62"].value == "=E62-I62"
    assert note_4_to_6["I66"].value == "=I64-I60"
    note_7_to_10 = workbook["Notes to BS 7 to 10"]
    assert note_7_to_10["B6"].value == "Other long-term liabilities "
    assert note_7_to_10["F9"].value == "=SUM(F7:F8)"
    assert note_7_to_10["B11"].value == "Provisions"
    assert note_7_to_10["C21"].value == "=SUM(C13:C20)"
    assert note_7_to_10["F21"].value == "=SUM(F13:F20)"
    assert note_7_to_10["B23"].value == "Trade payables"
    assert note_7_to_10["B24"].value == (
        "Total outstanding dues of micro, small and medium enterprises"
    )
    assert note_7_to_10["B25"].value == (
        "Total outstanding dues of creditors other than micro, small and medium enterprises"
    )
    assert note_7_to_10["F24"].value == expected_note_9_msme
    assert note_7_to_10["F25"].value == expected_note_9_other_creditors
    assert note_7_to_10["F26"].value == "=SUM(F24:F25)"
    assert note_7_to_10["B31"].value == "Principal"
    assert note_7_to_10["F31"].value == expected_note_9_msmed_principal
    assert note_7_to_10["F33"].value == "=SUM(F31:F32)"
    assert note_7_to_10["B39"].value == "Other current liabilities"
    assert note_7_to_10["B45"].value == "Goods and Service tax payable"
    assert note_7_to_10["F48"].value == "=SUM(F40:F47)"
    note_11 = workbook["Notes to BS 11"]
    assert note_11["B5"].value == (
        "Property, Plant and Equipment and Intangible Assets (owned assets)"
    )
    assert note_11["C6"].value == "TANGIBLE ASSETS"
    assert note_11["C32"].value == "INTANGIBLE ASSETS"
    assert note_11["D62"].value == "=D59+D60-D61"
    assert note_11["K62"].value == "=K59+K60-K61"
    note_12_to_18 = workbook["Notes to BS 12 to 18"]
    assert note_12_to_18["B131"].value == "Inventories"
    assert note_12_to_18["B134"].value == "Finished goods"
    assert note_12_to_18["I134"].value == expected_inventory_finished_goods
    assert note_12_to_18["I140"].value == "=SUM(I132:I139)"
    assert note_12_to_18["B142"].value == "Trade receivables"
    assert note_12_to_18["B145"].value == "Unsecured Considered good"
    assert note_12_to_18["I145"].value == expected_receivables_not_due_unsecured
    assert note_12_to_18["I148"].value == "=SUM(I144:I147)"
    assert note_12_to_18["I156"].value == "=I148+I155"
    assert note_12_to_18["B158"].value == "Cash and Bank Balances"
    assert note_12_to_18["B165"].value == "Cash on hand"
    assert note_12_to_18["I165"].value == expected_cash_on_hand
    assert note_12_to_18["I175"].value == "=I166+I174"
    assert note_12_to_18["B177"].value == "Other current assets"
    assert note_12_to_18["B180"].value == "Interest accrued but not due on deposits"
    assert note_12_to_18["I182"].value == "=SUM(I180:I181)"
    assert note_12_to_18["B5"].value == "Investments - Non Current and Current"
    assert note_12_to_18["G20"].value == "=SUM(G8:G19)"
    assert note_12_to_18["G73"].value == "=G61+G71"
    assert note_12_to_18["B80"].value == "Loans and advances"
    assert note_12_to_18["F100"].value == "=F87+F99+F88"
    assert note_12_to_18["F123"].value == "=F100+F121"
    assert note_12_to_18["B125"].value == "Other non-current assets"
    assert note_12_to_18["I129"].value == "=SUM(I126:I128)"
    profit_and_loss_notes = workbook["Notes to P & L 19 to 26"]
    assert profit_and_loss_notes["B5"].value == "Revenue from operations"
    assert profit_and_loss_notes["E12"].value == "=E10-E11"
    assert profit_and_loss_notes["B21"].value == (
        "Cost of Material consumed Delete whatever is not applicable)"
    )
    assert profit_and_loss_notes["E40"].value == "=E39+E33+E27"
    assert profit_and_loss_notes["B50"].value == (
        "Changes in inventories of finished goods, work in progress and stock-in trade"
    )
    assert profit_and_loss_notes["E63"].value == "=E56-E61"
    assert profit_and_loss_notes["B66"].value == "Employee benefits expense"
    assert profit_and_loss_notes["E72"].value == "=SUM(E68:E71)"
    assert profit_and_loss_notes["B74"].value == "Finance cost"
    assert profit_and_loss_notes["E81"].value == "=SUM(E75:E80)"
    assert profit_and_loss_notes["B83"].value == "Depreciation and amortization expense"
    assert profit_and_loss_notes["E86"].value == "=SUM(E84:E85)"
    assert profit_and_loss_notes["B88"].value == "Other Expenses"
    assert profit_and_loss_notes["E114"].value == "=SUM(E90:E113)"
    note_values = _sheet_values(workbook["Note 1 to 3"])
    assert expected_partner in note_values


def _assert_generated_workbook_uses_icai_template_source(content: bytes) -> None:
    with ZipFile(BytesIO(content)) as archive:
        assert not any(name.startswith("xl/externalLinks/") for name in archive.namelist())
    generated = load_workbook(BytesIO(content), data_only=False)
    official = _load_official_icai_template()
    for defined_name_key in list(generated.defined_names):
        defined_name = generated.defined_names[defined_name_key]
        target = str(getattr(defined_name, "attr_text", "") or "")
        assert "#REF!" not in target
        assert "[" not in target
        assert "]" not in target
    assert generated.sheetnames[: len(official.sheetnames)] == official.sheetnames
    assert generated["Balance Sheet"]["D24"].value == official["Balance Sheet"]["D24"].value
    assert (
        generated["Notes to BS 4 to 6"]["B15"].value == official["Notes to BS 4 to 6"]["B15"].value
    )
    assert (
        generated["Notes to P & L 19 to 26"]["B88"].value
        == official["Notes to P & L 19 to 26"]["B88"].value
    )
    for sheet_name in (
        "Balance Sheet",
        "Statement of P&L",
        "Notes to BS 4 to 6",
        "Notes to BS 7 to 10",
        "Notes to BS 11",
        "Notes to BS 12 to 18",
        "Notes to P & L 19 to 26",
    ):
        generated_sheet = generated[sheet_name]
        official_sheet = official[sheet_name]
        assert generated_sheet.freeze_panes == official_sheet.freeze_panes
        if sheet_name == "Balance Sheet":
            assert generated_sheet.print_area == "'Balance Sheet'!$A$1:$F$46"
        else:
            assert generated_sheet.print_area == official_sheet.print_area
        assert generated_sheet.page_setup.orientation == official_sheet.page_setup.orientation
        assert generated_sheet.page_setup.fitToHeight == official_sheet.page_setup.fitToHeight
        assert generated_sheet.page_setup.fitToWidth == official_sheet.page_setup.fitToWidth
        assert (
            generated_sheet.column_dimensions["A"].width
            == official_sheet.column_dimensions["A"].width
        )
        assert (
            generated_sheet.column_dimensions["B"].width
            == official_sheet.column_dimensions["B"].width
        )
        assert len(generated_sheet.merged_cells.ranges) == len(official_sheet.merged_cells.ranges)


def _sheet_values(sheet) -> list[object]:
    return [cell.value for row in sheet.iter_rows(values_only=False) for cell in row]


def _assert_official_sheet_has_no_generic_note_detail(sheet) -> None:
    values = [str(value) for value in _sheet_values(sheet) if value is not None]
    assert not any(value.startswith("Note - ") for value in values)
    assert "Source / Status" not in values
    assert "Classified ledgers" not in values


def _fixture_bytes(file_name: str) -> bytes:
    return (FIXTURE_DIR / file_name).read_bytes()


def _fixture_json(file_name: str) -> dict[str, object]:
    return json.loads((FIXTURE_DIR / file_name).read_text(encoding="utf-8"))


def _seed_engagement(session: Session) -> tuple[UUID, UUID, UUID]:
    tenant_id = uuid4()
    user_id = uuid4()
    entity_id = uuid4()
    engagement_id = uuid4()
    session.add(Tenant(tenant_id=tenant_id, firm_name="NCE Test Firm"))
    session.add(
        User(
            user_id=user_id,
            tenant_id=tenant_id,
            email=f"ca-{user_id}@example.test",
            name="CA Reviewer",
            role="firm_admin",
        )
    )
    session.add(
        ClientEntity(
            entity_id=entity_id,
            tenant_id=tenant_id,
            name="M/s E2E Traders",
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
    session.commit()
    return tenant_id, user_id, engagement_id


def _session() -> Session:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()
