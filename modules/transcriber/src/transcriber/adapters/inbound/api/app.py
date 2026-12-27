"""Adaptador de entrada HTTP (FastAPI). Solo traduce HTTP <-> casos de uso; no conoce adaptadores de salida:
recibe un `Runtime` ya cableado (ver transcriber.bootstrap)."""

import logging
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, FastAPI, File, Form, HTTPException, Path, Query, Request, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import PlainTextResponse

from transcriber.adapters.inbound.api.deps import Auth, Rt
from transcriber.adapters.inbound.api.errors import PROBLEMS, install_error_handlers
from transcriber.adapters.inbound.api.schemas import (
    ChunkOut,
    Correction,
    ItemChange,
    ItemOut,
    MeetingChange,
    MeetingCreate,
    MeetingItem,
    MeetingOut,
    MeetingProgress,
    QuestionIn,
    QuestionOut,
    SearchHitOut,
    SegmentOut,
    Source,
    SpeakerName,
    SpeakerOut,
    SystemInfo,
)
from transcriber.application import meaning, meetings
from transcriber.application.export import markdown
from transcriber.application.runtime import Runtime
from transcriber.config import get_settings
from transcriber.domain.models import Chunk, Item, Meeting, Progress, Question, SearchFilter, Segment
from transcriber.domain.speakers import Speaker

log = logging.getLogger("api")
MAX_CHUNK_BYTES = 50 * 1024 * 1024
TRANSCRIPT: dict[int | str, dict[str, Any]] = {
    200: {
        "content": {
            "text/markdown": {"schema": {"type": "string"}},
            "application/json": {"schema": {"type": "array", "items": {"$ref": "#/components/schemas/SegmentOut"}}},
        }
    }
}

public = APIRouter()
router = APIRouter(dependencies=[Auth], responses=PROBLEMS)


def create_app(rt: Runtime) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI):
        await run_in_threadpool(rt.init_db)
        yield

    app = FastAPI(title="Meeting Transcriber", version="0.1.0", lifespan=lifespan)
    app.state.runtime = rt

    @app.middleware("http")
    async def audit(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        response = await call_next(request)
        if request.url.path != "/health":
            client = request.client.host if request.client else ""
            try:
                await run_in_threadpool(rt.audit.record, request.method, request.url.path, response.status_code, client)
            except Exception:
                log.exception("No se pudo escribir el log de auditoría")
        return response

    install_error_handlers(app)
    app.include_router(public)
    app.include_router(router)
    return app


@public.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/system", response_model=SystemInfo)
def system_info(rt: Rt) -> SystemInfo:
    """Modelos configurados, estado de Ollama y cola de trozos pendientes (para el frontal)."""
    s = get_settings()
    llm = rt.llm_status()
    return SystemInfo(
        whisper_model=s.whisper_model,
        whisper_language=s.whisper_language,
        analyzer=s.analyzer,
        ollama_model=s.ollama_model,
        ollama_reachable=llm.reachable,
        ollama_model_installed=llm.model_installed,
        queue=rt.meetings.queue_length(),
    )


# ------------------------------------------------------------------ reuniones
@router.post("/meetings", response_model=MeetingOut, status_code=201)
def create_meeting(body: MeetingCreate, rt: Rt) -> Meeting:
    return rt.meetings.create(body.title, body.project)


@router.get("/meetings", response_model=list[MeetingItem])
def list_meetings(rt: Rt, project: str | None = None) -> list[Meeting]:
    """Todas las reuniones, de la más reciente a la más antigua. El resumen se pide con cada una."""
    return rt.meetings.list_all(project)


@router.get("/meetings/{meeting_id}", response_model=MeetingOut)
def get_meeting(meeting_id: int, rt: Rt) -> Meeting:
    return meetings.get(rt, meeting_id)


@router.patch("/meetings/{meeting_id}", response_model=MeetingOut)
def change_meeting(meeting_id: int, body: MeetingChange, rt: Rt) -> Meeting:
    """Cambia el título o el proyecto."""
    return meetings.rename(rt, meeting_id, body.title, body.project)


@router.get("/meetings/{meeting_id}/progress", response_model=MeetingProgress)
def meeting_progress(meeting_id: int, rt: Rt) -> Progress:
    meetings.get(rt, meeting_id)
    return rt.meetings.progress(meeting_id)


@router.post("/meetings/{meeting_id}/chunks", response_model=ChunkOut, status_code=202)
def upload_chunk(
    meeting_id: int,
    rt: Rt,
    file: Annotated[UploadFile, File()],
    seq: Annotated[int, Form(ge=0)],
    offset_seconds: Annotated[float, Form(ge=0)] = 0.0,
    source: Annotated[Source, Form()] = "mix",
) -> Chunk:
    """Sube un trozo de audio. Repetirlo (mismo origen y número) lo guarda una sola vez."""

    def read() -> bytes:
        data = file.file.read(MAX_CHUNK_BYTES + 1)
        if len(data) > MAX_CHUNK_BYTES:
            raise HTTPException(413, "Trozo demasiado grande")
        return data

    suffix = "." + (file.filename or "x.wav").rsplit(".", 1)[-1]
    return meetings.add_chunk(rt, meeting_id, source, seq, offset_seconds, suffix, read)


@router.post("/meetings/{meeting_id}/finish", response_model=MeetingOut)
def finish_meeting(meeting_id: int, rt: Rt) -> Meeting:
    return meetings.finish(rt, meeting_id)


@router.get("/meetings/{meeting_id}/transcript", response_model=None, responses=TRANSCRIPT)
def transcript(meeting_id: int, rt: Rt, format: Literal["md", "json"] = "md") -> Response | list[dict[str, Any]]:
    """Resumen y transcripción en Markdown o, con `format=json`, las líneas de la transcripción."""
    meeting = meetings.get(rt, meeting_id)
    if format == "json":
        return [SegmentOut.model_validate(s).model_dump(exclude_none=True) for s in rt.meetings.transcript(meeting_id)]
    return PlainTextResponse(markdown(rt, meeting), media_type="text/markdown; charset=utf-8")


@router.get("/meetings/{meeting_id}/segments", response_model=list[SegmentOut], response_model_exclude_none=True)
def segments_after(
    meeting_id: int,
    rt: Rt,
    after_id: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
) -> list[Segment]:
    """Segmentos nuevos (id > after_id) en orden de aparición: sirve para seguir una reunión en directo."""
    meetings.get(rt, meeting_id)
    return rt.meetings.segments_after(meeting_id, after_id, limit)


@router.patch("/meetings/{meeting_id}/segments/{segment_id}", response_model=SegmentOut)
def correct_line(meeting_id: int, segment_id: int, body: Correction, rt: Rt) -> Segment:
    """Corrige una frase. La original se conserva y se recupera enviando `text: null`."""
    return meetings.correct(rt, meeting_id, segment_id, body.text)


@router.get("/meetings/{meeting_id}/speakers", response_model=list[SpeakerOut])
def list_speakers(meeting_id: int, rt: Rt) -> list[Speaker]:
    """Las voces distintas que se oyen en el audio del ordenador, por orden de aparición."""
    meetings.get(rt, meeting_id)
    return rt.meetings.speakers(meeting_id)


@router.put("/meetings/{meeting_id}/speakers/{number}", status_code=204)
def name_speaker(meeting_id: int, number: int, body: SpeakerName, rt: Rt) -> None:
    """Pone nombre a una voz. Un nombre vacío se lo quita."""
    meetings.name_speaker(rt, meeting_id, number, body.name)


@router.get("/meetings/{meeting_id}/items", response_model=list[ItemOut])
def list_items(meeting_id: int, rt: Rt) -> list[Item]:
    """Tareas, decisiones y fechas, cada una con la cita que la respalda."""
    meetings.get(rt, meeting_id)
    return rt.meetings.items(meeting_id)


@router.patch("/meetings/{meeting_id}/items/{item_id}", status_code=204)
def mark_item(meeting_id: int, item_id: int, body: ItemChange, rt: Rt) -> None:
    """Marca una tarea como hecha o pendiente."""
    meetings.mark_item(rt, meeting_id, item_id, body.done)


@router.get("/meetings/{meeting_id}/questions", response_model=list[QuestionOut])
def list_questions(meeting_id: int, rt: Rt) -> list[Question]:
    """Preguntas al asistente en vivo y sus respuestas."""
    meetings.get(rt, meeting_id)
    return rt.meetings.questions(meeting_id)


@router.put("/meetings/{meeting_id}/questions/{key}", status_code=204)
def save_question(
    meeting_id: int, key: Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,40}$")], body: QuestionIn, rt: Rt
) -> None:
    """La guarda el asistente en vivo, para que no se pierda si se reinicia y se borre con la reunión."""
    meetings.get(rt, meeting_id)
    rt.meetings.save_question(meeting_id, Question(key=key, **body.model_dump()))


