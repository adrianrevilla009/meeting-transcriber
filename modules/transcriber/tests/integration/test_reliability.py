"""Lo que no se puede perder: workers que mueren a medias, subidas repetidas, reintentos y migraciones."""

import threading
from datetime import timedelta

import pytest
from sqlalchemy import inspect, select, text

from tests.helpers import drain, new_meeting, upload
from transcriber.adapters.outbound.analysis.fake import FakeAnalyzer
from transcriber.adapters.outbound.persistence import database
from transcriber.application import pipeline
from transcriber.application.leases import Heartbeat
from transcriber.bootstrap import get_runtime, worker
from transcriber.domain.base import Base
from transcriber.domain.models import Chunk, Meeting, Segment, utcnow

LONG_AGO = timedelta(hours=1)


def finished_meeting(client, text="hola a todos") -> int:
    mid = new_meeting(client)
    upload(client, mid, 0, text)
    client.post(f"/meetings/{mid}/finish")
    return mid


# ------------------------------------------------------------------ worker que muere
def test_a_chunk_left_half_done_is_taken_back_when_its_lease_expires(client, session):
    mid = finished_meeting(client)
    chunk = pipeline.claim_chunk(session)  # el worker muere aquí
    drain()
    assert client.get(f"/meetings/{mid}").json()["status"] == "finished"  # el arriendo sigue vigente

    chunk.claimed_at = utcnow() - LONG_AGO
    session.commit()
    drain()
    assert client.get(f"/meetings/{mid}").json()["status"] == "done"
    assert client.get(f"/meetings/{mid}/progress").json()["segments"] == 1


def test_a_worker_that_lost_its_lease_does_not_duplicate_the_text(client, session):
    mid = finished_meeting(client)
    slow = pipeline.claim_chunk(session)
    session.expunge(slow)
    chunk = session.scalars(select(Chunk)).one()
    chunk.claimed_at = utcnow() - LONG_AGO
    session.commit()
    drain()  # otro worker lo termina
    with get_runtime().session() as other:
        pipeline.process_chunk(other, slow, get_runtime())  # y el lento acaba después
    assert client.get(f"/meetings/{mid}/progress").json() == {
        "chunks_total": 1,
        "chunks_pending": 0,
        "chunks_processing": 0,
        "chunks_done": 1,
        "chunks_failed": 0,
        "segments": 1,
    }


def test_a_chunk_that_keeps_killing_the_worker_ends_up_failed(client, session):
    mid = finished_meeting(client)
    for _ in range(3):
        chunk = pipeline.claim_chunk(session)
        chunk.claimed_at = utcnow() - LONG_AGO
        session.commit()
    drain()
    session.refresh(chunk)
    assert chunk.status == "failed" and "interrumpió" in chunk.error
    assert client.get(f"/meetings/{mid}").json()["status"] == "done"  # la reunión no se queda colgada


def test_a_summary_left_half_done_is_repeated(client, session):
    mid = finished_meeting(client)
    assert pipeline.run_transcription(session, get_runtime()) and pipeline.run_transcription(session, get_runtime())
    meeting = pipeline.claim_analysis(session)  # el worker muere aquí
    assert client.get(f"/meetings/{mid}").json()["analysis_status"] == "running"
    assert pipeline.claim_analysis(session) is None
    meeting.analysis_claimed_at = utcnow() - LONG_AGO
    session.commit()
    FakeAnalyzer.script = "Saludos."
    drain()
    m = client.get(f"/meetings/{mid}").json()
    assert m["analysis_status"] == "done" and m["summary"] == "Saludos."


def test_a_summary_that_keeps_killing_the_worker_ends_up_failed(client, session):
    mid = finished_meeting(client)
    pipeline.run_transcription(session, get_runtime())
    pipeline.run_transcription(session, get_runtime())
    for _ in range(3):
        pipeline.claim_analysis(session).analysis_claimed_at = utcnow() - LONG_AGO
        session.commit()
    drain()
    assert client.get(f"/meetings/{mid}").json()["analysis_status"] == "failed"


