# VE Intelligence — Antigravity / Codex Master Build Prompt

## 1. Role and mission
Act as a principal software architect, senior full-stack engineer, AI/ML engineer, security engineer and product designer. Build a functional, maintainable internal application for Virtual Employee (VE): AI-Powered Free Lead Research & Company Verification System. Automatically investigate new inbound company leads using permitted public information; produce traceable company intelligence, credibility findings and VE-specific outsourcing hypotheses. The system is decision support, not a fraud adjudicator.

Build the application incrementally in the current repository. Inspect existing files, AGENTS.md, configuration and git status before changing anything. Preserve existing work. If the repo is empty, scaffold it. Do not merely output code snippets or an implementation plan: create files, run commands, test and fix issues. Do not deploy publicly, enable billing, send external messages, or modify a live CRM without explicit approval. Use sandbox/test integrations initially. Never claim a live integration works without testing it.

## 2. Non-negotiable architecture
- Frontend: React, TypeScript strict mode, Vite, Tailwind CSS, shadcn/ui, TanStack Query, React Router, React Hook Form + Zod; accessible charts using Recharts.
- Backend: Python, FastAPI, uv, Pydantic v2, SQLAlchemy 2 async, Alembic, PostgreSQL (NeonDB preferred; local Postgres for dev/test).
- Orchestration: LangGraph; typed state, bounded conditional branches, fan-out/fan-in, persisted checkpoints.
- Jobs: Celery + Redis, independent API and worker processes; durable job state in PostgreSQL, transactional outbox, idempotency, retry policies.
- AI: Ollama with configurable commercially suitable open-weight Qwen/Gemma model; optional eligible Gemini free-tier provider only for approved public data. No paid OpenAI dependency. Verify current model licenses and provider terms before enabling.
- Crawling: HTTPX, BeautifulSoup, Trafilatura, dnspython, RDAP; Playwright isolated fallback; Firecrawl optional free-tier fallback.
- Search: Tavily free tier, permitted alternative search adapters (SearXNG self-hosted only with permitted upstream access); optional Firecrawl search. Do not use restricted scraping, CAPTCHA bypass, account rotation or paid overages.
- Docker Compose + Nginx; SSE for progress; pytest, Ruff, mypy, Vitest and Playwright E2E; CI.
- Modular monolith, clear dependencies, no unnecessary microservices or vector DB. Use PostgreSQL JSONB for evolving provider payloads, normalized columns for core entities.

## 3. System flow
```mermaid
flowchart TD
  A[CRM webhook / manual lead / CSV] --> B[FastAPI ingestion]
  B --> C[Postgres + transactional outbox]
  C --> D[Celery Redis queue]
  D --> E[Resolve company identity]
  E --> F{Fresh company evidence?}
  F -->|Yes| J[Reuse evidence]
  F -->|No| G[Budgeted research planner]
  G --> H1[Website and domain]
  G --> H2[Legal registry]
  G --> H3[Online reputation]
  H1 --> I[Evidence merge and cross verification]
  H2 --> I
  H3 --> I
  I --> J
  J --> K1[Business activity]
  J --> K2[Risk investigation]
  J --> K3[Lead potential]
  K1 --> L[Validated claims and scoring]
  K2 --> L
  K3 --> L
  L --> M[Report generator]
  M --> N[Dashboard / PDF / CRM sandbox]
```
Allow one bounded supplemental research pass when high-value gaps or conflicts remain and budget permits. Deduplicate shared provider requests. If identity is ambiguous, isolate candidate entities and return a review status instead of mixing records. Cache only source-level/company-level evidence; regenerate lead-specific analysis every time. Track freshness and provenance. Never let an agent loop indefinitely.

