# Decisiones de arquitectura (ADR)

Una página por decisión: qué problema había, qué se decidió, qué se descartó y qué consecuencias tiene. No se reescriben:
si una cambia, se crea otra que la sustituye y se enlazan. Plantilla: [0000](0000-plantilla.md).

| Nº | Decisión | Estado |
|---|---|---|
| [0001](0001-monolito-modular-en-docker-compose.md) | Tres módulos por HTTP y Docker Compose, no microservicios en Kubernetes | Aceptada |
| [0002](0002-un-solo-control-de-calidad.md) | Un solo control de calidad, igual en local y en el CI | Aceptada |
| [0003](0003-trabajos-con-arriendo-en-postgresql.md) | La cola de trabajos vive en PostgreSQL, con arriendos | Aceptada |
| [0004](0004-grabacion-en-el-navegador.md) | El audio espera en el navegador hasta que el servidor lo confirma | Aceptada |
| [0005](0005-repositorios-en-lugar-de-sesiones.md) | El núcleo habla con repositorios, no con sesiones de base de datos | Aceptada |
| [0006](0006-las-respuestas-del-asistente-viven-con-la-reunion.md) | Las respuestas del asistente viven con la reunión, en el módulo 1 | Aceptada |
| [0007](0007-corregir-sin-perder-el-original.md) | Corregir la transcripción sin perder el original, y nada extraído sin cita | Aceptada |
| [0008](0008-distinguir-voces-en-local.md) | Distinguir quién habla en local, trozo a trozo | Aceptada |
| [0009](0009-buscar-por-significado.md) | Buscar por significado con Ollama y pgvector, sin índice | Aceptada |

Las decisiones de detalle de privacy-shield, anteriores a este registro, están en
[modules/privacy-shield/DECISIONS.md](../../modules/privacy-shield/DECISIONS.md).
