"""MatchScorer: the deterministic core of the Suitability_Score (Requirement 1).

Pure functions over one Candidate_Snapshot, one Job_Snapshot and the candidate's
AI-usable notes. No model call, no clock, no randomness: the same inputs always
give the same ``ScoreBreakdown`` (1.11). The model only phrases this result
later; it never decides it.

How the 100 points are made:

==============  ======  =======================================================
component       weight  what earns it
==============  ======  =======================================================
required          55    share of the Job's Required_Skills that are evidenced
nice_to_have      15    share of its Nice_To_Have_Skills that are evidenced
semantic          15    cosine similarity of the two stored embeddings
evidence          15    share of the Required_Skills shown in practice: in work,
                        study, a project or volunteering, not only in a list
==============  ======  =======================================================

A skill evidenced in practice counts in full and is a Strength. A skill that only
appears in a list of skills counts three quarters and is an Uncertainty (1.7):
with the default bands a profile that only lists skills can reach Possible_Fit
but never Recommended. A skill with no evidence counts nothing and is a Gap
(1.5, 1.6); it is never added to the candidate (2.3). Study, project and
volunteering evidence counts exactly like work evidence, and years of
experience are not an input at all, so a junior is never scored down for
missing professional years (1.8).
"""

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from app.clients.notes import NotesRead
from app.core.config import BandThresholds
from app.models.candidate_snapshot import CandidateSnapshot
from app.models.job_snapshot import JobSnapshot
from app.models.matching_enums import Band
from app.services.embeddings import cosine
from app.services.skills import (
    SkillEvidence,
    find_skills,
    fold,
    normalize,
    strength_of_field,
)
from app.services.skills import Strength as EvidenceStrength

EvidenceKind = Literal["fact", "profile", "note"]
GapSeverity = Literal["required", "nice_to_have"]

WEIGHT_REQUIRED = 55.0
WEIGHT_NICE_TO_HAVE = 15.0
WEIGHT_SEMANTIC = 15.0
WEIGHT_EVIDENCE = 15.0
# A skill that is only listed, with no context, is partial evidence (1.7). At
# 0.75 a listed-only profile tops out at 55*0.75 + 15*0.75 + 15 = 67.5 points.
LISTED_ONLY_CREDIT = 0.75

# Profile fields that can evidence a skill, and how. Name and location are not
# evidence of anything; contact fields are never in the snapshot.
_PROFILE_LISTED = ("key_skills",)
_PROFILE_CONTEXT = ("desired_title", "summary")

_STRENGTH_RANK: Mapping[EvidenceStrength, int] = {"context": 0, "academic": 1, "listed": 2}
_KIND_RANK: Mapping[EvidenceKind, int] = {"fact": 0, "profile": 1, "note": 2}


@dataclass(frozen=True)
class EvidenceRef:
    """Where in the candidate's data a requirement is shown (Requirement 2.1).

    ``key`` is the fact name, the profile field name or the note id.
    """

    kind: EvidenceKind
    key: str
    snippet: str


@dataclass(frozen=True)
class Strength:
    requirement: str
    evidence: EvidenceRef
    # Whether the job requires the skill or only prefers it.
    severity: GapSeverity = "required"


@dataclass(frozen=True)
class Uncertainty:
    requirement: str
    evidence: EvidenceRef
    severity: GapSeverity = "required"


@dataclass(frozen=True)
class Gap:
    requirement: str
    severity: GapSeverity


@dataclass(frozen=True)
class ScoreBreakdown:
    """The score, its band and everything needed to explain and reproduce it."""

    score: int
    band: Band
    strengths: tuple[Strength, ...]
    gaps: tuple[Gap, ...]
    uncertainties: tuple[Uncertainty, ...]
    # Points per component, rounded to two decimals (NFR 2.2).
    components: Mapping[str, float]


@dataclass(frozen=True)
class _Found:
    """One piece of evidence for one canonical skill, before it is chosen."""

    skill: str
    strength: EvidenceStrength
    ref: EvidenceRef

    @property
    def rank(self) -> tuple[int, int, str]:
        return (_STRENGTH_RANK[self.strength], _KIND_RANK[self.ref.kind], self.ref.key)