## 4. Input and lifecycle
Lead input: company name, optional website, business email, country, optional registration number, inquiry summary, CRM external ID, source and received timestamp. Validate input; normalize registrable domain using public suffix rules; distinguish free-mail from company domains without treating free-mail as fraud; never infer jurisdiction from a domain alone.
Lifecycle: RECEIVED, QUEUED, RESOLVING, RESEARCHING, VERIFYING, SCORING, REPORTING, COMPLETED, PARTIAL, NEEDS_REVIEW, FAILED, CANCELLED. Enforce transitions, record timestamps and progress events. Persist partial results; allow bounded retry and cancellation. Authenticate CRM webhooks, check timestamps and signatures, reject replays, use external ID/idempotency key, deduplicate company identity via verified registry ID or matched domain. Outbox dispatcher safely publishes queued jobs; acknowledge webhook with 202 and job ID.

## 5. Six specialist research workflows
### A1 Website and domain
Check DNS, HTTP status, redirects, HTTPS certificate validity, public RDAP creation date, sitemap, About, Services, Team, Contact, Portfolio and legal pages. Extract organization schema, company names, business address, published business contacts and website-linked social profiles. Detect placeholder/unfinished content, broken links and material contradictions, and flag possible duplication only with attributable comparison evidence. Do not treat TLS, domain age or a website's appearance as proof of credibility. Respect robots rules, site terms, host rate limits and access restrictions.

### A2 Business registration and legal
Implement RegistryProvider protocol and country router with normalized outcomes FOUND, NOT_FOUND, AMBIGUOUS, UNAVAILABLE, UNSUPPORTED, RATE_LIMITED. Start with UK Companies House search/profile/officers and public US SEC EDGAR filings; GLEIF LEI lookup for supplementary global identity. SEC only covers filers, GLEIF only LEI entities; state registry coverage is separate. Extend via country adapters for EU, Canada, India and Australia where permitted free access exists. Extract company number, legal name, status, incorporation date, registered business address, public officers only when necessary, source timestamp and exact source link. Regulatory warnings via applicable official lists (e.g. FCA for UK financial activities), not all firms. No registry access is not proof of unregistered business. Do not collect home addresses or private personal details.

### A3 Online presence and reputation
Discover company-level LinkedIn, Facebook, X, YouTube and business directory URLs from official links and permitted public search results. Match identities, record accessible company activity, public headcount ranges with dates and source limitations, reviews and credible news. Never bypass login, CAPTCHA or privacy boundaries. Avoid individual employee profiling. Distinguish allegations from verified facts; count independent sources rather than syndicated duplicates. Google Maps/Places is not a guaranteed zero-cost data provider; do not require it.

### A4 Business activity and credibility
Classify primary/secondary industries, products/services, B2B/B2C, target markets, business model, geographic footprint, public technology signals, case studies, public partnerships and hiring evidence. Label self-reported clients and projects separately from independently supported claims. Never invent revenue, employee counts, funding or customers.

### A5 Risk investigation
Use deterministic rule engine for corroborated warnings, status discrepancies, entity impersonation risks, inconsistent details, domain and contact issues. Exact entity identity required for material official warnings. New domain or missing social presence alone is weak or informational; missing evidence never implies fraud. Support severity, rule ID/version, evidence IDs, explanation, observed date and remediation. Absence of warnings is limited to sources checked. Escalate critical matched warnings; no automatic rejection based solely on LLM or sparse data.

### A6 Lead potential
Map evidence and inbound inquiry to a configurable VE service catalogue: dedicated developers, staff augmentation, AI agents/chatbots, RAG/document automation, web/mobile development, QA, cloud/DevOps, analytics, data engineering, RPA, virtual assistants. Infer opportunities with evidence, rationale, suggested discovery questions, relevant service, priority and uncertainty. Do not assume budget, purchasing authority, outsourcing intent or contract length. Clearly label hypotheses vs explicit needs. Company-level analysis and sales recommendations must stay separate from credibility judgments.

