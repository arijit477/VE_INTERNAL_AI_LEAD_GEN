# VE Intelligence — Complete Setup Guide

This guide covers setting up, configuring, and running **VE Intelligence** locally on Windows (native stack) or via Docker Compose.

---

## 1. Prerequisites

- **Python**: `3.11` – `3.13` (`3.11` recommended)
- **PostgreSQL**: `16+` (tested with PostgreSQL `19` command-line tools on Windows)
- **Node.js**: `20+` with `npm`
- **Redis**: Handled automatically on Windows by `infrastructure/windows.py` (downloads checksum-verified portable Redis `8.12.2` into `.local/`), or provided by Docker Compose.
- **Optional**: `uv` (`https://docs.astral.sh/uv/`), Docker Desktop / WSL2 (for Compose deployment).

---

## 2. Clone & Install Dependencies

```powershell
git clone https://github.com/arijit477/VE_INTERNAL_AI_LEAD_GEN.git
cd VE_INTERNAL_AI_LEAD_GEN
```

### Backend (Python)

**Option A — Using `uv` (recommended):**
```powershell
cd backend
uv sync --locked
cd ..
```

**Option B — Using standard `venv` + `requirements.txt`:**
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
cd ..
```

### Frontend (React + Vite)

On Windows PowerShell, use `npm.cmd` if `.ps1` script execution is restricted:

```powershell
cd frontend
npm.cmd ci
npm.cmd run build
cd ..
```

---

## 3. Environment Configuration

Copy `.env.example` to `.env` (for Docker Compose) or `backend/.env` (for direct backend runs):

```powershell
Copy-Item .env.example backend\.env
```

Key settings in [.env.example](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/.env.example):

| Variable | Default | Notes |
| --- | --- | --- |
| `FREE_ONLY` | `true` | Must remain `true`; prevents paid provider calls |
| `CRM_SANDBOX_MODE` | `true` | Holds outbound CRM callbacks or restricts to loopback |
| `LLM_PROVIDER` | `disabled` | Set to `ollama` (local) or `gemini` (free tier, public-only) |
| `OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Local Ollama endpoint |
| `OLLAMA_MODEL` | *(empty)* | e.g. `qwen2.5:7b` or `gemma2:9b` |
| `COMPANIES_HOUSE_API_KEY` | *(empty)* | Optional UK Companies House REST API key |
| `TAVILY_API_KEY` | *(empty)* | Requires `TAVILY_FREE_PLAN_CONFIRMED=true` and `TAVILY_MONTHLY_LIMIT` |
| `FIRECRAWL_API_KEY` | *(empty)* | Requires `FIRECRAWL_FREE_PLAN_CONFIRMED=true` and `FIRECRAWL_MONTHLY_LIMIT` |

*(When running `infrastructure/windows.py`, PostgreSQL/Redis URLs and a dev `CRM_WEBHOOK_SECRET` are auto-generated in your user temp folder so you don't need to configure a database manually.)*

---

## 4. Run Locally on Windows (Native Stack)

### Step 1: Start all services
From the repository root:
```powershell
python infrastructure/windows.py
```
This starts:
- PostgreSQL on `127.0.0.1:55432`
- Redis on `127.0.0.1:56379`
- Alembic migrations (`001` through `007`)
- Celery worker + PostgreSQL outbox dispatcher
- FastAPI + built React UI on **http://127.0.0.1:8081**

Keep this terminal open (press `Ctrl+C` to stop cleanly).

### Step 2: Create an operator access token
In a **second terminal** from the repository root:
```powershell
python infrastructure/windows.py create-user alice admin
```
Copy the printed Bearer token (shown once).

### Step 3: Sign in & test
- **Dashboard UI**: Open `http://127.0.0.1:8081`, click **Set API Token**, paste your token, and click **Save Token**.
- **Swagger API**: Open `http://127.0.0.1:8081/docs` -> **Authorize** -> paste Bearer token.
- **Sample signed CRM webhook**:
  ```powershell
  python infrastructure/windows.py sample-webhook
  ```

---

## 5. Run Automated Tests & Checks

### Backend Integration Suite (disposable PostgreSQL DBs + Redis)
With PostgreSQL/Redis available via `windows.py`:
```powershell
python infrastructure/windows.py test-intake
```

### Backend Static Checks
```powershell
cd backend
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m mypy app tests
```

### Frontend Checks
```powershell
cd frontend
npm.cmd run test
npm.cmd run build
npm.cmd run lint
```

---

## 6. Docker Compose (Linux / WSL2 / Docker Desktop)

```sh
cp .env.example .env
# Edit .env and set a strong POSTGRES_PASSWORD and CRM_WEBHOOK_SECRET
docker compose up --build --wait
```
Open `http://127.0.0.1:8080`. Stop without deleting volumes using `docker compose down`.
