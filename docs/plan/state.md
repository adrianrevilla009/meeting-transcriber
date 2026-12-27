# Estado

Actualizado: 2026-12-28

El plan de mejora tiene seis fases. Cada una se cierra cuando se cumple su condición de salida.

| Fase | Condición de salida | Estado |
|---|---|---|
| 1. Fiabilidad | Matar el worker o cortar la red no pierde audio, y hay tests que lo hacen | Cerrada (#1, #2, #3) |
| 2. Forma de trabajar | Un control de calidad único y obligatorio; las decisiones, escritas | Cerrada (#4, #5). Las pruebas de accesibilidad pasan a la fase 5, para no arreglar dos veces las mismas pantallas |
| 3. Arquitectura | Contratos OpenAPI, el dominio sin SQLAlchemy, las respuestas del asistente guardadas | En curso (#6) |
| 4. Rendimiento | Una tabla de antes y después, y un límite en el CI | Pendiente |
| 5. Aspecto | Claro y oscuro, móvil, y todas las páginas pasan axe | Pendiente |
| 6. Funciones nuevas | Tareas y decisiones con cita, correcciones, hablantes, búsqueda por significado | Pendiente |

## Ahora

Fase 3: el dominio ya no conoce la base de datos. Siguen los contratos OpenAPI y guardar las respuestas del asistente.

## Necesita a una persona

- Proteger `main` en GitHub (Settings, Branches): exigir el control «Listo para unir».
- Instalar la aplicación [Renovate](https://github.com/apps/renovate) en el repositorio (gratis).
- Medir velocidad y acierto de Whisper y del LLM reales en el ordenador donde se usa: el CI usa versiones falsas.
