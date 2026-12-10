# Phase 4 · Website and legal agents

## Delivered

- **Database migration** ([003_website_registry.py](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/backend/migrations/versions/003_website_registry.py)): Added `company_aliases`, `evidence`, `registry_records`, and `agent_runs` tables with constraints and indexes.
- **Settings** ([settings.py](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/backend/app/settings.py)): Added `companies_house_api_key`, `sec_user_agent`, `registry_cache_days`, and `warning_cache_days`.
- **A1 Website & Domain specialist** ([website.py](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/backend/app/agents/website.py)): Checks DNS, RDAP registration date, TLS certificate validity (via pinned IP), sitemap, and bounded key pages (`about`, `services`, `team`, `contact`, `portfolio`, `legal`). Extracts JSON-LD `Organization` schema, company names, business addresses, emails, phones, and social profiles; flags placeholder text, broken links, canonical/content-hash duplication, and name contradictions while explicitly noting that TLS, domain age, and site appearance are not proof of credibility.
- **A2 Business registration & legal specialist** ([contracts.py](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/backend/app/providers/registry/contracts.py), [providers.py](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/backend/app/providers/registry/providers.py), [legal.py](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/backend/app/agents/legal.py)): Implemented `CompaniesHouseProvider` (search, profile, public officers without home addresses/DOB), `SecEdgarProvider` (CIK/ticker lookup and submissions for SEC filers), `GleifProvider` (global LEI lookup), `FcaWarningProvider` (UK unauthorised firms list), and `RegistryRouter` with normalized outcomes (`FOUND`, `NOT_FOUND`, `AMBIGUOUS`, `UNAVAILABLE`, `UNSUPPORTED`, `RATE_LIMITED`).
- **Entity matching & persistence** ([identity.py](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/backend/app/services/identity.py), [evidence.py](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/backend/app/services/evidence.py)): Deterministic candidate scoring, ambiguity/collision detection, inactive-status and country-mismatch discrepancies, exact-name isolation for FCA warnings, and transactional persistence into `evidence`, `registry_records`, `company_aliases`, and `agent_runs`.

## Acceptance

| Check | Observed result |
| --- | --- |
| Full backend integration suite (`python infrastructure/windows.py test-intake`) | 38 passed in 7.89s on disposable PostgreSQL 19 databases (`001_ingestion` through `003_website_registry`) and Redis; 1 existing Starlette `testclient` deprecation warning |
| Website & domain extraction (`test_website_investigator_extracts_structure_and_signals`) | Verified DNS, RDAP, TLS, sitemap, JSON-LD extraction, contacts/socials, broken link, placeholder signal, and name contradiction against hermetic `httpx.MockTransport` |
| Unregistered vs unavailable vs unsupported | Missing Companies House key returned `UNAVAILABLE`; 404 returned `NOT_FOUND`; `DE` national registry returned `UNSUPPORTED` alongside supplementary GLEIF lookup |
| Ambiguous names & warning isolation (`test_ambiguous_entity_matching_and_exact_warning_isolation`) | Two similar UK companies produced `AMBIGUOUS` with no auto-merge; FCA warning for a different similarly named firm was not attached |
| Persistence integration (`test_investigation_persists_evidence_and_registry_records`) | Persisted `evidence`, `registry_records`, `company_aliases`, and `agent_runs` rows for a synthetic UK lead in PostgreSQL |
| Static checks | `ruff check .` passed; `mypy app tests` (strict) passed with 0 issues across 28 source files |

## Known gaps and next steps

- All Phase 4 tests used deterministic hermetic fixtures (`httpx.MockTransport` and stub TLS probe); live Companies House, SEC EDGAR, GLEIF, and FCA endpoints were not called without external credentials/network smoke runs.
- Phase 5 will implement the remaining specialist agents (A3 online presence/reputation, A4 business activity/credibility, A5 deterministic risk rules, A6 VE service-fit opportunities).
