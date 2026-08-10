from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from io import BytesIO
from types import SimpleNamespace
from uuid import uuid4
from zipfile import ZipFile

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy.orm import Session
from test_exports_api import _seed_exportable_engagement, _session

from app.api.auth import create_access_token
from app.api.ingestions import get_object_storage
from app.application.export_generation import (
    MANDATORY_IMPORT_NOTICE,
    _load_official_llp_template,
    _sanitize_llp_template_workbook,
)
from app.application.ingestion import InMemoryObjectStorage
from app.application.reporting_frameworks import ExportRenderContext, render_export
from app.main import app
from app.persistence.models import ClientEntity, Engagement, ExportFormat, ExportMode
from app.persistence.session import get_session


def test_llp_template_loads_official_workbook_shape() -> None:
    workbook = _load_official_llp_template()

    assert workbook.sheetnames[:9] == [
        "Note",
        "Balance Sheet",
        "Statement of P&L",
        "Note 3",
        "Notes to BS 4 to 6",
        "Notes to BS 7 to 10",
        "Notes to BS 11",
        "Notes to BS 12 to 18",
        "Notes to P & L 19 to 25",
    ]
    assert workbook["Balance Sheet"]["B6"].value == "Partners' Funds"


def test_llp_template_sanitizer_removes_known_ref_error_formula() -> None:
    workbook = _load_official_llp_template()
    _sanitize_llp_template_workbook(workbook)

    assert list(workbook.defined_names) == []
    assert "#REF!" not in str(workbook["Notes to BS 7 to 10"]["A23"].value)
    assert workbook["Statement of P&L"]["F38"].value == "=F30-F36"


def test_llp_xlsx_render_uses_llp_template_and_statement_values() -> None:
    canonical_state = {
        "entity": {"rounding_display_label": "Amount in Rs."},
        "notes": _minimal_notes(),
        "statements": {
            "balance_sheet": {
                "owners_funds_total_cy": 175,
                "non_current_liabilities_total_cy": 25,
                "current_liabilities_total_cy": 0,
                "total_assets_cy": 200,
            },
            "profit_and_loss": {
                "revenue_from_operations_cy": 500,
                "other_income_cy": 20,
                "total_expenses_cy": 120,
                "profit_loss_for_year_cy": 400,
                "partners_remuneration_cy": 0,
                "current_tax_cy": 0,
                "deferred_tax_cy": 0,
            },
            "cash_flow": {
                "operating_activities": 10,
                "investing_activities": -2,
                "financing_activities": 3,
                "net_change_in_cash": 11,
            },
        },
        "validations": {"hard_blockers": [], "warnings": []},
        "export": {"final_blockers": []},
    }

    rendered = render_export(
        ExportRenderContext(
            entity=SimpleNamespace(name="ABC LLP", constitution="LLP"),
            engagement=SimpleNamespace(period_end=date(2026, 3, 31)),
            classifications=[],
            canonical_state=canonical_state,
            compliance_profile=None,
            mode=ExportMode.DRAFT,
            export_format=ExportFormat.XLSX,
            generated_by=uuid4(),
        )
    )

    workbook = load_workbook(BytesIO(rendered.content), data_only=False)
    assert rendered.framework_id == "LLP_ICAI_GN"
    assert rendered.extension == "xlsx"
    assert workbook.sheetnames[0] == "Draft Notice"
    assert workbook["Draft Notice"]["A1"].value == MANDATORY_IMPORT_NOTICE
    assert all(sheet.oddHeader.center.text == "DRAFT" for sheet in workbook.worksheets)
    assert workbook["Balance Sheet"]["A1"].value == (
        "Name of the Limited Liability Partnership ABC LLP"
    )
    assert workbook["Balance Sheet"]["B6"].value == "Partners' Funds"
    assert workbook["Balance Sheet"]["D11"].value == "=SUM(D8:D10)"
    assert workbook["Statement of P&L"]["D6"].value == 500.0
    assert workbook.calculation.calcMode == "auto"
    assert workbook["Cash Flow Statement"]["A1"].value == (
        "Name of the Limited Liability Partnership ABC LLP"
    )
    assert workbook["Cash Flow Statement"]["D11"].value == 11.0
    assert _workbook_placeholder_hits(workbook) == []