@router.post("/meetings/{meeting_id}/analyze", response_model=MeetingOut, status_code=202)
def reanalyze(meeting_id: int, rt: Rt) -> Meeting:
    """Pide un resumen nuevo: lo hace el worker cuando la transcripción esté completa."""
    return meetings.summarize_again(rt, meeting_id)


@router.post("/meetings/{meeting_id}/retry", response_model=MeetingOut, status_code=202)
def retry(meeting_id: int, rt: Rt) -> Meeting:
    """Vuelve a intentar los trozos cuya transcripción falló."""
    return meetings.retry(rt, meeting_id)


@router.delete("/meetings/{meeting_id}", status_code=204)
def delete_meeting(meeting_id: int, rt: Rt) -> None:
    meetings.delete(rt, meeting_id)


def search_filter(
    project: str | None = None,
    since: Annotated[datetime | None, Query(description="Reuniones empezadas a partir de este momento")] = None,
    until: Annotated[datetime | None, Query(description="Reuniones empezadas antes de este momento")] = None,
) -> SearchFilter:
    return SearchFilter(project, since, until)


Words = Annotated[str, Query(min_length=2, max_length=200)]
Where = Annotated[SearchFilter, Depends(search_filter)]


@router.get("/search", response_model=list[SearchHitOut])
def search(rt: Rt, q: Words, where: Where, limit: Annotated[int, Query(ge=1, le=200)] = 50) -> list[SearchHitOut]:
    """Frases dichas en cualquier reunión. No distingue tildes ni mayúsculas, y encuentra otras formas de la palabra."""
    return [SearchHitOut.of(hit) for hit in rt.meetings.search(q, where, limit)]


@router.get("/search/meaning", response_model=list[SearchHitOut])
def search_by_meaning(
    rt: Rt, q: Words, where: Where, limit: Annotated[int, Query(ge=1, le=50)] = 15
) -> list[SearchHitOut]:
    """Los trozos de conversación que más se parecen a lo que se pregunta, aunque se dijera con otras palabras.
    503 si falta el modelo."""
    return [SearchHitOut.of(hit) for hit in meaning.search(rt, q, where, limit)]
