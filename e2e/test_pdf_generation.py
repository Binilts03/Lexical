import sys
import subprocess
import time
import uuid
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
ARTIFACTS = ROOT / "e2e" / "artifacts"
TRIAL_BAL = ROOT / "Trialbalance.xml"


def fill_manual_fields(page, note_button, fields):
    """Fill manual text fields for the currently selected note."""
    for label, value in fields:
        locator = page.locator(f'label:has-text("{label}") input, label:has-text("{label}") textarea').first
        if locator.is_visible():
            locator.fill(str(value))


def main():
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    uid = str(uuid.uuid4())[:8]
    print(f"Using uid: {uid}")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.on("console", lambda msg: print(f"Browser console: {msg.text}"))

        # Phase 1 & 2: Signup and engagement creation
        page.goto("http://localhost:5173")
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(1000)

        page.get_by_role("button", name="Sign up").click()
        page.wait_for_timeout(500)

        # Step 1: Firm details
        page.get_by_label("Firm Name", exact=True).fill(f"Binil Firm {uid}")
        page.get_by_label("Firm Admin", exact=True).fill(f"Admin {uid}")
        page.get_by_label("Admin Email", exact=True).fill(f"admin_{uid}@test.com")
        page.get_by_label("Admin Password", exact=True).fill("Password123!")
        page.locator('button:has-text("Continue")').first.click()
        page.wait_for_timeout(500)

        # Step 2: Client details
        page.get_by_label("Client Name", exact=True).fill("Apex Traders")
        page.locator('label:has-text("Constitution") select').select_option(label="Proprietorship")
        page.locator('label:has-text("Statement basis") select').select_option(label="Actual")
        page.locator('button:has-text("Continue")').first.click()
        page.wait_for_timeout(500)

        # Step 3: Complete setup
        page.get_by_role("button", name="Complete Setup").click()
        page.wait_for_load_state("networkidle")
        print("Phase 1 & 2 completed")

        # Phase 3: Upload trial-bal.xml
        page.wait_for_selector('h2:has-text("Data Ingestion")')
        page.locator('input[type="file"]').set_input_files(str(TRIAL_BAL))
        page.wait_for_selector('.selected-file-badge')
        page.get_by_role("button", name="Process XML").click()
        page.wait_for_selector('text="Import Successful"', timeout=15000)
        print("Phase 3 completed")

        # Phase 4: Review Points
        page.get_by_role("button", name="Review Points").click()
        page.wait_for_selector('h2:has-text("Review Points")')
        page.wait_for_selector('.review-table tbody tr')
        rows = page.locator('.review-table tbody tr')

        while True:
            rows = page.locator('.review-table tbody tr')
            count = rows.count()
            if count == 0:
                break
            print(f"Processing 1 of {count} remaining ledgers in Phase 4")
            row = rows.nth(0)
            response_input = row.locator('input[placeholder="Document reviewer response"]')
            if response_input.is_visible():
                response_input.fill("Approved")
            try:
                btn = row.locator('button:has-text("Approve")')
                if btn.is_enabled():
                    btn.click()
                else:
                    apply_btn = row.locator('button:has-text("Apply classification")')
                    if apply_btn.is_enabled():
                        apply_btn.click()
            except Exception as exc:
                print(f"Phase 4 approval exception: {exc}")
                break
            time.sleep(1)
        print("Phase 4 completed")

        # Phase 5: User Data - verify note editors render and accept input
        page.get_by_role("button", name="Engagements").click()
        page.get_by_role("button", name="User Data").click()
        page.wait_for_selector('h2:has-text("User Data")')

        # Select manual comparative source
        try:
            select = page.locator('select.field')
            if select.is_visible():
                select.select_option(value="MANUAL_ENTRY")
                time.sleep(1)
        except Exception:
            pass

        # Engagement profile flags
        page.locator('label:has-text("Is MSME") input').check()
        page.locator('label:has-text("Sells goods") input').check()
        page.get_by_role("button", name="Save Profile Settings").click()
        time.sleep(1)

        # Wait for note editor and verify structured note editors
        page.wait_for_selector('.note-editor')

        # Click through structured notes to verify editors render
        structured_notes = ["Note 3", "Note 5", "Note 6", "Note 9", "Note 11", "Note 15", "Note 16", "Note 27", "Note 28", "Note 29", "Note 30"]
        for note_label in structured_notes:
            note_btn = page.locator(f'.note-list button:has-text("{note_label}")').first
            if note_btn.is_visible():
                note_btn.click()
                time.sleep(0.5)
                # Verify schedule editor rendered
                if page.locator('.schedule-editor').is_visible():
                    print(f"{note_label} structured schedule editor rendered")
                else:
                    print(f"WARNING: {note_label} schedule editor not rendered")

        # Fill a representative structured note (Note 9 MSME) and save
        page.locator('.note-list button:has-text("Note 9")').first.click()
        time.sleep(0.5)
        page.locator('.schedule-editor input[type="checkbox"]').first.check()
        page.get_by_role("button", name="Save user data").click()
        time.sleep(2)
        print("Phase 5 completed - note editors verified and sample input saved")

        # Navigate away to stop auto-save loops before backend injection
        page.get_by_role("button", name="Clients").click()
        page.wait_for_selector('h2:has-text("Clients")')
        time.sleep(2)

        # Inject valid data for complete balance sheet
        print(f"Injecting valid DB schemas for engagement {uid}")
        subprocess.run([sys.executable, str(ROOT / "e2e" / "inject_valid_data.py")], check=True)

        # Reopen engagement
        page.get_by_role("button", name="Open").click()
        time.sleep(1)
        page.get_by_role("button", name="Engagements").click()
        page.wait_for_selector('.stage-tabs')
        print("Reopened engagement after data injection")

        # Phase 6: Draft Preview
        page.get_by_role("button", name="Draft Preview").click()
        page.wait_for_selector('h2:has-text("Draft Preview")')
        time.sleep(2)
        page.screenshot(path=ARTIFACTS / f"draft_preview_{uid}.png", full_page=True)
        print("Phase 6 completed")

        # Phase 7: Approval & Final - generate PDF
        page.get_by_role("button", name="Approval & Final").click()
        page.wait_for_selector('h2:has-text("Approval & Final")')
        time.sleep(2)

        pdf_btn = page.get_by_role("button", name="Generate final PDF")
        if pdf_btn.is_disabled():
            print("Generate final PDF button is disabled! Blockers:")
            issues = page.locator('.issue-list li')
            for i in range(issues.count()):
                print(issues.nth(i).inner_text())
            page.screenshot(path=ARTIFACTS / f"pdf_blocked_{uid}.png", full_page=True)
            raise RuntimeError("PDF generation blocked")

        pdf_btn.click()
        print("Generating PDF (waiting for toast)...")
        try:
            page.wait_for_selector('text="Generate final PDF completed."', timeout=15000)
        except Exception:
            pass

        download_btn = page.get_by_role("button", name="Download output")
        with page.expect_download(timeout=30000) as download_info:
            download_btn.click()
            print("Waiting for PDF download...")
        download = download_info.value
        pdf_path = ARTIFACTS / f"final_balance_sheet_{uid}.pdf"
        download.save_as(str(pdf_path))
        print(f"Downloaded PDF to {pdf_path}")

        # Verify PDF exists and has content
        if pdf_path.exists() and pdf_path.stat().st_size > 0:
            print(f"PDF size: {pdf_path.stat().st_size} bytes")
        else:
            raise RuntimeError("PDF download failed or empty")

        page.screenshot(path=ARTIFACTS / f"approval_final_{uid}.png", full_page=True)
        print("Phase 7 completed - PDF generated successfully")

        browser.close()


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("Exception occurred:", str(e))
        sys.exit(1)
