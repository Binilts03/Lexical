from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from io import BytesIO
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.auth import create_access_token
from app.api.ingestions import get_object_storage
from app.application import export_generation
from app.application.engagement_state import build_engagement_state, upsert_engagement_state
from app.application.export_generation import MANDATORY_IMPORT_NOTICE, validate_export_readiness
from app.application.ingestion import InMemoryObjectStorage
from app.domain.schema_registry import validate_engagement_state
from app.main import app
from app.persistence.models import (
    Base,
    ClassificationConfidence,
    ClassificationSource,
    ClientEntity,
    Engagement,
    EngagementComplianceProfile,
    EngagementStateRecord,
    EngagementStatus,
    ExportMode,
    GeneratedExport,
    LedgerClassification,
    NormalizedLedger,
    RawIngestion,
    SourceChannel,
    StatementBasis,
    Tenant,
    User,
)
from app.persistence.session import get_session


def _stub_pdf_converter(monkeypatch) -> list[bytes]:
    converted_workbooks: list[bytes] = []

    def fake_converter(content: bytes) -> bytes:
        load_workbook(BytesIO(content), data_only=False)
        converted_workbooks.append(content)
        return b"%PDF-1.4\n% converted from generated workbook\n%%EOF"

    monkeypatch.setattr(
        export_generation,
        "_convert_xlsx_bytes_to_pdf_bytes",
        fake_converter,
    )
    return converted_workbooks


