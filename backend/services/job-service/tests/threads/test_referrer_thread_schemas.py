"""Referrer_Thread request validation, view shapes and cursors (threads 6.10, 9.5 to 9.9,
10.2, 11.1, 11.10, 13.3, 20.3, 20.7, 20.11). Pure: no database."""

import uuid

import pytest

from app.schemas.referrer_thread import (
    MessageAdmin,
    MessageIn,
    MessageReferrer,
    ThreadEventOut,
    ThreadStartIn,
    ThreadSummaryAdmin,
    ThreadSummaryReferrer,
    participant_fields,
    referrer_forbidden_targets,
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


@pytest.mark.parametrize(
    ("payload", "field"),
    [
        ({"subject": "", "body": "b", "post_key": "k"}, "subject"),
        ({"subject": "x" * 201, "body": "b", "post_key": "k"}, "subject"),
        ({"subject": "s", "body": "　", "post_key": "k"}, "body"),
        ({"subject": "s", "body": "b" * 5001, "post_key": "k"}, "body"),
        ({"subject": "s", "body": "\x00", "post_key": "k"}, "body"),
        ({"subject": "s", "body": "b", "post_key": "k" * 65}, "post_key"),
    ],
)
def test_invalid_fields_are_named(payload: dict[str, object], field: str) -> None:
    with pytest.raises(ValidationFailed) as caught:
        parse_input(ThreadStartIn, payload)
    assert caught.value.fields == [field]


def test_trimmed_round_trip_keeps_markup_and_mixed_scripts() -> None:
    body = "\n <script>x</script> مرحبا שלום\r\nhi "
    assert parse_input(MessageIn, {"body": body, "post_key": "k"}).body == body.strip(" \n")


def test_server_fields_ignored_and_participant_fields_detected() -> None:
    payload = {"body": "b", "post_key": "k", "author_label": "HL", "role": "HL_Admin"}
    assert parse_input(MessageIn, payload).model_dump() == {"body": "b", "post_key": "k"}
    assert participant_fields({"recipients": [], "visibility": "hl"}) == [
        "recipients",
        "visibility",
    ]
    assert referrer_forbidden_targets({"candidate_record_id": "x"}) == ["candidate_record_id"]


def test_role_views_are_separate_and_carry_no_candidate_or_content_fields() -> None:
    assert "author_account_id" not in MessageReferrer.model_fields
    assert "author_account_id" in MessageAdmin.model_fields
    assert "referrer_account_id" not in ThreadSummaryReferrer.model_fields
    assert "referrer_account_id" in ThreadSummaryAdmin.model_fields
    for model in (MessageReferrer, MessageAdmin, ThreadSummaryReferrer, ThreadSummaryAdmin):
        assert not any("candidate" in name for name in model.model_fields)
    assert not {"body", "subject"} & set(ThreadEventOut.model_fields)


def test_cursor_binding() -> None:
    thread = uuid.uuid4()
    assert decode_cursor(encode_cursor(thread, 2), thread_id=thread, message_count=2) == 2
    for bad in (encode_cursor(uuid.uuid4(), 1), encode_cursor(thread, 3), "x"):
        with pytest.raises(ValidationFailed) as caught:
            decode_cursor(bad, thread_id=thread, message_count=2)
        assert caught.value.fields == ["cursor"]


def test_page_token_binding_and_page_size() -> None:
    token = encode_page_token("job:1", "a", "b")
    assert decode_page_token(token, scope="job:1", parts=2) == ["a", "b"]
    with pytest.raises(ValidationFailed):
        decode_page_token(token, scope="job:2", parts=2)
    assert check_page_size(None) == 50
    with pytest.raises(ValidationFailed):
        check_page_size(101)
