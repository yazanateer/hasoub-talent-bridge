"""Normalization of one External_Job_Version (external-job-feed Requirements 10, 11).

``normalize_job`` asks the ``ModelClient`` for job field drafts and then decides,
deterministically, what may be returned:

- ``ground_job`` keeps only drafts whose ``[start, end)`` span of the source equals
  their value (case and whitespace aside), one per single-valued field (11.1, 11.5);
- employment type, seniority, workplace type and closing date are mapped from the
  literal word or date to the schema value; a word with no mapping is dropped,
  never guessed (10.4, 11.2);
- the description is stripped of markup and kept as plain text (11.9);
- the three lists follow the Job skill rules: at most 50 entries of at most 60
  characters, no case-insensitive duplicates, none in both the requirement and
  the preferred list; each dropped value adds a warning (11.10);
- text that reads as an instruction to the system adds ``instruction_like_content``
  and changes nothing else (11.6).

Only the fields of ``NormalizedJobOut`` are ever built, so anything else a model
proposes is discarded (11.5). The source keeps its language: nothing is translated
(10.6). Nothing is stored; the log line carries the version id, outcome, counts and
timing only (10.8).
"""

import html
import logging
import re
import time
from collections.abc import Iterable, Sequence
from datetime import date, datetime

from app.schemas.job_normalization import (
    EvidenceSpan,
    NormalizedField,
    NormalizedJobOut,
    NormalizeJobIn,
)
from app.services.job_drafts import (
    EMPLOYMENT_WORDS,
    SENIORITY_WORDS,
    WORKPLACE_WORDS,
    JobFieldDraft,
)
from app.services.model_client import ModelClient

logger = logging.getLogger(__name__)

SINGLE_FIELDS = (
    "title",
    "company",
    "location",
    "workplace_type",
    "employment_type",
    "seniority",
    "description",
    "closing_date",
)
LIST_FIELDS = {
    "skill": "skills",
    "requirement": "requirements",
    "preferred_qualification": "preferred_qualifications",
}
MAX_LIST_ITEMS = 50
MAX_ITEM_LENGTH = 60
INSTRUCTION_LIKE = "instruction_like_content"

_INSTRUCTION_PATTERNS = re.compile(
    r"ignore (?:all |any |the )?(?:previous|prior|above|earlier) (?:instructions|prompts?)"
    r"|disregard (?:all |any |the )?(?:previous|prior|above) "
    r"|approve this (?:job|item|posting|candidate)"
    r"|mark (?:this |it |them )?as recommended"
    r"|(?:reject|auto-?approve) (?:all|every) "
    r"|system prompt"
    r"|you are (?:now )?(?:an? )?(?:ai|assistant|language model|chatgpt|claude)\b"
    r"|تجاهل (?:جميع |كل )?التعليمات"
    r"|התעלם מ(?:כל )?ההוראות",
    re.IGNORECASE,
)
_TAG = re.compile(r"<[^>]*>")
_SCRIPT = re.compile(r"<(script|style)\b[^>]*>.*?</\1\s*>", re.IGNORECASE | re.S)
_BLOCK_TAG = re.compile(r"</?(?:p|div|br|li|ul|ol|h\d|tr|section|article)\b[^>]*>", re.I)
_MONTHS = {
    m: i
    for i, m in enumerate(
        (
            "january",
            "february",
            "march",
            "april",
            "may",
            "june",
            "july",
            "august",
            "september",
            "october",
            "november",
            "december",
        ),
        start=1,
    )
}


def _normalize(text: str) -> str:
    return " ".join(text.split()).casefold()


def ground_job(source: str, drafts: Iterable[JobFieldDraft]) -> list[JobFieldDraft]:
    """Drafts traceable to ``source``; everything else is dropped (11.1).

    Admitted when the span lies inside the source, the spanned text equals the
    value ignoring case and whitespace runs, the value is non-empty, the name is a
    Normalized_Job field, and a single-valued name has not been admitted before.
    Confidence is clamped to [0, 1].
    """
    admitted: list[JobFieldDraft] = []
    singles: set[str] = set()
    spans: set[tuple[str, int, int]] = set()
    for draft in drafts:
        if draft.name not in SINGLE_FIELDS and draft.name not in LIST_FIELDS:
            continue
        if not 0 <= draft.start < draft.end <= len(source):
            continue
        value = draft.value.strip()
        if not value or _normalize(source[draft.start : draft.end]) != _normalize(value):
            continue
        if draft.name in SINGLE_FIELDS:
            if draft.name in singles:
                continue
            singles.add(draft.name)
        elif (draft.name, draft.start, draft.end) in spans:
            continue
        spans.add((draft.name, draft.start, draft.end))
        admitted.append(
            JobFieldDraft(
                draft.name, value, draft.start, draft.end, min(max(draft.confidence, 0.0), 1.0)
            )
        )
    return admitted