## 6. Provider abstraction and free-mode
Define async SearchProvider, CrawlProvider, RegistryProvider, DomainProvider and LLMProvider protocols with typed requests/results, provider capabilities and availability checks. Implement adapters, normalized error types, rate limits, exponential backoff + jitter, timeout, circuit breakers and telemetry. Provider routing:
1. Fresh cache then public official APIs.
2. Lightweight local website crawler.
3. Tavily discovery only for unresolved questions.
4. Permitted search alternative only when configured.
5. Isolated Playwright or Firecrawl for necessary public pages.
6. Local inference; optional approved free-tier Gemini.
Published reference quotas at planning time: Tavily 1,000 free credits/month and Firecrawl 1,000 free credits/month; verify actual plan at setup. Do not hard-code them as permanent guarantees. Default search budget 8 basic credits/company, configurable up to 10; default Firecrawl fallback maximum 5 pages/company. Advanced operations may cost extra; account per actual operation. Enforce atomic global/monthly and per-job credit reservations across workers, reconcile actual usage, release unused reservations and halt before exceeding limits. FREE_ONLY=true default, paid providers disabled, no automatic upgrade. Provide partial reports or wait-for-reset state on exhaustion. Cache TTL suggestions: registry 7 days, domain 30 days, website 7 days, reputation 3 days, warnings 1 day; make configurable. Never use multiple accounts to evade quotas.
Official reference URLs to verify before implementation:
- https://docs.tavily.com/ and https://www.tavily.com/pricing
- https://www.firecrawl.dev/pricing
- https://ai.google.dev/gemini-api/docs/pricing
- https://developer.company-information.service.gov.uk/
- https://www.sec.gov/search-filings/edgar-application-programming-interfaces
- https://www.gleif.org/
- https://lookup.icann.org/
- https://www.fca.org.uk/consumers/warning-list-unauthorised-firms
- https://docs.searxng.org/
- https://ollama.com/
Additional optional public enrichment: Wikidata, Wayback Machine, crt.sh, OpenStreetMap subject to access terms. Do not promise global coverage or unlimited free searches.

## 7. Evidence and identity system
Every extracted claim must be linked to at least one actual evidence record, or explicitly marked unknown/inferred without pretending it is verified. Schema:
- Evidence: id, job_id, company_id, provider, source URL, final URL, source type, title, retrieval time, publication time if available, content hash, bounded excerpt, structured fields, entity match confidence, quality, access status, expiry.
- Claim: id, subject entity, field, normalized value, original value, status (verified/corroborated/self_reported/inferred/conflicting/unverified/source_unavailable), supporting/contradicting evidence IDs, rationale, extraction model/version.
Entity resolution: exact registry identifiers and corroborated domain/name/jurisdiction take priority; fuzzy matching only nominates candidates. Detect name collisions, branch/subsidiary and historical aliases. Require distinct source origins for independent corroboration. Preserve disagreements and chronology. Use per-claim authority (official registry strongest for legal status, company site for its offered services, etc.), not one globally trusted source. Canonical URL and content hash deduplication; strip tracking params without breaking meaningful queries. Never create citations not obtained by tools. Validate all model-produced evidence IDs against DB. Report sources checked, coverage and collection failures.

## 8. Scoring and routing
All scores deterministic, versioned, explainable and configurable; use AI only to extract or suggest evidence-supported factors. Initial illustrative heuristic (not calibrated probabilities):
- Verification confidence = weighted identity 35%, evidence coverage 25%, source quality 25%, consistency 15%.
- Risk = capped weighted substantiated flags (e.g. exact critical official warning 70, material identity conflict 35, contact conflict 20, new domain 10). Avoid double-counting correlated flags. Unknown risk remains unknown if coverage inadequate.
- Opportunity = service alignment 30%, evidence of demand 25%, business maturity 15%, long-term potential 15%, technology requirements 15%. Handle unknown factors explicitly; do not implicitly set to zero or invent certainty; return confidence/coverage and null score where insufficient.
Suggested routing: verified critical flag or risk>=60 -> escalation; risk>=25, ambiguous identity or verification<80 -> review; sufficiently covered low observed risk and opportunity>=80 -> priority lead; otherwise normal qualification. Critical warning overrides score, no automatic rejection. Keep policy thresholds configurable, calibrate with historical labeled outcomes before operational reliance. Human review for exceptional consequential decisions, not routine manual research.

