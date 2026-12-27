"""Guarda las preguntas y respuestas en el módulo 1 (GET y PUT /meetings/{id}/questions), junto a su reunión."""

import httpx

from realtime_assistant.adapters.outbound.http_egress import EgressBlocked, make_client
from realtime_assistant.domain.entities import ArchivedQuestion, Question, QuestionOrigin
from realtime_assistant.domain.errors import MeetingNotFound, TranscriberUnavailable


class HttpQuestionArchive:
    def __init__(self, base_url: str, token: str, *, client: httpx.AsyncClient | None = None, timeout: float = 10.0):
        self._base_url = base_url.rstrip("/")
        self._token = token
        self._client = make_client(self._base_url, client, timeout)

    async def load(self, meeting_id: int) -> list[ArchivedQuestion]:
        response = await self._call("GET", meeting_id)
        try:
            return [
                ArchivedQuestion(
                    Question(q["key"], meeting_id, q["text"], float(q["ts"]), QuestionOrigin(q["origin"]), 1.0),
                    q["answer"],
                )
                for q in response.json()
            ]
        except (ValueError, KeyError, TypeError) as exc:
            raise TranscriberUnavailable("Respuesta inesperada del transcriber") from exc

    async def save(self, question: Question, answer: str | None) -> None:
        body = {"text": question.text, "ts": question.ts, "origin": question.origin.value, "answer": answer}
        await self._call("PUT", question.meeting_id, f"/{question.id}", body)

    async def _call(self, method: str, meeting_id: int, path: str = "", body: object = None) -> httpx.Response:
        try:
            response = await self._client.request(
                method,
                f"{self._base_url}/meetings/{meeting_id}/questions{path}",
                json=body,
                headers={"Authorization": f"Bearer {self._token}"},
            )
        except (httpx.HTTPError, EgressBlocked) as exc:
            raise TranscriberUnavailable("No se alcanza el transcriber") from exc
        if response.status_code == 404:
            raise MeetingNotFound(str(meeting_id))
        if response.is_error:
            raise TranscriberUnavailable(f"El transcriber respondió {response.status_code}")
        return response
