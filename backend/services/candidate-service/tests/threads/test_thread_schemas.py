"""Thread request validation, trimming and the cursor codec (threads 1.6, 1.7, 2.11, 3.6,
10.2, 11.1, 11.10, 20.3, 20.7, 20.11, 20.13). Pure: no database."""

import uuid
from datetime import UTC, datetime

import pytest

from app.schemas.thread import (
    MessageAdmin,
    MessageCandidate,
    MessageIn,
    ThreadStartIn,
    supplied_forbidden_fields,
    trim,
)
from app.services.errors import ValidationFailed
from app.services.thread_cursor import (
    check_page_size,
    decode_cursor,
    decode_page_token,
    encode_cursor,
    encode_page_token,
    parse_input,
)

MARKER = "SECRET-MARKER-7f3a"


def test_trim_removes_only_unicode_white_space() -> None:
    assert trim("　  hi \n ") == "hi"
    # U+001F is not White_Space, and bidi controls are kept as written (11.1).
    assert trim("\u001fhi") == "\u001fhi"
    assert trim("‏שלום‎") == "‏שלום‎"


def test_body_is_stored_as_submitted_after_trimming() -> None:
    text = "  <b>مرحبا</b>\r\nשלום — hello https://x.example  "
    parsed = parse_input(MessageIn, {"body": text, "post_key": " k1 "})
    assert parsed.body == "<b>مرحبا</b>\r\nשלום — hello https://x.example"
    assert parsed.post_key == "k1"


@pytest.mark.parametrize(
    ("payload", "field"),
    [
        ({"subject": "  ", "body": "b", "post_key": "k"}, "subject"),
        ({"subject": "s" * 201, "body": "b", "post_key": "k"}, "subject"),
        ({"subject": "s\x00", "body": "b", "post_key": "k"}, "subject"),
        ({"subject": "s", "body": " \n ", "post_key": "k"}, "body"),
        ({"subject": "s", "body": "b" * 5001, "post_key": "k"}, "body"),
        ({"subject": "s", "body": "a\x00b", "post_key": "k"}, "body"),
        ({"subject": "s", "body": "b", "post_key": "  "}, "post_key"),
        ({"subject": "s", "body": "b", "post_key": "k" * 65}, "post_key"),
        ({"subject": "s", "body": "b"}, "post_key"),
    ],
)
def test_invalid_fields_are_named(payload: dict[str, object], field: str) -> None:
    with pytest.raises(ValidationFailed) as caught:
        parse_input(ThreadStartIn, payload)
    assert caught.value.field == field


def test_limits_count_unicode_characters_after_trimming() -> None:
    parsed = parse_input(
        ThreadStartIn, {"subject": " " + "ש" * 200 + " ", "body": "ب" * 5000, "post_key": "k" * 64}
    )
    assert len(parsed.subject) == 200 and len(parsed.body) == 5000


def test_every_offending_field_is_listed_and_no_input_is_echoed() -> None:
    with pytest.raises(ValidationFailed) as caught:
        parse_input(ThreadStartIn, {"subject": MARKER * 50, "body": "", "post_key": "k"})
    assert caught.value.fields == ["body", "subject"] or caught.value.fields == [
        "subject",
        "body",
    ]
    assert MARKER not in caught.value.message


def test_server_derived_fields_are_ignored() -> None:
    parsed = parse_input(
        MessageIn,
        {
            "body": "b",
            "post_key": "k",
            "author_label": "HL",
            "author_account_id": "x",
            "role": "HL_Admin",
            "created_at": "2020-01-01T00:00:00Z",
            "position": 99,
        },
    )
    assert parsed.model_dump() == {"body": "b", "post_key": "k"}


def test_candidate_record_id_is_detected() -> None:
    assert supplied_forbidden_fields({"candidate_record_id": "x", "body": "b"}) == [
        "candidate_record_id"
    ]
    assert supplied_forbidden_fields({"body": "b"}) == []


def test_non_object_body_is_a_validation_error() -> None:
    with pytest.raises(ValidationFailed):
        parse_input(MessageIn, ["body"])


def test_candidate_message_shape_has_no_author_identity() -> None:
    assert "author_account_id" not in MessageCandidate.model_fields
    assert "author_account_id" in MessageAdmin.model_fields


def test_cursor_round_trip_and_binding() -> None:
    thread = uuid.uuid4()
    cursor = encode_cursor(thread, 3)
    assert decode_cursor(cursor, thread_id=thread, message_count=5) == 3
    for bad, count in [
        (encode_cursor(uuid.uuid4(), 3), 5),  # another thread's cursor
        (encode_cursor(thread, 6), 5),  # a position the thread does not have
        (encode_cursor(thread, 0), 5),
        ("not-a-cursor", 5),
        ("", 5),
        ("%%%", 5),
    ]:
        with pytest.raises(ValidationFailed) as caught:
            decode_cursor(bad, thread_id=thread, message_count=count)
        assert caught.value.field == "cursor"
        assert str(thread) not in caught.value.message


def test_page_token_is_bound_to_its_list() -> None:
    scope, other = uuid.uuid4(), uuid.uuid4()
    at = datetime(2026, 11, 19, 12, tzinfo=UTC)
    tid = uuid.uuid4()
    token = encode_page_token(scope, at, tid)
    assert decode_page_token(token, scope=scope) == (at, tid)
    for bad in [encode_page_token(other, at, tid), "garbage"]:
        with pytest.raises(ValidationFailed) as caught:
            decode_page_token(bad, scope=scope)
        assert caught.value.field == "page_token"


@pytest.mark.parametrize(("size", "expected"), [(None, 50), (1, 1), (100, 100)])
def test_page_size(size: int | None, expected: int) -> None:
    assert check_page_size(size) == expected


@pytest.mark.parametrize("size", [0, -1, 101])
def test_page_size_out_of_range(size: int) -> None:
    with pytest.raises(ValidationFailed) as caught:
        check_page_size(size)
    assert caught.value.field == "page_size"
