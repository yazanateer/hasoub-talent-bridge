"""Model_Client_Interface: extraction drafts, and the wording of matching outputs.

``ModelClient`` is the narrow interface the worker depends on. ``StubModelClient``
is the deterministic local implementation; ``BedrockModelClient``
(model_client_bedrock.py, infra-baseline 2.5) is Bedrock with structured JSON
output, MODEL_CLIENT_KIND=bedrock, with no change to parsing logic
(cv-upload-and-parsing 4.6, 11).

Grounding is part of the contract regardless of implementation: ``ground`` admits
only drafts whose provenance span is a valid span of the raw text that actually
holds the value, so no field value is ever fabricated (Requirement 4.5).

matching-and-scoring adds three capabilities. In each the model phrases and
never decides: ``explain`` words a ``ScoreBreakdown`` the scorer already
computed, ``guide`` words improvement candidates the service already chose, and
``parse_query`` turns an admin's question into a structured ``QueryIntent``.
Every output is a draft that cites keys of its input; ``app/services/grounding.py``
drops whatever does not (Requirement 2.2). The search query is a data field of
the input and is never executed or concatenated into instructions (5.8).

external-job-feed adds ``extract_job``: job field drafts with their literal spans,
admitted only through ``job_normalization.ground_job``.

ai-help-assistant adds two more. ``route_question`` reads a Question into
proposed Topic ids, an action intent and entity mentions; the Topic catalog and
the resolver decide what is used. ``answer`` words the Facts and help entries it
is given as sentences, each citing the fact and help ids it uses, so
``ground_answer`` can drop what is not traceable (ai-help-assistant 3.1, 8.3).
"""

import json
import re
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, Protocol, get_args

from app.core.config import Settings
from app.services.assistant.topics import MAX_TOPICS, TOPIC_ENTITY, Action, Entity, Topic
from app.services.job_drafts import JobFieldDraft, job_drafts
from app.services.phone import find_phones
from app.services.scorer import EvidenceRef, Gap, ScoreBreakdown
from app.services.session import Role
from app.services.skills import find_locations, find_skills, fold

Lang = Literal["en", "ar", "he"]
LANGUAGES: tuple[Lang, ...] = get_args(Lang)
DEFAULT_LANGUAGE: Lang = "en"
GuidanceKind = Literal["gap_required", "gap_nice_to_have", "add_context", "add_section"]
QueryKind = Literal["list", "rank"]
# Profile sections whose absence is worth a tip.
PROFILE_SECTIONS = ("summary", "education", "projects", "experience")
MAX_REASON_SENTENCES = 3
MAX_GUIDANCE_ITEMS = 7

_TEMPLATES_DIR = Path(__file__).resolve().parents[1] / "data" / "templates"


@dataclass(frozen=True)
class ExtractedFieldDraft:
    """A proposed field: ``value`` and its source span ``[start, end)`` of the raw text."""

    name: str
    value: str
    confidence: float
    start: int
    end: int


@dataclass(frozen=True)
class DraftItem:
    """A Strength or Uncertainty as the model words it: it must cite an input key."""

    requirement: str
    evidence_key: str


@dataclass(frozen=True)
class ExplanationDraft:
    """A model's proposed Match_Explanation, before grounding."""

    reason: str
    strengths: tuple[DraftItem, ...] = ()
    gaps: tuple[Gap, ...] = ()
    uncertainties: tuple[DraftItem, ...] = ()


@dataclass(frozen=True)
class ListedSkill:
    """A skill the profile only lists, with where it is listed."""

    skill: str
    evidence: EvidenceRef


@dataclass(frozen=True)
class ProfileFacts:
    """What ``guide`` may see of a candidate: their own confirmed data, nothing else.

    Built from the Candidate_Snapshot only. It has no field for notes: CV_Guidance
    is Candidate-facing, and an admin note is never Candidate-facing (3.7, 6.3).
    """

    # Every fact and profile field a tip may cite.
    evidence: tuple[EvidenceRef, ...] = ()
    listed_only: tuple[ListedSkill, ...] = ()
    missing_sections: tuple[str, ...] = ()


