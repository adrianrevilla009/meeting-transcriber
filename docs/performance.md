# Rendimiento

`make bench` llena una base PostgreSQL con un año de reuniones inventadas (240 reuniones, 217.500 frases) y mide la API
petición a petición. El CI ejecuta lo mismo y falla si la mediana o el tamaño pasan de su límite (`LIMITS` en
[`bench/run.py`](../modules/transcriber/bench/run.py)).

## Antes y después (diciembre de 2026)

Mismo ordenador y mismos datos. Tiempo: mediana y percentil 95.

| Qué | Antes | Después |
|---|---|---|
| Vista en directo de una reunión de 2 h, cada 4 s | 68 / 133 ms, **536 KB** | 13 / 16 ms, **12 KB** |
| Lista de reuniones, cada pocos segundos | 15 / 42 ms, 477 KB | 15 / 46 ms, **44 KB** |
| Buscar una palabra que no está | 101 / 131 ms | **12 / 18 ms** |
| Buscar una palabra corriente | **14 / 15 ms** | 52 / 77 ms |
| Abrir una reunión de 2 h | 68 / 133 ms, 536 KB | igual |

Buscar una palabra que se dijo miles de veces tarda más que antes, y es a propósito: antes devolvía las primeras que
encontraba; ahora reúne todas para enseñar las más recientes, y también encuentra `reunion`, `reuniones` y las palabras
en otro orden.

## Qué se cambió

- La web descarga la transcripción una vez y después solo las frases nuevas (más las 50 últimas, por si dos trozos se
  guardaron a la vez).
- La lista de reuniones ya no lleva los resúmenes.
- Búsqueda con dos índices de PostgreSQL: por palabras (español, sin tildes) y por fragmentos.
- El grabador corta en una pausa en vez de a tiempo fijo, para no partir palabras entre dos trozos.
- Los trozos de la reunión que se está grabando se transcriben antes que los atrasados.

## Whisper

Es lo que más tarda y depende del ordenador, así que hay que medirlo en el tuyo:

```bash
make bench-whisper                       # el modelo que usas, con tres ajustes
make bench-whisper MODELS=small,turbo    # comparar modelos (descargados antes con make whisper-model)
```

Muestra los segundos que tarda por minuto de audio y las palabras que falla en la grabación de ejemplo. Para que la
vista en directo no se retrase, la suma de micrófono y sistema debe quedar por debajo de 60 s por minuto. Después se
ajusta en `.env`: `MT_WHISPER_MODEL`, `MT_WHISPER_BEAM_SIZE`, `MT_WHISPER_BATCH_SIZE`, `MT_WHISPER_THREADS`.
