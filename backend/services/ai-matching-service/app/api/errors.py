"""One envelope for the matching errors: {"error": {"code", "message", "field?", "detail?"}}.

Only ``ServiceError`` is mapped here. The parse and erasure routes keep FastAPI's
default error bodies, which candidate-service's typed client is written against.
"""

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from app.schemas.errors import ErrorBody, ErrorResponse
from app.services.errors import (
    AuthenticationRequired,
    BelowThresholdConfirmation,
    DependencyUnavailable,
    Forbidden,
    NotFound,
    ServiceError,
)

_STATUS: list[tuple[type[ServiceError], int]] = [
    (AuthenticationRequired, status.HTTP_401_UNAUTHORIZED),
    (Forbidden, status.HTTP_403_FORBIDDEN),
    (NotFound, status.HTTP_404_NOT_FOUND),
    (BelowThresholdConfirmation, status.HTTP_409_CONFLICT),
    (DependencyUnavailable, status.HTTP_503_SERVICE_UNAVAILABLE),
]


async def _service_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ServiceError)
    status_code = next(
        (code for kind, code in _STATUS if isinstance(exc, kind)),
        status.HTTP_400_BAD_REQUEST,
    )
    body = ErrorResponse(
        error=ErrorBody(code=exc.code, message=exc.message, field=exc.field, detail=exc.detail)
    )
    headers = {"WWW-Authenticate": "Bearer"} if status_code == 401 else None
    return JSONResponse(
        body.model_dump(mode="json", exclude_none=True), status_code=status_code, headers=headers
    )


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ServiceError, _service_error)
