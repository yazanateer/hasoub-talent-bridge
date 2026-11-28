"""AssistantService: one Question in, one grounded Answer out (ai-help-assistant design).

The steps, in order: the gate (length and daily allowance, counted before any model
call); routing, where the model proposes Topics and only those of the Asker's Role
survive; the context, read from sources with the Asker's own token; the model's
Answer, grounded in that context; and the Source_Links, built from the cited
Facts' fixed routes, never from model output (3.4).

A request to act (apply, approve...) is answered with the help entry for that
action and a link to the page where the Asker does it; nothing is ever performed
here, and every source call is a GET (4.1, 4.3). A Question with no Topic of the
Asker's Role gets the refusal text, which neither confirms nor denies that such
data exists (2.8). A model failure or timeout is ``AssistantUnavailable``; the
Question still counts (5.2, 8.1). A source that fails leaves its Topic out and
the Answer says that part is unavailable (8.2).

No Question or Answer text is logged or stored anywhere (6.4).
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

from app.services.assistant.context import ROUTES, ContextBuilder, ContextPack, Fact
from app.services.assistant.gate import (
    Admission,
    DailyLimitReached,
    QuestionEmpty,
    QuestionTooLong,
)
from app.services.assistant.help import DONT_KNOW, REFUSAL, UNAVAILABLE, HelpEntry, HelpLibrary
from app.services.assistant.topics import Action, Entity, Topic, allowed_topics, topics_for
from app.services.errors import (
    AssistantDisabled,
    AssistantUnavailable,
    DailyLimitReachedError,
    QuestionEmptyError,
    QuestionTooLongError,
)
from app.services.grounding import GroundedAnswer
from app.services.model_client import AnswerFact, AnswerHelp, Lang, RouteDraft
from app.services.session import Role, Session

# Source_Links shown under one Answer.
MAX_SOURCES = 4

# Labels whose value names the page a link opens: a job's title, a candidate's name.
_NAME_LABELS = frozenset({"job.title", "candidate.name", "application.job"})

# Where a "don't know" Answer sends the Asker when no Fact points somewhere (3.2).
_FALLBACK_ROUTE: dict[Role, str] = {
    Role.CANDIDATE: ROUTES["candidate_threads"],
    Role.REFERRER: ROUTES["referrer_threads"],
    Role.HL_ADMIN: ROUTES["admin_home"],
}


class Gate(Protocol):
    async def admit(self, *, account_identifier: str, question: str) -> Admission: ...


class AssistantModel(Protocol):
    """The guarded model of ``LoggedModelClient``: recorded, timed and grounded."""

    async def route_question(
        self,
        *,
        question: str,
        role: Role,
        topics: Sequence[Topic],
        language: Lang,
        timeout_seconds: float,
    ) -> RouteDraft: ...

    async def answer(
        self,
        *,
        question: str,
        language: Lang,
        facts: Sequence[AnswerFact],
        help: Sequence[AnswerHelp],
        dont_know: AnswerHelp,
        fallback_route: str | None,
        timeout_seconds: float,
        role: Role,
        topics: Sequence[Topic],
        record_ids: Sequence[str] = (),
        job_ids: Sequence[str] = (),
    ) -> GroundedAnswer: ...


@dataclass(frozen=True)
class SourceLink:
    """A link under an Answer: an i18n key for its label, the label's values, a page."""

    label_key: str
    path: str
    label_args: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Answer:
    text: str
    sources: tuple[SourceLink, ...]
    grounded: bool
    remaining_today: int


# The i18n key of each fixed page, by its route (the Frontend's assistant.sources.*).
_ROUTE_KEYS = {path: f"assistant.sources.{name}" for name, path in ROUTES.items()}
_ROUTE_KEYS["/admin/candidates"] = "assistant.sources.admin_candidates"
# Pages with an id in their path, by prefix and suffix.
_PATTERNS: tuple[tuple[str, str, str], ...] = (
    ("/candidate/jobs/", "", "assistant.sources.candidate_job"),
    ("/admin/jobs/", "/ranking", "assistant.sources.admin_job_ranking"),
    ("/admin/candidates/", "", "assistant.sources.admin_candidate"),
    ("/candidate/", "", "assistant.sources.page"),
    ("/referrer/", "", "assistant.sources.page"),
    ("/admin/", "", "assistant.sources.page"),
)


def link_for(path: str, facts: Sequence[Fact]) -> SourceLink:
    """The link to ``path``, labelled by a fixed key; a job or person page is named.

    The name comes from a Fact of this request with that same route, so a label
    is data the Asker can already see, never model text.
    """
    if key := _ROUTE_KEYS.get(path):
        return SourceLink(label_key=key, path=path)
    for prefix, suffix, key in _PATTERNS:
        if path.startswith(prefix) and path.endswith(suffix):
            name = next(
                (f.value for f in facts if f.route == path and f.label in _NAME_LABELS), None
            )
            if key == "assistant.sources.page" or name is None:
                return SourceLink(label_key="assistant.sources.page", path=path)
            return SourceLink(label_key=key, path=path, label_args={"name": name})
    return SourceLink(label_key="assistant.sources.page", path=path)


