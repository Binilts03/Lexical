from __future__ import annotations

import os
from pathlib import Path
from uuid import uuid4

from openpyxl import Workbook
from playwright.sync_api import Page, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "e2e" / "artifacts"
BASE_URL = os.getenv("E2E_BASE_URL", "http://127.0.0.1:5173")
API_URL = os.getenv("E2E_API_URL", "http://127.0.0.1:8000")
TRIAL_BALANCE_FIXTURE = (
    ROOT / "backend" / "tests" / "fixtures" / "e2e" / "tally-official-nce-full-ledger-master.xml"
)


def verify_actual_only_multi_client_workflow(page: Page) -> None:
    suffix = uuid4().hex[:10]
    email = f"e2e-{suffix}@example.test"
    client_name = f"E2E Partnership Client {suffix}"

    page.goto(f"{BASE_URL}/signup")
    page.wait_for_load_state("networkidle")
    page.get_by_label("Firm Name", exact=True).fill(f"E2E Firm {suffix}")
    page.get_by_label("Firm Admin", exact=True).fill("E2E Administrator")
    page.get_by_label("Admin Email", exact=True).fill(email)
    page.get_by_label("Admin Password", exact=True).fill("LexicalTest!1234")
    with page.expect_response(
        lambda response: response.url.endswith("/auth/signup")
        and response.request.method == "POST"
    ) as signup:
        page.get_by_role("button", name="Create account").click()
    token = signup.value.json()["access_token"]
    page.wait_for_url(f"{BASE_URL}/clients")
    page.get_by_role("heading", name="Clients").wait_for()

    auth_headers = {"Authorization": f"Bearer {token}"}
    empty_entities = page.request.get(f"{API_URL}/engine/entities", headers=auth_headers)
    empty_engagements = page.request.get(f"{API_URL}/engine/engagements", headers=auth_headers)
    assert empty_entities.ok and empty_entities.json() == [], "signup created a client entity"
    assert empty_engagements.ok and empty_engagements.json() == [], "signup created an engagement"
    page.screenshot(path=ARTIFACTS / "account-only-empty-workspace.png", full_page=True)

    _add_client(page, client_name, "PARTNERSHIP_REGISTERED")
    _create_engagement(page, client_name, "2025-04-01", "2026-03-31")
    page.wait_for_url(f"{BASE_URL}/upload")
    page.get_by_role("heading", name="Sources").wait_for()
    page.get_by_text(
        "Before importing: use the final, reconciled trial balance", exact=False
    ).wait_for()

    me = page.request.get(f"{API_URL}/auth/me", headers=auth_headers)
    assert me.ok, f"authenticated server check failed: {me.status}"
    engagements = page.request.get(
        f"{API_URL}/engine/engagements",
        headers=auth_headers,
    )
    assert engagements.ok, f"engagement server check failed: {engagements.status}"
    assert any(row["entity_name"] == client_name for row in engagements.json()), (
        "server did not persist the engagement"
    )

    second_client_name = f"E2E LLP Client {suffix}"
    page.get_by_role("button", name="Clients").click()
    _add_client(page, second_client_name, "LLP")
    _create_engagement(page, second_client_name, "2025-04-01", "2026-03-31")
    page.wait_for_url(f"{BASE_URL}/upload")
    page.get_by_role("button", name="Clients").click()
    _create_engagement(page, client_name, "2024-04-01", "2025-03-31")
    page.wait_for_url(f"{BASE_URL}/upload")

    entities = page.request.get(f"{API_URL}/engine/entities", headers=auth_headers).json()
    engagements = page.request.get(f"{API_URL}/engine/engagements", headers=auth_headers).json()
    assert {(row["name"], row["constitution"]) for row in entities} >= {
        (client_name, "PARTNERSHIP_REGISTERED"),
        (second_client_name, "LLP"),
    }, "distinct clients or constitutions were not preserved"
    assert sum(row["entity_name"] == client_name for row in engagements) == 2

    page.get_by_role("button", name="Clients").click()
    page.screenshot(path=ARTIFACTS / "multi-client-portfolio.png", full_page=True)
    target_row = page.get_by_role("table", name="Client engagements").locator("tbody tr").filter(
        has_text=client_name
    ).filter(has_text="01/04/2025 - 31/03/2026")
    target_row.get_by_role("button", name="Open").click()
    page.get_by_role("button", name="Engagements").click()
    page.get_by_role("heading", name="Sources").wait_for()
    page.reload()
    page.get_by_role("heading", name="Sources").wait_for()
    page.get_by_text(client_name, exact=True).first.wait_for()

    if not TRIAL_BALANCE_FIXTURE.exists():
        raise FileNotFoundError(f"Required E2E fixture is missing: {TRIAL_BALANCE_FIXTURE}")
    page.get_by_text("Current period: 1 Apr 2025 to 31 Mar 2026", exact=True).wait_for()
    page.get_by_role("radio", name="Tally", exact=False).check()
    page.wait_for_timeout(500)
    page.locator('input[type="file"]').first.set_input_files(str(TRIAL_BALANCE_FIXTURE))
    limitations = page.get_by_role(
        "checkbox", name="I confirm this is the intended accounting export", exact=False
    )
    limitations.check()
    analyze_button = page.get_by_role("button", name="Analyse without retaining file")
    analyze_button.wait_for(state="visible")
    assert analyze_button.is_enabled(), "source analysis stayed disabled after file and acknowledgement"
    analyze_button.click()
    page.get_by_role("heading", name="Review proposed import").wait_for()
    page.get_by_text("Original file deleted after analysis", exact=False).wait_for()
    assert page.get_by_text(TRIAL_BALANCE_FIXTURE.name).count() == 0
    ledger_reviews = page.locator('input[aria-label^="Reviewed "]')
    for index in range(ledger_reviews.count()):
        ledger_reviews.nth(index).check()
    reviewed_all = page.get_by_role(
        "checkbox", name="I reviewed every displayed ledger", exact=False
    )
    if reviewed_all.count():
        reviewed_all.check()
    page.get_by_role(
        "checkbox", name="I confirm this is the intended final trial balance", exact=False
    ).check()
    page.get_by_role("button", name="Confirm and import source").click()
    page.get_by_text("Import Successful", exact=False).wait_for(timeout=30000)
    page.screenshot(path=ARTIFACTS / "trial-balance-imported.png", full_page=True)
    print("Successfully verified sanitized trial-balance fixture import and UI state update.")

    comparative_fixture = ARTIFACTS / f"comparatives-{suffix}.xlsx"
    _write_comparative_fixture(comparative_fixture, client_name)
    page.get_by_role("radio", name="Upload previous financial statements").check()
    page.get_by_label("Select previous statements Excel workbook").set_input_files(
        str(comparative_fixture)
    )
    page.get_by_role(
        "checkbox", name="I understand that Lexical reads clear values", exact=False
    ).check()
    page.get_by_role("button", name="Analyse previous statements").click()
    page.get_by_role("heading", name="Review proposed import").wait_for()
    page.get_by_text("Ignored FY 2023-24", exact=False).wait_for()
    assert page.get_by_text("987,654,321.00", exact=True).count() == 0
    page.get_by_role(
        "checkbox", name="I confirm that the source label represents", exact=False
    ).check()
    page.get_by_role(
        "checkbox", name="I confirm these corresponding figures", exact=False
    ).check()
    page.get_by_role("button", name="Confirm previous-year figures").click()
    page.get_by_text("Uploaded comparative set", exact=False).wait_for(timeout=30000)
    page.screenshot(path=ARTIFACTS / "comparatives-confirmed.png", full_page=True)
    print("Successfully verified exact-period comparative import and older-period exclusion.")

    page.screenshot(path=ARTIFACTS / "actual-only-workflow-success.png", full_page=True)
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(f"{BASE_URL}/upload")
    page.get_by_role("heading", name="Sources").wait_for()
    viewport_width = page.evaluate("document.documentElement.clientWidth")
    content_width = page.evaluate("document.documentElement.scrollWidth")
    overflowing = page.evaluate(
        """Array.from(document.querySelectorAll('body *')).map((element) => {
          const rect = element.getBoundingClientRect();
          return { tag: element.tagName, className: String(element.className || ''), width: Math.round(rect.width), right: Math.round(rect.right) };
        }).filter((item) => item.right > document.documentElement.clientWidth + 1).slice(0, 10)"""
    )
    layout = page.evaluate(
        """Object.fromEntries(['.app-shell', '.app-main', '.context-strip', '.context-actions', '.mobile-section-nav', '.workbench-layout', '.main-pane', '.stage-tabs'].map((selector) => {
          const element = document.querySelector(selector); const rect = element?.getBoundingClientRect();
          return [selector, element && rect ? { left: Math.round(rect.left), right: Math.round(rect.right), width: Math.round(rect.width), clientWidth: element.clientWidth, scrollWidth: element.scrollWidth } : null];
        }))"""
    )
    assert content_width <= viewport_width, (
        f"mobile page overflows horizontally: {content_width}px > {viewport_width}px; {layout}; {overflowing}"
    )
    sign_out_box = page.get_by_role("button", name="Sign out").bounding_box()
    assert sign_out_box and sign_out_box["height"] >= 44, "mobile Sign out target is below 44px"
    page.screenshot(path=ARTIFACTS / "sources-mobile-390.png", full_page=True)


