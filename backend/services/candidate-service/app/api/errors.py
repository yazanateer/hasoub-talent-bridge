"""One error envelope for every failure: {"error": {"code", "message", "field", ...}}."""

from datetime import datetime

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.schemas.errors import ErrorBody, ErrorResponse
from app.services.errors import (
    AuditUnavailable,
    AuthenticationRequired,
    Conflict,
    CoolingPeriodActive,
    CvFileTooLarge,
    CvStatusConflict,
    DeletionConflict,
    DependencyUnavailable,
    ErasureStorageFailed,
    Forbidden,
    NotFound,
    OperationNotSupported,
    ParseTransitionNotPermitted,
    SchedulingConflict,
    ServiceError,
    ThreadWriteFailed,
    TransitionNotPermitted,
    ValidationFailed,
)

_STATUS: list[tuple[type[ServiceError], int]] = [
    (ValidationFailed, status.HTTP_422_UNPROCESSABLE_CONTENT),
    (AuthenticationRequired, status.HTTP_401_UNAUTHORIZED),
    (Forbidden, status.HTTP_403_FORBIDDEN),
    (NotFound, status.HTTP_404_NOT_FOUND),
    (Conflict, status.HTTP_409_CONFLICT),
    (DependencyUnavailable, status.HTTP_503_SERVICE_UNAVAILABLE),
    (AuditUnavailable, status.HTTP_503_SERVICE_UNAVAILABLE),
    (ThreadWriteFailed, status.HTTP_503_SERVICE_UNAVAILABLE),
    (OperationNotSupported, status.HTTP_405_METHOD_NOT_ALLOWED),
    (ErasureStorageFailed, status.HTTP_502_BAD_GATEWAY),
]


def error_response(
    status_code: int,
    code: str,
    message: str,
    *,
    field: str | None = None,
    fields: list[str] | None = None,
    earliest_permitted_at: datetime | None = None,
    max_file_size_bytes: int | None = None,
    parse_status: str | None = None,
    current_status: str | None = None,
    deletion_status: str | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body = ErrorResponse(
        error=ErrorBody(
            code=code,
            message=message,
            field=field,
            fields=fields,
            earliest_permitted_at=earliest_permitted_at,
            max_file_size_bytes=max_file_size_bytes,
            parse_status=parse_status,
            current_status=current_status,
            deletion_status=deletion_status,
        )
    )
    return JSONResponse(
        body.model_dump(mode="json", exclude_none=True), status_code=status_code, headers=headers
    )


async def _service_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ServiceError)
    status_code = next(
        (code for kind, code in _STATUS if isinstance(exc, kind)),
        status.HTTP_400_BAD_REQUEST,
    )
    headers = {"WWW-Authenticate": "Bearer"} if status_code == 401 else None
    earliest = exc.earliest if isinstance(exc, CoolingPeriodActive) else None
    max_bytes = exc.max_bytes if isinstance(exc, CvFileTooLarge) else None
    parse_status = (
        exc.current.value
        if isinstance(exc, CvStatusConflict | ParseTransitionNotPermitted)
        else None
    )
    current_status: str | None = None
    if isinstance(exc, SchedulingConflict):
        current_status = exc.current_status
    elif isinstance(exc, TransitionNotPermitted):
        current_status = exc.current.value
    deletion_status = exc.current.value if isinstance(exc, DeletionConflict) else None
    return error_response(
        status_code,
        exc.code,
        exc.message,
        field=exc.field,
        fields=exc.fields if isinstance(exc, ValidationFailed) else None,
        earliest_permitted_at=earliest,
        max_file_size_bytes=max_bytes,
        parse_status=parse_status,
        current_status=current_status,
        deletion_status=deletion_status,
        headers=headers,
    )


async def _validation_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    errors = exc.errors()
    fields: list[str] = []
    for error in errors:
        # loc is ("body", "<field>", ...); report the top-level body field.
        loc = [part for part in error.get("loc", ()) if isinstance(part, str)]
        name = loc[1] if len(loc) > 1 and loc[0] == "body" else (loc[-1] if loc else None)
        if name and name != "body" and name not in fields:
            fields.append(name)
    first = errors[0] if errors else {}
    return error_response(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        ValidationFailed.code,
        str(first.get("msg", ValidationFailed.message)),
        field=fields[0] if fields else None,
        fields=fields or None,
    )


async def _http_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    headers = dict(exc.headers) if exc.headers else None
    return error_response(exc.status_code, "http_error", str(exc.detail), headers=headers)


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ServiceError, _service_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(StarletteHTTPException, _http_error)
