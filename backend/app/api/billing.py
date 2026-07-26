from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.auth import get_current_user, require_role
from app.application.billing import (
    HttpRazorpayGateway,
    RazorpayGateway,
    activate_subscription,
    effective_subscription_status,
    verify_checkout_signature,
    verify_webhook_signature,
)
from app.core.config import Settings, get_settings
from app.persistence.models import (
    BillingOrder,
    BillingOrderStatus,
    BillingPlan,
    RazorpayWebhookEvent,
    Tenant,
    User,
    UserRole,
)
from app.persistence.session import get_session

router = APIRouter(prefix="/billing", tags=["billing"])


class BillingPlanResponse(BaseModel):
    code: BillingPlan
    amount: int
    currency: str
    label: str


class BillingStatusResponse(BaseModel):
    enabled: bool
    can_purchase: bool
    subscription_status: str
    subscription_ends_at: datetime | None
    plans: list[BillingPlanResponse]


class BillingOrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan: BillingPlan


class BillingOrderResponse(BaseModel):
    razorpay_order_id: str
    key_id: str
    amount: int
    currency: str
    name: str = "Lexical"
    description: str


class BillingVerificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    razorpay_order_id: str = Field(min_length=1, max_length=64)
    razorpay_payment_id: str = Field(min_length=1, max_length=64)
    razorpay_signature: str = Field(min_length=64, max_length=64)


class BillingVerificationResponse(BaseModel):
    status: BillingOrderStatus
    subscription_status: str
    subscription_ends_at: datetime | None


def get_razorpay_gateway(
    settings: Annotated[Settings, Depends(get_settings)],
) -> RazorpayGateway:
    return HttpRazorpayGateway(settings)


@router.get("/status", response_model=BillingStatusResponse)
def billing_status(
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> BillingStatusResponse:
    tenant = session.get(Tenant, current_user.tenant_id)
    if tenant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Firm not found.")
    return _billing_status_response(tenant, current_user, settings)


@router.post("/orders", response_model=BillingOrderResponse, status_code=status.HTTP_201_CREATED)
def create_billing_order(
    payload: BillingOrderRequest,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
    gateway: Annotated[RazorpayGateway, Depends(get_razorpay_gateway)],
) -> BillingOrderResponse:
    require_role(current_user, {UserRole.FIRM_ADMIN})
    _require_billing_enabled(settings)
    tenant = session.get(Tenant, current_user.tenant_id)
    if tenant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Firm not found.")
    if effective_subscription_status(tenant) == "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Subscription is already active.",
        )
    amount = _plan_amount(payload.plan, settings)
    receipt = f"lex_{uuid4().hex}"
    try:
        remote = gateway.create_order(
            {
                "amount": amount,
                "currency": settings.razorpay_currency,
                "receipt": receipt,
                "notes": {"plan": payload.plan.value, "reference": receipt},
            }
        )
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Unable to create the Razorpay order.",
        ) from exc
    order_id = _validated_remote_order(remote, amount, settings.razorpay_currency)
    order = BillingOrder(
        tenant_id=current_user.tenant_id,
        created_by=current_user.user_id,
        plan=payload.plan,
        amount=amount,
        currency=settings.razorpay_currency,
        receipt=receipt,
        razorpay_order_id=order_id,
        status=BillingOrderStatus.CREATED,
    )
    session.add(order)
    session.commit()
    return BillingOrderResponse(
        razorpay_order_id=order_id,
        key_id=settings.razorpay_key_id or "",
        amount=amount,
        currency=settings.razorpay_currency,
        description=f"Lexical {payload.plan.value.title()} subscription",
    )


@router.post("/verify", response_model=BillingVerificationResponse)
def verify_billing_payment(
    payload: BillingVerificationRequest,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
    gateway: Annotated[RazorpayGateway, Depends(get_razorpay_gateway)],
) -> BillingVerificationResponse:
    require_role(current_user, {UserRole.FIRM_ADMIN})
    _require_billing_enabled(settings)
    order = session.scalar(
        select(BillingOrder).where(
            BillingOrder.tenant_id == current_user.tenant_id,
            BillingOrder.razorpay_order_id == payload.razorpay_order_id,
        )
    )
    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Billing order not found.",
        )
    if not verify_checkout_signature(
        order_id=order.razorpay_order_id,
        payment_id=payload.razorpay_payment_id,
        signature=payload.razorpay_signature,
        key_secret=settings.razorpay_key_secret or "",
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Payment signature verification failed.",
        )
    tenant = session.get(Tenant, current_user.tenant_id)
    if tenant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Firm not found.")
    if order.status == BillingOrderStatus.PAID:
        return BillingVerificationResponse(
            status=order.status,
            subscription_status=effective_subscription_status(tenant),
            subscription_ends_at=tenant.subscription_ends_at,
        )
    order.razorpay_payment_id = payload.razorpay_payment_id
    order.status = BillingOrderStatus.VERIFIED
    try:
        remote = gateway.fetch_order(order.razorpay_order_id)
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Unable to confirm the Razorpay order.",
        ) from exc
    if _remote_order_is_paid(remote, order):
        activate_subscription(tenant, order)
    else:
        order.status = BillingOrderStatus.FAILED
    session.commit()
    return BillingVerificationResponse(
        status=order.status,
        subscription_status=effective_subscription_status(tenant),
        subscription_ends_at=tenant.subscription_ends_at,
    )


