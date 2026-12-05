"""Feed schemas and error mapping (external-job-feed 2.2)."""

import uuid

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError

from app.api.errors import register_error_handlers
from app.schemas.external_jobs import (
    ExternalSourceCreateIn,
    ExternalSourcePatchIn,
    ReviewApproveIn,
    ReviewRejectIn,
    SourceApprovalIn,
)
from app.services.errors import (
    DuplicateConfirmationRequired,
    IngestionInProgress,
    ReviewItemConflict,
    ReviewItemExpired,
    ServiceError,
    SourceConflict,
)


def test_provider_outside_the_allowlist_is_rejected() -> None:
    with pytest.raises(ValidationError):
        ExternalSourceCreateIn.model_validate({"provider": "linkedin", "source_identifier": "x"})
    ok = ExternalSourceCreateIn.model_validate(
        {"provider": "greenhouse", "source_identifier": " acme "}
    )
    assert ok.source_identifier == "acme"


@pytest.mark.parametrize("note", ["", "   "])
def test_approval_needs_a_note(note: str) -> None:
    with pytest.raises(ValidationError):
        SourceApprovalIn.model_validate({"note": note})


def test_reject_needs_a_reason_code() -> None:
    with pytest.raises(ValidationError):
        ReviewRejectIn.model_validate({"note": "no"})
    with pytest.raises(ValidationError):
        ReviewRejectIn.model_validate({"reason_code": "because"})
    assert ReviewRejectIn.model_validate({"reason_code": "duplicate"}).note is None


def test_unknown_keys_are_rejected() -> None:
    with pytest.raises(ValidationError):
        ReviewApproveIn.model_validate({"review_status": "Approved"})
    with pytest.raises(ValidationError):
        ExternalSourcePatchIn.model_validate({"enabled": True})
    with pytest.raises(ValidationError):
        ExternalSourcePatchIn.model_validate({})


@pytest.mark.parametrize(
    ("error", "code", "status"),
    [
        (SourceConflict(), "conflict", 409),
        (IngestionInProgress(str(uuid.UUID(int=7))), "ingestion_in_progress", 409),
        (ReviewItemConflict("Approved"), "conflict", 409),
        (ReviewItemExpired("Expired"), "review_item_expired", 409),
        (
            DuplicateConfirmationRequired("Pending_Review"),
            "duplicate_flag_confirmation_required",
            409,
        ),
    ],
)
async def test_errors_map_to_409(error: ServiceError, code: str, status: int) -> None:
    app = FastAPI()
    register_error_handlers(app)

    @app.get("/boom")
    async def boom() -> None:
        raise error

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client:
        response = await client.get("/boom")
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
