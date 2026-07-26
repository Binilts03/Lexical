from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.application.ingestion import InMemoryObjectStorage
from app.application.ingestion_processing import process_raw_ingestion
from app.persistence.models import (
    Base,
    BillOutstandingRecord,
    ClassificationSource,
    ClientEntity,
    Engagement,
    ImportIssueRecord,
    IngestionStatus,
    LedgerClassification,
    NormalizedLedger,
    RawIngestion,
    RawIngestionSourceFile,
    SourceChannel,
    StockSummaryRecord,
    Tenant,
    User,
)


def test_process_raw_excel_ingestion_persists_ledgers_and_marks_validated() -> None:
    session = _session()
    tenant_id, user_id, engagement_id, ingestion_id = _seed_raw_ingestion(
        session,
        source_channel=SourceChannel.CSV,
        file_name="trial-balance.csv",
        object_key="raw/trial-balance.csv",
    )
    storage = InMemoryObjectStorage()
    storage.put_bytes(
        "raw/trial-balance.csv",
        (
            b"Ledger Name,Parent Group,Debit,Credit\n"
            b"Cash,Cash-in-Hand,1000,\n"
            b"Capital,Capital Account,,1000\n"
        ),
    )

    rows = process_raw_ingestion(
        session,
        storage=storage,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion_id,
    )

    ingestion = session.get(RawIngestion, ingestion_id)
    issues = session.scalars(select(ImportIssueRecord)).all()
    persisted = session.scalars(
        select(NormalizedLedger).order_by(NormalizedLedger.ledger_name)
    ).all()
    assert ingestion is not None
    assert ingestion.status == IngestionStatus.VALIDATED
    assert issues == []
    assert [row.ledger_name for row in rows] == ["Cash", "Capital"]
    assert [row.ledger_name for row in persisted] == ["Capital", "Cash"]
    assert persisted[0].closing_balance == 1000
    assert persisted[1].closing_balance == -1000


def test_process_raw_ingestion_returns_existing_rows_without_duplicate_reprocessing() -> None:
    session = _session()
    tenant_id, _user_id, engagement_id, ingestion_id = _seed_raw_ingestion(
        session,
        source_channel=SourceChannel.CSV,
        file_name="trial-balance.csv",
        object_key="raw/trial-balance.csv",
    )
    storage = InMemoryObjectStorage()
    storage.put_bytes(
        "raw/trial-balance.csv",
        (
            b"Ledger Name,Parent Group,Debit,Credit\n"
            b"Cash,Cash-in-Hand,1000,\n"
            b"Capital,Capital Account,,1000\n"
        ),
    )

    first_rows = process_raw_ingestion(
        session,
        storage=storage,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion_id,
    )
    second_rows = process_raw_ingestion(
        session,
        storage=storage,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion_id,
    )

    persisted = session.scalars(
        select(NormalizedLedger).order_by(NormalizedLedger.ledger_name)
    ).all()
    classifications = session.scalars(select(LedgerClassification)).all()
    assert {row.ledger_id for row in second_rows} == {row.ledger_id for row in first_rows}
    assert [row.ledger_name for row in persisted] == ["Capital", "Cash"]
    assert len(classifications) == len(persisted)
    assert {row.ledger_id for row in classifications} == {row.ledger_id for row in persisted}


def test_process_raw_ingestion_marks_rejected_when_parser_hard_blocks() -> None:
    session = _session()
    tenant_id, _user_id, engagement_id, ingestion_id = _seed_raw_ingestion(
        session,
        source_channel=SourceChannel.CSV,
        file_name="trial-balance.csv",
        object_key="raw/bad.csv",
    )
    storage = InMemoryObjectStorage()
    storage.put_bytes("raw/bad.csv", b"Ledger Name,Debit,Credit\nCash,1000,\n")

    try:
        process_raw_ingestion(
            session,
            storage=storage,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            ingestion_id=ingestion_id,
        )
    except ValueError as exc:
        assert str(exc) == "TRIAL_BALANCE_NOT_TALLY: Trial balance does not tally by 1000.00."
    else:
        raise AssertionError("Expected invalid import to be rejected.")

    ingestion = session.get(RawIngestion, ingestion_id)
    issues = session.scalars(select(ImportIssueRecord)).all()
    assert ingestion is not None
    assert ingestion.status == IngestionStatus.REJECTED
    assert len(issues) == 1
    assert issues[0].code == "TRIAL_BALANCE_NOT_TALLY"
    assert issues[0].severity == "HARD_BLOCK"
    assert issues[0].message == "Trial balance does not tally by 1000.00."
    assert issues[0].difference == 1000


