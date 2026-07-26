import hashlib
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID, uuid4

import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.auth import get_current_user, get_optional_current_user, resolve_tenant_id
from app.api.upload_utils import (
    EXCEL_CSV_EXTENSIONS,
    XML_EXTENSIONS,
    read_limited_upload,
    validate_upload_extension,
)
from app.api.workflow_auth import require_mutable_engagement, require_preparer_action
from app.application.connected_imports import persist_connected_zoho_import
from app.application.ingestion import ObjectStorage
from app.application.storage import build_object_storage
from app.core.config import get_settings
from app.domain.import_validation import (
    ImportValidationError,
    TrialBalanceInputRow,
    validate_trial_balance_import,
)
from app.domain.imports.common import require_preprocessing_acknowledgement
from app.domain.imports.excel_csv import parse_excel_csv_import
from app.domain.imports.models import (
    AgeingBucket,
    BalanceConvention,
    ImportHardBlock,
    ImportResult,
    Severity,
    SourceChannel,
)
from app.domain.imports.tally_xml import parse_tally_import
from app.domain.imports.zoho import (
    InMemoryZohoTokenStore,
    ZohoBooksClient,
    ZohoOAuthClient,
    ZohoOAuthConfig,
    build_authorization_url,
    pull_zoho_import,
)
from app.domain.msme import MsmeCriteria, determine_msme_status
from app.domain.note_applicability import (
    DisclosureTrigger,
    NoteApplicabilityContext,
    build_note_applicability,
)
from app.domain.trial_balance_summary import trial_balance_summary
from app.persistence.models import RawIngestion, User, ZohoOAuthState
from app.persistence.session import get_session

router = APIRouter(prefix="/engine", tags=["engine"])
_ZOHO_OAUTH_STATE_TTL = timedelta(minutes=15)


def get_engine_object_storage() -> ObjectStorage:
    return build_object_storage()


def get_zoho_http_client() -> httpx.Client:
    return httpx.Client(timeout=30)


def require_user_unless_public_validation(
    current_user: Annotated[User | None, Depends(get_optional_current_user)],
) -> User | None:
    """Allow anonymous import validation only when it is explicitly enabled."""
    if get_settings().public_import_validation_enabled:
        return current_user
    if current_user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer token.",
        )
    return current_user


class MsmeDetermineRequest(BaseModel):
    securities_not_listed: bool
    not_bank_fi_insurance: bool
    turnover_crore: float
    borrowings_crore: float
    not_holding_subsidiary_of_non_msme: bool


class MsmeDetermineResponse(BaseModel):
    is_msme: bool
    entity_category: str
    as18_as28_exempt: bool
    non_applicable_standards: list[str]
    partial_relaxations: list[str]


class TrialBalanceRowRequest(BaseModel):
    ledger_name: str
    parent_group: str | None = None
    primary_group: str | None = None
    debit: float | None = None
    credit: float | None = None
    closing_balance: float | None = None
    opening_balance: float | None = None
    balance_type: Literal["Dr", "Cr", "DR", "CR"] | None = None


class TrialBalanceValidateRequest(BaseModel):
    rows: list[TrialBalanceRowRequest] = Field(default_factory=list)
    positive_values_represent: Literal["DEBIT", "CREDIT"] | None = None
    require_tally_check: bool = True


class LedgerRowResponse(BaseModel):
    ledger_name: str
    parent_group: str | None
    primary_group: str | None
    closing_balance: float
    opening_balance: float | None


class ImportIssueResponse(BaseModel):
    code: str
    severity: str
    message: str


class TrialBalanceValidateResponse(BaseModel):
    rows: list[LedgerRowResponse]
    summary: dict
    issues: list[ImportIssueResponse]


class NoteApplicabilityRequest(BaseModel):
    is_msme: bool = False
    as18_as28_exempt: bool = False
    as22_deferred_tax_exemption_availed: bool = False
    additional_disclosures: list[DisclosureTrigger] = []


class NoteResponse(BaseModel):
    number: int
    title: str
    visible: bool
    hidden_reason: str | None = None


class NoteApplicabilityResponse(BaseModel):
    notes: dict[str, NoteResponse]


