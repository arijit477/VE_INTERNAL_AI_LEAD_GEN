FROM ghcr.io/astral-sh/uv:0.13.13 AS tools
FROM python:3.11-slim
COPY --from=tools /uv /usr/local/bin/uv
WORKDIR /srv
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY app ./app
COPY migrations ./migrations
COPY alembic.ini .
USER 65534:65534
CMD ["/srv/.venv/bin/uvicorn","app.main:app","--host","0.0.0.0","--port","8000"]
