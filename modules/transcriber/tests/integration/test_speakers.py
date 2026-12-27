"""Quién habla, de la subida del audio al Markdown. En el audio de texto, «@2 Hola» lo dice la voz 2."""

import pytest

from tests.helpers import drain, new_meeting, upload
from transcriber.adapters.outbound.persistence.tables import SpeakerRow
from transcriber.bootstrap import get_runtime


def lines(client, mid):
    return [(s.get("speaker"), s["text"]) for s in client.get(f"/meetings/{mid}/transcript?format=json").json()]


def test_the_same_voice_keeps_its_number_and_can_be_named(client, session):
    mid = new_meeting(client)
    upload(client, mid, 0, "@7 Hola\n@3 Buenas\n@7 Empezamos")
    upload(client, mid, 0, "Soy yo", source="mic", offset=20)
    drain()
    upload(client, mid, 1, "@3 Sigo yo\n@7 Vale", offset=45)
    drain()
    assert lines(client, mid) == [
        (1, "Hola"),
        (2, "Buenas"),
        (1, "Empezamos"),
        (None, "Soy yo"),  # el micrófono siempre es quien usa la herramienta
        (2, "Sigo yo"),
        (1, "Vale"),
    ]
    assert client.get(f"/meetings/{mid}/speakers").json() == [{"number": 1, "name": ""}, {"number": 2, "name": ""}]

    assert client.put(f"/meetings/{mid}/speakers/2", json={"name": " Marta "}).status_code == 204
    assert client.put(f"/meetings/{mid}/speakers/9", json={"name": "x"}).status_code == 404
    text = client.get(f"/meetings/{mid}/transcript").text
    assert "**Persona 1:** Hola" in text and "**Marta:** Buenas" in text and "**Yo:** Soy yo" in text

    assert all(row.voiceprint for row in session.query(SpeakerRow))
    client.post(f"/meetings/{mid}/finish")
    drain()
    session.expire_all()
    assert not any(row.voiceprint for row in session.query(SpeakerRow))  # las huellas no se quedan
    client.delete(f"/meetings/{mid}")
    session.expire_all()
    assert session.query(SpeakerRow).count() == 0


@pytest.mark.parametrize("broken", [True, False])
def test_the_transcript_does_not_depend_on_telling_voices_apart(client, monkeypatch, broken):
    def diarizer():
        if broken:
            raise RuntimeError("modelo roto")

    monkeypatch.setattr(get_runtime(), "diarizer", diarizer)
    mid = new_meeting(client)
    upload(client, mid, 0, "@1 Hola")
    drain()
    assert lines(client, mid) == [(None, "Hola")]
