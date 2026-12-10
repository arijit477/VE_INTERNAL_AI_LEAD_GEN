# Deploying VE Intelligence (Backend on Render + Frontend on Vercel)

## 1. Deploy Backend on Render

The repository includes [render.yaml](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/render.yaml) as a Render Blueprint.

1. Sign in to **Render** (`https://dashboard.render.com`) and click **New + -> Blueprint**.
2. Connect your GitHub repository (`arijit477/VE_INTERNAL_AI_LEAD_GEN`) and select `render.yaml`.
3. Render provisions:
   - `ve-intelligence-api` (FastAPI web service, runs `alembic upgrade head` on pre-deploy)
   - `ve-intelligence-worker` (Celery worker; *note: Render background workers require a paid starter plan or can be run externally; the API service itself runs on the free plan*)
   - `ve-intelligence-dispatcher` (Outbox dispatcher)
   - `ve-intelligence-redis` & `ve-intelligence-db` (or set `DATABASE_URL` to your **NeonDB** connection string — `Settings` automatically converts `postgres://` or `postgresql://` to `postgresql+asyncpg://`)
4. Once `ve-intelligence-api` is live, note its URL (e.g. `https://ve-intelligence-api.onrender.com`).

### Create your first Admin User on Render
Open the **Shell** tab for `ve-intelligence-api` in Render and run:
```bash
python -m app.access admin-user admin
```
Copy the printed Bearer token (shown once).

---

## 2. Deploy Frontend on Vercel

The repository includes [vercel.json](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/frontend/vercel.json) with SPA rewrites for React Router.

1. Sign in to **Vercel** (`https://vercel.com/new`) and import `arijit477/VE_INTERNAL_AI_LEAD_GEN`.
2. Set **Root Directory** to `frontend`.
3. Add **Environment Variable**:
   - `VITE_API_BASE_URL` = `https://ve-intelligence-api.onrender.com` *(your Render API URL, no trailing slash)*
4. Click **Deploy** and note your Vercel URL (e.g. `https://ve-internal-ai-lead-gen.vercel.app`).

---

## 3. Connect CORS on Render

In Render Dashboard -> `ve-intelligence-api` -> **Environment**, set:
- `ALLOWED_ORIGINS` = `https://ve-internal-ai-lead-gen.vercel.app`

Save changes so Render restarts the API with your Vercel origin allowed. Then open your Vercel URL, click **Set API Token**, and paste your admin Bearer token.
