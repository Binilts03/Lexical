from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class UserRole(StrEnum):
    FIRM_ADMIN = "firm_admin"
    PROCESSOR = "processor"
    REVIEWER = "reviewer"


class EngagementStatus(StrEnum):
    DRAFT = "DRAFT"
    IN_REVIEW = "IN_REVIEW"
    APPROVED = "APPROVED"
    EXPORTED = "EXPORTED"


class StatementBasis(StrEnum):
    ACTUAL = "ACTUAL"
    PROVISIONAL = "PROVISIONAL"
    PROJECTED = "PROJECTED"


class SourceChannel(StrEnum):
    TALLY_XML = "TALLY_XML"
    TALLY_NCE_XML = "TALLY_NCE_XML"
    ZOHO_API = "ZOHO_API"
    EXCEL = "EXCEL"
    CSV = "CSV"


class IngestionStatus(StrEnum):
    RECEIVED = "RECEIVED"
    PROCESSING = "PROCESSING"
    VALIDATED = "VALIDATED"
    REJECTED = "REJECTED"
    FAILED = "FAILED"


class IngestionProcessingJobStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"


class ComparativeVersionStatus(StrEnum):
    PREPARER_CONFIRMED = "PREPARER_CONFIRMED"
    SUBMITTED = "SUBMITTED"
    REVIEWER_APPROVED = "REVIEWER_APPROVED"
    CHANGES_REQUESTED = "CHANGES_REQUESTED"
    SUPERSEDED = "SUPERSEDED"


