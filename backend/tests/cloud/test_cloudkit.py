"""The helpers' own tests: no Environment needed."""

import io
import zipfile

import httpx
import pytest
from cloudkit import body, expect, make_docx, poll
from harness import PUBLIC_PREFIXES, cloud_base_url, remote_stack


def _response(status: int, text: str = "") -> httpx.Response:
    return httpx.Response(status, text=text, request=httpx.Request("GET", "https://x"))


def test_expect_names_the_interface_the_status_and_the_local_answer() -> None:
    with pytest.raises(AssertionError) as raised:
        expect(_response(403, '{"error":"no"}'), 200, "object store: download after upload")
    message = str(raised.value)
    assert message.startswith("object store: download after upload: returned 403")
    assert "local returns 200" in message
    assert '{"error":"no"}' in message


def test_expect_returns_the_response_when_the_status_matches() -> None:
    response = _response(201)
    assert expect(response, 201, "x") is response


def test_expect_can_name_a_local_answer_that_differs_from_the_expected_status() -> None:
    with pytest.raises(AssertionError, match="local returns 200 with a url"):
        expect(_response(500), 201, "x", local="200 with a url")


def test_body_refuses_what_is_not_a_json_object() -> None:
    with pytest.raises(AssertionError, match="the body is not JSON"):
        body(_response(200, "<html>"), "edge: GET /x")
    with pytest.raises(AssertionError, match="the body is list"):
        body(_response(200, "[1]"), "edge: GET /x")
    assert body(_response(200, '{"a": 1}'), "x") == {"a": 1}


def test_poll_returns_the_first_answer_that_is_done() -> None:
    answers = iter([1, 2, 3])
    assert (
        poll(
            lambda: next(answers),
            lambda n: n == 3,
            timeout=5,
            interval=0,
            interface="x",
            waiting_for="y",
        )
        == 3
    )


def test_poll_says_what_never_happened_and_the_last_answer() -> None:
    with pytest.raises(AssertionError) as raised:
        poll(
            lambda: "Parsing",
            lambda s: s == "Parsed",
            timeout=0,
            interval=0,
            interface="ai-matching: background parse",
            waiting_for="the CV version reaching Parsed",
        )
    message = str(raised.value)
    assert message.startswith(
        "ai-matching: background parse: the CV version reaching Parsed did not happen"
    )
    assert "last answer: Parsing" in message


def test_the_docx_is_a_zip_with_the_main_part_and_every_line() -> None:
    data = make_docx(["Layla & Co", "Python <3>"])
    assert data.startswith(b"PK\x03\x04")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        assert "word/document.xml" in archive.namelist()
        document = archive.read("word/document.xml").decode()
    assert "Layla &amp; Co" in document
    assert "Python &lt;3&gt;" in document


def test_the_remote_stack_sends_every_call_through_the_public_origin_prefixes() -> None:
    with remote_stack("https://dev.example.org") as stack:
        assert stack.remote
        assert {name: str(client.base_url) for name, client in stack.clients.items()} == {
            name: f"https://dev.example.org{prefix}/" for name, prefix in PUBLIC_PREFIXES.items()
        }
        assert stack.identity.base_url.path == "/api/identity/"
        assert stack.ai_matching.base_url.path == "/api/ai/"


def test_the_remote_stack_refuses_a_plain_http_origin() -> None:
    with pytest.raises(ValueError, match="must be https"), remote_stack("http://dev.example.org"):
        pass


def test_the_remote_stack_does_not_follow_redirects() -> None:
    with remote_stack("https://dev.example.org") as stack:
        assert stack.identity.follow_redirects is False


def test_the_cloud_base_url_is_trimmed_and_empty_means_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CLOUD_BASE_URL", "  https://dev.example.org/ ")
    assert cloud_base_url() == "https://dev.example.org"
    monkeypatch.setenv("CLOUD_BASE_URL", " ")
    assert cloud_base_url() is None
    monkeypatch.delenv("CLOUD_BASE_URL")
    assert cloud_base_url() is None
