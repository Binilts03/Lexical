from datetime import date
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.application.import_persistence import persist_normalized_ledgers
from app.domain.imports.models import (
    AgeingBucket,
    BillOutstanding,
    ImportResult,
    StockSummaryRow,
    ZohoAssetReference,
)
from app.domain.imports.models import NormalizedLedger as ParsedLedger
from app.domain.imports.models import SourceChannel as ParsedSourceChannel
from app.persistence.models import (
    Base,
    BillOutstandingRecord,
    ClassificationConfidence,
    ClassificationSource,
    ClientEntity,
    Engagement,
    EngagementStateRecord,
    EngagementStatus,
    IngestionStatus,
    LedgerClassification,
    NormalizedLedger,
    RawIngestion,
    SourceChannel,
    StockSummaryRecord,
    Tenant,
    User,
    ZohoAssetReferenceRecord,
)


def test_persist_normalized_ledgers_records_rows_for_existing_raw_ingestion() -> None:
    session = _session()
    tenant_id, user_id, engagement_id, ingestion_id = _seed_raw_ingestion(session)
    result = ImportResult(
        source_channel=ParsedSourceChannel.TALLY_XML,
        ledgers=[
            ParsedLedger(
                ledger_name="Cash",
                source_parent_group="Cash-in-Hand",
                source_account_type=None,
                opening_balance=-1000.0,
                closing_balance=-1500.25,
                source_channel=ParsedSourceChannel.TALLY_XML,
            ),
            ParsedLedger(
                ledger_name="Capital Account",
                source_parent_group="Capital Account",
                source_account_type=None,
                opening_balance=1000.0,
                closing_balance=1500.25,
                source_channel=ParsedSourceChannel.TALLY_XML,
            ),
        ],
        issues=[],
        trade_receivables=[
            BillOutstanding(
                party_name="Alpha Customer",
                bill_number="A-1",
                bill_date=date(2025, 9, 1),
                due_date=date(2025, 10, 1),
                outstanding_amount=1500.0,
                source_channel=ParsedSourceChannel.TALLY_XML,
                ageing_days=182,
                ageing_bucket=AgeingBucket.LESS_THAN_OR_EQUAL_6_MONTHS,
            )
        ],
        trade_payables=[
            BillOutstanding(
                party_name="MSME Supplier",
                bill_number="S-1",
                bill_date=date(2025, 8, 1),
                due_date=date(2025, 9, 15),
                outstanding_amount=2500.0,
                source_channel=ParsedSourceChannel.TALLY_XML,
                ageing_days=197,
                ageing_bucket=AgeingBucket.MORE_THAN_6_MONTHS,
                is_msme=True,
            )
        ],
        stock_summary=[
            StockSummaryRow(
                item_name="Finished Goods",
                stock_group="Trading Stock",
                opening_qty=10,
                opening_value=1000,
                closing_qty=12,
                closing_value=1200,
            )
        ],
        asset_references=[
            ZohoAssetReference(
                asset_name="Laptop",
                asset_number="FA-1",
                purchase_price=100000,
                current_value=60000,
                purchase_date=date(2025, 5, 1),
                depreciation_type="SLM",
                asset_account_id="fixed-assets",
            )
        ],
    )

    persisted = persist_normalized_ledgers(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion_id,
        result=result,
    )

    rows = session.scalars(
        select(NormalizedLedger).order_by(NormalizedLedger.ledger_name)
    ).all()
    assert len(persisted) == 2
    assert [row.ledger_name for row in rows] == ["Capital Account", "Cash"]
    assert all(row.tenant_id == tenant_id for row in rows)
    assert all(row.engagement_id == engagement_id for row in rows)
    assert all(row.ingestion_id == ingestion_id for row in rows)
    assert rows[0].opening_balance == Decimal("1000.00")
    assert rows[0].closing_balance == Decimal("1500.25")
    assert rows[1].opening_balance == Decimal("-1000.00")
    assert rows[1].closing_balance == Decimal("-1500.25")
    bill_rows = session.scalars(
        select(BillOutstandingRecord).order_by(BillOutstandingRecord.direction)
    ).all()
    assert [(row.direction, row.party_name, row.bill_number) for row in bill_rows] == [
        ("PAYABLE", "MSME Supplier", "S-1"),
        ("RECEIVABLE", "Alpha Customer", "A-1"),
    ]
    assert bill_rows[0].outstanding_amount == Decimal("2500.00")
    assert bill_rows[0].is_msme is True
    assert bill_rows[1].ageing_bucket == "LESS_THAN_OR_EQUAL_6_MONTHS"
    stock_rows = session.scalars(select(StockSummaryRecord)).all()
    assert len(stock_rows) == 1
    assert stock_rows[0].item_name == "Finished Goods"
    assert stock_rows[0].stock_group == "Trading Stock"
    assert stock_rows[0].closing_value == Decimal("1200.00")
    asset_rows = session.scalars(select(ZohoAssetReferenceRecord)).all()
    assert len(asset_rows) == 1
    assert asset_rows[0].asset_name == "Laptop"
    assert asset_rows[0].asset_number == "FA-1"
    assert asset_rows[0].current_value == Decimal("60000.00")


