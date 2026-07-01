from datetime import date
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from app.domain.imports.models import ImportIssue, SourceChannel
from app.domain.imports.zoho import (
    REQUIRED_ZOHO_SCOPES,
    InMemoryZohoTokenStore,
    ZohoApiError,
    ZohoBooksClient,
    ZohoOAuthClient,
    ZohoOAuthConfig,
    ZohoToken,
    build_authorization_url,
    derive_books_api_base_url,
    pull_zoho_import,
    trusted_zoho_accounts_base_url,
    trusted_zoho_api_base_url,
)


def test_zoho_authorization_url_contains_required_scopes_and_offline_access() -> None:
    config = ZohoOAuthConfig("client-id", "secret", "https://app.test/callback")

    url = build_authorization_url(
        config,
        state="state-123",
        accounts_base_url="https://accounts.zoho.in",
    )

    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    assert parsed.netloc == "accounts.zoho.in"
    assert query["client_id"] == ["client-id"]
    assert query["response_type"] == ["code"]
    assert query["access_type"] == ["offline"]
    assert set(query["scope"][0].split(",")) == set(REQUIRED_ZOHO_SCOPES)


def test_zoho_token_exchange_captures_accounts_server_and_api_base_url() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/oauth/v2/token"
        return httpx.Response(
            200,
            json={
                "access_token": "access",
                "refresh_token": "refresh",
                "accounts_server": "https://accounts.zoho.in",
            },
        )

    http_client = httpx.Client(transport=httpx.MockTransport(handler))
    oauth = ZohoOAuthClient(
        ZohoOAuthConfig("client-id", "secret", "https://app.test/callback"),
        http_client=http_client,
    )

    token = oauth.exchange_code_for_token("code-123", accounts_base_url="https://accounts.zoho.in")

    assert token.access_token == "access"
    assert token.refresh_token == "refresh"
    assert token.accounts_server == "https://accounts.zoho.in"
    assert token.api_base_url == "https://www.zohoapis.in/books/v3"


def test_derive_zoho_books_api_base_url_uses_accounts_server_data_center() -> None:
    assert derive_books_api_base_url("https://accounts.zoho.in") == (
        "https://www.zohoapis.in/books/v3"
    )
    assert derive_books_api_base_url("https://accounts.zoho.com") == (
        "https://www.zohoapis.com/books/v3"
    )


@pytest.mark.parametrize(
    "url",
    [
        "http://accounts.zoho.in",
        "https://accounts.zoho.in.evil.test",
        "https://accounts.zoho.in:8443",
        "https://user@accounts.zoho.in",
    ],
)
def test_zoho_accounts_base_url_rejects_untrusted_hosts(url: str) -> None:
    with pytest.raises(ValueError, match="trusted HTTPS Zoho accounts"):
        trusted_zoho_accounts_base_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "http://www.zohoapis.in/books/v3",
        "https://www.zohoapis.in.evil.test/books/v3",
        "https://www.zohoapis.in:8443/books/v3",
        "https://user@www.zohoapis.in/books/v3",
    ],
)
def test_zoho_api_base_url_rejects_untrusted_hosts(url: str) -> None:
    with pytest.raises(ValueError, match="trusted HTTPS Zoho API"):
        trusted_zoho_api_base_url(url)


def test_zoho_token_exchange_rejects_untrusted_response_origins() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "access_token": "access",
                "refresh_token": "refresh",
                "accounts_server": "https://accounts.zoho.in.evil.test",
                "api_domain": "https://www.zohoapis.in/books/v3",
            },
        )

    oauth = ZohoOAuthClient(
        ZohoOAuthConfig("client-id", "secret", "https://app.test/callback"),
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )

    with pytest.raises(ValueError, match="trusted HTTPS Zoho accounts"):
        oauth.exchange_code_for_token("code-123", accounts_base_url="https://accounts.zoho.in")


def test_zoho_client_refreshes_401_and_retries_429_before_pagination() -> None:
    calls: list[str] = []
    store = InMemoryZohoTokenStore()
    token = ZohoToken(
        connection_id="conn-1",
        access_token="expired",
        refresh_token="refresh",
        accounts_server="https://accounts.zoho.in",
        api_base_url="https://www.zohoapis.in/books/v3",
    )
    store.save(token)

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(f"{request.method} {request.url.path} {request.url.params}")
        if request.method == "POST":
            return httpx.Response(
                200,
                json={
                    "access_token": "fresh",
                    "refresh_token": "refresh",
                    "accounts_server": "https://accounts.zoho.in",
                },
            )
        if len([call for call in calls if call.startswith("GET")]) == 1:
            return httpx.Response(401, json={"message": "expired"})
        if len([call for call in calls if call.startswith("GET")]) == 2:
            return httpx.Response(429, json={"message": "slow down"})
        return httpx.Response(
            200,
            json={
                "chartofaccounts": [{"account_id": "1", "account_name": "Cash"}],
                "page_context": {"has_more_page": False},
            },
        )

    http_client = httpx.Client(transport=httpx.MockTransport(handler))
    oauth = ZohoOAuthClient(
        ZohoOAuthConfig("client-id", "secret", "https://app.test/callback"),
        http_client=http_client,
    )
    client = ZohoBooksClient(token, oauth, store, http_client=http_client, retry_sleep_seconds=0)

    rows = client.paginate("/chartofaccounts", "chartofaccounts", {"organization_id": "org-1"})

    assert rows == [{"account_id": "1", "account_name": "Cash"}]
    assert store.get("conn-1").access_token == "fresh"