def band_for(score: int, bands: BandThresholds) -> Band:
    """Recommended at or above the upper floor, Possible_Fit at or above the lower, else Stretch."""
    if score >= bands.recommended_min:
        return Band.RECOMMENDED
    if score >= bands.possible_min:
        return Band.POSSIBLE_FIT
    return Band.STRETCH


def _text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, bool) or value is None:
        return ""
    if isinstance(value, int | float):
        return str(value)
    if isinstance(value, Mapping):
        return ", ".join(_text(item) for item in value.values())
    if isinstance(value, Iterable):
        return ", ".join(_text(item) for item in value)
    return ""


def _fields(source: Mapping[str, Any] | None, names: Iterable[str] | None = None) -> dict[str, str]:
    if not source:
        return {}
    keys = sorted(source) if names is None else [name for name in names if name in source]
    return {key: text for key in keys if (text := _text(source[key]))}


def _from_skill_evidence(items: Sequence[SkillEvidence], kind: EvidenceKind) -> list[_Found]:
    return [
        _Found(item.skill, item.strength, EvidenceRef(kind, item.source_field or "", item.snippet))
        for item in items
    ]


def _collect(candidate: CandidateSnapshot, notes: NotesRead) -> list[_Found]:
    """Every skill the candidate's data shows, with where and how strongly."""
    found = _from_skill_evidence(find_skills(_fields(candidate.facts), ""), "fact")
    profile = candidate.profile or {}
    found += [
        # Whatever the field is called, the profile's skill list is a list.
        _Found(item.skill, "listed", EvidenceRef("profile", item.source_field or "", item.snippet))
        for item in find_skills({name: _text(profile.get(name)) for name in _PROFILE_LISTED}, "")
    ]
    found += _from_skill_evidence(find_skills(_fields(profile, _PROFILE_CONTEXT), ""), "profile")
    for note in sorted(notes.notes, key=lambda item: item.note_id):
        found += [
            _Found(item.skill, "context", EvidenceRef("note", note.note_id, item.snippet))
            for item in find_skills({}, note.text)
        ]
    return found


def evidence_by_skill(
    candidate: CandidateSnapshot, notes: NotesRead
) -> dict[str, tuple[EvidenceStrength, EvidenceRef]]:
    """The best evidence the candidate's data holds for each vocabulary skill.

    The same preference the scorer applies: shown in practice before listed, a
    confirmed fact before a profile field before a note.
    """
    best: dict[str, _Found] = {}
    for item in _collect(candidate, notes):
        if item.skill not in best or item.rank < best[item.skill].rank:
            best[item.skill] = item
    return {skill: (item.strength, item.ref) for skill, item in best.items()}


def _texts(
    candidate: CandidateSnapshot, notes: NotesRead
) -> list[tuple[EvidenceRef, EvidenceStrength, str]]:
    """The candidate's evidence texts, for requirements outside the vocabulary."""
    profile = candidate.profile or {}
    out: list[tuple[EvidenceRef, EvidenceStrength, str]] = []
    for name, text in _fields(candidate.facts).items():
        out.append((EvidenceRef("fact", name, text), strength_of_field(name), text))
    for name in _PROFILE_LISTED:
        if text := _text(profile.get(name)):
            out.append((EvidenceRef("profile", name, text), "listed", text))
    for name, text in _fields(profile, _PROFILE_CONTEXT).items():
        out.append((EvidenceRef("profile", name, text), "context", text))
    for note in sorted(notes.notes, key=lambda item: item.note_id):
        out.append((EvidenceRef("note", note.note_id, note.text), "context", note.text))
    return out


