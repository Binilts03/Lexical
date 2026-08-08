from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.application.classification_persistence import (
    apply_classification_override,
    classify_engagement_ledgers,
)
from app.persistence.models import (
    Base,
    ClientEntity,
    Engagement,
    EngagementStateRecord,
    EngagementStatus,
    LedgerClassification,
    NormalizedLedger,
    RawIngestion,
    SourceChannel,
    Tenant,
    User,
)


def test_classify_engagement_ledgers_persists_suggestions_and_unclassified_balance() -> None:
    session = _session()
    tenant_id, _user_id, engagement_id, ingestion_id = _seed_engagement_with_ingestion(
        session,
        source_channel=SourceChannel.TALLY_XML,
    )
    _add_ledger(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion_id,
        ledger_name="Cash",
        source_parent_group="Cash-in-Hand",
        closing_balance=Decimal("-1000.00"),
    )
    _add_ledger(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion_id,
        ledger_name="Founder suspense",
        source_parent_group="Custom Group",
        closing_balance=Decimal("250.00"),
    )
    session.commit()

    summary = classify_engagement_ledgers(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )

    persisted = session.scalars(
        select(LedgerClassification).order_by(LedgerClassification.ledger_name)
    ).all()
    assert summary.unclassified_balance == Decimal("250.00")
    assert [(row.ledger_name, row.icai_note, row.confirmed) for row in persisted] == [
        ("Cash", "NOTE_17_CASH_AND_BANK", True),
        ("Founder suspense", "UNCLASSIFIED", False),
    ]
    assert persisted[1].requires_review is True


def test_classify_engagement_ledgers_uses_tally_report_group_rows() -> None:
    session = _session()
    tenant_id, _user_id, engagement_id, ingestion_id = _seed_engagement_with_ingestion(
        session,
        source_channel=SourceChannel.TALLY_XML,
    )
    rows = [
        ("Current Liabilities", Decimal("1526292.00")),
        ("Current Assets", Decimal("-43092.00")),
        ("Sales Accounts", Decimal("36000.00")),
        ("Purchase Accounts", Decimal("-1521000.00")),
        ("Indirect Expenses", Decimal("1800.00")),
    ]
    for ledger_name, closing_balance in rows:
        _add_ledger(
            session,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            ingestion_id=ingestion_id,
            ledger_name=ledger_name,
            source_parent_group=None,
            closing_balance=closing_balance,
        )
    session.commit()

    summary = classify_engagement_ledgers(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )

    persisted = session.scalars(
        select(LedgerClassification).order_by(LedgerClassification.ledger_name)
    ).all()
    assert summary.unclassified_balance == Decimal("0")
    assert {row.ledger_name: row.icai_note for row in persisted} == {
        "Current Assets": "NOTE_13_OR_18_OTHER_CURRENT_ASSET_REVIEW",
        "Current Liabilities": "NOTE_10_OR_8_CURRENT_LIABILITY_REVIEW",
        "Indirect Expenses": "NOTE_26_OTHER_EXPENSES",
        "Purchase Accounts": "NOTE_21_OR_26_PURCHASES_REVIEW",
        "Sales Accounts": "NOTE_19_REVENUE_FROM_OPERATIONS",
    }


def test_manual_classification_override_is_audited_and_updates_confirmation() -> None:
    session = _session()
    tenant_id, user_id, engagement_id, ingestion_id = _seed_engagement_with_ingestion(session)
    ledger = _add_ledger(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion_id,
        ledger_name="Founder suspense",
        source_parent_group="Custom Group",
        closing_balance=Decimal("250.00"),
    )
    session.commit()
    classify_engagement_ledgers(session, tenant_id=tenant_id, engagement_id=engagement_id)

    classification = apply_classification_override(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ledger_id=ledger.ledger_id,
        changed_by=user_id,
        icai_note="NOTE_18_OTHER_CURRENT_ASSETS",
        icai_subclassification="OTHER_ADVANCES",
        reason="Reviewed supporting schedule.",
    )

    assert classification.icai_note == "NOTE_18_OTHER_CURRENT_ASSETS"
    assert classification.icai_subclassification == "OTHER_ADVANCES"
    assert classification.classification_source == "USER_MANUAL"
    assert classification.confirmed is False
    assert classification.requires_review is True
    assert classification.reviewed_by is None
    assert classification.override_reason == "Reviewed supporting schedule."
    assert classification.reviewed_at is None


