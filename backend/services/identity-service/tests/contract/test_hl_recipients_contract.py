"""Provider side of the HL_Notification_Recipients contract, v1 (threads 14.11, 19.6, 19.13).

candidate-service and job-service vendor copies of these fixtures. The committed
schema must match the response model, the example must parse, and real responses
must carry exactly the documented fields.
"""

import json
import os
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine

from app.models.account import Account
from app.models.enums import AccountState, Role
from app.schemas.hl_recipients import HlRecipientRead, HlRecipientsRead
from tests.conftest import requires_db
from tests.contract.harness import INTERNAL_KEY, bearer_for, provider_harness

HERE = Path(__file__).parent
KEY = {"X-Internal-Api-Key": INTERNAL_KEY}
URL = "/internal/v1/hl-recipients"


def _load(name: str) -> Any:
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def test_committed_schema_matches_the_model() -> None:
    name = "hl_recipients.v1.schema.json"
    generated = HlRecipientsRead.model_json_schema()
    if os.getenv("UPDATE_CONTRACT_FIXTURES") == "1":
        (HERE / name).write_text(json.dumps(generated, indent=2) + "\n", encoding="utf-8")
    assert _load(name) == generated


def test_example_parses_and_carries_only_the_three_fields() -> None:
    example = HlRecipientsRead.model_validate(_load("hl_recipients.v1.example.json"))
    assert example.recipients
    assert set(HlRecipientRead.model_fields) == {"account_id", "email", "locale"}
    unauthorized = _load("hl_recipients.v1.unauthorized.json")
    assert unauthorized["status"] == 401
    assert unauthorized["body"]["error"]["code"] == "unauthenticated"


@pytest.mark.integration
@requires_db
async def test_only_active_admins_are_returned_with_exactly_three_fields(
    db_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with provider_harness(db_engine, monkeypatch) as h:
        # The rolled-back harness may see rows another test committed; filter to ours.
        active = await h.account(Role.HL_ADMIN)
        disabled = await h.account(Role.HL_ADMIN, state=AccountState.DISABLED)
        unverified = await h.account(Role.HL_ADMIN, state=AccountState.UNVERIFIED)
        candidate = await h.account(Role.CANDIDATE)
        referrer = await h.account(Role.REFERRER)

        response = await h.client.get(URL, headers=KEY)
        assert response.status_code == 200
        body = response.json()
        assert set(body) == {"recipients"}
        by_id = {item["account_id"]: item for item in body["recipients"]}
        assert by_id[str(active.id)] == {
            "account_id": str(active.id),
            "email": active.email,
            "locale": "ar",
        }
        for excluded in (disabled, unverified, candidate, referrer):
            assert str(excluded.id) not in by_id
        for item in body["recipients"]:
            assert set(item) == {"account_id", "email", "locale"}
        HlRecipientsRead.model_validate(body)


@pytest.mark.integration
@requires_db
async def test_empty_when_no_admin_is_active(
    db_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with provider_harness(db_engine, monkeypatch) as h:
        # Inside the rolled-back transaction, disable every admin the database holds.
        await h.db.execute(
            update(Account)
            .where(Account.role == Role.HL_ADMIN)
            .values(account_state=AccountState.DISABLED)
        )
        await h.account(Role.CANDIDATE)
        response = await h.client.get(URL, headers=KEY)
        assert response.status_code == 200
        assert response.json() == {"recipients": []}


@pytest.mark.integration
@requires_db
async def test_rejects_missing_wrong_key_and_any_user_session(
    db_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with provider_harness(db_engine, monkeypatch) as h:
        admin = await h.account(Role.HL_ADMIN)
        expected = _load("hl_recipients.v1.unauthorized.json")
        attempts = [
            {},
            {"X-Internal-Api-Key": "wrong"},
            {"X-Internal-Api-Key": ""},
            bearer_for(h.clock, admin),
        ]
        for role in Role:
            attempts.append(bearer_for(h.clock, await h.account(role)))
        for headers in attempts:
            response = await h.client.get(URL, headers=headers)
            assert response.status_code == expected["status"]
            assert response.json()["error"]["code"] == expected["body"]["error"]["code"]
            text = response.text
            assert "recipients" not in text and admin.email not in text


@pytest.mark.integration
@requires_db
async def test_existing_contact_contract_is_unchanged(
    db_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with provider_harness(db_engine, monkeypatch) as h:
        referrer = await h.account(Role.REFERRER)
        response = await h.client.get(f"/internal/accounts/{referrer.id}/contact", headers=KEY)
        assert response.status_code == 200
        assert response.json() == {"email": referrer.email, "preferred_locale": "ar"}
