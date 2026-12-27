#!/usr/bin/env bash
# Escribe en contracts/ el contrato OpenAPI de cada módulo y, a partir de él, los tipos de TypeScript de la web.
# `make gate` falla si no están al día: así un cambio de API siempre se ve en el PR.
set -euo pipefail
cd "$(dirname "$0")/.."

for module in transcriber privacy-shield realtime-assistant; do
  (cd "modules/$module" && uv run --quiet --extra dev python -m tests.contract.test_openapi)
done
cd modules/transcriber/web
npm run --silent contracts
