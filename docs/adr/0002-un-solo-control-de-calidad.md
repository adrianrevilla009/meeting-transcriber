# 0002. Un solo control de calidad, igual en local y en el CI

- Estado: aceptada
- Fecha: 2026-12-27

## Contexto

Las comprobaciones estaban escritas dos veces (Makefile y CI) y no coincidían; el formato era solo informativo, las
versiones de Python no estaban fijadas y `main` llevaba cinco ejecuciones seguidas en rojo sin que nada lo impidiera.

## Decisión

- `scripts/gate.sh` es la única definición. Lo llaman `make gate`, el hook de pre-push y el CI.
- Cobertura mínima: 90 % en cada módulo de Python (líneas y ramas) y 85 % de líneas en la web.
- Versiones exactas: `uv.lock`, `package-lock.json`, imágenes por digest y acciones de GitHub por commit. Renovate
  propone las subidas en su propio PR.
- Un job final, «Listo para unir», resume todo; es el único que exige la protección de `main`.
- Lo lento o lo que cambia sin que cambie el código (mutación, avisos de seguridad) va al CI de cada noche.

## Alternativas descartadas

- **pre-commit o lefthook**: una herramienta más que instalar para lo que hace un script de tres líneas.
- **Bloquear un PR por un aviso de seguridad nuevo**: pararía cambios que no tienen que ver; avisa la ejecución nocturna.

## Consecuencias

Si pasa en local, pasa en el CI (salvo Docker y extremo a extremo, que necesitan más máquina). Añadir una comprobación
es cambiar un solo archivo.
