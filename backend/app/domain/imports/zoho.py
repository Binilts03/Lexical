from __future__ import annotations

import base64
import hashlib
import json
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import Protocol, cast
from urllib.parse import urlencode, urlparse
from uuid import uuid4

import httpx
from cryptography.fernet import Fernet

from app.domain.imports.common import (
    make_bill_outstanding,
    merge_duplicate_ledgers,
    parse_amount,
    parse_source_date,
)
from app.domain.imports.models import (
    BillOutstanding,
    ImportIssue,
    ImportResult,
    NormalizedLedger,
    Severity,
    SourceChannel,
    ZohoAssetReference,
)

REQUIRED_ZOHO_SCOPES = (
    "ZohoBooks.accountants.READ",
    "ZohoBooks.settings.READ",
    "ZohoBooks.invoices.READ",
    "ZohoBooks.bills.READ",
    "ZohoBooks.contacts.READ",
    "ZohoBooks.fixedassets.READ",
)

TRUSTED_ZOHO_ACCOUNTS_HOSTS = frozenset(
    {
        "accounts.zoho.com",
        "accounts.zoho.eu",
        "accounts.zoho.in",
        "accounts.zoho.com.au",
        "accounts.zoho.jp",
        "accounts.zoho.ca",
        "accounts.zoho.sa",
    }
)
TRUSTED_ZOHO_API_HOSTS = frozenset(
    {
        "www.zohoapis.com",
        "www.zohoapis.eu",
        "www.zohoapis.in",
        "www.zohoapis.com.au",
        "www.zohoapis.jp",
        "www.zohoapis.ca",
        "www.zohoapis.sa",
    }
)


@dataclass(frozen=True)
class ZohoOAuthConfig:
    client_id: str
    client_secret: str
    redirect_uri: str
    default_accounts_base_url: str = "https://accounts.zoho.in"


@dataclass(frozen=True)
class ZohoToken:
    connection_id: str
    access_token: str
    refresh_token: str
    accounts_server: str
    api_base_url: str


class ZohoTokenStore(Protocol):
    def save(self, token: ZohoToken) -> None: ...

    def get(self, connection_id: str) -> ZohoToken: ...


class InMemoryZohoTokenStore:
    def __init__(self) -> None:
        self._tokens: dict[str, ZohoToken] = {}

    def save(self, token: ZohoToken) -> None:
        self._tokens[token.connection_id] = token

    def get(self, connection_id: str) -> ZohoToken:
        return self._tokens[connection_id]