def test_zoho_403_reports_scope_error() -> None:
    token = ZohoToken(
        connection_id="conn-1",
        access_token="access",
        refresh_token="refresh",
        accounts_server="https://accounts.zoho.in",
        api_base_url="https://www.zohoapis.in/books/v3",
    )

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"message": "scope missing"})

    client = ZohoBooksClient(
        token,
        ZohoOAuthClient(ZohoOAuthConfig("client-id", "secret", "https://app.test/callback")),
        InMemoryZohoTokenStore(),
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        retry_sleep_seconds=0,
    )

    with pytest.raises(ZohoApiError) as exc:
        client.get("/organizations", {})

    assert exc.value.status_code == 403
    assert exc.value.issue.code == "ZOHO_SCOPE_MISSING"


class StaticZohoDataClient:
    def paginate(
        self,
        path: str,
        collection_key: str,
        params: dict[str, str | int],
    ) -> list[dict[str, object]]:
        if path == "/chartofaccounts":
            return [
                {
                    "account_id": "cash",
                    "account_name": "Cash",
                    "account_type": "cash",
                    "parent_account_name": "Cash and bank",
                    "current_balance": 5000,
                    "is_active": True,
                },
                {
                    "account_id": "mystery",
                    "account_name": "Suspense",
                    "account_type": "custom_asset",
                    "current_balance": 99,
                    "is_active": True,
                },
            ]
        if path == "/invoices":
            return [
                {
                    "customer_name": "Alpha Customer",
                    "invoice_number": "INV-1",
                    "date": "2025-09-01",
                    "due_date": "2025-10-01",
                    "balance": 1500,
                }
            ]
        if path == "/bills":
            return [
                {
                    "vendor_name": "Beta Supplier",
                    "vendor_id": "vendor-1",
                    "bill_number": "BILL-1",
                    "date": "2025-01-01",
                    "due_date": "2025-01-31",
                    "balance": 2000,
                }
            ]
        if path == "/contacts":
            return [
                {
                    "contact_id": "vendor-1",
                    "custom_fields": [{"label": "MSME Registration", "value": "Yes"}],
                }
            ]
        if path == "/fixedassets":
            return [
                {
                    "asset_name": "Laptop",
                    "asset_number": "FA-1",
                    "purchase_price": 100000,
                    "current_value": 60000,
                }
            ]
        return []

    def get(self, path: str, params: dict[str, str | int]) -> dict[str, object]:
        if path == "/settings/openingbalances":
            return {
                "opening_balance": {
                    "date": "2020-04-01",
                    "accounts": [
                        {
                            "account_id": "cash",
                            "debit_or_credit": "debit",
                            "amount": 1000,
                        }
                    ],
                }
            }
        return {}


def test_zoho_pull_normalises_balances_and_emits_required_review_issues() -> None:
    result = pull_zoho_import(
        StaticZohoDataClient(),
        organization_id="org-1",
        period_start=date(2025, 4, 1),
        period_end=date(2026, 3, 31),
    )

    assert result.source_channel == SourceChannel.ZOHO_API
    assert result.ledgers[0].ledger_name == "Cash"
    assert result.ledgers[0].closing_balance == -5000
    assert result.trade_receivables[0].ageing_bucket == "LESS_THAN_OR_EQUAL_6_MONTHS"
    assert result.trade_payables[0].is_msme is True
    assert result.asset_references[0].asset_name == "Laptop"
    assert {
        issue.code
        for issue in result.issues
        if isinstance(issue, ImportIssue)
    } >= {
        "ZOHO_BALANCE_DATE_AFTER_YEAR_END",
        "ZOHO_OPENING_BALANCE_MIGRATION_MISMATCH",
        "UNKNOWN_ZOHO_ACCOUNT_TYPE",
        "ZOHO_FIXED_ASSET_LIMITED_NOTE_11_REFERENCE",
    }
