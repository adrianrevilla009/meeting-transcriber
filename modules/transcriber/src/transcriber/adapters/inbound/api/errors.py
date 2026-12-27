"""Todos los errores salen con el mismo formato: `application/problem+json` (RFC 9457), con el motivo en `detail`."""

from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from transcriber.domain.errors import NotAllowedNow, NotAvailable, NotFound


class Problem(BaseModel):
    title: str
    status: int
    detail: str


PROBLEMS: dict[int | str, dict[str, Any]] = {
    "4XX": {"description": "Error", "content": {"application/problem+json": {"schema": Problem.model_json_schema()}}}
}


def problem(status: int, detail: str) -> JSONResponse:
    body = Problem(title=HTTPStatus(status).phrase, status=status, detail=detail)
    return JSONResponse(body.model_dump(), status, media_type="application/problem+json")


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(NotFound)
    async def not_found(_: Request, exc: NotFound) -> JSONResponse:
        return problem(404, str(exc))

    @app.exception_handler(NotAvailable)
    async def not_available(_: Request, exc: NotAvailable) -> JSONResponse:
        return problem(503, str(exc))

    @app.exception_handler(NotAllowedNow)
    async def not_allowed(_: Request, exc: NotAllowedNow) -> JSONResponse:
        return problem(409, str(exc))

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, exc: HTTPException) -> JSONResponse:
        return problem(exc.status_code, str(exc.detail))

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
        fields = (f"{'.'.join(str(p) for p in e['loc'][1:]) or 'petición'}: {e['msg']}" for e in exc.errors())
        return problem(422, "; ".join(fields))
