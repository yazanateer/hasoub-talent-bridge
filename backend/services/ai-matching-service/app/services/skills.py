"""SkillNormalizer: one canonical token per skill across English, Arabic and Hebrew.

Pure and deterministic (Requirement 1.11). A skill written in one script is the
same skill as its alias in another, so a Candidate is never given a Gap because
the Job names the skill in a different language (Requirement 2.6). Nothing here
invents a skill: every ``SkillEvidence`` points at the field and the words it was
found in (Requirement 2.1).

The vocabularies are data: ``app/data/skills.json`` and ``app/data/cities.json``.
"""

import json
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal

Strength = Literal["listed", "context", "academic"]

_DATA_DIR = Path(__file__).resolve().parents[1] / "data"
_SNIPPET_CONTEXT = 30

# Field names that enumerate skills, as the CV extraction and the registration
# profile name them (skill_1, skill_2, ..., key_skills).
_LISTED_FIELD = re.compile(r"^(?:skill(?:s|_\d+)?|key_skills|technologies|tech_stack|tools)$")
# Field names holding study, project or volunteering evidence (Requirement 1.8).
_ACADEMIC_HINTS = (
    "education",
    "degree",
    "course",
    "project",
    "thesis",
    "volunteer",
    "academic",
    "certif",
    "bootcamp",
)

# One-letter particles that attach to the next word in Hebrew and Arabic
# ("בפייתון", "وبايثون", "بالبايثون"); a skill alias in that script may carry them.
_HEBREW_PREFIX = "[ובלמהכש]{0,2}"
_ARABIC_PREFIX = "(?:[وف])?(?:[بلك])?(?:ال)?"
# A skill is a whole word: not glued to a letter, digit or the "+" / "#" that
# distinguish "c" from "c++" and "c#".
_BEFORE = r"(?<![\w+#])"
_AFTER = r"(?![\w+#])"

_ARABIC_FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ـ": None})
_PUNCT_FOLD = str.maketrans(
    {"׳": "'", "’": "'", "‘": "'", "`": "'", "־": "-", "–": "-", "—": "-", "‑": "-"}
)


@dataclass(frozen=True)
class SkillEvidence:
    """Where a canonical skill was found.

    ``source_field`` is the fact or profile field name, or None for free text.
    ``strength`` follows the field: ``listed`` for a field that enumerates skills,
    ``academic`` for study, project or volunteering fields, ``context`` otherwise.
    """

    skill: str
    source_field: str | None
    snippet: str
    strength: Strength


def _fold_char(char: str) -> str:
    folded = unicodedata.normalize("NFKC", char).casefold()
    folded = "".join(c for c in folded if unicodedata.category(c) != "Mn")
    return folded.translate(_ARABIC_FOLD).translate(_PUNCT_FOLD)


def _fold_with_map(text: str) -> tuple[str, list[int]]:
    """Fold ``text`` for matching and map each folded position to its source index.

    Folding lower-cases, drops diacritics, niqqud and tatweel, unifies alef forms,
    apostrophes and dashes, and collapses whitespace runs to one space.
    """
    out: list[str] = []
    index: list[int] = []
    pending_space = False
    for position, char in enumerate(text):
        # A single character can fold to a space (some compatibility forms do),
        # so whitespace is recognised after folding, not before.
        for folded in _fold_char(char):
            if folded.isspace():
                pending_space = bool(out)
                continue
            if pending_space:
                out.append(" ")
                index.append(position)
                pending_space = False
            out.append(folded)
            index.append(position)
    return "".join(out), index


def fold(text: str) -> str:
    """The matching form of ``text``; see ``_fold_with_map``."""
    return _fold_with_map(text)[0]


def _script(alias: str) -> str:
    if any("֐" <= char <= "׿" for char in alias):
        return "he"
    if any("؀" <= char <= "ۿ" for char in alias):
        return "ar"
    return "en"


@dataclass(frozen=True)
class _Vocabulary:
    canonical_by_alias: Mapping[str, str]
    ambiguous: frozenset[str]
    # One pattern per script; group 1 is the alias, without any attached particle.
    patterns: tuple[re.Pattern[str], ...]


def _build(canonical_by_alias: Mapping[str, str], ambiguous: frozenset[str]) -> _Vocabulary:
    by_script: dict[str, list[str]] = {"en": [], "ar": [], "he": []}
    for alias in canonical_by_alias:
        by_script[_script(alias)].append(alias)
    prefixes = {"en": "", "ar": _ARABIC_PREFIX, "he": _HEBREW_PREFIX}
    patterns = []
    for script, aliases in by_script.items():
        if not aliases:
            continue
        # Longest first, so "react native" wins over "react" at the same position.
        alternation = "|".join(
            re.escape(alias) for alias in sorted(aliases, key=lambda a: (-len(a), a))
        )
        patterns.append(re.compile(f"{_BEFORE}{prefixes[script]}({alternation}){_AFTER}"))
    return _Vocabulary(canonical_by_alias, ambiguous, tuple(patterns))


@lru_cache
def _skills() -> _Vocabulary:
    raw = json.loads((_DATA_DIR / "skills.json").read_text(encoding="utf-8"))
    aliases: dict[str, str] = {}
    for canonical, by_language in raw["skills"].items():
        token = fold(canonical)
        aliases[token] = token
        for names in by_language.values():
            for name in names:
                aliases[fold(name)] = token
    return _build(aliases, frozenset(fold(name) for name in raw["ambiguous"]))


