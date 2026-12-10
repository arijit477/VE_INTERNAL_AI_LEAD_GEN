# Phase 2 · Persistence and ingestion

## Delivered

The migration creates users, candidate companies, leads, research jobs, research events, webhook receipts and the dispatch outbox. The intake transaction commits the lead, job, initial timeline and dispatch record together. Matching normalized company name, registrable website domain and supplied country can reuse a candidate. Registry verification belongs to a later phase.

Personal access tokens are generated from 32 random bytes and stored as hashes. Authorized staff share one internal organization. Read-only credentials can inspect leads and jobs. Signed CRM intake has its own credential, a five-minute timestamp window and a unique event ID. An identical lead sent with a new event ID returns the existing receipt. Conflicting content under the same intake key returns 409.

The dispatcher locks due rows with SKIP LOCKED and publishes a job UUID. The outbox stays pending until the worker commits acceptance. Pending publications can be retried after a broker failure or missing acknowledgment. Duplicate delivery produces one worker-accepted event. The Phase 2 worker leaves the job queued for the later research workflow.

## Files

- Backend migration and configuration under backend/migrations and backend/alembic.ini.
- Authentication, contracts, intake transaction, dispatcher and consumer in backend/app/{access,routes,intake,delivery,settings}.py and main.py.
- Integration tests in backend/tests/test_intake.py. Dependency updates in backend/pyproject.toml and uv.lock.
- Native launch, provisioning, sample sender and test commands in infrastructure/windows.py.
- Container process definitions and migration startup in docker-compose.yml and backend/Dockerfile. CI runs the acceptance suite with PostgreSQL and Redis services.
- Launch and API usage in README.md.

## Observed results

| Check | Result |
| --- | --- |
| python infrastructure/windows.py test-intake | 7 tests passed on native PostgreSQL 19 and Redis, using disposable databases and dedicated queues |
| Concurrent manual requests | Four submissions returned the same lead and job IDs. Different content under the same key returned 409 |
| Signed CRM intake | Expired timestamps and altered bodies returned 401. A replay returned 409. A fresh event for the same external lead reused the receipt |
| Role checks | Anonymous listing returned 401. Read-only submission returned 403. Authenticated reads and sales submission succeeded |
| Delivery after API shutdown | A separate dispatcher published to Redis before the worker started. Duplicate delivery produced one acceptance event |
| Static checks | Ruff passed. Strict mypy passed on app and tests |
| Native API smoke | Readiness returned 200. Two signed sample events returned 202 with identical IDs. The persisted timeline contained RECEIVED, QUEUED and WORKER_ACCEPTED |

The smoke check left one clearly labeled synthetic lead in the native development database. Pytest emitted one existing Starlette test-client deprecation warning. Docker packaging and hosted CI execution remain unverified locally. Provider research starts in Phase 3. The frontend intake and review screens are scheduled for Phase 8.