def test_process_raw_ingestion_marks_failed_when_storage_object_is_missing() -> None:
    session = _session()
    tenant_id, _user_id, engagement_id, ingestion_id = _seed_raw_ingestion(
        session,
        source_channel=SourceChannel.CSV,
        file_name="trial-balance.csv",
        object_key="raw/missing.csv",
    )
    storage = InMemoryObjectStorage()

    try:
        process_raw_ingestion(
            session,
            storage=storage,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            ingestion_id=ingestion_id,
        )
    except ValueError as exc:
        assert "raw/missing.csv" in str(exc)
    else:
        raise AssertionError("Expected missing storage object to fail ingestion processing.")

    ingestion = session.get(RawIngestion, ingestion_id)
    issues = session.scalars(select(ImportIssueRecord)).all()
    assert ingestion is not None
    assert ingestion.status == IngestionStatus.FAILED
    assert issues == []


def test_process_raw_tally_nce_xml_ingestion_persists_ledgers() -> None:
    session = _session()
    tenant_id, _user_id, engagement_id, ingestion_id = _seed_raw_ingestion(
        session,
        source_channel=SourceChannel.TALLY_NCE_XML,
        file_name="FinancialStatementsforNCE.xml",
        object_key="raw/FinancialStatementsforNCE.xml",
    )
    storage = InMemoryObjectStorage()
    storage.put_bytes(
        "raw/FinancialStatementsforNCE.xml",
        b"""
        <ENVELOPE>
          <BODY>
            <LEDGER>
              <NAME>Cash</NAME>
              <PARENT>Cash-in-Hand</PARENT>
              <OPENINGBALANCE>-500</OPENINGBALANCE>
              <CLOSINGBALANCE>-1000</CLOSINGBALANCE>
            </LEDGER>
            <LEDGER>
              <NAME>Capital</NAME>
              <PARENT>Capital Account</PARENT>
              <OPENINGBALANCE>500</OPENINGBALANCE>
              <CLOSINGBALANCE>1000</CLOSINGBALANCE>
            </LEDGER>
          </BODY>
        </ENVELOPE>
        """,
    )

    rows = process_raw_ingestion(
        session,
        storage=storage,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion_id,
    )

    ingestion = session.get(RawIngestion, ingestion_id)
    assert ingestion is not None
    assert ingestion.status == IngestionStatus.VALIDATED
    assert [(row.ledger_name, row.closing_balance) for row in rows] == [
        ("Cash", -1000),
        ("Capital", 1000),
    ]


def test_process_raw_tally_xml_ingestion_is_primary_source_path() -> None:
    session = _session()
    tenant_id, _user_id, engagement_id, ingestion_id = _seed_raw_ingestion(
        session,
        source_channel=SourceChannel.TALLY_XML,
        file_name="tally-trial-balance.xml",
        object_key="raw/tally-trial-balance.xml",
    )
    storage = InMemoryObjectStorage()
    storage.put_bytes(
        "raw/tally-trial-balance.xml",
        b"""
        <ENVELOPE>
          <DSPACCNAME>
            <DSPDISPNAME>Cash</DSPDISPNAME>
          </DSPACCNAME>
          <DSPACCINFO>
            <DSPCLDRAMTA><DSPCLDRAMT>1000.00</DSPCLDRAMT></DSPCLDRAMTA>
            <DSPCLCRAMTA><DSPCLCRAMT></DSPCLCRAMT></DSPCLCRAMTA>
          </DSPACCINFO>
          <DSPACCNAME>
            <DSPDISPNAME>Capital</DSPDISPNAME>
          </DSPACCNAME>
          <DSPACCINFO>
            <DSPCLDRAMTA><DSPCLDRAMT></DSPCLDRAMT></DSPCLDRAMTA>
            <DSPCLCRAMTA><DSPCLCRAMT>1000.00</DSPCLCRAMT></DSPCLCRAMTA>
          </DSPACCINFO>
        </ENVELOPE>
        """,
    )

    rows = process_raw_ingestion(
        session,
        storage=storage,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion_id,
    )

    ingestion = session.get(RawIngestion, ingestion_id)
    issues = session.scalars(select(ImportIssueRecord)).all()
    assert ingestion is not None
    assert ingestion.status == IngestionStatus.VALIDATED
    assert [(row.ledger_name, row.closing_balance) for row in rows] == [
        ("Cash", -1000),
        ("Capital", 1000),
    ]
    assert [issue.code for issue in issues] == ["TALLY_TRIAL_BALANCE_OPENING_BALANCES_REQUIRED"]


