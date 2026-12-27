# 0003. La cola de trabajos vive en PostgreSQL, con arriendos

- Estado: aceptada
- Fecha: 2026-12-27

## Contexto

El worker cogía un trozo de audio, lo marcaba «en curso» y, si moría, el trozo se quedaba así para siempre. Además,
resumir una reunión larga paraba la transcripción de la siguiente durante minutos.

## Decisión

- Coger un trabajo es **arrendarlo**: se guarda quién lo tiene y hasta cuándo, y se renueva mientras se trabaja. Si nadie
  renueva, cualquiera puede cogerlo.
- Solo quien conserva el arriendo puede guardar el resultado: un worker que revive tarde no duplica nada.
- Tras `MT_MAX_ATTEMPTS` fallos el trozo queda en error y se puede reintentar desde la web.
- Transcribir y resumir son dos bucles independientes en el mismo proceso.
- Subir un trozo es idempotente: la misma pieza (reunión, origen, número) se guarda una vez.

## Alternativas descartadas

- **Redis, RabbitMQ o Kafka**: otro servicio que arrancar, vigilar y respaldar para dos trabajos a la vez.
- **Mantener abierta la transacción mientras se transcribe**: bloquea filas durante minutos y no distingue «lento» de «muerto».

## Consecuencias

Se puede matar el worker en cualquier momento sin perder ni duplicar nada (hay tests que lo hacen). Un trabajo
interrumpido tarda hasta `MT_WORKER_LEASE_SECONDS` en retomarse.
