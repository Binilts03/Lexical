from __future__ import annotations

import os
from pathlib import Path
from uuid import uuid4

from playwright.sync_api import Page, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "e2e" / "artifacts"
BASE_URL = os.getenv("E2E_BASE_URL", "http://127.0.0.1:5173")
API_URL = os.getenv("E2E_API_URL", "http://127.0.0.1:8000")
TRIAL_BALANCE_FIXTURE = (
    ROOT / "backend" / "tests" / "fixtures" / "e2e" / "tally-official-nce-full-ledger-master.xml"
)


def signup_provisional_engagement(page: Page) -> None:
    suffix = uuid4().hex[:10]
    email = f"e2e-{suffix}@example.test"
    client_name = f"E2E Provisional Client {suffix}"

    page.goto(f"{BASE_URL}/signup")
    page.wait_for_load_state("networkidle")
    page.get_by_label("Firm Name", exact=True).fill(f"E2E Firm {suffix}")
    page.get_by_label("Firm Admin", exact=True).fill("E2E Administrator")
    page.get_by_label("Admin Email", exact=True).fill(email)
    page.get_by_label("Admin Password", exact=True).fill("LexicalTest!1234")
    page.get_by_role("button", name="Continue").click()

    page.get_by_label("Client Name", exact=True).fill(client_name)
    page.locator("label", has_text="Statement basis").locator("select").select_option(
        "PROVISIONAL"
    )
    page.get_by_role("button", name="Continue").click()

    with page.expect_response(
        lambda response: response.url.endswith("/auth/login")
        and response.request.method == "POST"
    ) as login:
        page.get_by_role("button", name="Complete Setup").click()
    token = login.value.json()["access_token"]
    page.wait_for_url(f"{BASE_URL}/upload")
    page.get_by_role("heading", name="Sources").wait_for()
    page.get_by_text("Important Notice to Preparers:", exact=False).wait_for()

    auth_headers = {"Authorization": f"Bearer {token}"}
    me = page.request.get(f"{API_URL}/auth/me", headers=auth_headers)
    assert me.ok, f"authenticated server check failed: {me.status}"
    tenant_id = me.json()["tenant_id"]
    engagements = page.request.get(
        f"{API_URL}/engine/engagements?tenant_id={tenant_id}",
        headers=auth_headers,
    )
    assert engagements.ok, f"engagement server check failed: {engagements.status}"
    assert any(
        row["entity_name"] == client_name and row["statement_basis"] == "PROVISIONAL"
        for row in engagements.json()
    ), "server did not persist the provisional engagement"

    if not TRIAL_BALANCE_FIXTURE.exists():
        raise FileNotFoundError(f"Required E2E fixture is missing: {TRIAL_BALANCE_FIXTURE}")
    page.get_by_label("Select Trial Balance XML").set_input_files(str(TRIAL_BALANCE_FIXTURE))
    page.get_by_role("button", name="Import and classify balances").click()
    page.get_by_text("Import Successful", exact=False).wait_for(timeout=30000)
    page.screenshot(path=ARTIFACTS / "trial-balance-imported.png", full_page=True)
    print("Successfully verified sanitized trial-balance fixture import and UI state update.")

    page.screenshot(path=ARTIFACTS / "signup-provisional-success.png", full_page=True)


def main() -> None:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(record_video_dir=ARTIFACTS / "video")
        context.tracing.start(screenshots=True, snapshots=True, sources=True)
        page = context.new_page()
        try:
            signup_provisional_engagement(page)
        except Exception:
            page.screenshot(path=ARTIFACTS / "failure.png", full_page=True)
            raise
        finally:
            context.tracing.stop(path=ARTIFACTS / "trace.zip")
            context.close()
            browser.close()


if __name__ == "__main__":
    main()
