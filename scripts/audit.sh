#!/usr/bin/env bash
# Busca vulnerabilidades conocidas en las versiones exactas que se instalan (uv.lock y package-lock.json).
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1

# renovate: datasource=pypi depName=pip-audit
PIP_AUDIT=2.10.1

status=0
for module in modules/transcriber modules/privacy-shield modules/realtime-assistant; do
  echo "── $module"
  # El modelo de spaCy no está en PyPI: no hay avisos que consultar.
  uv export --quiet --locked --project "$module" --all-extras --no-emit-project --no-emit-package es-core-news-md \
    --format requirements-txt --output-file /tmp/requirements.txt >/dev/null || status=1
  uvx --quiet "pip-audit==$PIP_AUDIT" --require-hashes --disable-pip -r /tmp/requirements.txt || status=1
done
echo "── modules/transcriber/web"
(cd modules/transcriber/web && npm audit) || status=1
exit $status
