"""Shortlist request and response shapes, and the 409 the frontend reads (task 13)."""

from datetime import UTC, datetime

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError

from app.api.errors import register_error_handlers
from app.schemas.matching import BelowThresholdOut, ShortlistEntryOut, ShortlistIn
from app.services.errors import BelowThresholdConfirmation
from app.services.shortlist import ShortlistEntry

NOW = datetime(2026, 11, 14, tzinfo=UTC)


def test_the_confirmation_is_off_unless_it_is_sent() -> None:
    """4.4: a request without the flag is a first, unconfirmed request."""
    request = ShortlistIn.model_validate({"record_id": "rec-1"})

    assert request.confirm_below_threshold is False
    assert ShortlistIn(record_id="rec-1", confirm_below_threshold=True).confirm_below_threshold


@pytest.mark.parametrize("payload", [{}, {"record_id": ""}, {"record_id": "x" * 65}])
def test_a_shortlist_request_needs_a_record_id(payload: dict[str, str]) -> None:
    with pytest.raises(ValidationError):
        ShortlistIn.model_validate(payload)


def test_shortlist_entry_shape() -> None:
    entry = ShortlistEntry(record_id="rec-1", job_id="job-1", created_at=NOW, override=True)

    assert ShortlistEntryOut.model_validate(entry).model_dump(mode="json") == {
        "record_id": "rec-1",
        "job_id": "job-1",
        "created_at": "2026-11-14T00:00:00Z",
        "override": True,
    }


async def test_the_409_body_is_what_the_frontend_reads() -> None:
    """The frontend reads error.code and error.detail.{score, band}."""
    app = FastAPI()
    register_error_handlers(app)

    @app.post("/shortlist")
    async def recommend() -> None:
        raise BelowThresholdConfirmation(score=61, band="Possible_Fit")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/shortlist")

    assert response.status_code == 409
    body = BelowThresholdOut.model_validate(response.json())
    assert body.error.code == "below_threshold_confirmation_required"
    assert (body.error.detail.score, body.error.detail.band.value) == (61, "Possible_Fit")
    assert response.json()["error"]["message"]
