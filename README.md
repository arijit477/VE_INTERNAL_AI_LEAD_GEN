# VE Intelligence

VE Intelligence accepts manual leads and signed sandbox CRM events, stores their research jobs in PostgreSQL, and delivers them through Redis to a Celery worker. The React operations console shows database and broker availability. See [build progress](docs/PROGRESS.md) for research feature availability.

## Windows local stack

Run the following from the repository root after installing backend dependencies and building the frontend. The workspace already contains both builds.

```powershell
python infrastructure/windows.py
```

Open http://127.0.0.1:8081. The launcher uses installed PostgreSQL command-line tools and a checksum-verified portable Windows Redis build. On a fresh checkout, install Python 3.11, PostgreSQL, uv and Node, run `uv sync --locked` in backend, then run `npm.cmd ci` and `npm.cmd run build` in frontend. The launcher downloads the Redis archive on first use if redis-server is absent from PATH.

The stack binds ports 8081, 55432 and 56379 to loopback. Keep its console open and press Ctrl+C to stop. Each workspace has a separate development cluster with a generated password under the user's temporary directory. Windows temporary-file cleanup can remove development data. Use synthetic leads here.

## Submit a lead on Windows

With the native stack running, create a user from a second terminal. The command shows a personal access token once.

```powershell
python infrastructure/windows.py create-user local-sales sales
```

Open http://127.0.0.1:8081/docs, choose **Authorize**, and enter the token. Under **POST /api/v1/leads**, choose **Try it out** and submit, for example:

```json
{"company_name":"Synthetic intake example","website":"https://example.org","country":"GB","inquiry_summary":"Interested in QA support."}
```

Reuse the same Idempotency-Key when retrying an unchanged request. The 202 response includes lead_id, company_id and job_id. Use **GET /api/v1/research/{job_id}** to see received, queued and worker-accepted events. Research jobs stay queued for the research workflow in later phases. Users with read-only access can inspect leads and jobs. Sales, analyst and admin roles can also submit leads. Treat tokens as passwords.

Run `python infrastructure/windows.py sample-webhook` for a signed loopback CRM example. Repeating it submits a fresh event for the same external lead. For your own sandbox sender, provide X-CRM-Timestamp (Unix seconds), X-CRM-Event-ID (canonical UUID) and X-CRM-Signature (lowercase hex HMAC-SHA256). Sign the UTF-8 timestamp, a period, the event UUID, another period, and the exact JSON body bytes using CRM_WEBHOOK_SECRET. Include crm_external_id in the body. Signatures expire after five minutes. The Windows launcher generates a development-only secret in the cluster's private user temp directory.

Run `python infrastructure/windows.py test-intake` with the stack running to test migrations and delivery in disposable databases and dedicated broker queues. Direct backend users can run `uv run alembic upgrade head`, `uv run python -m app.access USERNAME sales`, `uv run python -m app.delivery` and `uv run celery -A app.delivery:celery worker` with the database and broker environment set.

## Public-source research

Run `python infrastructure/windows.py provider <job-id> dns` to collect a DNS observation for an existing job. For the other adapters, settings and acceptance tests, see the [provider framework guide](docs/PROVIDERS.md).

## Optional container stack

Copy `.env.example` to `.env` and set POSTGRES_PASSWORD to a randomly generated alphanumeric local password. With Docker Compose available, run:

```sh
docker compose up --build --wait
```

Open http://127.0.0.1:8080 or http://127.0.0.1:8080/docs. Stop with `docker compose down` to preserve named volumes.

## Direct development

From `backend`, run `uv sync --locked` and `uv run uvicorn app.main:app --host 127.0.0.1`. For native Windows with the installed workspace environment, use `.\.venv\Scripts\python.exe -m uvicorn app.main:app`. Set DATABASE_URL and REDIS_URL in the environment to use isolated local services. The API serves a degraded readiness response when they are offline.

From `frontend`, run `npm ci` and `npm run dev` (use npm.cmd in Windows PowerShell if script execution is restricted). Open http://127.0.0.1:5173. Vite proxies the API to loopback port 8000.

## Checks

From backend run `uv run pytest -q`, `uv run ruff check .` and `uv run mypy app tests`. From frontend run `npm test`, `npm run lint` and `npm run build`. CI also builds the containers and checks the proxied readiness endpoint.
