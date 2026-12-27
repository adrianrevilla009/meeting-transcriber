"""Vectores de significado con Ollama, y cómo se parte la conversación."""

import httpx
import pytest

from transcriber.adapters.outbound.embedding import ollama
from transcriber.application.ports import EmbedderUnavailable
from transcriber.bootstrap import get_embedder
from transcriber.domain.models import Segment
from transcriber.domain.passages import MAX_CHARS, split


def _segs(texts):
    return [Segment(id=i, meeting_id=1, source="mix", start=i, end=i + 1, text=t) for i, t in enumerate(texts, 1)]


def test_passages_hold_several_lines_and_overlap_by_one():
    texts = [f"{i:02d} " + "x" * 150 for i in range(10)]
    passages = split(_segs(texts))
    assert [p.segment_id for p in passages] == [1, 3, 5, 7, 9]
    assert all(len(p.text) <= MAX_CHARS for p in passages)
    assert all(any(t in p.text for p in passages) for t in texts)


def test_a_passage_is_never_only_the_repeated_line():
    long = "y" * MAX_CHARS
    assert [p.text for p in split(_segs(["a", long, "b"]))] == ["a", f"a {long}", f"{long} b"]
    assert split([]) == []


@pytest.fixture
def answer(env, set_env, monkeypatch):
    set_env("MT_ANALYZER", "ollama")
    calls = []

    def respond(response):
        def post(url, json, timeout):
            calls.append(json)
            if isinstance(response, Exception):
                raise response
            return response

        monkeypatch.setattr(ollama.httpx, "post", post)
        return calls

    return respond


def test_questions_and_documents_are_marked_as_the_model_expects(answer, set_env):
    calls = answer(httpx.Response(200, json={"embeddings": [[1, 2]]}))
    embedder = get_embedder()
    assert embedder.query("dinero") == [1, 2]
    embedder.documents(["hola"])
    assert [c["input"] for c in calls] == [["task: search result | query: dinero"], ["title: none | text: hola"]]
    set_env("MT_EMBEDDING_MODEL", "bge-m3")
    get_embedder().query("dinero")
    assert calls[-1] == {"model": "bge-m3", "input": ["dinero"]}


@pytest.mark.parametrize(
    ("response", "says"),
    [
        (httpx.Response(404), "ollama pull embeddinggemma"),
        (httpx.Response(500), "500"),
        (httpx.ConnectError("no"), "no responde"),
    ],
)
def test_says_what_is_missing(answer, response, says):
    answer(response)
    with pytest.raises(EmbedderUnavailable, match=says):
        get_embedder().query("x")


def test_can_be_turned_off(env, set_env):
    set_env("MT_ANALYZER", "ollama")
    set_env("MT_EMBEDDING_MODEL", "")
    assert get_embedder() is None