class ClassificationConfidence(StrEnum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class ClassificationSource(StrEnum):
    PRIOR_YEAR = "PRIOR_YEAR"
    TALLY_GROUP = "TALLY_GROUP"
    ZOHO_ACCOUNT_TYPE = "ZOHO_ACCOUNT_TYPE"
    KEYWORD = "KEYWORD"
    USER_MANUAL = "USER_MANUAL"
    UNCLASSIFIED = "UNCLASSIFIED"


class ExportFormat(StrEnum):
    XLSX = "XLSX"
    PDF = "PDF"


class ExportMode(StrEnum):
    DRAFT = "DRAFT"
    FINAL = "FINAL"


class ExportStatus(StrEnum):
    GENERATED = "GENERATED"
    BLOCKED = "BLOCKED"


class BillingPlan(StrEnum):
    MONTHLY = "MONTHLY"
    ANNUAL = "ANNUAL"


class BillingOrderStatus(StrEnum):
    CREATED = "CREATED"
    VERIFIED = "VERIFIED"
    PAID = "PAID"
    FAILED = "FAILED"


class Tenant(Base):
    __tablename__ = "tenants"

    tenant_id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    firm_name: Mapped[str] = mapped_column(String(255), nullable=False)
    subscription_status: Mapped[str] = mapped_column(String(32), nullable=False, default="TRIAL")
    subscription_ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class User(Base):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("tenant_id", "email", name="uq_users_tenant_email"),)

    user_id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.tenant_id"), nullable=False)
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole, values_callable=lambda roles: [role.value for role in roles]),
        nullable=False,
    )
    password_hash: Mapped[str | None] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RefreshTokenSession(Base):
    __tablename__ = "refresh_token_sessions"
    __table_args__ = (Index("ix_refresh_token_sessions_user_active", "user_id", "revoked_at"),)

    refresh_token_id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.tenant_id"), nullable=False)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.user_id"), nullable=False)
    jti_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    replaced_by_jti_hash: Mapped[str | None] = mapped_column(String(64))
    reuse_detected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ClientEntity(Base):
    __tablename__ = "client_entities"

    entity_id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.tenant_id"), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    constitution: Mapped[str] = mapped_column(String(64), nullable=False)
    nature_of_business: Mapped[str | None] = mapped_column(Text)
    pan: Mapped[str | None] = mapped_column(String(10))
    address: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Engagement(Base):
    __tablename__ = "engagements"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "entity_id",
            "period_start",
            "period_end",
            "statement_basis",
            name="uq_engagements_tenant_entity_period_basis",
        ),
        Index("ix_engagements_tenant_id", "tenant_id"),
    )

    engagement_id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.tenant_id"), nullable=False)
    entity_id: Mapped[UUID] = mapped_column(ForeignKey("client_entities.entity_id"), nullable=False)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    comparative_period_start: Mapped[date | None] = mapped_column(Date)
    comparative_period_end: Mapped[date | None] = mapped_column(Date)
    statement_basis: Mapped[StatementBasis] = mapped_column(
        Enum(StatementBasis, values_callable=lambda bases: [basis.value for basis in bases]),
        nullable=False,
        default=StatementBasis.ACTUAL,
        server_default="ACTUAL",
    )
    status: Mapped[EngagementStatus] = mapped_column(
        Enum(EngagementStatus),
        nullable=False,
        default=EngagementStatus.DRAFT,
    )
    prior_engagement_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("engagements.engagement_id")
    )
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.user_id"), nullable=False)
    assigned_processor_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.user_id"))
    assigned_reviewer_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.user_id"))
    approved_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.user_id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_active: Mapped[bool] = mapped_column(default=True, server_default="true")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class EngagementWorkflowEvent(Base):
    __tablename__ = "engagement_workflow_events"
    __table_args__ = (Index("ix_engagement_workflow_events_engagement_id", "engagement_id"),)

    event_id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.tenant_id"), nullable=False)
    engagement_id: Mapped[UUID] = mapped_column(
        ForeignKey("engagements.engagement_id"),
        nullable=False,
    )
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.user_id"), nullable=False)
    processor_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.user_id"))
    reviewer_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.user_id"))
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BillingOrder(Base):
    __tablename__ = "billing_orders"
    __table_args__ = (Index("ix_billing_orders_tenant_id", "tenant_id"),)

    billing_order_id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.tenant_id"), nullable=False)
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.user_id"), nullable=False)
    plan: Mapped[BillingPlan] = mapped_column(
        Enum(BillingPlan, values_callable=lambda plans: [plan.value for plan in plans]),
        nullable=False,
    )
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    receipt: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    razorpay_order_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    razorpay_payment_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    status: Mapped[BillingOrderStatus] = mapped_column(
        Enum(
            BillingOrderStatus,
            values_callable=lambda statuses: [status.value for status in statuses],
        ),
        nullable=False,
        default=BillingOrderStatus.CREATED,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RazorpayWebhookEvent(Base):
    __tablename__ = "razorpay_webhook_events"

    event_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


class EngagementStateRecord(Base):
    __tablename__ = "engagement_state_records"

    engagement_id: Mapped[UUID] = mapped_column(
        ForeignKey("engagements.engagement_id"),
        primary_key=True,
    )
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.tenant_id"), nullable=False)
    comparative_source: Mapped[str] = mapped_column(String(64), nullable=False, default="NONE")
    rounding_basis: Mapped[str] = mapped_column(String(32), nullable=False, default="FULL_RUPEES")
    is_first_year: Mapped[bool] = mapped_column(nullable=False, default=False)
    is_msme: Mapped[bool] = mapped_column(nullable=False, default=False)
    as18_as28_exempt: Mapped[bool] = mapped_column(nullable=False, default=False)
    as22_deferred_tax_exemption_availed: Mapped[bool] = mapped_column(
        nullable=False,
        default=False,
    )
    cash_flow_included: Mapped[bool] = mapped_column(nullable=False, default=False)
    notes_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    updated_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.user_id"))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )


class RawIngestion(Base):
    __tablename__ = "raw_ingestions"
    __table_args__ = (Index("ix_raw_ingestions_engagement_id", "engagement_id"),)

    ingestion_id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.tenant_id"), nullable=False)
    engagement_id: Mapped[UUID] = mapped_column(
        ForeignKey("engagements.engagement_id"),
        nullable=False,
    )
    source_channel: Mapped[SourceChannel] = mapped_column(Enum(SourceChannel), nullable=False)
    status: Mapped[IngestionStatus] = mapped_column(Enum(IngestionStatus), nullable=False)
    file_name: Mapped[str | None] = mapped_column(String(255))
    object_key: Mapped[str | None] = mapped_column(String(1024))
    sha256_hex: Mapped[str | None] = mapped_column(String(64))
    byte_size: Mapped[int | None] = mapped_column()
    balance_convention: Mapped[str | None] = mapped_column(String(32), nullable=True)
    analysis_id: Mapped[UUID | None] = mapped_column(unique=True)
    source_purpose: Mapped[str | None] = mapped_column(String(64))
    source_format: Mapped[str | None] = mapped_column(String(32))
    parser_version: Mapped[str | None] = mapped_column(String(32))
    normalized_sha256_hex: Mapped[str | None] = mapped_column(String(64))
    raw_purged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.user_id"))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    imported_by: Mapped[UUID] = mapped_column(ForeignKey("users.user_id"), nullable=False)
    imported_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


class ZohoOAuthState(Base):
    __tablename__ = "zoho_oauth_states"

    state_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.tenant_id"), nullable=False)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.user_id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RawIngestionSourceFile(Base):
    __tablename__ = "raw_ingestion_source_files"

    source_file_id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    ingestion_id: Mapped[UUID] = mapped_column(
        ForeignKey("raw_ingestions.ingestion_id"),
        nullable=False,
    )
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.tenant_id"), nullable=False)
    engagement_id: Mapped[UUID] = mapped_column(
        ForeignKey("engagements.engagement_id"),
        nullable=False,
    )
    file_role: Mapped[str] = mapped_column(String(64), nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    object_key: Mapped[str] = mapped_column(String(1024), nullable=False)
    sha256_hex: Mapped[str] = mapped_column(String(64), nullable=False)
    byte_size: Mapped[int] = mapped_column(nullable=False)
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    imported_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


class ComparativeSourceVersion(Base):
    __tablename__ = "comparative_source_versions"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "engagement_id",
            "version_number",
            name="uq_comparative_version_number",
        ),
        Index("ix_comparative_source_versions_engagement_id", "engagement_id"),
    )

    version_id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    analysis_id: Mapped[UUID] = mapped_column(unique=True, nullable=False)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.tenant_id"), nullable=False)
    engagement_id: Mapped[UUID] = mapped_column(
        ForeignKey("engagements.engagement_id"),
        nullable=False,
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    source_format: Mapped[str] = mapped_column(String(32), nullable=False)
    parser_version: Mapped[str] = mapped_column(String(32), nullable=False)
    normalized_sha256_hex: Mapped[str] = mapped_column(String(64), nullable=False)
    expected_period_start: Mapped[date] = mapped_column(Date, nullable=False)
    expected_period_end: Mapped[date] = mapped_column(Date, nullable=False)
    selected_period_start: Mapped[date] = mapped_column(Date, nullable=False)
    selected_period_end: Mapped[date] = mapped_column(Date, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    presentation_unit: Mapped[str] = mapped_column(String(32), nullable=False)
    facts_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    edits_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    validations_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    declaration: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[ComparativeVersionStatus] = mapped_column(
        Enum(
            ComparativeVersionStatus,
            values_callable=lambda statuses: [status.value for status in statuses],
        ),
        nullable=False,
        default=ComparativeVersionStatus.PREPARER_CONFIRMED,
    )
    prepared_by: Mapped[UUID] = mapped_column(ForeignKey("users.user_id"), nullable=False)
    prepared_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    reviewed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.user_id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_comment: Mapped[str | None] = mapped_column(Text)
    supersedes_version_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("comparative_source_versions.version_id")
    )


class IngestionProcessingJob(Base):
    __tablename__ = "ingestion_processing_jobs"

    job_id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    ingestion_id: Mapped[UUID] = mapped_column(
        ForeignKey("raw_ingestions.ingestion_id"),
        nullable=False,
    )
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.tenant_id"), nullable=False)
    engagement_id: Mapped[UUID] = mapped_column(
        ForeignKey("engagements.engagement_id"),
        nullable=False,
    )
    status: Mapped[IngestionProcessingJobStatus] = mapped_column(
        Enum(IngestionProcessingJobStatus),
        nullable=False,
        default=IngestionProcessingJobStatus.QUEUED,
    )
    attempts: Mapped[int] = mapped_column(nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class NormalizedLedger(Base):
    __tablename__ = "normalized_ledgers"
    __table_args__ = (Index("ix_normalized_ledgers_engagement_id", "engagement_id"),)

    ledger_id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    ingestion_id: Mapped[UUID] = mapped_column(
        ForeignKey("raw_ingestions.ingestion_id"),
        nullable=False,
    )
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.tenant_id"), nullable=False)
    engagement_id: Mapped[UUID] = mapped_column(
        ForeignKey("engagements.engagement_id"),
        nullable=False,
    )
    ledger_name: Mapped[str] = mapped_column(String(512), nullable=False)
    source_parent_group: Mapped[str | None] = mapped_column(String(255))
    source_account_type: Mapped[str | None] = mapped_column(String(255))
    opening_balance: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))
    closing_balance: Mapped[Decimal] = mapped_column(Numeric(20, 2), nullable=False)


