"""Tareas, decisiones y fechas: nada pasa sin una cita literal de la transcripción."""

import json

import pytest

from transcriber.adapters.outbound.analysis.ollama import ITEMS_SCHEMA, OllamaAnalyzer
from transcriber.application.analysis import extract
from transcriber.domain.items import RawItem, find_quote, verified
from transcriber.domain.models import ItemKind, Segment

SAID = [
    "Buenos días a todos",
    "Marta tiene que enviar el contrato antes del viernes",
    "decidimos usar Postgres, y la entrega",
    "será el 15 de diciembre",
]
LINES = [Segment(id=i, meeting_id=1, source="mic", start=i, end=i + 1, text=t) for i, t in enumerate(SAID, 1)]


@pytest.mark.parametrize(
    ("quote", "line"),
    [
        ("Marta tiene que enviar el contrato", 2),
        ("MARTA TIENE QUE ENVIAR, el contrato!", 2),  # sin mirar mayúsculas ni puntuación
        ("Buenos dias a todos", 1),  # ni tildes
        ("y la entrega será el 15 de diciembre", 3),  # empieza en una frase y acaba en la siguiente
        ("Marta debe enviar el contrato", None),  # parecido no es literal
        ("arta tiene que enviar", None),  # palabras enteras
        ("el viernes", None),  # demasiado corta para demostrar nada
        ("", None),
    ],
)
def test_a_quote_is_found_only_when_it_was_said_word_by_word(quote, line):
    found = find_quote(quote, LINES)
    assert (found.id if found else None) == line


def test_a_short_quote_counts_when_it_is_a_whole_line():
    assert find_quote("Sí, vale", [Segment(id=9, meeting_id=1, source="mic", start=0, end=1, text="Sí. Vale.")]).id == 9


def raw(**changes):
    base = {"kind": "task", "text": "Enviar el contrato", "quote": "Marta tiene que enviar el contrato"}
    return RawItem(**{**base, **changes})


def test_keeps_what_is_backed_by_the_transcript():
    [item] = verified([raw(owner="Marta", due="antes del viernes")], LINES)
    assert (item.kind, item.segment_id, item.owner, item.due) == (ItemKind.task, 2, "Marta", "antes del viernes")


def test_drops_what_was_not_said():
    assert verified([raw(quote="Luis se encarga de todo esto"), raw(kind="chiste"), raw(text="  ")], LINES) == []
    [item] = verified([raw(owner="Luis", due="el lunes")], LINES)  # la tarea existe; quién y cuándo, no
    assert item.owner is None and item.due is None


def test_the_labels_of_the_speakers_are_valid_owners():
    assert verified([raw(owner="Yo")], LINES, names=["Yo", "Otros"])[0].owner == "Yo"


def test_the_same_point_is_kept_once():
    assert len(verified([raw(), raw(text="enviar el CONTRATO"), raw(kind="date")], LINES)) == 2


class Analyzer:
    def __init__(self, *answers):
        self.answers, self.seen = list(answers), []

    def extract(self, window):
        self.seen.append(window)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def test_extract_says_who_speaks_and_survives_an_unreadable_answer(set_env, env):
    set_env("MT_ANALYSIS_WINDOW_CHARS", "90")
    analyzer = Analyzer(ValueError("ilegible"), [raw()], [], [], [])
    assert [i.text for i in extract(LINES, analyzer)] == ["Enviar el contrato"]
    assert analyzer.seen[0].startswith("Yo: Buenos días")


def test_ollama_is_forced_to_answer_with_the_schema(env, monkeypatch):
    analyzer = OllamaAnalyzer()
    asked = []
    answer = {"kind": "task", "text": "t", "quote": "q", "owner": None, "due": None}

    def chat(system, user, schema):
        asked.append(schema)
        return json.dumps({"items": [answer]})

    monkeypatch.setattr(analyzer, "_chat", chat)
    assert analyzer.extract("Yo: hola") == [RawItem(**answer)]
    assert asked == [ITEMS_SCHEMA]


@pytest.mark.parametrize("answer", ["no es json", "{}", '{"items": ["a"]}', '{"items": 3}'])
def test_an_answer_without_the_right_shape_is_a_value_error(env, monkeypatch, answer):
    analyzer = OllamaAnalyzer()
    monkeypatch.setattr(analyzer, "_chat", lambda *_: answer)
    with pytest.raises(ValueError):
        analyzer.extract("x")