def test_process_raw_tally_xml_package_uses_supporting_bill_and_stock_files() -> None:
    session = _session()
    tenant_id, _user_id, engagement_id, ingestion_id = _seed_raw_ingestion(
        session,
        source_channel=SourceChannel.TALLY_XML,
        file_name="ledger-master.xml",
        object_key="raw/ledger-master.xml",
    )
    storage = InMemoryObjectStorage()
    storage.put_bytes(
        "raw/ledger-master.xml",
        b"""
        <ENVELOPE>
          <LEDGER>
            <NAME>Cash</NAME>
            <PARENT>Cash-in-Hand</PARENT>
            <OPENINGBALANCE>-500</OPENINGBALANCE>
            <CLOSINGBALANCE>-1000</CLOSINGBALANCE>
          </LEDGER>
          <LEDGER>
            <NAME>Capital</NAME>
            <PARENT>Capital Account</PARENT>
            <OPENINGBALANCE>500</OPENINGBALANCE>
            <CLOSINGBALANCE>1000</CLOSINGBALANCE>
          </LEDGER>
        </ENVELOPE>
        """,
    )
    storage.put_bytes(
        "raw/bills-receivable.xml",
        b"""
        <ENVELOPE>
          <BILL>
            <LEDGERNAME>Alpha Customer</LEDGERNAME>
            <BILLNO>A-1</BILLNO>
            <BILLDATE>2025-09-01</BILLDATE>
            <DUEDATE>2025-10-01</DUEDATE>
            <PENDINGAMOUNT>1500</PENDINGAMOUNT>
          </BILL>
        </ENVELOPE>
        """,
    )
    storage.put_bytes(
        "raw/bills-payable.xml",
        b"""
        <ENVELOPE>
          <BILL>
            <LEDGERNAME>MSME Supplier</LEDGERNAME>
            <BILLNO>S-1</BILLNO>
            <BILLDATE>2025-08-01</BILLDATE>
            <DUEDATE>2025-09-15</DUEDATE>
            <PENDINGAMOUNT>2500</PENDINGAMOUNT>
          </BILL>
        </ENVELOPE>
        """,
    )
    storage.put_bytes(
        "raw/stock-summary.xml",
        b"""
        <ENVELOPE>
          <STOCKITEM>
            <STOCKITEMNAME>Finished Goods</STOCKITEMNAME>
            <PARENT>Trading Stock</PARENT>
            <OPENINGQTY>10</OPENINGQTY>
            <OPENINGVALUE>1000</OPENINGVALUE>
            <CLOSINGQTY>12</CLOSINGQTY>
            <CLOSINGVALUE>1200</CLOSINGVALUE>
          </STOCKITEM>
        </ENVELOPE>
        """,
    )
    session.add_all(
        [
            RawIngestionSourceFile(
                ingestion_id=ingestion_id,
                tenant_id=tenant_id,
                engagement_id=engagement_id,
                file_role="LEDGER_MASTER",
                file_name="ledger-master.xml",
                object_key="raw/ledger-master.xml",
                sha256_hex="1" * 64,
                byte_size=128,
                is_primary=True,
            ),
            RawIngestionSourceFile(
                ingestion_id=ingestion_id,
                tenant_id=tenant_id,
                engagement_id=engagement_id,
                file_role="BILLS_RECEIVABLE",
                file_name="bills-receivable.xml",
                object_key="raw/bills-receivable.xml",
                sha256_hex="2" * 64,
                byte_size=128,
                is_primary=False,
            ),
            RawIngestionSourceFile(
                ingestion_id=ingestion_id,
                tenant_id=tenant_id,
                engagement_id=engagement_id,
                file_role="BILLS_PAYABLE",
                file_name="bills-payable.xml",
                object_key="raw/bills-payable.xml",
                sha256_hex="3" * 64,
                byte_size=128,
                is_primary=False,
            ),
            RawIngestionSourceFile(
                ingestion_id=ingestion_id,
                tenant_id=tenant_id,
                engagement_id=engagement_id,
                file_role="STOCK_SUMMARY",
                file_name="stock-summary.xml",
                object_key="raw/stock-summary.xml",
                sha256_hex="4" * 64,
                byte_size=128,
                is_primary=False,
            ),
        ]
    )
    session.commit()

    process_raw_ingestion(
        session,
        storage=storage,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion_id,
    )

    bills = session.scalars(
        select(BillOutstandingRecord).order_by(BillOutstandingRecord.direction)
    ).all()
    stock = session.scalars(select(StockSummaryRecord)).all()
    assert [(bill.direction, bill.party_name, bill.bill_number) for bill in bills] == [
        ("PAYABLE", "MSME Supplier", "S-1"),
        ("RECEIVABLE", "Alpha Customer", "A-1"),
    ]
    assert stock[0].item_name == "Finished Goods"
    assert stock[0].closing_value == 1200