def test_asking_again_discards_the_summary_in_progress(client, monkeypatch):
    seen = []

    def summarize(self, window):
        seen.append(window)
        if len(seen) == 1:
            client.post(f"/meetings/{mid}/analyze")  # el usuario pulsa «Reanalizar» mientras tanto
        return f"resumen {len(seen)}"

    monkeypatch.setattr(FakeAnalyzer, "summarize", summarize)
    mid = finished_meeting(client)
    drain()
    assert client.get(f"/meetings/{mid}").json()["summary"] == "resumen 2"


def test_a_long_job_keeps_its_lease_alive(client, session, set_env):
    set_env("MT_WORKER_LEASE_SECONDS", "0.2")
    finished_meeting(client)
    chunk = pipeline.claim_chunk(session)
    before = chunk.claimed_at
    session.rollback()  # suelta la base de datos para que el latido pueda escribir
    with Heartbeat(get_runtime().session, Chunk.claimed_at, Chunk.id == chunk.id):
        threading.Event().wait(0.3)
    session.refresh(chunk)
    assert chunk.claimed_at.replace(tzinfo=None) > before.replace(tzinfo=None)


def test_transcription_goes_on_while_a_summary_is_running(client, session):
    old, live = finished_meeting(client), new_meeting(client)
    pipeline.run_transcription(session, get_runtime())
    pipeline.run_transcription(session, get_runtime())
    pipeline.claim_analysis(session)  # resumen largo en marcha en el otro hilo
    upload(client, live, 0, "¿seguimos?")
    assert pipeline.run_transcription(session, get_runtime())
    assert client.get(f"/meetings/{live}/progress").json()["segments"] == 1
    assert client.get(f"/meetings/{old}").json()["analysis_status"] == "running"


def test_the_worker_loop_survives_errors_and_stops_when_asked(env, set_env):
    set_env("MT_WORKER_POLL_SECONDS", "0")
    stop, calls = threading.Event(), []

    def step(session, rt):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("base de datos caída")
        if len(calls) == 3:
            stop.set()
        return True

    worker.loop("prueba", step, get_runtime(), stop)
    assert len(calls) == 3


# ------------------------------------------------------------------ subidas repetidas y reintentos
def test_uploading_the_same_chunk_twice_stores_it_once(client):
    mid = new_meeting(client)
    first = upload(client, mid, 0, "hola")
    again = upload(client, mid, 0, "hola")
    assert again.status_code == 202 and again.json()["id"] == first.json()["id"]
    assert upload(client, mid, 0, "hola", source="mic").json()["id"] != first.json()["id"]  # otra fuente es otro trozo
    client.post(f"/meetings/{mid}/finish")
    assert upload(client, mid, 0, "hola").status_code == 202  # confirmación perdida justo antes de terminar
    drain()
    assert client.get(f"/meetings/{mid}/progress").json()["segments"] == 2


def test_two_simultaneous_uploads_of_a_chunk_store_it_once(client, monkeypatch):
    mid = new_meeting(client)
    store = client.app.state.runtime.audio
    original, winner = store.path_for, []

    def path_for(*args):  # el otro envío se guarda justo entre la comprobación y el alta de este
        with get_runtime().session() as s:
            other = Chunk(meeting_id=mid, seq=0, source="system", path=None)
            s.add(other)
            s.commit()
            winner.append(other.id)
        return original(*args)

    monkeypatch.setattr(store, "path_for", path_for)
    r = upload(client, mid, 0, "hola")
    assert r.status_code == 202 and r.json()["id"] == winner[0]


@pytest.mark.parametrize("data", [{"seq": -1}, {"seq": 0, "offset_seconds": -5}])
def test_upload_rejects_negative_positions(client, data):
    mid = new_meeting(client)
    assert client.post(f"/meetings/{mid}/chunks", files={"file": ("a.wav", b"x")}, data=data).status_code == 422


def test_titles_longer_than_the_column_are_rejected(client):
    assert client.post("/meetings", json={"title": "x" * 201}).status_code == 422