@lru_cache
def _cities() -> _Vocabulary:
    raw = json.loads((_DATA_DIR / "cities.json").read_text(encoding="utf-8"))
    aliases: dict[str, str] = {}
    for canonical, names in raw["cities"].items():
        token = fold(canonical)
        aliases[token] = token
        for name in names:
            aliases[fold(name)] = token
    return _build(aliases, frozenset())


def canonical_skills() -> frozenset[str]:
    """Every canonical skill token of the vocabulary."""
    return frozenset(_skills().canonical_by_alias.values())


@lru_cache
def _labels() -> Mapping[str, Mapping[str, str]]:
    raw = json.loads((_DATA_DIR / "skills.json").read_text(encoding="utf-8"))
    labels: dict[str, dict[str, str]] = {}
    for token, by_language in raw.get("labels", {}).items():
        labels[fold(token)] = {lang: name for lang, name in by_language.items() if name}
    return labels


def label(token: str, lang: str) -> str:
    """The display name of a skill token in ``lang`` (skill-gap-insights 3.3).

    Falls back to the English name, then to the token exactly as given, so a skill
    the vocabulary does not know is shown as the Job wrote it and never renamed or
    merged with another (3.4). Display only: matching never reads labels.
    """
    names = _labels().get(fold(token))
    if not names:
        return token
    return names.get(lang) or names.get("en") or token


def normalize(term: str) -> str | None:
    """The canonical token of a skill name or alias in any of the three languages.

    None when the term is not in the vocabulary: an unknown skill is never
    guessed at.
    """
    return _skills().canonical_by_alias.get(fold(term))


def strength_of_field(field_name: str) -> Strength:
    """How strong evidence found in a field of this name is; see ``SkillEvidence``."""
    name = field_name.casefold()
    if _LISTED_FIELD.match(name):
        return "listed"
    if any(hint in name for hint in _ACADEMIC_HINTS):
        return "academic"
    return "context"


def _snippet(text: str, start: int, end: int) -> str:
    left = max(0, start - _SNIPPET_CONTEXT)
    right = min(len(text), end + _SNIPPET_CONTEXT)
    return " ".join(text[left:right].split())


def _find(vocabulary: _Vocabulary, text: str) -> list[tuple[int, int, str, str]]:
    """Non-overlapping ``(source_start, source_end, canonical, matched_alias)`` hits, in order."""
    folded, index = _fold_with_map(text)
    hits: list[tuple[int, int, str, str]] = []
    for pattern in vocabulary.patterns:
        for match in pattern.finditer(folded):
            alias = match.group(1)
            hits.append((match.start(1), match.end(1), vocabulary.canonical_by_alias[alias], alias))
    # Prefer the longer hit where two overlap, then report in reading order.
    hits.sort(key=lambda hit: (-(hit[1] - hit[0]), hit[0]))
    taken: list[tuple[int, int, str, str]] = []
    for hit in hits:
        if all(hit[1] <= other[0] or hit[0] >= other[1] for other in taken):
            taken.append(hit)
    taken.sort(key=lambda hit: hit[0])
    return [
        (index[start], index[end - 1] + 1, canonical, alias)
        for start, end, canonical, alias in taken
    ]


def _evidence(text: str, source_field: str | None, strength: Strength) -> list[SkillEvidence]:
    vocabulary = _skills()
    found: dict[str, SkillEvidence] = {}
    for start, end, canonical, alias in _find(vocabulary, text):
        # An everyday word such as "go" is a skill only where skills are listed.
        if alias in vocabulary.ambiguous and strength != "listed":
            continue
        if canonical not in found:
            found[canonical] = SkillEvidence(
                skill=canonical,
                source_field=source_field,
                snippet=_snippet(text, start, end),
                strength=strength,
            )
    return list(found.values())


def find_skills(fields: Mapping[str, str], free_text: str) -> list[SkillEvidence]:
    """Every skill evidenced in the named fields and in the free text.

    One item per (skill, field), in field order then reading order; free-text
    evidence follows with ``source_field`` None and strength ``context``. Skills
    are matched as whole words, case-insensitively, in English, Arabic and Hebrew.
    """
    evidence: list[SkillEvidence] = []
    for name, value in fields.items():
        if value:
            evidence.extend(_evidence(value, name, strength_of_field(name)))
    if free_text:
        evidence.extend(_evidence(free_text, None, "context"))
    return evidence


def normalize_location(text: str | None) -> str | None:
    """The canonical city token named in ``text``, or None when no known city is.

    "Haifa, Israel", "חיפה" and "حيفا" all give ``haifa``. The first city in
    reading order wins.
    """
    if not text:
        return None
    vocabulary = _cities()
    exact = vocabulary.canonical_by_alias.get(fold(text))
    if exact is not None:
        return exact
    hits = _find(vocabulary, text)
    return hits[0][2] if hits else None


def find_locations(text: str | None) -> list[str]:
    """Every known city named in ``text``, in reading order, each once."""
    if not text:
        return []
    return list(dict.fromkeys(hit[2] for hit in _find(_cities(), text)))
