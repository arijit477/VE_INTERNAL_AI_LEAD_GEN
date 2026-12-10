# Phase 6 · LangGraph orchestration, checkpointing, and SSE replay

## Delivered

- **Database migration & dependency** ([005_workflow_checkpoints.py](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/backend/migrations/versions/005_workflow_checkpoints.py), [pyproject.toml](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/backend/pyproject.toml)): Added `langgraph>=0.3,<1`, `workflow_checkpoints`, `workflow_writes`, and lifecycle columns (`retry_count`, `cancelled_at`, `completed_at`, `last_error`) on `research_jobs`.
- **PostgreSQL checkpointer & typed workflow** ([state.py](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/backend/app/workflows/state.py), [checkpointer.py](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/backend/app/workflows/checkpointer.py), [graph.py](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/backend/app/workflows/graph.py)): Implemented `PostgresCheckpointSaver` and `ResearchWorkflow` with `resolve_identity` -> fresh-evidence cache reuse or collection fan-out (`run_website`, `run_legal`, `run_reputation`) -> `merge_evidence` -> bounded 1-pass `supplemental_search` -> analysis fan-out (`run_business`, `run_risk`, `run_opportunity`) -> `finalize`, plus `transition_job` lifecycle enforcement.
- **Worker integration** ([delivery.py](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/backend/app/delivery.py)): `record_acceptance` returns `bool` for deterministic outbox deduplication; `accept_research` executes `execute_workflow` once per claimed job and records `FAILED` on unhandled errors.
- **API routes** ([routes.py](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/backend/app/routes.py)): Added `POST /api/v1/research/{job_id}/retry` (bounded to 3 retries, resets outbox, `409` on invalid transition), `POST /api/v1/research/{job_id}/cancel` (`409` on invalid transition), and authenticated `GET /api/v1/research/{job_id}/events` SSE stream with `Last-Event-ID` replay.

## Acceptance

| Check | Observed result |
| --- | --- |
| Full backend integration suite (`python infrastructure/windows.py test-intake`) | 45 passed in 16.29s on disposable PostgreSQL 19 databases (`001_ingestion` through `005_workflow_checkpoints`) and Redis; 1 LangChain `JsonPlusSerializer` pending deprecation warning |
| Fan-out, bounded supplement, checkpoint & cache reuse (`test_langgraph_workflow_fanout_supplemental_checkpoint_and_cache_reuse`) | Verified 1 bounded supplemental pass, persisted `workflow_checkpoints`, and cache reuse on a second lead for the same company without re-crawling while regenerating lead-specific opportunities |
| Partial failure & worker dedup (`test_partial_failure_and_worker_acceptance_dedup`) | Website HTTP 503 resulted in `PARTIAL` completion; `record_acceptance` returned `True` once and `False` on duplicate delivery |
| Cancel, retry & SSE replay (`test_cancel_retry_and_sse_replay`) | Verified `cancel` (`200` then `409`), `retry` (`202` `QUEUED`), `401` unauthenticated SSE rejection, and `Last-Event-ID` partial replay |
| Static checks | `ruff check .` passed; `mypy app tests` (strict) passed with 0 issues across 40 source files |

## Known gaps and next steps

- Phase 7 will implement deterministic scoring (`Verification confidence`, `Risk`, `Opportunity`), review routing, claim/citation integrity checks, and structured JSON/Markdown/PDF report generation and export endpoints.
