# Meeting Transcriber

Transcripción local y privada de reuniones. Whisper y el LLM (Ollama) corren en tu ordenador y nada sale de él, salvo que
actives el asistente en vivo con un LLM externo: entonces todo pasa antes por un filtro de privacidad.

- **Graba desde el navegador**, tu micrófono y el audio del ordenador, y sigue la transcripción en directo.
- **Distingue quién habla** y deja ponerle nombre a cada voz.
- **Resume** la reunión y saca **tareas, decisiones y fechas**, cada una con la frase exacta que la respalda.
- **Busca** en todas las reuniones por palabras o por significado, aunque se dijera de otra manera.
- **Corrige** una frase sin perder lo que escribió Whisper.
- **Sugiere respuestas en vivo** a las preguntas que te hacen (opcional).

## Estructura del repositorio
Monorepo modular: cada módulo es un proyecto independiente (su propio `pyproject.toml`, Dockerfile y tests)
con la misma arquitectura hexagonal. Ver [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
```
modules/
  transcriber/          Módulo 1 (este README): transcripción y resumen offline de reuniones
    src/transcriber/      domain · application · adapters (inbound/outbound) · bootstrap
    web/  agent/  scripts/  tests/
  privacy-shield/       Módulo 2: proxy de ofuscación para datos que salen al exterior (ver su README)
  realtime-assistant/   Módulo 3: asistente en vivo (detecta preguntas y sugiere respuestas vía privacy-shield)
docs/                   Arquitectura, decisiones (ADR) y estado del plan
docker-compose.yml, Makefile, .env   Orquestación común
```

## Arquitectura
```
[Windows] capture_agent.py ──HTTP──▶ api (FastAPI) ──▶ Postgres (datos + cola SKIP LOCKED)
                                                         ▲
                                   worker ── faster-whisper ──▶ segmentos (el texto original se conserva siempre)
                                      └──── Ollama ──▶ resumen, tareas con su cita, y vectores para buscar por significado
                                                         └──▶ exports/meeting_N.md
```
Principios de fiabilidad:
- La transcripción cruda es la fuente de verdad; el LLM **solo extrae**, nunca reescribe.
- Cada elemento extraído lleva una cita literal que se comprueba contra los segmentos; si no aparece, se descarta.
- Segmentos de baja confianza se marcan `[?]` en el `.md`.
- El audio se borra al transcribir (`MT_AUDIO_RETENTION_DAYS=0`) o tras N días.

## Arranque (Docker, en WSL o servidor)
```bash
cp .env.example .env            # edita contraseñas, token y glosario
docker compose --profile setup run --rm models        # descarga Whisper y los modelos de voces (una vez, con red)
docker compose --profile setup run --rm ollama-pull   # descarga el LLM y el modelo de búsqueda (una vez, con red)
docker compose up -d --build    # api + worker + db + ollama (red backend sin Internet)
curl http://127.0.0.1:8000/health
```
En CPU de 16 GB: `MT_WHISPER_MODEL=small` (o `medium`) y `MT_OLLAMA_MODEL=qwen2.5:7b`. El análisis tardará minutos por reunión.

## Frontal web (recomendado)
```bash
make start      # descarga modelos si faltan, construye y arranca todo
make open       # abre http://127.0.0.1:3000 (token: MT_API_TOKEN de .env)
```
Desde el navegador puedes grabar (micrófono + audio del sistema, sin instalar nada), seguir el progreso
de la transcripción, leer el resumen y las tareas, corregir frases, poner nombre a las voces y buscar en todas las
reuniones. Al grabar, elige **Toda la pantalla** y marca **Compartir audio del sistema**.
Desarrollo del frontal con recarga en caliente: `make web-dev` (http://localhost:5173).

## Captura (Windows, alternativa por línea de comandos)
```powershell
pip install PyAudioWPatch numpy soundfile requests
python modules/transcriber/agent/capture_agent.py --token TU_TOKEN --title "Kickoff" --project pagos
# Ctrl+C para terminar → el worker transcribe, analiza y exporta
```
Graba tu micro (`mic`, aparece como "Yo") y el audio del sistema (`system`, "Otros") por separado.

## Uso
| Endpoint | Para qué |
|---|---|
| `GET /meetings/{id}/transcript` (`?format=json`) | Resumen + transcripción en `.md` |
| `GET /meetings/{id}/items` | Tareas, decisiones y fechas, con su cita |
| `GET /search?q=texto` | Búsqueda por palabras en todas las transcripciones |
| `GET /search/meaning?q=texto` | Búsqueda por significado |
| `POST /meetings/{id}/analyze` | Reanalizar (p. ej. tras cambiar de modelo) |
| `POST /meetings/{id}/retry` | Reintentar los trozos cuya transcripción falló |
| `DELETE /meetings/{id}` | Borrar todo rastro de una reunión |

La lista completa está en [contracts/transcriber.openapi.json](contracts/transcriber.openapi.json).
Todo requiere `Authorization: Bearer <MT_API_TOKEN>` salvo `/health`. Cada petición queda en `audit_log`.

## Mejorar la calidad (Whisper y resumen)
Todo se controla con variables `MT_*` en `.env`; tras cambiarlas, `make up` (o `docker compose up -d`) y,
si cambias el modelo, descárgalo (`make models`). De más a menos impacto:

| Qué falla | Palanca | Variable | Coste |
|---|---|---|---|
| Nombres propios, siglas o jerga mal escritos | Glosario: va a Whisper (`initial_prompt`) y al LLM, que corrige los términos deformados | `MT_GLOSSARY="Zoltrabek, ProyectoX"` | Ninguno |
| Transcripción con muchos errores | Modelo Whisper mayor: `small` → `medium` (`large-v3` solo con GPU) | `MT_WHISPER_MODEL` | ~3× más lento en CPU |
| Errores puntuales de palabras | Búsqueda en haz más amplia (por defecto 5; 1 = voraz) | `MT_WHISPER_BEAM_SIZE` | Algo más lento |
| Resumen que omite o inventa | LLM mayor: `qwen2.5:7b` → `qwen2.5:14b` (`make llm-model` tras cambiarlo) | `MT_OLLAMA_MODEL` | Más RAM y tiempo |
| Resumen que se corta o pierde el inicio | Contexto del LLM (el de Ollama por defecto recorta) | `MT_OLLAMA_NUM_CTX` (8192) | Más RAM |
| Resumen con poco detalle en reuniones largas | Trozos de transcripción más grandes (menos fusiones) | `MT_ANALYSIS_WINDOW_CHARS` (6000) | Un 7b pierde detalle si son muy grandes |

Aplicado ya por defecto: `beam_size=5`, VAD, glosario también en el LLM y contexto de 8192 tokens.
Lo que más pesa y no es un parámetro: la calidad del audio. Usa auriculares (el micro no debe recoger el audio del
sistema) y comprueba que el nivel no sea bajo. En CPU de 16 GB, `medium` + `qwen2.5:7b` es el techo razonable.
Para medir el efecto de cada cambio: `scripts/eval_wer.py` (ver abajo).

## Medir la fiabilidad real
1. Graba 3-5 reuniones con audio retenido (`MT_AUDIO_RETENTION_DAYS=30`).
2. Corrige a mano un fragmento y compara: `python modules/transcriber/scripts/eval_wer.py referencia.txt hipotesis.txt` (requiere `pip install jiwer`).
3. Ajusta modelo, glosario y umbrales (`MT_MIN_AVG_LOGPROB`) con datos.

## Tests
| Orden | Qué prueba | Necesita |
|---|---|---|
| `make test` | Todo lo rápido (las dos filas siguientes) | `uv`, Node |
| `make test-api` | Python unit + integración: verificador de citas, análisis, worker, todos los endpoints, auditoría (SQLite, transcriptor y LLM falsos) | `uv` |
| `make test-web` | Vitest: formato, codificación WAV y troceo, subidas con reintento, cliente API y cada pantalla (Testing Library) | Node |
| `make test-e2e` | Pipeline real (voz → Whisper → Ollama → Postgres, con WER) y navegador real (Playwright graba con un micro falso que reproduce la voz) | stack arrancado, Chrome |
| `make latency` | Segundos entre enviar audio y ver la respuesta del asistente, con tus modelos ([límites](docs/performance.md)) | `make assistant-up` |
| `make bench-answers` | Segundos hasta las primeras palabras con respuestas preparadas y con Claude ([qué compara](modules/realtime-assistant/README.md)) | Claude Code con sesión, Ollama |
| `make coverage` | Informes de cobertura | |

El audio de prueba (`modules/transcriber/tests/fixtures/speech_es.wav`) es voz sintética en español con su guion exacto
(`speech_es.txt`); se regenera con `powershell -File modules/transcriber/tests/fixtures/make_speech.ps1`.
El CI ejecuta lo mismo que `make gate`, y además construye las imágenes y prueba los tres módulos juntos con modelos
falsos. Los e2e con modelos reales se lanzan en local.

## Desarrollo
```bash
make hooks       # una vez: pasa el control de calidad antes de cada push
make gate        # todo el control de calidad, igual que el CI (necesita uv y Node 24)
make format      # da formato al código
make web-dev     # frontal con recarga en caliente
```
Cómo se trabaja aquí: [CLAUDE.md](CLAUDE.md). Decisiones: [docs/adr](docs/adr/README.md). Estado: [docs/plan/state.md](docs/plan/state.md).
Variables de entorno `MT_*` en `modules/transcriber/src/transcriber/config.py`.

### Cambiar el esquema de la base de datos
Las migraciones (Alembic) viven en `modules/transcriber/src/transcriber/adapters/outbound/persistence/migrations/versions` y
se aplican solas al arrancar la API o el worker, sin perder datos. Una base creada antes de tenerlas se adopta sola.

### Si algo se corta a medias
**Si se corta la red o se cierra el navegador mientras grabas**, el audio espera en el propio navegador (IndexedDB) y se
envía al volver la conexión o al abrir la web otra vez; en cuanto el servidor confirma cada trozo, la copia local se
borra. Lo máximo que se puede perder si el navegador se cuelga son los últimos 5 segundos.

Cada trozo y cada resumen se reservan con un arriendo que se renueva mientras se trabaja. Si el worker muere, otro
(o el mismo al volver) lo recoge pasados `MT_WORKER_LEASE_SECONDS` (120). Un trozo que falla se reintenta hasta
`MT_MAX_ATTEMPTS` (3) veces; después se puede reintentar desde la web. Resumir no detiene la transcripción.

## Pendiente / siguientes pasos
- Probar las voces y la búsqueda por significado con reuniones reales en español.
- Cifrado en reposo: usa cifrado de disco/volumen en el entorno corporativo.
