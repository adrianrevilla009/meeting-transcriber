"""Contrato HTTP de la API: validaciones, códigos de estado, auditoría y endpoints del frontal."""

import os
from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import select

from tests.helpers import drain, new_meeting, upload
from transcriber.adapters.inbound.api import app as api_app
from transcriber.adapters.outbound.analysis import ollama as ollama_adapter
from transcriber.adapters.outbound.analysis.fake import FakeAnalyzer
from transcriber.adapters.outbound.persistence.tables import AuditRow, ChunkRow, MeetingRow

PROTECTED = [
    ("get", "/meetings"),
    ("post", "/meetings"),
    ("get", "/meetings/1"),
    ("get", "/meetings/1/progress"),
    ("post", "/meetings/1/finish"),
    ("get", "/meetings/1/transcript"),
    ("get", "/meetings/1/segments"),
    ("post", "/meetings/1/analyze"),
    ("post", "/meetings/1/retry"),
    ("delete", "/meetings/1"),
    ("get", "/search?q=hola"),
    ("get", "/system"),
]


@pytest.mark.parametrize(("method", "path"), PROTECTED)
def test_every_endpoint_requires_token(anon, method, path):
    assert getattr(anon, method)(path).status_code == 401


def test_health_is_public(anon):
    assert anon.get("/health").json() == {"status": "ok"}


def test_create_and_list_meetings_newest_first_with_project_filter(client):
    a = new_meeting(client, "A", "pagos")
    b = new_meeting(client, "B", "web")
    c = new_meeting(client, "C", "pagos")
    assert [m["id"] for m in client.get("/meetings").json()] == [c, b, a]
    assert [m["id"] for m in client.get("/meetings", params={"project": "pagos"}).json()] == [c, a]
    m = client.get(f"/meetings/{a}").json()
    assert m["status"] == "recording" and m["analysis_status"] == "pending" and m["finished_at"] is None


@pytest.mark.parametrize(
    "path",
    [
        "/meetings/999",
        "/meetings/999/progress",
        "/meetings/999/transcript",
    ],
)
def test_unknown_ids_are_404(client, path):
    assert client.get(path).status_code == 404


def test_upload_rejects_invalid_source(client):
    mid = new_meeting(client)
    assert upload(client, mid, 0, "x", source="webcam").status_code == 422


def test_upload_rejects_oversized_chunk(client, monkeypatch):
    monkeypatch.setattr(api_app, "MAX_CHUNK_BYTES", 10)
    mid = new_meeting(client)
    assert upload(client, mid, 0, "x" * 11).status_code == 413
    assert upload(client, mid, 0, "x" * 10).status_code == 202


def test_upload_requires_seq(client):
    mid = new_meeting(client)
    r = client.post(f"/meetings/{mid}/chunks", files={"file": ("a.wav", b"x")})
    assert r.status_code == 422


def test_uploaded_file_stays_inside_audio_dir(client, env, session):
    mid = new_meeting(client)
    r = client.post(
        f"/meetings/{mid}/chunks",
        files={"file": ("../../../evil.sh", b"x")},
        data={"seq": 0, "source": "mic"},
    )
    assert r.status_code == 202
    path = session.scalars(select(ChunkRow.path)).one()
    from pathlib import Path

    assert Path(path).resolve().is_relative_to((env / "audio").resolve())


def test_finish_is_idempotent_and_sets_finished_at(client):
    mid = new_meeting(client)
    first = client.post(f"/meetings/{mid}/finish").json()
    second = client.post(f"/meetings/{mid}/finish").json()
    assert first["status"] == "finished" and first["finished_at"]
    # SQLite pierde la zona horaria al releer (Postgres no): se compara el instante sin el sufijo.
    assert second["finished_at"].rstrip("Z") == first["finished_at"].rstrip("Z")


def test_reanalyze_rejected_while_recording(client):
    mid = new_meeting(client)
    assert client.post(f"/meetings/{mid}/analyze").status_code == 409


def test_transcript_json_and_markdown(client):
    mid = new_meeting(client, "Demo")
    upload(client, mid, 0, "hola\n?ruido", source="mic")
    client.post(f"/meetings/{mid}/finish")
    drain()
    segs = client.get(f"/meetings/{mid}/transcript", params={"format": "json"}).json()
    assert [(s["text"], s["source"], s["low_confidence"]) for s in segs] == [
        ("hola", "mic", False),
        ("ruido", "mic", True),
    ]
    md = client.get(f"/meetings/{mid}/transcript")
    assert md.headers["content-type"].startswith("text/markdown")
    assert "# Demo" in md.text and "**Yo:** hola" in md.text
    assert client.get(f"/meetings/{mid}/transcript", params={"format": "pdf"}).status_code == 422