class NormalizedLedgerResponse(BaseModel):
    ledger_name: str
    source_parent_group: str | None
    source_account_type: str | None
    opening_balance: float | None
    closing_balance: float
    source_channel: SourceChannel
    import_id: str


class ImportIssueDetailResponse(BaseModel):
    code: str
    severity: Severity
    message: str
    difference: float | None = None


class BillOutstandingResponse(BaseModel):
    party_name: str
    bill_number: str | None
    bill_date: date | None
    due_date: date | None
    outstanding_amount: float
    source_channel: SourceChannel
    ageing_days: int
    ageing_bucket: AgeingBucket
    is_msme: bool = False


class StockSummaryRowResponse(BaseModel):
    item_name: str
    stock_group: str | None
    opening_qty: float | None
    opening_value: float | None
    closing_qty: float | None
    closing_value: float | None


class ZohoAssetReferenceResponse(BaseModel):
    asset_name: str
    asset_number: str | None
    purchase_price: float | None
    current_value: float | None
    purchase_date: date | None
    depreciation_type: str | None
    asset_account_id: str | None


class ImportResultResponse(BaseModel):
    source_channel: SourceChannel
    ledgers: list[NormalizedLedgerResponse]
    issues: list[ImportIssueDetailResponse]
    trade_receivables: list[BillOutstandingResponse]
    trade_payables: list[BillOutstandingResponse]
    stock_summary: list[StockSummaryRowResponse]
    asset_references: list[ZohoAssetReferenceResponse]
    preprocessing_notice_acknowledgement_required: bool


class ZohoAuthorizeUrlResponse(BaseModel):
    authorize_url: str
    state: str


class ZohoCallbackImportRequest(BaseModel):
    tenant_id: UUID | None = None  # deprecated shim; derived from the auth token
    engagement_id: UUID
    organization_id: str
    code: str
    state: str
    period_start: date
    period_end: date
    accounts_base_url: str | None = None


class ZohoConnectedImportResponse(BaseModel):
    ingestion_id: UUID
    tenant_id: UUID
    engagement_id: UUID
    source_channel: SourceChannel
    status: str
    file_name: str
    object_key: str
    sha256_hex: str
    byte_size: int
    ledger_count: int
    receivable_count: int
    payable_count: int
    asset_reference_count: int
    issue_count: int


@router.post("/msme/determine", response_model=MsmeDetermineResponse)
def determine_msme(
    payload: MsmeDetermineRequest,
    _current_user: Annotated[User, Depends(get_current_user)],
) -> MsmeDetermineResponse:
    determination = determine_msme_status(MsmeCriteria(**payload.model_dump()))
    return MsmeDetermineResponse(
        is_msme=determination.is_msme,
        entity_category=determination.entity_category,
        as18_as28_exempt=determination.as18_as28_exempt,
        non_applicable_standards=sorted(determination.non_applicable_standards),
        partial_relaxations=sorted(determination.partial_relaxations),
    )


@router.post("/imports/trial-balance/validate", response_model=TrialBalanceValidateResponse)
def validate_trial_balance(
    payload: TrialBalanceValidateRequest,
    _current_user: Annotated[User | None, Depends(require_user_unless_public_validation)],
) -> TrialBalanceValidateResponse:
    if len(payload.rows) > get_settings().max_trial_balance_rows:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=(
                "Trial balance row count exceeds the configured "
                f"{get_settings().max_trial_balance_rows} row limit."
            ),
        )
    try:
        result = validate_trial_balance_import(
            [TrialBalanceInputRow(**row.model_dump()) for row in payload.rows],
            positive_values_represent=payload.positive_values_represent,
            require_tally_check=payload.require_tally_check,
        )
    except ImportValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "code": exc.code,
                "severity": exc.severity,
                "message": str(exc),
                "difference": exc.difference,
            },
        ) from exc

    return TrialBalanceValidateResponse(
        rows=[
            LedgerRowResponse(
                ledger_name=row.ledger_name,
                parent_group=row.parent_group,
                primary_group=row.primary_group,
                closing_balance=row.closing_balance,
                opening_balance=row.opening_balance,
            )
            for row in result.rows
        ],
        summary=trial_balance_summary(row.closing_balance for row in result.rows),
        issues=[
            ImportIssueResponse(code=issue.code, severity=issue.severity, message=issue.message)
            for issue in result.issues
        ],
    )


