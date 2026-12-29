"""Las formas de preguntar a Claude que se comparan. Cada una devuelve el texto según llega."""

import json
import os
import shutil
import subprocess  # nosec B404
import tempfile
from collections.abc import Iterator
from typing import IO, Any, Self

import httpx

KEYS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")


class RouteUnavailable(Exception):
    """Esta forma no se puede medir aquí; el mensaje dice qué falta."""


def delta(event: dict[str, Any]) -> str:
    """El texto nuevo de un evento de streaming de la API, si lo trae (pensar no cuenta: no se ve)."""
    piece = event.get("delta") or {}
    return str(piece.get("text", "")) if piece.get("type") == "text_delta" else ""


class ClaudeCode:
    """`claude -p` con la sesión de tu plan. `keep_open` deja el proceso esperando entre una pregunta y otra."""

    def __init__(self, model: str, system: str, *, keep_open: bool, command: str = "claude"):
        found = shutil.which(command)
        if not found:
            raise RouteUnavailable("instala Claude Code y entra con `claude`")
        self._keep_open = keep_open
        self._command = [found, "-p", "--model", model, "--system-prompt", system, "--tools", ""]
        self._command += ["--strict-mcp-config", "--setting-sources", "", "--no-session-persistence", "--verbose"]
        self._command += ["--input-format", "stream-json", "--output-format", "stream-json"]
        self._command.append("--include-partial-messages")
        # Con una clave en el entorno, `claude` la usaría (de pago) en lugar del plan. Pensar retrasa la respuesta.
        self._env = {k: v for k, v in os.environ.items() if k not in KEYS} | {"MAX_THINKING_TOKENS": "0"}
        self._folder = tempfile.TemporaryDirectory()  # vacía: sin CLAUDE.md ni otros ficheros que cargar
        self._process: subprocess.Popen[str] | None = None

    def __enter__(self) -> Self:
        if self._keep_open:
            self._process = self._start()
        return self

    def __exit__(self, *_: object) -> None:
        self._stop()
        self._folder.cleanup()

    def ask(self, question: str) -> Iterator[str]:
        self._process = process = self._process or self._start()
        message = {"type": "user", "message": {"role": "user", "content": question}}
        try:
            _pipe(process.stdin).write(json.dumps(message) + "\n")
            _pipe(process.stdin).flush()
        except OSError as e:
            raise RouteUnavailable("`claude` se cerró al arrancar; pruébalo a mano") from e
        for line in _pipe(process.stdout):
            event = json.loads(line) if line.startswith("{") else {}
            if event.get("type") == "stream_event" and (text := delta(event["event"])):
                yield text
            if event.get("type") == "result":
                if event.get("is_error"):
                    raise RouteUnavailable(str(event.get("result") or "`claude` devolvió un error")[:150])
                break
        else:
            raise RouteUnavailable("`claude` se cerró sin contestar; pruébalo a mano")
        if not self._keep_open:
            self._stop()

    def _start(self) -> subprocess.Popen[str]:
        return subprocess.Popen(  # noqa: S603  # nosec B603
            self._command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            env=self._env,
            cwd=self._folder.name,
        )

    def _stop(self) -> None:
        if process := self._process:
            process.kill()
            process.communicate()
            self._process = None


def _pipe(stream: IO[str] | None) -> IO[str]:
    if stream is None:
        raise RouteUnavailable("no se puede hablar con `claude`")
    return stream


class Api:
    """La API directa, con clave y de pago. La conexión queda abierta entre preguntas."""

    def __init__(self, model: str, system: str, *, client: httpx.Client | None = None):
        key = os.environ.get(KEYS[0], "")
        if not key:
            raise RouteUnavailable("define ANTHROPIC_API_KEY (es de pago, aparte del plan)")
        self._body = {"model": model, "system": system, "max_tokens": 400, "stream": True}
        self._body["thinking"] = {"type": "disabled"}
        self._headers = {"x-api-key": key, "anthropic-version": "2023-06-01"}
        self._client = client or httpx.Client(timeout=60)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self._client.close()

    def ask(self, question: str) -> Iterator[str]:
        body = {**self._body, "messages": [{"role": "user", "content": question}]}
        url = "https://api.anthropic.com/v1/messages"
        try:
            with self._client.stream("POST", url, json=body, headers=self._headers) as response:
                if response.is_error:
                    raise RouteUnavailable(f"la API respondió {response.status_code}")
                for line in response.iter_lines():
                    if line.startswith("data:") and (text := delta(json.loads(line[5:]))):
                        yield text
        except httpx.HTTPError as e:
            raise RouteUnavailable(f"la API no responde ({type(e).__name__})") from e
