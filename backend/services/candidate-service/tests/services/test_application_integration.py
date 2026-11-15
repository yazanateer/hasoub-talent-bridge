"""CandidateLookupService and PlacementIntegrationService against a real database
(applications-external-flow 7.11, 10.2-10.4, 10.10, 12.8)."""

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.candidate_record import CandidateRecord
from app.models.candidate_timeline import CandidateTimelineEntry
from app.models.enums import LifecycleState, TimelineEventType
from app.services.application_integration import (
    CandidateLookupService,
    CandidateSummary,
    PlacementCommand,
    PlacementIntegrationService,
    PlacementNotPossible,
)
from app.services.errors import NotFound
from app.services.matching_export import MatchingExportService
from app.services.timeline_visibility import candidate_visible
from tests.conftest import requires_db
from tests.factories import NOW, make_record

pytestmark = [pytest.mark.integration, requires_db]

PLACED_AT = NOW + timedelta(days=3)


async def _record(
    db: AsyncSession,
    *,
    state: LifecycleState = LifecycleState.APPROVED_ACTIVE,
    **fields: object,
) -> tuple[uuid.UUID, CandidateRecord]:
    account = uuid.uuid4()
    record = await make_record(db, str(account), lifecycle_state=state, updated_at=NOW, **fields)
    return account, record


def _command(account: uuid.UUID, application_id: uuid.UUID | None = None) -> PlacementCommand:
    application_id = application_id or uuid.uuid4()
    return PlacementCommand(
        account_identifier=account,
        application_id=application_id,
        actor_id="admin-7",
        idempotency_key=f"placement:{application_id}",
    )


async def _placed_entries(db: AsyncSession, record_id: uuid.UUID) -> list[CandidateTimelineEntry]:
    rows = await db.scalars(
        select(CandidateTimelineEntry).where(
            CandidateTimelineEntry.record_id == record_id,
            CandidateTimelineEntry.event_type == TimelineEventType.PLACED,
        )
    )
    return list(rows.all())


# --- lookup ---------------------------------------------------------------------


async def test_lookup_returns_record_id_name_and_state_and_reports_not_found(
    db_session: AsyncSession,
) -> None:
    account, record = await _record(db_session, full_name="Dana Haddad")
    other, other_record = await _record(
        db_session, state=LifecycleState.UNDER_REVIEW, full_name="Omar"
    )
    missing = uuid.uuid4()

    result = await CandidateLookupService(db_session).lookup([other, missing, account, account])

    assert list(result.items) == [
        CandidateSummary(other, other_record.id, "Omar", LifecycleState.UNDER_REVIEW),
        CandidateSummary(account, record.id, "Dana Haddad", LifecycleState.APPROVED_ACTIVE),
    ]
    assert list(result.not_found) == [missing]


async def test_lookup_carries_no_contact_field_note_or_assessment(
    db_session: AsyncSession,
) -> None:
    account, _ = await _record(db_session, summary="private summary")
    (item,) = (await CandidateLookupService(db_session).lookup([account])).items
    assert set(vars(item)) == {"account_identifier", "record_id", "full_name", "lifecycle_state"}
    assert "dana@example.com" not in repr(item) and "+972" not in repr(item)


async def test_lookup_ignores_non_current_and_erased_records(db_session: AsyncSession) -> None:
    old_account = uuid.uuid4()
    await make_record(db_session, str(old_account), lifecycle_state=LifecycleState.DECLINED)
    old = await db_session.scalar(
        select(CandidateRecord).where(CandidateRecord.account_identifier == str(old_account))
    )
    assert old is not None
    old.is_current = False
    erased_account, erased = await _record(db_session)
    erased.erased_at = NOW
    await db_session.commit()

    result = await CandidateLookupService(db_session).lookup([old_account, erased_account])

    assert list(result.items) == []
    assert set(result.not_found) == {old_account, erased_account}


async def test_lookup_uses_the_current_record_after_a_reregistration(
    db_session: AsyncSession,
) -> None:
    account = uuid.uuid4()
    prior = await make_record(db_session, str(account), lifecycle_state=LifecycleState.DECLINED)
    prior.is_current = False
    await db_session.commit()
    current = await make_record(
        db_session, str(account), lifecycle_state=LifecycleState.REGISTERED, full_name="Dana 2"
    )

    (item,) = (await CandidateLookupService(db_session).lookup([account])).items

    assert item.record_id == current.id and item.full_name == "Dana 2"


# --- placement ------------------------------------------------------------------