class BillOutstandingRecord(Base):
    __tablename__ = "bill_outstanding_records"
    __table_args__ = (Index("ix_bill_outstanding_records_engagement_id", "engagement_id"),)

    bill_id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    ingestion_id: Mapped[UUID] = mapped_column(
        ForeignKey("raw_ingestions.ingestion_id"),
        nullable=False,
    )
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.tenant_id"), nullable=False)
    engagement_id: Mapped[UUID] = mapped_column(
        ForeignKey("engagements.engagement_id"),
        nullable=False,
    )
    direction: Mapped[str] = mapped_column(String(16), nullable=False)
    party_name: Mapped[str] = mapped_column(String(512), nullable=False)
    bill_number: Mapped[str | None] = mapped_column(String(255))
    bill_date: Mapped[date | None] = mapped_column(Date)
    due_date: Mapped[date | None] = mapped_column(Date)
    outstanding_amount: Mapped[Decimal] = mapped_column(Numeric(20, 2), nullable=False)
    source_channel: Mapped[str] = mapped_column(String(32), nullable=False)
    ageing_days: Mapped[int] = mapped_column(Integer, nullable=False)
    ageing_bucket: Mapped[str] = mapped_column(String(64), nullable=False)
    is_msme: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_secured: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_doubtful: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class StockSummaryRecord(Base):
    __tablename__ = "stock_summary_records"

    stock_id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    ingestion_id: Mapped[UUID] = mapped_column(
        ForeignKey("raw_ingestions.ingestion_id"),
        nullable=False,
    )
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.tenant_id"), nullable=False)
    engagement_id: Mapped[UUID] = mapped_column(
        ForeignKey("engagements.engagement_id"),
        nullable=False,
    )
    item_name: Mapped[str] = mapped_column(String(512), nullable=False)
    stock_group: Mapped[str | None] = mapped_column(String(255))
    unit: Mapped[str | None] = mapped_column(String(64))
    opening_qty: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))
    opening_value: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))
    closing_qty: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))
    closing_value: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))