def test_search_is_case_insensitive_limited_and_validated(client):
    mid = new_meeting(client)
    upload(client, mid, 0, "\n".join(f"Bizum número {i}" for i in range(5)))
    client.post(f"/meetings/{mid}/finish")
    drain()
    assert len(client.get("/search", params={"q": "BIZUM"}).json()) == 5
    assert len(client.get("/search", params={"q": "bizum", "limit": 2}).json()) == 2
    assert client.get("/search", params={"q": "b"}).status_code == 422
    assert client.get("/search", params={"q": "bizum", "limit": 500}).status_code == 422
    assert client.get("/search", params={"q": "inexistente"}).json() == []


def test_delete_removes_audio_and_all_rows(client, env):
    mid = new_meeting(client)
    upload(client, mid, 0, "hola")
    assert any((env / "audio").rglob("*"))
    assert client.delete(f"/meetings/{mid}").status_code == 204
    assert not any(p.is_file() for p in (env / "audio").rglob("*"))
    assert client.get(f"/meetings/{mid}/progress").status_code == 404
    assert client.get("/search", params={"q": "hola"}).json() == []


def test_summary_is_exposed_on_the_meeting(client):
    mid = new_meeting(client, project="pagos")
    assert client.get(f"/meetings/{mid}").json()["summary"] is None
    upload(client, mid, 0, "Queremos pagar con tarjeta sí o sí.")
    FakeAnalyzer.script = "El cliente exige pago con tarjeta."
    client.post(f"/meetings/{mid}/finish")
    drain()
    m = client.get(f"/meetings/{mid}").json()
    assert m["analysis_status"] == "done" and m["summary"] == "El cliente exige pago con tarjeta."
    listed = client.get("/meetings", params={"project": "pagos"}).json()[0]
    assert listed["id"] == mid and "summary" not in listed  # la lista se pide cada pocos segundos: va ligera


def test_search_finds_words_whatever_their_accents_and_order(client):
    mid = new_meeting(client, title="Kickoff", project="pagos")
    upload(client, mid, 0, "La reunión del código BZ-100 es el jueves\nAl 100% de acuerdo", offset=30, source="mic")
    drain()

    def found(q, **where):
        return [h["text"] for h in client.get("/search", params={"q": q, **where}).json()]

    first = "La reunión del código BZ-100 es el jueves"
    for q in ("reunion", "REUNIÓN", "codigo", "jueves reunión", "BZ-100", "euni"):
        assert found(q) == [first], q
    assert found("100%") == ["Al 100% de acuerdo"]  # el % se busca tal cual
    hit = client.get("/search", params={"q": "reunion"}).json()[0]
    assert hit["meeting_title"] == "Kickoff" and hit["project"] == "pagos" and hit["source"] == "mic"
    assert hit["start"] == 30 and hit["meeting_date"]


@pytest.mark.skipif(not os.environ.get("MT_TEST_DATABASE_URL"), reason="las formas de la palabra las conoce PostgreSQL")
def test_search_finds_other_forms_of_the_word(client):
    mid = new_meeting(client)
    upload(client, mid, 0, "Entregaremos los informes el viernes")
    drain()
    assert client.get("/search", params={"q": "informe entregar"}).json()


def test_search_can_be_narrowed_by_project_and_date(client, session):
    old, new = new_meeting(client, project="web"), new_meeting(client, project="pagos")
    for mid in (old, new):
        upload(client, mid, 0, "hablamos del presupuesto")
    drain()
    session.get(MeetingRow, old).created_at = datetime(2025, 1, 10, tzinfo=UTC)
    session.commit()

    def ids(**where):
        return [h["meeting_id"] for h in client.get("/search", params={"q": "presupuesto", **where}).json()]

    assert ids() == [new, old]
    assert ids(project="web") == [old] and ids(project="nada") == []
    assert ids(since="2025-06-01T00:00:00Z") == [new]
    assert ids(since="2025-01-10T00:00:00Z", until="2025-01-11T00:00:00Z") == [old]


def test_segments_can_be_fetched_incrementally(client):
    mid = new_meeting(client)
    assert client.get(f"/meetings/{mid}/segments").json() == []
    upload(client, mid, 0, "primera\nsegunda", source="system")
    drain()
    first = client.get(f"/meetings/{mid}/segments").json()
    assert [s["text"] for s in first] == ["primera", "segunda"]
    assert {"id", "source", "start", "end", "text"} <= set(first[0])
    upload(client, mid, 1, "tercera", offset=10, source="mic")
    drain()
    new = client.get(f"/meetings/{mid}/segments", params={"after_id": first[-1]["id"]}).json()
    assert [(s["text"], s["source"]) for s in new] == [("tercera", "mic")]
    assert client.get(f"/meetings/{mid}/segments", params={"after_id": new[-1]["id"]}).json() == []
    assert client.get(f"/meetings/{mid}/segments", params={"limit": 1}).json()[0]["text"] == "primera"
    assert client.get("/meetings/999/segments").status_code == 404