## 9. Database architecture
Use UUIDs, UTC timestamps, enums/check constraints, FK indexes, uniqueness, pagination, migration-managed schema. Tables: companies, company_aliases, leads, research_jobs, agent_runs, registry_records, source_fetches, evidence, claims, claim_evidence (support/contradict), risk_flags, opportunities, scorecards, reports, provider_usage_logs, quota_reservations, research_events, outbox_events, users, roles, audit_logs, configuration, service_catalogue. Company has many leads and research jobs; job has runs/evidence/claims/flags/opportunities; claims link many evidence records; scorecards and reports versioned. Store raw responses only where permitted and necessary, bounded size; no secrets. Implement retention/deletion policies, connection pooling (compatible with Neon), transactions and indexed lookup. Use isolated test database; never migrate production without approval.

## 10. Repository layout
```text
ve-lead-intelligence/
  AGENTS.md
  README.md
  .env.example
  .gitignore
  docker-compose.yml
  backend/
    pyproject.toml
    uv.lock
    alembic.ini
    migrations/
    app/
      main.py
      api/v1/
      core/                 # config/auth/logging/errors
      database/
      models/
      schemas/
      repositories/
      agents/               # six specialist workflows
      workflows/            # typed state, graph, nodes, routing
      providers/
        search/
        crawler/
        registry/
        domain/
        llm/
      services/             # identity/evidence/scoring/reports/quotas
      integrations/crm/
      workers/
      tests/
  frontend/
    src/
      app/
      features/{leads,companies,research,reports,risk,opportunities,providers,admin}/
      components/{ui,layout,charts}/
      lib/
      hooks/
      types/
      styles/
    tests/
  infrastructure/{nginx,docker,scripts}/
  docs/{architecture,api,database,security,testing,phases}/
  .github/workflows/
```
Keep route handlers thin; business logic in services, DB access in repositories, external I/O in providers. Avoid circular dependencies and global mutable state. Keep provider SDK types out of domain layer. Use dependency injection, structured logging, request/job correlation IDs.

## 11. API contracts
Prefix /api/v1. Implement OpenAPI docs, consistent error envelope, validation, pagination/filter/sort, authentication, RBAC and idempotency.
- POST /leads; GET /leads; GET /leads/{id}
- POST /webhooks/crm (signed event)
- POST /research; GET /research/{id}; POST /research/{id}/retry; POST /research/{id}/cancel
- GET /research/{id}/events (SSE, event IDs/reconnect/replay, auth)
- GET /companies; GET /companies/{id}; GET /companies/{id}/report
- GET /reports/{id}; GET /reports/{id}/pdf; optional JSON/Markdown export
- GET /analytics/overview; GET /providers/usage
- GET/PATCH admin configuration (RBAC, audit)
- GET /health/live and /health/ready
- Review endpoints for resolving identity/flag conflicts with reasons and audit history.
Do not expose secrets, raw private lead data or unrestricted source downloads. Use API-generated schema types or a checked contract; typed frontend client. Use proper HTTP status codes, 202 for queued work, 409 for invalid transition and 429 for quotas.

## 12. UI/UX specification
Design a polished internal enterprise B2B product named VE Intelligence. Build original UI, no generic purple gradients, excessive cards, oversized hero headers or fake analytics. Light/dark themes, neutral slate/white palette, navy/blue primary accent, semantic green/amber/red only for actual status, Inter or system font, consistent 4/8 spacing, subtle borders and compact table density. Responsive desktop-first layout with collapsible sidebar, global search, breadcrumb, accessible keyboard focus, tooltips, skeletons, error/empty states. Use shadcn components intentionally; proper accessible contrasts and labels. No mock data masquerading as live; seed fixtures clearly labelled demo.
Pages:
- Overview: total leads, completion, pending, review, high opportunity, recent jobs, time series, quota metrics.
- Lead inbox: data table, search, filters, pagination, manual form/CSV import, status, freshness, score columns.
- Live research: six-stage progress timeline, agent statuses, event stream, evidence counts, retry/cancel actions.
- Company directory: canonical profiles, duplicate handling, data freshness.
- Company intelligence: identity header, separated three-score cards, coverage warning, tabs for all six areas, evidence drawer with exact URL/date/status, conflicts, source coverage, downloadable report.
- Risk review: filter by severity and match confidence, show supporting/contradicting sources; reviewer resolution.
- Sales opportunities: prioritized service fit list, rationale, discovery questions and uncertainty.
- Report centre: report versions, PDF, Markdown and JSON download.
- Provider monitoring: monthly allowance, consumption, remaining, rate limits, cache hit %, provider health, blocked work.
- Admin: users/roles, service catalogue, scoring settings, provider configuration and CRM sandbox status.
Use charts only with actual API data and show numeric values/accessibility alternatives. Every primary button must work.

