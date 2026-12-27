#!/usr/bin/env bash
# Pruebas de mutación del filtro de privacidad: cambia el código a propósito (un `<` por `<=`, un `continue` por un
# `break`...) y comprueba que algún test lo nota. Falla si se escapa más de lo permitido. Tarda ~1 minuto.
set -euo pipefail
cd "$(dirname "$0")/../modules/privacy-shield"

# renovate: datasource=pypi depName=mutmut
MUTMUT=3.10.0
MINIMUM=93 # % de cambios detectados. Los que quedan son equivalentes (no cambian el resultado).

uv sync --quiet --locked --extra dev --extra ner
rm -rf mutants
uv run --no-sync --with "mutmut==$MUTMUT" mutmut run >mutants.log 2>&1 || { tail -c 3000 mutants.log; exit 1; }
results=$(uv run --no-sync --with "mutmut==$MUTMUT" mutmut results --all true)
total=$(grep -cE ': (killed|survived|timeout|suspicious|no tests)$' <<<"$results")
missed=$(grep -cE ': (survived|suspicious|no tests)$' <<<"$results" || true)
score=$(((total - missed) * 100 / total))
grep -E ': (survived|suspicious|no tests)$' <<<"$results" || true
echo "Detectados: $score% ($((total - missed)) de $total). Mínimo: $MINIMUM%."
[ "$score" -ge "$MINIMUM" ]
