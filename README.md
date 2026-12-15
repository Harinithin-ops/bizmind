# BizMind AI

BizMind AI is a multi-tenant business intelligence workspace for companies that work with CSV and Excel datasets. Next.js renders the dashboard. FastAPI manages tenant access and coordinates private storage, spreadsheet processing, analytics, model evaluation, notifications and report exports.

## Run locally

Use Python 3.12 and Node.js 22.16 or newer. Start the API first in a terminal.

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m app.cli create-admin admin@example.com
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Start the frontend from a second terminal opened at the repository root.

```powershell
cd frontend
npm ci
npm run dev
```

Open [the workspace](http://localhost:3000) for a read-only sample dashboard and analyst. Access the [API reference](http://localhost:8000/docs) in local mode. A session uses an HTTP-only cookie. Send the configured frontend `Origin` header when testing write requests directly against the API.

1. Register a company with a PDF, PNG or JPEG verification document. Use a separate email from the platform administrator.
2. Open the link written to `backend/.private/outbox/` to confirm the company email. In local mode, the app writes verification, invite and password-reset links to that directory when SMTP is unset.
3. Sign in with the platform administrator account. Review the verification document, then approve the company.
4. Sign out and sign in as the company owner. Upload [the sample sales file](samples/monthly-sales.csv) and open Analytics, Predictions, AI Business Analyst and Reports.

For a presentation, run `python -m app.cli create-demo` from `backend` with the local virtual environment active and migrations applied. The command creates a separate approved workspace, prints its generated password on first creation, and processes the included sales, inventory and fulfillment files. Sign in at [the local login page](http://localhost:3000/?action=login). Keep the printed password for future presentations. Re-running the command picks up pending or failed sample jobs.

To deliver real email, copy `backend/.env.example` to `backend/.env` and set `SMTP_HOST`, `SMTP_PORT` (usually 587 for STARTTLS), and `SMTP_FROM` to a sender verified by your provider. Set `SMTP_USER` and `SMTP_PASSWORD` if your provider requires authentication. Restart the API, then use **Resend verification** for a pending account. Keep the SMTP credentials in the backend environment.

Local mode defaults to SQLite, an on-disk private object store and in-process jobs. PostgreSQL, S3 and a separate Celery worker can also be used locally. Set values from [the backend sample environment](backend/.env.example) and run the worker if `REDIS_URL` is set. On Windows development environments, use Celery's solo pool.

```powershell
.\.venv\Scripts\python.exe -m celery -A app.jobs:celery worker --pool=solo --loglevel=INFO
```

## Spreadsheet processing and model behavior

- Upload up to five files at a time, each up to 10 MiB by default. Use UTF-8 comma-separated CSV, legacy XLS or XLSX. A workbook starts with its first worksheet. Select another worksheet by reprocessing the version.
- Header aliases and observed values suggest types and mappings. Correct any uncertain mapping in **Datasets**. Reprocessing creates a new version from the original file so earlier outputs remain available. Whitespace normalization, missing cells, duplicates and invalid mapped values appear in the quality log. Exact duplicates are preserved by default. Ambiguous dates require a date-order choice.
- A dataset can have any supported column layout. Mapped date, number, identifier and category fields determine which KPIs can be computed. Currency codes and detectable symbols help identify mixed currencies. Cross-dataset relationships are user-confirmed metadata. Reports and analytics currently use one dataset version at a time.
- Demo amounts and financial columns without a currency use Indian rupees (INR). To use a different currency, include its code in the uploaded dataset. Explicit currencies are displayed as reported.
- Registration asks for a business domain from a dropdown and supports a custom category under Other. The website supplies the internet domain. Analytics use the uploaded columns and current filters. The Analytics page and report exports show counts, ranges and averages for unmapped numeric columns, such as shipment quantities or transit times.
- Monthly forecasting compares a last-observed baseline, linear trend and a seasonal baseline where history supports it. Model selection uses a held-out period. Forecast bands approximate uncertainty from held-out errors. Churn scoring needs a dated label and numeric history, with customer-level evaluation on a later period.
- The analyst retrieves computed KPI results and explanations. Deterministic responses work without an LLM. If an HTTPS OpenAI-compatible endpoint is configured, company managers can opt in to pass questions and computed summaries to that provider for wording. Review the provider's data terms before enabling it. Model output is kept alongside its computed evidence.
- Reports record the version and filters used. PDF and Excel exports include available KPIs, data quality, trends, forecasts, anomalies, recommendations and limitations. The original file and generated reports are served after authorization.

## Deploy without containers

### Free presentation deployment

Use the Render Blueprint at `backend/render-free.yaml` for a free API and Redis-compatible rate limiter. Select a free Supabase project for PostgreSQL and private S3-compatible storage. Use Supabase's IPv4 **session pooler** connection string for `DATABASE_URL` and enable S3 for a private bucket. Fill the AWS credential, endpoint, and region fields from that bucket's S3 configuration. [Render free limits](https://render.com/docs/free) · [Supabase S3 authentication](https://supabase.com/docs/guides/storage/s3/authentication)

Set `BREVO_API_KEY` and `BREVO_SENDER_EMAIL` in Render. The sender must be verified in Brevo. BizMind sends through Brevo's HTTPS API, which works with hosts that block SMTP. Free mailbox senders can appear under Brevo's shared domain. [Brevo free email limits](https://help.brevo.com/hc/en-us/articles/208580669-FAQs-What-are-the-limits-of-the-Free-plan) · [Verify a Brevo sender](https://help.brevo.com/hc/en-us/articles/208836149-Create-a-new-sender-From-name-and-From-email)

Set `BOOTSTRAP_ADMIN_EMAIL` and `BOOTSTRAP_ADMIN_PASSWORD` in Render for the first platform administrator. Startup runs migrations and creates that administrator only when no platform administrator exists. Remove both bootstrap settings from the service after verifying the administrator can sign in. Set `FRONTEND_URL` to the live Vercel origin and `BIZMIND_API_ORIGIN` on Vercel to the new API origin.

The free web service can sleep when idle. Dataset processing and report generation run one at a time in the web service. A restart can interrupt an in-progress job, so this configuration is intended for a presentation. Use the separate worker setup for continuous processing.

### Separate worker deployment

1. Push the project to a Git repository accessible to your Vercel and backend hosting accounts. Use HTTPS for the frontend and backend.
2. In Render, create a shared environment group named `bizmind-production`. Set `FRONTEND_URL` to the exact app origin. Configure a private S3-compatible bucket with public access blocked, the bucket credentials and region, and a STARTTLS SMTP service. Set optional LLM values only if desired. Keep these settings in the hosting environment.
3. Create the Render Blueprint with path `backend/render.yaml`. It configures a native Python API, Celery worker, private managed PostgreSQL and a Redis-compatible queue. Verify resource sizes, pricing, and service region in the Blueprint plan before deploying. The API runs migrations before startup. [Render Blueprint setup](https://render.com/docs/infrastructure-as-code) · [Render Blueprint fields](https://render.com/docs/blueprint-spec)
4. In Vercel, import the repository and set the Root Directory to `frontend`. Set `BIZMIND_API_ORIGIN` to the production FastAPI HTTPS origin and redeploy. Vercel forwards `/api/*` through the frontend origin so cookie-based login works on a `vercel.app` domain. Set the backend's `FRONTEND_URL` to the public Vercel origin. For direct API access using same-site domains such as `app.example.com` and `api.example.com`, use `NEXT_PUBLIC_API_URL` instead. If both are set, the same-origin proxy takes precedence. A hosted build with neither setting serves the sample workspace. [Vercel rewrites](https://vercel.com/docs/routing/rewrites)
5. From the API's hosting shell, run `python -m app.cli create-admin admin@example.com` to create the first platform account. Check `/health`, complete a registration and test an upload and report through the separate worker.
6. Configure managed database backups, private object retention, and service logs in the hosting accounts. A queue publish interruption can leave a pending row. Inspect job counts in platform administration, then run `python -m app.cli replay-job dataset VERSION_UUID` or `python -m app.cli replay-job report REPORT_UUID` from an environment with service access.

## Verification

Run `python -m unittest discover -s tests -v` from `backend` with its virtual environment active. The smoke tests use a temporary SQLite database and isolated file storage. They exercise registration, verification, reviewer approval, upload, data quality, model availability, reports, role enforcement and tenant isolation.

Run `npm run typecheck` and `npm run build` from `frontend`.