@router.post("/imports/excel-csv/validate", response_model=ImportResultResponse)
async def validate_excel_csv_import(
    file: Annotated[UploadFile, File()],
    _current_user: Annotated[User | None, Depends(require_user_unless_public_validation)],
    preprocessing_acknowledged: Annotated[bool, Form()] = False,
    engagement_period_start: Annotated[date | None, Form()] = None,
    engagement_period_end: Annotated[date | None, Form()] = None,
    positive_values_represent: Annotated[BalanceConvention | None, Form()] = None,
) -> ImportResultResponse:
    del engagement_period_start, engagement_period_end
    validate_upload_extension(file.filename, EXCEL_CSV_EXTENSIONS)
    try:
        require_preprocessing_acknowledgement(preprocessing_acknowledged)
        result = parse_excel_csv_import(
            file.filename or "trial-balance",
            await read_limited_upload(file),
            positive_values_represent=positive_values_represent,
        )
    except ImportHardBlock as exc:
        raise _import_hard_block_http_error(exc) from exc

    return _import_result_response(result)


@router.post("/imports/tally/validate", response_model=ImportResultResponse)
async def validate_tally_xml_import(
    engagement_period_end: Annotated[date, Form()],
    entity_constitution: Annotated[str, Form()],
    _current_user: Annotated[User | None, Depends(require_user_unless_public_validation)],
    preprocessing_acknowledged: Annotated[bool, Form()] = False,
    engagement_period_start: Annotated[date | None, Form()] = None,
    ledger_master: Annotated[UploadFile | None, File()] = None,
    bills_receivable: Annotated[UploadFile | None, File()] = None,
    bills_payable: Annotated[UploadFile | None, File()] = None,
    stock_summary: Annotated[UploadFile | None, File()] = None,
    nce_xml: Annotated[UploadFile | None, File()] = None,
    trial_balance: Annotated[UploadFile | None, File()] = None,
) -> ImportResultResponse:
    del engagement_period_start
    for upload in (
        ledger_master,
        bills_receivable,
        bills_payable,
        stock_summary,
        nce_xml,
        trial_balance,
    ):
        if upload is not None:
            validate_upload_extension(upload.filename, XML_EXTENSIONS)
    try:
        require_preprocessing_acknowledgement(preprocessing_acknowledged)
        result = parse_tally_import(
            engagement_period_end=engagement_period_end,
            entity_constitution=entity_constitution,
            ledger_master_xml=await _optional_upload_bytes(ledger_master),
            bills_receivable_xml=await _optional_upload_bytes(bills_receivable),
            bills_payable_xml=await _optional_upload_bytes(bills_payable),
            stock_summary_xml=await _optional_upload_bytes(stock_summary),
            nce_xml=await _optional_upload_bytes(nce_xml),
            trial_balance_xml=await _optional_upload_bytes(trial_balance),
        )
    except ImportHardBlock as exc:
        raise _import_hard_block_http_error(exc) from exc

    return _import_result_response(result)