def test_clean_refresh_preserves_prior_ingestion_issues() -> None:
    session = _session()
    tenant_id, user_id, engagement_id, bad_ingestion_id = _seed_raw_ingestion(
        session,
        source_channel=SourceChannel.CSV,
        file_name="bad-trial-balance.csv",
        object_key="raw/bad-trial-balance.csv",
    )
    storage = InMemoryObjectStorage()
    storage.put_bytes(
        "raw/bad-trial-balance.csv",
        b"Ledger Name,Parent Group,Debit,Credit\nCash,Cash-in-Hand,1000,\n",
    )
    with pytest.raises(ValueError, match="TRIAL_BALANCE_NOT_TALLY"):
        process_raw_ingestion(
            session,
            storage=storage,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            ingestion_id=bad_ingestion_id,
        )
    assert session.scalar(select(ImportIssueRecord)).code == "TRIAL_BALANCE_NOT_TALLY"

    good_ingestion_id = uuid4()
    session.add(
        RawIngestion(
            ingestion_id=good_ingestion_id,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            source_channel=SourceChannel.CSV,
            status=IngestionStatus.RECEIVED,
            file_name="good-trial-balance.csv",
            object_key="raw/good-trial-balance.csv",
            sha256_hex="1" * 64,
            byte_size=128,
            imported_by=user_id,
        )
    )
    session.commit()
    storage.put_bytes(
        "raw/good-trial-balance.csv",
        (
            b"Ledger Name,Parent Group,Debit,Credit\n"
            b"Bank,Bank Accounts,2500,\n"
            b"Capital,Capital Account,,2500\n"
        ),
    )

    process_raw_ingestion(
        session,
        storage=storage,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=good_ingestion_id,
    )

    issues = session.scalars(select(ImportIssueRecord)).all()
    ledgers = session.scalars(select(NormalizedLedger).order_by(NormalizedLedger.ledger_name)).all()
    assert [(issue.ingestion_id, issue.code) for issue in issues] == [
        (bad_ingestion_id, "TRIAL_BALANCE_NOT_TALLY")
    ]
    assert [(row.ledger_name, row.ingestion_id) for row in ledgers] == [
        ("Bank", good_ingestion_id),
        ("Capital", good_ingestion_id),
    ]


