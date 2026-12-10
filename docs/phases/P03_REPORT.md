# Phase 3 · Provider framework

## Delivered

Added the provider contracts, domain and website adapters, two optional hosted adapters, public HTTP transport, shared cache, credit reservations and usage endpoint in backend/app/providers and backend/app/routes.py. Migration 002_providers creates the cache, accounting, health and throttling tables. The native launcher exposes a provider command and acceptance-test command. Backend dependencies, the environment example, optional Compose configuration and operating instructions have been updated.

An operator can run one provider against an existing job. Provider input is loaded from company fields. The result carries its source and retrieval time. PostgreSQL owns cross-process quotas and cache leases. Uncertain charges remain held. Hosted operations start disabled. Firecrawl uses its cache-only operation to keep remote scraping from following unchecked targets.

## Acceptance

| Check | Observed result |
| --- | --- |
| Full native backend suite | 33 passed on the isolated Windows PostgreSQL/Redis stack; one existing test-client deprecation warning |
| Provider contract tests | HTML, RDAP, DNS, Tavily basic search and Firecrawl cache-only contracts exercised against deterministic fixtures |
| HTTP and DNS boundaries | Private and mixed addresses, changed DNS answers, private redirect, blocked robots paths, redirect loop, restricted status, non-HTML and oversized responses handled |
| Metered failures | Simulated timeout and HTTP 429 retained uncertain reservations. The subsequent call observed the cooldown |
| Reconciliation | Firecrawl fixture cache miss consumed one credit and released four |
| Concurrent quota | With a two-credit global monthly cap, two of six requests completed and four were quota-blocked |
| Freshness and deduplication | Fresh reuse caused no extra call; expired entry was refreshed once across concurrent callers after remaining budget was available |
| Static checks | Ruff passed. Strict mypy passed on app and tests |
| Native startup and CLI | The migrated API returned ready with PostgreSQL and Redis available. The usage endpoint returned 401 without a token. Running Tavily for the existing synthetic job with a zero allowance returned disabled and no sources |

The Phase 3 gate was exercised without external provider credits. Hosted account credentials, available credits and live result quality were outside this run. The Compose packaging was updated but not executed on this Windows host. Phase 4 implements website and registry specialists and entity matching. See the [provider guide](../PROVIDERS.md) for commands and limitations.
