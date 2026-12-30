# Estado

Actualizado: 2026-12-29

El plan de mejora tiene seis fases. Cada una se cierra cuando se cumple su condición de salida.

| Fase | Condición de salida | Estado |
|---|---|---|
| 1. Fiabilidad | Matar el worker o cortar la red no pierde audio, y hay tests que lo hacen | Cerrada (#1, #2, #3) |
| 2. Forma de trabajar | Un control de calidad único y obligatorio; las decisiones, escritas | Cerrada (#4, #5). Las pruebas de accesibilidad pasan a la fase 5, para no arreglar dos veces las mismas pantallas |
| 3. Arquitectura | Contratos OpenAPI, el dominio sin SQLAlchemy, las respuestas del asistente guardadas | Cerrada (#6, #7, #8) |
| 4. Rendimiento | Una tabla de antes y después, y un límite en el CI | Cerrada (#9): [resultados](../performance.md) |
| 5. Aspecto | Claro y oscuro, móvil, y todas las páginas pasan axe | Cerrada (#10) |
| 6. Funciones nuevas | Tareas y decisiones con cita, correcciones, hablantes, búsqueda por significado | Cerrada (#11, #12, #13) |

## Ahora

El plan está terminado. Lo nuevo: que la respuesta del asistente llegue en unos **2 segundos** desde que acaba la
pregunta, para poder usarla en una entrevista. Diseño acordado: primero respuestas preparadas, buscadas en el ordenador y
sin LLM; si ninguna encaja, Claude, con el texto filtrado y lo que venga al caso del CV.

1. **Medir** las formas de responder en el portátil donde se usa: `make bench-answers`. Hecho; falta ejecutarlo.
2. Medir en el portátil una transcripción más rápida (`make bench-parakeet`, listo) y el corte al detectar una pausa, en
   lugar de trozos de 12 s.
3. Construir el camino rápido con lo que gane.

Visto de paso, por confirmar con una llamada real: el asistente envía `temperature` a `claude-sonnet-5-5`, que según la
documentación de Anthropic la rechaza con un error 400.

## Necesita a una persona

- Ejecutar `make bench-answers` en el portátil (con la sesión de Claude Code iniciada y Ollama en marcha) y elegir.
- Proteger `main` en GitHub (Settings, Branches): exigir el control «Listo para unir».
- Instalar la aplicación [Renovate](https://github.com/apps/renovate) en el repositorio (gratis).
- Medir Whisper en el ordenador donde se usa (`make bench-whisper MODELS=small,turbo`) y elegir modelo: el CI usa uno falso.
- Ejecutar `make models` para bajar los modelos de voces y de búsqueda por significado, y probar las dos cosas con
  reuniones reales en español.
- Medir con `make latency` cuánto tarda la respuesta del asistente con los modelos de verdad: el CI usa falsos.