def test_classification_override_invalidates_affected_note_review_approvals() -> None:
    session = _session()
    tenant_id, user_id, engagement_id, ingestion_id = _seed_engagement_with_ingestion(
        session,
        source_channel=SourceChannel.TALLY_XML,
    )
    ledger = _add_ledger(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion_id,
        ledger_name="Cash",
        source_parent_group="Cash-in-Hand",
        closing_balance=Decimal("-1000.00"),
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
                "note_18": {"status": "APPROVED", "approved_by": str(user_id)},
            }
        },
    )
    session.add(state)
    engagement = session.get(Engagement, engagement_id)
    assert engagement is not None
    engagement.status = EngagementStatus.APPROVED
    engagement.approved_by = user_id
    session.commit()
    classify_engagement_ledgers(session, tenant_id=tenant_id, engagement_id=engagement_id)

    apply_classification_override(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ledger_id=ledger.ledger_id,
        changed_by=user_id,
        icai_note="NOTE_18_OTHER_CURRENT_ASSETS",
        icai_subclassification="OTHER_ADVANCES",
        reason="Cash ledger was reclassified after review.",
    )

    session.refresh(state)
    assert state.notes_json["review"]["note_17"]["status"] == "DRAFT"
    assert state.notes_json["review"]["note_18"]["status"] == "DRAFT"
    assert state.notes_json["review"]["note_17"].get("approved_by") is None
    assert session.get(Engagement, engagement_id).status == EngagementStatus.DRAFT


def test_manual_classification_balance_refresh_invalidates_note_review_approval() -> None:
    session = _session()
    tenant_id, user_id, engagement_id, ingestion_id = _seed_engagement_with_ingestion(
        session,
        source_channel=SourceChannel.TALLY_XML,
    )
    ledger = _add_ledger(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion_id,
        ledger_name="Founder suspense",
        source_parent_group="Custom Group",
        closing_balance=Decimal("-1000.00"),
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
                "note_18": {"status": "APPROVED", "approved_by": str(user_id)},
            }
        },
    )
    session.add(state)
    session.commit()
    classify_engagement_ledgers(session, tenant_id=tenant_id, engagement_id=engagement_id)
    apply_classification_override(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ledger_id=ledger.ledger_id,
        changed_by=user_id,
        icai_note="NOTE_18_OTHER_CURRENT_ASSETS",
        icai_subclassification="OTHER_ADVANCES",
        reason="Manual classification from source schedule.",
    )
    state.notes_json = {
        "review": {
            "note_18": {"status": "APPROVED", "approved_by": str(user_id)},
        }
    }
    ledger.closing_balance = Decimal("-1250.00")
    session.commit()

    summary = classify_engagement_ledgers(session, tenant_id=tenant_id, engagement_id=engagement_id)

    classification = summary.classifications[0]
    session.refresh(state)
    assert classification.icai_note == "NOTE_18_OTHER_CURRENT_ASSETS"
    assert classification.classification_source == "USER_MANUAL"
    assert classification.closing_balance == Decimal("-1250.00")
    assert state.notes_json["review"]["note_18"]["status"] == "DRAFT"
    assert state.notes_json["review"]["note_18"].get("approved_by") is None


def test_removed_source_ledger_deletes_stale_classification_and_invalidates_note_review() -> None:
    session = _session()
    tenant_id, user_id, engagement_id, ingestion_id = _seed_engagement_with_ingestion(
        session,
        source_channel=SourceChannel.TALLY_XML,
    )
    ledger = _add_ledger(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion_id,
        ledger_name="Cash",
        source_parent_group="Cash-in-Hand",
        closing_balance=Decimal("-1000.00"),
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
    session.commit()
    classify_engagement_ledgers(session, tenant_id=tenant_id, engagement_id=engagement_id)
    assert session.scalar(select(LedgerClassification)) is not None

    session.delete(ledger)
    session.commit()
    summary = classify_engagement_ledgers(session, tenant_id=tenant_id, engagement_id=engagement_id)

    session.refresh(state)
    assert summary.classifications == []
    assert session.scalar(select(LedgerClassification)) is None
    assert state.notes_json["review"]["note_17"]["status"] == "DRAFT"
    assert state.notes_json["review"]["note_17"].get("approved_by") is None


def _seed_engagement_with_ingestion(
    session: Session,
    source_channel: SourceChannel = SourceChannel.CSV,
) -> tuple[UUID, UUID, UUID, UUID]:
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
            status="VALIDATED",
            file_name="trial-balance.csv",
            object_key="raw/trial-balance.csv",
            sha256_hex="0" * 64,
            byte_size=128,
            imported_by=user_id,
        )
    )
    session.commit()
    return tenant_id, user_id, engagement_id, ingestion_id


def _add_ledger(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
    ingestion_id: UUID,
    ledger_name: str,
    source_parent_group: str | None,
    closing_balance: Decimal,
) -> NormalizedLedger:
    ledger = NormalizedLedger(
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion_id,
        ledger_name=ledger_name,
        source_parent_group=source_parent_group,
        source_account_type=None,
        opening_balance=None,
        closing_balance=closing_balance,
    )
    session.add(ledger)
    return ledger


def _session() -> Session:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()