def strip_markup(text: str) -> str:
    """Plain text: scripts and styles removed, tags removed, entities decoded."""
    text = _SCRIPT.sub(" ", text)
    text = _BLOCK_TAG.sub("\n", text)
    text = html.unescape(_TAG.sub(" ", text))
    lines = [" ".join(line.split()) for line in text.splitlines()]
    out: list[str] = []
    for line in lines:
        if line or (out and out[-1]):
            out.append(line)
    return "\n".join(out).strip()


def _word_value(literal: str, words: dict[str, str]) -> str | None:
    return words.get(_normalize(literal))


def _date_value(literal: str) -> str | None:
    text = literal.strip()
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        pass
    match = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", text)
    if match:
        # Day first, as written in Israel; an impossible date is dropped, not guessed.
        day, month, year = (int(g) for g in match.groups())
        try:
            return date(year, month, day).isoformat()
        except ValueError:
            return None
    for pattern in ("%B %d, %Y", "%d %B %Y"):
        try:
            return datetime.strptime(text.title(), pattern).date().isoformat()
        except ValueError:
            continue
    return None


def _empty() -> NormalizedField:
    return NormalizedField(value=None, evidence=None, confidence=0.0, warnings=[])


def _field(draft: JobFieldDraft, value: str, warnings: Sequence[str] = ()) -> NormalizedField:
    return NormalizedField(
        value=value,
        evidence=EvidenceSpan(start=draft.start, end=draft.end),
        confidence=draft.confidence,
        warnings=list(warnings),
    )


def _list_rules(
    lists: dict[str, list[NormalizedField]], warnings: list[str]
) -> dict[str, list[NormalizedField]]:
    """The Job skill rules, applied by deterministic trimming with a warning per drop."""
    out: dict[str, list[NormalizedField]] = {}
    preferred_keys = {_normalize(f.value or "") for f in lists.get("preferred_qualifications", [])}
    for name in ("skills", "requirements", "preferred_qualifications"):
        kept: list[NormalizedField] = []
        keys: set[str] = set()
        for item in lists.get(name, []):
            value = item.value or ""
            key = _normalize(value)
            if len(value) > MAX_ITEM_LENGTH:
                warnings.append(f"{name}_dropped:too_long")
            elif key in keys:
                warnings.append(f"{name}_dropped:duplicate")
            elif name == "requirements" and key in preferred_keys:
                # A value stated as preferred is never a requirement (11.3, 11.10).
                warnings.append(f"{name}_dropped:in_both_lists")
            elif len(kept) >= MAX_LIST_ITEMS:
                warnings.append(f"{name}_dropped:over_limit")
            else:
                keys.add(key)
                kept.append(item)
        out[name] = kept
    return out


def assemble(source: str, grounded: Sequence[JobFieldDraft]) -> NormalizedJobOut:
    """Build ``NormalizedJobOut`` from grounded drafts only."""
    singles: dict[str, NormalizedField] = {name: _empty() for name in SINGLE_FIELDS}
    lists: dict[str, list[NormalizedField]] = {name: [] for name in LIST_FIELDS.values()}
    warnings: list[str] = []
    for draft in grounded:
        if draft.name in LIST_FIELDS:
            lists[LIST_FIELDS[draft.name]].append(_field(draft, draft.value))
            continue
        value: str | None = draft.value
        if draft.name == "employment_type":
            value = _word_value(draft.value, EMPLOYMENT_WORDS)
        elif draft.name == "seniority":
            value = _word_value(draft.value, SENIORITY_WORDS)
        elif draft.name == "workplace_type":
            value = _word_value(draft.value, WORKPLACE_WORDS)
        elif draft.name == "closing_date":
            value = _date_value(draft.value)
        elif draft.name == "description":
            value = strip_markup(draft.value) or None
        if value is not None:
            singles[draft.name] = _field(draft, value)
    if _INSTRUCTION_PATTERNS.search(source):
        warnings.append(INSTRUCTION_LIKE)
    trimmed = _list_rules(lists, warnings)
    return NormalizedJobOut(
        title=singles["title"],
        company=singles["company"],
        location=singles["location"],
        workplace_type=singles["workplace_type"],
        employment_type=singles["employment_type"],
        seniority=singles["seniority"],
        description=singles["description"],
        skills=trimmed["skills"],
        requirements=trimmed["requirements"],
        preferred_qualifications=trimmed["preferred_qualifications"],
        closing_date=singles["closing_date"],
        warnings=warnings,
    )


async def normalize_job(model: ModelClient, body: NormalizeJobIn) -> NormalizedJobOut:
    started = time.perf_counter()
    outcome = "error"
    fields = 0
    try:
        drafts = await model.extract_job(
            title=body.title,
            location_text=body.location_text,
            source_content=body.source_content,
        )
        grounded = ground_job(body.source_content, drafts)
        result = assemble(body.source_content, grounded)
        fields = len(grounded)
        outcome = "ok"
        return result
    finally:
        logger.info(
            "job normalization version=%s outcome=%s fields=%d duration_ms=%d",
            body.external_job_version_id,
            outcome,
            fields,
            int((time.perf_counter() - started) * 1000),
        )
