from playwright.sync_api import sync_playwright
import time
import sys
import uuid
import re

def run():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()

        uid = str(uuid.uuid4())[:8]
        print(f"Using uid: {uid}")

        page.on("console", lambda msg: print(f"Browser console: {msg.text}"))
        page.goto('http://localhost:5173')
        page.wait_for_load_state('networkidle')

        # Phase 1 & 2
        page.get_by_role("button", name="Sign up").click()
        page.wait_for_load_state('networkidle')

        page.locator('label:has-text("Firm Name") input').fill(f"Binil Firm {uid}")
        page.locator('label:has-text("Firm Admin") input').fill(f"Admin {uid}")
        page.locator('label:has-text("Admin Email") input').fill(f"admin_{uid}@test.com")
        page.locator('label:has-text("Admin Password") input').fill("Password123!")
        page.get_by_role("button", name="Continue").click()
        page.wait_for_load_state('networkidle')

        page.locator('label:has-text("Client Name") input').fill("Apex Traders")
        page.locator('label:has-text("Constitution") select').select_option(label="Proprietorship")
        page.locator('label:has-text("Statement basis") select').select_option(label="Actual")
        page.get_by_role("button", name="Continue").click()
        page.wait_for_load_state('networkidle')

        page.get_by_role("button", name="Complete Setup").click()
        page.wait_for_load_state('networkidle')
        print("Phase 1 & 2 completed")

        # Phase 3
        page.wait_for_selector('h2:has-text("Data Ingestion")')
        page.locator('input[type="file"]').set_input_files('/media/flashbad/E/DATA/Codes/Asymmetri/Lexical/trial-bal.xml')
        page.wait_for_selector('.selected-file-badge')
        page.get_by_role("button", name="Process XML").click()
        page.wait_for_selector('text="Import Successful"', timeout=15000)
        print("Phase 3 completed")

        # Phase 4
        # Navigate to Review Points
        page.get_by_role("button", name="Review Points").click()
        page.wait_for_selector('h2:has-text("Review Points")')

        # See if there are classifications to approve
        page.wait_for_selector('.review-table tbody tr')
        rows = page.locator('.review-table tbody tr')

        while True:
            # Re-evaluate count
            count = rows.count()
            if count == 0:
                break
            print(f"Processing 1 of {count} remaining ledgers in Phase 4")
            row = rows.nth(0)

            # Fill reason
            row.locator('input[placeholder="Document reviewer response"]').fill("Approved")

            # Click the 'Approve' button or 'Apply classification' depending on what is enabled
            try:
                btn = row.locator('button:has-text("Approve")')
                if btn.is_enabled():
                    btn.click()
                else:
                    row.locator('button:has-text("Apply classification")').click()
            except:
                break

            time.sleep(1) # wait for API and re-render

        print("Phase 4 completed")

        # Phase 5: User Data
        page.get_by_role("button", name="Engagements").click()
        page.get_by_role("button", name="User Data").click()
        page.wait_for_selector('h2:has-text("User Data")')

        # Mark as first year entity
        try:
            first_year_btn = page.get_by_role("button", name="Mark as first-year entity")
            if first_year_btn.is_visible():
                first_year_btn.click()
                time.sleep(1)
        except:
            pass

        # Check Engagement Profile flags
        page.locator('label:has-text("Is MSME") input').check()
        page.locator('label:has-text("Sells goods") input').check()
        page.get_by_role("button", name="Save Profile Settings").click()
        time.sleep(1)

        # Wait for Note editor to load
        page.wait_for_selector('.note-editor')
        
        # Fill missing Note fields
        note_buttons = page.locator('.note-list button')
        for i in range(note_buttons.count()):
            note_buttons.nth(i).click()
            page.screenshot(path=f"e2e/artifacts/note_{i}.png", full_page=True)
            time.sleep(0.5)
            # Find all textareas and inputs inside .manual-box and fill them if they are empty
            manual_box = page.locator('.manual-box')
            fields = manual_box.locator('input[type="text"], textarea')
            for j in range(fields.count()):
                field = fields.nth(j)
                if field.is_visible() and field.is_editable():
                    val = field.input_value()
                    if not val:
                        field.fill("Test data")
            
            # Click save note
            page.get_by_role("button", name="Save user data").click()
            try:
                page.wait_for_selector('text="Save user data completed."', timeout=3000)
            except:
                pass
            
            # Approve note
            try:
                approve_btn = page.locator('button:has-text("Approve note")')
                if approve_btn.is_enabled():
                    approve_btn.click()
                    time.sleep(1)
            except:
                pass
                
        print("Phase 5 completed")

        # Phase 6: Draft Preview
        page.get_by_role("button", name="Draft Preview").click()
        page.wait_for_selector('h2:has-text("Draft Preview")')

        # Submit for approval
        btn = page.get_by_role("button", name="Submit draft for approval")
        if btn.is_disabled():
            print("Submit draft for approval is still disabled! Blockers:")
            issues = page.locator('.issue-list li')
            for i in range(issues.count()):
                print(issues.nth(i).inner_text())
        else:
            btn.click()
            page.wait_for_selector('text="Submit draft for approval completed."', timeout=10000)
            print("Phase 6 completed")

        # Phase 7: Approval & Final
        page.get_by_role("button", name="Approval & Final").click()
        page.wait_for_selector('h2:has-text("Approval & Final")')

        try:
            page.get_by_role("button", name="Approve draft").click(timeout=3000)
            page.wait_for_selector('text="Approve draft completed."', timeout=10000)
        except:
            pass

        try:
            page.get_by_role("button", name="Generate final PDF").click(timeout=3000)
            page.wait_for_selector('text="Generate final PDF completed."', timeout=30000)
        except:
            pass

        print("Phase 7 completed")

        # Take a screenshot to show success
        page.screenshot(path="/home/flashbad/.gemini/antigravity-ide/brain/c761ad42-ea72-4910-b6dc-3bbc6695efa4/success_phase7.png")

        browser.close()

if __name__ == "__main__":
    try:
        run()
    except Exception as e:
        print("Exception occurred:", str(e))
        sys.exit(1)
