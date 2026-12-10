# Phase 9 · CRM sandbox automation

## Delivered

- **Database migration & settings** ([007_crm_sandbox_outbox.py](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/backend/migrations/versions/007_crm_sandbox_outbox.py), [settings.py](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/backend/app/settings.py)): Added `crm_outbox` table (`pending`, `sandbox_held`, `delivered`, `failed`, `blocked`) and `crm_sandbox_mode` (default `true`), `crm_callback_url`, and `crm_callback_allowed_hosts` (`127.0.0.1,localhost`).
- **Signed CRM sandbox adapter** ([sandbox.py](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/backend/app/integrations/crm/sandbox.py)): Implemented `sign_payload`, `is_allowed_callback_url`, `enqueue_crm_callback`, and `dispatch_crm_outbox`. Outbound callbacks are HMAC-SHA256 signed (`X-VE-Event-Id`, `X-VE-Timestamp`, `X-VE-Signature`), held in `sandbox_held` when no callback URL is set, and `blocked` for non-loopback hosts in sandbox mode.
- **Workflow & API integration** ([graph.py](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/backend/app/workflows/graph.py), [routes.py](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/backend/app/routes.py)): `ResearchWorkflow._finalize` enqueues signed callbacks idempotently; added `GET /api/v1/crm/outbox` (admin/analyst RBAC).

## Acceptance

| Check | Observed result |
| --- | --- |
| Full backend integration suite (`python infrastructure/windows.py test-intake`) | 51 passed in 21.77s on disposable PostgreSQL 19 databases (`001_ingestion` through `007_crm_sandbox_outbox`) and Redis; 1 LangChain pending deprecation warning |
| Sandbox host isolation (`test_crm_sandbox_blocks_external_hosts`) | Non-loopback callback URL rejected in sandbox mode; loopback URL permitted |
| End-to-end CRM flow (`test_phase9_e2e_crm_ingestion_to_report_cache_reuse_and_sandbox_callback`) | Signed CRM webhook ingested -> workflow completed -> report generated -> second lead reused cached company evidence -> both signed callbacks delivered to loopback mock transport with verified HMAC-SHA256 signatures -> RBAC verified on `/api/v1/crm/outbox` |
| Static checks | `ruff check .` passed; `mypy app tests` (strict) passed across 48 source files |

## Known gaps and next steps

- Live CRM credentials and production webhook endpoints remain unconfigured by design until explicit specification and credentials are supplied.
- Phase 10 is production readiness (threat model, benchmark/load evaluation, backup/restore drill, operational checklist).