@router.post("/webhooks/razorpay", status_code=status.HTTP_204_NO_CONTENT)
async def razorpay_webhook(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    x_razorpay_signature: Annotated[str | None, Header()] = None,
    x_razorpay_event_id: Annotated[str | None, Header()] = None,
) -> None:
    if not settings.razorpay_webhook_secret:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE)
    body = await request.body()
    if not x_razorpay_signature or not verify_webhook_signature(
        body=body,
        signature=x_razorpay_signature,
        webhook_secret=settings.razorpay_webhook_secret,
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid webhook signature.",
        )
    event_id = (x_razorpay_event_id or hashlib.sha256(body).hexdigest())[:128]
    if session.get(RazorpayWebhookEvent, event_id) is not None:
        return
    try:
        payload = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid webhook body.",
        ) from exc
    event_type = str(payload.get("event", ""))[:64]
    session.add(RazorpayWebhookEvent(event_id=event_id, event_type=event_type))
    try:
        session.flush()
    except IntegrityError:
        # A concurrent delivery of the same event won the insert race;
        # the event has already been processed, so treat this as a duplicate.
        session.rollback()
        return
    if event_type in {"order.paid", "payment.captured"}:
        order_id, payment_id = _webhook_payment_references(payload)
        order = session.scalar(
            select(BillingOrder).where(BillingOrder.razorpay_order_id == order_id)
        )
        if order is not None:
            tenant = session.get(Tenant, order.tenant_id)
            if tenant is not None:
                order.razorpay_payment_id = payment_id or order.razorpay_payment_id
                activate_subscription(tenant, order)
    session.commit()


def _billing_status_response(
    tenant: Tenant,
    user: User,
    settings: Settings,
) -> BillingStatusResponse:
    return BillingStatusResponse(
        enabled=settings.razorpay_enabled,
        can_purchase=user.role == UserRole.FIRM_ADMIN,
        subscription_status=effective_subscription_status(tenant),
        subscription_ends_at=tenant.subscription_ends_at,
        plans=[
            BillingPlanResponse(
                code=BillingPlan.MONTHLY,
                amount=settings.razorpay_monthly_amount_paise,
                currency=settings.razorpay_currency,
                label="Monthly",
            ),
            BillingPlanResponse(
                code=BillingPlan.ANNUAL,
                amount=settings.razorpay_annual_amount_paise,
                currency=settings.razorpay_currency,
                label="Annual",
            ),
        ]
        if settings.razorpay_enabled
        else [],
    )


def _require_billing_enabled(settings: Settings) -> None:
    if not settings.razorpay_enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Razorpay billing is not configured.",
        )


def _plan_amount(plan: BillingPlan, settings: Settings) -> int:
    return (
        settings.razorpay_annual_amount_paise
        if plan == BillingPlan.ANNUAL
        else settings.razorpay_monthly_amount_paise
    )


def _validated_remote_order(remote: dict[str, object], amount: int, currency: str) -> str:
    order_id = remote.get("id")
    if (
        not isinstance(order_id, str)
        or remote.get("amount") != amount
        or remote.get("currency") != currency
        or remote.get("status") != "created"
    ):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Razorpay returned an invalid order.",
        )
    return order_id


def _remote_order_is_paid(remote: dict[str, object], order: BillingOrder) -> bool:
    return (
        remote.get("id") == order.razorpay_order_id
        and remote.get("amount") == order.amount
        and remote.get("currency") == order.currency
        and remote.get("status") == "paid"
    )


def _webhook_payment_references(payload: dict[str, object]) -> tuple[str, str | None]:
    entities = payload.get("payload")
    if not isinstance(entities, dict):
        return "", None
    order_wrapper = entities.get("order")
    payment_wrapper = entities.get("payment")
    order = order_wrapper.get("entity", {}) if isinstance(order_wrapper, dict) else {}
    payment = payment_wrapper.get("entity", {}) if isinstance(payment_wrapper, dict) else {}
    if not isinstance(order, dict):
        order = {}
    if not isinstance(payment, dict):
        payment = {}
    order_id = order.get("id") or payment.get("order_id") or ""
    payment_id = payment.get("id")
    return str(order_id), str(payment_id) if payment_id else None