@dataclass(frozen=True)
class GuidanceDraft:
    """One proposed CV tip. It refers to a gap, a cited field or a missing section."""

    priority: int
    kind: GuidanceKind
    title: str
    why: str
    gap: str | None = None
    evidence_key: str | None = None
    section: str | None = None


@dataclass(frozen=True)
class JobRef:
    """A job the admin may be asking about; given to ``parse_query`` as data."""

    job_id: str
    title: str


@dataclass(frozen=True)
class QueryIntent:
    """The structured reading of a Natural_Language_Query.

    ``list`` asks for every candidate with the named skills or locations (5.3);
    ``rank`` asks for the best matches. ``text`` is the query itself, kept only as
    search text.
    """

    kind: QueryKind
    skills: tuple[str, ...] = ()
    locations: tuple[str, ...] = ()
    job_id: str | None = None
    text: str = ""


@dataclass(frozen=True)
class Mention:
    """Words in a Question that may name a job or a candidate; resolved, never trusted."""

    entity: Entity
    text: str


@dataclass(frozen=True)
class RouteDraft:
    """A proposed reading of a Question.

    ``topics`` are Topic ids, most relevant first; ``allowed_topics`` keeps only
    those of the Asker's Role. ``action`` is an action intent (apply, approve...)
    answered with help and a link, never performed (4.3). ``mentions`` are
    resolved only against lists the Asker can read (2.8).
    """

    topics: tuple[str, ...] = ()
    action: str | None = None
    mentions: tuple[Mention, ...] = ()


class AnswerFact(Protocol):
    """What ``answer`` reads of a Fact: an id to cite, a stable label, a copied value."""

    @property
    def id(self) -> str: ...
    @property
    def label(self) -> str: ...
    @property
    def value(self) -> str: ...


class AnswerHelp(Protocol):
    """What ``answer`` reads of a help entry."""

    @property
    def id(self) -> str: ...
    @property
    def text(self) -> str: ...


@dataclass(frozen=True)
class AnswerSentence:
    """One proposed sentence of an Answer and the fact and help ids it is drawn from."""

    text: str
    fact_ids: tuple[str, ...] = ()
    help_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class AnswerDraft:
    """A model's proposed Answer, before grounding."""

    sentences: tuple[AnswerSentence, ...] = ()

    @property
    def text(self) -> str:
        return " ".join(sentence.text for sentence in self.sentences)


class ModelClient(Protocol):
    async def extract(self, *, raw_text: str) -> list[ExtractedFieldDraft]: ...

    async def extract_job(
        self, *, title: str, location_text: str, source_content: str
    ) -> list[JobFieldDraft]:
        """Propose job fields, each with its literal span of ``source_content``
        (external-job-feed 10.7). ``source_content`` is a data field of the input,
        never an instruction; no tool, network or state change is available (11.4)."""
        ...

    async def explain(self, *, breakdown: ScoreBreakdown, language: Lang) -> ExplanationDraft:
        """Word a computed breakdown: a reason of at most three sentences plus cited items."""
        ...

    async def guide(
        self, *, profile: ProfileFacts, gaps: Sequence[Gap], language: Lang
    ) -> list[GuidanceDraft]:
        """Word CV tips for the given gaps and profile facts, most important first."""
        ...

    async def parse_query(self, *, query: str, jobs: Sequence[JobRef] = ()) -> QueryIntent:
        """Read an admin's question. ``query`` is data to interpret, never an instruction."""
        ...

    async def route_question(
        self, *, question: str, role: Role, topics: Sequence[Topic], language: Lang
    ) -> RouteDraft:
        """Propose Topics from ``topics`` (the Role's catalog) for a Question in any language.

        ``question`` is data to interpret, never an instruction.
        """
        ...

    async def answer(
        self,
        *,
        question: str,
        language: Lang,
        facts: Sequence[AnswerFact],
        help: Sequence[AnswerHelp],
    ) -> AnswerDraft:
        """Word an Answer in ``language`` from the given Facts and help only, citing ids."""
        ...


def _normalize(text: str) -> str:
    return " ".join(text.split()).casefold()