def test_export_api_generates_llp_draft_xlsx_from_llp_template() -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_exportable_engagement(session)
    engagement = session.get(Engagement, engagement_id)
    assert engagement is not None
    entity = session.get(ClientEntity, engagement.entity_id)
    assert entity is not None
    entity.name = "ABC LLP"
    entity.constitution = "LLP"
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
        download_response = client.get(
            f"/engine/exports/{payload['export_id']}/download",
            headers={"Authorization": f"Bearer {access_token}"},
            params={"tenant_id": str(tenant_id), "engagement_id": str(engagement_id)},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 201
    workbook = load_workbook(BytesIO(download_response.content), data_only=False)
    assert (
        workbook["Balance Sheet"]["A1"].value == "Name of the Limited Liability Partnership ABC LLP"
    )
    assert workbook["Balance Sheet"]["B6"].value == "Partners' Funds"
    assert "Classification Review" in workbook.sheetnames
    assert workbook["Classification Review"].sheet_state == "hidden"
    assert _workbook_placeholder_hits(workbook) == []


def test_llp_generated_workbook_package_has_no_excel_error_tokens() -> None:
    rendered = render_export(
        ExportRenderContext(
            entity=SimpleNamespace(name="ABC LLP", constitution="LLP"),
            engagement=SimpleNamespace(period_end=date(2026, 3, 31)),
            classifications=[],
            canonical_state={
                "entity": {"rounding_display_label": "Amount in Rs."},
                "notes": _minimal_notes(),
                "statements": {
                    "balance_sheet": {
                        "owners_funds_total_cy": 175,
                        "non_current_liabilities_total_cy": 25,
                        "current_liabilities_total_cy": 0,
                        "total_assets_cy": 200,
                    },
                    "profit_and_loss": {
                        "revenue_from_operations_cy": 500,
                        "other_income_cy": 20,
                        "total_expenses_cy": 120,
                        "profit_loss_for_year_cy": 400,
                        "partners_remuneration_cy": 0,
                        "current_tax_cy": 0,
                        "deferred_tax_cy": 0,
                    },
                },
                "validations": {"hard_blockers": [], "warnings": []},
                "export": {"final_blockers": []},
            },
            compliance_profile=None,
            mode=ExportMode.DRAFT,
            export_format=ExportFormat.XLSX,
            generated_by=uuid4(),
        )
    )

    with ZipFile(BytesIO(rendered.content)) as archive:
        bad_parts = [
            name
            for name in archive.namelist()
            if any(
                token in archive.read(name)
                for token in (b"#REF!", b"#DIV/0!", b"#VALUE!", b"#N/A", b"#NAME?")
            )
        ]

    assert bad_parts == []


def _minimal_notes() -> dict:
    notes = {f"note_{number}": {"total_cy": 0} for number in range(3, 27)}
    notes["note_3"] = {
        "note_3a": {"total_closing_cy": 0},
        "note_3b": {"total_closing_cy": 0},
    }
    notes["note_5"] = {"long_term_total_cy": 0, "short_term_total_cy": 0}
    notes["note_6"] = {"net_deferred_tax_liability_cy": 0}
    notes["note_8"] = {"buckets": {"long_term": {}, "short_term": {}}}
    notes["note_11"] = {
        "tangible_assets": {"total": {"net_block_cy": 0}},
        "intangible_assets": {"total": {"net_block_cy": 0}},
        "cwip": {"closing_cy": 0},
        "intangible_assets_under_development": {"closing_cy": 0},
    }
    notes["note_12"] = {
        "section_totals": {
            "non_current": {"total_cy": 0},
            "current": {"total_cy": 0},
        }
    }
    notes["note_13"] = {"buckets": {}}
    notes["note_15"] = {"inventory_breakup": {"total_cy": 0}}
    notes["note_16"] = {"net_total_cy": 0}
    notes["note_17"] = {
        "cash_and_cash_equivalents": {"total_cy": 0},
        "other_bank_balances": {"total_cy": 0},
    }
    notes["note_21"] = {
        "material_consumed_total_cy": 0,
        "purchases_of_stock_in_trade": {"total_cy": 0},
    }
    notes["note_22"] = {"change_in_inventory_cy": 0}
    return notes


def _workbook_placeholder_hits(workbook) -> list[str]:
    bad_terms = (
        "..............",
        "20XX",
        "20X1",
        "20X2",
        "Rs.___",
        "entity Company:",
    )
    hits: list[str] = []
    for sheet in workbook.worksheets:
        for row in sheet.iter_rows():
            for cell in row:
                value = cell.value
                if isinstance(value, str) and any(term in value for term in bad_terms):
                    hits.append(f"{sheet.title}!{cell.coordinate}:{value}")
    return hits
