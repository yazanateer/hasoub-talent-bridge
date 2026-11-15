"""Provider side of the ``GET /auth/me`` contract as job-service consumes it.

job-service reads only ``id`` and ``role`` from the body; the vendored example
documents the full shape.
"""

import json
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from app.models.enums import AccountState, Role
from app.schemas.auth import AccountRead
from tests.conftest import requires_db
from tests.contract.harness import bearer_for, provider_harness

EXAMPLE = json.loads((Path(__file__).parent / "identity_me.v1.example.json").read_text("utf-8"))


def test_example_parses_and_carries_the_consumed_fields() -> None:
    account = AccountRead.model_validate(EXAMPLE)
    assert account.role in set(Role)
    assert {"id", "role"} <= set(EXAMPLE)


@pytest.mark.integration
@requires_db
async def test_real_me_response_matches_the_example(
    db_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with provider_harness(db_engine, monkeypatch) as h:
        referrer = await h.account(Role.REFERRER)
        response = await h.client.get("/auth/me", headers=bearer_for(h.clock, referrer))
        assert response.status_code == 200
        assert set(response.json()) == set(EXAMPLE)
        assert response.json()["id"] == str(referrer.id)
        assert response.json()["role"] == "Referrer"

        disabled = await h.account(Role.REFERRER, state=AccountState.DISABLED)
        rejected = await h.client.get("/auth/me", headers=bearer_for(h.clock, disabled))
        assert rejected.status_code == 401