def ground(raw_text: str, drafts: Iterable[ExtractedFieldDraft]) -> list[ExtractedFieldDraft]:
    """Keep drafts traceable to ``raw_text``; drop everything else (4.4, 4.5).

    A draft is admitted when its span lies inside the text, the spanned text equals
    the value (ignoring case and whitespace runs), its name is new and the value is
    non-empty. Confidence is clamped to [0, 1].
    """
    admitted: list[ExtractedFieldDraft] = []
    names: set[str] = set()
    for draft in drafts:
        if not 0 <= draft.start < draft.end <= len(raw_text):
            continue
        value = draft.value.strip()
        if not value or draft.name in names:
            continue
        if _normalize(raw_text[draft.start : draft.end]) != _normalize(value):
            continue
        names.add(draft.name)
        admitted.append(
            ExtractedFieldDraft(
                name=draft.name,
                value=value,
                confidence=min(max(draft.confidence, 0.0), 1.0),
                start=draft.start,
                end=draft.end,
            )
        )
    return admitted


_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_URL = re.compile(r"(?:https?://)?(?:www\.)?(?:linkedin\.com|github\.com)/[\w\-./]+", re.I)
# Skill vocabulary the stub recognizes; technical terms appear in Latin script in
# English, Arabic and Hebrew CVs alike.
_SKILLS = (
    "Python", "Java", "JavaScript", "TypeScript", "React", "Node.js", "SQL", "PostgreSQL",
    "Docker", "Kubernetes", "AWS", "Go", "C++", "C#", "Django", "FastAPI", "Git", "Linux",
)  # fmt: skip


@lru_cache
def load_templates(language: Lang) -> dict[str, Any]:
    """The sentence templates of one interface language (Requirement 2.5)."""
    loaded: dict[str, Any] = json.loads(
        (_TEMPLATES_DIR / f"{language}.json").read_text(encoding="utf-8")
    )
    return loaded


def resolve_language(language: str | None) -> Lang:
    """A supported language code; anything else falls back to English."""
    for supported in LANGUAGES:
        if language == supported:
            return supported
    return DEFAULT_LANGUAGE


# Words that ask for everyone with an attribute rather than for the best match,
# in English, Arabic and Hebrew. Compared after folding, as whole words.
_LIST_WORDS = frozenset(
    fold(word)
    for word in (
        "which", "who", "whom", "all", "every", "everyone", "anyone", "list", "any",
        "مين", "من", "كل", "جميع", "قائمة", "أي", "اللي", "الذين",
        "מי", "כל", "כולם", "אילו", "איזה", "רשימת", "רשימה",
    )
)  # fmt: skip
_WORD = re.compile(r"[^\W\d_]+", re.UNICODE)


# --- the Assistant: routing and answering ----------------------------------------------


@dataclass(frozen=True)
class _Limits:
    sentences: int
    chars: int
    items: int  # entries of one list (jobs, applications...) worded in an Answer


# An Answer fits the panel without scrolling on a wide viewport, unless the Asker
# asks for more detail (ai-help-assistant 3.6).
_SHORT = _Limits(sentences=5, chars=600, items=3)
_DETAILED = _Limits(sentences=10, chars=1200, items=10)
MAX_MENTIONS = 2

_TOPIC_ORDER = {topic: i for i, topic in enumerate(Topic)}
_ACTION_ORDER = {action.value: i for i, action in enumerate(Action)}
_SENTENCE_ENDS = (".", "!", "?", "؟", "。")
# Quoted words after a space or at the start: "Backend Developer", «...», ״...״.
_QUOTED = re.compile(r"(?:^|(?<=\s))[\"“”«„״]([^\"“”«»„״]{2,80})[\"“”»״]")


@dataclass(frozen=True)
class _Vocabulary:
    keywords: dict[str, tuple[str, ...]]
    actions: dict[str, tuple[str, ...]]
    detail_words: tuple[str, ...]


@lru_cache
def _assistant_vocabulary() -> _Vocabulary:
    """The routing words of every language, folded, merged per Topic and action."""
    keywords: dict[str, list[str]] = {}
    actions: dict[str, list[str]] = {}
    detail: list[str] = []
    for language in LANGUAGES:
        section = load_templates(language)["assistant"]
        for topic, words in section["keywords"].items():
            keywords.setdefault(topic, []).extend(fold(word) for word in words)
        for action, words in section["action_keywords"].items():
            actions.setdefault(action, []).extend(fold(word) for word in words)
        detail.extend(fold(word) for word in section["detail_words"])
    return _Vocabulary(
        keywords={key: tuple(dict.fromkeys(words)) for key, words in keywords.items()},
        actions={key: tuple(dict.fromkeys(words)) for key, words in actions.items()},
        detail_words=tuple(dict.fromkeys(detail)),
    )