def test_reimport_preserves_manual_and_prior_year_classifications() -> None:
    session = _session()
    tenant_id, user_id, engagement_id, first_ingestion_id = _seed_raw_ingestion(
        session,
        source_channel=SourceChannel.CSV,
        file_name="trial-balance.csv",
        object_key="raw/trial-balance.csv",
    )
    storage = InMemoryObjectStorage()
    storage.put_bytes(
        "raw/trial-balance.csv",
        (
            b"Ledger Name,Parent Group,Debit,Credit\n"
            b"Cash,Cash-in-Hand,1000,\n"
            b"Capital,Capital Account,,1000\n"
        ),
    )
    process_raw_ingestion(
        session,
        storage=storage,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=first_ingestion_id,
    )

    classifications = {
        row.ledger_name: row for row in session.scalars(select(LedgerClassification)).all()
    }
    cash = classifications["Cash"]
    cash.icai_note = "NOTE_11_PPE"
    cash.classification_source = ClassificationSource.USER_MANUAL
    cash.confirmed = True
    cash.override_reason = "Manually remapped by preparer."
    capital = classifications["Capital"]
    capital.classification_source = ClassificationSource.PRIOR_YEAR
    capital.reviewed_by = user_id
    capital.reviewed_at = datetime(2026, 6, 1, tzinfo=UTC)
    session.commit()

    second_ingestion_id = uuid4()
    session.add(
        RawIngestion(
            ingestion_id=second_ingestion_id,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            source_channel=SourceChannel.CSV,
            status=IngestionStatus.RECEIVED,
            file_name="trial-balance-v2.csv",
            object_key="raw/trial-balance-v2.csv",
            sha256_hex="2" * 64,
            byte_size=128,
            imported_by=user_id,
        )
    )
    session.commit()
    storage.put_bytes(
        "raw/trial-balance-v2.csv",
        (
            b"Ledger Name,Parent Group,Debit,Credit\n"
            b"Cash,Cash-in-Hand,2500,\n"
            b"Capital,Capital Account,,2500\n"
        ),
    )

    process_raw_ingestion(
        session,
        storage=storage,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=second_ingestion_id,
    )

    ledgers = {row.ledger_name: row for row in session.scalars(select(NormalizedLedger)).all()}
    reclassified = {
        row.ledger_name: row for row in session.scalars(select(LedgerClassification)).all()
    }
    assert set(reclassified) == {"Cash", "Capital"}
    cash_row = reclassified["Cash"]
    assert cash_row.classification_source == ClassificationSource.USER_MANUAL
    assert cash_row.icai_note == "NOTE_11_PPE"
    assert cash_row.confirmed is True
    assert cash_row.override_reason == "Manually remapped by preparer."
    assert cash_row.ledger_id == ledgers["Cash"].ledger_id
    assert cash_row.closing_balance == Decimal("-2500.00")
    capital_row = reclassified["Capital"]
    assert capital_row.classification_source == ClassificationSource.PRIOR_YEAR
    assert capital_row.icai_note == capital.icai_note
    assert capital_row.reviewed_by == user_id
    assert capital_row.ledger_id == ledgers["Capital"].ledger_id
    assert capital_row.closing_balance == Decimal("2500.00")


def test_process_raw_signed_balance_csv_requires_balance_convention() -> None:
    session = _session()
    tenant_id, _user_id, engagement_id, ingestion_id = _seed_raw_ingestion(
        session,
        source_channel=SourceChannel.CSV,
        file_name="signed-trial-balance.csv",
        object_key="raw/signed-trial-balance.csv",
    )
    storage = InMemoryObjectStorage()
    storage.put_bytes(
        "raw/signed-trial-balance.csv",
        b"Ledger Name,Closing Balance\nCash,-1000\nCapital,1000\n",
    )

    with pytest.raises(ValueError, match="SIGNED_BALANCE_CONVENTION_REQUIRED"):
        process_raw_ingestion(
            session,
            storage=storage,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            ingestion_id=ingestion_id,
        )

    ingestion = session.get(RawIngestion, ingestion_id)
    issue = session.scalar(select(ImportIssueRecord))
    assert ingestion is not None
    assert ingestion.status == IngestionStatus.REJECTED
    assert issue is not None
    assert issue.code == "SIGNED_BALANCE_CONVENTION_REQUIRED"
    assert issue.severity == "HARD_BLOCK"


def test_process_raw_signed_balance_csv_applies_debit_convention() -> None:
    session = _session()
    tenant_id, _user_id, engagement_id, ingestion_id = _seed_raw_ingestion(
        session,
        source_channel=SourceChannel.CSV,
        file_name="signed-trial-balance.csv",
        object_key="raw/signed-trial-balance.csv",
    )
    ingestion = session.get(RawIngestion, ingestion_id)
    assert ingestion is not None
    ingestion.balance_convention = "DEBIT"
    session.commit()
    storage = InMemoryObjectStorage()
    storage.put_bytes(
        "raw/signed-trial-balance.csv",
        b"Ledger Name,Closing Balance\nCash,-1000\nCapital,1000\n",
    )

    rows = process_raw_ingestion(
        session,
        storage=storage,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion_id,
    )

    assert ingestion.status == IngestionStatus.VALIDATED
    assert [(row.ledger_name, row.closing_balance) for row in rows] == [
        ("Cash", Decimal("1000.00")),
        ("Capital", Decimal("-1000.00")),
    ]