class EncryptedJsonZohoTokenStore:
    def __init__(self, path: Path, *, secret_key: str) -> None:
        self.path = path
        self._fernet = Fernet(_fernet_key(secret_key))

    def save(self, token: ZohoToken) -> None:
        data = self._load()
        data[token.connection_id] = {
            "access_token": self._encrypt(token.access_token),
            "refresh_token": self._encrypt(token.refresh_token),
            "accounts_server": token.accounts_server,
            "api_base_url": token.api_base_url,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def get(self, connection_id: str) -> ZohoToken:
        data = self._load()[connection_id]
        return ZohoToken(
            connection_id=connection_id,
            access_token=self._decrypt(str(data["access_token"])),
            refresh_token=self._decrypt(str(data["refresh_token"])),
            accounts_server=str(data["accounts_server"]),
            api_base_url=str(data["api_base_url"]),
        )

    def _load(self) -> dict[str, dict[str, str]]:
        if not self.path.exists():
            return {}
        return cast(dict[str, dict[str, str]], json.loads(self.path.read_text(encoding="utf-8")))

    def _encrypt(self, value: str) -> str:
        return self._fernet.encrypt(value.encode("utf-8")).decode("utf-8")

    def _decrypt(self, value: str) -> str:
        return self._fernet.decrypt(value.encode("utf-8")).decode("utf-8")


@dataclass(frozen=True)
class ZohoApiError(RuntimeError):
    status_code: int
    issue: ImportIssue


class ZohoDataClient(Protocol):
    def paginate(
        self,
        path: str,
        collection_key: str,
        params: dict[str, str | int],
    ) -> list[dict[str, object]]: ...

    def get(self, path: str, params: dict[str, str | int]) -> dict[str, object]: ...


class ZohoOAuthClient:
    def __init__(
        self,
        config: ZohoOAuthConfig,
        *,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.config = config
        self.http_client = http_client or httpx.Client(timeout=30)

    def exchange_code_for_token(
        self,
        code: str,
        *,
        accounts_base_url: str | None = None,
    ) -> ZohoToken:
        accounts_base = trusted_zoho_accounts_base_url(
            accounts_base_url or self.config.default_accounts_base_url
        )
        response = self.http_client.post(
            f"{accounts_base.rstrip('/')}/oauth/v2/token",
            params={
                "code": code,
                "client_id": self.config.client_id,
                "client_secret": self.config.client_secret,
                "redirect_uri": self.config.redirect_uri,
                "grant_type": "authorization_code",
            },
        )
        response.raise_for_status()
        payload = response.json()
        accounts_server = trusted_zoho_accounts_base_url(
            str(payload.get("accounts_server") or accounts_base)
        )
        return ZohoToken(
            connection_id=str(uuid4()),
            access_token=str(payload["access_token"]),
            refresh_token=str(payload["refresh_token"]),
            accounts_server=accounts_server,
            api_base_url=trusted_zoho_api_base_url(
                str(payload.get("api_domain") or derive_books_api_base_url(accounts_server))
            ),
        )

    def refresh_access_token(self, token: ZohoToken) -> ZohoToken:
        accounts_server = trusted_zoho_accounts_base_url(token.accounts_server)
        response = self.http_client.post(
            f"{accounts_server.rstrip('/')}/oauth/v2/token",
            params={
                "refresh_token": token.refresh_token,
                "client_id": self.config.client_id,
                "client_secret": self.config.client_secret,
                "grant_type": "refresh_token",
            },
        )
        response.raise_for_status()
        payload = response.json()
        return replace(
            token,
            access_token=str(payload["access_token"]),
            refresh_token=str(payload.get("refresh_token") or token.refresh_token),
            accounts_server=trusted_zoho_accounts_base_url(
                str(payload.get("accounts_server") or token.accounts_server)
            ),
            api_base_url=trusted_zoho_api_base_url(
                str(payload.get("api_domain") or token.api_base_url)
            ),
        )


class ZohoBooksClient:
    def __init__(
        self,
        token: ZohoToken,
        oauth_client: ZohoOAuthClient,
        token_store: ZohoTokenStore,
        *,
        http_client: httpx.Client | None = None,
        retry_sleep_seconds: float = 0.25,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        self.token = token
        self.oauth_client = oauth_client
        self.token_store = token_store
        self.http_client = http_client or httpx.Client(timeout=30)
        self.retry_sleep_seconds = retry_sleep_seconds
        self.sleeper = sleeper

    def get(self, path: str, params: dict[str, str | int]) -> dict[str, object]:
        response = self._request("GET", path, params=params)
        return _json_object(response)

    def paginate(
        self,
        path: str,
        collection_key: str,
        params: dict[str, str | int],
    ) -> list[dict[str, object]]:
        page = 1
        rows: list[dict[str, object]] = []
        while True:
            payload = self.get(path, {**params, "per_page": 200, "page": page})
            collection = payload.get(collection_key)
            if collection is None:
                collection = payload.get(_alternate_collection_key(collection_key), [])
            rows.extend(_dict_rows(collection))
            page_context = _json_dict(payload.get("page_context"))
            has_more = bool(page_context.get("has_more_page") or payload.get("has_more_page"))
            if not has_more:
                return rows
            page += 1

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str | int],
        refreshed: bool = False,
    ) -> httpx.Response:
        api_base_url = trusted_zoho_api_base_url(self.token.api_base_url)
        url = f"{api_base_url.rstrip('/')}/{path.lstrip('/')}"
        for attempt in range(4):
            response = self.http_client.request(
                method,
                url,
                params=params,
                headers={"Authorization": f"Zoho-oauthtoken {self.token.access_token}"},
            )
            if response.status_code == 401 and not refreshed:
                self.token = self.oauth_client.refresh_access_token(self.token)
                self.token_store.save(self.token)
                return self._request(method, path, params=params, refreshed=True)
            if response.status_code == 403:
                raise ZohoApiError(
                    403,
                    ImportIssue(
                        code="ZOHO_SCOPE_MISSING",
                        severity=Severity.HARD_BLOCK,
                        message="Zoho Books authorization is missing a required scope.",
                    ),
                )
            if response.status_code == 404:
                return httpx.Response(200, json={})
            if response.status_code in {429, 500, 503} and attempt < 3:
                self.sleeper(self.retry_sleep_seconds * (2**attempt))
                continue
            response.raise_for_status()
            return response
        raise AssertionError("retry loop always returns or raises")


def build_authorization_url(
    config: ZohoOAuthConfig,
    *,
    state: str,
    accounts_base_url: str | None = None,
) -> str:
    query = urlencode(
        {
            "client_id": config.client_id,
            "redirect_uri": config.redirect_uri,
            "response_type": "code",
            "scope": ",".join(REQUIRED_ZOHO_SCOPES),
            "access_type": "offline",
            "state": state,
        }
    )
    accounts_base = trusted_zoho_accounts_base_url(
        accounts_base_url or config.default_accounts_base_url
    )
    return f"{accounts_base.rstrip('/')}/oauth/v2/auth?{query}"


def derive_books_api_base_url(accounts_server: str) -> str:
    accounts_server = trusted_zoho_accounts_base_url(accounts_server)
    host = accounts_server.split("//", 1)[-1].split("/", 1)[0]
    if host.endswith(".zoho.com"):
        suffix = ".com"
    else:
        suffix = host.split(".zoho", 1)[-1]
    return f"https://www.zohoapis{suffix}/books/v3"


def trusted_zoho_accounts_base_url(url: str) -> str:
    parsed = urlparse(url)
    if (
        parsed.scheme != "https"
        or parsed.username
        or parsed.password
        or parsed.port
        or not parsed.hostname
        or parsed.hostname not in TRUSTED_ZOHO_ACCOUNTS_HOSTS
    ):
        raise ValueError("Zoho accounts URL must be a trusted HTTPS Zoho accounts host.")
    return f"https://{parsed.hostname}"


def trusted_zoho_api_base_url(url: str) -> str:
    parsed = urlparse(url)
    if (
        parsed.scheme != "https"
        or parsed.username
        or parsed.password
        or parsed.port
        or not parsed.hostname
        or parsed.hostname not in TRUSTED_ZOHO_API_HOSTS
    ):
        raise ValueError("Zoho API URL must be a trusted HTTPS Zoho API host.")
    return f"https://{parsed.hostname}{parsed.path.rstrip('/')}"


def pull_zoho_import(
    client: ZohoDataClient,
    *,
    organization_id: str,
    period_start: date,
    period_end: date,
) -> ImportResult:
    issues = [
        ImportIssue(
            code="ZOHO_BALANCE_DATE_AFTER_YEAR_END",
            severity=Severity.WARNING,
            message=(
                "Zoho Books chart of accounts balances reflect the current date. "
                "Verify year-end balances if transactions were posted after the engagement "
                "year end."
            ),
        )
    ]
    ledgers = _zoho_accounts_to_ledgers(
        client.paginate(
            "/chartofaccounts",
            "chartofaccounts",
            {"organization_id": organization_id},
        ),
        issues,
    )
    opening_payload = client.get("/settings/openingbalances", {"organization_id": organization_id})
    ledgers = _apply_opening_balances(ledgers, opening_payload, period_start, issues)
    merged_ledgers, duplicate_issues = merge_duplicate_ledgers(ledgers)
    issues.extend(duplicate_issues)

    vendor_msme_flags = _vendor_msme_flags(
        client.paginate("/contacts", "contacts", {"organization_id": organization_id})
    )
    if not vendor_msme_flags:
        issues.append(
            ImportIssue(
                code="MSME_MANUAL_REVIEW_REQUIRED",
                severity=Severity.INFO,
                message=(
                    "Zoho vendor contacts do not contain MSME fields; manual MSME checklist "
                    "is required."
                ),
            )
        )

    asset_references = _asset_references(
        client.paginate("/fixedassets", "fixedassets", {"organization_id": organization_id}),
        issues,
    )

    return ImportResult(
        source_channel=SourceChannel.ZOHO_API,
        ledgers=merged_ledgers,
        issues=issues,
        trade_receivables=_zoho_bills(
            client,
            path="/invoices",
            collection_key="invoices",
            organization_id=organization_id,
            period_start=period_start,
            period_end=period_end,
            receivable=True,
            vendor_msme_flags={},
        ),
        trade_payables=_zoho_bills(
            client,
            path="/bills",
            collection_key="bills",
            organization_id=organization_id,
            period_start=period_start,
            period_end=period_end,
            receivable=False,
            vendor_msme_flags=vendor_msme_flags,
        ),
        asset_references=asset_references,
    )


def _zoho_accounts_to_ledgers(
    accounts: list[dict[str, object]],
    issues: list[ImportIssue],
) -> list[NormalizedLedger]:
    ledgers: list[NormalizedLedger] = []
    for account in accounts:
        if account.get("is_active") is False:
            continue
        account_type = _optional_text(account.get("account_type"))
        if account_type not in ZOHO_ACCOUNT_TYPE_BALANCE_NATURE:
            issues.append(
                ImportIssue(
                    code="UNKNOWN_ZOHO_ACCOUNT_TYPE",
                    severity=Severity.WARNING,
                    message=(
                        f"Unknown Zoho account type {account_type!r}; route to "
                        "classification review."
                    ),
                )
            )
        current_balance = amount_or_zero(account.get("current_balance"))
        ledgers.append(
            NormalizedLedger(
                ledger_name=str(account.get("account_name") or "").strip(),
                source_parent_group=_optional_text(account.get("parent_account_name")),
                source_account_type=account_type,
                opening_balance=None,
                closing_balance=_zoho_signed_balance(account_type, current_balance),
                source_channel=SourceChannel.ZOHO_API,
                import_id=str(account.get("account_id") or uuid4()),
            )
        )
    return ledgers


ZOHO_ACCOUNT_TYPE_BALANCE_NATURE = {
    "equity": "credit",
    "accounts_payable": "credit",
    "other_current_liability": "credit",
    "long_term_liability": "credit",
    "loans_and_borrowing": "credit",
    "lease_liability": "credit",
    "fixed_asset": "debit",
    "intangible_asset": "debit",
    "accounts_receivable": "debit",
    "other_current_asset": "debit",
    "cash": "debit",
    "bank": "debit",
    "other_asset": "debit",
    "financial_asset": "debit",
    "income": "credit",
    "other_income": "credit",
    "expense": "debit",
    "cost_of_goods_sold": "debit",
    "other_expense": "debit",
    "employee_benefit_expense": "debit",
    "finance_expense": "debit",
    "depreciation_expense": "debit",
    "tax_expense": "debit",
}


def _apply_opening_balances(
    ledgers: list[NormalizedLedger],
    payload: dict[str, object],
    period_start: date,
    issues: list[ImportIssue],
) -> list[NormalizedLedger]:
    opening_balance = _json_dict(payload.get("opening_balance"))
    migration_date = parse_source_date(opening_balance.get("date"))
    accounts = _dict_rows(opening_balance.get("accounts"))
    if not opening_balance:
        return ledgers
    if migration_date != period_start:
        issues.append(
            ImportIssue(
                code="ZOHO_OPENING_BALANCE_MIGRATION_MISMATCH",
                severity=Severity.INFO,
                message=(
                    "Zoho opening balances are from the migration date, not the engagement "
                    "start date. Use prior engagement roll-forward or manual opening balances."
                ),
            )
        )
        return ledgers

    opening_by_id = {
        str(account.get("account_id")): _signed_opening_balance(account)
        for account in accounts
    }
    return [
        replace(ledger, opening_balance=opening_by_id.get(ledger.import_id))
        for ledger in ledgers
    ]


def _zoho_bills(
    client: ZohoDataClient,
    *,
    path: str,
    collection_key: str,
    organization_id: str,
    period_start: date,
    period_end: date,
    receivable: bool,
    vendor_msme_flags: dict[str, bool],
) -> list[BillOutstanding]:
    rows: list[BillOutstanding] = []
    for status in ("unpaid", "partiallypaid"):
        source_rows = client.paginate(
            path,
            collection_key,
            {
                "organization_id": organization_id,
                "status": status,
                "date_start": period_start.isoformat(),
                "date_end": period_end.isoformat(),
            },
        )
        for row in source_rows:
            rows.append(
                make_bill_outstanding(
                    party_name=str(
                        row.get("customer_name") if receivable else row.get("vendor_name")
                    ),
                    bill_number=_optional_text(
                        row.get("invoice_number") if receivable else row.get("bill_number")
                    ),
                    bill_date=parse_source_date(row.get("date")),
                    due_date=parse_source_date(row.get("due_date")),
                    outstanding_amount=amount_or_zero(row.get("balance")),
                    source_channel=SourceChannel.ZOHO_API,
                    period_end=period_end,
                    is_msme=vendor_msme_flags.get(str(row.get("vendor_id")), False),
                )
            )
    return rows


def _vendor_msme_flags(contacts: list[dict[str, object]]) -> dict[str, bool]:
    flags: dict[str, bool] = {}
    for contact in contacts:
        contact_id = _optional_text(contact.get("contact_id"))
        if contact_id is None:
            continue
        for custom_field in _dict_rows(contact.get("custom_fields")):
            label = str(custom_field.get("label") or custom_field.get("field_name") or "").lower()
            if "msme" not in label:
                continue
            value = str(custom_field.get("value") or "").strip().lower()
            flags[contact_id] = value in {"yes", "true", "1", "registered", "msme"}
    return flags


def _asset_references(
    assets: list[dict[str, object]],
    issues: list[ImportIssue],
) -> list[ZohoAssetReference]:
    if assets:
        issues.append(
            ImportIssue(
                code="ZOHO_FIXED_ASSET_LIMITED_NOTE_11_REFERENCE",
                severity=Severity.INFO,
                message=(
                    "Zoho fixed asset data is a current net block reference only. "
                    "Gross block and accumulated depreciation schedule details must be "
                    "entered manually."
                ),
            )
        )
    return [
        ZohoAssetReference(
            asset_name=str(asset.get("asset_name") or ""),
            asset_number=_optional_text(asset.get("asset_number")),
            purchase_price=parse_amount(asset.get("purchase_price")),
            current_value=parse_amount(asset.get("current_value")),
            purchase_date=parse_source_date(asset.get("purchase_date")),
            depreciation_type=_optional_text(asset.get("depreciation_type")),
            asset_account_id=_optional_text(asset.get("asset_account_id")),
        )
        for asset in assets
    ]


def _zoho_signed_balance(account_type: str | None, amount: float) -> float:
    nature = ZOHO_ACCOUNT_TYPE_BALANCE_NATURE.get(account_type or "")
    if nature == "debit":
        return -abs(amount)
    if nature == "credit":
        return abs(amount)
    return amount


def _signed_opening_balance(account: dict[str, object]) -> float:
    amount = amount_or_zero(account.get("amount"))
    debit_or_credit = str(account.get("debit_or_credit") or "").lower()
    return -abs(amount) if debit_or_credit == "debit" else abs(amount)


def _fernet_key(secret_key: str) -> bytes:
    digest = hashlib.sha256(secret_key.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


def _json_object(response: httpx.Response) -> dict[str, object]:
    return _json_dict(response.json())


def _json_dict(value: object) -> dict[str, object]:
    return value if isinstance(value, dict) else {}


def _dict_rows(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        return []
    return [row for row in value if isinstance(row, dict)]


def _alternate_collection_key(collection_key: str) -> str:
    return collection_key.replace("of", "_of_").replace("__", "_")


def _optional_text(value: object | None) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def amount_or_zero(value: object | None) -> float:
    return parse_amount(value) or 0.0
