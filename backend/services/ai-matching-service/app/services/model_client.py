"""Model_Client_Interface: extraction drafts, and the wording of matching outputs.

``ModelClient`` is the narrow interface the worker depends on. ``StubModelClient``
is the deterministic local implementation; Bedrock Claude with structured JSON
output is a future MODEL_CLIENT_KIND switch owned by infra-baseline, with no
change to parsing logic (cv-upload-and-parsing 4.6, 11).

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
"""

import json
import re
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, Protocol, get_args

from app.core.config import Settings
from app.services.scorer import EvidenceRef, Gap, ScoreBreakdown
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


class ModelClient(Protocol):
    async def extract(self, *, raw_text: str) -> list[ExtractedFieldDraft]: ...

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
_PHONE = re.compile(r"\+?\d[\d\s()-]{6,}\d")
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


class StubModelClient:
    """Deterministic, offline implementation for local development and tests.

    Extraction recognizes the first non-empty line as the name, emails, phone
    numbers, LinkedIn/GitHub links and known skills, each with its source span.
    Explanations and guidance are filled from the templates of the requested
    language; queries are read by rules. No network, no randomness (8.2).
    """

    async def extract(self, *, raw_text: str) -> list[ExtractedFieldDraft]:
        return list(self._drafts(raw_text))

    def _drafts(self, text: str) -> Iterator[ExtractedFieldDraft]:
        first = re.search(r"\S[^\n]*", text)
        if first:
            line = first.group().rstrip()
            yield ExtractedFieldDraft(
                "full_name", line, 0.5, first.start(), first.start() + len(line)
            )
        for name, pattern, confidence in (
            ("email", _EMAIL, 0.95),
            ("phone", _PHONE, 0.85),
            ("profile_url", _URL, 0.9),
        ):
            match = pattern.search(text)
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


def build_model_client(settings: Settings) -> ModelClient:
    """Select the implementation named by MODEL_CLIENT_KIND; unknown values fail startup."""
    if settings.model_client_kind == "stub":
        return StubModelClient()
    raise ValueError(f"Unknown MODEL_CLIENT_KIND {settings.model_client_kind!r}; supported: 'stub'")
