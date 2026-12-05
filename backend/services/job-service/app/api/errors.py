"""One error envelope for every failure.

``{"error": {"code", "message", "field", "fields"[, "current_status"]}}``. Messages
are fixed strings: no internal address, peer body or job text ever appears. Every
not-found case has an identical body (referrers-and-jobs 11.5).
"""

import logging

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.schemas.errors import ErrorBody, ErrorResponse
from app.services.errors import (
    AuthenticationRequired,
    DependencyUnavailable,
    Forbidden,
    NotFound,
    OperationNotSupported,
    ServiceError,
    SourceConflict,
    StatusConflict,
    ThreadWriteFailed,
    TooManyJobs,
    TooManyRequests,
    ValidationFailed,
)

logger = logging.getLogger(__name__)

_STATUS: list[tuple[type[ServiceError], int]] = [
    (ValidationFailed, status.HTTP_422_UNPROCESSABLE_CONTENT),
    (AuthenticationRequired, status.HTTP_401_UNAUTHORIZED),
    (Forbidden, status.HTTP_403_FORBIDDEN),
    (NotFound, status.HTTP_404_NOT_FOUND),
    (StatusConflict, status.HTTP_409_CONFLICT),
    (SourceConflict, status.HTTP_409_CONFLICT),
    (DependencyUnavailable, status.HTTP_503_SERVICE_UNAVAILABLE),
    (ThreadWriteFailed, status.HTTP_503_SERVICE_UNAVAILABLE),
    (OperationNotSupported, status.HTTP_405_METHOD_NOT_ALLOWED),
    (TooManyRequests, status.HTTP_429_TOO_MANY_REQUESTS),
    (TooManyJobs, status.HTTP_413_CONTENT_TOO_LARGE),
]


def error_response(
    status_code: int,
    code: str,
    message: str,
    *,
    fields: list[str] | None = None,
    current_status: str | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    fields = fields or []
    body = ErrorBody(
        code=code,
        message=message,
        field=fields[0] if fields else None,
        fields=fields,
        current_status=current_status,
    )
    payload = ErrorResponse(error=body).model_dump()
    if current_status is None:
        del payload["error"]["current_status"]
    return JSONResponse(payload, status_code=status_code, headers=headers)


async def _service_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ServiceError)
    status_code = next(
        (code for kind, code in _STATUS if isinstance(exc, kind)),
        status.HTTP_400_BAD_REQUEST,
    )
    headers: dict[str, str] | None = None
    if status_code == 401:
        headers = {"WWW-Authenticate": "Bearer"}
    elif isinstance(exc, TooManyRequests):
        headers = {"Retry-After": str(exc.retry_after_seconds)}
    return error_response(
        status_code,
        exc.code,
        exc.message,
        fields=exc.fields if isinstance(exc, ValidationFailed) else None,
        current_status=exc.current_status if isinstance(exc, StatusConflict) else None,
        headers=headers,
    )


def _field_name(loc: object) -> str | None:
    """The last named part of a validation location; None for the body itself."""
    if not isinstance(loc, tuple | list):
        return None
    parts = [part for part in loc if isinstance(part, str)]
    return parts[-1] if parts and parts[-1] != "body" else None


async def _validation_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    errors = exc.errors()
    fields: list[str] = []
    for error in errors:
        name = _field_name(error.get("loc", ()))
        if name is not None and name not in fields:
            fields.append(name)
    message = str(errors[0].get("msg", ValidationFailed.message)) if errors else ""
    return error_response(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        ValidationFailed.code,
        message or ValidationFailed.message,
        fields=fields,
    )


async def _http_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    headers = dict(exc.headers) if exc.headers else None
    code = "not_found" if exc.status_code == 404 else "http_error"
    return error_response(exc.status_code, code, str(exc.detail), headers=headers)


async def _unhandled_error(_: Request, exc: Exception) -> JSONResponse:
    logger.exception("unhandled error", exc_info=exc)
    return error_response(
        status.HTTP_500_INTERNAL_SERVER_ERROR, "internal_error", "An unexpected error occurred."
    )


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ServiceError, _service_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(StarletteHTTPException, _http_error)
    app.add_exception_handler(Exception, _unhandled_error)