class ZohoAssetReferenceRecord(Base):
    __tablename__ = "zoho_asset_reference_records"

    asset_reference_id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    ingestion_id: Mapped[UUID] = mapped_column(
        ForeignKey("raw_ingestions.ingestion_id"),
        nullable=False,
    )
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.tenant_id"), nullable=False)
    engagement_id: Mapped[UUID] = mapped_column(
        ForeignKey("engagements.engagement_id"),
        nullable=False,
    )
    asset_name: Mapped[str] = mapped_column(String(512), nullable=False)
    asset_number: Mapped[str | None] = mapped_column(String(255))
    purchase_price: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))
    current_value: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))
    purchase_date: Mapped[date | None] = mapped_column(Date)
    depreciation_type: Mapped[str | None] = mapped_column(String(128))
    asset_account_id: Mapped[str | None] = mapped_column(String(255))


class LedgerClassification(Base):
    __tablename__ = "ledger_classifications"
    __table_args__ = (
        UniqueConstraint("tenant_id", "engagement_id", "ledger_id"),
        Index("ix_ledger_classifications_engagement_id", "engagement_id"),
    )

    classification_id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    ledger_id: Mapped[UUID] = mapped_column(
        ForeignKey("normalized_ledgers.ledger_id"),
        nullable=False,
    )
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.tenant_id"), nullable=False)
    engagement_id: Mapped[UUID] = mapped_column(
        ForeignKey("engagements.engagement_id"),
        nullable=False,
    )
    ledger_name: Mapped[str] = mapped_column(String(512), nullable=False)
    icai_note: Mapped[str] = mapped_column(String(128), nullable=False)
    icai_subclassification: Mapped[str | None] = mapped_column(String(128))
    confidence: Mapped[ClassificationConfidence] = mapped_column(
        Enum(ClassificationConfidence),
        nullable=False,
    )
    classification_source: Mapped[ClassificationSource] = mapped_column(
        Enum(ClassificationSource),
        nullable=False,
    )
    confirmed: Mapped[bool] = mapped_column(nullable=False, default=False)
    requires_review: Mapped[bool] = mapped_column(nullable=False, default=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    closing_balance: Mapped[Decimal] = mapped_column(Numeric(20, 2), nullable=False)
    balance_nature: Mapped[str] = mapped_column(String(16), nullable=False)
    override_reason: Mapped[str | None] = mapped_column(Text)
    reviewed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.user_id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )


