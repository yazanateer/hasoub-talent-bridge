"""One envelope for the matching errors: {"error": {"code", "message", "field?", "detail?"}}.

``ServiceError`` is mapped here, and request validation errors of the matching
and insights routes. The parse and erasure routes keep FastAPI's default error bodies, which
candidate-service's typed client is written against.
"""

from fastapi import FastAPI, Request, status
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.schemas.errors import ErrorBody, ErrorResponse
from app.services.errors import (
    AssistantDisabled,
    AssistantUnavailable,
    AuthenticationRequired,
    BelowThresholdConfirmation,
    DailyLimitReachedError,
    DependencyUnavailable,
    Forbidden,
    InvalidCourseTitle,
    InvalidCourseUrl,
    NotFound,
    QuestionEmptyError,
    QuestionTooLongError,
    ServiceError,
    TooManyCourseLinks,
    UnknownSkill,
)

# Routes with these tags answer request validation errors in the envelope.
_ENVELOPE_TAGS = frozenset({"matching", "insights", "job-alerts", "assistant"})

_STATUS: list[tuple[type[ServiceError], int]] = [
    (AuthenticationRequired, status.HTTP_401_UNAUTHORIZED),
    (Forbidden, status.HTTP_403_FORBIDDEN),
    (NotFound, status.HTTP_404_NOT_FOUND),
    (BelowThresholdConfirmation, status.HTTP_409_CONFLICT),
    # skill-gap-insights 5.1, 5.3
    (InvalidCourseUrl, status.HTTP_422_UNPROCESSABLE_CONTENT),
    (InvalidCourseTitle, status.HTTP_422_UNPROCESSABLE_CONTENT),
    (UnknownSkill, status.HTTP_422_UNPROCESSABLE_CONTENT),
    (TooManyCourseLinks, status.HTTP_409_CONFLICT),
    (DependencyUnavailable, status.HTTP_503_SERVICE_UNAVAILABLE),
    # ai-help-assistant, "Error Handling"
    (AssistantDisabled, status.HTTP_404_NOT_FOUND),
    (QuestionEmptyError, status.HTTP_422_UNPROCESSABLE_CONTENT),
    (QuestionTooLongError, status.HTTP_422_UNPROCESSABLE_CONTENT),
    (DailyLimitReachedError, status.HTTP_429_TOO_MANY_REQUESTS),
    (AssistantUnavailable, status.HTTP_503_SERVICE_UNAVAILABLE),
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


async def _validation_error(request: Request, exc: Exception) -> JSONResponse:
    """422 in the envelope, naming the field, on the matching and insights routes (5.8).

    The parse and erasure routes keep FastAPI's default body, which
    candidate-service's client reads; the other routes carry a tag.
    """
    assert isinstance(exc, RequestValidationError)
    route = request.scope.get("route")
    if _ENVELOPE_TAGS.isdisjoint(getattr(route, "tags", None) or []):
        return await request_validation_exception_handler(request, exc)
    errors = exc.errors()
    first = errors[0] if errors else {}
    # loc is ("body" | "query" | "path", "<field>", ...): the first name is the field.
    names = [part for part in first.get("loc", ()) if isinstance(part, str)]
    field = names[1] if len(names) > 1 else (names[0] if names else None)
    body = ErrorResponse(
        error=ErrorBody(
            code="validation_error",
            message=str(first.get("msg", "The request is not valid.")),
            field=field,
        )
    )
    return JSONResponse(
        body.model_dump(mode="json", exclude_none=True),
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
    )


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ServiceError, _service_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