def test_process_tally_package_merges_trial_balance_with_ledger_master() -> None:
    session = _session()
    tenant_id, _user_id, engagement_id, ingestion_id = _seed_raw_ingestion(
        session,
        source_channel=SourceChannel.TALLY_XML,
        file_name="trial-balance.xml",
        object_key="raw/trial-balance.xml",
    )
    storage = InMemoryObjectStorage()
    storage.put_bytes(
        "raw/trial-balance.xml",
        b"""
        <ENVELOPE>
          <DSPACCNAME>
            <DSPDISPNAME>Cash</DSPDISPNAME>
          </DSPACCNAME>
          <DSPACCINFO>
            <DSPCLDRAMTA><DSPCLDRAMT>1000.00</DSPCLDRAMT></DSPCLDRAMTA>
            <DSPCLCRAMTA><DSPCLCRAMT></DSPCLCRAMT></DSPCLCRAMTA>
          </DSPACCINFO>
          <DSPACCNAME>
            <DSPDISPNAME>Capital</DSPDISPNAME>
          </DSPACCNAME>
          <DSPACCINFO>
            <DSPCLDRAMTA><DSPCLDRAMT></DSPCLDRAMT></DSPCLDRAMTA>
            <DSPCLCRAMTA><DSPCLCRAMT>1000.00</DSPCLCRAMT></DSPCLCRAMTA>
          </DSPACCINFO>
        </ENVELOPE>
        """,
    )
    storage.put_bytes(
        "raw/ledger-master.xml",
        b"""
        <ENVELOPE>
          <LEDGER>
            <NAME>Cash</NAME>
            <PARENT>Cash-in-Hand</PARENT>
            <OPENINGBALANCE>-500</OPENINGBALANCE>
            <CLOSINGBALANCE>-9999</CLOSINGBALANCE>
          </LEDGER>
          <LEDGER>
            <NAME>Capital</NAME>
            <PARENT>Capital Account</PARENT>
            <OPENINGBALANCE>500</OPENINGBALANCE>
            <CLOSINGBALANCE>9999</CLOSINGBALANCE>
          </LEDGER>
        </ENVELOPE>
        """,
    )
    session.add_all(
        [
            RawIngestionSourceFile(
                ingestion_id=ingestion_id,
                tenant_id=tenant_id,
                engagement_id=engagement_id,
                file_role="TRIAL_BALANCE",
                file_name="trial-balance.xml",
                object_key="raw/trial-balance.xml",
                sha256_hex="1" * 64,
                byte_size=128,
                is_primary=True,
            ),
            RawIngestionSourceFile(
                ingestion_id=ingestion_id,
                tenant_id=tenant_id,
                engagement_id=engagement_id,
                file_role="LEDGER_MASTER",
                file_name="ledger-master.xml",
                object_key="raw/ledger-master.xml",
                sha256_hex="2" * 64,
                byte_size=128,
                is_primary=False,
            ),
        ]
    )
    session.commit()

    rows = process_raw_ingestion(
        session,
        storage=storage,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion_id,
    )

    ingestion = session.get(RawIngestion, ingestion_id)
    issues = session.scalars(select(ImportIssueRecord)).all()
    assert ingestion is not None
    assert ingestion.status == IngestionStatus.VALIDATED
    assert issues == []
    assert [
        (row.ledger_name, row.source_parent_group, row.opening_balance, row.closing_balance)
        for row in rows
    ] == [
        ("Cash", "Cash-in-Hand", Decimal("-500.00"), Decimal("-1000.00")),
        ("Capital", "Capital Account", Decimal("500.00"), Decimal("1000.00")),
    ]


def _seed_raw_ingestion(
    session: Session,
    *,
    source_channel: SourceChannel,
    file_name: str,
    object_key: str,
) -> tuple:
    tenant_id = uuid4()
    user_id = uuid4()
    entity_id = uuid4()
    engagement_id = uuid4()
    ingestion_id = uuid4()
    session.add(Tenant(tenant_id=tenant_id, firm_name="NCE Test Firm"))
    session.add(
        User(
            user_id=user_id,
            tenant_id=tenant_id,
            email="ca@example.test",
            name="CA",
            role="firm_admin",
        )
    )
    session.add(
        ClientEntity(
            entity_id=entity_id,
            tenant_id=tenant_id,
            name="M/s Ram Traders",
            constitution="PROPRIETORSHIP",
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
            source_channel=source_channel,
            status=IngestionStatus.RECEIVED,
            file_name=file_name,
            object_key=object_key,
            sha256_hex="0" * 64,
            byte_size=128,
            imported_by=user_id,
        )
    )
    session.commit()
    return tenant_id, user_id, engagement_id, ingestion_id


def _session() -> Session:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()