@router.get("/zoho/oauth/authorize-url", response_model=ZohoAuthorizeUrlResponse)
def zoho_authorize_url(
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
    accounts_base_url: Annotated[str | None, Query()] = None,
    tenant_id: UUID | None = None,
) -> ZohoAuthorizeUrlResponse:
    tenant_id = resolve_tenant_id(current_user, tenant_id)
    settings = get_settings()
    config = _zoho_oauth_config(settings)
    state = str(uuid4())
    try:
        authorize_url = build_authorization_url(
            config,
            state=state,
            accounts_base_url=accounts_base_url or settings.zoho_accounts_base_url,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    _remember_zoho_oauth_state(
        session,
        state,
        tenant_id=tenant_id,
        user_id=current_user.user_id,
    )
    return ZohoAuthorizeUrlResponse(
        authorize_url=authorize_url,
        state=state,
    )


@router.post(
    "/zoho/oauth/callback-import",
    response_model=ZohoConnectedImportResponse,
    status_code=201,
)
def zoho_callback_import(
    payload: ZohoCallbackImportRequest,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
    storage: Annotated[ObjectStorage, Depends(get_engine_object_storage)],
    http_client: Annotated[httpx.Client, Depends(get_zoho_http_client)],
) -> ZohoConnectedImportResponse:
    tenant_id = resolve_tenant_id(current_user, payload.tenant_id)
    require_preparer_action(
        session,
        tenant_id=tenant_id,
        engagement_id=payload.engagement_id,
        current_user=current_user,
    )
    require_mutable_engagement(
        session,
        tenant_id=tenant_id,
        engagement_id=payload.engagement_id,
    )
    _consume_zoho_oauth_state(
        session,
        payload.state,
        tenant_id=tenant_id,
        user_id=current_user.user_id,
    )
    settings = get_settings()
    config = _zoho_oauth_config(settings)
    oauth_client = ZohoOAuthClient(config, http_client=http_client)
    try:
        token = oauth_client.exchange_code_for_token(
            payload.code,
            accounts_base_url=payload.accounts_base_url or settings.zoho_accounts_base_url,
        )
        token_store = InMemoryZohoTokenStore()
        token_store.save(token)
        result = pull_zoho_import(
            ZohoBooksClient(
                token,
                oauth_client,
                token_store,
                http_client=http_client,
                retry_sleep_seconds=0,
            ),
            organization_id=payload.organization_id,
            period_start=payload.period_start,
            period_end=payload.period_end,
        )
        ingestion = persist_connected_zoho_import(
            session,
            storage=storage,
            tenant_id=tenant_id,
            engagement_id=payload.engagement_id,
            imported_by=current_user.user_id,
            organization_id=payload.organization_id,
            result=result,
            source_payload=_zoho_source_payload(payload, token.connection_id, result),
        )
    except httpx.HTTPStatusError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Zoho API request failed with status {exc.response.status_code}.",
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return _zoho_connected_import_response(ingestion, result)


@router.post("/notes/applicability", response_model=NoteApplicabilityResponse)
def note_applicability(
    payload: NoteApplicabilityRequest,
    _current_user: Annotated[User, Depends(get_current_user)],
) -> NoteApplicabilityResponse:
    applicability = build_note_applicability(
        NoteApplicabilityContext(
            is_msme=payload.is_msme,
            as18_as28_exempt=payload.as18_as28_exempt,
            as22_deferred_tax_exemption_availed=payload.as22_deferred_tax_exemption_availed,
            additional_disclosures=frozenset(payload.additional_disclosures),
        )
    )
    return NoteApplicabilityResponse(
        notes={
            str(number): NoteResponse(
                number=note.number,
                title=note.title,
                visible=note.visible,
                hidden_reason=note.hidden_reason,
            )
            for number, note in applicability.by_number.items()
        }
    )


async def _optional_upload_bytes(file: UploadFile | None) -> bytes | None:
    if file is None:
        return None
    return await read_limited_upload(file)


def _import_hard_block_http_error(exc: ImportHardBlock) -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={
            "code": exc.issue.code,
            "severity": exc.issue.severity,
            "message": exc.issue.message,
            "difference": exc.issue.difference,
        },
    )


def _import_result_response(result: ImportResult) -> ImportResultResponse:
    return ImportResultResponse(
        source_channel=result.source_channel,
        ledgers=[
            NormalizedLedgerResponse(
                ledger_name=ledger.ledger_name,
                source_parent_group=ledger.source_parent_group,
                source_account_type=ledger.source_account_type,
                opening_balance=ledger.opening_balance,
                closing_balance=ledger.closing_balance,
                source_channel=ledger.source_channel,
                import_id=ledger.import_id,
            )
            for ledger in result.ledgers
        ],
        issues=[
            ImportIssueDetailResponse(
                code=issue.code,
                severity=issue.severity,
                message=issue.message,
                difference=issue.difference,
            )
            for issue in result.issues
        ],
        trade_receivables=[
            BillOutstandingResponse(
                party_name=bill.party_name,
                bill_number=bill.bill_number,
                bill_date=bill.bill_date,
                due_date=bill.due_date,
                outstanding_amount=bill.outstanding_amount,
                source_channel=bill.source_channel,
                ageing_days=bill.ageing_days,
                ageing_bucket=bill.ageing_bucket,
                is_msme=bill.is_msme,
            )
            for bill in result.trade_receivables
        ],
        trade_payables=[
            BillOutstandingResponse(
                party_name=bill.party_name,
                bill_number=bill.bill_number,
                bill_date=bill.bill_date,
                due_date=bill.due_date,
                outstanding_amount=bill.outstanding_amount,
                source_channel=bill.source_channel,
                ageing_days=bill.ageing_days,
                ageing_bucket=bill.ageing_bucket,
                is_msme=bill.is_msme,
            )
            for bill in result.trade_payables
        ],
        stock_summary=[
            StockSummaryRowResponse(
                item_name=row.item_name,
                stock_group=row.stock_group,
                opening_qty=row.opening_qty,
                opening_value=row.opening_value,
                closing_qty=row.closing_qty,
                closing_value=row.closing_value,
            )
            for row in result.stock_summary
        ],
        asset_references=[
            ZohoAssetReferenceResponse(
                asset_name=asset.asset_name,
                asset_number=asset.asset_number,
                purchase_price=asset.purchase_price,
                current_value=asset.current_value,
                purchase_date=asset.purchase_date,
                depreciation_type=asset.depreciation_type,
                asset_account_id=asset.asset_account_id,
            )
            for asset in result.asset_references
        ],
        preprocessing_notice_acknowledgement_required=(
            result.preprocessing_notice_acknowledgement_required
        ),
    )


