# Security architecture & threat model

## Trust boundaries

1. **Loopback & internal network**: Bind development services to loopback (`127.0.0.1`). Keep PostgreSQL and Redis on the internal Compose network behind the Nginx gateway.
2. **Authentication & RBAC**: Personal access tokens (32 random bytes, SHA-256 hashed in `users.token_hash`) protect all `/api/v1/*` business, report, SSE, and admin endpoints. Roles (`admin`, `analyst`, `sales`, `read-only`) enforce least privilege (`read-only` cannot submit leads, retry/cancel jobs, or resolve risk flags; `admin`/`analyst` required for `/admin/overview` and `/crm/outbox`).
3. **CRM webhook & callback integrity**: Inbound `POST /api/v1/webhooks/crm` validates a 5-minute timestamp window, unique `X-CRM-Event-Id` replay receipt, and HMAC-SHA256 signature. Outbound `crm_outbox` defaults to `crm_sandbox_mode=true`, holding payloads or restricting delivery to loopback hosts (`127.0.0.1,localhost`).
4. **Public-only egress (SSRF)**: `PublicHTTP` rejects credentials in URLs, non-80/443 ports, private/loopback/link-local/multicast/reserved IPv4/IPv6 addresses (including IPv4-mapped/6to4/Teredo/NAT64), validates every redirect hop and DNS resolution, pins connections to the validated IP, preserves TLS SNI verification, enforces `robots.txt`, per-host throttling, and a 512 KB response limit.
5. **Untrusted web content & LLM isolation**: Web/search text is escaped (`sanitize_untrusted_text`) and wrapped in `<untrusted_evidence>` delimiters. LLM-extracted claims without valid DB `evidence_id`s are rejected. `GeminiFreeProvider` strips `crm_inquiry` and `private_lead` snippets so confidential CRM/inquiry text is never sent to external free-tier APIs.
6. **Quota & free-only guardrails**: `FREE_ONLY=true` is enforced at settings validation. Hosted providers require explicit API key, positive monthly limit, and `*_FREE_PLAN_CONFIRMED=true`. Atomic PostgreSQL `quota_reservations` prevent concurrent budget overruns.

## STRIDE threat matrix

| Threat | Asset / Vector | Mitigation in codebase |
| --- | --- | --- |
| Spoofing | API / CRM webhook | Bearer token hash lookup (`access.py`), HMAC-SHA256 + timestamp window + event ID (`routes.py`) |
| Tampering | Report exports / SQL | Parameterized SQLAlchemy `text(...)`, `html.escape` in Markdown/PDF (`reports.py`), Pydantic v2 strict schemas |
| Repudiation | Job lifecycle / risk review | Immutable `research_events` timeline, `agent_runs`, versioned `scorecards`/`reports`, `crm_outbox` |
| Information Disclosure | Private IPs / secrets / CRM data | `PublicHTTP` SSRF IP/redirect checks (`network.py`), `SecretStr` settings, Gemini public-only filter (`llm/providers.py`) |
| Denial of Service | Crawl loops / quota races | Bounded page limits (`MAX_SUBPAGES=6`), 512 KB cap, 10s timeout, `supplemental_passes<=1`, PostgreSQL `FOR UPDATE` quota locks |
| Elevation of Privilege | `read-only` / prompt injection | Route-level RBAC checks (`routes.py`), `validate_citations` & tag escaping (`llm/providers.py`) |
