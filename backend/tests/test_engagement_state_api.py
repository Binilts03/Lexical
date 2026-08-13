from collections.abc import Iterator
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.auth import create_access_token
from app.application.engagement_state import build_engagement_state
from app.domain.schema_registry import validate_engagement_state
from app.main import app
from app.persistence.models import (
    Base,
    BillOutstandingRecord,
    ClassificationConfidence,
    ClassificationSource,
    ClientEntity,
    ComparativeSourceVersion,
    ComparativeVersionStatus,
    Engagement,
    EngagementComplianceProfile,
    EngagementStateRecord,
    EngagementStatus,
    EngagementWorkflowEvent,
    ExportFormat,
    ExportMode,
    ExportStatus,
    GeneratedExport,
    LedgerClassification,
    NormalizedLedger,
    RawIngestion,
    SourceChannel,
    StockSummaryRecord,
    Tenant,
    User,
    UserRole,
    ZohoAssetReferenceRecord,
)
from app.persistence.session import get_session


def test_engagement_state_api_rejects_removed_basis_details_field() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_engagement(session)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {create_access_token(user)}"},
            params={"tenant_id": str(tenant_id)},
            json={"basis_details": {"projected": {"assumptions": "growth"}}},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 422


def test_engagement_state_api_persists_setup_controls_and_returns_canonical_sections() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_engagement(session)
    access_token = create_access_token(user)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        update_response = client.put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "comparative_source": "ZERO_FIRST_YEAR",
                "rounding_basis": "THOUSANDS",
                "is_first_year": True,
                "msme_criteria": _msme_criteria(True),
                "as22_deferred_tax_exemption_availed": True,
                "cash_flow_included": False,
                "source_confirmation": {
                    "balances_finalised": True,
                    "reconciliation_reference": "TB reconciliation WP-01",
                },
                "preparation_profile": {
                    "ownership": {
                        "model": "PROPRIETOR",
                        "has_current_accounts": False,
                    },
                    "operations": {
                        "sells_goods": False,
                        "provides_services": True,
                        "has_inventory": False,
                        "manufactures_goods": False,
                    },
                },
                "note_1": {
                    "principal_activity": "Trading and professional services",
                    "registration_details_narrative": "GST registration captured separately.",
                },
                "note_2": {
                    "basis_of_preparation": (
                        "Historical cost basis in accordance with ICAI GN for NCEs."
                    ),
                    "use_of_estimates": (
                        "Management estimates are reviewed at each reporting date."
                    ),
                    "revenue_recognition": (
                        "Revenue is recognised when risks and rewards are transferred."
                    ),
                    "inventory_policy": (
                        "Inventories are valued at the lower of cost and net realisable value."
                    ),
                    "tax_policy": "Current tax is recognised as per applicable tax law.",
                    "provisions_policy": (
                        "Provisions are recognised when a present obligation can be "
                        "reliably estimated."
                    ),
                },
                "schedules": {
                    "note_3": {
                        "note_3a": {
                            "partners": [
                                {
                                    "name": "Ram Kumar",
                                    "profit_share_pct": 100,
                                    "closing_balance": 100000,
                                }
                            ],
                            "total_closing_cy": 100000,
                        }
                    }
                },
            },
        )
        get_response = client.get(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            params={"tenant_id": str(tenant_id)},
        )
    finally:
        app.dependency_overrides.clear()

    assert update_response.status_code == 200
    assert get_response.status_code == 200
    payload = get_response.json()
    assert set(payload) >= {
        "meta",
        "workflow",
        "note_review",
        "entity",
        "source_data",
        "classification",
        "applicability",
        "notes",
        "validations",
        "statements",
        "export",
    }
    assert payload["entity"]["rounding_basis"] == "THOUSANDS"
    assert payload["source_confirmation"] == {
        "balances_finalised": True,
        "reconciliation_reference": "TB reconciliation WP-01",
    }
    assert payload["entity"]["comparative_period"]["source"] == "ZERO_FIRST_YEAR"
    assert payload["entity"]["msme_determination"]["is_msme"] is True
    assert payload["applicability"]["note_6"] is False
    assert payload["notes"]["note_1"]["principal_activity"] == "Trading and professional services"
    assert payload["notes"]["note_1"]["reporting_period_text"] == "01/04/2025 to 31/03/2026"
    assert payload["note_review"]["note_1"]["status"] == "DRAFT"
    assert payload["note_review"]["note_3"]["title"] == "Proprietor's Capital Account"
    assert payload["source_data"]["import_log"][0]["format"] == "TALLY_XML"
    assert payload["source_data"]["trial_balance_summary"] == {
        "debit_total_cy": "100000.00",
        "credit_total_cy": "100000.00",
        "difference_cy": "0.00",
        "is_tallied": True,
        "ledger_count": 2,
        "source_channel": "TALLY_XML",
        "normalized_revision_sha256": None,
    }
    assert payload["source_data"]["trade_receivables_billwise"] == [
        {
            "party_name": "Alpha Customer",
            "bill_number": "A-1",
            "bill_date": "2025-09-01",
            "due_date": "2025-10-01",
            "outstanding_amount": 1500.0,
            "is_secured": False,
            "is_doubtful": False,
            "ageing_days": 182,
            "ageing_bucket": "LESS_THAN_OR_EQUAL_6_MONTHS",
            "source_channel": "TALLY_XML",
        }
    ]
    assert payload["source_data"]["trade_payables_billwise"] == [
        {
            "party_name": "MSME Supplier",
            "bill_number": "S-1",
            "bill_date": "2025-08-01",
            "due_date": "2025-09-15",
            "outstanding_amount": 2500.0,
            "is_msme": True,
            "ageing_days": 197,
            "ageing_bucket": "MORE_THAN_6_MONTHS",
            "source_channel": "TALLY_XML",
        }
    ]
    assert payload["source_data"]["stock_summary"] == [
        {
            "item_name": "Finished Goods",
            "stock_group": "Trading Stock",
            "unit": "",
            "opening_qty": 10.0,
            "opening_value": 1000.0,
            "closing_qty": 12.0,
            "closing_value": 1200.0,
        }
    ]
    assert payload["classification"]["mappings"][0]["icai_note"] == "NOTE_3A_CAPITAL"
    assert payload["statements"]["balance_sheet"] == {
        "owners_funds_total_cy": 100.2,
        "owners_funds_total_py": None,
        "non_current_liabilities_total_cy": 0.0,
        "current_liabilities_total_cy": 0.0,
        "total_liabilities_cy": 100.2,
        "non_current_assets_total_cy": 0.0,
        "current_assets_total_cy": 102.7,
        "total_assets_cy": 102.7,
        "balance_difference_cy": 2500.0,
        "rounding_difference_cy": 2.5,
    }
    assert "NOTE_3A_CAPITAL" not in payload["statements"]["balance_sheet"]
    assert payload["statements"]["profit_and_loss"]["total_income_cy"] == 0.0
    assert payload["statements"]["cash_flow"] is None
    assert payload["validations"]["hard_blockers"] == [
        {
            "code": "BALANCE_SHEET_NOT_BALANCED",
            "severity": "ERROR",
            "message": "Prepared balance sheet totals do not balance; difference is 2500.00.",
            "remediation": {
                "focus": "preparation_summary",
                "label": "Review the notes contributing to the balance sheet",
                "surface": "PREPARATION",
            },
        }
    ]


def test_source_confirmation_rejects_false_strings() -> None:
    session = _session()
    _tenant_id, user, engagement_id = _seed_engagement(session)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {create_access_token(user)}"},
            json={"source_confirmation": {"balances_finalised": "false"}},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 422


def test_partners_remuneration_line_applies_only_to_partnership_constitutions() -> None:
    session = _session()
    tenant_id, _user, engagement_id = _seed_engagement(session)
    engagement = session.get(Engagement, engagement_id)
    assert engagement is not None
    entity = session.get(ClientEntity, engagement.entity_id)
    assert entity is not None

    entity.constitution = "TRUST_REGISTERED"
    session.commit()
    trust_state = build_engagement_state(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )

    entity.constitution = "PARTNERSHIP_REGISTERED"
    session.commit()
    partnership_state = build_engagement_state(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )

    assert trust_state["applicability"]["partners_remuneration_pnl"] is False
    assert partnership_state["applicability"]["partners_remuneration_pnl"] is True


def test_unassigned_processor_cannot_update_engagement_state() -> None:
    session = _session()
    tenant_id, _admin, engagement_id = _seed_engagement(session)
    processor = User(
        user_id=uuid4(),
        tenant_id=tenant_id,
        email="processor@example.test",
        name="Processor",
        role=UserRole.PROCESSOR,
    )
    session.add(processor)
    session.commit()
    access_token = create_access_token(processor)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "rounding_basis": "THOUSANDS",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 403
    assert response.json() == {"detail": "Only the assigned processor can perform this action."}


def test_engagement_state_api_tracks_nce_format_confirmation_for_special_format_entities() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_engagement(session)
    engagement = session.get(Engagement, engagement_id)
    assert engagement is not None
    entity = session.get(ClientEntity, engagement.entity_id)
    assert entity is not None
    entity.constitution = "SOCIETY_REGISTERED"
    session.commit()
    access_token = create_access_token(user)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        get_response = client.get(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            params={"tenant_id": str(tenant_id)},
        )
        update_response = client.put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "nce_format_confirmed": True,
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert get_response.status_code == 200
    payload = get_response.json()
    assert payload["entity"]["special_format_required"] is True
    assert payload["entity"]["nce_format_confirmed"] is False
    assert update_response.status_code == 200
    assert update_response.json()["entity"]["nce_format_confirmed"] is True


