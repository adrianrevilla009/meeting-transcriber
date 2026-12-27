"""Reconocer la misma voz en trozos distintos."""

import hashlib
import io
import sys
import tarfile
from types import SimpleNamespace

import httpx
import pytest

from transcriber.adapters.outbound.diarization import sherpa
from transcriber.bootstrap import get_diarizer
from transcriber.domain.models import Segment
from transcriber.domain.speakers import Speaker, Voice, label, recognize, who

ANA, LUIS = (1.0, 0.0, 0.1), (0.0, 1.0, 0.1)


def voice(print_, *turns):
    return Voice(turns=turns or ((0.0, 5.0),), print=print_)


def test_voices_are_numbered_as_they_appear_and_recognized_later():
    numbers, known = recognize([voice(ANA, (0, 6)), voice(LUIS, (6, 10))], [])
    assert numbers == [1, 2]
    numbers, known = recognize([voice((0.1, 0.9, 0.2)), voice((0.0, 0.0, 1.0))], known)
    assert numbers == [2, 3] and [s.number for s in known] == [1, 2, 3]


def test_a_short_unknown_voice_is_nobody_but_a_short_known_one_is_recognized():
    _, known = recognize([voice(ANA)], [])
    numbers, after = recognize([voice(ANA, (0, 0.5)), voice(LUIS, (1, 1.8))], known)
    assert numbers == [1, None] and len(after) == 1


def test_what_lasts_longer_weighs_more_in_the_voiceprint():
    _, [ana] = recognize([voice(ANA, (0, 20))], [])
    _, [after] = recognize([voice((0.8, 0.6, 0.0), (0, 2))], [ana])
    assert after.voiceprint[0] / after.voiceprint[1] > 10


def test_the_name_given_by_a_person_is_kept_and_forgotten_prints_match_nobody():
    numbers, known = recognize([voice(ANA)], [Speaker(1, "Ana", ANA)])
    assert numbers == [1] and known[0].name == "Ana"
    numbers, _ = recognize([voice(ANA)], [Speaker(1, "Ana")])
    assert numbers == [2]


def test_a_line_belongs_to_whoever_speaks_most_in_it():
    voices = [voice(ANA, (0, 3), (8, 9)), voice(LUIS, (3, 8))]
    assert who(0, 4, voices, [1, 2]) == 1
    assert who(2, 9, voices, [1, 2]) == 2
    assert who(20, 21, voices, [1, 2]) is None  # nadie: silencio
    assert who(3, 8, voices, [1, None]) is None


def test_labels():
    line = Segment(id=1, meeting_id=1, source="system", start=0, end=1, text="x", speaker=2)
    assert label(line, [Speaker(1), Speaker(2)]) == "Persona 2"
    assert label(line, [Speaker(1), Speaker(2, "Marta")]) == "Marta"
    assert label(line, [Speaker(2)]) == "Otros"  # una sola voz: no hay nada que distinguir
    assert label(line, []) == "Otros"


# ------------------------------------------------------------------ sherpa-onnx
def test_without_models_nobody_is_told_apart(env, set_env, tmp_path):
    set_env("MT_TRANSCRIBER", "faster-whisper")
    set_env("MT_WHISPER_MODELS_DIR", str(tmp_path / "models"))
    assert get_diarizer() is None
    set_env("MT_SPEAKERS", "false")
    assert get_diarizer() is None


def serve(monkeypatch, files):
    def get(url, **_):
        return httpx.Response(200, content=files[url], request=httpx.Request("GET", url))

    monkeypatch.setattr(sherpa.httpx, "get", get)


def test_downloads_the_models_and_checks_them(monkeypatch, tmp_path):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:bz2") as tar:
        info = tarfile.TarInfo(sherpa.TURNS_MEMBER)
        info.size = 5
        tar.addfile(info, io.BytesIO(b"turns"))
    files = {sherpa.TURNS_URL: buffer.getvalue(), sherpa.PRINTS_URL: b"prints"}
    serve(monkeypatch, files)
    with pytest.raises(ValueError, match="no es el archivo esperado"):
        sherpa.download(tmp_path)
    assert not sherpa.installed(tmp_path)

    monkeypatch.setattr(sherpa, "SHA256", {url: hashlib.sha256(data).hexdigest() for url, data in files.items()})
    sherpa.download(tmp_path)
    assert sherpa.installed(tmp_path) and (tmp_path / "speakers/turns.onnx").read_bytes() == b"turns"


def test_groups_the_turns_of_each_voice(monkeypatch, tmp_path):
    turns = [SimpleNamespace(speaker=s, start=a, end=b) for s, a, b in ((0, 0, 2), (1, 2, 3), (0, 3, 4))]
    heard = []

    class Stream:
        def accept_waveform(self, rate, audio):
            heard.append(len(audio) / rate)

        def input_finished(self):
            pass

    anything = SimpleNamespace
    library = SimpleNamespace(
        SpeakerEmbeddingExtractorConfig=lambda **_: None,
        OfflineSpeakerSegmentationPyannoteModelConfig=lambda **_: None,
        OfflineSpeakerSegmentationModelConfig=lambda **_: None,
        FastClusteringConfig=lambda **_: None,
        OfflineSpeakerDiarizationConfig=lambda **_: None,
        SpeakerEmbeddingExtractor=lambda _: anything(create_stream=Stream, compute=lambda _: [0.5, 0.5]),
        OfflineSpeakerDiarization=lambda _: anything(process=lambda _: anything(sort_by_start_time=lambda: turns)),
    )
    monkeypatch.setitem(sys.modules, "sherpa_onnx", library)
    decode = SimpleNamespace(decode_audio=lambda *_, **__: [0.0] * 16000 * 5)
    monkeypatch.setitem(sys.modules, "faster_whisper", SimpleNamespace(audio=decode))
    monkeypatch.setitem(sys.modules, "faster_whisper.audio", decode)
    voices = sherpa.SherpaDiarizer(tmp_path).voices(tmp_path / "a.wav")
    assert [v.turns for v in voices] == [((0, 2), (3, 4)), ((2, 3),)]
    assert heard == [2, 1, 1] and voices[0].print == (0.5, 0.5)
