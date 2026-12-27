# syntax=docker/dockerfile:1.7
# ---- build: dependencias exactas de uv.lock en un venv aislado ----
FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76 AS build
COPY --from=ghcr.io/astral-sh/uv:0.11.32@sha256:df4cae8f3a96d175e2e5f992e597550000edbe78fdc2594d5cd8de1a217f504c /uv /usr/local/bin/uv
ENV UV_PROJECT_ENVIRONMENT=/opt/venv UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 UV_NO_CACHE=1 UV_PYTHON_DOWNLOADS=never
WORKDIR /srv
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-install-project --extra whisper
COPY src ./src
RUN uv sync --locked --no-editable --extra whisper

# ---- runtime: solo el venv y el código, sin herramientas de build, usuario sin privilegios ----
FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76
LABEL org.opencontainers.image.title="meeting-transcriber-api" \
      org.opencontainers.image.description="API y worker de transcripción local (FastAPI + faster-whisper)" \
      org.opencontainers.image.source="https://github.com/adrianrevilla009/meeting-transcriber"
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PATH="/opt/venv/bin:$PATH"
WORKDIR /srv
RUN useradd --system --uid 10001 --no-create-home mt && mkdir -p /data && chown mt /data
COPY --from=build /opt/venv /opt/venv
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"]
CMD ["uvicorn", "transcriber.bootstrap.api:app", "--host", "0.0.0.0", "--port", "8000"]