def test_engagement_state_reports_framework_formats_version_and_firm_templates() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_engagement(session)
    engagement = session.get(Engagement, engagement_id)
    assert engagement is not None
    entity = session.get(ClientEntity, engagement.entity_id)
    assert entity is not None
    entity.constitution = "LLP"
    session.add(
        GeneratedExport(
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            export_format=ExportFormat.XLSX,
            mode=ExportMode.DRAFT,
            status=ExportStatus.GENERATED,
            file_name="draft.xlsx",
            object_key="exports/draft.xlsx",
            sha256_hex="2" * 64,
            canonical_state_sha256="3" * 64,
            source_package_sha256="4" * 64,
            byte_size=123,
            validation_summary="PASS",
            generated_by=user.user_id,
        )
    )
    build_engagement_state(session, tenant_id=tenant_id, engagement_id=engagement_id)
    state = session.get(EngagementStateRecord, engagement_id)
    assert state is not None
    notes_json = dict(state.notes_json or {})
    notes_json["firm_templates"] = {
        "accounting_policies": "Use firm standard wording.",
        "footer_signature_block": "For NCE Test Firm",
        "rounding": "Nearest rupee",
        "terminology": "Partners' funds",
        "grouping_preferences": "Prefer statutory grouping.",
    }
    state.notes_json = notes_json
    session.commit()

    payload = build_engagement_state(session, tenant_id=tenant_id, engagement_id=engagement_id)

    assert payload["export"]["reporting_framework_id"] == "LLP_ICAI_GN"
    assert payload["export"]["supported_formats"] == ["XLSX", "PDF"]
    assert payload["export"]["version_summary"]["latest_export"]["file_name"] == "draft.xlsx"
    # The seeded export carries placeholder hashes, so the current state no
    # longer matches the recorded snapshot.
    assert (
        payload["export"]["version_summary"]["source_package_changed_since_latest_export"] is True
    )
    assert (
        payload["export"]["version_summary"]["canonical_state_changed_since_latest_export"] is True
    )
    assert payload["firm_templates"]["footer_signature_block"] == "For NCE Test Firm"
    validate_engagement_state(payload)


def test_current_year_profit_is_included_in_owners_funds_for_balance_sheet() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_empty_engagement(session)
    ingestion_id = uuid4()
    session.add(
        RawIngestion(
            ingestion_id=ingestion_id,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            source_channel=SourceChannel.TALLY_XML,
            status="VALIDATED",
            file_name="trial-balance.xml",
            object_key="trial-balance.xml",
            sha256_hex="abc",
            byte_size=1,
            imported_by=user.user_id,
        )
    )
    rows = [
        ("Capital", "Capital Account", Decimal("100.00"), "NOTE_3A_CAPITAL"),
        ("Cash", "Cash-in-Hand", Decimal("-110.00"), "NOTE_17_CASH_AND_BANK"),
        ("Sales", "Sales Accounts", Decimal("10.00"), "NOTE_19_REVENUE_FROM_OPERATIONS"),
    ]
    for ledger_name, parent_group, amount, icai_note in rows:
        ledger_id = uuid4()
        session.add(
            NormalizedLedger(
                ledger_id=ledger_id,
                tenant_id=tenant_id,
                engagement_id=engagement_id,
                ingestion_id=ingestion_id,
                ledger_name=ledger_name,
                source_parent_group=parent_group,
                opening_balance=Decimal("0.00"),
                closing_balance=amount,
            )
        )
        session.add(
            LedgerClassification(
                tenant_id=tenant_id,
                engagement_id=engagement_id,
                ledger_id=ledger_id,
                ledger_name=ledger_name,
                icai_note=icai_note,
                confidence=ClassificationConfidence.HIGH,
                classification_source=ClassificationSource.TALLY_GROUP,
                confirmed=True,
                requires_review=False,
                reason="Test mapping.",
                closing_balance=amount,
                balance_nature="credit" if amount > 0 else "debit",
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
                "comparative_source": "ZERO_FIRST_YEAR",
                "rounding_basis": "FULL_RUPEES",
                "is_first_year": True,
                "msme_criteria": _msme_criteria(True),
                "cash_flow_included": False,
                "preparation_profile": {
                    "ownership": {"model": "PROPRIETOR", "has_current_accounts": False},
                    "operations": {"sells_goods": True, "provides_services": False},
                },
                "schedules": {
                    "note_3": {
                        "note_3a": {
                            "partners": [
                                {
                                    "name": "Owner",
                                    "profit_share_pct": 100,
                                    "closing_balance": 100,
                                }
                            ],
                            "total_closing_cy": 100,
                        }
                    }
                },
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    balance_sheet = response.json()["statements"]["balance_sheet"]
    assert balance_sheet["owners_funds_total_cy"] == 110.0
    assert balance_sheet["balance_difference_cy"] == 0.0


def test_engagement_state_api_populates_manual_comparative_balances() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_engagement(session)
    capital_ledger_id = (
        session.query(NormalizedLedger)
        .filter_by(
            engagement_id=engagement_id,
            ledger_name="Capital Account",
        )
        .one()
        .ledger_id
    )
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
                "comparative_source": "MANUAL_ENTRY",
                "comparative_balances": {
                    "by_ledger_id": {
                        str(capital_ledger_id): 95000,
                    },
                    "by_ledger_name": {
                        "Capital Account": 90000,
                        "Cash-in-Hand": -90000,
                    },
                },
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    assert payload["entity"]["comparative_period"]["source"] == "MANUAL_ENTRY"
    assert payload["notes"]["note_3"]["rows"][0]["previous_year"] == 95000.0
    assert payload["notes"]["note_3"]["total_py"] == 95000.0
    assert payload["notes"]["note_17"]["rows"][0]["previous_year"] == -90000.0
    assert payload["notes"]["note_17"]["total_py"] == -90000.0
    assert payload["source_data"]["trial_balance"][0]["closing_balance_py"] == "95000"
    assert payload["source_data"]["trial_balance"][1]["closing_balance_py"] == "-90000"


def test_manual_comparatives_lock_after_first_save_and_reviewer_amendments_are_audited() -> None:
    session = _session()
    tenant_id, _admin, engagement_id = _seed_engagement(session)
    processor = User(
        user_id=uuid4(),
        tenant_id=tenant_id,
        email="comparative-processor@example.test",
        name="Comparative Processor",
        role=UserRole.PROCESSOR,
    )
    session.add(processor)
    engagement = session.get(Engagement, engagement_id)
    assert engagement is not None
    engagement.assigned_processor_id = processor.user_id
    reviewer = _assign_reviewer(session, tenant_id=tenant_id, engagement_id=engagement_id)
    session.commit()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    payload = {
        "tenant_id": str(tenant_id),
        "comparative_source": "MANUAL_ENTRY",
        "comparative_balances": {
            "by_ledger_name": {"Capital Account": 90000, "Cash-in-Hand": -90000}
        },
    }
    try:
        client = TestClient(app)
        first_save = client.put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {create_access_token(processor)}"},
            json=payload,
        )
        processor_amendment = client.put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {create_access_token(processor)}"},
            json=payload
            | {
                "comparative_balances": {
                    "by_ledger_name": {"Capital Account": 91000, "Cash-in-Hand": -91000}
                }
            },
        )
        reviewer_amendment = client.put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {create_access_token(reviewer)}"},
            json=payload
            | {
                "comparative_balances": {
                    "by_ledger_name": {"Capital Account": 92000, "Cash-in-Hand": -92000}
                }
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert first_save.status_code == 200
    assert processor_amendment.status_code == 403
    assert reviewer_amendment.status_code == 200
    assert reviewer_amendment.json()["notes"]["note_3"]["total_py"] == 92000.0
    event = session.scalar(
        select(EngagementWorkflowEvent).where(
            EngagementWorkflowEvent.engagement_id == engagement_id,
            EngagementWorkflowEvent.action == "COMPARATIVE_AMENDED",
        )
    )
    assert event is not None
    assert event.actor_id == reviewer.user_id


def test_engagement_state_api_rejects_non_numeric_manual_comparative_balances() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_engagement(session)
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
                "comparative_source": "MANUAL_ENTRY",
                "comparative_balances": {
                    "by_ledger_name": {
                        "Capital Account": "not a number",
                    }
                },
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 422


def test_engagement_state_api_populates_prior_year_statement_totals() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_engagement(session)
    ingestion_id = (
        session.query(NormalizedLedger)
        .filter_by(engagement_id=engagement_id, ledger_name="Capital Account")
        .one()
        .ingestion_id
    )
    for ledger_name, icai_note, closing, nature in (
        ("Sales", "NOTE_19_REVENUE_FROM_OPERATIONS", Decimal("60000.00"), "credit"),
        ("Office Expenses", "NOTE_26_OTHER_EXPENSES", Decimal("-40000.00"), "debit"),
    ):
        ledger = NormalizedLedger(
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            ingestion_id=ingestion_id,
            ledger_name=ledger_name,
            source_parent_group=ledger_name,
            opening_balance=Decimal("0.00"),
            closing_balance=closing,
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
                confidence=ClassificationConfidence.HIGH,
                classification_source=ClassificationSource.TALLY_GROUP,
                confirmed=True,
                requires_review=False,
                reason="Tally group mapping.",
                closing_balance=closing,
                balance_nature=nature,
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
                "comparative_source": "MANUAL_ENTRY",
                "comparative_balances": {
                    "by_ledger_name": {
                        "Capital Account": 95000,
                        "Sales": 50000,
                        "Office Expenses": -20000,
                    },
                },
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    statements = response.json()["statements"]
    assert statements["balance_sheet"]["owners_funds_total_py"] == 95000.0
    assert statements["profit_and_loss"]["profit_loss_for_year_py"] == 30000.0
    assert statements["cash_flow"] is None


def test_msme_status_and_exemption_eligibility_are_derived_from_criteria() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_engagement(session)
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
                "msme_criteria": _msme_criteria(False),
                "as22_deferred_tax_exemption_availed": True,
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    determination = response.json()["entity"]["msme_determination"]
    assert determination["is_msme"] is False
    assert determination["as18_as28_exempt"] is False
    assert determination["as22_deferred_tax_availed"] is False


def test_msme_exemption_elections_are_preserved_in_canonical_state() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_engagement(session)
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
                "msme_criteria": _msme_criteria(True),
                "as22_deferred_tax_exemption_availed": True,
                "msme_exemptions_availed": ["AS3", "AS17", "AS18", "AS22"],
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    assert payload["entity"]["msme_determination"]["exemptions_availed"] == [
        "AS3",
        "AS17",
        "AS18",
        "AS22",
    ]
    assert "AS3" in payload["notes"]["note_2"]["msme_disclosure"]


def test_established_entity_requires_valid_comparative_source() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_engagement(session)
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
                "is_first_year": False,
                "comparative_source": "NONE",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    blocker_codes = {blocker["code"] for blocker in payload["validations"]["hard_blockers"]}
    assert "COMPARATIVE_SOURCE_INVALID" in blocker_codes
    assert payload["export"]["ready_for_draft"] is False


def test_established_entity_requires_comparative_evidence_for_selected_source() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_engagement(session)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {create_access_token(user)}"},
            json={
                "tenant_id": str(tenant_id),
                "is_first_year": False,
                "comparative_source": "MANUAL_ENTRY",
                "comparative_balances": {},
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    blocker_codes = {blocker["code"] for blocker in payload["validations"]["hard_blockers"]}
    assert "COMPARATIVE_DATA_REQUIRED" in blocker_codes
    assert payload["export"]["ready_for_draft"] is False


def test_non_msme_without_cash_flow_requires_decline_reason() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_engagement(session)
    access_token = create_access_token(user)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        missing_reason_response = TestClient(app).put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "msme_criteria": _msme_criteria(False),
                "cash_flow_included": False,
            },
        )
        reason_response = TestClient(app).put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "msme_criteria": _msme_criteria(False),
                "cash_flow_included": False,
                "cash_flow_decline_reason": "Management declined AS 3 cash flow preparation.",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert missing_reason_response.status_code == 200
    missing_reason_codes = {
        blocker["code"]
        for blocker in missing_reason_response.json()["validations"]["hard_blockers"]
    }
    assert "CASH_FLOW_DECLINE_REASON_REQUIRED" in missing_reason_codes
    assert reason_response.status_code == 200
    payload = reason_response.json()
    reason_codes = {blocker["code"] for blocker in payload["validations"]["hard_blockers"]}
    assert "CASH_FLOW_DECLINE_REASON_REQUIRED" not in reason_codes
    assert (
        payload["entity"]["cash_flow_decline_reason"]
        == "Management declined AS 3 cash flow preparation."
    )


def test_included_cash_flow_uses_source_derived_draft_when_statement_is_blank() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_engagement(session)
    access_token = create_access_token(user)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        missing_statement_response = TestClient(app).put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "msme_criteria": _msme_criteria(True),
                "cash_flow_included": True,
            },
        )
        statement_response = TestClient(app).put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "msme_criteria": _msme_criteria(True),
                "cash_flow_included": True,
                "cash_flow_statement": {
                    "operating_activities": 5000,
                    "investing_activities": -1200,
                    "financing_activities": 700,
                    "net_change_in_cash": 4500,
                },
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert missing_statement_response.status_code == 200
    missing_codes = {
        blocker["code"]
        for blocker in missing_statement_response.json()["validations"]["hard_blockers"]
    }
    assert "CASH_FLOW_STATEMENT_REQUIRED" not in missing_codes
    assert missing_statement_response.json()["statements"]["cash_flow"] == {
        "operating_activities": 100000.0,
        "investing_activities": 0.0,
        "financing_activities": 0.0,
        "net_change_in_cash": 100000.0,
        "net_change_in_cash_py": None,
    }
    assert statement_response.status_code == 200
    payload = statement_response.json()
    statement_codes = {blocker["code"] for blocker in payload["validations"]["hard_blockers"]}
    assert "CASH_FLOW_STATEMENT_REQUIRED" not in statement_codes
    assert "CASH_FLOW_NET_CHANGE_MISMATCH" not in statement_codes
    assert payload["statements"]["cash_flow"] == {
        "operating_activities": 5000.0,
        "investing_activities": -1200.0,
        "financing_activities": 700.0,
        "net_change_in_cash": 4500.0,
        "net_change_in_cash_py": None,
    }


