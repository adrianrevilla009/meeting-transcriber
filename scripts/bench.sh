#!/usr/bin/env bash
# Rendimiento de la API con un año de reuniones inventadas (modules/transcriber/bench/run.py).
# Sin MT_BENCH_DATABASE_URL, levanta un PostgreSQL de usar y tirar con la misma imagen que producción.
set -euo pipefail
cd "$(dirname "$0")/.."

if [ -z "${MT_BENCH_DATABASE_URL:-}" ]; then
  image=$(grep -oE 'pgvector/pgvector:[^ ]+' docker-compose.yml)
  container=$(docker run --detach --rm --publish 127.0.0.1::5432 -e POSTGRES_PASSWORD=bench "$image")
  trap 'docker stop "$container" >/dev/null' EXIT
  until docker exec "$container" pg_isready -q -h localhost -U postgres; do sleep 1; done
  port=$(docker port "$container" 5432 | head -1 | sed 's/.*://')
  export MT_BENCH_DATABASE_URL="postgresql+psycopg://postgres:bench@localhost:$port/postgres"
fi

cd modules/transcriber
uv sync --quiet --locked --extra dev
uv run --no-sync python -m bench.run --check
