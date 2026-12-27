"""Buscar por significado, de la transcripción a los resultados. FakeEmbedder junta las palabras por temas."""

from tests.helpers import drain, new_meeting, upload
from transcriber.adapters.outbound.embedding.fake import FakeEmbedder
from transcriber.application.ports import EmbedderUnavailable
from transcriber.bootstrap import get_runtime


def finished(client, text, **meeting):
    mid = new_meeting(client, **meeting)
    upload(client, mid, 0, text)
    client.post(f"/meetings/{mid}/finish")
    drain()
    return mid


def found(client, q, **where):
    return [(h["meeting_id"], h["text"]) for h in client.get("/search/meaning", params={"q": q, **where}).json()]


def test_finds_what_was_said_with_other_words(client):
    money = finished(client, "El presupuesto\nno llega", project="web")
    trip = finished(client, "Reservad el hotel", project="viajes")
    assert found(client, "dinero")[0] == (money, "El presupuesto no llega")
    assert found(client, "avión")[0][0] == trip
    assert found(client, "dinero", project="viajes") == [(trip, "Reservad el hotel")]
    assert len(found(client, "dinero", limit=1)) == 1
    client.delete(f"/meetings/{money}")
    assert [mid for mid, _ in found(client, "dinero")] == [trip]


def test_a_correction_is_searched_too(client):
    mid = finished(client, "Reservad el motel")
    line = client.get(f"/meetings/{mid}/segments").json()[0]["id"]
    client.patch(f"/meetings/{mid}/segments/{line}", json={"text": "Reservad el hotel"})
    drain()
    assert found(client, "avión") == [(mid, "Reservad el hotel")]


def test_changing_the_model_prepares_everything_again(client, monkeypatch):
    mid = finished(client, "El presupuesto")
    monkeypatch.setattr(FakeEmbedder, "model", "otro")
    assert found(client, "dinero") == []  # los vectores de otro modelo no se pueden comparar
    drain()
    assert found(client, "dinero") == [(mid, "El presupuesto")]


def test_without_the_model_everything_else_works(client, monkeypatch):
    class Missing(FakeEmbedder):
        asked = 0

        def query(self, text):
            Missing.asked += 1
            raise EmbedderUnavailable("Falta el modelo: ollama pull x")

    for rt in (get_runtime(), client.app.state.runtime):  # el worker y la API
        monkeypatch.setattr(rt, "embedder", Missing)
    mid = finished(client, "El presupuesto")
    assert client.get(f"/meetings/{mid}").json()["analysis_status"] == "done"
    drain()
    assert Missing.asked == 1  # no insiste en cada vuelta
    response = client.get("/search/meaning", params={"q": "dinero"})
    assert response.status_code == 503 and "ollama pull x" in response.json()["detail"]

    monkeypatch.setattr(client.app.state.runtime, "embedder", lambda: None)
    assert client.get("/search/meaning", params={"q": "dinero"}).status_code == 503


def test_a_correction_made_while_preparing_is_not_lost(client, monkeypatch):
    class Slow(FakeEmbedder):
        corrected = False

        def documents(self, texts):
            if not Slow.corrected:
                Slow.corrected = True
                mid = client.get("/meetings").json()[0]["id"]
                line = client.get(f"/meetings/{mid}/segments").json()[0]["id"]
                client.patch(f"/meetings/{mid}/segments/{line}", json={"text": "Reservad el hotel"})
            return super().documents(texts)

    monkeypatch.setattr(get_runtime(), "embedder", Slow)
    mid = finished(client, "Reservad el motel")
    assert found(client, "avión") == [(mid, "Reservad el hotel")]