def test_preparation_profile_drives_note_3_and_operation_applicability() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_engagement(session)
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
                "preparation_profile": {
                    "ownership": {
                        "model": "PROPRIETOR",
                        "has_current_accounts": False,
                    },
                    "operations": {
                        "sells_goods": False,
                        "provides_services": True,
                        "has_inventory": False,
                        "manufactures_goods": False,
                    },
                },
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    assert payload["entity"]["preparation_profile"]["complete"] is True
    assert payload["notes"]["note_3"]["title"] == "Proprietor's Capital Account"
    assert payload["notes"]["note_3"]["note_3b"]["visible"] is False
    assert payload["notes"]["note_19"]["line_item_applicability"] == {
        "sale_of_products": False,
        "sale_of_services": True,
    }
    assert payload["applicability"]["note_21"] is False
    assert payload["applicability"]["note_22"] is False


def test_confirming_inventory_exposes_note_15_and_note_22_inputs() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_engagement(session)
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
                "preparation_profile": {
                    "ownership": {"has_current_accounts": False},
                    "operations": {
                        "sells_goods": True,
                        "provides_services": False,
                        "has_inventory": True,
                        "manufactures_goods": False,
                    },
                },
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    assert payload["applicability"]["note_15"] is True
    assert payload["applicability"]["note_22"] is True


def test_missing_preparation_profile_blocks_export_readiness() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_engagement(session)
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
    assert payload["entity"]["preparation_profile"]["complete"] is False
    assert payload["entity"]["preparation_profile"]["required_questions"] == [
        "sells_goods",
        "provides_services",
        "has_inventory",
        "manufactures_goods",
    ]
    blocker_codes = {blocker["code"] for blocker in payload["validations"]["hard_blockers"]}
    assert "PREPARATION_PROFILE_REQUIRED" in blocker_codes
    assert payload["export"]["ready_for_draft"] is False


def test_preparation_profile_rejects_invalid_ownership_model() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_engagement(session)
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
                "preparation_profile": {
                    "ownership": {
                        "model": "UNKNOWN_OWNER",
                        "has_current_accounts": False,
                    },
                    "operations": {
                        "sells_goods": False,
                        "provides_services": True,
                        "has_inventory": False,
                        "manufactures_goods": False,
                    },
                },
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 422


def test_preparation_profile_string_booleans_are_normalised() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_engagement(session)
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
                "preparation_profile": {
                    "ownership": {
                        "model": "PROPRIETOR",
                        "has_current_accounts": "false",
                    },
                    "operations": {
                        "sells_goods": "false",
                        "provides_services": "true",
                        "has_inventory": "false",
                        "manufactures_goods": "false",
                    },
                },
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    assert payload["notes"]["note_3"]["note_3b"]["visible"] is False
    assert payload["notes"]["note_19"]["line_item_applicability"] == {
        "sale_of_products": False,
        "sale_of_services": True,
    }
    assert payload["applicability"]["note_21"] is False
    assert payload["applicability"]["note_22"] is False


