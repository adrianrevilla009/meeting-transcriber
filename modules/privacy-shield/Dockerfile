# syntax=docker/dockerfile:1.7
# ---- build: dependencias exactas de uv.lock en un venv aislado ----
FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76 AS build
COPY --from=ghcr.io/astral-sh/uv:0.11.32@sha256:df4cae8f3a96d175e2e5f992e597550000edbe78fdc2594d5cd8de1a217f504c /uv /usr/local/bin/uv
ENV UV_PROJECT_ENVIRONMENT=/opt/venv UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 UV_NO_CACHE=1 UV_PYTHON_DOWNLOADS=never
WORKDIR /srv
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-install-project --extra ner
COPY src ./src
RUN uv sync --locked --no-editable --extra ner

# ---- runtime: solo el venv y la configuración, usuario sin privilegios ----
FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76
LABEL org.opencontainers.image.title="privacy-shield" \
      org.opencontainers.image.description="Proxy de ofuscacion de datos personales para LLMs externos" \
      org.opencontainers.image.source="https://github.com/adrianrevilla009/meeting-transcriber"
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PATH="/opt/venv/bin:$PATH"
WORKDIR /app
RUN useradd --system --uid 10001 --no-create-home shield && mkdir -p /data && chown shield /data
COPY --from=build /opt/venv /opt/venv
COPY --chown=shield config ./config
ENV ANON_AUDIT_PATH=/data/audit.jsonl ANON_VAULT_SQLITE_PATH=/data/vault.sqlite3
USER 10001
EXPOSE 8100
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
  CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8100/health', timeout=4).status == 200 else 1)"]
CMD ["uvicorn", "--factory", "privacy_shield.bootstrap.api:create", "--host", "0.0.0.0", "--port", "8100"]
