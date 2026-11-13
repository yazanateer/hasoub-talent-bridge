"""HttpCandidateProfileClient against a stub of candidate-service's C1 contract."""

from datetime import UTC, datetime
from typing import Any

import httpx
import pytest

from app.clients.candidate import CandidateServiceUnavailableError
from app.clients.candidate_profiles import (
    PROFILE_PAGE_SIZE,
    EligibleProfile,
    HttpCandidateProfileClient,
)

BASE = "http://candidate.internal:8002"
KEY = "shared-internal-key"
RECORD_ID = "00000000-0000-0000-0000-000000000007"


def _item(record_id: str = RECORD_ID, *, confirmed: bool = True, **extra: Any) -> dict[str, Any]:
    return {
        "record_id": record_id,
        "account_identifier": "acc-123",
        "lifecycle_state": "Approved_Active",
        "facts_version_id": "00000000-0000-0000-0000-000000000009" if confirmed else None,
        "profile": {
            "full_name": "Dana",
            "location": "Haifa",
            "years_experience": 2,
            "desired_title": None,
            "key_skills": ["python"],
            "preferred_languages": ["ar", "he"],
            "summary": None,
        },
        "facts": {"skill_1": "Kubernetes"} if confirmed else None,
        "updated_at": "2026-11-09T12:00:00Z",
        **extra,
    }


def _client(handler: object) -> HttpCandidateProfileClient:
    return HttpCandidateProfileClient(
        base_url=BASE,
        timeout_seconds=1,
        internal_key=KEY,
        transport=httpx.MockTransport(handler),  # type: ignore[arg-type]
    )


async def test_list_sends_the_key_and_the_contract_parameters() -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"items": [_item()], "next_cursor": "next-1"})

    page = await _client(handle).list_profiles(
        since=datetime(2026, 11, 1, tzinfo=UTC), cursor="abc"
    )

    [request] = seen
    assert request.method == "GET" and request.url.path == "/internal/matching/profiles"
    assert request.headers["X-Internal-Key"] == KEY
    assert dict(request.url.params) == {
        "limit": str(PROFILE_PAGE_SIZE),
        "since": "2026-11-01T00:00:00+00:00",
        "cursor": "abc",
    }
    assert page.next_cursor == "next-1"
    [profile] = page.items
    assert profile.record_id == RECORD_ID and profile.profile.key_skills == ["python"]
    assert profile.facts == {"skill_1": "Kubernetes"}
    assert profile.updated_at == datetime(2026, 11, 9, 12, 0, tzinfo=UTC)


async def test_first_page_sends_only_the_limit() -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"items": [], "next_cursor": None})

    page = await _client(handle).list_profiles(since=None, cursor=None)

    assert dict(seen[0].url.params) == {"limit": str(PROFILE_PAGE_SIZE)}
    assert page.items == [] and page.next_cursor is None


async def test_get_profile_returns_the_item_or_none_on_404() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        assert request.headers["X-Internal-Key"] == KEY
        if request.url.path.endswith(RECORD_ID):
            return httpx.Response(200, json=_item(confirmed=False))
        return httpx.Response(404, json={"error": {"code": "not_found", "message": "x"}})

    client = _client(handle)
    found = await client.get_profile(RECORD_ID)
    missing = await client.get_profile("00000000-0000-0000-0000-0000000000ff")

    assert found is not None and found.facts_version_id is None and found.facts is None
    assert missing is None


async def test_a_contact_field_sent_by_mistake_is_dropped() -> None:
    """NFR 1.3: the snapshot's source type cannot carry an email or a phone number."""
    leaked = _item(contact_email="dana@example.com", phone_number="+972500000000")
    leaked["profile"]["contact_email"] = "dana@example.com"
    client = _client(lambda _: httpx.Response(200, json=leaked))

    profile = await client.get_profile(RECORD_ID)

    assert profile is not None
    dumped = profile.model_dump_json()
    assert "dana@example.com" not in dumped and "+972500000000" not in dumped
    assert not {"contact_email", "phone_number"} & set(EligibleProfile.model_fields)


def _timeout(request: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout("timed out", request=request)


def _refused(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("refused", request=request)


@pytest.mark.parametrize(
    "handler",
    [
        _timeout,
        _refused,
        lambda _: httpx.Response(500),
        lambda _: httpx.Response(401),
        lambda _: httpx.Response(200, text="not json"),
        lambda _: httpx.Response(200, json={"items": [{"record_id": "x"}]}),
    ],
)
async def test_faults_raise_unavailable_without_leaking_the_address(handler: object) -> None:
    client = _client(handler)

    for call in (client.list_profiles(since=None, cursor=None), client.get_profile(RECORD_ID)):
        with pytest.raises(CandidateServiceUnavailableError) as exc_info:
            await call
        message = str(exc_info.value)
        assert "candidate.internal" not in message and "http" not in message
        assert KEY not in message