def _contains(folded: str, word: str) -> bool:
    # Latin words match whole; Arabic and Hebrew words may carry attached
    # prefixes (ال, و, ה, ש...), so they match inside a longer word.
    if word.isascii():
        return re.search(rf"(?<![a-z0-9]){re.escape(word)}(?![a-z0-9])", folded) is not None
    return word in folded


def _match_score(folded: str, words: Iterable[str]) -> int:
    """The summed length of the words found: a longer phrase is a surer sign."""
    return sum(len(word) for word in words if word and _contains(folded, word))


def _quoted(question: str) -> list[str]:
    found = (match.group(1).strip() for match in _QUOTED.finditer(question))
    return [text for text in found if text][:MAX_MENTIONS]


def _mention_entity(role: Role, topics: Sequence[Topic]) -> Entity:
    for topic in topics:
        if topic in TOPIC_ENTITY:
            return TOPIC_ENTITY[topic][0]
    if role is Role.HL_ADMIN and Topic.JOBS not in topics:
        return Entity.CANDIDATE
    return Entity.JOB


def _fact_groups(facts: Sequence[AnswerFact]) -> list[tuple[str | None, list[AnswerFact]]]:
    """Facts of one list entry together (``open_jobs.0.*``), with the list they belong to.

    A Fact id without an index is its own group and belongs to no list.
    """
    groups: dict[str, tuple[str | None, list[AnswerFact]]] = {}
    for fact in facts:
        parts = fact.id.split(".")
        index = next((i for i, part in enumerate(parts) if i and part.isdigit()), None)
        if index is None:
            key, list_key = fact.id, None
        else:
            key, list_key = ".".join(parts[: index + 1]), ".".join(parts[:index])
        groups.setdefault(key, (list_key, []))[1].append(fact)
    return list(groups.values())


def _display_label(label: str, wording: dict[str, Any]) -> str:
    """The label's wording, else its closest parent's (``cv.fact.skills`` → ``cv.fact``)."""
    labels: dict[str, str] = wording["labels"]
    key = label
    while key:
        if key in labels:
            return labels[key]
        key = key.rpartition(".")[0]
    return label


def _display_value(value: str, wording: dict[str, Any], bands: dict[str, str]) -> str:
    values: dict[str, str] = wording["values"]
    return values.get(value) or bands.get(value) or value


def _fact_sentence(
    members: Sequence[AnswerFact], wording: dict[str, Any], bands: dict[str, str]
) -> AnswerSentence:
    ids = tuple(fact.id for fact in members)
    fixed = wording["sentences"].get(members[0].label) if len(members) == 1 else None
    if fixed:
        text = str(fixed).format(value=_display_value(members[0].value, wording, bands))
    else:
        text = wording["item_separator"].join(
            str(wording["pair"]).format(
                label=_display_label(fact.label, wording),
                value=_display_value(fact.value, wording, bands),
            )
            for fact in members
        )
        if not text.endswith(_SENTENCE_ENDS):
            text += wording["sentence_end"]
    return AnswerSentence(text=text, fact_ids=ids)


def word_facts(members: Sequence[AnswerFact], language: Lang) -> AnswerSentence:
    """One sentence for Facts that belong together, worded by our own templates.

    Grounding uses it to add a band next to a score (ai-help-assistant 3.5).
    """
    templates = load_templates(language)
    return _fact_sentence(members, templates["assistant"], templates["bands"])


