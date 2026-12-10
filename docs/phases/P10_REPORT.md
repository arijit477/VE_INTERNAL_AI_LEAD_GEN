# Phase 10 · Production readiness

## Delivered

- **Threat model & security architecture** ([SECURITY.md](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/docs/SECURITY.md)): Documented trust boundaries and STRIDE threat matrix mapped directly to implemented controls (`access.py`, `network.py`, `llm/providers.py`, `reports.py`, `sandbox.py`, `routes.py`).
- **Operations & deployment guide** ([OPERATIONS.md](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/docs/OPERATIONS.md)): Documented repeatable local startup, backup/restore commands, deployment prerequisites, and remaining live-provider verification checks.
- **Labeled synthetic benchmark** ([test_phase10_benchmark.py](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/backend/tests/test_phase10_benchmark.py)): Evaluated 6 labeled synthetic cases (UK priority SaaS, US SEC filer, UK ambiguous collision, UK dissolved entity, UK FCA-warned entity, offline DE startup) end-to-end through `ResearchWorkflow` on PostgreSQL 19.

## Acceptance

| Check | Observed result |
| --- | --- |
| Full backend integration suite (`python infrastructure/windows.py test-intake`) | **52 passed** in 22.45s on disposable PostgreSQL 19 databases (`001_ingestion` through `007_crm_sandbox_outbox`) and Redis; 2 warnings (LangChain `JsonPlusSerializer` pending deprecation, Pydantic `SocialProfile` dict serialization) |
| Labeled benchmark (`test_labeled_benchmark_and_throughput`) | 6/6 expected statuses and routings matched (`priority_lead`, `review`, `escalation`); 0 invalid citations (`claim_evidence` -> `evidence`); 0 false-positive escalations; 0 API credits/company in fixture mode; completed well within 30s budget |
| PostgreSQL backup & restore drill | `pg_dump -F c` produced `59,175` bytes from migrated `ve_drill_src`; `pg_restore` into `ve_drill_dst` restored all `27` public tables cleanly |
| Backend static checks | `ruff check .` passed; `mypy app tests` (strict) passed across 49 source files |
| Frontend checks | `npm.cmd run test` (4 passed), `npm.cmd run build` (`tsc --noEmit && vite build`), `npm.cmd run lint` (`eslint src`) all passed |

## Known limitations & remaining live checks

- All provider, registry, and LLM tests used deterministic hermetic fixtures (`httpx.MockTransport` and stub TLS probe) with `FREE_ONLY=true` and `CRM_SANDBOX_MODE=true`.
- Live Companies House, SEC EDGAR, GLEIF, Tavily, Firecrawl, Ollama/Gemini free-tier, and Docker Compose + Playwright E2E browser checks require external credentials, network egress, or a container-capable host.
