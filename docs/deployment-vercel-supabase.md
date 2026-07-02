# Vercel and Supabase Production Deployment

The current production deployment target is:

- Vercel: React app and FastAPI backend through Python Functions.
- Supabase Free: Postgres database and S3-compatible Storage for generated
  exports and uploaded source files.

The GitHub repository can remain private. Deploy from the local Vercel CLI and
do not use `--public`.

## 1. Create Supabase Resources

Create one Supabase project. In that project:

1. Copy the Postgres connection string.
2. Create a private Storage bucket, for example `nce-fs-engine`.
3. Open Storage S3 settings and create S3 access keys.
4. Copy the S3 endpoint and region from the S3 settings page.

Supabase S3 credentials are server-side secrets. Never put them in the
frontend.

## 2. Set Vercel Environment Variables

Run these from the repository root after `vercel login`:

```powershell
vercel link
vercel env add APP_ENV
vercel env add SECRET_KEY
vercel env add DATABASE_URL
vercel env add ALLOWED_HOSTS
vercel env add CORS_ALLOWED_ORIGINS
vercel env add OBJECT_STORAGE_BACKEND
vercel env add S3_ENDPOINT_URL
vercel env add S3_ACCESS_KEY_ID
vercel env add S3_SECRET_ACCESS_KEY
vercel env add S3_BUCKET
vercel env add S3_REGION
```

Use these values:

```text
APP_ENV=production
SECRET_KEY=<a long random secret>
DATABASE_URL=<Supabase Postgres connection string>
ALLOWED_HOSTS=["nce-fs-engine.vercel.app","nce-fs-engine-binilts03s-projects.vercel.app","nce-fs-engine-binilts03-binilts03s-projects.vercel.app"]
CORS_ALLOWED_ORIGINS=[]
OBJECT_STORAGE_BACKEND=s3
S3_ENDPOINT_URL=<Supabase S3 endpoint>
S3_ACCESS_KEY_ID=<Supabase S3 access key id>
S3_SECRET_ACCESS_KEY=<Supabase S3 secret access key>
S3_BUCKET=nce-fs-engine
S3_REGION=<Supabase S3 region>
```

Optional Zoho connected-import values can be added later:

```powershell
vercel env add ZOHO_CLIENT_ID
vercel env add ZOHO_CLIENT_SECRET
vercel env add ZOHO_REDIRECT_URI
```

## 3. Deploy

Preview deployment:

```powershell
vercel deploy . -y
```

Production deployment, only after preview smoke testing:

```powershell
vercel deploy . --prod -y
```

The Vercel build runs Alembic migrations against `DATABASE_URL`, then builds the
frontend. The frontend uses same-origin API calls in production, so no technical
backend URL is exposed to accountants.

## 4. Smoke Test

Use the deployed URL:

1. Sign up as the firm admin.
2. Create a client and engagement for FY 2025-26.
3. Upload a Tally XML package and confirm trial balance totals render.
4. Add missing user-provided note data.
5. Preview draft statements and notes.
6. Submit for approval, return or approve as reviewer, then generate final
   export.
