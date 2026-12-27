# 0005. El núcleo habla con repositorios, no con sesiones de base de datos

- Estado: aceptada (sustituye el compromiso anterior de permitir SQLAlchemy en el dominio)
- Fecha: 2026-12-28

## Contexto

Las entidades eran modelos de SQLAlchemy y los casos de uso recibían una `Session`. Los arriendos (ADR 0003) mezclaron
consultas, transacciones y reglas en la misma función: era fácil dejar una transacción abierta mientras el LLM pensaba, y
difícil saber qué era una regla y qué era un detalle de PostgreSQL.

## Decisión

- El dominio son `dataclass` inmutables.
- Dos puertos: `MeetingRepository` (reuniones y transcripción) y `JobQueue` (arriendos). **Cada método es una operación
  completa**, con su transacción; ninguna queda abierta entre llamadas.
- `lint-imports` prohíbe `sqlalchemy` y `alembic` en `domain` y `application`.
- Los errores del dominio (`MeetingNotFound`, `NotAllowedNow`) los convierte la API en `application/problem+json`.

## Alternativas descartadas

- **Unidad de trabajo explícita**: ningún caso de uso necesita hoy dos repositorios en la misma transacción.
- **Dejarlo como estaba**: cada función nueva (correcciones, tareas, búsqueda por significado) lo habría complicado más.

## Consecuencias

Un poco más de código de conversión. A cambio, las reglas se leen sin saber SQL y las consultas se pueden optimizar en un
solo sitio.
