"""CourseLinkService: HasoubLabs courses attached to a skill (skill-gap-insights 5).

HL_Admins create, change and remove Course_Links (5.1, 5.2, 5.6); every change also
writes one append-only ``course_link_event`` row with the actor, the action and the
time (5.5). Reads go straight to the table with no cache, so a change shows from
the next page view (5.2). Nothing here suggests a course of its own: a skill with
no link simply has none (5.4).

A skill is keyed by the same token Jobs store: the canonical token when the
vocabulary knows the name, else the folded name, which must then appear in some
Open_Job's requirements so a link is never attached to a skill nobody asks for.
"""

import uuid
from collections import defaultdict
from collections.abc import Callable, Collection
from datetime import UTC, datetime
from urllib.parse import urlsplit

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.jobs import OPEN_STATUS
from app.models.insights import COURSE_TITLE_LENGTH, COURSE_URL_LENGTH, CourseLink, CourseLinkEvent
from app.models.job_snapshot import JobSnapshot
from app.services.errors import (
    Forbidden,
    InvalidCourseTitle,
    InvalidCourseUrl,
    NotFound,
    TooManyCourseLinks,
    UnknownSkill,
)
from app.services.session import Session
from app.services.skills import fold, normalize

MAX_LINKS_PER_SKILL = 3


def check_url(url: str) -> str:
    """The address as stored, or ``InvalidCourseUrl`` naming the broken rule (5.3).

    Only a full ``https`` address with a host and no user or password part, at most
    2,048 characters, with no spaces or control characters. Surrounding
    whitespace is dropped.
    """
    url = url.strip()
    if len(url) > COURSE_URL_LENGTH:
        raise InvalidCourseUrl("too_long", "The course address is longer than 2,048 characters.")
    if not url or any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in url):
        raise InvalidCourseUrl("malformed", "The course address is not a valid web address.")
    try:
        parts = urlsplit(url)
        parts.port  # noqa: B018  (raises on a port that is not a number)
    except ValueError:
        raise InvalidCourseUrl(
            "malformed", "The course address is not a valid web address."
        ) from None
    if parts.scheme.lower() != "https":
        raise InvalidCourseUrl("not_https", "The course address must start with https://.")
    if parts.username is not None or parts.password is not None or "@" in parts.netloc:
        raise InvalidCourseUrl(
            "has_user_info", "The course address must not contain a user name or password."
        )
    if not parts.hostname:
        raise InvalidCourseUrl("no_host", "The course address has no website name.")
    return url


def check_title(title: str) -> str:
    """The title as stored, trimmed, or ``InvalidCourseTitle`` when empty or too long."""
    title = title.strip()
    if not 1 <= len(title) <= COURSE_TITLE_LENGTH:
        raise InvalidCourseTitle()
    return title


class CourseLinkService:
    def __init__(
        self, db: AsyncSession, *, clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    ) -> None:
        self._db = db
        self._clock = clock

    @staticmethod
    def _require_admin(session: Session) -> None:
        if not session.is_admin:
            raise Forbidden()

    # --- reads ---------------------------------------------------------------------

    async def list_all(self, *, session: Session) -> list[CourseLink]:
        """Every Course_Link, by skill, then oldest first; HL_Admin only (5.6)."""
        self._require_admin(session)
        rows = await self._db.scalars(
            select(CourseLink).order_by(CourseLink.skill, CourseLink.created_at, CourseLink.id)
        )
        return list(rows.all())

    async def for_skills(self, skills: Collection[str]) -> dict[str, list[CourseLink]]:
        """The Course_Links of these skill tokens, oldest first; a skill with none is absent."""
        if not skills:
            return {}
        rows = await self._db.scalars(
            select(CourseLink)
            .where(CourseLink.skill.in_(set(skills)))
            .order_by(CourseLink.skill, CourseLink.created_at, CourseLink.id)
        )
        found: dict[str, list[CourseLink]] = defaultdict(list)
        for link in rows.all():
            found[link.skill].append(link)
        return dict(found)

    # --- writes (HL_Admin only, each with one history row) -------------------------

    async def create(self, *, session: Session, skill: str, title: str, url: str) -> CourseLink:
        self._require_admin(session)
        title, url = check_title(title), check_url(url)
        token = await self._skill_token(skill)
        # Serialise creates for one skill so two at once cannot pass the limit together.
        await self._db.execute(
            select(func.pg_advisory_xact_lock(func.hashtext(f"course_link:{token}")))
        )
        existing = await self._db.scalar(
            select(func.count()).select_from(CourseLink).where(CourseLink.skill == token)
        )
        if (existing or 0) >= MAX_LINKS_PER_SKILL:
            await self._db.rollback()
            raise TooManyCourseLinks(limit=MAX_LINKS_PER_SKILL)
        now = self._clock()
        link = CourseLink(
            id=uuid.uuid4(),
            skill=token,
            title=title,
            url=url,
            created_at=now,
            updated_at=now,
            actor_account_identifier=session.account_identifier,
        )
        self._db.add(link)
        self._db.add(self._event(link, "created", session, now))
        await self._db.commit()
        return link

    async def update(
        self, *, session: Session, link_id: uuid.UUID, title: str, url: str
    ) -> CourseLink:
        self._require_admin(session)
        title, url = check_title(title), check_url(url)
        link = await self._db.get(CourseLink, link_id, with_for_update=True)
        if link is None:
            await self._db.rollback()
            raise NotFound()
        now = self._clock()
        link.title, link.url, link.updated_at = title, url, now
        # The link names its last editor, like ``updated_at``; the history keeps everyone.
        link.actor_account_identifier = session.account_identifier
        self._db.add(self._event(link, "updated", session, now))
        await self._db.commit()
        return link

    async def remove(self, *, session: Session, link_id: uuid.UUID) -> None:
        self._require_admin(session)
        link = await self._db.get(CourseLink, link_id, with_for_update=True)
        if link is None:
            await self._db.rollback()
            raise NotFound()
        self._db.add(self._event(link, "removed", session, self._clock()))
        await self._db.delete(link)
        await self._db.commit()

    # --- helpers -------------------------------------------------------------------

    async def _skill_token(self, skill: str) -> str:
        """The stored token for ``skill``, or ``UnknownSkill``."""
        canonical = normalize(skill)
        if canonical is not None:
            return canonical
        token = fold(skill)
        if not token:
            raise UnknownSkill()
        listed = await self._db.scalar(
            select(JobSnapshot.job_id)
            .where(
                JobSnapshot.status == OPEN_STATUS,
                or_(
                    JobSnapshot.required_skills.contains([token]),
                    JobSnapshot.nice_to_have_skills.contains([token]),
                ),
            )
            .limit(1)
        )
        if listed is None:
            raise UnknownSkill()
        return token

    @staticmethod
    def _event(link: CourseLink, action: str, session: Session, at: datetime) -> CourseLinkEvent:
        return CourseLinkEvent(
            id=uuid.uuid4(),
            link_id=link.id,
            action=action,
            skill=link.skill,
            title=link.title,
            url=link.url,
            actor_account_identifier=session.account_identifier,
            created_at=at,
        )
