# Public-source providers

The provider runner takes an existing job ID. It loads the company name, registrable domain and submitted website from PostgreSQL. It can collect source records without changing the job lifecycle. Only cached source observations are reused across leads for the same candidate company.

## Native Windows

Start the stack with `python infrastructure/windows.py`. From the repository root:

```powershell
python infrastructure/windows.py provider <job-id> dns
python infrastructure/windows.py provider <job-id> rdap
python infrastructure/windows.py provider <job-id> website
python infrastructure/windows.py test-providers
```

The first three commands make public network requests on cache misses. The test command uses fixtures and disposable databases. The other provider names are `tavily` and `firecrawl`. Python workers can call `await ProviderService(engine, settings).run(job_id, provider)`. The standalone backend entry point is `uv run python -m app.providers.service JOB_ID PROVIDER`.

Responses include an outcome, cache status and bounded source records with retrieval time. DNS uses a DNS URI. RDAP retains domain identity and the registration date when present. The local HTML crawler returns a title and excerpt. It checks robots rules, validates every resolved address, pins the connection to an approved IP, preserves TLS hostname verification, and checks redirects separately. It accepts identity-encoded HTML and imposes a 512,000-byte limit. A denied or unavailable source produces an explicit outcome.

## Hosted free accounts

Set options in the launching shell or backend/.env for Windows. Compose reads its settings from the project .env. The example configuration starts both hosted providers disabled. Enabling one requires all three of its API key, a positive monthly allowance, and a free-plan confirmation. Use an account dedicated to this application and verify its remaining free credits, disabled billing and disabled automatic upgrades before setting the confirmation. The local ledger cannot observe consumption by unrelated clients.

| Provider | Configuration | Operation |
| --- | --- | --- |
| Tavily | TAVILY_API_KEY, TAVILY_FREE_PLAN_CONFIRMED, TAVILY_MONTHLY_LIMIT | Basic search, automatic parameters disabled, up to five public snippets. One credit reserved. Returned usage reconciles the reservation. |
| Firecrawl | FIRECRAWL_API_KEY, FIRECRAWL_FREE_PLAN_CONFIRMED, FIRECRAWL_MONTHLY_LIMIT | Single-page cache-only scrape with a successful robots check. Reserve five credits for a hit. Reconcile a cache miss to one. A cached page is labeled provider-cached. |

Firecrawl's lockdown operation prevents a remote browser from following unvalidated redirects. The adapter declines URLs with query strings and rejects a returned final URL that differs from the requested page. A local website result with no content can use this fallback when configured. Access restrictions do not trigger a fallback. Pricing and endpoint semantics should be rechecked when enabling an account. [Tavily search reference](https://docs.tavily.com/documentation/api-reference/endpoint/search) · [Firecrawl scrape reference](https://docs.firecrawl.dev/api-reference/endpoint/scrape)

## Accounting and recovery

The runner checks a fresh company/source cache before making a reservation. Per-source leases prevent overlapping requests for the same cache entry. A duplicate in flight receives `busy`. Database transactions serialize reservations per provider. The ledger enforces the monthly provider allowance, a lifetime per-job cap and a monthly per-company cap using the same configured job allowance. Tavily counts credits; Firecrawl counts calls against the page cap. Unknown charges after interruption remain reserved. Release or reconcile an uncertain debit only after comparing it to the provider account.

Unmetered transient reads have one jittered retry within a total timeout. Metered requests have no automatic retry. Provider cooldowns and per-host request spacing are shared across processes. Inspect aggregate monthly usage, held credits, cache hits and rate-limit counts through the authenticated `GET /api/v1/providers/usage` endpoint.

Registry and language-model contracts are extension points. Automated research scheduling enters at the workflow phase. No model, browser automation or live CRM connection is enabled by Phase 3.