def test_reviewer_validation_override_removes_effective_hard_blocker_with_audit() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_engagement(session)
    access_token = create_access_token(user)
    reviewer = _assign_reviewer(session, tenant_id=tenant_id, engagement_id=engagement_id)
    reviewer_token = create_access_token(reviewer)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        setup_response = TestClient(app).put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "comparative_source": "ZERO_FIRST_YEAR",
                "is_first_year": True,
                "msme_criteria": _msme_criteria(True),
                "cash_flow_included": False,
            },
        )
        override_response = TestClient(app).post(
            f"/engine/engagements/{engagement_id}/validations/BALANCE_SHEET_NOT_BALANCED/override",
            headers={"Authorization": f"Bearer {reviewer_token}"},
            json={
                "tenant_id": str(tenant_id),
                "reason": "Reviewer accepted immaterial residual pending rounding policy.",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert setup_response.status_code == 200
    setup_codes = {
        blocker["code"] for blocker in setup_response.json()["validations"]["hard_blockers"]
    }
    assert "BALANCE_SHEET_NOT_BALANCED" in setup_codes
    assert override_response.status_code == 200
    payload = override_response.json()
    blocker_codes = {blocker["code"] for blocker in payload["validations"]["hard_blockers"]}
    assert "BALANCE_SHEET_NOT_BALANCED" not in blocker_codes
    balance_check = [
        check
        for check in payload["validations"]["checks"]
        if check["check_id"] == "BALANCE_SHEET_NOT_BALANCED"
    ][0]
    assert balance_check["status"] == "OVERRIDDEN"
    assert balance_check["override_reason"] == (
        "Reviewer accepted immaterial residual pending rounding policy."
    )
    assert balance_check["overridden_by"] == str(reviewer.user_id)
    assert balance_check["overridden_at"]
    override_policy = payload["validations"]["override_policy"]
    assert override_policy["allowed_codes"] == ["BALANCE_SHEET_NOT_BALANCED"]
    assert override_policy["reason_required"] is True
    assert override_policy["actor_audit_required"] is True
    assert override_policy["stale_override_detection"] is True
    assert "missing_required_schedules" in override_policy["non_overridable_categories"]
    assert "source_detail_reconciliation_conflicts" in override_policy["non_overridable_categories"]
    assert payload["workflow"][-1]["action"] == "VALIDATION_OVERRIDE"
    validate_engagement_state(payload)


def test_validation_override_rejects_missing_required_data_blocker() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_engagement(session)
    access_token = create_access_token(user)
    reviewer_token = create_access_token(
        _assign_reviewer(session, tenant_id=tenant_id, engagement_id=engagement_id)
    )

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        setup_response = TestClient(app).put(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "comparative_source": "ZERO_FIRST_YEAR",
                "is_first_year": True,
                "msme_criteria": _msme_criteria(True),
                "cash_flow_included": False,
            },
        )
        override_response = TestClient(app).post(
            f"/engine/engagements/{engagement_id}/validations/"
            "NOTE_3_OWNER_CAPITAL_SCHEDULE_REQUIRED/override",
            headers={"Authorization": f"Bearer {reviewer_token}"},
            json={
                "tenant_id": str(tenant_id),
                "reason": "Trying to bypass missing required data.",
            },
        )
        state_response = TestClient(app).get(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            params={"tenant_id": str(tenant_id)},
        )
    finally:
        app.dependency_overrides.clear()

    assert setup_response.status_code == 200
    assert override_response.status_code == 422
    assert "cannot be overridden" in override_response.json()["detail"]
    payload = state_response.json()
    blocker_codes = {blocker["code"] for blocker in payload["validations"]["hard_blockers"]}
    final_blocker_codes = {blocker["code"] for blocker in payload["export"]["final_blockers"]}
    assert "NOTE_3_OWNER_CAPITAL_SCHEDULE_REQUIRED" not in blocker_codes
    assert "NOTE_3_OWNER_CAPITAL_SCHEDULE_REQUIRED" in final_blocker_codes
    assert all(
        check["check_id"] != "NOTE_3_OWNER_CAPITAL_SCHEDULE_REQUIRED"
        or check["status"] != "OVERRIDDEN"
        for check in payload["validations"]["checks"]
    )
    validate_engagement_state(payload)


def test_rounding_basis_must_be_permitted_for_total_income() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_engagement(session)
    ingestion = session.query(RawIngestion).filter_by(engagement_id=engagement_id).one()
    revenue_ledger = NormalizedLedger(
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion.ingestion_id,
        ledger_name="Large Revenue",
        source_parent_group="Sales Accounts",
        source_account_type=None,
        opening_balance=Decimal("0.00"),
        closing_balance=Decimal("1000000000.00"),
    )
    balancing_bank = NormalizedLedger(
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion.ingestion_id,
        ledger_name="Large Bank Balance",
        source_parent_group="Bank Accounts",
        source_account_type=None,
        opening_balance=Decimal("0.00"),
        closing_balance=Decimal("-1000000000.00"),
    )
    session.add_all([revenue_ledger, balancing_bank])
    session.flush()
    session.add_all(
        [
            LedgerClassification(
                tenant_id=tenant_id,
                engagement_id=engagement_id,
                ledger_id=revenue_ledger.ledger_id,
                ledger_name=revenue_ledger.ledger_name,
                icai_note="NOTE_19_REVENUE_FROM_OPERATIONS",
                icai_subclassification=None,
                confidence=ClassificationConfidence.HIGH,
                classification_source=ClassificationSource.TALLY_GROUP,
                confirmed=True,
                requires_review=False,
                reason="Tally group mapping.",
                closing_balance=revenue_ledger.closing_balance,
                balance_nature="credit",
            ),
            LedgerClassification(
                tenant_id=tenant_id,
                engagement_id=engagement_id,
                ledger_id=balancing_bank.ledger_id,
                ledger_name=balancing_bank.ledger_name,
                icai_note="NOTE_17_CASH_AND_BANK",
                icai_subclassification=None,
                confidence=ClassificationConfidence.HIGH,
                classification_source=ClassificationSource.TALLY_GROUP,
                confirmed=True,
                requires_review=False,
                reason="Tally group mapping.",
                closing_balance=balancing_bank.closing_balance,
                balance_nature="debit",
            ),
        ]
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
                "rounding_basis": "THOUSANDS",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    assert payload["statements"]["profit_and_loss"]["total_income_cy"] == 1000000.0
    blocker_codes = {blocker["code"] for blocker in payload["validations"]["hard_blockers"]}
    assert "ROUNDING_BASIS_INVALID" in blocker_codes
    assert payload["export"]["ready_for_draft"] is False


def test_engagement_state_edit_after_approval_is_rejected_without_reopen() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_engagement(session)
    engagement = session.get(Engagement, engagement_id)
    assert engagement is not None
    engagement.status = EngagementStatus.APPROVED
    engagement.approved_by = user.user_id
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
                "note_2": {
                    "basis_of_preparation": "Updated after reviewer approval.",
                },
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 409
    assert "Reopen it explicitly" in response.json()["detail"]
    persisted_engagement = session.get(Engagement, engagement_id)
    assert persisted_engagement is not None
    assert persisted_engagement.status == EngagementStatus.APPROVED
    assert persisted_engagement.approved_by == user.user_id


def test_note_content_edit_invalidates_existing_note_review_approval() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_engagement(session)
    state = EngagementStateRecord(
        engagement_id=engagement_id,
        tenant_id=tenant_id,
        comparative_source="NONE",
        rounding_basis="FULL_RUPEES",
        is_first_year=False,
        is_msme=False,
        as18_as28_exempt=False,
        as22_deferred_tax_exemption_availed=False,
        cash_flow_included=False,
    )
    session.add(state)
    state.notes_json = {
        "note_2": {"basis_of_preparation": "Approved basis."},
        "review": {
            "note_2": {
                "status": "APPROVED",
                "approved_by": str(user.user_id),
                "approved_at": "2026-06-01T00:00:00+00:00",
            }
        },
    }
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
                "note_2": {
                    "basis_of_preparation": "Changed after approval.",
                },
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    note_review = response.json()["note_review"]["note_2"]
    assert note_review["status"] == "DRAFT"
    assert note_review["approved_by"] is None
    assert note_review["approved_at"] is None
    assert "invalidated" in note_review["comment"]


def test_note_review_handoff_is_persisted_in_canonical_state_and_workflow() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_engagement(session)
    access_token = create_access_token(user)
    reviewer_token = create_access_token(
        _assign_reviewer(session, tenant_id=tenant_id, engagement_id=engagement_id)
    )

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        submit_response = client.post(
            f"/engine/engagements/{engagement_id}/notes/17/submit-review",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "comment": "Cash and bank schedule ready for review.",
            },
        )
        approve_response = client.post(
            f"/engine/engagements/{engagement_id}/notes/17/approve",
            headers={"Authorization": f"Bearer {reviewer_token}"},
            json={
                "tenant_id": str(tenant_id),
                "comment": "Cash and bank disclosures checked.",
            },
        )
        return_response = client.post(
            f"/engine/engagements/{engagement_id}/notes/17/return",
            headers={"Authorization": f"Bearer {reviewer_token}"},
            json={
                "tenant_id": str(tenant_id),
                "comment": "Add lender confirmation reference.",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert submit_response.status_code == 200
    assert submit_response.json()["note_review"]["note_17"]["status"] == "SUBMITTED"
    assert approve_response.status_code == 200
    assert approve_response.json()["note_review"]["note_17"]["status"] == "APPROVED"
    assert return_response.status_code == 200
    returned_note = return_response.json()["note_review"]["note_17"]
    assert returned_note["status"] == "CHANGES_REQUESTED"
    assert returned_note["comment"] == "Add lender confirmation reference."
    assert session.get(Engagement, engagement_id).status == EngagementStatus.DRAFT
    workflow_actions = {event["action"] for event in return_response.json()["workflow"]}
    assert workflow_actions == {"NOTE_SUBMITTED", "NOTE_APPROVED", "NOTE_CHANGES_REQUESTED"}


def test_preparer_can_submit_all_ready_notes_without_submitting_blocked_notes() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_engagement(session)
    engagement = session.get(Engagement, engagement_id)
    assert engagement is not None
    entity = session.get(ClientEntity, engagement.entity_id)
    assert entity is not None
    entity.nature_of_business = ""
    session.commit()
    access_token = create_access_token(user)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).post(
            f"/engine/engagements/{engagement_id}/notes/submit-ready",
            headers={"Authorization": f"Bearer {access_token}"},
            json={"comment": "All automatically prepared notes are ready."},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    assert payload["note_review"]["note_17"]["status"] == "SUBMITTED"
    assert payload["note_review"]["note_1"]["status"] == "DRAFT"
    assert any(event["action"] == "NOTE_SUBMITTED" for event in payload["workflow"])


def test_note_review_handoff_rejects_approved_engagement() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_engagement(session)
    engagement = session.get(Engagement, engagement_id)
    assert engagement is not None
    engagement.status = EngagementStatus.APPROVED
    engagement.approved_by = user.user_id
    session.commit()
    access_token = create_access_token(user)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).post(
            f"/engine/engagements/{engagement_id}/notes/17/submit-review",
            headers={"Authorization": f"Bearer {access_token}"},
            json={"tenant_id": str(tenant_id)},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 409


def test_note_review_approval_rejects_incomplete_note_data() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_engagement(session)
    access_token = create_access_token(
        _assign_reviewer(session, tenant_id=tenant_id, engagement_id=engagement_id)
    )

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).post(
            f"/engine/engagements/{engagement_id}/notes/3/approve",
            headers={"Authorization": f"Bearer {access_token}"},
            json={"tenant_id": str(tenant_id), "comment": "Reviewed."},
        )
        state_response = TestClient(app).get(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            params={"tenant_id": str(tenant_id)},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 422
    assert "Note 3 cannot be approved" in response.json()["detail"]
    assert "capital accounts require owner/partner schedule rows" in response.json()["detail"]
    assert "NOTE_3_OWNER_CAPITAL_SCHEDULE_REQUIRED" in response.json()["detail"]
    note_review = state_response.json()["note_review"]["note_3"]
    assert note_review["status"] == "DRAFT"
    assert note_review["approved_by"] is None


def test_note_section_review_handoff_is_persisted_under_note_review_sections() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_engagement(session)
    access_token = create_access_token(user)
    reviewer_token = create_access_token(
        _assign_reviewer(session, tenant_id=tenant_id, engagement_id=engagement_id)
    )

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        submit_response = client.post(
            f"/engine/engagements/{engagement_id}/notes/17/sections/cash_and_bank/submit-review",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "comment": "Cash and bank section prepared.",
            },
        )
        approve_response = client.post(
            f"/engine/engagements/{engagement_id}/notes/17/sections/cash_and_bank/approve",
            headers={"Authorization": f"Bearer {reviewer_token}"},
            json={
                "tenant_id": str(tenant_id),
                "comment": "Cash and bank section agrees to source schedule.",
            },
        )
        return_response = client.post(
            f"/engine/engagements/{engagement_id}/notes/17/sections/cash_and_bank/return",
            headers={"Authorization": f"Bearer {reviewer_token}"},
            json={
                "tenant_id": str(tenant_id),
                "comment": "Add vehicle block support.",
            },
        )
        invalid_response = client.post(
            f"/engine/engagements/{engagement_id}/notes/17/sections/bad.section/return",
            headers={"Authorization": f"Bearer {reviewer_token}"},
            json={"tenant_id": str(tenant_id)},
        )
    finally:
        app.dependency_overrides.clear()

    assert submit_response.status_code == 200
    section = submit_response.json()["note_review"]["note_17"]["sections"]["cash_and_bank"]
    assert section["status"] == "SUBMITTED"
    assert section["comment"] == "Cash and bank section prepared."
    assert approve_response.status_code == 200
    assert (
        approve_response.json()["note_review"]["note_17"]["sections"]["cash_and_bank"]["status"]
        == "APPROVED"
    )
    assert return_response.status_code == 200
    returned_section = return_response.json()["note_review"]["note_17"]["sections"]["cash_and_bank"]
    assert returned_section["status"] == "CHANGES_REQUESTED"
    assert returned_section["comment"] == "Add vehicle block support."
    workflow_actions = {event["action"] for event in return_response.json()["workflow"]}
    assert workflow_actions == {
        "SECTION_SUBMITTED",
        "SECTION_APPROVED",
        "SECTION_CHANGES_REQUESTED",
    }
    assert invalid_response.status_code == 422


def test_note_section_approval_rejects_incomplete_note_data() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_engagement(session)
    access_token = create_access_token(
        _assign_reviewer(session, tenant_id=tenant_id, engagement_id=engagement_id)
    )

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).post(
            f"/engine/engagements/{engagement_id}/notes/3/sections/note_3a/approve",
            headers={"Authorization": f"Bearer {access_token}"},
            json={"tenant_id": str(tenant_id), "comment": "Reviewed."},
        )
        state_response = TestClient(app).get(
            f"/engine/engagements/{engagement_id}/state",
            headers={"Authorization": f"Bearer {access_token}"},
            params={"tenant_id": str(tenant_id)},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 422
    assert "Note 3 cannot be approved" in response.json()["detail"]
    assert "NOTE_3_OWNER_CAPITAL_SCHEDULE_REQUIRED" in response.json()["detail"]
    sections = state_response.json()["note_review"]["note_3"]["sections"]
    assert "note_3a" not in sections


def test_note_review_workflow_enforces_processor_reviewer_separation() -> None:
    session = _session()
    tenant_id, _admin, engagement_id = _seed_engagement(session)
    processor = User(
        user_id=uuid4(),
        tenant_id=tenant_id,
        email="processor@example.test",
        name="Processor",
        role=UserRole.PROCESSOR,
    )
    reviewer = User(
        user_id=uuid4(),
        tenant_id=tenant_id,
        email="reviewer@example.test",
        name="Reviewer",
        role=UserRole.REVIEWER,
    )
    session.add_all([processor, reviewer])
    engagement = session.get(Engagement, engagement_id)
    assert engagement is not None
    engagement.assigned_processor_id = processor.user_id
    engagement.assigned_reviewer_id = reviewer.user_id
    session.commit()
    processor_token = create_access_token(processor)
    reviewer_token = create_access_token(reviewer)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        reviewer_submit_response = client.post(
            f"/engine/engagements/{engagement_id}/notes/17/submit-review",
            headers={"Authorization": f"Bearer {reviewer_token}"},
            json={"tenant_id": str(tenant_id)},
        )
        processor_submit_response = client.post(
            f"/engine/engagements/{engagement_id}/notes/17/submit-review",
            headers={"Authorization": f"Bearer {processor_token}"},
            json={"tenant_id": str(tenant_id), "comment": "Ready for review."},
        )
        processor_approve_response = client.post(
            f"/engine/engagements/{engagement_id}/notes/17/approve",
            headers={"Authorization": f"Bearer {processor_token}"},
            json={"tenant_id": str(tenant_id)},
        )
        reviewer_approve_response = client.post(
            f"/engine/engagements/{engagement_id}/notes/17/approve",
            headers={"Authorization": f"Bearer {reviewer_token}"},
            json={"tenant_id": str(tenant_id), "comment": "Reviewed."},
        )
    finally:
        app.dependency_overrides.clear()

    assert reviewer_submit_response.status_code == 403
    assert processor_submit_response.status_code == 200
    assert processor_submit_response.json()["note_review"]["note_17"]["status"] == "SUBMITTED"
    assert processor_approve_response.status_code == 403
    assert reviewer_approve_response.status_code == 200
    note_review = reviewer_approve_response.json()["note_review"]["note_17"]
    assert note_review["status"] == "APPROVED"
    assert note_review["submitted_by"] == str(processor.user_id)
    assert note_review["approved_by"] == str(reviewer.user_id)


def test_note_review_workflow_requires_assigned_processor_and_reviewer_when_set() -> None:
    session = _session()
    tenant_id, _admin, engagement_id = _seed_engagement(session)
    assigned_processor = User(
        user_id=uuid4(),
        tenant_id=tenant_id,
        email="assigned-processor@example.test",
        name="Assigned Processor",
        role=UserRole.PROCESSOR,
    )
    other_processor = User(
        user_id=uuid4(),
        tenant_id=tenant_id,
        email="other-processor@example.test",
        name="Other Processor",
        role=UserRole.PROCESSOR,
    )
    assigned_reviewer = User(
        user_id=uuid4(),
        tenant_id=tenant_id,
        email="assigned-reviewer@example.test",
        name="Assigned Reviewer",
        role=UserRole.REVIEWER,
    )
    other_reviewer = User(
        user_id=uuid4(),
        tenant_id=tenant_id,
        email="other-reviewer@example.test",
        name="Other Reviewer",
        role=UserRole.REVIEWER,
    )
    session.add_all([assigned_processor, other_processor, assigned_reviewer, other_reviewer])
    engagement = session.get(Engagement, engagement_id)
    assert engagement is not None
    engagement.assigned_processor_id = assigned_processor.user_id
    engagement.assigned_reviewer_id = assigned_reviewer.user_id
    session.commit()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        other_processor_submit_response = client.post(
            f"/engine/engagements/{engagement_id}/notes/17/submit-review",
            headers={"Authorization": f"Bearer {create_access_token(other_processor)}"},
            json={"tenant_id": str(tenant_id)},
        )
        assigned_processor_submit_response = client.post(
            f"/engine/engagements/{engagement_id}/notes/17/submit-review",
            headers={"Authorization": f"Bearer {create_access_token(assigned_processor)}"},
            json={"tenant_id": str(tenant_id), "comment": "Prepared by assigned user."},
        )
        other_reviewer_approve_response = client.post(
            f"/engine/engagements/{engagement_id}/notes/17/approve",
            headers={"Authorization": f"Bearer {create_access_token(other_reviewer)}"},
            json={"tenant_id": str(tenant_id)},
        )
        assigned_reviewer_approve_response = client.post(
            f"/engine/engagements/{engagement_id}/notes/17/approve",
            headers={"Authorization": f"Bearer {create_access_token(assigned_reviewer)}"},
            json={"tenant_id": str(tenant_id), "comment": "Reviewed by assigned user."},
        )
    finally:
        app.dependency_overrides.clear()

    assert other_processor_submit_response.status_code == 403
    assert other_processor_submit_response.json() == {
        "detail": "Only the assigned processor can perform this action."
    }
    assert assigned_processor_submit_response.status_code == 200
    assert other_reviewer_approve_response.status_code == 403
    assert other_reviewer_approve_response.json() == {
        "detail": "Only the assigned reviewer can perform this action."
    }
    assert assigned_reviewer_approve_response.status_code == 200
    note_review = assigned_reviewer_approve_response.json()["note_review"]["note_17"]
    assert note_review["submitted_by"] == str(assigned_processor.user_id)
    assert note_review["approved_by"] == str(assigned_reviewer.user_id)


def test_roll_forward_rejected_when_engagement_is_not_mutable() -> None:
    session = _session()
    tenant_id, user, prior_engagement_id, current_engagement_id = _seed_roll_forward_pair(session)
    access_token = create_access_token(user)
    current_engagement = session.get(Engagement, current_engagement_id)
    assert current_engagement is not None
    current_engagement.status = EngagementStatus.APPROVED
    session.commit()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).post(
            f"/engine/engagements/{current_engagement_id}/roll-forward",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "prior_engagement_id": str(prior_engagement_id),
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 409
    assert "Reopen it explicitly" in response.json()["detail"]


def test_roll_forward_copies_prior_year_state_and_marks_mappings_for_review() -> None:
    session = _session()
    tenant_id, user, prior_engagement_id, current_engagement_id = _seed_roll_forward_pair(session)
    access_token = create_access_token(user)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).post(
            f"/engine/engagements/{current_engagement_id}/roll-forward",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "prior_engagement_id": str(prior_engagement_id),
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    assert payload["meta"]["prior_engagement_id"] == str(prior_engagement_id)
    assert payload["entity"]["comparative_period"]["source"] == "PRIOR_ENGAGEMENT"
    prior_source = payload["source_data"]["prior_engagement_source"]
    assert prior_source["engagement_id"] == str(prior_engagement_id)
    assert prior_source["period_start"] == "2024-04-01"
    assert prior_source["period_end"] == "2025-03-31"
    prior_package = prior_source["source_packages"][0]
    assert UUID(prior_package["import_id"])
    assert prior_package["format"] == "TALLY_XML"
    assert prior_package["raw_file_retained"] is False
    assert prior_package["normalized_revision_sha256"] is None
    schedule_evidence = prior_source["schedule_evidence"]
    assert schedule_evidence["note_9_trade_payables"] == {
        "source_bill_count": 1,
        "outstanding_total": 12000.0,
        "source_channels": ["TALLY_XML"],
        "ageing_buckets": ["LESS_THAN_OR_EQUAL_6_MONTHS"],
    }
    assert schedule_evidence["note_16_trade_receivables"]["outstanding_total"] == 18000.0
    assert schedule_evidence["note_15_inventories"] == {
        "source_item_count": 1,
        "opening_value_total": 30000.0,
        "closing_value_total": 42000.0,
    }
    assert schedule_evidence["note_11_fixed_assets"] == {
        "source_asset_count": 1,
        "purchase_price_total": 150000.0,
        "current_value_total": 100000.0,
    }
    assert payload["notes"]["note_1"]["registration_details_narrative"] == "GST 29ABCDE1234F1Z5"
    assert payload["notes"]["note_2"]["revenue_recognition"] == "Recognised on transfer of control."

    assert payload["notes"]["note_3"]["note_3a"]["partners"][0]["opening_balance"] == 100000.0
    assert payload["notes"]["note_3"]["note_3a"]["partners"][0]["py_closing_balance"] == 100000.0
    assert payload["notes"]["note_5"]["borrowings"][0]["amount_py"] == 300000.0
    assert payload["notes"]["note_5"]["borrowings"][0]["repayment_terms"] == (
        "Repayable over 36 monthly instalments."
    )
    assert (
        payload["notes"]["note_11"]["tangible_assets"]["plant_and_equipment"][
            "gross_block_opening_cy"
        ]
        == 150000.0
    )
    assert (
        payload["notes"]["note_11"]["tangible_assets"]["plant_and_equipment"]["depn_opening_cy"]
        == 50000.0
    )
    assert payload["notes"]["note_12"]["investments"][0]["book_value_py"] == 75000.0
    assert payload["notes"]["note_12"]["investments"][0]["units_py"] == 750.0
    assert (
        payload["notes"]["note_15"]["inventory_breakup"]["categories"]["finished_goods"][
            "previous_year"
        ]
        == 42000.0
    )
    assert payload["notes"]["note_23"]["details"][0] == {
        "source": "manual",
        "description": "Staff bonus accrual",
        "category": "salaries_wages_bonus",
        "bucket": None,
        "amount_cy": 0.0,
        "amount_py": 8800.0,
    }
    assert payload["notes"]["note_27"]["contingent_liabilities_details"]["claims_not_acknowledged"][
        0
    ] == {
        "description": "Excise appeal",
        "amount_cy": 0.0,
        "amount_py": 125000.0,
    }
    related_party_transaction = payload["notes"]["note_28"]["related_party_details"][
        "transactions"
    ][0]
    assert related_party_transaction["party_name"] == "Ram Kumar"
    assert related_party_transaction["amount_cy"] == 0.0
    assert related_party_transaction["amount_py"] == 25000.0
    assert payload["notes"]["note_29"]["events_after_reporting_period"]["applicable"] is False
    assert payload["notes"]["note_30"]["segment_information"]["segments"][0]["revenue_cy"] == 0.0
    rolled_state = session.get(EngagementStateRecord, current_engagement_id)
    assert rolled_state is not None
    rolled_note_29 = rolled_state.notes_json["schedules"]["note_29"][
        "events_after_reporting_period"
    ]
    assert (
        rolled_note_29["prior_year_events"]["non_adjusting_events"][0]["description"]
        == "New branch opened after year end"
    )
    rolled_segment = rolled_state.notes_json["schedules"]["note_30"]["segment_information"][
        "segments"
    ][0]
    assert rolled_segment["revenue_py"] == 500000
    assert rolled_segment["liabilities_py"] == 120000
    rolled_note_23 = rolled_state.notes_json["schedules"]["note_23"]["employee_benefits"][0]
    assert rolled_note_23["amount_cy"] == 0
    assert rolled_note_23["amount_py"] == 8800
    rolled_note_16 = rolled_state.notes_json["schedules"]["note_16"]
    assert "source_bill_count" not in rolled_note_16
    assert "source_bills" not in rolled_note_16["ageing"]["sections"]["not_due_over_six_months"]
    assert payload["entity"]["signatories"][0]["name"] == "Ram Kumar"
    assert payload["entity"]["signatories"][0]["date"] is None
    assert payload["entity"]["ca_details"]["udin"] is None
    rolled_mapping = payload["classification"]["mappings"][0]
    assert rolled_mapping["ledger_name"] == "Capital Account"
    assert rolled_mapping["icai_note"] == "NOTE_3A_CAPITAL"
    assert rolled_mapping["classification_source"] == "PRIOR_YEAR"
    assert rolled_mapping["confirmed"] is False
    assert session.get(Engagement, current_engagement_id).prior_engagement_id == prior_engagement_id


def test_roll_forward_supersedes_replaced_uploaded_comparative_version() -> None:
    session = _session()
    tenant_id, user, prior_engagement_id, current_engagement_id = _seed_roll_forward_pair(session)
    version = ComparativeSourceVersion(
        version_id=uuid4(),
        analysis_id=uuid4(),
        tenant_id=tenant_id,
        engagement_id=current_engagement_id,
        version_number=1,
        source_format="XLSX",
        parser_version="source-analysis-v1",
        normalized_sha256_hex="a" * 64,
        expected_period_start=date(2024, 4, 1),
        expected_period_end=date(2025, 3, 31),
        selected_period_start=date(2024, 4, 1),
        selected_period_end=date(2025, 3, 31),
        currency="INR",
        presentation_unit="RUPEES",
        facts_json=[],
        edits_json=[],
        validations_json=[],
        declaration="Sanitized comparative declaration.",
        status=ComparativeVersionStatus.REVIEWER_APPROVED,
        prepared_by=user.user_id,
    )
    current_state = EngagementStateRecord(
        engagement_id=current_engagement_id,
        tenant_id=tenant_id,
        comparative_source="UPLOADED_STATEMENTS",
        notes_json={"comparative_source_version_id": str(version.version_id)},
        updated_by=user.user_id,
    )
    session.add_all([version, current_state])
    session.commit()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).post(
            f"/engine/engagements/{current_engagement_id}/roll-forward",
            headers={"Authorization": f"Bearer {create_access_token(user)}"},
            json={
                "tenant_id": str(tenant_id),
                "prior_engagement_id": str(prior_engagement_id),
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200, response.text
    session.refresh(version)
    assert version.status == ComparativeVersionStatus.SUPERSEDED
    assert (
        session.scalar(
            select(EngagementWorkflowEvent).where(
                EngagementWorkflowEvent.tenant_id == tenant_id,
                EngagementWorkflowEvent.engagement_id == current_engagement_id,
                EngagementWorkflowEvent.action == "COMPARATIVE_SUPERSEDED",
            )
        )
        is not None
    )


def test_roll_forward_candidates_and_preview_are_read_only() -> None:
    session = _session()
    tenant_id, user, prior_engagement_id, current_engagement_id = _seed_roll_forward_pair(session)
    access_token = create_access_token(user)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        candidates_response = client.get(
            f"/engine/engagements/{current_engagement_id}/roll-forward/candidates",
            headers={"Authorization": f"Bearer {access_token}"},
            params={"tenant_id": str(tenant_id)},
        )
        preview_response = client.post(
            f"/engine/engagements/{current_engagement_id}/roll-forward/preview",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "prior_engagement_id": str(prior_engagement_id),
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert candidates_response.status_code == 200
    assert candidates_response.json()["candidates"] == [
        {
            "engagement_id": str(prior_engagement_id),
            "period_start": "2024-04-01",
            "period_end": "2025-03-31",
            "status": "DRAFT",
            "is_recommended": True,
        }
    ]
    assert preview_response.status_code == 200
    preview = preview_response.json()
    assert preview["current_state_will_be_mutated"] is False
    assert preview["will_set_comparative_source"] == "PRIOR_ENGAGEMENT"
    assert preview["prior_engagement_source"]["engagement_id"] == str(prior_engagement_id)
    assert preview["prior_engagement_source"]["source_packages"][0]["raw_file_retained"] is False
    assert (
        preview["prior_engagement_source"]["schedule_evidence"]["note_16_trade_receivables"][
            "source_bill_count"
        ]
        == 1
    )
    assert (
        preview["prior_engagement_source"]["schedule_evidence"]["note_15_inventories"][
            "closing_value_total"
        ]
        == 42000.0
    )
    assert preview["setup_changes"]["rounding_basis"] == {
        "from": "FULL_RUPEES",
        "to": "THOUSANDS",
    }
    assert preview["note_schedule_sections_to_copy"] == [
        "note_11",
        "note_12",
        "note_15",
        "note_16",
        "note_23",
        "note_27",
        "note_28",
        "note_29",
        "note_3",
        "note_30",
        "note_5",
    ]
    assert preview["note_schedule_sections_requiring_current_year_update"]["note_16"] == [
        "current-year receivable ageing evidence"
    ]
    assert preview["note_schedule_sections_requiring_current_year_update"]["note_23"] == [
        "current-year employee benefit lines"
    ]
    assert preview["classification_mapping_preview"]["matched_mapping_count"] == 1
    assert preview["classification_mapping_preview"]["matches"] == [
        {
            "ledger_name": "Capital Account",
            "from_icai_note": "UNCLASSIFIED",
            "to_icai_note": "NOTE_3A_CAPITAL",
            "to_icai_subclassification": None,
        }
    ]
    current = session.get(Engagement, current_engagement_id)
    assert current.prior_engagement_id is None
    state = session.get(EngagementStateRecord, current_engagement_id)
    assert state is None
    current_mapping = (
        session.query(LedgerClassification).filter_by(engagement_id=current_engagement_id).one()
    )
    assert current_mapping.icai_note == "UNCLASSIFIED"
    assert current_mapping.classification_source == ClassificationSource.UNCLASSIFIED


def test_roll_forward_candidates_recommend_the_latest_prior_period() -> None:
    session = _session()
    tenant_id, user, actual_prior_id, current_engagement_id = _seed_roll_forward_pair(session)
    access_token = create_access_token(user)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).get(
            f"/engine/engagements/{current_engagement_id}/roll-forward/candidates",
            headers={"Authorization": f"Bearer {access_token}"},
            params={"tenant_id": str(tenant_id)},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json()["candidates"] == [
        {
            "engagement_id": str(actual_prior_id),
            "period_start": "2024-04-01",
            "period_end": "2025-03-31",
            "status": "DRAFT",
            "is_recommended": True,
        },
    ]


def _seed_engagement(session: Session) -> tuple[UUID, User, UUID]:
    tenant_id = uuid4()
    user_id = uuid4()
    entity_id = uuid4()
    engagement_id = uuid4()
    ingestion_id = uuid4()
    session.add(Tenant(tenant_id=tenant_id, firm_name="NCE Test Firm"))
    user = User(
        user_id=user_id,
        tenant_id=tenant_id,
        email="ca-state@example.test",
        name="CA State",
        role="firm_admin",
    )
    session.add(user)
    session.add(
        ClientEntity(
            entity_id=entity_id,
            tenant_id=tenant_id,
            name="M/s State Traders",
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
            sha256_hex="1" * 64,
            byte_size=256,
            imported_by=user_id,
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
                bill_date=date(2025, 9, 1),
                due_date=date(2025, 10, 1),
                outstanding_amount=Decimal("1500.00"),
                source_channel="TALLY_XML",
                ageing_days=182,
                ageing_bucket="LESS_THAN_OR_EQUAL_6_MONTHS",
            ),
            BillOutstandingRecord(
                ingestion_id=ingestion_id,
                tenant_id=tenant_id,
                engagement_id=engagement_id,
                direction="PAYABLE",
                party_name="MSME Supplier",
                bill_number="S-1",
                bill_date=date(2025, 8, 1),
                due_date=date(2025, 9, 15),
                outstanding_amount=Decimal("2500.00"),
                source_channel="TALLY_XML",
                ageing_days=197,
                ageing_bucket="MORE_THAN_6_MONTHS",
                is_msme=True,
            ),
            StockSummaryRecord(
                ingestion_id=ingestion_id,
                tenant_id=tenant_id,
                engagement_id=engagement_id,
                item_name="Finished Goods",
                stock_group="Trading Stock",
                opening_qty=Decimal("10.00"),
                opening_value=Decimal("1000.00"),
                closing_qty=Decimal("12.00"),
                closing_value=Decimal("1200.00"),
            ),
        ]
    )
    ledger = NormalizedLedger(
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion_id,
        ledger_name="Capital Account",
        source_parent_group="Capital Account",
        source_account_type=None,
        opening_balance=Decimal("0.00"),
        closing_balance=Decimal("100000.00"),
    )
    session.add(ledger)
    session.flush()
    cash_ledger = NormalizedLedger(
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion_id,
        ledger_name="Cash-in-Hand",
        source_parent_group="Cash-in-Hand",
        source_account_type=None,
        opening_balance=Decimal("0.00"),
        closing_balance=Decimal("-100000.00"),
    )
    session.add(cash_ledger)
    session.flush()
    session.add(
        LedgerClassification(
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            ledger_id=ledger.ledger_id,
            ledger_name=ledger.ledger_name,
            icai_note="NOTE_3A_CAPITAL",
            icai_subclassification=None,
            confidence=ClassificationConfidence.HIGH,
            classification_source=ClassificationSource.TALLY_GROUP,
            confirmed=True,
            requires_review=False,
            reason="Tally group mapping.",
            closing_balance=ledger.closing_balance,
            balance_nature="credit",
        )
    )
    session.add(
        LedgerClassification(
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            ledger_id=cash_ledger.ledger_id,
            ledger_name=cash_ledger.ledger_name,
            icai_note="NOTE_17_CASH_AND_BANK",
            icai_subclassification=None,
            confidence=ClassificationConfidence.HIGH,
            classification_source=ClassificationSource.TALLY_GROUP,
            confirmed=True,
            requires_review=False,
            reason="Tally group mapping.",
            closing_balance=cash_ledger.closing_balance,
            balance_nature="debit",
        )
    )
    session.commit()
    return tenant_id, user, engagement_id


def _assign_reviewer(session: Session, *, tenant_id: UUID, engagement_id: UUID) -> User:
    reviewer = User(
        user_id=uuid4(),
        tenant_id=tenant_id,
        email=f"reviewer-{uuid4()}@example.test",
        name="Reviewer",
        role=UserRole.REVIEWER,
    )
    session.add(reviewer)
    engagement = session.get(Engagement, engagement_id)
    assert engagement is not None
    engagement.assigned_reviewer_id = reviewer.user_id
    session.commit()
    return reviewer


def _seed_empty_engagement(session: Session) -> tuple[UUID, User, UUID]:
    tenant_id = uuid4()
    user_id = uuid4()
    entity_id = uuid4()
    engagement_id = uuid4()
    session.add(Tenant(tenant_id=tenant_id, firm_name="NCE Test Firm"))
    user = User(
        user_id=user_id,
        tenant_id=tenant_id,
        email="ca-empty-state@example.test",
        name="CA State",
        role="firm_admin",
    )
    session.add(user)
    session.add(
        ClientEntity(
            entity_id=entity_id,
            tenant_id=tenant_id,
            name="M/s Empty State Traders",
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
    return tenant_id, user, engagement_id


def _seed_roll_forward_pair(session: Session) -> tuple[UUID, User, UUID, UUID]:
    tenant_id = uuid4()
    user_id = uuid4()
    entity_id = uuid4()
    prior_engagement_id = uuid4()
    current_engagement_id = uuid4()
    prior_ingestion_id = uuid4()
    current_ingestion_id = uuid4()
    session.add(Tenant(tenant_id=tenant_id, firm_name="NCE Roll Forward Firm"))
    user = User(
        user_id=user_id,
        tenant_id=tenant_id,
        email="ca-roll@example.test",
        name="CA Roll",
        role="firm_admin",
    )
    session.add(user)
    session.add(
        ClientEntity(
            entity_id=entity_id,
            tenant_id=tenant_id,
            name="M/s Roll Traders",
            constitution="PROPRIETORSHIP",
            nature_of_business="Trading",
        )
    )
    session.add_all(
        [
            Engagement(
                engagement_id=prior_engagement_id,
                tenant_id=tenant_id,
                entity_id=entity_id,
                period_start=date(2024, 4, 1),
                period_end=date(2025, 3, 31),
                created_by=user_id,
            ),
            Engagement(
                engagement_id=current_engagement_id,
                tenant_id=tenant_id,
                entity_id=entity_id,
                period_start=date(2025, 4, 1),
                period_end=date(2026, 3, 31),
                created_by=user_id,
            ),
        ]
    )
    session.add_all(
        [
            EngagementStateRecord(
                engagement_id=prior_engagement_id,
                tenant_id=tenant_id,
                comparative_source="NONE",
                rounding_basis="THOUSANDS",
                is_first_year=False,
                is_msme=True,
                as18_as28_exempt=True,
                as22_deferred_tax_exemption_availed=False,
                cash_flow_included=False,
                updated_by=user_id,
                notes_json={
                    "note_1": {"registration_details_narrative": "GST 29ABCDE1234F1Z5"},
                    "note_2": {
                        "revenue_recognition": "Recognised on transfer of control.",
                    },
                    "schedules": {
                        "note_3": {
                            "note_3a": {
                                "partners": [
                                    {
                                        "name": "Ram Kumar",
                                        "profit_share_pct": 100,
                                        "opening_balance": 75000,
                                        "capital_introduced": 25000,
                                        "closing_balance": 100000,
                                    }
                                ],
                                "total_closing_cy": 100000,
                            }
                        },
                        "note_5": {
                            "borrowings": [
                                {
                                    "lender_name": "State Bank Term Loan",
                                    "classification": "long_term",
                                    "security_status": "secured",
                                    "amount_cy": 300000,
                                    "security_terms": "Hypothecation of plant.",
                                    "repayment_terms": ("Repayable over 36 monthly instalments."),
                                }
                            ]
                        },
                        "note_11": {
                            "tangible_assets": {
                                "plant_and_equipment": {
                                    "gross_block_opening_cy": 120000,
                                    "gross_block_additions_cy": 30000,
                                    "gross_block_deductions_cy": 0,
                                    "gross_block_closing_cy": 150000,
                                    "depn_opening_cy": 35000,
                                    "depn_charge_cy": 15000,
                                    "depn_deductions_cy": 0,
                                    "depn_closing_cy": 50000,
                                    "net_block_cy": 100000,
                                }
                            }
                        },
                        "note_12": {
                            "investments": [
                                {
                                    "description": "ABC Mutual Fund",
                                    "section": "current",
                                    "quotation": "quoted",
                                    "category": "mutual_funds",
                                    "units_cy": 750,
                                    "book_value_cy": 75000,
                                    "market_value_cy": 78000,
                                    "provision_for_diminution_cy": 0,
                                }
                            ],
                            "aggregate_disclosures": {
                                "quoted_amount_cy": 75000,
                                "quoted_market_value_cy": 78000,
                            },
                        },
                        "note_15": {
                            "inventory_breakup": {
                                "categories": {
                                    "finished_goods": {"current_year": 42000},
                                    "stock_in_trade": {"current_year": 18000},
                                },
                            }
                        },
                        "note_16": {
                            "source_bill_count": 1,
                            "ageing": {
                                "sections": {
                                    "not_due_over_six_months": {
                                        "source_bills": [
                                            {
                                                "party_name": "Prior Customer",
                                                "amount_cy": 18000,
                                            }
                                        ],
                                        "unsecured_considered_good": {
                                            "current_year": 18000,
                                        },
                                    }
                                }
                            },
                        },
                        "note_23": {
                            "employee_benefits": [
                                {
                                    "description": "Staff bonus accrual",
                                    "category": "salaries_wages_bonus",
                                    "amount_cy": 8800,
                                }
                            ]
                        },
                        "note_27": {
                            "contingent_liabilities_details": {
                                "applicable": True,
                                "claims_not_acknowledged": [
                                    {
                                        "description": "Excise appeal",
                                        "amount_cy": 125000,
                                    }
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
                                        "amount_cy": 25000,
                                    }
                                ],
                                "no_transactions": False,
                            }
                        },
                        "note_29": {
                            "events_after_reporting_period": {
                                "applicable": True,
                                "non_adjusting_events": [
                                    {
                                        "description": "New branch opened after year end",
                                        "financial_effect": "Not material",
                                        "amount_cy": 0,
                                    }
                                ],
                            }
                        },
                        "note_30": {
                            "segment_information": {
                                "applicable": True,
                                "primary_basis": "Business segments",
                                "segments": [
                                    {
                                        "name": "Trading",
                                        "revenue_cy": 500000,
                                        "result_cy": 60000,
                                        "assets_cy": 350000,
                                        "liabilities_cy": 120000,
                                    }
                                ],
                            }
                        },
                    },
                },
            ),
            EngagementComplianceProfile(
                engagement_id=prior_engagement_id,
                tenant_id=tenant_id,
                entity_signatory_name="Ram Kumar",
                entity_signatory_designation="Proprietor",
                entity_signing_place="Bengaluru",
                entity_signing_date=date(2025, 7, 1),
                ca_name="CA Reviewer",
                ca_membership_number="123456",
                firm_registration_number="012345S",
                ca_signing_place="Bengaluru",
                ca_signing_date=date(2025, 7, 1),
                udin="25123456BMTEST1234",
                updated_by=user_id,
            ),
        ]
    )
    session.add_all(
        [
            RawIngestion(
                ingestion_id=prior_ingestion_id,
                tenant_id=tenant_id,
                engagement_id=prior_engagement_id,
                source_channel=SourceChannel.TALLY_XML,
                status="VALIDATED",
                file_name="prior.xml",
                object_key="raw/prior.xml",
                sha256_hex="3" * 64,
                byte_size=256,
                imported_by=user_id,
            ),
            RawIngestion(
                ingestion_id=current_ingestion_id,
                tenant_id=tenant_id,
                engagement_id=current_engagement_id,
                source_channel=SourceChannel.TALLY_XML,
                status="VALIDATED",
                file_name="current.xml",
                object_key="raw/current.xml",
                sha256_hex="4" * 64,
                byte_size=256,
                imported_by=user_id,
            ),
        ]
    )
    prior_ledger = NormalizedLedger(
        tenant_id=tenant_id,
        engagement_id=prior_engagement_id,
        ingestion_id=prior_ingestion_id,
        ledger_name="Capital Account",
        source_parent_group="Capital Account",
        source_account_type=None,
        opening_balance=Decimal("75000.00"),
        closing_balance=Decimal("100000.00"),
    )
    current_ledger = NormalizedLedger(
        tenant_id=tenant_id,
        engagement_id=current_engagement_id,
        ingestion_id=current_ingestion_id,
        ledger_name="Capital Account",
        source_parent_group="Capital Account",
        source_account_type=None,
        opening_balance=Decimal("100000.00"),
        closing_balance=Decimal("110000.00"),
    )
    session.add_all([prior_ledger, current_ledger])
    session.flush()
    session.add_all(
        [
            LedgerClassification(
                tenant_id=tenant_id,
                engagement_id=prior_engagement_id,
                ledger_id=prior_ledger.ledger_id,
                ledger_name=prior_ledger.ledger_name,
                icai_note="NOTE_3A_CAPITAL",
                icai_subclassification=None,
                confidence=ClassificationConfidence.HIGH,
                classification_source=ClassificationSource.USER_MANUAL,
                confirmed=True,
                requires_review=False,
                reason="Prior year confirmed by reviewer.",
                closing_balance=prior_ledger.closing_balance,
                balance_nature="credit",
                reviewed_by=user_id,
            ),
            LedgerClassification(
                tenant_id=tenant_id,
                engagement_id=current_engagement_id,
                ledger_id=current_ledger.ledger_id,
                ledger_name=current_ledger.ledger_name,
                icai_note="UNCLASSIFIED",
                icai_subclassification=None,
                confidence=ClassificationConfidence.LOW,
                classification_source=ClassificationSource.UNCLASSIFIED,
                confirmed=False,
                requires_review=True,
                reason="Awaiting roll-forward.",
                closing_balance=current_ledger.closing_balance,
                balance_nature="credit",
            ),
        ]
    )
    session.add_all(
        [
            BillOutstandingRecord(
                ingestion_id=prior_ingestion_id,
                tenant_id=tenant_id,
                engagement_id=prior_engagement_id,
                direction="RECEIVABLE",
                party_name="Prior Customer",
                bill_number="PY-AR-1",
                bill_date=date(2025, 1, 15),
                due_date=date(2025, 2, 15),
                outstanding_amount=Decimal("18000.00"),
                source_channel="TALLY_XML",
                ageing_days=45,
                ageing_bucket="LESS_THAN_OR_EQUAL_6_MONTHS",
            ),
            BillOutstandingRecord(
                ingestion_id=prior_ingestion_id,
                tenant_id=tenant_id,
                engagement_id=prior_engagement_id,
                direction="PAYABLE",
                party_name="Prior Supplier",
                bill_number="PY-AP-1",
                bill_date=date(2025, 1, 20),
                due_date=date(2025, 2, 20),
                outstanding_amount=Decimal("12000.00"),
                source_channel="TALLY_XML",
                ageing_days=40,
                ageing_bucket="LESS_THAN_OR_EQUAL_6_MONTHS",
                is_msme=True,
            ),
            StockSummaryRecord(
                ingestion_id=prior_ingestion_id,
                tenant_id=tenant_id,
                engagement_id=prior_engagement_id,
                item_name="Prior Finished Goods",
                stock_group="Finished Goods",
                opening_value=Decimal("30000.00"),
                closing_value=Decimal("42000.00"),
            ),
            ZohoAssetReferenceRecord(
                ingestion_id=prior_ingestion_id,
                tenant_id=tenant_id,
                engagement_id=prior_engagement_id,
                asset_name="Prior Plant Register",
                asset_number="PY-FA-1",
                purchase_price=Decimal("150000.00"),
                current_value=Decimal("100000.00"),
                purchase_date=date(2024, 4, 1),
                depreciation_type="SLM",
                asset_account_id="fixed-assets",
            ),
        ]
    )
    session.commit()
    return tenant_id, user, prior_engagement_id, current_engagement_id


def test_trial_balance_summary_attributes_to_ingestion_owning_the_ledgers() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_engagement(session)
    seeded_ingestion = session.scalars(select(RawIngestion)).one()
    seeded_ingestion.imported_at = datetime(2026, 6, 1, tzinfo=UTC)
    latest_ingestion_id = uuid4()
    session.add(
        RawIngestion(
            ingestion_id=latest_ingestion_id,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            source_channel=SourceChannel.TALLY_XML,
            status="VALIDATED",
            file_name="trial-balance-v2.xml",
            object_key="raw/trial-balance-v2.xml",
            sha256_hex="2" * 64,
            byte_size=256,
            imported_by=user.user_id,
            imported_at=datetime(2026, 7, 1, tzinfo=UTC),
        )
    )
    for ledger in session.scalars(select(NormalizedLedger)).all():
        ledger.ingestion_id = latest_ingestion_id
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
    summary = response.json()["source_data"]["trial_balance_summary"]
    assert summary["normalized_revision_sha256"] is None


def test_note_content_edit_invalidates_section_review_approvals() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_engagement(session)
    state = EngagementStateRecord(
        engagement_id=engagement_id,
        tenant_id=tenant_id,
        comparative_source="NONE",
        rounding_basis="FULL_RUPEES",
        is_first_year=False,
        is_msme=False,
        as18_as28_exempt=False,
        as22_deferred_tax_exemption_availed=False,
        cash_flow_included=False,
    )
    session.add(state)
    state.notes_json = {
        "note_2": {"basis_of_preparation": "Approved basis."},
        "review": {
            "note_2": {
                "status": "APPROVED",
                "approved_by": str(user.user_id),
                "approved_at": "2026-06-01T00:00:00+00:00",
                "sections": {
                    "note_2a": {
                        "status": "APPROVED",
                        "approved_by": str(user.user_id),
                        "approved_at": "2026-06-01T00:00:00+00:00",
                    },
                    "note_2b": {"status": "DRAFT"},
                },
            }
        },
    }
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
                "note_2": {
                    "basis_of_preparation": "Changed after approval.",
                },
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    note_review = response.json()["note_review"]["note_2"]
    assert note_review["status"] == "DRAFT"
    assert note_review["approved_by"] is None
    reset_section = note_review["sections"]["note_2a"]
    assert reset_section["status"] == "DRAFT"
    assert reset_section["approved_by"] is None
    assert reset_section["approved_at"] is None
    assert "invalidated" in reset_section["comment"]
    assert note_review["sections"]["note_2b"]["status"] == "DRAFT"


def _msme_criteria(is_msme: bool) -> dict:
    return {
        "securities_not_listed": True,
        "not_bank_fi_insurance": True,
        "turnover_crore": 40 if is_msme else 300,
        "borrowings_crore": 8,
        "not_holding_subsidiary_of_non_msme": True,
    }


def _session() -> Session:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()
