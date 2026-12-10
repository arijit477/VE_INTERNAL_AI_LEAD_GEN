# Phase 5 · Reputation, business activity, risk, and opportunity agents

## Delivered

- **Database migration & settings** ([004_claims_risk_opportunities.py](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/backend/migrations/versions/004_claims_risk_opportunities.py), [settings.py](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/backend/app/settings.py)): Added `claims`, `claim_evidence`, `risk_flags`, `opportunities`, and `service_catalogue` (seeded with 11 VE services), plus `llm_provider`, `ollama_base_url`, `ollama_model`, and `gemini_api_key` settings.
- **LLM providers & prompt-injection isolation** ([providers.py](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/backend/app/providers/llm/providers.py)): Implemented `OllamaProvider`, `GeminiFreeProvider` (strictly filtering out `crm_inquiry`/`private_lead` snippets), `DisabledLLMProvider`, `sanitize_untrusted_text`, `build_extraction_prompt`, and `validate_citations`.
- **A3 Online presence & reputation** ([reputation.py](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/backend/app/agents/reputation.py)): `ReputationInvestigator` extracts company-level social profiles, excludes same-name collisions, deduplicates syndicated mentions, flags allegations separately, and records public headcount ranges with source limitations.
- **A4 Business activity & credibility** ([business.py](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/backend/app/agents/business.py)): `BusinessActivityInvestigator` classifies industries, B2B/B2C model, tech signals, geographic footprint, hiring/case-study signals, and optional LLM claims while dropping any claim lacking a valid `evidence_id`.
- **A5 Risk investigation** ([risk.py](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/backend/app/agents/risk.py)): Deterministic rule engine (`RULE_VERSION = "1.0.0"`) with severity, rule IDs, evidence IDs, remediation, and escalation only for exact-matched official warnings; treats new domains and missing social presence as informational only.
- **A6 Lead potential** ([opportunity.py](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/backend/app/agents/opportunity.py)): `OpportunityInvestigator` maps inquiry and public signals to the 11 VE services, separating explicit inquiry needs from inferred hypotheses with discovery questions and explicit uncertainty.
- **Persistence** ([evidence.py](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/backend/app/services/evidence.py)): `InvestigationService` now orchestrates all six specialist agents and persists `claims`, `claim_evidence`, `risk_flags`, `opportunities`, and `agent_runs`.

## Acceptance

| Check | Observed result |
| --- | --- |
| Full backend integration suite (`python infrastructure/windows.py test-intake`) | 42 passed in 9.06s on disposable PostgreSQL 19 databases (`001_ingestion` through `004_claims_risk_opportunities`) and Redis; 1 existing Starlette `testclient` deprecation warning |
| Reputation dedup & collisions (`test_reputation_dedup_collisions_and_allegations`) | Excluded unrelated same-name collision, collapsed syndicated duplicates to 1 independent source, extracted `50-100` headcount, and flagged allegation mention |
| Hallucination & injection (`test_llm_rejects_hallucinated_citations_and_isolates_injection`) | Escaped `</untrusted_evidence>` injection, dropped LLM claim citing fabricated `evidence_id`, and verified Gemini free-tier stripped `crm_inquiry` snippets |
| Risk & opportunity separation (`test_deterministic_risk_and_opportunity_separation`) | Verified informational-only handling for missing social/new domain, critical escalation for exact FCA warning, and explicit-need vs hypothesis separation |
| Persistence integration (`test_phase5_full_pipeline_persists_to_postgres`) | Persisted `claims`, `claim_evidence`, `risk_flags`, `opportunities`, 11 `service_catalogue` rows, and 6 `agent_runs` in PostgreSQL |
| Static checks | `ruff check .` passed; `mypy app tests` (strict) passed with 0 issues across 35 source files |

## Known gaps and next steps

- Phase 5 LLM tests used `httpx.MockTransport`; live Ollama and Gemini free-tier calls were not exercised.
- Phase 6 will implement the LangGraph typed workflow, fan-out/fan-in, cache reuse path, checkpointing, bounded supplemental search, Celery worker execution, and SSE progress/replay.
