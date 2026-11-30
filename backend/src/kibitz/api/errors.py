"""Map every failure to one error shape: {"error": {"code": ..., "message": ...}}."""

import logging
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from kibitz.api.schemas import ErrorDetail, ErrorResponse
from kibitz.domain.errors import IndexUnavailableError, KibitzError, NoConfidentMatchError

logger = logging.getLogger(__name__)

# HTTP status for each domain error. Subclasses inherit their parent's status; default 400.
STATUS_BY_ERROR: dict[type[KibitzError], int] = {
    NoConfidentMatchError: HTTPStatus.NOT_FOUND,
    IndexUnavailableError: HTTPStatus.SERVICE_UNAVAILABLE,
}


def status_for(exc: KibitzError) -> int:
    for cls in type(exc).__mro__:
        if cls in STATUS_BY_ERROR:
            return STATUS_BY_ERROR[cls]
    return HTTPStatus.BAD_REQUEST


def error_response(status: int, code: str, message: str) -> JSONResponse:
    body = ErrorResponse(error=ErrorDetail(code=code, message=message))
    return JSONResponse(status_code=status, content=body.model_dump())


async def _kibitz_error(_: Request, exc: KibitzError) -> JSONResponse:
    return error_response(status_for(exc), exc.code, exc.message)


async def _http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
    code = HTTPStatus(exc.status_code).phrase.lower().replace(" ", "_")
    return error_response(exc.status_code, code, str(exc.detail))


async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    first = exc.errors()[0] if exc.errors() else {}
    where = ".".join(str(part) for part in first.get("loc", ()))
    message = f"{where}: {first.get('msg', 'invalid request')}" if where else "invalid request"
    return error_response(HTTPStatus.UNPROCESSABLE_ENTITY, "invalid_request", message)


async def _unhandled_error(_: Request, exc: Exception) -> JSONResponse:
    logger.exception("unhandled error", exc_info=exc)
    return error_response(HTTPStatus.INTERNAL_SERVER_ERROR, "internal_error", "Unexpected error.")


def register_error_handlers(app: FastAPI) -> None:
    # The decorator form accepts handlers typed for their specific exception class.
    app.exception_handler(KibitzError)(_kibitz_error)
    app.exception_handler(StarletteHTTPException)(_http_error)
    app.exception_handler(RequestValidationError)(_validation_error)
    app.exception_handler(Exception)(_unhandled_error)
