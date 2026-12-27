#!/usr/bin/env bash
# Control de calidad único: lo ejecutan igual `make gate`, el hook de pre-push y el CI (.github/workflows/ci.yml).
#   scripts/gate.sh                      -> todo, en paralelo
#   scripts/gate.sh shield web           -> solo esas partes (repo, transcriber, shield, assistant, web)
# Los tests con PostgreSQL se añaden si MT_TEST_DATABASE_URL apunta a un servidor (en el CI, siempre).
# shellcheck disable=SC2329  # las funciones gate_* se llaman por su nombre
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1

# Herramientas del repositorio, con versión fija (las actualiza Renovate).
# renovate: datasource=pypi depName=actionlint-py
ACTIONLINT=1.7.12.25
# renovate: datasource=pypi depName=shellcheck-py
SHELLCHECK=0.12.0.1
# renovate: datasource=pypi depName=zizmor
ZIZMOR=1.33.1

failed=()
step() { # step "nombre" comando...  Sigue tras un fallo, para verlos todos de una vez.
  local name=$1
  shift
  echo "── $name"
  "$@" || failed+=("$name")
}

finish() {
  if [ ${#failed[@]} -gt 0 ]; then
    printf 'FALLO: %s\n' "${failed[@]}"
    [ -n "${GITHUB_ACTIONS:-}" ] && printf '::error::Fallo en: %s\n' "${failed[@]}"
    exit 1
  fi
  exit 0
}

python_module() { # python_module <carpeta> <extras de uv...>
  cd "modules/$1" || exit 1
  shift
  uv sync --quiet --locked "$@" || { echo "FALLO: uv sync (¿uv.lock al día? -> uv lock)"; exit 1; }
  step "ruff check" uv run --no-sync ruff check --output-format=concise .
  step "ruff format" uv run --no-sync ruff format --check .
  step "mypy" uv run --no-sync mypy
  step "arquitectura (import-linter)" uv run --no-sync lint-imports
  step "bandit" uv run --no-sync bandit -q -r src -c pyproject.toml
}

gate_shield() {
  python_module privacy-shield --extra dev --extra ner
  step "tests y cobertura" uv run --no-sync pytest -q --cov
  finish
}

gate_assistant() {
  python_module realtime-assistant --extra dev
  step "tests y cobertura" uv run --no-sync pytest -q --cov
  finish
}

gate_transcriber() {
  python_module transcriber --extra dev
  step "tests y cobertura (SQLite)" env -u MT_TEST_DATABASE_URL uv run --no-sync pytest -q --cov
  if [ -n "${MT_TEST_DATABASE_URL:-}" ]; then
    step "tests (PostgreSQL)" uv run --no-sync pytest -q
  else
    echo "── tests (PostgreSQL): omitidos, sin MT_TEST_DATABASE_URL (el CI sí los ejecuta)"
  fi
  finish
}

gate_web() {
  cd modules/transcriber/web || exit 1
  if [ package-lock.json -nt node_modules/.package-lock.json ]; then
    npm ci --no-audit --no-fund || exit 1
  fi
  step "tipos al día con contracts/" npm run --silent contracts:check
  step "eslint" npm run --silent lint
  step "prettier" npm run --silent format:check
  step "build (con tipos)" npm run --silent build
  step "tests y cobertura" npm run --silent test:coverage
  finish
}

gate_repo() {
  step "actionlint" uvx --quiet --from "actionlint-py==$ACTIONLINT" --with "shellcheck-py==$SHELLCHECK" actionlint
  step "zizmor (seguridad de los workflows)" uvx --quiet "zizmor==$ZIZMOR" --offline --quiet .github/workflows
  step "shellcheck" uvx --quiet --from "shellcheck-py==$SHELLCHECK" shellcheck scripts/*.sh .githooks/*
  finish
}

all=(repo transcriber shield assistant web)
parts=("$@")
[ ${#parts[@]} -eq 0 ] && parts=("${all[@]}")
for part in "${parts[@]}"; do
  declare -F "gate_$part" >/dev/null || { echo "Parte desconocida: $part (hay: ${all[*]})"; exit 2; }
done

# Una sola parte: salida directa.
[ ${#parts[@]} -eq 1 ] && "gate_${parts[0]}"

# Varias: en paralelo, y solo se enseña la salida de las que fallan.
logs=$(mktemp -d)
trap 'rm -rf "$logs"' EXIT
declare -A pids
for part in "${parts[@]}"; do
  ("gate_$part") >"$logs/$part" 2>&1 &
  pids[$part]=$!
done
status=0
for part in "${parts[@]}"; do
  if wait "${pids[$part]}"; then
    echo "✓ $part"
  else
    status=1
    echo "✗ $part"
    sed 's/^/    /' "$logs/$part"
  fi
done
exit $status