def test_export_api_generates_downloadable_draft_xlsx_with_validation_sheets() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_exportable_engagement(session)
    engagement = session.get(Engagement, engagement_id)
    assert engagement is not None
    engagement.statement_basis = StatementBasis.PROJECTED
    session.commit()
    access_token = create_access_token(user)
    storage = InMemoryObjectStorage()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        client = TestClient(app)
        response = client.post(
            f"/engine/engagements/{engagement_id}/exports",
            headers={"Authorization": f"Bearer {access_token}"},
            data={
                "tenant_id": str(tenant_id),
                "export_format": "XLSX",
                "mode": "DRAFT",
            },
        )
        payload = response.json()
        assert response.status_code == 201, payload
        download_response = client.get(
            f"/engine/exports/{payload['export_id']}/download",
            headers={"Authorization": f"Bearer {access_token}"},
            params={
                "tenant_id": str(tenant_id),
                "engagement_id": str(engagement_id),
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 201
    assert payload["status"] == "GENERATED"
    assert payload["export_format"] == "XLSX"
    assert "_PROJECTED_DRAFT.xlsx" in payload["file_name"]
    assert payload["object_key"] in storage.objects
    assert len(payload["sha256_hex"]) == 64
    assert len(payload["canonical_state_sha256"]) == 64
    assert len(payload["source_package_sha256"]) == 64
    assert session.scalar(select(GeneratedExport)) is not None
    assert download_response.status_code == 200
    canonical_state = build_engagement_state(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )
    validate_engagement_state(canonical_state)
    export_state = canonical_state["export"]["exports"][0]
    assert export_state["object_key"] == payload["object_key"]
    assert export_state["byte_size"] == payload["byte_size"]
    assert export_state["validation_summary"]
    assert export_state["generated_by"] == str(user.user_id)
    assert export_state["sha256_hex"] == payload["sha256_hex"]
    assert export_state["canonical_state_sha256"] == (payload["canonical_state_sha256"])
    assert export_state["source_package_sha256"] == payload["source_package_sha256"]
    version_summary = canonical_state["export"]["version_summary"]
    assert version_summary["source_package_changed_since_latest_export"] is False
    assert version_summary["canonical_state_changed_since_latest_export"] is False
    workbook = load_workbook(BytesIO(download_response.content), data_only=False)
    assert workbook.sheetnames == [
        "Note",
        "Balance Sheet",
        "Statement of P&L",
        "Note 1 to 3",
        "Notes to BS 4 to 6",
        "Notes to BS 7 to 10",
        "Notes to BS 11",
        "Notes to BS 12 to 18",
        "Notes to P & L 19 to 26",
        "Compliance Exception Memo",
        "Canonical Note Detail",
        "Classification Review",
        "Validation Gates",
    ]
    assert workbook["Canonical Note Detail"].sheet_state == "hidden"
    assert workbook["Classification Review"].sheet_state == "hidden"
    assert workbook["Validation Gates"].sheet_state == "hidden"
    assert all(sheet.oddHeader.center.text == "DRAFT" for sheet in workbook.worksheets)
    assert all("DRAFT" in str(sheet.oddFooter.center.text) for sheet in workbook.worksheets)
    assert workbook["Note"]["A1"].value == "Projected Financial Statements for Non-Corporate Entity"
    assert workbook["Note"]["B9"].value == "Working draft generated in Lexical"
    assert "Important Notice to Preparers" in str(workbook["Note"]["B11"].value)
    assert "actual results may differ materially" in str(workbook["Note"]["B12"].value)
    assert workbook["Balance Sheet"]["A2"].value.startswith("Projected Balance Sheet")
    assert workbook["Statement of P&L"]["A2"].value.startswith(
        "Projected Statement of Profit and Loss"
    )
    assert workbook["Note 1 to 3"]["A5"].value == "Note - 1 Brief about the entity"
    assert workbook["Note 1 to 3"]["A7"].value == "Note - 2 Significant Accounting Policies"
    note_1_to_3_values = [
        cell.value for row in workbook["Note 1 to 3"].iter_rows(values_only=False) for cell in row
    ]
    assert "Note - 3 Proprietor's Capital Account" in note_1_to_3_values
    note_1_to_3_values = [
        cell.value for row in workbook["Note 1 to 3"].iter_rows(values_only=False) for cell in row
    ]
    assert "Ram Kumar" in note_1_to_3_values
    assert workbook["Notes to BS 12 to 18"]["A5"].value == "='Balance Sheet'!C33"
    assert workbook["Notes to BS 12 to 18"]["B5"].value == "Investments - Non Current and Current"
    assert workbook["Notes to P & L 19 to 26"]["A5"].value == "='Statement of P&L'!C6"
    assert workbook["Notes to P & L 19 to 26"]["B5"].value == "Revenue from operations"
    assert workbook["Balance Sheet"]["B5"].value == "OWNERS' FUNDS AND LIABILITIES"
    assert workbook["Balance Sheet"]["B24"].value == "Total"
    assert workbook["Balance Sheet"]["D24"].value == "=D11+D17+D23"
    assert workbook["Balance Sheet"]["B46"].value == "Total"
    assert workbook["Balance Sheet"]["D46"].value == "=D37+D45"
    assert workbook["Statement of P&L"]["B8"].value == "Total Income (I+II)"
    assert workbook["Statement of P&L"]["D8"].value == "=D6+D7"
    assert workbook["Statement of P&L"]["D44"].value == "=D38+D42"
    assert workbook["Classification Review"]["A3"].value == "Capital Account"
    assert workbook["Validation Gates"]["B3"].value == "PASS"


def test_export_api_generates_management_representation_letter_from_state() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_exportable_engagement(session)
    access_token = create_access_token(user)
    state = session.get(EngagementStateRecord, engagement_id)
    assert state is not None
    notes_json = dict(state.notes_json or {})
    schedules = dict(notes_json.get("schedules", {}))
    schedules["note_15"] = {
        "inventory_breakup": {"categories": {"finished_goods": {"current_year": 25000}}}
    }
    schedules["note_28"] = {
        "related_party_details": {
            "applicable": True,
            "parties": [{"name": "Ram Kumar", "relationship": "Proprietor"}],
            "transactions": [{"party_name": "Ram Kumar", "amount_cy": 5000}],
        }
    }
    notes_json["schedules"] = schedules
    state.notes_json = notes_json
    session.commit()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        response = client.get(
            f"/engine/engagements/{engagement_id}/management-representation-letter",
            headers={"Authorization": f"Bearer {access_token}"},
            params={"tenant_id": str(tenant_id)},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    body = response.text
    assert "Management Representation Letter" in body
    assert "inventory" in body.lower()
    assert "cash and bank balances" in body.lower()
    assert "related party" in body.lower()
    assert "subsequent events" in body.lower()
    assert "fraud" in body.lower()
    assert "going concern" in body.lower()
    assert "litigation and claims" in body.lower()
    assert "management signatory" in body.lower()
    assert "\n\n\n" not in body
    assert "independent auditor" not in body.lower()


def test_balance_sheet_uses_split_previous_year_note_totals() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_exportable_engagement(session)
    access_token = create_access_token(user)
    storage = InMemoryObjectStorage()
    state = session.get(EngagementStateRecord, engagement_id)
    assert state is not None
    notes_json = dict(state.notes_json or {})
    note_2 = dict(notes_json.get("note_2", {}))
    note_2["borrowing_costs_policy"] = "Borrowing costs are recognised in accordance with AS 16."
    notes_json["note_2"] = note_2
    schedules = dict(notes_json.get("schedules", {}))
    schedules["note_5"] = {
        "borrowings": [
            {
                "lender_name": "State Bank Term Loan",
                "classification": "long_term",
                "security_status": "secured",
                "borrowing_kind": "term_loan",
                "lender_type": "banks",
                "amount_cy": 0,
                "amount_py": 70000,
                "security_terms": "Secured by hypothecation of machinery.",
                "repayment_terms": "Repayable in 36 monthly instalments.",
            },
            {
                "lender_name": "Bank OD",
                "classification": "short_term",
                "security_status": "secured",
                "borrowing_kind": "loan_repayable_on_demand",
                "lender_type": "banks",
                "amount_cy": 0,
                "amount_py": 30000,
                "security_terms": "Secured by stock.",
                "repayment_terms": "Repayable on demand.",
            },
        ]
    }
    schedules["note_12"] = {
        "investments": [
            {
                "description": "Long-term mutual fund",
                "section": "non_current",
                "category": "mutual_funds",
                "quotation": "unquoted",
                "book_value_cy": 0,
                "book_value_py": 12000,
            },
            {
                "description": "Liquid fund",
                "section": "current",
                "category": "mutual_funds",
                "quotation": "quoted",
                "book_value_cy": 0,
                "book_value_py": 8000,
            },
        ]
    }
    schedules["note_13"] = {
        "loans_and_advances": [
            {
                "description": "Long-term deposit",
                "bucket": "long_term_unsecured",
                "security_status": "unsecured",
                "amount_cy": 0,
                "amount_py": 11000,
            },
            {
                "description": "Advance tax",
                "bucket": "short_term_unsecured",
                "security_status": "unsecured",
                "amount_cy": 0,
                "amount_py": 9000,
            },
        ]
    }
    notes_json["schedules"] = schedules
    state.notes_json = notes_json
    session.commit()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        client = TestClient(app)
        response = client.post(
            f"/engine/engagements/{engagement_id}/exports",
            headers={"Authorization": f"Bearer {access_token}"},
            data={
                "tenant_id": str(tenant_id),
                "export_format": "XLSX",
                "mode": "DRAFT",
            },
        )
        payload = response.json()
        assert response.status_code == 201, payload
        download_response = client.get(
            f"/engine/exports/{payload['export_id']}/download",
            headers={"Authorization": f"Bearer {access_token}"},
            params={
                "tenant_id": str(tenant_id),
                "engagement_id": str(engagement_id),
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 201
    workbook = load_workbook(BytesIO(download_response.content), data_only=False)
    balance_sheet = workbook["Balance Sheet"]
    assert balance_sheet["F13"].value == 70000
    assert balance_sheet["F19"].value == 30000
    assert balance_sheet["F33"].value == 12000
    assert balance_sheet["F39"].value == 8000
    assert balance_sheet["F35"].value == 11000
    assert balance_sheet["F43"].value == 9000


def test_export_download_returns_404_when_object_is_missing() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_exportable_engagement(session)
    access_token = create_access_token(user)
    storage = InMemoryObjectStorage()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        client = TestClient(app)
        create_response = client.post(
            f"/engine/engagements/{engagement_id}/exports",
            headers={"Authorization": f"Bearer {access_token}"},
            data={
                "tenant_id": str(tenant_id),
                "export_format": "XLSX",
                "mode": "DRAFT",
            },
        )
        export_id = create_response.json()["export_id"]
        storage.objects.clear()
        download_response = client.get(
            f"/engine/exports/{export_id}/download",
            headers={"Authorization": f"Bearer {access_token}"},
            params={
                "tenant_id": str(tenant_id),
                "engagement_id": str(engagement_id),
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert create_response.status_code == 201
    assert download_response.status_code == 404
    assert download_response.json() == {"detail": "Export object not found."}


def test_final_export_is_blocked_when_review_items_remain() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_exportable_engagement(
        session,
        requires_review=True,
        engagement_status=EngagementStatus.APPROVED,
    )
    access_token = create_access_token(user)
    storage = InMemoryObjectStorage()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        response = TestClient(app).post(
            f"/engine/engagements/{engagement_id}/exports",
            headers={"Authorization": f"Bearer {access_token}"},
            data={
                "tenant_id": str(tenant_id),
                "export_format": "XLSX",
                "mode": "FINAL",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 422
    assert "pending reviews" in response.json()["detail"].lower()
    assert storage.objects == {}


def test_draft_export_is_blocked_when_classified_trial_balance_does_not_tally() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_exportable_engagement(
        session,
        cash_balance=Decimal("-90000.00"),
    )
    access_token = create_access_token(user)
    storage = InMemoryObjectStorage()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        response = TestClient(app).post(
            f"/engine/engagements/{engagement_id}/exports",
            headers={"Authorization": f"Bearer {access_token}"},
            data={
                "tenant_id": str(tenant_id),
                "export_format": "XLSX",
                "mode": "DRAFT",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 422
    assert "trial balance does not tally" in response.json()["detail"].lower()
    assert "10000.00" in response.json()["detail"]
    assert storage.objects == {}


def test_draft_export_renders_when_required_note_schedules_are_pending_review() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_exportable_engagement(session)
    ingestion = session.scalar(
        select(RawIngestion).where(RawIngestion.engagement_id == engagement_id)
    )
    assert ingestion is not None
    loan = _add_ledger(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion.ingestion_id,
        ledger_name="Secured Term Loan",
        closing_balance=Decimal("75000.00"),
    )
    plant = _add_ledger(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion.ingestion_id,
        ledger_name="Plant and Machinery",
        closing_balance=Decimal("-75000.00"),
    )
    creditor = _add_ledger(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion.ingestion_id,
        ledger_name="Trade Creditors",
        closing_balance=Decimal("25000.00"),
    )
    inventory = _add_ledger(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion.ingestion_id,
        ledger_name="Closing Stock",
        closing_balance=Decimal("-25000.00"),
    )
    session.add_all(
        [
            _classification(
                loan,
                tenant_id=tenant_id,
                engagement_id=engagement_id,
                icai_note="NOTE_5_LT_BORROWINGS",
                requires_review=False,
            ),
            _classification(
                plant,
                tenant_id=tenant_id,
                engagement_id=engagement_id,
                icai_note="NOTE_11_PPE",
                requires_review=False,
            ),
            _classification(
                creditor,
                tenant_id=tenant_id,
                engagement_id=engagement_id,
                icai_note="NOTE_9_TRADE_PAYABLES",
                requires_review=False,
            ),
            _classification(
                inventory,
                tenant_id=tenant_id,
                engagement_id=engagement_id,
                icai_note="NOTE_15_INVENTORIES",
                requires_review=False,
            ),
        ]
    )
    session.commit()
    access_token = create_access_token(user)
    storage = InMemoryObjectStorage()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        response = TestClient(app).post(
            f"/engine/engagements/{engagement_id}/exports",
            headers={"Authorization": f"Bearer {access_token}"},
            data={
                "tenant_id": str(tenant_id),
                "export_format": "XLSX",
                "mode": "DRAFT",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 201
    assert response.json()["status"] == "GENERATED"
    assert storage.objects


def test_final_export_is_blocked_when_classifications_are_not_confirmed() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_exportable_engagement(
        session,
        confirmed=False,
        engagement_status=EngagementStatus.APPROVED,
    )
    _add_compliance_profile(
        session,
        tenant_id=tenant_id,
        user_id=user.user_id,
        engagement_id=engagement_id,
    )
    access_token = create_access_token(user)
    storage = InMemoryObjectStorage()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        response = TestClient(app).post(
            f"/engine/engagements/{engagement_id}/exports",
            headers={"Authorization": f"Bearer {access_token}"},
            data={
                "tenant_id": str(tenant_id),
                "export_format": "PDF",
                "mode": "FINAL",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 422
    assert "unconfirmed classifications" in response.json()["detail"].lower()
    assert storage.objects == {}


def test_final_export_requires_approved_engagement() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_exportable_engagement(session)
    access_token = create_access_token(user)
    storage = InMemoryObjectStorage()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        response = TestClient(app).post(
            f"/engine/engagements/{engagement_id}/exports",
            headers={"Authorization": f"Bearer {access_token}"},
            data={
                "tenant_id": str(tenant_id),
                "export_format": "XLSX",
                "mode": "FINAL",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 422
    assert response.json() == {"detail": "Final export requires an approved engagement."}
    assert storage.objects == {}


def test_final_export_requires_active_subscription() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_exportable_engagement(
        session,
        engagement_status=EngagementStatus.APPROVED,
    )
    tenant = session.get(Tenant, tenant_id)
    assert tenant is not None
    tenant.subscription_status = "ACTIVE"
    tenant.subscription_ends_at = datetime.now(UTC) - timedelta(days=1)
    session.commit()
    access_token = create_access_token(user)
    storage = InMemoryObjectStorage()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        response = TestClient(app).post(
            f"/engine/engagements/{engagement_id}/exports",
            headers={"Authorization": f"Bearer {access_token}"},
            data={
                "tenant_id": str(tenant_id),
                "export_format": "XLSX",
                "mode": "FINAL",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 402
    assert "expired" in response.json()["detail"].lower()
    assert storage.objects == {}


def test_final_export_requires_compliance_profile_with_udin_and_signatories() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_exportable_engagement(
        session,
        engagement_status=EngagementStatus.APPROVED,
    )
    access_token = create_access_token(user)
    storage = InMemoryObjectStorage()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        response = TestClient(app).post(
            f"/engine/engagements/{engagement_id}/exports",
            headers={"Authorization": f"Bearer {access_token}"},
            data={
                "tenant_id": str(tenant_id),
                "export_format": "PDF",
                "mode": "FINAL",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 422
    assert "udin" in response.json()["detail"].lower()
    assert storage.objects == {}


def test_final_export_requires_nce_format_confirmation_for_special_format_entities() -> None:
    tenant_id = uuid4()
    engagement_id = uuid4()
    ledger = NormalizedLedger(
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=uuid4(),
        ledger_name="Nil Balance Ledger",
        closing_balance=Decimal("0.00"),
    )
    classifications = [
        _classification(
            ledger,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            icai_note="NOTE_17_CASH_AND_BANK",
            requires_review=False,
            confirmed=True,
        )
    ]
    canonical_state = {
        "source_data": {"trial_balance_summary": {"is_tallied": True}},
        "classification": {"unclassified_balance": 0},
        "validations": {"hard_blockers": []},
        "entity": {"special_format_required": True, "nce_format_confirmed": False},
    }

    validation = validate_export_readiness(
        classifications=classifications,
        canonical_state=canonical_state,
        mode=ExportMode.FINAL,
    )
    confirmed_validation = validate_export_readiness(
        classifications=classifications,
        canonical_state={
            **canonical_state,
            "entity": {"special_format_required": True, "nce_format_confirmed": True},
        },
        mode=ExportMode.FINAL,
    )

    assert validation.passed is False
    assert any("specific statutory or NPO format" in message for message in validation.messages)
    assert not any(
        "specific statutory or NPO format" in message for message in confirmed_validation.messages
    )


def test_final_export_blocks_unapproved_applicable_notes() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_exportable_engagement(
        session,
        engagement_status=EngagementStatus.APPROVED,
    )
    _add_compliance_profile(
        session,
        tenant_id=tenant_id,
        user_id=user.user_id,
        engagement_id=engagement_id,
    )
    state = session.get(EngagementStateRecord, engagement_id)
    assert state is not None
    notes_json = dict(state.notes_json or {})
    review = dict(notes_json.get("review", {}))
    review["note_17"] = {"status": "SUBMITTED"}
    notes_json["review"] = review
    state.notes_json = notes_json
    session.commit()
    access_token = create_access_token(user)
    storage = InMemoryObjectStorage()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        response = TestClient(app).post(
            f"/engine/engagements/{engagement_id}/exports",
            headers={"Authorization": f"Bearer {access_token}"},
            data={
                "tenant_id": str(tenant_id),
                "export_format": "XLSX",
                "mode": "FINAL",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 422
    assert "applicable notes require reviewer approval" in response.json()["detail"]
    assert "17" in response.json()["detail"]
    assert storage.objects == {}


def test_canonical_export_readiness_reflects_unapproved_applicable_notes() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_exportable_engagement(
        session,
        engagement_status=EngagementStatus.APPROVED,
    )
    _add_compliance_profile(
        session,
        tenant_id=tenant_id,
        user_id=user.user_id,
        engagement_id=engagement_id,
    )
    state = session.get(EngagementStateRecord, engagement_id)
    assert state is not None
    notes_json = dict(state.notes_json or {})
    review = dict(notes_json.get("review", {}))
    review["note_17"] = {"status": "SUBMITTED"}
    notes_json["review"] = review
    state.notes_json = notes_json
    session.commit()

    canonical_state = build_engagement_state(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )

    assert canonical_state["export"]["ready_for_draft"] is True
    assert canonical_state["export"]["ready_for_final"] is False
    assert canonical_state["export"]["final_blockers"] == [
        {
            "code": "NOTE_REVIEW_APPROVAL_REQUIRED",
            "severity": "ERROR",
            "message": "Final export requires reviewer approval for applicable notes: 17.",
            "remediation": {
                "focus": "approval_summary",
                "label": "Open finalisation requirements",
                "surface": "FINALISE",
            },
        }
    ]


def test_final_export_blocks_note_edited_after_note_review_approval() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_exportable_engagement(
        session,
        engagement_status=EngagementStatus.APPROVED,
    )
    _add_compliance_profile(
        session,
        tenant_id=tenant_id,
        user_id=user.user_id,
        engagement_id=engagement_id,
    )
    upsert_engagement_state(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        updated_by=user.user_id,
        note_2={"basis_of_preparation": "Changed after note approval."},
    )
    engagement = session.get(Engagement, engagement_id)
    assert engagement is not None
    engagement.status = EngagementStatus.APPROVED
    engagement.approved_by = user.user_id
    session.commit()
    access_token = create_access_token(user)
    storage = InMemoryObjectStorage()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        response = TestClient(app).post(
            f"/engine/engagements/{engagement_id}/exports",
            headers={"Authorization": f"Bearer {access_token}"},
            data={
                "tenant_id": str(tenant_id),
                "export_format": "XLSX",
                "mode": "FINAL",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 422
    assert "applicable notes require reviewer approval" in response.json()["detail"]
    assert "2" in response.json()["detail"]
    assert storage.objects == {}


def test_final_export_marks_approved_engagement_as_exported(monkeypatch) -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_exportable_engagement(
        session,
        engagement_status=EngagementStatus.APPROVED,
    )
    _add_compliance_profile(
        session,
        tenant_id=tenant_id,
        user_id=user.user_id,
        engagement_id=engagement_id,
    )
    access_token = create_access_token(user)
    storage = InMemoryObjectStorage()
    converted_workbooks = _stub_pdf_converter(monkeypatch)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        response = TestClient(app).post(
            f"/engine/engagements/{engagement_id}/exports",
            headers={"Authorization": f"Bearer {access_token}"},
            data={
                "tenant_id": str(tenant_id),
                "export_format": "PDF",
                "mode": "FINAL",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 201
    assert response.json()["mode"] == "FINAL"
    assert session.get(Engagement, engagement_id).status == EngagementStatus.EXPORTED
    assert len(converted_workbooks) == 1


def test_final_export_staleness_flags_track_state_changes() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_exportable_engagement(
        session,
        engagement_status=EngagementStatus.APPROVED,
    )
    _add_compliance_profile(
        session,
        tenant_id=tenant_id,
        user_id=user.user_id,
        engagement_id=engagement_id,
    )
    access_token = create_access_token(user)
    storage = InMemoryObjectStorage()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        response = TestClient(app).post(
            f"/engine/engagements/{engagement_id}/exports",
            headers={"Authorization": f"Bearer {access_token}"},
            data={
                "tenant_id": str(tenant_id),
                "export_format": "XLSX",
                "mode": "FINAL",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 201, response.json()
    assert session.get(Engagement, engagement_id).status == EngagementStatus.EXPORTED

    # The status flip to EXPORTED must not by itself mark the export stale.
    state = build_engagement_state(session, tenant_id=tenant_id, engagement_id=engagement_id)
    summary = state["export"]["version_summary"]
    assert summary["source_package_changed_since_latest_export"] is False
    assert summary["canonical_state_changed_since_latest_export"] is False

    # A canonical-state change (notes edit) flags the export as stale.
    record = session.get(EngagementStateRecord, engagement_id)
    assert record is not None
    notes_json = dict(record.notes_json or {})
    notes_json["note_2"] = {
        **(notes_json.get("note_2") or {}),
        "accounting_policies": "Updated policy wording.",
    }
    record.notes_json = notes_json
    session.commit()

    state = build_engagement_state(session, tenant_id=tenant_id, engagement_id=engagement_id)
    summary = state["export"]["version_summary"]
    assert summary["canonical_state_changed_since_latest_export"] is True
    assert summary["source_package_changed_since_latest_export"] is False

    # A source-data change (new imported ledger) flags the source package.
    ingestion = session.scalar(select(RawIngestion).limit(1))
    assert ingestion is not None
    _add_ledger(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion.ingestion_id,
        ledger_name="Bank Account",
        closing_balance=Decimal("5000.00"),
    )
    session.commit()

    state = build_engagement_state(session, tenant_id=tenant_id, engagement_id=engagement_id)
    summary = state["export"]["version_summary"]
    assert summary["source_package_changed_since_latest_export"] is True


def test_final_export_pack_allows_excel_and_pdf_after_engagement_is_exported(monkeypatch) -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_exportable_engagement(
        session,
        engagement_status=EngagementStatus.APPROVED,
    )
    _add_compliance_profile(
        session,
        tenant_id=tenant_id,
        user_id=user.user_id,
        engagement_id=engagement_id,
    )
    access_token = create_access_token(user)
    storage = InMemoryObjectStorage()
    converted_workbooks = _stub_pdf_converter(monkeypatch)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        client = TestClient(app)
        excel_response = client.post(
            f"/engine/engagements/{engagement_id}/exports",
            headers={"Authorization": f"Bearer {access_token}"},
            data={
                "tenant_id": str(tenant_id),
                "export_format": "XLSX",
                "mode": "FINAL",
            },
        )
        excel_payload = excel_response.json()
        pdf_response = client.post(
            f"/engine/engagements/{engagement_id}/exports",
            headers={"Authorization": f"Bearer {access_token}"},
            data={
                "tenant_id": str(tenant_id),
                "export_format": "PDF",
                "mode": "FINAL",
            },
        )
        excel_download_response = client.get(
            f"/engine/exports/{excel_payload['export_id']}/download",
            headers={"Authorization": f"Bearer {access_token}"},
            params={
                "tenant_id": str(tenant_id),
                "engagement_id": str(engagement_id),
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert excel_response.status_code == 201
    assert pdf_response.status_code == 201
    assert len(converted_workbooks) == 1
    assert excel_download_response.status_code == 200
    workbook = load_workbook(BytesIO(excel_download_response.content), data_only=False)
    assert workbook.sheetnames == [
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
    assert session.get(Engagement, engagement_id).status == EngagementStatus.EXPORTED


def test_final_xlsx_includes_applicable_additional_disclosure_notes() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_exportable_engagement(
        session,
        engagement_status=EngagementStatus.APPROVED,
    )
    _add_compliance_profile(
        session,
        tenant_id=tenant_id,
        user_id=user.user_id,
        engagement_id=engagement_id,
    )
    state = session.get(EngagementStateRecord, engagement_id)
    assert state is not None
    state.notes_json = {
        **(state.notes_json or {}),
        "note_2": {
            **(state.notes_json or {}).get("note_2", {}),
            "related_party_policy": (
                "Related party relationships and transactions are disclosed as required."
            ),
        },
        "schedules": {
            **(state.notes_json or {}).get("schedules", {}),
            "note_27": {
                "contingent_liabilities_details": {
                    "applicable": True,
                    "claims_not_acknowledged": [
                        {"description": "Tax demand disputed", "amount_cy": 25000}
                    ],
                    "capital_commitments": [{"description": "Machinery order", "amount_cy": 50000}],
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
        "review": _approved_note_review(1, 2, 3, 17, 27, 28, 29, 30),
    }
    session.commit()
    access_token = create_access_token(user)
    storage = InMemoryObjectStorage()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        client = TestClient(app)
        response = client.post(
            f"/engine/engagements/{engagement_id}/exports",
            headers={"Authorization": f"Bearer {access_token}"},
            data={
                "tenant_id": str(tenant_id),
                "export_format": "XLSX",
                "mode": "FINAL",
            },
        )
        payload = response.json()
        download_response = client.get(
            f"/engine/exports/{payload['export_id']}/download",
            headers={"Authorization": f"Bearer {access_token}"},
            params={
                "tenant_id": str(tenant_id),
                "engagement_id": str(engagement_id),
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 201
    assert download_response.status_code == 200
    workbook = load_workbook(BytesIO(download_response.content), data_only=False)
    assert "Canonical Note Detail" not in workbook.sheetnames
    assert "Classification Review" not in workbook.sheetnames
    assert "Validation Gates" not in workbook.sheetnames
    note_1_to_3_values = [
        cell.value for row in workbook["Note 1 to 3"].iter_rows(values_only=False) for cell in row
    ]
    assert any(
        "Related party relationships and transactions are disclosed as required." in str(value)
        for value in note_1_to_3_values
    )
    assert workbook.sheetnames[-1] == "Notes 27 to 30"
    additional_notes = [
        cell.value
        for row in workbook["Notes 27 to 30"].iter_rows(values_only=False)
        for cell in row
    ]
    assert "Note - 27 Contingent Liabilities and Commitments" in additional_notes
    assert "Tax demand disputed" in additional_notes
    assert "Note - 28 Related Party Disclosures" in additional_notes
    assert "Capital introduced" in additional_notes
    assert "Note - 29 Events After the Reporting Period" in additional_notes
    assert "New branch opened after year end" in additional_notes
    assert "Note - 30 Segment Reporting" in additional_notes
    assert "Trading" in additional_notes


def test_final_xlsx_renders_documented_disclosure_exemptions() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_exportable_engagement(
        session,
        engagement_status=EngagementStatus.APPROVED,
    )
    _add_compliance_profile(
        session,
        tenant_id=tenant_id,
        user_id=user.user_id,
        engagement_id=engagement_id,
    )
    state = session.get(EngagementStateRecord, engagement_id)
    assert state is not None
    state.is_msme = True
    state.as18_as28_exempt = True
    state.notes_json = {
        **(state.notes_json or {}),
        "note_2": {
            **(state.notes_json or {}).get("note_2", {}),
            "related_party_policy": "AS 18 exemption assessed and documented.",
        },
        "schedules": {
            **(state.notes_json or {}).get("schedules", {}),
            "note_28": {
                "related_party_details": {
                    "applicable": True,
                    "as18_exempt": True,
                    "as18_exemption_basis": "Entity qualifies for MSME AS 18 exemption.",
                }
            },
            "note_30": {
                "segment_information": {
                    "applicable": True,
                    "as17_exempt": True,
                    "as17_exemption_basis": "Entity has a single reportable business segment.",
                }
            },
        },
        "review": _approved_note_review(1, 2, 3, 17, 28, 30),
    }
    session.commit()
    access_token = create_access_token(user)
    storage = InMemoryObjectStorage()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        client = TestClient(app)
        response = client.post(
            f"/engine/engagements/{engagement_id}/exports",
            headers={"Authorization": f"Bearer {access_token}"},
            data={
                "tenant_id": str(tenant_id),
                "export_format": "XLSX",
                "mode": "FINAL",
            },
        )
        payload = response.json()
        download_response = client.get(
            f"/engine/exports/{payload['export_id']}/download",
            headers={"Authorization": f"Bearer {access_token}"},
            params={
                "tenant_id": str(tenant_id),
                "engagement_id": str(engagement_id),
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 201
    assert download_response.status_code == 200
    workbook = load_workbook(BytesIO(download_response.content), data_only=False)
    assert workbook.sheetnames[-1] == "Notes 27 to 30"
    additional_notes = [
        cell.value
        for row in workbook["Notes 27 to 30"].iter_rows(values_only=False)
        for cell in row
    ]
    assert "Note - 28 Related Party Disclosures" in additional_notes
    assert "AS 18 exemption basis" in additional_notes
    assert "Entity qualifies for MSME AS 18 exemption." in additional_notes
    assert "Note - 30 Segment Reporting" in additional_notes
    assert "AS 17 exemption basis" in additional_notes
    assert "Entity has a single reportable business segment." in additional_notes


def test_final_pdf_converts_workbook_with_applicable_additional_disclosure_narratives(
    monkeypatch,
) -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_exportable_engagement(
        session,
        engagement_status=EngagementStatus.APPROVED,
    )
    _add_compliance_profile(
        session,
        tenant_id=tenant_id,
        user_id=user.user_id,
        engagement_id=engagement_id,
    )
    state = session.get(EngagementStateRecord, engagement_id)
    assert state is not None
    state.notes_json = {
        **(state.notes_json or {}),
        "note_2": {
            **(state.notes_json or {}).get("note_2", {}),
            "related_party_policy": "Related party balances are disclosed separately.",
        },
        "schedules": {
            **(state.notes_json or {}).get("schedules", {}),
            "note_27": {
                "contingent_liabilities_details": {
                    "applicable": True,
                    "claims_not_acknowledged": [
                        {"description": "Service tax appeal pending", "amount_cy": 15000}
                    ],
                }
            },
            "note_28": {
                "related_party_details": {
                    "applicable": True,
                    "parties": [{"name": "Sita Rao", "relationship": "Key management person"}],
                    "transactions": [
                        {
                            "party_name": "Sita Rao",
                            "nature": "Remuneration paid",
                            "amount_cy": 90000,
                        }
                    ],
                }
            },
            "note_29": {
                "events_after_reporting_period": {
                    "applicable": True,
                    "non_adjusting_events": [
                        {
                            "description": "Major customer contract signed after year end",
                            "financial_effect": "No adjustment required",
                        }
                    ],
                }
            },
            "note_30": {
                "segment_information": {
                    "applicable": True,
                    "primary_basis": "geographical",
                    "segments": [
                        {
                            "name": "South India",
                            "revenue_cy": 180000,
                            "result_cy": 22000,
                            "assets_cy": 320000,
                            "liabilities_cy": 75000,
                        }
                    ],
                }
            },
        },
        "review": _approved_note_review(1, 2, 3, 17, 27, 28, 29, 30),
    }
    session.commit()
    access_token = create_access_token(user)
    storage = InMemoryObjectStorage()
    converted_workbooks = _stub_pdf_converter(monkeypatch)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        client = TestClient(app)
        response = client.post(
            f"/engine/engagements/{engagement_id}/exports",
            headers={"Authorization": f"Bearer {access_token}"},
            data={
                "tenant_id": str(tenant_id),
                "export_format": "PDF",
                "mode": "FINAL",
            },
        )
        payload = response.json()
        download_response = client.get(
            f"/engine/exports/{payload['export_id']}/download",
            headers={"Authorization": f"Bearer {access_token}"},
            params={
                "tenant_id": str(tenant_id),
                "engagement_id": str(engagement_id),
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 201
    assert download_response.status_code == 200
    assert download_response.content == b"%PDF-1.4\n% converted from generated workbook\n%%EOF"
    assert len(converted_workbooks) == 1
    workbook = load_workbook(BytesIO(converted_workbooks[0]), data_only=False)
    workbook_text = "\n".join(
        str(cell.value)
        for sheet in workbook.worksheets
        for row in sheet.iter_rows()
        for cell in row
        if cell.value is not None
    )
    assert "Note - 27 Contingent Liabilities and Commitments" in workbook_text
    assert "Service tax appeal pending" in workbook_text
    assert "Note - 28 Related Party Disclosures" in workbook_text
    assert "Related party balances are disclosed separately." in workbook_text
    assert "Sita Rao" in workbook_text
    assert "Key management person" in workbook_text
    assert "Remuneration paid" in workbook_text
    assert "Note - 29 Events After the Reporting Period" in workbook_text
    assert "Major customer contract signed after year end" in workbook_text
    assert "No adjustment required" in workbook_text
    assert "Note - 30 Segment Reporting" in workbook_text
    assert "geographical" in workbook_text
    assert "South India" in workbook_text
    assert "Sign-off details" in workbook_text
    assert "UDIN" in workbook_text
    assert "Draft Validation Gates" not in workbook.sheetnames


def test_export_api_generates_draft_pdf_by_converting_draft_workbook(monkeypatch) -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_exportable_engagement(session)
    access_token = create_access_token(user)
    storage = InMemoryObjectStorage()
    converted_workbooks = _stub_pdf_converter(monkeypatch)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        client = TestClient(app)
        response = client.post(
            f"/engine/engagements/{engagement_id}/exports",
            headers={"Authorization": f"Bearer {access_token}"},
            data={
                "tenant_id": str(tenant_id),
                "export_format": "PDF",
                "mode": "DRAFT",
            },
        )
        payload = response.json()
        download_response = client.get(
            f"/engine/exports/{payload['export_id']}/download",
            headers={"Authorization": f"Bearer {access_token}"},
            params={
                "tenant_id": str(tenant_id),
                "engagement_id": str(engagement_id),
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 201
    assert payload["export_format"] == "PDF"
    assert payload["file_name"].endswith(".pdf")
    assert download_response.status_code == 200
    assert download_response.headers["content-type"] == "application/pdf"
    assert download_response.content == b"%PDF-1.4\n% converted from generated workbook\n%%EOF"
    assert len(converted_workbooks) == 1
    workbook = load_workbook(BytesIO(converted_workbooks[0]), data_only=False)
    workbook_text = "\n".join(
        str(cell.value)
        for sheet in workbook.worksheets
        for row in sheet.iter_rows()
        for cell in row
        if cell.value is not None
    )
    assert MANDATORY_IMPORT_NOTICE in workbook_text
    assert "Generated by:" not in workbook_text
    assert "Balance Sheet" in workbook.sheetnames
    assert "Statement of P&L" in workbook.sheetnames
    assert "PROPRIETOR'S FUNDS" in workbook_text
    assert "Validation Gates" in workbook.sheetnames
    assert "Note 1 to 3" in workbook.sheetnames
    assert "Ram Kumar" in workbook_text
    assert "Sign-off details" in workbook_text


def test_final_export_requires_engagement_participation() -> None:
    session = _session()
    tenant_id, _user, engagement_id = _seed_exportable_engagement(session)
    processor = User(
        user_id=uuid4(),
        tenant_id=tenant_id,
        email="processor@example.test",
        name="Processor",
        role="processor",
    )
    session.add(processor)
    session.commit()
    access_token = create_access_token(processor)
    storage = InMemoryObjectStorage()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        response = TestClient(app).post(
            f"/engine/engagements/{engagement_id}/exports",
            headers={"Authorization": f"Bearer {access_token}"},
            data={
                "tenant_id": str(tenant_id),
                "export_format": "XLSX",
                "mode": "FINAL",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 403
    assert "reviewer" in response.json()["detail"].lower()
    assert storage.objects == {}


def test_assigned_processor_cannot_generate_final_export() -> None:
    session = _session()
    tenant_id, _user, engagement_id = _seed_exportable_engagement(session)
    processor = User(
        user_id=uuid4(),
        tenant_id=tenant_id,
        email="assigned-processor@example.test",
        name="Assigned Processor",
        role="processor",
    )
    session.add(processor)
    engagement = session.get(Engagement, engagement_id)
    assert engagement is not None
    engagement.assigned_processor_id = processor.user_id
    session.commit()
    storage = InMemoryObjectStorage()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        response = TestClient(app).post(
            f"/engine/engagements/{engagement_id}/exports",
            headers={"Authorization": f"Bearer {create_access_token(processor)}"},
            data={"export_format": "XLSX", "mode": "FINAL"},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 403
    assert "reviewer" in response.json()["detail"].lower()
    assert storage.objects == {}


def test_assigned_reviewer_can_generate_draft_export() -> None:
    session = _session()
    tenant_id, _user, engagement_id = _seed_exportable_engagement(session)
    reviewer = User(
        user_id=uuid4(),
        tenant_id=tenant_id,
        email="assigned-reviewer@example.test",
        name="Assigned Reviewer",
        role="reviewer",
    )
    session.add(reviewer)
    engagement = session.get(Engagement, engagement_id)
    assert engagement is not None
    engagement.assigned_reviewer_id = reviewer.user_id
    session.commit()
    storage = InMemoryObjectStorage()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        response = TestClient(app).post(
            f"/engine/engagements/{engagement_id}/exports",
            headers={"Authorization": f"Bearer {create_access_token(reviewer)}"},
            data={"export_format": "XLSX", "mode": "DRAFT"},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 201
    assert response.json()["mode"] == "DRAFT"
    assert len(storage.objects) == 1


def _seed_exportable_engagement(
    session: Session,
    *,
    requires_review: bool = False,
    confirmed: bool | None = None,
    cash_balance: Decimal = Decimal("-100000.00"),
    engagement_status: EngagementStatus = EngagementStatus.DRAFT,
) -> tuple[UUID, User, UUID]:
    tenant_id = uuid4()
    user_id = uuid4()
    entity_id = uuid4()
    engagement_id = uuid4()
    ingestion_id = uuid4()
    session.add(Tenant(tenant_id=tenant_id, firm_name="NCE Test Firm"))
    user = User(
        user_id=user_id,
        tenant_id=tenant_id,
        email="ca@example.test",
        name="CA",
        role="firm_admin",
    )
    session.add(user)
    session.add(
        ClientEntity(
            entity_id=entity_id,
            tenant_id=tenant_id,
            name="M/s Ram Traders",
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
            status=engagement_status,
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
            sha256_hex="0" * 64,
            byte_size=128,
            imported_by=user_id,
        )
    )
    capital_ledger = _add_ledger(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion_id,
        ledger_name="Capital Account",
        closing_balance=Decimal("100000.00"),
    )
    cash_ledger = _add_ledger(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion_id,
        ledger_name="Cash in Hand",
        closing_balance=cash_balance,
    )
    confirmed_value = not requires_review if confirmed is None else confirmed
    session.add_all(
        [
            _classification(
                capital_ledger,
                tenant_id=tenant_id,
                engagement_id=engagement_id,
                icai_note="NOTE_3A_CAPITAL",
                requires_review=requires_review,
                confirmed=confirmed_value,
            ),
            _classification(
                cash_ledger,
                tenant_id=tenant_id,
                engagement_id=engagement_id,
                icai_note="NOTE_17_CASH_AND_BANK",
                requires_review=False,
                confirmed=confirmed_value,
            ),
        ]
    )
    session.add(
        EngagementStateRecord(
            engagement_id=engagement_id,
            tenant_id=tenant_id,
            comparative_source="ZERO_FIRST_YEAR",
            rounding_basis="FULL_RUPEES",
            is_first_year=True,
            is_msme=False,
            as18_as28_exempt=False,
            as22_deferred_tax_exemption_availed=False,
            cash_flow_included=False,
            notes_json={
                "basis_details": {
                    "actual": {"balances_finalised": True},
                    "provisional": {
                        "adjustment_status": "NONE",
                        "limitation_statement": "Prepared from provisional balances.",
                    },
                    "projected": {
                        "projection_horizon": "FY 2026-27",
                        "methodology": "Projected from management budgets.",
                        "assumptions": ["Volumes remain consistent with the approved budget."],
                        "limitation_statement": "Actual results may differ from projections.",
                    },
                },
                "cash_flow_decline_reason": (
                    "Management declined AS 3 cash flow preparation for this engagement."
                ),
                "preparation_profile": {
                    "ownership": {
                        "model": "PROPRIETOR",
                        "has_current_accounts": False,
                    },
                    "operations": {
                        "sells_goods": False,
                        "provides_services": False,
                        "has_inventory": False,
                        "manufactures_goods": False,
                    },
                },
                "note_2": {
                    "use_of_estimates": (
                        "Estimates are based on management judgement and available evidence."
                    ),
                    "tax_policy": "Current tax is provided as per applicable income-tax law.",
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
                "review": _approved_note_review(1, 2, 3, 17),
            },
            updated_by=user_id,
        )
    )
    session.commit()
    return tenant_id, user, engagement_id


def _approved_note_review(*note_numbers: int) -> dict:
    return {f"note_{note_number}": {"status": "APPROVED"} for note_number in note_numbers}


def _add_compliance_profile(
    session: Session,
    *,
    tenant_id: UUID,
    user_id: UUID,
    engagement_id: UUID,
) -> None:
    session.add(
        EngagementComplianceProfile(
            engagement_id=engagement_id,
            tenant_id=tenant_id,
            entity_signatory_name="Ram Kumar",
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
    session.commit()


def _add_ledger(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
    ingestion_id: UUID,
    ledger_name: str,
    closing_balance: Decimal,
) -> NormalizedLedger:
    ledger = NormalizedLedger(
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion_id,
        ledger_name=ledger_name,
        source_parent_group=None,
        source_account_type=None,
        opening_balance=None,
        closing_balance=closing_balance,
    )
    session.add(ledger)
    session.flush()
    return ledger


def _classification(
    ledger: NormalizedLedger,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
    icai_note: str,
    requires_review: bool,
    confirmed: bool | None = None,
) -> LedgerClassification:
    confirmed_value = not requires_review if confirmed is None else confirmed
    return LedgerClassification(
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ledger_id=ledger.ledger_id,
        ledger_name=ledger.ledger_name,
        icai_note=icai_note,
        icai_subclassification=None,
        confidence=ClassificationConfidence.HIGH,
        classification_source=ClassificationSource.TALLY_GROUP,
        confirmed=confirmed_value,
        requires_review=requires_review,
        reason="Test classification.",
        closing_balance=ledger.closing_balance,
        balance_nature="credit" if ledger.closing_balance > 0 else "debit",
    )


def _session() -> Session:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()