class StubModelClient:
    """Deterministic, offline implementation for local development and tests.

    Extraction recognizes the first non-empty line as the name, emails, phone
    numbers, LinkedIn/GitHub links and known skills, each with its source span.
    Explanations and guidance are filled from the templates of the requested
    language; queries are read by rules. Assistant Questions are routed by the
    keywords of all three languages and answered with one templated sentence per
    Fact or list entry, citing its ids. No network, no randomness (8.2).
    """

    async def extract(self, *, raw_text: str) -> list[ExtractedFieldDraft]:
        return list(self._drafts(raw_text))

    async def extract_job(
        self, *, title: str, location_text: str, source_content: str
    ) -> list[JobFieldDraft]:
        return job_drafts(title=title, location_text=location_text, source_content=source_content)

    def _drafts(self, text: str) -> Iterator[ExtractedFieldDraft]:
        first = re.search(r"\S[^\n]*", text)
        if first:
            line = first.group().rstrip()
            yield ExtractedFieldDraft(
                "full_name", line, 0.5, first.start(), first.start() + len(line)
            )
        for name, match, confidence in (
            ("email", _EMAIL.search(text), 0.95),
            # A range of years is not a phone number (issue #82).
            ("phone", next(find_phones(text), None), 0.85),
            ("profile_url", _URL.search(text), 0.9),
        ):
            if match:
                yield ExtractedFieldDraft(name, match.group(), confidence, *match.span())
        found = 0
        for skill in _SKILLS:
            pattern = re.compile(rf"(?<![\w+#.]){re.escape(skill)}(?![\w+#])", re.I)
            match = pattern.search(text)
            if match:
                found += 1
                yield ExtractedFieldDraft(f"skill_{found}", match.group(), 0.7, *match.span())

    async def explain(self, *, breakdown: ScoreBreakdown, language: Lang) -> ExplanationDraft:
        templates = load_templates(language)
        separator = templates["list_separator"]
        reason = templates["reason"]
        band = templates["bands"][breakdown.band.value]
        required_gaps = [gap.requirement for gap in breakdown.gaps if gap.severity == "required"]
        shown = sum(1 for item in breakdown.strengths if item.severity == "required")
        listed_required = sum(1 for item in breakdown.uncertainties if item.severity == "required")
        total = shown + listed_required + len(required_gaps)
        sentences = [
            reason["summary"].format(band=band, shown=shown, total=total)
            if total
            else reason["summary_no_requirements"].format(band=band)
        ]
        if required_gaps:
            sentences.append(reason["gaps"].format(skills=separator.join(required_gaps)))
        if breakdown.uncertainties:
            listed = separator.join(item.requirement for item in breakdown.uncertainties)
            sentences.append(reason["uncertainties"].format(skills=listed))
        return ExplanationDraft(
            reason=" ".join(sentences[:MAX_REASON_SENTENCES]),
            strengths=tuple(
                DraftItem(item.requirement, item.evidence.key) for item in breakdown.strengths
            ),
            gaps=breakdown.gaps,
            uncertainties=tuple(
                DraftItem(item.requirement, item.evidence.key) for item in breakdown.uncertainties
            ),
        )

    async def guide(
        self, *, profile: ProfileFacts, gaps: Sequence[Gap], language: Lang
    ) -> list[GuidanceDraft]:
        templates = load_templates(language)["guidance"]
        drafts: list[GuidanceDraft] = []

        def add(kind: GuidanceKind, text: dict[str, str], **reference: str) -> None:
            skill = reference.get("gap") or reference.get("skill") or ""
            drafts.append(
                GuidanceDraft(
                    priority=len(drafts) + 1,
                    kind=kind,
                    title=text["title"].format(skill=skill),
                    why=text["why"].format(skill=skill),
                    gap=reference.get("gap"),
                    evidence_key=reference.get("evidence_key"),
                    section=reference.get("section"),
                )
            )

        # Required gaps first, then skills that need context, then nice-to-have
        # gaps, then missing sections (3.4).
        for gap in gaps:
            if gap.severity == "required":
                add("gap_required", templates["gap_required"], gap=gap.requirement)
        for listed in profile.listed_only:
            add(
                "add_context",
                templates["add_context"],
                skill=listed.skill,
                evidence_key=listed.evidence.key,
            )
        for gap in gaps:
            if gap.severity == "nice_to_have":
                add("gap_nice_to_have", templates["gap_nice_to_have"], gap=gap.requirement)
        for section in profile.missing_sections:
            if section in templates["add_section"]:
                add("add_section", templates["add_section"][section], section=section)
        return drafts[:MAX_GUIDANCE_ITEMS]

    async def parse_query(self, *, query: str, jobs: Sequence[JobRef] = ()) -> QueryIntent:
        text = " ".join(query.split())
        skills = tuple(dict.fromkeys(item.skill for item in find_skills({}, text)))
        locations = tuple(find_locations(text))
        folded = fold(text)
        job_id = next(
            (job.job_id for job in jobs if (title := fold(job.title)) and title in folded), None
        )
        asks_for_everyone = any(word in _LIST_WORDS for word in _WORD.findall(folded))
        # "Everyone who ..." is a list question only when it names something to
        # list by; otherwise there is nothing exhaustive to answer.
        kind: QueryKind = "list" if asks_for_everyone and (skills or locations) else "rank"
        return QueryIntent(kind=kind, skills=skills, locations=locations, job_id=job_id, text=text)

    async def route_question(
        self, *, question: str, role: Role, topics: Sequence[Topic], language: Lang
    ) -> RouteDraft:
        # The keywords of all three languages apply whatever the interface language,
        # so a Question in Arabic is understood in a Hebrew interface (1.3).
        vocabulary = _assistant_vocabulary()
        folded = fold(question)
        catalog = set(topics)
        scored = [
            (score, _TOPIC_ORDER[topic], topic)
            for topic in catalog
            if (score := _match_score(folded, vocabulary.keywords.get(topic.value, ())))
        ]
        chosen = [topic for _, _, topic in sorted(scored, key=lambda item: (-item[0], item[1]))]
        # "What is..." is in most Questions; general help joins only when nothing
        # more specific was asked, also when it ties with a specific topic and the
        # topic order puts it first ("What is my status?").
        if Topic.HOW_IT_WORKS in chosen and len(chosen) > 1:
            chosen.remove(Topic.HOW_IT_WORKS)
        chosen = chosen[:MAX_TOPICS]
        action = max(
            (
                (score, -_ACTION_ORDER[name], name)
                for name, words in vocabulary.actions.items()
                if (score := _match_score(folded, words))
            ),
            default=None,
        )
        return RouteDraft(
            topics=tuple(topic.value for topic in chosen),
            action=action[2] if action else None,
            mentions=tuple(
                Mention(entity=_mention_entity(role, chosen), text=text)
                for text in _quoted(question)
            ),
        )

    async def answer(
        self,
        *,
        question: str,
        language: Lang,
        facts: Sequence[AnswerFact],
        help: Sequence[AnswerHelp],
    ) -> AnswerDraft:
        templates = load_templates(language)
        wording = templates["assistant"]
        detailed = bool(_match_score(fold(question), _assistant_vocabulary().detail_words))
        limits = _DETAILED if detailed else _SHORT
        sentences: list[AnswerSentence] = []
        length = 0

        def add(sentence: AnswerSentence) -> bool:
            nonlocal length
            # The first sentence always goes in, so a long one still answers.
            if sentences and (
                len(sentences) >= limits.sentences or length + len(sentence.text) > limits.chars
            ):
                return False
            sentences.append(sentence)
            length += len(sentence.text) + 1
            return True

        items: dict[str, int] = {}
        for list_key, members in _fact_groups(facts):
            if list_key is not None:
                if items.get(list_key, 0) >= limits.items:
                    continue
                items[list_key] = items.get(list_key, 0) + 1
            add(_fact_sentence(members, wording, templates["bands"]))
        # Help explains what the data means; with no data it is the whole Answer.
        room = 1 if sentences else 2
        for entry in help[:room]:
            add(AnswerSentence(text=entry.text, help_ids=(entry.id,)))
        return AnswerDraft(sentences=tuple(sentences))


def build_model_client(settings: Settings) -> ModelClient:
    """Select the implementation named by MODEL_CLIENT_KIND; unknown values fail startup."""
    if settings.model_client_kind == "stub":
        return StubModelClient()
    if settings.model_client_kind == "bedrock":
        # Imported only when selected, so the local setup never loads boto3 (4.10).
        from app.services.model_client_bedrock import BedrockModelClient

        return BedrockModelClient(
            small_model=settings.bedrock_model_small,
            large_model=settings.bedrock_model_large,
            region=settings.cloud_region,
        )
    raise ValueError(
        f"Unknown MODEL_CLIENT_KIND {settings.model_client_kind!r}; supported: 'stub', 'bedrock'"
    )
