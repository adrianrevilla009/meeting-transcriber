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

## Del audio a la respuesta

Desde que el navegador envía un trozo hasta que se ve la respuesta del asistente. El CI recorre el camino completo en
Docker ([`e2e/latency.py`](../e2e/latency.py)) y falla si la mediana pasa de su límite. **El transcriptor y el LLM son
falsos y contestan al instante**: estos números son lo que añade el sistema, casi todo esperar a que el worker (cada 2 s)
y el asistente (cada 1,5 s) vuelvan a mirar.

| Segundos desde el envío | Mediana | La más lenta | Límite de la mediana |
|---|---:|---:|---:|
| El servidor confirma el audio | 0,02 | 0,02 | 0,3 |
| Aparece el texto | 1,21 | 2,06 | 2,0 |
| Se detecta la pregunta | 2,00 | 2,98 | 3,5 |
| Empieza la respuesta | 2,02 | 2,99 | 4,0 |
| Termina la respuesta | 2,02 | 3,00 | 4,0 |

Al tiempo real hay que sumarle Whisper, el clasificador y el LLM, que dependen del ordenador, y hasta 12 s mientras se
llena el trozo. Con el asistente en marcha (`make assistant-up`), mídelo en el tuyo:

```bash
make latency                    # con una pregunta grabada de ejemplo
make latency AUDIO=mi-voz.wav   # con tu voz: el audio tiene que contener una pregunta
```

La pregunta de ejemplo es voz sintética (Piper, `es_ES-davefx-medium`, datos CC0).

## Whisper

Es lo que más tarda y depende del ordenador, así que hay que medirlo en el tuyo:

```bash
make bench-whisper                       # el modelo que usas, con tres ajustes
make bench-whisper MODELS=small,turbo    # comparar modelos (descargados antes con make whisper-model)
```

Muestra los segundos que tarda por minuto de audio y las palabras que falla en la grabación de ejemplo. Para que la
vista en directo no se retrase, la suma de micrófono y sistema debe quedar por debajo de 60 s por minuto. Después se
ajusta en `.env`: `MT_WHISPER_MODEL`, `MT_WHISPER_BEAM_SIZE`, `MT_WHISPER_BATCH_SIZE`, `MT_WHISPER_THREADS`.

### Parakeet, para la vista en directo

`make bench-parakeet` mide un transcriptor local más rápido (NVIDIA Parakeet v3, CC-BY 4.0). Todavía no lo usa la
aplicación. En un servidor de 4 núcleos sin GPU, con Whisper `small` ejecutado también en sherpa-onnx (int8):

| | Pregunta de 8 s | 15 s de voz | Palabras falladas |
|---|---:|---:|---:|
| Whisper small | 2,72 s | 5,89 s | 2 % |
| Parakeet v3 | 0,56 s | 0,76 s | 5 % |

Es una sola voz sintética, y uno de los fallos de cada uno es escribir «15» por «quince»: antes de elegir hay que
probarlo con voces reales.
