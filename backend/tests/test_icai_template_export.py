import warnings
from collections.abc import Iterator
from io import BytesIO

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy.orm import Session
from test_exports_api import _add_compliance_profile, _seed_exportable_engagement, _session

from app.api.auth import create_access_token
from app.api.ingestions import get_object_storage
from app.application.export_generation import _load_official_icai_template
from app.application.ingestion import InMemoryObjectStorage
from app.main import app
from app.persistence.session import get_session


def test_official_template_load_does_not_leak_known_print_area_warning() -> None:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        workbook = _load_official_icai_template()

    assert "Balance Sheet" in workbook.sheetnames
    assert not [
        warning
        for warning in caught
        if "Print area cannot be set to Defined name" in str(warning.message)
    ]


def test_xlsx_export_uses_icai_illustrative_workbook_template_dimensions() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_exportable_engagement(session)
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
    assert workbook["Balance Sheet"].max_row >= 55
    assert workbook["Notes to BS 11"].max_column >= 19
    assert workbook["Classification Review"].sheet_state == "hidden"
    assert workbook["Validation Gates"].sheet_state == "hidden"
    assert "Important Notice to Preparers" in str(workbook["Note"]["B11"].value)
