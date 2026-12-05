"""Companies, Sources and Source_Approval over HTTP and in the service
(external-job-feed 13.3; Requirements 1.3, 1.5-1.8, 2.1, 2.2, 2.7, 21.1)."""

import uuid
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import Provider, SourceAuditAction
from app.models.external_source import ExternalSource
from app.schemas.external_jobs import ExternalCompanyCreateIn, ExternalSourceCreateIn
from app.services.errors import Forbidden, ValidationFailed
from app.services.external_companies import ExternalCompanyService
from tests.conftest import requires_db
from tests.external_jobs.api_harness import ADMIN, CANDIDATE, ApiHarness
from tests.external_jobs.builders import NOW

pytestmark = [pytest.mark.integration, requires_db]

BASE = "/admin/external-jobs/companies"


def board() -> str:
    return f"acme-{uuid.uuid4().hex[:10]}"


async def company(api: ApiHarness, name: str = "Acme") -> dict[str, Any]:
    response = await api.client.post(BASE, json={"display_name": name})
    assert response.status_code == 201, response.text
    return response.json()  # type: ignore[no-any-return]


async def source(
    api: ApiHarness, company_id: str, identifier: str | None = None, provider: str = "greenhouse"
) -> dict[str, Any]:
    response = await api.client.post(
        f"{BASE}/{company_id}/sources",
        json={"provider": provider, "source_identifier": identifier or board()},
    )
    assert response.status_code == 201, response.text
    return response.json()  # type: ignore[no-any-return]


async def test_create_and_list_with_sources(api: ApiHarness) -> None:
    created = await company(api, "Acme Robotics")
    assert created["display_name"] == "Acme Robotics" and created["sources"] == []
    src = await source(api, created["id"])
    assert src["enabled"] is False and src["latest_approval"] is None  # 1.2
    assert [a["action"] for a in src["audit"]] == ["create"]
    listed = (await api.client.get(BASE)).json()
    mine = next(c for c in listed if c["id"] == created["id"])
    assert [(s["provider"], s["enabled"], s["last_source_run"]) for s in mine["sources"]] == [
        ("greenhouse", False, None)
    ]


async def test_approve_requires_a_note_and_enables(api: ApiHarness) -> None:
    c = await company(api)
    s = await source(api, c["id"])
    url = f"{BASE}/{c['id']}/sources/{s['id']}/approve"
    for body in ({}, {"note": "   "}):
        response = await api.client.post(url, json=body)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "validation_error"
    response = await api.client.post(url, json={"note": "Public Greenhouse board; terms allow it."})
    assert response.status_code == 200
    body = response.json()
    assert body["enabled"] is True
    assert body["latest_approval"]["approved_by"] == str(ADMIN.account_id)
    assert body["latest_approval"]["note"] == "Public Greenhouse board; terms allow it."
    assert body["audit"][0]["action"] == "approve" and body["audit"][0]["actor_id"] == str(
        ADMIN.account_id
    )


async def test_edit_un_enables_and_needs_a_new_approval(api: ApiHarness) -> None:
    c = await company(api)
    s = await source(api, c["id"])
    base = f"{BASE}/{c['id']}/sources/{s['id']}"
    await api.client.post(f"{base}/approve", json={"note": "ok"})
    edited = (await api.client.patch(base, json={"source_identifier": board()})).json()
    assert edited["enabled"] is False
    assert edited["audit"][0] == {
        **edited["audit"][0],
        "action": "edit",
        "changed_fields": ["source_identifier"],
    }
    response = await api.client.post(f"{base}/enable")
    assert response.status_code == 409  # configuration changed since the approval (1.3)
    assert (await api.client.post(f"{base}/approve", json={"note": "again"})).json()[
        "enabled"
    ] is True


