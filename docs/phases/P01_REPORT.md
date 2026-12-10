# Phase 1 foundation

## Implementation

Backend settings, lifecycle and real dependency probes live in backend/app/main.py. The React status console and checked health contract are in frontend/src. Both dependency trees have lockfiles. The Compose file provisions a private PostgreSQL database and Redis, a non-root API and a loopback Nginx gateway. CI contains the build and full-stack smoke commands. Design, security and execution records are in docs.

## Local results

| Check | Observed result |
| --- | --- |
| uv sync | Resolved 53 packages on Python 3.11 |
| pytest -q | 4 passed, one upstream test-client deprecation warning |
| ruff check and mypy app tests | Passed |
| npm run build | TypeScript and Vite succeeded |
| npm test and npm run lint | 2 tests passed and ESLint exited successfully |
| HTTP through local Vite | Home, React module and API documentation returned 200 |
| Uvicorn liveness | 200 |
| Readiness through Vite | 503 with both dependencies unavailable |
| docker compose up --build --wait | Blocked. Docker and WSL absent locally |

An initial direct probe exposed a PostgreSQL authentication error that escaped the readiness handler. The handler now covers driver errors. Repeating the real request returned the intended degraded response.

## Windows follow-up

Running `python infrastructure/windows.py` started an isolated PostgreSQL 19 cluster, portable password-protected Redis and the API on loopback. The native endpoint returned HTTP 200 with database and queue both true. This passes the local foundation gate. The Compose/Nginx packaging check is still pending on a container-capable runner.
