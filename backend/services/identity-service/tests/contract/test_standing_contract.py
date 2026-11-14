"""Provider side of the Referrer_Standing contract, v1 (referrers-and-jobs 5.2-5.7, 19.7).

job-service vendors copies of these fixtures. The committed schemas must match
the response models, every example must parse, and real responses must have
exactly the documented shape.
"""

import json
import os
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from app.models.enums import ApprovalState, Role
from app.schemas.referrer_standing import ReferrerStandingBatchRead, ReferrerStandingRead
from tests.conftest import requires_db
from tests.contract.harness import INTERNAL_KEY, provider_harness

HERE = Path(__file__).parent
KEY = {"X-Internal-Api-Key": INTERNAL_KEY}


def _load(name: str) -> Any:
    return json.loads((HERE / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    ("name", "model"),
    [
        ("referrer_standing.v1.schema.json", ReferrerStandingRead),
        ("referrer_standing.v1.batch.schema.json", ReferrerStandingBatchRead),
    ],
)
def test_committed_schema_matches_the_model(name: str, model: type[Any]) -> None:
    generated = model.model_json_schema()
    if os.getenv("UPDATE_CONTRACT_FIXTURES") == "1":
        (HERE / name).write_text(json.dumps(generated, indent=2) + "\n", encoding="utf-8")
    assert _load(name) == generated


def test_examples_parse_and_carry_no_secret_fields() -> None:
    single = ReferrerStandingRead.model_validate(_load("referrer_standing.v1.single.json"))
    assert single.approval_state is ApprovalState.APPROVED
    no_profile = ReferrerStandingRead.model_validate(_load("referrer_standing.v1.no_profile.json"))
    assert no_profile.approval_state is None and no_profile.full_name is None
    batch = ReferrerStandingBatchRead.model_validate(_load("referrer_standing.v1.batch.json"))
    assert batch.not_found and not {i.account_id for i in batch.items} & set(batch.not_found)
    for item in [single, no_profile, *batch.items]:
        assert item.role is Role.REFERRER
    forbidden = {"decline_message", "token", "password", "hashed_password", "email"}
    assert not forbidden & set(ReferrerStandingRead.model_fields)
    not_found = _load("referrer_standing.v1.not_found.json")
    assert not_found["status"] == 404 and not_found["body"]["error"]["code"] == "not_found"


@pytest.mark.integration
@requires_db
async def test_real_standing_responses_match_the_fixtures(
    db_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with provider_harness(db_engine, monkeypatch) as h:
        approved = await h.account(Role.REFERRER)
        await h.profile(approved, ApprovalState.APPROVED)
        bare = await h.account(Role.REFERRER)
        candidate = await h.account(Role.CANDIDATE)

        single = await h.client.get(f"/internal/v1/referrers/{approved.id}/standing", headers=KEY)
        assert single.status_code == 200
        assert set(single.json()) == set(_load("referrer_standing.v1.single.json"))
        ReferrerStandingRead.model_validate(single.json())

        no_profile = await h.client.get(f"/internal/v1/referrers/{bare.id}/standing", headers=KEY)
        assert no_profile.json() == {
            **_load("referrer_standing.v1.no_profile.json"),
            "account_id": str(bare.id),
        }

        missing = await h.client.get(f"/internal/v1/referrers/{candidate.id}/standing", headers=KEY)
        expected = _load("referrer_standing.v1.not_found.json")
        assert missing.status_code == expected["status"]
        assert missing.json()["error"]["code"] == expected["body"]["error"]["code"]

        batch = await h.client.post(
            "/internal/v1/referrers/standings",
            json={"account_ids": [str(approved.id), str(bare.id), str(candidate.id)]},
            headers=KEY,
        )
        assert set(batch.json()) == set(_load("referrer_standing.v1.batch.json"))
        parsed = ReferrerStandingBatchRead.model_validate(batch.json())
        assert [i.account_id for i in parsed.items] == [approved.id, bare.id]
        assert parsed.not_found == [candidate.id]

        assert (
            await h.client.get(f"/internal/v1/referrers/{approved.id}/standing")
        ).status_code == 401
