# End-to-end gate

This running-stack Playwright journey proves account-only signup, a valid zero-client workspace, two distinct client constitutions, multiple annual engagements for one client, engagement switching/session restore, actual-only engagement creation, equal source-system selection, ephemeral Tally source analysis, normalized confirmation, and strict prior-period Excel import. The comparative fixture contains FY 2024-25 and a unique FY 2023-24 sentinel; the journey proves only FY 2024-25 is rendered and confirmed.

```bash
scripts/dev-local.sh migrate
scripts/dev-local.sh up
python e2e/run.py
```

On PowerShell, start the API and frontend using the root README, then run:

```powershell
.\.venv\Scripts\python e2e/run.py
```

The test creates unique local data on every run. It does not call live payment or other third-party services. Evidence is written to ignored `e2e/artifacts/` as a screenshot, video, and Playwright trace.

Optional targets: `E2E_BASE_URL` for the frontend and `E2E_API_URL` for the API. Install the browser once with `python -m playwright install chromium` or `.\.venv\Scripts\python -m playwright install chromium` on PowerShell.