def test_a_transient_failure_is_retried_later(client, session, set_env, monkeypatch):
    set_env("MT_RETRY_SECONDS", "60")
    calls = []

    class Flaky:
        def transcribe(self, path):
            calls.append(path)
            raise RuntimeError("sin memoria")

    good = get_runtime().transcriber
    monkeypatch.setattr(get_runtime(), "transcriber", lambda: Flaky())
    mid = finished_meeting(client)
    drain()
    chunk = session.scalars(select(Chunk)).one()
    assert len(calls) == 1 and chunk.status == "pending" and chunk.error == "sin memoria"

    monkeypatch.setattr(get_runtime(), "transcriber", good)
    chunk.available_at = utcnow() - timedelta(seconds=1)
    session.commit()
    drain()
    assert client.get(f"/meetings/{mid}/progress").json()["segments"] == 1


def test_failed_chunks_can_be_retried_by_hand(client, monkeypatch):
    good = get_runtime().transcriber

    class Broken:
        def transcribe(self, path):
            raise RuntimeError("GPU en llamas")

    monkeypatch.setattr(get_runtime(), "transcriber", lambda: Broken())
    mid = finished_meeting(client)
    drain()
    assert client.get(f"/meetings/{mid}/progress").json()["chunks_failed"] == 1

    monkeypatch.setattr(get_runtime(), "transcriber", good)
    FakeAnalyzer.script = "Ahora sí."
    r = client.post(f"/meetings/{mid}/retry")
    assert r.status_code == 202 and r.json()["status"] == "finished"
    drain()
    m = client.get(f"/meetings/{mid}").json()
    assert m["status"] == "done" and m["summary"] == "Ahora sí."
    assert client.post(f"/meetings/{mid}/retry").status_code == 409  # ya no queda nada


def test_a_meeting_deleted_while_transcribing_does_not_stop_the_worker(client, monkeypatch):
    class Slow:
        def transcribe(self, path):
            client.delete(f"/meetings/{mid}")
            return []

    monkeypatch.setattr(get_runtime(), "transcriber", lambda: Slow())
    mid = finished_meeting(client)
    drain()
    assert client.get(f"/meetings/{mid}").status_code == 404


def test_audio_survives_until_its_text_is_saved(client, env, session):
    """Si el borrado del audio no llega a hacerse, la purga lo termina."""
    finished_meeting(client)
    chunk = pipeline.claim_chunk(session)
    chunk.status, chunk.processed_at = "done", utcnow() - timedelta(seconds=1)
    session.commit()
    assert any((env / "audio").rglob("*.txt"))
    drain()
    assert not any((env / "audio").rglob("*.txt"))


# ------------------------------------------------------------------ migraciones
def _schema(engine):
    found = inspect(engine)
    return {
        t: ({c["name"] for c in found.get_columns(t)}, {i["name"] for i in found.get_indexes(t)})
        for t in found.get_table_names()
        if t != "alembic_version"
    }


def test_migrations_produce_the_schema_of_the_models(env):
    engine = database.get_engine()
    migrated = _schema(engine)
    expected = {t.name: ({c.name for c in t.columns}, {i.name for i in t.indexes}) for t in Base.metadata.sorted_tables}
    assert migrated == expected


def test_a_database_from_before_the_migrations_keeps_its_data(env):
    engine = database.get_engine()
    with engine.begin() as conn:  # deshace todo hasta el esquema original, sin marca de versión ni `summary`
        config = database.alembic_config()
        config.attributes["connection"] = conn
        database.command.downgrade(config, "0001")
        conn.execute(text("DROP TABLE alembic_version"))
        conn.execute(text("ALTER TABLE meetings DROP COLUMN summary"))
        conn.execute(
            text(
                "INSERT INTO meetings (id, title, project, status, created_at, analysis_status)"
                " VALUES (1, 'Antigua', '', 'done', '2026-01-01', 'done')"
            )
        )
        for seq in (0, 0, 1):  # con un trozo repetido, como podía haber
            conn.execute(
                text(
                    "INSERT INTO chunks (meeting_id, seq, source, offset_seconds, status, created_at)"
                    " VALUES (1, :seq, 'mic', 0, 'done', '2026-01-01')"
                ),
                {"seq": seq},
            )
    database.init_db()
    database.init_db()  # repetirlo no cambia nada
    with get_runtime().session() as s:
        meeting = s.get(Meeting, 1)
        assert meeting.title == "Antigua" and meeting.summary is None
        assert [c.seq for c in s.scalars(select(Chunk).order_by(Chunk.id))] == [0, -2, 1]
        assert s.scalars(select(Segment)).all() == []