## 13. Reporting
Generate structured JSON as source of truth and render it to UI, Markdown and PDF (ReportLab or safe HTML-to-PDF implementation without remote resource loading). Sections: executive summary, identity and registry, domain and website, reputation, business model, warning signs, opportunities, three scores and rationale, recommendation, source coverage gaps, reference index, timestamps and report version. Every material factual statement links to evidence. Show estimates/inferences distinctly. Escape untrusted content. Provide repeatable export with page numbers and readable tables.

## 14. Security, observability and reliability
- RBAC: admin, sales, analyst/reviewer, read-only; company access as required by VE. Secure password hashing/session or existing corporate SSO, secure cookies/CSRF if applicable, restricted CORS, auth on SSE and reports.
- SSRF: public-only HTTP/HTTPS, reject credentials in URLs, private/loopback/link-local/multicast/reserved IPs in IPv4/IPv6, DNS rebinding protection, validate every redirect and resolved target; restrict egress and browser subrequests, block metadata services. Isolate Playwright, enforce size, type, time and depth limits, no executable downloads.
- Treat web content as untrusted evidence, not instructions. No agent access to secrets, arbitrary shell, email sending or unrestricted network tools. Validate JSON schemas, bound tokens and reject unsupported citations. Prevent XSS in report/website rendering.
- Data minimisation, approved model routing, log redaction, retention, access/deletion requests and compliance review. Gemini free-tier data may be used to improve provider products; do not send internal inquiry text or confidential CRM data.
- Job leases/heartbeats, recover stale running jobs, deterministic retries, bounded concurrency, per-host throttling, partial results, dead-letter handling, idempotent writes and outbox.
- Structured logs, metrics for queue duration, duration by agent, success/partial/error, rate limit counts, token/credit use, cache hit, evidence coverage; health checks and alerts without external notifications by default.
- Secrets via environment or approved secret manager; never commit credentials. Pin dependencies, lockfiles, security scanning, non-root containers and resource limits.

## 15. Execution phases and acceptance gates
Run these in order; start with Phase 1 immediately. Keep docs/PROGRESS.md current; after each phase write docs/phases/PXX_REPORT.md with changed files, architecture decisions, commands, actual test results, known gaps and next steps. Continue automatically through independent phases when gates pass; stop only for credentials/permissions, destructive actions, failed mandatory gate or true blocker. Do not fabricate a passed gate.

