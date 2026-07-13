# End-to-end gate

This running-stack Playwright journey proves the real signup flow, authenticated API session, provisional engagement creation, persisted server state, and user-visible ingestion notice.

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
