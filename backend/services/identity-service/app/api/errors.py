"""One error envelope for every failure.

``{"error": {"code", "message", "field", "fields"[, "current_state"]}}``: ``field`` is
the first offending field and ``fields`` lists all of them (referrers-and-jobs D16).
"""

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.schemas.errors import ErrorBody, ErrorResponse
from app.services.auth_provider.google import GoogleUnavailable
from app.services.errors import (
    AuthenticationRequired,
    Conflict,
    Forbidden,
    InvalidToken,
    NotFound,
    ServiceError,
    StateConflict,
    ValidationFailed,
)

_STATUS: list[tuple[type[ServiceError], int]] = [
    (ValidationFailed, status.HTTP_422_UNPROCESSABLE_CONTENT),
    (AuthenticationRequired, status.HTTP_401_UNAUTHORIZED),
    (Forbidden, status.HTTP_403_FORBIDDEN),
    (Conflict, status.HTTP_409_CONFLICT),
    (InvalidToken, status.HTTP_400_BAD_REQUEST),
    (NotFound, status.HTTP_404_NOT_FOUND),
]


def error_response(
    status_code: int,
    code: str,
    message: str,
    field: str | None = None,
    headers: dict[str, str] | None = None,
    *,
    fields: list[str] | None = None,
    current_state: str | None = None,
) -> JSONResponse:
    if fields is None:
        fields = [field] if field else []
    error = ErrorBody(
        code=code,
        message=message,
        field=field if field is not None else (fields[0] if fields else None),
        fields=fields,
        current_state=current_state,
    )
    payload = ErrorResponse(error=error).model_dump()
    if current_state is None:
        del payload["error"]["current_state"]
    return JSONResponse(payload, status_code=status_code, headers=headers)


async def _service_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ServiceError)
    status_code = next(
        (code for kind, code in _STATUS if isinstance(exc, kind)),
        status.HTTP_400_BAD_REQUEST,
    )
    headers = {"WWW-Authenticate": "Bearer"} if status_code == 401 else None
    current_state = exc.current_state if isinstance(exc, StateConflict) else None
    return error_response(
        status_code, exc.code, exc.message, exc.field, headers, current_state=current_state
    )


async def _validation_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    errors = exc.errors()
    first = errors[0] if errors else {}
    fields: list[str] = []
    for error in errors:
        name = _field_name(error.get("loc", ()))
        if name is not None and name not in fields:
            fields.append(name)
    return error_response(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        ValidationFailed.code,
        str(first.get("msg", ValidationFailed.message)),
        _field_name(first.get("loc", ())),
        fields=fields,
    )


def _field_name(loc: object) -> str | None:
    """The last named part of a validation location, or None for the body itself."""
    if not isinstance(loc, tuple | list):
        return None
    parts = [part for part in loc if isinstance(part, str)]
    return parts[-1] if parts and parts[-1] != "body" else None


async def _http_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    headers = dict(exc.headers) if exc.headers else None
    return error_response(exc.status_code, "http_error", str(exc.detail), headers=headers)


async def _google_unavailable(_: Request, exc: Exception) -> JSONResponse:
    """Google could not be reached; email and password still work (google-sign-in 7.2)."""
    return error_response(
        status.HTTP_503_SERVICE_UNAVAILABLE,
        "google_unavailable",
        "Google is not answering right now. Please try again, or sign in with your email.",
    )


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(GoogleUnavailable, _google_unavailable)
    app.add_exception_handler(ServiceError, _service_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(StarletteHTTPException, _http_error)
