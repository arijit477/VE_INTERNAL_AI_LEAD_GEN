# Operations & production readiness checklist

## Local startup & verification

```powershell
# 1. Start native Windows PostgreSQL 19, Redis, Celery worker, dispatcher, and FastAPI
python infrastructure/windows.py

# 2. Create an internal operator token (shown once)
python infrastructure/windows.py create-user alice admin

# 3. Run full backend integration suite (disposable DBs, migrations 001..007)
python infrastructure/windows.py test-intake

# 4. Run frontend checks
cd frontend
npm.cmd run test
npm.cmd run build
npm.cmd run lint
```

## Backup & restore drill (PostgreSQL)

```powershell
# Logical backup (custom format)
pg_dump -h 127.0.0.1 -p 55432 -U ve -F c -f ve_backup.dump postgres

# Restore into a fresh database
createdb -h 127.0.0.1 -p 55432 -U ve ve_restore_test
pg_restore -h 127.0.0.1 -p 55432 -U ve -d ve_restore_test --no-owner ve_backup.dump
```

## Deployment prerequisites

- Provision PostgreSQL 16+ (or NeonDB) and Redis 7+ on private/internal networks.
- Generate strong random secrets for `CRM_WEBHOOK_SECRET` (>= 32 chars) and `POSTGRES_PASSWORD`.
- Run `alembic upgrade head` against the target database before starting API/worker processes.
- Build frontend (`npm run build`) and serve behind Nginx reverse proxy (`infrastructure/`).
- Keep `FREE_ONLY=true` and `CRM_SANDBOX_MODE=true` unless explicit approvals and credentials are supplied.

## Remaining live-provider checks (require external credentials/network)

- **Companies House**: Set `COMPANIES_HOUSE_API_KEY` and verify live `/search/companies` + `/company/{number}` quota/headers.
- **SEC EDGAR & GLEIF**: Verify outbound HTTPS with `SEC_USER_AGENT` from production egress IP.
- **Tavily / Firecrawl**: Confirm free-plan account status (`*_FREE_PLAN_CONFIRMED=true`, monthly limits) before enabling.
- **Ollama / Gemini free-tier**: Verify local Ollama model pull (`OLLAMA_MODEL`) or `GEMINI_API_KEY` on public-only snippets.
- **Container stack**: Run `docker compose up --build --wait` on a Linux/Docker host and execute Playwright E2E flows against Nginx.