async def test_placement_from_approved_active_sets_placed_with_one_timeline_entry(
    db_session: AsyncSession,
) -> None:
    account, record = await _record(db_session)
    command = _command(account)
    service = PlacementIntegrationService(db_session, clock=lambda: PLACED_AT)

    result = await service.place(command)

    assert result.lifecycle_state is LifecycleState.PLACED and result.already_placed is False
    await db_session.refresh(record)
    assert record.lifecycle_state is LifecycleState.PLACED
    assert record.updated_at == PLACED_AT
    (entry,) = await _placed_entries(db_session, record.id)
    assert entry.from_state is LifecycleState.APPROVED_ACTIVE
    assert entry.to_state is LifecycleState.PLACED
    assert entry.actor_id == "admin-7"
    assert entry.created_at == PLACED_AT
    assert entry.detail == {
        "application_id": str(command.application_id),
        "idempotency_key": command.idempotency_key,
    }


async def test_repeat_placement_is_already_placed_and_appends_nothing(
    db_session: AsyncSession,
) -> None:
    account, record = await _record(db_session)
    command = _command(account)
    service = PlacementIntegrationService(db_session, clock=lambda: PLACED_AT)
    await service.place(command)

    later = PlacementIntegrationService(db_session, clock=lambda: PLACED_AT + timedelta(days=1))
    for repeat in (command, _command(account)):  # the same request, and another application
        result = await later.place(repeat)
        assert result.lifecycle_state is LifecycleState.PLACED and result.already_placed is True

    await db_session.refresh(record)
    assert record.updated_at == PLACED_AT
    assert len(await _placed_entries(db_session, record.id)) == 1


@pytest.mark.parametrize(
    "state",
    [
        LifecycleState.REGISTERED,
        LifecycleState.UNDER_REVIEW,
        LifecycleState.ONE_ON_ONE_SCHEDULED,
        LifecycleState.DECLINED,
    ],
)
async def test_any_other_state_is_a_conflict_that_changes_nothing(
    db_session: AsyncSession, state: LifecycleState
) -> None:
    account, record = await _record(db_session, state=state)

    with pytest.raises(PlacementNotPossible) as exc_info:
        await PlacementIntegrationService(db_session, clock=lambda: PLACED_AT).place(
            _command(account)
        )

    assert exc_info.value.current_state is state
    await db_session.refresh(record)
    assert record.lifecycle_state is state and record.updated_at == NOW
    assert await _placed_entries(db_session, record.id) == []


async def test_unknown_non_current_or_erased_account_is_not_found(
    db_session: AsyncSession,
) -> None:
    service = PlacementIntegrationService(db_session, clock=lambda: PLACED_AT)
    with pytest.raises(NotFound):
        await service.place(_command(uuid.uuid4()))

    erased_account, erased = await _record(db_session)
    erased.erased_at = NOW
    stale_account, stale = await _record(db_session)
    stale.is_current = False
    await db_session.commit()
    for account in (erased_account, stale_account):
        with pytest.raises(NotFound):
            await service.place(_command(account))
    for record in (erased, stale):
        await db_session.refresh(record)
        assert record.lifecycle_state is LifecycleState.APPROVED_ACTIVE


async def test_the_matching_since_export_sees_the_placed_record(db_session: AsyncSession) -> None:
    account, record = await _record(db_session)
    untouched_account, untouched = await _record(db_session)
    await PlacementIntegrationService(db_session, clock=lambda: PLACED_AT).place(_command(account))

    page = await MatchingExportService(db_session).list_eligible(
        since=PLACED_AT - timedelta(hours=1), cursor=None, limit=200
    )

    exported = {item.record_id: item for item in page.items}
    assert record.id in exported and untouched.id not in exported
    assert exported[record.id].lifecycle_state is LifecycleState.PLACED
    assert untouched_account != account


async def test_the_candidate_sees_the_placed_event_without_actor_or_application(
    db_session: AsyncSession,
) -> None:
    from app.schemas.timeline import TimelineEntrySelf

    account, record = await _record(db_session)
    command = _command(account)
    await PlacementIntegrationService(db_session, clock=lambda: PLACED_AT).place(command)

    visible = candidate_visible(await _placed_entries(db_session, record.id))
    assert len(visible) == 1
    dumped = TimelineEntrySelf.model_validate(visible[0]).model_dump_json()
    assert '"to_state":"Placed"' in dumped
    assert str(command.application_id) not in dumped
    assert "admin-7" not in dumped and "idempotency" not in dumped