def test_progress_counts_by_status(client, session):
    mid = new_meeting(client)
    for i in range(3):
        upload(client, mid, i, f"frase {i}", offset=i * 45)
    chunk = session.scalars(select(ChunkRow).order_by(ChunkRow.id)).first()
    chunk.status = "failed"
    session.commit()
    p = client.get(f"/meetings/{mid}/progress").json()
    assert p == {
        "chunks_total": 3,
        "chunks_pending": 2,
        "chunks_processing": 0,
        "chunks_done": 0,
        "chunks_failed": 1,
        "segments": 0,
    }


def test_audit_log_records_requests_but_not_health(client, anon, session):
    client.get("/meetings")
    anon.get("/meetings")
    anon.get("/health")
    rows = session.scalars(select(AuditRow).order_by(AuditRow.id)).all()
    assert [(r.method, r.path, r.status) for r in rows] == [("GET", "/meetings", 200), ("GET", "/meetings", 401)]


class TestSystem:
    def test_reports_models_and_queue(self, client):
        mid = new_meeting(client)
        upload(client, mid, 0, "hola")
        info = client.get("/system").json()
        assert info == {
            "whisper_model": "small",
            "whisper_language": "es",
            "analyzer": "fake",
            "ollama_model": "qwen2.5:7b",
            "ollama_reachable": False,
            "ollama_model_installed": False,
            "queue": 1,
        }

    @pytest.mark.parametrize(("names", "installed"), [(["qwen2.5:7b"], True), (["llama3.2:latest"], False)])
    def test_ollama_model_detection(self, client, set_env, monkeypatch, names, installed):
        set_env("MT_ANALYZER", "ollama")
        req = httpx.Request("GET", "http://ollama/api/tags")
        monkeypatch.setattr(
            ollama_adapter.httpx,
            "get",
            lambda url, timeout: httpx.Response(200, json={"models": [{"name": n} for n in names]}, request=req),
        )
        info = client.get("/system").json()
        assert info["ollama_reachable"] is True and info["ollama_model_installed"] is installed

    def test_untagged_model_matches_latest(self, client, set_env, monkeypatch):
        set_env("MT_ANALYZER", "ollama")
        set_env("MT_OLLAMA_MODEL", "llama3.2")
        req = httpx.Request("GET", "http://ollama/api/tags")
        monkeypatch.setattr(
            ollama_adapter.httpx,
            "get",
            lambda url, timeout: httpx.Response(200, json={"models": [{"name": "llama3.2:latest"}]}, request=req),
        )
        assert client.get("/system").json()["ollama_model_installed"] is True

    def test_ollama_down(self, client, set_env, monkeypatch):
        set_env("MT_ANALYZER", "ollama")

        def boom(url, timeout):
            raise httpx.ConnectError("refused")

        monkeypatch.setattr(ollama_adapter.httpx, "get", boom)
        info = client.get("/system").json()
        assert info["ollama_reachable"] is False and info["ollama_model_installed"] is False


def test_assistant_questions_are_kept_with_the_meeting(client):
    mid = new_meeting(client)
    url = f"/meetings/{mid}/questions"
    question = {"text": "¿Cuándo entregamos?", "ts": 65.0, "origin": "detected"}
    assert client.put(f"{url}/q1", json=question).status_code == 204
    assert client.put(f"{url}/q2", json={**question, "text": "¿Y el precio?", "origin": "manual"}).status_code == 204
    assert client.put(f"{url}/q1", json={**question, "answer": "El 15 de enero."}).status_code == 204  # la completa
    assert client.get(url).json() == [
        {"key": "q1", **question, "answer": "El 15 de enero."},
        {"key": "q2", "text": "¿Y el precio?", "ts": 65.0, "origin": "manual", "answer": None},
    ]
    md = client.get(f"/meetings/{mid}/transcript").text
    assert "- `[00:01:05]` **¿Cuándo entregamos?**\n  El 15 de enero." in md and "(sin respuesta)" in md

    assert client.put("/meetings/999/questions/q1", json=question).status_code == 404
    assert client.put(f"{url}/no%20vale", json=question).status_code == 422
    client.delete(f"/meetings/{mid}")
    assert client.get(url).status_code == 404


def test_errors_are_problem_json_with_a_readable_reason(client):
    r = client.get("/meetings/999")
    assert r.headers["content-type"] == "application/problem+json"
    assert r.json() == {"title": "Not Found", "status": 404, "detail": "Reunión no encontrada"}
    r = client.post("/meetings", json={"title": "x" * 201})
    assert r.status_code == 422 and r.json()["detail"].startswith("title: ")