async def test_disable_keeps_history_and_reenable(api: ApiHarness) -> None:
    c = await company(api)
    s = await source(api, c["id"])
    base = f"{BASE}/{c['id']}/sources/{s['id']}"
    await api.client.post(f"{base}/approve", json={"note": "ok"})
    disabled = (await api.client.post(f"{base}/disable")).json()
    assert disabled["enabled"] is False and len(disabled["approvals"]) == 1
    enabled = (await api.client.post(f"{base}/enable")).json()
    assert enabled["enabled"] is True
    assert [a["action"] for a in enabled["audit"]] == ["enable", "disable", "approve", "create"]


async def test_remove_is_soft(api: ApiHarness) -> None:
    c = await company(api)
    s = await source(api, c["id"])
    base = f"{BASE}/{c['id']}/sources/{s['id']}"
    assert (await api.client.delete(base)).status_code == 204
    assert (await api.client.get(base)).status_code == 404
    assert (await api.client.get(f"{BASE}/{c['id']}")).json()["sources"] == []
    row = await api.db.get(ExternalSource, uuid.UUID(s["id"]))
    assert row is not None and row.removed_at is not None and row.enabled is False


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"provider": "linkedin", "source_identifier": "acme"}, "provider"),
        ({"provider": "lever", "source_identifier": "acme"}, "provider"),  # no Adapter yet
        (
            {"provider": "greenhouse", "source_identifier": "https://evil.example/x"},
            "source_identifier",
        ),
        ({"provider": "structured_page", "source_identifier": "http://127.0.0.1/jobs"}, "provider"),
    ],
)
async def test_bad_provider_or_identifier_is_a_validation_error(
    api: ApiHarness, body: dict[str, str], field: str
) -> None:
    c = await company(api)
    response = await api.client.post(f"{BASE}/{c['id']}/sources", json=body)
    assert response.status_code == 422
    error = response.json()["error"]
    assert field in (error.get("fields") or [error.get("field")])


async def test_duplicate_provider_and_identifier_is_a_conflict(api: ApiHarness) -> None:
    c = await company(api)
    identifier = board()
    await source(api, c["id"], identifier)
    response = await api.client.post(
        f"{BASE}/{c['id']}/sources",
        json={"provider": "greenhouse", "source_identifier": identifier},
    )
    assert response.status_code == 409 and response.json()["error"]["code"] == "conflict"


async def test_fixture_is_rejected_outside_dev(db_session: AsyncSession) -> None:
    service = ExternalCompanyService(
        db_session, app_env="production", min_interval_hours=20, clock=lambda: NOW
    )
    created = await service.create_company(
        session=ADMIN, body=ExternalCompanyCreateIn(display_name="Acme")
    )
    with pytest.raises(ValidationFailed) as raised:
        await service.create_source(
            session=ADMIN,
            company_id=created.id,
            body=ExternalSourceCreateIn(provider=Provider.FIXTURE, source_identifier="acme-sample"),
        )
    assert raised.value.fields == ["provider"]
    dev = ExternalCompanyService(
        db_session, app_env="dev", min_interval_hours=20, clock=lambda: NOW
    )
    made = await dev.create_source(
        session=ADMIN,
        company_id=created.id,
        body=ExternalSourceCreateIn(
            provider=Provider.FIXTURE, source_identifier=f"t-{uuid.uuid4().hex[:8]}"
        ),
    )
    assert made.provider is Provider.FIXTURE


async def test_the_service_rechecks_the_role(db_session: AsyncSession) -> None:
    service = ExternalCompanyService(
        db_session, app_env="dev", min_interval_hours=20, clock=lambda: NOW
    )
    with pytest.raises(Forbidden):
        await service.list_companies(session=CANDIDATE)


async def test_audit_rows_name_fields_only(api: ApiHarness) -> None:
    c = await company(api)
    s = await source(api, c["id"])
    from app.models.external_source_audit import ExternalSourceAudit

    rows = (
        await api.db.scalars(
            select(ExternalSourceAudit).where(
                ExternalSourceAudit.external_source_id == uuid.UUID(s["id"])
            )
        )
    ).all()
    assert [(r.action, r.changed_fields, r.actor_id) for r in rows] == [
        (SourceAuditAction.CREATE, ["provider", "source_identifier"], ADMIN.account_id)
    ]