def test_persist_normalized_ledgers_rejects_wrong_tenant_or_engagement() -> None:
    session = _session()
    _tenant_id, _user_id, _engagement_id, ingestion_id = _seed_raw_ingestion(session)

    try:
        persist_normalized_ledgers(
            session,
            tenant_id=uuid4(),
            engagement_id=uuid4(),
            ingestion_id=ingestion_id,
            result=ImportResult(
                source_channel=ParsedSourceChannel.EXCEL_CSV,
                ledgers=[],
                issues=[],
            ),
        )
    except ValueError as exc:
        assert str(exc) == "Raw ingestion does not belong to tenant and engagement."
    else:
        raise AssertionError("Expected mismatched lineage to be rejected.")


def test_persist_normalized_ledgers_replaces_previous_current_source_rows() -> None:
    session = _session()
    tenant_id, user_id, engagement_id, first_ingestion_id = _seed_raw_ingestion(session)
    first_result = ImportResult(
        source_channel=ParsedSourceChannel.TALLY_XML,
        ledgers=[
            ParsedLedger(
                ledger_name="Cash",
                source_parent_group="Cash-in-Hand",
                source_account_type=None,
                opening_balance=None,
                closing_balance=-1500.0,
                source_channel=ParsedSourceChannel.TALLY_XML,
            )
        ],
        issues=[],
        trade_receivables=[
            BillOutstanding(
                party_name="Old Customer",
                bill_number="OLD-1",
                bill_date=None,
                due_date=None,
                outstanding_amount=1500.0,
                source_channel=ParsedSourceChannel.TALLY_XML,
                ageing_days=10,
                ageing_bucket=AgeingBucket.LESS_THAN_OR_EQUAL_6_MONTHS,
            )
        ],
        stock_summary=[
            StockSummaryRow(
                item_name="Old Stock",
                stock_group=None,
                opening_qty=None,
                opening_value=None,
                closing_qty=None,
                closing_value=3000,
            )
        ],
        asset_references=[
            ZohoAssetReference(
                asset_name="Old Laptop",
                asset_number=None,
                purchase_price=None,
                current_value=60000,
                purchase_date=None,
                depreciation_type=None,
                asset_account_id=None,
            )
        ],
    )
    persist_normalized_ledgers(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=first_ingestion_id,
        result=first_result,
    )
    second_ingestion_id = uuid4()
    session.add(
        RawIngestion(
            ingestion_id=second_ingestion_id,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            source_channel=SourceChannel.TALLY_XML,
            status=IngestionStatus.RECEIVED,
            file_name="ledger-master-refresh.xml",
            object_key="tenants/raw-refresh.xml",
            sha256_hex="1" * 64,
            byte_size=256,
            imported_by=user_id,
        )
    )
    session.commit()
    second_result = ImportResult(
        source_channel=ParsedSourceChannel.TALLY_XML,
        ledgers=[
            ParsedLedger(
                ledger_name="Bank",
                source_parent_group="Bank Accounts",
                source_account_type=None,
                opening_balance=None,
                closing_balance=-2500.0,
                source_channel=ParsedSourceChannel.TALLY_XML,
            )
        ],
        issues=[],
        trade_payables=[
            BillOutstanding(
                party_name="New Supplier",
                bill_number="NEW-1",
                bill_date=None,
                due_date=None,
                outstanding_amount=2500.0,
                source_channel=ParsedSourceChannel.TALLY_XML,
                ageing_days=12,
                ageing_bucket=AgeingBucket.LESS_THAN_OR_EQUAL_6_MONTHS,
            )
        ],
        stock_summary=[
            StockSummaryRow(
                item_name="New Stock",
                stock_group=None,
                opening_qty=None,
                opening_value=None,
                closing_qty=None,
                closing_value=4000,
            )
        ],
        asset_references=[
            ZohoAssetReference(
                asset_name="New Laptop",
                asset_number=None,
                purchase_price=None,
                current_value=70000,
                purchase_date=None,
                depreciation_type=None,
                asset_account_id=None,
            )
        ],
    )

    persist_normalized_ledgers(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=second_ingestion_id,
        result=second_result,
    )

    ledgers = session.scalars(select(NormalizedLedger)).all()
    bills = session.scalars(select(BillOutstandingRecord)).all()
    stock_rows = session.scalars(select(StockSummaryRecord)).all()
    asset_rows = session.scalars(select(ZohoAssetReferenceRecord)).all()
    assert [(row.ledger_name, row.ingestion_id) for row in ledgers] == [
        ("Bank", second_ingestion_id)
    ]
    assert [(row.direction, row.party_name, row.ingestion_id) for row in bills] == [
        ("PAYABLE", "New Supplier", second_ingestion_id)
    ]
    assert [(row.item_name, row.ingestion_id) for row in stock_rows] == [
        ("New Stock", second_ingestion_id)
    ]
    assert [(row.asset_name, row.ingestion_id) for row in asset_rows] == [
        ("New Laptop", second_ingestion_id)
    ]


