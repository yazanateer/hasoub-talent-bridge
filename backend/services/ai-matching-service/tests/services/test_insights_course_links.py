"""CourseLinkService (skill-gap-insights task 3.1; requirements 5.1 to 5.6)."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import CourseLink, CourseLinkEvent
from app.services.errors import (
    Forbidden,
    InvalidCourseTitle,
    InvalidCourseUrl,
    NotFound,
    TooManyCourseLinks,
    UnknownSkill,
)
from app.services.insights.course_links import (
    MAX_LINKS_PER_SKILL,
    CourseLinkService,
    check_title,
    check_url,
)
from app.services.session import Role, Session
from tests.conftest import requires_db
from tests.services.test_matching_service import Env as MatchEnv

ADMIN = Session(account_identifier="acc-admin-1", role=Role.HL_ADMIN)
OTHER_ADMIN = Session(account_identifier="acc-admin-2", role=Role.HL_ADMIN)
CANDIDATE = Session(account_identifier="acc-cand-1", role=Role.CANDIDATE)
REFERRER = Session(account_identifier="acc-ref-1", role=Role.REFERRER)
URL = "https://hasoub.example.org/courses/python"


# --- address and title rules, no database --------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        URL,
        "https://hasoub.example.org",
        "HTTPS://Hasoub.Example.org/a?b=c#d",
        "https://hasoub.example.org:8443/course",
        "https://xn--mgbh0fb.example/دورة",
        "  https://hasoub.example.org/x  ",
    ],
)
def test_a_full_https_address_is_accepted(url: str) -> None:
    assert check_url(url) == url.strip()


@pytest.mark.parametrize(
    ("url", "reason"),
    [
        ("http://hasoub.example.org/courses", "not_https"),
        ("ftp://hasoub.example.org/courses", "not_https"),
        ("javascript:alert(1)", "not_https"),
        ("hasoub.example.org/courses", "not_https"),
        ("https://", "no_host"),
        ("https:///courses/python", "no_host"),
        ("https://user@hasoub.example.org/", "has_user_info"),
        ("https://user:secret@hasoub.example.org/", "has_user_info"),
        ("https://@hasoub.example.org/", "has_user_info"),
        ("https://hasoub.example.org/a b", "malformed"),
        ("https://hasoub.example.org/\x00", "malformed"),
        ("https://hasoub.example.org:port/", "malformed"),
        ("https://[::1/", "malformed"),
        ("", "malformed"),
        ("   ", "malformed"),
        ("https://hasoub.example.org/" + "a" * 2_030, "too_long"),
    ],
)
def test_a_bad_address_is_refused_with_its_reason(url: str, reason: str) -> None:
    with pytest.raises(InvalidCourseUrl) as refused:
        check_url(url)

    assert refused.value.reason == reason
    assert refused.value.detail == {"reason": reason}
    assert refused.value.field == "url"
    assert refused.value.code == "invalid_course_url"
    assert refused.value.message


def test_an_address_of_exactly_2048_characters_is_accepted() -> None:
    url = "https://hasoub.example.org/" + "a" * (2_048 - len("https://hasoub.example.org/"))

    assert len(url) == 2_048
    assert check_url(url) == url


@pytest.mark.parametrize("title", ["A", "Python for beginners", "دورة بايثون", "x" * 120])
def test_a_title_of_1_to_120_characters_is_accepted(title: str) -> None:
    assert check_title(f" {title} ") == title


@pytest.mark.parametrize("title", ["", "   ", "x" * 121])
def test_an_empty_or_long_title_is_refused(title: str) -> None:
    with pytest.raises(InvalidCourseTitle) as refused:
        check_title(title)

    assert refused.value.field == "title"


class _NoDatabase:
    def __getattr__(self, name: str) -> Any:
        raise AssertionError(f"the database must not be touched ({name})")


@pytest.mark.parametrize("session", [CANDIDATE, REFERRER])
async def test_only_an_admin_may_list_or_change_links_and_nothing_is_read_first(
    session: Session,
) -> None:
    service = CourseLinkService(_NoDatabase())  # type: ignore[arg-type]

    with pytest.raises(Forbidden):
        await service.create(session=session, skill="python", title="Python", url=URL)
    with pytest.raises(Forbidden):
        await service.update(session=session, link_id=uuid.uuid4(), title="Python", url=URL)
    with pytest.raises(Forbidden):
        await service.remove(session=session, link_id=uuid.uuid4())
    with pytest.raises(Forbidden):
        await service.list_all(session=session)


# --- against Postgres, rolled back per test ------------------------------------

NOW = datetime(2026, 11, 27, 9, 0, tzinfo=UTC)


class Env(MatchEnv):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db)
        self.clock_now = NOW
        self.links = CourseLinkService(db, clock=self._clock)

    def _clock(self) -> datetime:
        self.clock_now += timedelta(minutes=1)
        return self.clock_now

    async def history(self, link_id: uuid.UUID) -> list[tuple[str, str, str, str]]:
        rows = await self.db.execute(
            select(
                CourseLinkEvent.action,
                CourseLinkEvent.title,
                CourseLinkEvent.url,
                CourseLinkEvent.actor_account_identifier,
            )
            .where(CourseLinkEvent.link_id == link_id)
            .order_by(CourseLinkEvent.created_at)
        )
        return [tuple(row) for row in rows]  # type: ignore[misc]

    async def count(self, model: Any) -> int:
        return int(await self.db.scalar(select(func.count()).select_from(model)) or 0)


@pytest.fixture
def env(db_session: AsyncSession) -> Env:
    return Env(db_session)


def _unique_skill() -> str:
    return f"zzskill{uuid.uuid4().hex[:10]}"


@pytest.mark.integration
@requires_db
async def test_an_admin_attaches_a_link_and_the_history_records_it(env: Env) -> None:
    link = await env.links.create(
        session=ADMIN, skill="Python", title=" Python for beginners ", url=URL
    )

    assert (link.skill, link.title, link.url) == ("python", "Python for beginners", URL)
    assert link.actor_account_identifier == ADMIN.account_identifier
    assert link.created_at == link.updated_at
    assert await env.history(link.id) == [
        ("created", "Python for beginners", URL, ADMIN.account_identifier)
    ]
    assert (await env.links.for_skills(["python"]))["python"] == [link]


@pytest.mark.integration
@requires_db
async def test_a_skill_named_in_any_language_is_keyed_by_its_canonical_token(env: Env) -> None:
    hebrew = await env.links.create(session=ADMIN, skill="פייתון", title="Course A", url=URL)
    arabic = await env.links.create(session=ADMIN, skill="بايثون", title="Course B", url=URL)

    assert hebrew.skill == arabic.skill == "python"
    assert [link.id for link in (await env.links.for_skills({"python"}))["python"]] == [
        hebrew.id,
        arabic.id,
    ]


@pytest.mark.integration
@requires_db
async def test_an_unknown_skill_is_accepted_only_when_an_open_job_lists_it(env: Env) -> None:
    required, nice, closed, nowhere = (_unique_skill() for _ in range(4))
    await env.job(required_skills=[required], nice_to_have_skills=[nice])
    await env.job(required_skills=[closed], nice_to_have_skills=[], status="Closed")

    for skill in (required, nice.upper()):
        link = await env.links.create(session=ADMIN, skill=skill, title="Course", url=URL)
        assert link.skill == skill.lower()
    for skill in (closed, nowhere, "   "):
        with pytest.raises(UnknownSkill):
            await env.links.create(session=ADMIN, skill=skill, title="Course", url=URL)

    assert set(await env.links.for_skills([required, nice, closed, nowhere])) == {required, nice}


@pytest.mark.integration
@requires_db
async def test_a_fourth_link_for_a_skill_is_refused_and_nothing_is_stored(env: Env) -> None:
    for index in range(MAX_LINKS_PER_SKILL):
        await env.links.create(session=ADMIN, skill="docker", title=f"Course {index}", url=URL)
    links, events = await env.count(CourseLink), await env.count(CourseLinkEvent)

    with pytest.raises(TooManyCourseLinks) as refused:
        await env.links.create(session=ADMIN, skill="Docker", title="One more", url=URL)

    assert refused.value.detail == {"limit": MAX_LINKS_PER_SKILL}
    assert (await env.count(CourseLink), await env.count(CourseLinkEvent)) == (links, events)
    # Another skill is not affected by docker's limit.
    await env.links.create(session=ADMIN, skill="aws", title="AWS", url=URL)


@pytest.mark.integration
@requires_db
async def test_an_edit_shows_from_the_next_read_and_is_recorded(env: Env) -> None:
    link = await env.links.create(session=ADMIN, skill="sql", title="SQL basics", url=URL)
    new_url = "https://hasoub.example.org/courses/sql-2"

    edited = await env.links.update(
        session=OTHER_ADMIN, link_id=link.id, title="SQL, second edition", url=new_url
    )

    assert (edited.skill, edited.title, edited.url) == ("sql", "SQL, second edition", new_url)
    assert edited.updated_at > edited.created_at
    assert edited.actor_account_identifier == OTHER_ADMIN.account_identifier
    stored = (await env.links.for_skills(["sql"]))["sql"]
    assert [(row.title, row.url) for row in stored] == [("SQL, second edition", new_url)]
    assert await env.history(link.id) == [
        ("created", "SQL basics", URL, ADMIN.account_identifier),
        ("updated", "SQL, second edition", new_url, OTHER_ADMIN.account_identifier),
    ]


@pytest.mark.integration
@requires_db
async def test_a_removed_link_is_gone_and_its_history_stays(env: Env) -> None:
    link = await env.links.create(session=ADMIN, skill="react", title="React", url=URL)

    await env.links.remove(session=OTHER_ADMIN, link_id=link.id)

    assert await env.links.for_skills(["react"]) == {}
    assert link.id not in {row.id for row in await env.links.list_all(session=ADMIN)}
    assert await env.history(link.id) == [
        ("created", "React", URL, ADMIN.account_identifier),
        ("removed", "React", URL, OTHER_ADMIN.account_identifier),
    ]


@pytest.mark.integration
@requires_db
async def test_a_missing_link_cannot_be_edited_or_removed(env: Env) -> None:
    events = await env.count(CourseLinkEvent)

    with pytest.raises(NotFound):
        await env.links.update(session=ADMIN, link_id=uuid.uuid4(), title="X", url=URL)
    with pytest.raises(NotFound):
        await env.links.remove(session=ADMIN, link_id=uuid.uuid4())

    assert await env.count(CourseLinkEvent) == events


@pytest.mark.integration
@requires_db
@pytest.mark.parametrize("session", [CANDIDATE, REFERRER])
async def test_a_refused_change_leaves_links_and_history_untouched(
    env: Env, session: Session
) -> None:
    link = await env.links.create(session=ADMIN, skill="git", title="Git", url=URL)
    before = await env.history(link.id)

    with pytest.raises(Forbidden):
        await env.links.create(session=session, skill="git", title="Mine", url=URL)
    with pytest.raises(Forbidden):
        await env.links.update(session=session, link_id=link.id, title="Mine", url=URL)
    with pytest.raises(Forbidden):
        await env.links.remove(session=session, link_id=link.id)

    stored = (await env.links.for_skills(["git"]))["git"]
    assert [(row.title, row.url) for row in stored] == [("Git", URL)]
    assert await env.history(link.id) == before


@pytest.mark.integration
@requires_db
@pytest.mark.parametrize(
    ("title", "url", "error"),
    [
        ("", URL, InvalidCourseTitle),
        ("x" * 121, URL, InvalidCourseTitle),
        ("Fine", "http://hasoub.example.org/", InvalidCourseUrl),
        ("Fine", "https://user@hasoub.example.org/", InvalidCourseUrl),
    ],
)
async def test_an_invalid_link_changes_nothing(
    env: Env, title: str, url: str, error: type[Exception]
) -> None:
    link = await env.links.create(session=ADMIN, skill="linux", title="Linux", url=URL)
    links, events = await env.count(CourseLink), await env.count(CourseLinkEvent)

    with pytest.raises(error):
        await env.links.create(session=ADMIN, skill="linux", title=title, url=url)
    with pytest.raises(error):
        await env.links.update(session=ADMIN, link_id=link.id, title=title, url=url)

    assert (await env.count(CourseLink), await env.count(CourseLinkEvent)) == (links, events)
    stored = (await env.links.for_skills(["linux"]))["linux"]
    assert [(row.title, row.url) for row in stored] == [("Linux", URL)]


@pytest.mark.integration
@requires_db
async def test_reads_list_every_link_by_skill_then_oldest_first(env: Env) -> None:
    b1 = await env.links.create(session=ADMIN, skill="sql", title="B1", url=URL)
    a1 = await env.links.create(session=ADMIN, skill="aws", title="A1", url=URL)
    b2 = await env.links.create(session=ADMIN, skill="sql", title="B2", url=URL)

    ours = [
        row.id for row in await env.links.list_all(session=ADMIN) if row.id in {a1.id, b1.id, b2.id}
    ]
    assert ours == [a1.id, b1.id, b2.id]
    assert await env.links.for_skills([]) == {}
    grouped = await env.links.for_skills(["sql", "aws", "rust"])
    assert {skill: [row.id for row in rows] for skill, rows in grouped.items()} == {
        "aws": [a1.id],
        "sql": [b1.id, b2.id],
    }
