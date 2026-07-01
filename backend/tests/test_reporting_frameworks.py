from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from test_exports_api import _seed_exportable_engagement, _session

from app.api.auth import create_access_token
from app.api.ingestions import get_object_storage
from app.application import export_generation
from app.application.ingestion import InMemoryObjectStorage
from app.application.reporting_frameworks import (
    ExportRenderContext,
    framework_for_constitution,
    render_export,
)
from app.main import app
from app.persistence.models import ClientEntity, Engagement, ExportFormat, ExportMode
from app.persistence.session import get_session


@pytest.mark.parametrize(
    "constitution",
    [
        "PROPRIETORSHIP",
        "PARTNERSHIP_REGISTERED",
        "PARTNERSHIP_UNREGISTERED",
        "HUF",
        "AOP",
        "BOI",
        "RESIDENT_WELFARE_ASSOC",
        "SOCIETY_REGISTERED",
        "TRUST_REGISTERED",
        "TRUST_UNREGISTERED",
        "STATUTORY_CORP",
        "OTHER",
    ],
)
def test_existing_nce_constitutions_resolve_to_nce_framework(constitution: str) -> None:
    assert framework_for_constitution(constitution) == "NCE_ICAI_GN"


@pytest.mark.parametrize("constitution", ["PRIVATE_LIMITED", "NPO"])
def test_unsupported_constitutions_are_not_silently_rendered_as_nce(
    constitution: str,
) -> None:
    with pytest.raises(
        ValueError,
        match=f"Unsupported reporting framework for constitution: {constitution}\\.",
    ):
        framework_for_constitution(constitution)


def test_llp_constitution_resolves_to_llp_framework() -> None:
    assert framework_for_constitution("LLP") == "LLP_ICAI_GN"


def test_render_export_routes_xlsx_through_framework_seam(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_xlsx(**kwargs: object) -> bytes:
        assert kwargs["entity"].constitution == "PROPRIETORSHIP"
        return b"xlsx-bytes"

    monkeypatch.setattr(export_generation, "_build_xlsx_export", fake_xlsx)

    rendered = render_export(_context(ExportFormat.XLSX))

    assert rendered.framework_id == "NCE_ICAI_GN"
    assert rendered.extension == "xlsx"
    assert rendered.content == b"xlsx-bytes"


def test_render_export_routes_pdf_through_framework_seam(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_xlsx(**kwargs: object) -> bytes:
        assert kwargs["entity"].constitution == "PROPRIETORSHIP"
        return b"xlsx-bytes"

    def fake_converter(content: bytes) -> bytes:
        assert content == b"xlsx-bytes"
        return b"converted-pdf-bytes"

    monkeypatch.setattr(export_generation, "_build_xlsx_export", fake_xlsx)
    monkeypatch.setattr(export_generation, "_convert_xlsx_bytes_to_pdf_bytes", fake_converter)

    rendered = render_export(_context(ExportFormat.PDF))

    assert rendered.framework_id == "NCE_ICAI_GN"
    assert rendered.extension == "pdf"
    assert rendered.content == b"converted-pdf-bytes"


def test_render_export_routes_llp_pdf_through_framework_seam(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_xlsx(**kwargs: object) -> bytes:
        assert kwargs["entity"].constitution == "LLP"
        return b"llp-xlsx-bytes"

    def fake_converter(content: bytes) -> bytes:
        assert content == b"llp-xlsx-bytes"
        return b"converted-llp-pdf-bytes"

    monkeypatch.setattr(export_generation, "_build_llp_xlsx_export", fake_xlsx)
    monkeypatch.setattr(export_generation, "_convert_xlsx_bytes_to_pdf_bytes", fake_converter)
    context = _context(ExportFormat.PDF)
    context.entity.constitution = "LLP"

    rendered = render_export(context)

    assert rendered.framework_id == "LLP_ICAI_GN"
    assert rendered.extension == "pdf"
    assert rendered.content == b"converted-llp-pdf-bytes"


def test_export_api_rejects_company_constitution_instead_of_using_nce_template() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_exportable_engagement(session)
    engagement = session.get(Engagement, engagement_id)
    assert engagement is not None
    entity = session.get(ClientEntity, engagement.entity_id)
    assert entity is not None
    entity.constitution = "PRIVATE_LIMITED"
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

    assert response.status_code == 422
    assert response.json()["detail"] == (
        "Unsupported reporting framework for constitution: PRIVATE_LIMITED."
    )
    assert storage.objects == {}


def _context(export_format: ExportFormat) -> ExportRenderContext:
    return ExportRenderContext(
        entity=SimpleNamespace(constitution="PROPRIETORSHIP"),
        engagement=SimpleNamespace(),
        classifications=[],
        canonical_state={},
        compliance_profile=None,
        mode=ExportMode.DRAFT,
        export_format=export_format,
        generated_by=uuid4(),
    )