def _zoho_source_payload(
    payload: ZohoCallbackImportRequest,
    connection_id: str,
    result: ImportResult,
) -> dict:
    return {
        "source": "ZOHO_BOOKS_CONNECTED_IMPORT",
        "organization_id": payload.organization_id,
        "connection_id": connection_id,
        "period_start": payload.period_start.isoformat(),
        "period_end": payload.period_end.isoformat(),
        "counts": {
            "ledgers": len(result.ledgers),
            "trade_receivables": len(result.trade_receivables),
            "trade_payables": len(result.trade_payables),
            "asset_references": len(result.asset_references),
            "issues": len(result.issues),
        },
    }


def _zoho_oauth_config(settings) -> ZohoOAuthConfig:
    if (
        not settings.zoho_client_id
        or not settings.zoho_client_secret
        or not settings.zoho_redirect_uri
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Zoho Books connector is not configured.",
        )
    return ZohoOAuthConfig(
        client_id=settings.zoho_client_id,
        client_secret=settings.zoho_client_secret,
        redirect_uri=settings.zoho_redirect_uri,
        default_accounts_base_url=settings.zoho_accounts_base_url,
    )


def _remember_zoho_oauth_state(
    session: Session,
    state: str,
    *,
    tenant_id: UUID,
    user_id: UUID,
) -> None:
    now = datetime.now(UTC)
    session.add(
        ZohoOAuthState(
            state_hash=_zoho_state_hash(state),
            tenant_id=tenant_id,
            user_id=user_id,
            expires_at=now + _ZOHO_OAUTH_STATE_TTL,
        )
    )
    session.commit()


def _consume_zoho_oauth_state(
    session: Session,
    state: str,
    *,
    tenant_id: UUID,
    user_id: UUID,
) -> None:
    now = datetime.now(UTC)
    state_record = session.get(ZohoOAuthState, _zoho_state_hash(state))
    if (
        state_record is None
        or state_record.tenant_id != tenant_id
        or state_record.user_id != user_id
        or state_record.consumed_at is not None
        or _as_utc(state_record.expires_at) < now
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Invalid or expired Zoho authorization state.",
        )
    state_record.consumed_at = now


def _zoho_state_hash(state: str) -> str:
    return hashlib.sha256(state.encode("utf-8")).hexdigest()


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _zoho_connected_import_response(
    ingestion: RawIngestion,
    result: ImportResult,
) -> ZohoConnectedImportResponse:
    return ZohoConnectedImportResponse(
        ingestion_id=ingestion.ingestion_id,
        tenant_id=ingestion.tenant_id,
        engagement_id=ingestion.engagement_id,
        source_channel=ingestion.source_channel,
        status=ingestion.status.value,
        file_name=ingestion.file_name,
        object_key=ingestion.object_key,
        sha256_hex=ingestion.sha256_hex,
        byte_size=ingestion.byte_size,
        ledger_count=len(result.ledgers),
        receivable_count=len(result.trade_receivables),
        payable_count=len(result.trade_payables),
        asset_reference_count=len(result.asset_references),
        issue_count=len(result.issues),
    )
