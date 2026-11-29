"""Error tracking keeps Private_Candidate_Data out (infra-baseline 1.3; 7.3, 7.4, 5.4, NFR 1.3)."""

import json
from collections.abc import Iterator
from typing import Any

import pytest
import sentry_sdk

from shared.observability.sentry import (
    DATA_COLLECTION,
    REDACTED,
    init_error_tracking,
    is_enabled,
    scrub_event,
)
from shared.observability.testing import CapturingTransport, reset_error_tracking

EMAIL = "dana.levi@example.org"
CV_TEXT = "Senior backend engineer at Acme, 2019-2024, Python and FastAPI"
TOKEN = "Bearer eyJhbGciOiJIUzI1NiJ9.secret.signature"
DSN = "https://public@o0.ingest.example.invalid/1"


def _sample_event() -> dict[str, Any]:
    return {
        "request": {
            "method": "POST",
            "url": f"https://bridge.example/api/candidates/me?email={EMAIL}#top",
            "query_string": f"email={EMAIL}",
            "headers": {"Authorization": TOKEN, "Cookie": "session=abc"},
            "cookies": {"session": "abc"},
            "data": {"summary": CV_TEXT, "email": EMAIL},
            "env": {"REMOTE_ADDR": "10.0.0.7"},
        },
        "exception": {
            "values": [
                {
                    "type": "ValueError",
                    "value": f"cannot parse {EMAIL}: {CV_TEXT}",
                    "stacktrace": {
                        "frames": [
                            {"function": "confirm", "lineno": 12, "vars": {"email": EMAIL}},
                        ]
                    },
                }
            ]
        },
        "logentry": {"message": "parse failed for %s", "params": [EMAIL], "formatted": EMAIL},
        "user": {"email": EMAIL, "ip_address": "10.0.0.7"},
        "extra": {"cv": CV_TEXT},
        "breadcrumbs": {"values": [{"message": f"GET /candidates?q={EMAIL}"}]},
        "contexts": {"runtime": {"name": "CPython"}, "candidate": {"email": EMAIL}},
        "transaction": "/candidates/me",
        "tags": {"service": "candidate-service"},
    }


def test_the_scrubber_removes_personal_data_and_keeps_what_locates_the_error() -> None:
    scrubbed = scrub_event(_sample_event())

    text = json.dumps(scrubbed)
    for secret in (EMAIL, CV_TEXT, TOKEN, "session=abc", "10.0.0.7"):
        assert secret not in text, secret
    assert scrubbed["request"] == {
        "method": "POST",
        "url": "https://bridge.example/api/candidates/me",
    }
    [exception] = scrubbed["exception"]["values"]
    assert exception["type"] == "ValueError" and exception["value"] == REDACTED
    assert exception["stacktrace"]["frames"] == [{"function": "confirm", "lineno": 12}]
    assert scrubbed["logentry"] == {"message": "parse failed for %s"}
    assert scrubbed["contexts"] == {"runtime": {"name": "CPython"}}
    assert scrubbed["transaction"] == "/candidates/me"
    assert scrubbed["tags"] == {"service": "candidate-service"}


def test_the_scrubber_accepts_an_event_without_request_or_exception() -> None:
    assert scrub_event({"message": "", "level": "error"}) == {"message": "", "level": "error"}


@pytest.mark.parametrize("dsn", [None, "", "  ", "disabled", "DISABLED", "off", "none"])
def test_no_dsn_means_off(dsn: str | None) -> None:
    assert is_enabled(dsn) is False
    assert init_error_tracking(service="x", release="r", dsn=dsn, environment="dev") is False
    assert not sentry_sdk.get_client().is_active()


def test_every_collection_category_is_off() -> None:
    assert DATA_COLLECTION["user_info"] is False
    assert DATA_COLLECTION["http_bodies"] == []
    assert DATA_COLLECTION["stack_frame_variables"] is False
    for key in ("cookies", "url_query_params"):
        assert DATA_COLLECTION[key] == {"mode": "off"}
    assert DATA_COLLECTION["http_headers"] == {"request": {"mode": "off"}}


@pytest.fixture
def transport() -> Iterator[CapturingTransport]:
    captured = CapturingTransport()
    yield captured
    reset_error_tracking()


def test_a_captured_error_carries_the_service_and_release_and_no_personal_data(
    transport: CapturingTransport,
) -> None:
    assert init_error_tracking(
        service="candidate-service",
        release="a1b2c3d",
        dsn=DSN,
        environment="aws-dev",
        transport=transport,
    )

    def confirm(email: str, summary: str) -> None:
        raise ValueError(f"cannot parse {email}: {summary}")

    try:
        confirm(EMAIL, CV_TEXT)
    except ValueError:
        sentry_sdk.capture_exception()
    sentry_sdk.get_client().flush()

    [event] = transport.events
    assert event["release"] == "a1b2c3d"
    assert event["environment"] == "aws-dev"
    assert event["tags"]["service"] == "candidate-service"
    assert event["exception"]["values"][0]["type"] == "ValueError"
    text = json.dumps(event)
    assert EMAIL not in text and CV_TEXT not in text
