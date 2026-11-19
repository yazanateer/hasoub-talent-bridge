"""Opaque Message_Cursor, page tokens and request-body parsing for Referrer_Threads
(threads Requirements 8.3 to 8.5, 13.5, 20.3, 20.7, 20.11).

job-service's own implementation of the cursor pattern; nothing is shared with
candidate-service (19.3). A cursor names one Message by (thread id, position)
and is valid only for that thread. A page token is bound to the list it came
from (``scope``) and to its last entry.
"""

import base64
import binascii
import uuid

from pydantic import BaseModel, ValidationError

from app.schemas.referrer_thread import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE
from app.services.errors import ValidationFailed

_CURSOR_PREFIX = "m1"
_TOKEN_PREFIX = "t1"


def _encode(raw: str) -> str:
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def _decode(token: str) -> str:
    try:
        return base64.urlsafe_b64decode(token + "=" * (-len(token) % 4)).decode()
    except (ValueError, binascii.Error, UnicodeDecodeError) as exc:
        raise ValueError("undecodable") from exc


def encode_cursor(thread_id: uuid.UUID, position: int) -> str:
    return _encode(f"{_CURSOR_PREFIX}|{thread_id}|{position}")


def decode_cursor(cursor: str, *, thread_id: uuid.UUID, message_count: int) -> int:
    try:
        prefix, raw_thread, raw_position = _decode(cursor).split("|")
        position = int(raw_position)
        if prefix != _CURSOR_PREFIX or uuid.UUID(raw_thread) != thread_id:
            raise ValueError("foreign")
    except ValueError as exc:
        raise ValidationFailed(["cursor"], "The cursor is invalid.") from exc
    if not 1 <= position <= message_count:
        raise ValidationFailed(["cursor"], "The cursor is invalid.")
    return position


def encode_page_token(scope: str, *parts: str) -> str:
    return _encode("|".join([_TOKEN_PREFIX, scope, *parts]))


def decode_page_token(token: str, *, scope: str, parts: int) -> list[str]:
    """The ``parts`` values a token resumes after, for this list only (20.11)."""
    try:
        prefix, raw_scope, *values = _decode(token).split("|")
        if prefix != _TOKEN_PREFIX or raw_scope != scope or len(values) != parts:
            raise ValueError("foreign")
        return values
    except ValueError as exc:
        raise ValidationFailed(["page_token"], "The page token is invalid.") from exc


def check_page_size(page_size: int | None) -> int:
    if page_size is None:
        return DEFAULT_PAGE_SIZE
    if not 1 <= page_size <= MAX_PAGE_SIZE:
        raise ValidationFailed(
            ["page_size"], f"The page size must be a whole number from 1 to {MAX_PAGE_SIZE}."
        )
    return page_size


def parse_input[M: BaseModel](model: type[M], payload: object) -> M:
    """Validate a raw JSON body; ValidationFailed names every offending field (20.3)."""
    if not isinstance(payload, dict):
        raise ValidationFailed(["body"], "The request body must be a JSON object.")
    try:
        return model.model_validate(payload)
    except ValidationError as exc:
        fields: list[str] = []
        for error in exc.errors():
            name = str(error["loc"][0]) if error["loc"] else "body"
            if name not in fields:
                fields.append(name)
        first = exc.errors()[0]
        message = str(first.get("ctx", {}).get("error") or "A submitted field is invalid.")
        raise ValidationFailed(fields, message) from None