def _add_client(page: Page, name: str, constitution: str) -> None:
    save_button = page.get_by_role("button", name="Save client")
    if not save_button.is_visible():
        page.locator("#main-content").get_by_role("button", name="Add client").click()
    form = page.locator(".client-create-form")
    form.get_by_label("Legal name", exact=True).fill(name)
    form.locator("select").select_option(constitution)
    save_button.click()
    page.get_by_role("table", name="Client entities").get_by_text(name, exact=True).wait_for()


def _create_engagement(
    page: Page,
    client_name: str,
    period_start: str,
    period_end: str,
) -> None:
    entity_row = page.get_by_role("table", name="Client entities").locator("tbody tr").filter(
        has_text=client_name
    )
    entity_row.get_by_role("button", name="Create engagement").click()
    dialog = page.get_by_role("dialog", name="Create engagement")
    dialog.get_by_label("Period start").fill(period_start)
    dialog.get_by_label("Period end").fill(period_end)
    dialog.get_by_text("Assignment").click()
    dialog.get_by_role("button", name="Create engagement").click()


def _write_comparative_fixture(path: Path, entity_name: str) -> None:
    older = 987_654_321
    workbook = Workbook()
    balance_sheet = workbook.active
    balance_sheet.title = "Balance Sheet"
    balance_sheet.append([entity_name, None, None, "Amounts in INR"])
    balance_sheet.append(["Balance Sheet as at 31 March 2025"])
    balance_sheet.append(["Particulars", "FY 2024-25", "FY 2023-24"])
    balance_sheet.append(["Owners' funds", 600, older])
    balance_sheet.append(["Liabilities", 400, older])
    balance_sheet.append(["Total owners' funds and liabilities", 1000, older])
    balance_sheet.append(["Assets", 1000, older])
    balance_sheet.append(["Total assets", 1000, older])
    balance_sheet.append(["Cash and cash equivalents", 200, older])

    profit_loss = workbook.create_sheet("Statement of Profit and Loss")
    profit_loss.append([entity_name, None, None, "Amounts in INR"])
    profit_loss.append(["Statement of Profit and Loss for 1 April 2024 to 31 March 2025"])
    profit_loss.append(["Particulars", "FY 2024-25", "FY 2023-24"])
    profit_loss.append(["Revenue", 1500, older])
    profit_loss.append(["Total income", 1500, older])
    profit_loss.append(["Total expenses", 1200, older])
    profit_loss.append(["Profit before tax", 300, older])
    profit_loss.append(["Tax expense", 0, older])
    profit_loss.append(["Profit for the year", 300, older])
    workbook.save(path)


def main() -> None:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(record_video_dir=ARTIFACTS / "video")
        context.tracing.start(screenshots=True, snapshots=True, sources=True)
        page = context.new_page()
        page.on(
            "console",
            lambda message: print(f"Browser console {message.type}: {message.text}")
            if message.type == "error"
            else None,
        )
        page.on("pageerror", lambda error: print(f"Browser page error: {error}"))
        try:
            verify_actual_only_multi_client_workflow(page)
        except Exception:
            page.screenshot(path=ARTIFACTS / "failure.png", full_page=True)
            raise
        finally:
            context.tracing.stop(path=ARTIFACTS / "trace.zip")
            context.close()
            browser.close()


if __name__ == "__main__":
    main()
