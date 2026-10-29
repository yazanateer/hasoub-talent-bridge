"""Model_Client_Interface: turns a Raw_Extraction into Extracted_Field drafts.

``ModelClient`` is the narrow interface the worker depends on. ``StubModelClient``
is the deterministic local implementation; Bedrock Claude with structured JSON
output is a future MODEL_CLIENT_KIND switch owned by infra-baseline, with no
change to parsing logic (cv-upload-and-parsing 4.6, 11).

Grounding is part of the contract regardless of implementation: ``ground`` admits
only drafts whose provenance span is a valid span of the raw text that actually
holds the value, so no field value is ever fabricated (Requirement 4.5).
"""

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import Protocol

from app.core.config import Settings


@dataclass(frozen=True)
class ExtractedFieldDraft:
    """A proposed field: ``value`` and its source span ``[start, end)`` of the raw text."""

    name: str
    value: str
    confidence: float
    start: int
    end: int


class ModelClient(Protocol):
    async def extract(self, *, raw_text: str) -> list[ExtractedFieldDraft]: ...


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


class StubModelClient:
    """Deterministic, offline extraction for local development and tests.

    Recognizes the first non-empty line as the name, emails, phone numbers,
    LinkedIn/GitHub links and known skills, each with its source span.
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


def build_model_client(settings: Settings) -> ModelClient:
    """Select the implementation named by MODEL_CLIENT_KIND; unknown values fail startup."""
    if settings.model_client_kind == "stub":
        return StubModelClient()
    raise ValueError(f"Unknown MODEL_CLIENT_KIND {settings.model_client_kind!r}; supported: 'stub'")