def _find_unknown(
    requirement: str, texts: Sequence[tuple[EvidenceRef, EvidenceStrength, str]]
) -> list[_Found]:
    """Whole-word occurrences of a requirement that the vocabulary does not know."""
    needle = fold(requirement)
    if not needle:
        return []
    pattern = re.compile(rf"(?<![\w+#]){re.escape(needle)}(?![\w+#])")
    found = []
    for ref, strength, text in texts:
        match = pattern.search(fold(text))
        if match:
            snippet = " ".join(text.split())[:120]
            found.append(_Found(needle, strength, EvidenceRef(ref.kind, ref.key, snippet)))
    return found


def requirement_pairs(
    required: Sequence[str], nice: Sequence[str]
) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """``(label, canonical)`` pairs, each skill once; a skill in both lists is required.

    Public so skill-gap-insights counts a Job's requirements exactly as the score does
    (skill-gap-insights 2.3).
    """
    seen: set[str] = set()

    def unique(skills: Sequence[str]) -> list[tuple[str, str]]:
        out = []
        for label in skills:
            canonical = normalize(label) or fold(label)
            if canonical and canonical not in seen:
                seen.add(canonical)
                out.append((label, canonical))
        return out

    return unique(required), unique(nice)


def score(
    candidate: CandidateSnapshot, job: JobSnapshot, notes: NotesRead, bands: BandThresholds
) -> ScoreBreakdown:
    """The Suitability_Score of one candidate for one job, with its breakdown.

    Reads only the snapshot's profile and confirmed facts, the job's structured
    requirements and embedding, and the AI-usable notes (1.3). Writes nothing.
    """
    required, nice = requirement_pairs(job.required_skills or [], job.nice_to_have_skills or [])
    by_skill: dict[str, list[_Found]] = {}
    for item in _collect(candidate, notes):
        by_skill.setdefault(item.skill, []).append(item)
    texts: list[tuple[EvidenceRef, EvidenceStrength, str]] | None = None

    strengths: list[Strength] = []
    uncertainties: list[Uncertainty] = []
    gaps: list[Gap] = []
    credit = {"required": 0.0, "nice_to_have": 0.0}
    applied_required = 0

    for severity, pairs in (("required", required), ("nice_to_have", nice)):
        for label, canonical in pairs:
            evidence = by_skill.get(canonical)
            if evidence is None and normalize(label) is None:
                if texts is None:
                    texts = _texts(candidate, notes)
                evidence = _find_unknown(label, texts) or None
            if not evidence:
                gaps.append(Gap(requirement=label, severity=severity))  # type: ignore[arg-type]
                continue
            best = min(evidence, key=lambda item: item.rank)
            if best.strength == "listed":
                uncertainties.append(
                    Uncertainty(requirement=label, evidence=best.ref, severity=severity)  # type: ignore[arg-type]
                )
                credit[severity] += LISTED_ONLY_CREDIT
            else:
                strengths.append(
                    Strength(requirement=label, evidence=best.ref, severity=severity)  # type: ignore[arg-type]
                )
                credit[severity] += 1.0
                if severity == "required":
                    applied_required += 1

    # Nothing asked for means nothing missing: an empty list is fully covered.
    required_share = credit["required"] / len(required) if required else 1.0
    nice_share = credit["nice_to_have"] / len(nice) if nice else 1.0
    evidence_share = applied_required / len(required) if required else 1.0
    similarity = 0.0
    if candidate.embedding is not None and job.embedding is not None:
        a, b = list(candidate.embedding), list(job.embedding)
        if a and len(a) == len(b):
            similarity = max(0.0, cosine(a, b))

    points = {
        "required": WEIGHT_REQUIRED * required_share,
        "nice_to_have": WEIGHT_NICE_TO_HAVE * nice_share,
        "semantic": WEIGHT_SEMANTIC * similarity,
        "evidence": WEIGHT_EVIDENCE * evidence_share,
    }
    total = max(0, min(100, int(sum(points.values()) + 0.5)))
    return ScoreBreakdown(
        score=total,
        band=band_for(total, bands),
        strengths=tuple(strengths),
        gaps=tuple(gaps),
        uncertainties=tuple(uncertainties),
        components={name: round(value, 2) for name, value in points.items()},
    )