def test_refreshed_import_clears_stale_classifications_and_note_review() -> None:
    session = _session()
    tenant_id, user_id, engagement_id, first_ingestion_id = _seed_raw_ingestion(session)
    persist_normalized_ledgers(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=first_ingestion_id,
        result=ImportResult(
            source_channel=ParsedSourceChannel.TALLY_XML,
            ledgers=[
                ParsedLedger(
                    ledger_name="Cash",
                    source_parent_group="Cash-in-Hand",
                    source_account_type=None,
                    opening_balance=None,
                    closing_balance=-1500.0,
                    source_channel=ParsedSourceChannel.TALLY_XML,
                )
            ],
            issues=[],
        ),
    )
    cash_ledger = session.scalar(select(NormalizedLedger))
    assert cash_ledger is not None
    session.add(
        LedgerClassification(
            ledger_id=cash_ledger.ledger_id,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            ledger_name="Cash",
            icai_note="NOTE_17_CASH_AND_BANK",
            icai_subclassification=None,
            confidence=ClassificationConfidence.HIGH,
            classification_source=ClassificationSource.TALLY_GROUP,
            confirmed=True,
            requires_review=False,
            reason="Mapped from Tally group.",
            closing_balance=Decimal("-1500.00"),
            balance_nature="DEBIT",
        )
    )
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
        notes_json={
            "review": {
                "note_17": {"status": "APPROVED", "approved_by": str(user_id)},
            }
        },
    )
    session.add(state)
    engagement = session.get(Engagement, engagement_id)
    assert engagement is not None
    engagement.status = EngagementStatus.APPROVED
    engagement.approved_by = user_id
    second_ingestion_id = uuid4()
    session.add(
        RawIngestion(
            ingestion_id=second_ingestion_id,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            source_channel=SourceChannel.TALLY_XML,
            status=IngestionStatus.RECEIVED,
            file_name="ledger-master-refresh.xml",
            object_key="tenants/raw-refresh.xml",
            sha256_hex="2" * 64,
            byte_size=256,
            imported_by=user_id,
        )
    )
    session.commit()

    persist_normalized_ledgers(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=second_ingestion_id,
        result=ImportResult(
            source_channel=ParsedSourceChannel.TALLY_XML,
            ledgers=[
                ParsedLedger(
                    ledger_name="Bank",
                    source_parent_group="Bank Accounts",
                    source_account_type=None,
                    opening_balance=None,
                    closing_balance=-2500.0,
                    source_channel=ParsedSourceChannel.TALLY_XML,
                )
            ],
            issues=[],
        ),
    )

    session.refresh(state)
    assert session.scalar(select(LedgerClassification)) is None
    assert [row.ledger_name for row in session.scalars(select(NormalizedLedger)).all()] == [
        "Bank"
    ]
    assert state.notes_json["review"]["note_17"]["status"] == "DRAFT"
    assert state.notes_json["review"]["note_17"].get("approved_by") is None
    assert session.get(Engagement, engagement_id).status == EngagementStatus.DRAFT


def _seed_raw_ingestion(session: Session) -> tuple:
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
            source_channel=SourceChannel.TALLY_XML,
            status=IngestionStatus.RECEIVED,
            file_name="ledger-master.xml",
            object_key="tenants/raw.xml",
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