class ImportIssueRecord(Base):
    __tablename__ = "import_issue_records"

    issue_id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    ingestion_id: Mapped[UUID] = mapped_column(
        ForeignKey("raw_ingestions.ingestion_id"),
        nullable=False,
    )
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.tenant_id"), nullable=False)
    engagement_id: Mapped[UUID] = mapped_column(
        ForeignKey("engagements.engagement_id"),
        nullable=False,
    )
    code: Mapped[str] = mapped_column(String(128), nullable=False)
    severity: Mapped[str] = mapped_column(String(32), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    difference: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


class GeneratedExport(Base):
    __tablename__ = "generated_exports"
    __table_args__ = (Index("ix_generated_exports_engagement_id", "engagement_id"),)

    export_id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.tenant_id"), nullable=False)
    engagement_id: Mapped[UUID] = mapped_column(
        ForeignKey("engagements.engagement_id"),
        nullable=False,
    )
    export_format: Mapped[ExportFormat] = mapped_column(
        Enum(ExportFormat, values_callable=lambda formats: [value.value for value in formats]),
        nullable=False,
    )
    mode: Mapped[ExportMode] = mapped_column(
        Enum(ExportMode, values_callable=lambda modes: [value.value for value in modes]),
        nullable=False,
    )
    status: Mapped[ExportStatus] = mapped_column(
        Enum(ExportStatus, values_callable=lambda statuses: [value.value for value in statuses]),
        nullable=False,
    )
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    object_key: Mapped[str] = mapped_column(String(1024), nullable=False)
    sha256_hex: Mapped[str] = mapped_column(String(64), nullable=False)
    canonical_state_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    source_package_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    byte_size: Mapped[int] = mapped_column(nullable=False)
    validation_summary: Mapped[str] = mapped_column(Text, nullable=False)
    generated_by: Mapped[UUID] = mapped_column(ForeignKey("users.user_id"), nullable=False)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


class EngagementComplianceProfile(Base):
    __tablename__ = "engagement_compliance_profiles"

    engagement_id: Mapped[UUID] = mapped_column(
        ForeignKey("engagements.engagement_id"),
        primary_key=True,
    )
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.tenant_id"), nullable=False)
    entity_signatory_name: Mapped[str | None] = mapped_column(String(255))
    entity_signatory_designation: Mapped[str | None] = mapped_column(String(128))
    entity_signing_place: Mapped[str | None] = mapped_column(String(128))
    entity_signing_date: Mapped[date | None] = mapped_column(Date)
    ca_name: Mapped[str | None] = mapped_column(String(255))
    ca_membership_number: Mapped[str | None] = mapped_column(String(6))
    firm_registration_number: Mapped[str | None] = mapped_column(String(32))
    ca_signing_place: Mapped[str | None] = mapped_column(String(128))
    ca_signing_date: Mapped[date | None] = mapped_column(Date)
    udin: Mapped[str | None] = mapped_column(String(32))
    msme_no_amounts_due: Mapped[bool] = mapped_column(nullable=False, default=False)
    msme_principal_outstanding: Mapped[Decimal] = mapped_column(
        Numeric(20, 2),
        nullable=False,
        default=Decimal("0.00"),
    )
    msme_interest_outstanding: Mapped[Decimal] = mapped_column(
        Numeric(20, 2),
        nullable=False,
        default=Decimal("0.00"),
    )
    updated_by: Mapped[UUID] = mapped_column(ForeignKey("users.user_id"), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )
