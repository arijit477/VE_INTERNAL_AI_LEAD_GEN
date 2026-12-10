# Phase 7 · Scoring, routing, and report exports

## Delivered

- **Database migration & dependency** ([006_scorecards_reports.py](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/backend/migrations/versions/006_scorecards_reports.py), [pyproject.toml](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/backend/pyproject.toml)): Added `reportlab>=4,<5` and versioned `scorecards` and `reports` tables.
- **Deterministic scoring & routing** ([scoring.py](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/backend/app/services/scoring.py)): Implemented `compute_scorecard` (`SCORING_VERSION = "1.0.0"`) with weighted Verification Confidence, capped deduplicated Risk Score, Opportunity Score, explicit `None` scores for insufficient coverage, and `escalation` / `review` / `priority_lead` / `normal_qualification` routing.
- **Structured report & exports** ([reports.py](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/backend/app/services/reports.py)): Implemented `build_report` (`REPORT_VERSION = "1.0.0"`) enforcing citation integrity against retrieved `evidence_id`s, HTML-escaped `render_markdown`, and local `render_pdf` via ReportLab with page numbers and tables.
- **Workflow & API integration** ([evidence.py](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/backend/app/services/evidence.py), [graph.py](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/backend/app/workflows/graph.py), [routes.py](file:///C:/Users/arijitmondal/OneDrive%20-%20virtualemployee%20P%20Ltd/Projects/in-house/VE_AI_LeadGen/backend/app/routes.py)): `ResearchWorkflow._finalize` now transitions through `SCORING` and `REPORTING` and persists versioned `scorecards` and `reports`. Added `/api/v1/companies`, `/api/v1/companies/{id}`, `/api/v1/companies/{id}/report`, `/api/v1/reports/{id}`, `/api/v1/reports/{id}/markdown`, and `/api/v1/reports/{id}/pdf`.

## Acceptance

| Check | Observed result |
| --- | --- |
| Full backend integration suite (`python infrastructure/windows.py test-intake`) | 48 passed in 18.73s on disposable PostgreSQL 19 databases (`001_ingestion` through `006_scorecards_reports`) and Redis; 1 LangChain pending deprecation warning |
| Score thresholds & unknown coverage (`test_scoring_thresholds_and_unknown_coverage`) | Zero-coverage inputs returned `None` scores with `review` routing; low-risk high-opportunity returned `priority_lead`; critical FCA warning returned `escalation` |
| Citation integrity & escaping (`test_report_citation_integrity_and_escaping`) | Fabricated `evidence_id` stripped from report claims; `<script>` payloads HTML-escaped in Markdown and rendered cleanly to `%PDF-` bytes |
| Versioning & API exports (`test_report_versioning_and_export_endpoints`) | Running two jobs for one company produced report versions `1` and `2`; verified `/companies`, `/companies/{id}`, `/companies/{id}/report`, `/reports/{id}`, `/markdown`, and `/pdf` |
| Static checks | `ruff check .` passed; `mypy app tests` (strict) passed with 0 issues across 43 source files |

## Known gaps and next steps

- Phase 8 will build the VE Intelligence React/TypeScript/Tailwind frontend console and integrate all pages (Overview, Lead Inbox, Live Research, Company Directory, Company Intelligence, Risk Review, Sales Opportunities, Report Centre, Provider Monitoring, Admin) with the backend APIs.
