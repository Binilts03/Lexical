from collections.abc import Iterator
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.main import app
from app.persistence.models import Base
from app.persistence.session import get_session

client = TestClient(app)


def test_excel_csv_import_api_returns_normalised_rows_and_notice_requirement() -> None:
    response = client.post(
        "/engine/imports/excel-csv/validate",
        data={
            "preprocessing_acknowledged": "true",
            "engagement_period_start": "2025-04-01",
            "engagement_period_end": "2026-03-31",
        },
        files={
            "file": (
                "trial-balance.csv",
                b"Ledger Name,Debit,Credit\nCash,1000,\nCapital,,1000\n",
                "text/csv",
            )
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["source_channel"] == "EXCEL_CSV"
    assert payload["ledgers"][0]["closing_balance"] == -1000
    assert payload["preprocessing_notice_acknowledgement_required"] is True


def test_import_api_blocks_when_preprocessing_notice_not_acknowledged() -> None:
    response = client.post(
        "/engine/imports/excel-csv/validate",
        files={
            "file": (
                "trial-balance.csv",
                b"Ledger Name,Debit,Credit\nCash,1000,\nCapital,,1000\n",
                "text/csv",
            )
        },
    )

    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "PREPROCESSING_NOTICE_NOT_ACKNOWLEDGED"


def test_tally_import_api_accepts_ledger_master_file() -> None:
    ledger_xml = b"""
    <ENVELOPE>
      <LEDGER>
        <NAME>Cash</NAME>
        <PARENT>Cash-in-Hand</PARENT>
        <CLOSINGBALANCE>-1000</CLOSINGBALANCE>
      </LEDGER>
      <LEDGER>
        <NAME>Capital</NAME>
        <PARENT>Capital Account</PARENT>
        <CLOSINGBALANCE>1000</CLOSINGBALANCE>
      </LEDGER>
    </ENVELOPE>
    """

    response = client.post(
        "/engine/imports/tally/validate",
        data={
            "preprocessing_acknowledged": "true",
            "engagement_period_start": "2025-04-01",
            "engagement_period_end": "2026-03-31",
            "entity_constitution": "PARTNERSHIP_REGISTERED",
        },
        files={"ledger_master": ("ledger-master.xml", ledger_xml, "application/xml")},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["source_channel"] == "TALLY_XML"
    assert [ledger["ledger_name"] for ledger in payload["ledgers"]] == ["Cash", "Capital"]


def test_tally_import_api_accepts_enriched_nce_xml_file_with_source_lineage() -> None:
    nce_xml = b"""
    <ENVELOPE>
      <LEDGER>
        <NAME>Cash</NAME>
        <PARENT>Cash-in-Hand</PARENT>
        <CLOSINGBALANCE>-1000</CLOSINGBALANCE>
      </LEDGER>
      <LEDGER>
        <NAME>Capital</NAME>
        <PARENT>Capital Account</PARENT>
        <CLOSINGBALANCE>1000</CLOSINGBALANCE>
      </LEDGER>
      <BILLALLOCATIONS.LIST>
        <LEDGERNAME>Alpha Customer</LEDGERNAME>
        <NAME>A-1</NAME>
        <DUEDATE>20260220</DUEDATE>
        <AMOUNT>-250</AMOUNT>
      </BILLALLOCATIONS.LIST>
    </ENVELOPE>
    """

    response = client.post(
        "/engine/imports/tally/validate",
        data={
            "preprocessing_acknowledged": "true",
            "engagement_period_end": "2026-03-31",
            "entity_constitution": "PROPRIETORSHIP",
        },
        files={"nce_xml": ("FinancialStatementsforNCE.xml", nce_xml, "application/xml")},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["source_channel"] == "TALLY_NCE_XML"
    assert {ledger["source_channel"] for ledger in payload["ledgers"]} == {"TALLY_NCE_XML"}
    assert payload["trade_receivables"][0]["source_channel"] == "TALLY_NCE_XML"


def test_zoho_authorize_url_requires_authentication() -> None:
    session = _session()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = client.get(
            "/engine/zoho/oauth/authorize-url",
            params={
                "tenant_id": str(uuid4()),
                "accounts_base_url": "https://accounts.zoho.in",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 401


def _session() -> Session:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()
