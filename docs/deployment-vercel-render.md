# Vercel + Render Investor Demo Deployment

This app needs two public deployments:

- Vercel: React frontend.
- Render: FastAPI backend container plus managed Postgres.

Do not deploy the frontend alone for investor testing. The UI must be built with
`VITE_API_BASE_URL` pointing to the live backend API.

## 1. Backend on Render

Use the repository root `render.yaml` as a Render Blueprint.

Required Render environment values:

- `CORS_ALLOWED_ORIGINS`: JSON list containing the exact Vercel frontend origin, for example `["https://nce-fs-engine.vercel.app"]`.
- `S3_BUCKET`: bucket name.
- `S3_REGION`: bucket region.
- `S3_ENDPOINT_URL`: S3-compatible endpoint URL. Use Cloudflare R2 or another S3-compatible store for the demo.
- `S3_ACCESS_KEY_ID`: object storage access key.
- `S3_SECRET_ACCESS_KEY`: object storage secret.
- `ZOHO_CLIENT_ID`, `ZOHO_CLIENT_SECRET`, `ZOHO_REDIRECT_URI`: optional until Zoho connected import is demonstrated.

Render runs `alembic upgrade head` before starting the API and exposes `/health`.

## 2. Frontend on Vercel

After Vercel CLI authentication:

```powershell
vercel login
cd frontend
vercel link
vercel env add VITE_API_BASE_URL
```

Set `VITE_API_BASE_URL` to the Render API URL, for example:

```text
https://nce-fs-engine-api.onrender.com
```

Then deploy:

```powershell
vercel deploy -y
```

For a stable investor URL, use production after checking the preview:

```powershell
vercel deploy --prod -y
```

## 3. Final Smoke Test

Use the deployed frontend URL:

1. Sign up or sign in.
2. Create a client with a valid NCE constitution.
3. Confirm the signed-in admin is default processor.
4. Toggle reviewer required and confirm reviewer fields appear.
5. Upload XML and process it.
6. Open User Data, Draft Preview, and Approval & Final.
