# CLAUDE.md: cómo se trabaja en este repositorio

Meeting Transcriber transcribe y resume reuniones **en local**, y tiene un asistente en vivo que solo habla con un LLM
externo a través de un filtro de privacidad. Tres módulos independientes (`modules/`) que se hablan por HTTP.
Quien trabaja aquí (persona o Claude) no recuerda sesiones anteriores: **la memoria es este repositorio.**

## En cada sesión

1. Lee este archivo y después [docs/plan/state.md](docs/plan/state.md): dónde estamos y qué toca.
2. Coge el siguiente paso. Si no cabe en un PR de ~400 líneas (sin contar lo generado), pártelo.
3. Al terminar, actualiza `state.md`. Nada importante puede quedarse solo en tu cabeza.

## Cada paso

1. Los contratos primero (`contracts/`, si cambia una API), luego los tests que expresan lo que debe cumplirse, luego el
   cambio más pequeño que los pasa.
2. `make gate` en verde (es lo mismo que ejecuta el CI; con `make hooks` se pasa solo antes de cada push).
3. Rama, PR con la plantilla y título tipo Conventional Commit (`feat(web): …`, `fix(shield): …`).
4. Espera a «Listo para unir», revisa el diff entero como si fuera de otro, y une con squash.
5. Una decisión que otro podría discutir dentro de seis meses se escribe como ADR en `docs/adr/`.

## Órdenes

| Orden | Qué hace |
|---|---|
| `make gate` / `make gate PART=web` | Todo el control de calidad, o solo una parte (`repo transcriber shield assistant web`) |
| `make format` | Da formato a todo el código |
| `make mutation` | Pruebas de mutación del filtro de privacidad (las pasa también el CI de cada noche) |
| `make start` | Arranca todo de verdad (Whisper, Ollama, PostgreSQL) |
| `make test-e2e-stack` | Los tres módulos en Docker con transcriptor y LLM falsos, como en el CI |

## Reglas

- **Hexagonal por módulo**: `bootstrap → adapters → application → domain`. `lint-imports` lo comprueba. Un módulo nunca
  importa código de otro. Detalle en [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
- **La transcripción original no se toca**: el LLM extrae, nunca reescribe, y cada dato extraído lleva una cita literal
  comprobada contra ella.
- **Nada personal sale sin filtrar.** Solo `privacy-shield` tiene salida a Internet y, si duda o falla, bloquea.
- **No se pierde audio**: todo trabajo es repetible (idempotente) y se recupera si el proceso muere.
- El esquema de la base de datos cambia solo con una migración de Alembic que conserva los datos.
- Los tests no se saltan, desactivan ni debilitan para ponerse en verde: se arregla la causa.
- El código, los comentarios, la documentación y la interfaz están en español; los nombres del código y los títulos
  de los tests, en inglés.
- El repositorio es **público**: ni secretos, ni grabaciones, ni transcripciones reales.
- Las versiones van fijadas (`uv.lock`, `package-lock.json`, digests). Las sube Renovate, en su propio PR.

## Antes de hacer esto, pregunta

Borrar o transformar datos existentes, contratar o usar algo de pago, enviar audio o texto a un servicio nuevo, relajar
un control de calidad o de privacidad, y cambiar una decisión escrita en un ADR.
