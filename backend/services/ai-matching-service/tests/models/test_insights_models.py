"""Skill-gap-insights tables (task 2.2; requirement 5.5): the course link history is append-only."""

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import CourseLink, CourseLinkEvent
from app.models.insights import CourseLinkEventImmutable, _reject_mutation
from tests.conftest import requires_db

NOW = datetime(2026, 11, 27, tzinfo=UTC)


def _event(link_id: uuid.UUID, action: str = "created") -> CourseLinkEvent:
    return CourseLinkEvent(
        id=uuid.uuid4(),
        link_id=link_id,
        action=action,
        skill="python",
        title="Python for beginners",
        url="https://hasoub.example.org/courses/python",
        actor_account_identifier="acc-admin-1",
        created_at=NOW,
    )


def test_course_link_history_rejects_update_and_delete() -> None:
    assert event.contains(CourseLinkEvent, "before_update", _reject_mutation)
    assert event.contains(CourseLinkEvent, "before_delete", _reject_mutation)
    with pytest.raises(CourseLinkEventImmutable):
        _reject_mutation(None, None, _event(uuid.uuid4()))


def test_the_course_link_itself_stays_editable() -> None:
    # Only the history is append-only; HL_Admins edit and remove links (5.2).
    assert not event.contains(CourseLink, "before_update", _reject_mutation)
    assert not event.contains(CourseLink, "before_delete", _reject_mutation)


@pytest.mark.integration
@requires_db
async def test_a_stored_history_entry_cannot_be_changed_or_removed(
    db_session: AsyncSession,
) -> None:
    entry = _event(uuid.uuid4())
    entry_id = entry.id
    db_session.add(entry)
    await db_session.commit()

    async def stored() -> CourseLinkEvent:
        # A rollback expires loaded objects, so each step reads the row afresh.
        found = await db_session.scalar(
            select(CourseLinkEvent).where(CourseLinkEvent.id == entry_id)
        )
        assert found is not None
        return found

    changed = await stored()
    changed.title = "Renamed afterwards"
    with pytest.raises(CourseLinkEventImmutable):
        await db_session.flush()
    await db_session.rollback()

    await db_session.delete(await stored())
    with pytest.raises(CourseLinkEventImmutable):
        await db_session.flush()
    await db_session.rollback()

    assert (await stored()).title == "Python for beginners"


@pytest.mark.integration
@requires_db
async def test_history_outlives_a_removed_link(db_session: AsyncSession) -> None:
    link = CourseLink(
        id=uuid.uuid4(),
        skill="python",
        title="Python for beginners",
        url="https://hasoub.example.org/courses/python",
        created_at=NOW,
        updated_at=NOW,
        actor_account_identifier="acc-admin-1",
    )
    db_session.add_all([link, _event(link.id), _event(link.id, "removed")])
    await db_session.commit()

    await db_session.delete(link)
    await db_session.commit()

    history = (
        await db_session.scalars(
            select(CourseLinkEvent.action).where(CourseLinkEvent.link_id == link.id)
        )
    ).all()
    assert sorted(history) == ["created", "removed"]
