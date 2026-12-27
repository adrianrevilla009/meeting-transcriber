"""Las preguntas y respuestas sobreviven a un reinicio del asistente: se guardan en el módulo 1, con la reunión."""

import json

import httpx
import pytest

from realtime_assistant.adapters.outbound.events.memory import MemoryEventStore
from realtime_assistant.adapters.outbound.source.http_archive import HttpQuestionArchive
from realtime_assistant.application import assistant as module
from realtime_assistant.application.runtime import Runtime
from realtime_assistant.domain.entities import ArchivedQuestion, Question, QuestionOrigin
from realtime_assistant.domain.errors import MeetingNotFound, TranscriberUnavailable
from tests.helpers import FakeArchive, FakeSource, make_runtime, seg

QUESTION = Question("q1", 1, "¿Qué decimos?", 5.0, QuestionOrigin.MANUAL, 1.0)


def events(rt: Runtime) -> list[tuple[str, object]]:
    return [(e.type, e.data.get("question_id")) for e in rt.store.after(1, 0)]


async def test_a_restart_keeps_questions_and_answers() -> None:
    archive = FakeArchive()
    source = FakeSource(seg(1, "Adrián, ¿cuándo entregamos el informe?"))
    before, *_ = make_runtime(archive=archive, source=source)
    await before.assistant.step(1)
    await before.assistant.ask(1, "¿Y el precio?")
    await before.assistant.wait_idle(1)

    after, _, generator, _ = make_runtime(archive=archive, source=source)
    assert await after.assistant.status(1) == {"following": False, "questions": 2, "answers": 2}
    assert events(after) == [("question", "q1"), ("answer_done", "q1"), ("question", "q2"), ("answer_done", "q2")]
    await after.assistant.step(1)  # la pregunta sigue en la transcripción, pero ya se contestó
    assert await after.assistant.ask(1, "Otra") == "q3"
    await after.assistant.wait_idle(1)
    assert [question for _, question, _ in generator.calls] == ["Otra"]
    assert [a.answer for a in archive.saved.values()] == ["Respuesta corta."] * 3


async def test_an_interrupted_manual_question_can_be_retried() -> None:
    archive = FakeArchive()
    archive.saved["q1"] = ArchivedQuestion(QUESTION, None)
    rt, *_ = make_runtime(archive=archive)
    await rt.assistant.status(1)
    assert rt.store.after(1, 0)[-1].data == {"question_id": "q1", "error": "interrupted"}
    await rt.assistant.answer(1, "q1")
    await rt.assistant.wait_idle(1)
    assert archive.saved["q1"].answer == "Respuesta corta."


async def test_the_assistant_works_while_the_archive_is_down(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(module, "_SAVE_RETRIES", (0.0,))
    archive = FakeArchive()
    archive.error = TranscriberUnavailable("caído")
    rt, *_ = make_runtime(archive=archive)
    await rt.assistant.ask(1, "¿Seguimos?")
    await rt.assistant.wait_idle(1)
    assert events(rt)[-1] == ("answer_done", "q1") and not archive.saved

    archive.error = None  # vuelve: lo anterior no estorba a lo que ya hay en marcha
    archive.saved["q1"] = ArchivedQuestion(QUESTION, "vieja")
    assert (await rt.assistant.status(1))["questions"] == 1


async def test_a_deleted_meeting_leaves_nothing_behind() -> None:
    archive = FakeArchive()
    rt, *_ = make_runtime(archive=archive)
    await rt.assistant.ask(1, "¿Seguimos?")
    archive.error = MeetingNotFound("1")
    await rt.assistant.wait_idle(1)  # guardar en una reunión borrada no es un fallo
    await rt.assistant.forget(1)
    assert rt.store.after(1, 0) == []
    with pytest.raises(MeetingNotFound):
        await rt.assistant.status(1)


def test_event_ids_keep_growing_after_a_restart() -> None:
    first, second = MemoryEventStore(first_id=1000), MemoryEventStore(first_id=2000)
    assert first.append(1, "status", {}).id == 1001
    assert second.append(1, "status", {}).id == 2001


# ------------------------------------------------------------------ adaptador HTTP
def archive_for(*responses: httpx.Response) -> tuple[HttpQuestionArchive, list[httpx.Request]]:
    seen: list[httpx.Request] = []
    pending = list(responses)

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if not pending:
            raise httpx.ConnectError("caído")
        return pending.pop(0)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return HttpQuestionArchive("http://api:8000/", "tok", client=client), seen


async def test_archive_reads_and_writes_next_to_the_meeting() -> None:
    row = {"key": "q1", "text": "¿Qué decimos?", "ts": 5, "origin": "manual", "answer": "Que sí"}
    archive, seen = archive_for(httpx.Response(200, json=[row]), httpx.Response(204))
    assert await archive.load(1) == [ArchivedQuestion(QUESTION, "Que sí")]
    await archive.save(QUESTION, None)
    assert [(r.method, r.url.path) for r in seen] == [
        ("GET", "/meetings/1/questions"),
        ("PUT", "/meetings/1/questions/q1"),
    ]
    assert seen[0].headers["authorization"] == "Bearer tok"
    assert json.loads(seen[1].content) == {"text": "¿Qué decimos?", "ts": 5.0, "origin": "manual", "answer": None}


async def test_archive_failures() -> None:
    archive, _ = archive_for(httpx.Response(404), httpx.Response(500), httpx.Response(200, json=[{"key": "q1"}]))
    with pytest.raises(MeetingNotFound):
        await archive.load(1)
    for _ in range(3):  # error del servidor, respuesta rara y red caída
        with pytest.raises(TranscriberUnavailable):
            await archive.load(1)