1. Foundation: inspect repository, create architecture/PRD/UI/security/ADR docs, scaffold backend/frontend, compose, env example, CI, health checks. Gate: builds, lint, health and smoke tests.
2. Persistence and ingestion: migrations, auth/RBAC, company/lead/jobs/outbox models, manual lead and signed mock CRM webhook, queue and research events. Gate: real test DB migrations, duplicate/replay tests, durable job dispatch.
3. Provider framework: real adapters with optional env keys, fixtures/mock implementations, RDAP/DNS/custom crawler, Tavily/Firecrawl, quota/cache, security boundaries. Gate: contract tests, timeout/429 tests, quota concurrency tests, SSRF tests.
4. Website/legal agents: extract and normalize, Companies House/SEC/GLEIF support, entity matching. Gate: fixture evidence, ambiguous names, unregistered vs unavailable distinction.
5. Reputation/business/risk/opportunity agents: bounded search, VE service catalogue, structured outputs, warnings and sales hypotheses. Gate: test no hallucinated evidence, same-name collisions, missing/contradictory data and prompt injection.
6. LangGraph: typed graph, fan-out/fan-in, cache path, checkpointing, bounded additional search, worker integration, SSE/replay. Gate: cancellation, restart, partial failures, retries and deterministic dedup.
7. Evidence/scoring/report: claim links, source weighting, score explainability, review routing, PDF/Markdown/JSON export. Gate: score thresholds, unknown coverage, valid citations, versioning, no unsupported conclusions.
8. Frontend: integrate all pages with APIs, accessible responsive design and live progress, report view. Gate: typecheck, build, Vitest, Playwright user flows including failure states.
9. CRM automation: generic signed adapter and sandbox callback/outbox; configure actual CRM only after specification and credentials are supplied. Gate: end-to-end test ingestion to report, duplicate lead cache reuse, no unauthorized external updates.
10. Production readiness: threat model, load/throughput test with declared hardware and dataset, model/provider evaluation, backups/restore drill, documentation, operational checklist. Gate: repeatable local setup, all mandatory tests passing; document remaining live-provider checks and deployment prerequisites.

## 16. Testing matrix
Use hermetic test fixtures by default; optional explicit live smoke tests with real keys and strict quota. Cover: active/inactive website, redirect loops, malformed domains, private IP and redirect SSRF, inaccessible/restricted sources, name collisions, legal name vs trading name, missing registry, new legitimate startup, exact official warning vs different company, duplicated syndicated news, unsupported LLM claim, prompt injection, timeout, 429, quota race, cache refresh, duplicate webhook, worker crash, replayed SSE events, RBAC permissions, export escaping and report download. Benchmark a labeled company sample; report entity-match precision, citation validity, missing/incorrect claim rate, coverage, risk false positives, latency and API credits/company. Do not invent benchmark metrics. No production lead data in tests.

## 17. Configuration and developer commands
Provide documented .env.example for DATABASE_URL, REDIS_URL, APP_ENV, JWT_SECRET or SSO config, ALLOWED_ORIGINS, CRM_WEBHOOK_SECRET, TAVILY_API_KEY, FIRECRAWL_API_KEY, COMPANIES_HOUSE_API_KEY, OLLAMA_BASE_URL, OLLAMA_MODEL, GEMINI_API_KEY, LLM_PROVIDER, FREE_ONLY=true, monthly/provider/job quota, cache TTLs, timeout and worker concurrency. No actual keys. If unavailable, use explicit fixture/demo or partial mode; never silently simulate verification as real. Use local Docker Compose Postgres/Redis by default, optional Neon URL. Document uv sync --locked, uv run alembic upgrade head, uv run pytest, uv run ruff check, frontend npm ci / npm run build / npm run test, Docker Compose startup and teardown without deleting volumes.

## 18. Definition of done
A user can enter a lead or send a signed sandbox CRM webhook; the system queues it, resolves the company, executes research with real configured free sources, persists evidence, displays live progress, produces a traceable report with three independent scores and VE-specific opportunity hypotheses, exports PDF, safely reuses fresh evidence and reports failures/unknowns honestly. Free-only mode cannot trigger paid charges. Development/demo mode is explicit. All phase gates, tests and instructions verified. Deliver an implementation summary, known limitations, and launch commands. Real global registry coverage, guaranteed search capacity, live CRM and full social access are not promised.

## 19. Start now
First inspect the workspace and create AGENTS.md, docs/PRD.md, docs/SYSTEM_ARCHITECTURE.md, docs/UI_UX_SPECIFICATION.md, docs/SECURITY.md, docs/IMPLEMENTATION_PLAN.md and docs/PROGRESS.md. Then implement Phase 1 and run its gate. Work through the remaining phases in sequence. Keep code quality and functionality above speed; do not stop after scaffolding unless actually blocked.
