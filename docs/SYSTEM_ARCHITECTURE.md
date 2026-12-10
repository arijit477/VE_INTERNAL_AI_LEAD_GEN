# System architecture
React calls versioned FastAPI routes through the same-origin reverse proxy. PostgreSQL owns lead, evidence, report and lifecycle state. The planned outbox bridges database commits and Celery delivery via Redis. Research workers execute bounded LangGraph stages. Company evidence can be reused until expiry. Each inquiry receives a fresh opportunity assessment.

## Decision record
Use a modular monolith so ingestion and the outbox share one database transaction. Run worker and API separately to isolate slow provider requests. Keep the frontend independent of provider schemas.