def _links(paths: Sequence[str | None], facts: Sequence[Fact]) -> tuple[SourceLink, ...]:
    unique = [path for path in dict.fromkeys(paths) if path]
    return tuple(link_for(path, facts) for path in unique[:MAX_SOURCES])


def _action(raw: str | None) -> Action | None:
    if raw is None:
        return None
    try:
        return Action(raw)
    except ValueError:
        return None


def _mentions(draft: RouteDraft) -> dict[Entity, str]:
    """The first mention of each entity; resolving it is the ContextBuilder's job."""
    found: dict[Entity, str] = {}
    for mention in draft.mentions:
        found.setdefault(mention.entity, mention.text)
    return found


class AssistantService:
    def __init__(
        self,
        *,
        enabled: bool,
        gate: Gate,
        model: AssistantModel,
        context: ContextBuilder,
        help_library: HelpLibrary,
        model_timeout_seconds: float,
    ) -> None:
        self._enabled = enabled
        self._gate = gate
        self._model = model
        self._context = context
        self._help = help_library
        self._timeout = model_timeout_seconds

    async def ask(self, *, session: Session, token: str, question: str, language: Lang) -> Answer:
        if not self._enabled:
            raise AssistantDisabled()
        admission = await self._admit(session, question)
        return await self._answer(session, token, admission, language)

    async def _admit(self, session: Session, question: str) -> Admission:
        try:
            return await self._gate.admit(
                account_identifier=session.account_identifier, question=question
            )
        except QuestionEmpty as exc:
            raise QuestionEmptyError() from exc
        except QuestionTooLong as exc:
            raise QuestionTooLongError(max_chars=exc.max_chars) from exc
        except DailyLimitReached as exc:
            raise DailyLimitReachedError(retry_after=exc.retry_after) from exc

    async def _route(self, session: Session, question: str, language: Lang) -> RouteDraft:
        try:
            return await self._model.route_question(
                question=question,
                role=session.role,
                topics=sorted(topics_for(session.role)),
                language=language,
                timeout_seconds=self._timeout,
            )
        except Exception as exc:
            raise AssistantUnavailable() from exc

    async def _answer(
        self, session: Session, token: str, admission: Admission, language: Lang
    ) -> Answer:
        question = admission.question
        draft = await self._route(session, question, language)
        remaining = admission.remaining_today

        # A request to act: the help for it and the page where it is done (4.3).
        if (action := _action(draft.action)) is not None:
            entry, route = self._help.for_action(session.role, action, language)
            return Answer(
                text=entry.text,
                sources=_links([route], ()),
                grounded=True,
                remaining_today=remaining,
            )

        # Only Topics of the Asker's own Role; what a Question claims about its
        # Asker changes nothing (2.2, 2.8).
        topics = allowed_topics(session.role, draft.topics)
        if not topics:
            refusal = self._help.entry(REFUSAL, language)
            return Answer(text=refusal.text, sources=(), grounded=False, remaining_today=remaining)

        pack = await self._context.build(
            session=session,
            token=token,
            topics=topics,
            mentions=_mentions(draft),
            language=language,
        )
        grounded = await self._grounded(session, question, language, topics, pack)
        text = grounded.text
        if pack.unavailable:
            text = f"{text} {self._help.text(UNAVAILABLE, language)}"
        by_id = {fact.id: fact for fact in pack.facts}
        if grounded.grounded:
            paths = [by_id[i].route for i in grounded.fact_ids if i in by_id]
        else:
            paths = [grounded.route]
        return Answer(
            text=text,
            sources=_links(paths, pack.facts),
            grounded=grounded.grounded,
            remaining_today=remaining,
        )

    async def _grounded(
        self,
        session: Session,
        question: str,
        language: Lang,
        topics: Sequence[Topic],
        pack: ContextPack,
    ) -> GroundedAnswer:
        help_entries: list[HelpEntry] = self._help.for_topics(topics, language)
        fallback = next(
            (fact.route for fact in pack.facts if fact.route),
            _FALLBACK_ROUTE[session.role],
        )
        try:
            return await self._model.answer(
                question=question,
                language=language,
                facts=pack.facts,
                help=help_entries,
                dont_know=self._help.entry(DONT_KNOW, language),
                fallback_route=fallback,
                timeout_seconds=self._timeout,
                role=session.role,
                topics=topics,
                record_ids=pack.record_ids,
                job_ids=pack.job_ids,
            )
        except Exception as exc:
            raise AssistantUnavailable() from exc
