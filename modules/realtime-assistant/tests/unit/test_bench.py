import json
import sys
from pathlib import Path

import httpx
import pytest

from bench.answers import measure_claude, measure_matching
from bench.matching import Words, cosine
from bench.routes import Api, ClaudeCode, RouteUnavailable

FAKE_CLAUDE = """#!{python}
import json, os, sys
for line in sys.stdin:
    asked = json.loads(line)["message"]["content"]
    text = f"{{os.getpid()}} {{'ANTHROPIC_API_KEY' in os.environ}} {{asked}}"
    for kind, key in (("thinking_delta", "thinking"), ("text_delta", "text")):
        event = {{"type": "content_block_delta", "delta": {{"type": kind, key: text}}}}
        print(json.dumps({{"type": "stream_event", "event": event}}), flush=True)
    print(json.dumps({{"type": "result", "is_error": asked == "falla", "result": "sin sesión"}}), flush=True)
"""


@pytest.fixture
def claude(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "clave")
    script = tmp_path / "claude"
    script.write_text(FAKE_CLAUDE.format(python=sys.executable), encoding="utf-8")
    script.chmod(0o755)
    return str(script)


def ask(route: ClaudeCode | Api, question: str) -> list[str]:
    return "".join(route.ask(question)).split(" ", 2)


def test_the_plan_never_uses_the_paid_key_and_ignores_thinking(claude: str) -> None:
    with ClaudeCode("m", "s", keep_open=False, command=claude) as route:
        assert ask(route, "¿Qué tal?")[1:] == ["False", "¿Qué tal?"]


def test_keeping_it_open_reuses_the_process(claude: str) -> None:
    with ClaudeCode("m", "s", keep_open=True, command=claude) as route:
        assert ask(route, "una")[0] == ask(route, "dos")[0]
    with ClaudeCode("m", "s", keep_open=False, command=claude) as route:
        assert ask(route, "una")[0] != ask(route, "dos")[0]


def test_says_why_a_route_cannot_be_measured(claude: str, monkeypatch: pytest.MonkeyPatch) -> None:
    with ClaudeCode("m", "s", keep_open=True, command=claude) as route, pytest.raises(RouteUnavailable, match="sesión"):
        ask(route, "falla")
    with pytest.raises(RouteUnavailable, match="instala"):
        ClaudeCode("m", "s", keep_open=True, command="no-existe")
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    with pytest.raises(RouteUnavailable, match="ANTHROPIC_API_KEY"):
        Api("m", "s")


def test_api_streams_text_without_thinking_nor_temperature(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "clave")
    sent = {}

    def answer(request: httpx.Request) -> httpx.Response:
        sent.update(json.loads(request.content))
        event = {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Hola"}}
        return httpx.Response(200, text=f"event: x\ndata: {json.dumps(event)}\n\n")

    with Api("m", "s", client=httpx.Client(transport=httpx.MockTransport(answer))) as route:
        assert "".join(route.ask("¿Qué tal?")) == "Hola"
    assert sent["thinking"] == {"type": "disabled"}
    assert "temperature" not in sent


def test_words_ignore_accents_endings_and_filler() -> None:
    words = Words(["¿De qué proyecto estás más orgulloso?", "¿Cuánto quieres ganar?"])
    proud, salary = words.scores("Bueno, dime, ¿de qué te sientes ORGULLOSA?")
    assert proud > 0.3 > salary
    assert words.scores("¿Y tú?") == [0.0, 0.0]


def test_cosine_of_nothing_is_zero() -> None:
    assert cosine([1, 0], [2, 0]) == 1
    assert cosine([0, 0], [1, 0]) == 0


def test_counts_as_sure_only_what_beats_every_wrong_match() -> None:
    scores = {"bien": [0.9, 0.1], "justa": [0.4, 0.1], "otra cosa": [0.5, 0.2]}
    said = [("bien", "a"), ("justa", "a"), ("otra cosa", None)]
    row = measure_matching("x", scores.__getitem__, ["a", "b"], said)
    assert "| 2/2 | 2/2 | 1/2 (parecido > 0.50) |" in row


def test_measures_every_question_after_a_warm_up(claude: str) -> None:
    first, done, answers = measure_claude(ClaudeCode("m", "s", keep_open=True, command=claude), 2)
    assert len(first) == len(done) == 10
    assert len(answers) == 5
    assert all(f <= d for f, d in zip(first, done, strict=True))
