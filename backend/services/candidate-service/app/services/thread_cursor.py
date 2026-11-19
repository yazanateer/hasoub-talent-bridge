"""Opaque Message_Cursor and thread-list page tokens (threads Requirements 3.3, 3.4, 3.6, 20.11).

A Message_Cursor names one Message by (thread id, position). It is bound to its
thread: decoding it for another thread, or for a position the thread does not
have, is a validation error that reveals nothing about the other thread (3.6).
A page token is bound to the list it came from (the record whose threads are
listed) and to the last entry of its page in the list order.
"""

import base64
import binascii
import uuid
from datetime import datetime

from pydantic import BaseModel, ValidationError

from app.schemas.thread import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE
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
    """The position a cursor names in ``thread_id``; ValidationFailed for anything else."""
    try:
        prefix, raw_thread, raw_position = _decode(cursor).split("|")
        position = int(raw_position)
        if prefix != _CURSOR_PREFIX or uuid.UUID(raw_thread) != thread_id:
            raise ValueError("foreign")
    except ValueError as exc:
        raise ValidationFailed("The cursor is invalid.", field="cursor") from exc
    if not 1 <= position <= message_count:
        raise ValidationFailed("The cursor is invalid.", field="cursor")
    return position


def encode_page_token(scope: uuid.UUID, last_message_at: datetime, thread_id: uuid.UUID) -> str:
    return _encode(f"{_TOKEN_PREFIX}|{scope}|{last_message_at.isoformat()}|{thread_id}")


def decode_page_token(token: str, *, scope: uuid.UUID) -> tuple[datetime, uuid.UUID]:
    """The (last_message_at, id) a token resumes after, for this list only (20.11)."""
    try:
        prefix, raw_scope, raw_at, raw_id = _decode(token).split("|")
        at = datetime.fromisoformat(raw_at)
        if prefix != _TOKEN_PREFIX or uuid.UUID(raw_scope) != scope or at.tzinfo is None:
            raise ValueError("foreign")
        return at, uuid.UUID(raw_id)
    except ValueError as exc:
        raise ValidationFailed("The page token is invalid.", field="page_token") from exc


def check_page_size(page_size: int | None) -> int:
    """1 to 100, 50 when absent (20.7, 20.11)."""
    if page_size is None:
        return DEFAULT_PAGE_SIZE
    if not 1 <= page_size <= MAX_PAGE_SIZE:
        raise ValidationFailed(
            f"The page size must be a whole number from 1 to {MAX_PAGE_SIZE}.", field="page_size"
        )
    return page_size


def parse_input[M: BaseModel](model: type[M], payload: object) -> M:
    """Validate a raw JSON body; ValidationFailed names every offending field (20.3).

    The message is the first error's fixed text; input values are never echoed.
    """
    if not isinstance(payload, dict):
        raise ValidationFailed("The request body must be a JSON object.", field="body")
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
        raise ValidationFailed(message, fields=fields) from None
