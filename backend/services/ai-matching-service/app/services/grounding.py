"""Grounding: nothing a model words reaches a user unless the input backs it.

``ground_explanation`` and ``ground_guidance`` sit between every model output and
storage. They apply whatever the model is: the local stub today, a cloud model
later (Requirement 2.2).

The lists of an explanation are never the model's to decide. Strengths, Gaps and
Uncertainties are taken from the scorer's ``ScoreBreakdown``, complete, so a
missing Required_Skill is always reported (1.5) and no item can be invented. The
model contributes the wording of the reason and the order of the items. A draft
item that cites nothing in the breakdown is dropped and counted.

A sentence of the reason, and a guidance tip, is dropped when it names something
the input does not contain: a skill of the vocabulary, a number, or a name-like
token (a capitalised or all-capitals word, which is how an employer, a degree or
a product usually appears). The check can only remove text, never add any.

``ground_answer`` applies the same token checks to an Assistant Answer, sentence
by sentence, against the Facts and help entries each sentence cites (ai-help-
assistant 3.1, 3.3). It also removes sentences that claim an action was done
(4.2) or treat a score as a gate (4.4), and puts the band next to a score
(3.5). The one thing it adds is that band, worded from our own templates.
"""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from app.services.model_client import (
    LANGUAGES,
    MAX_GUIDANCE_ITEMS,
    MAX_REASON_SENTENCES,
    AnswerDraft,
    AnswerFact,
    AnswerHelp,
    AnswerSentence,
    DraftItem,
    ExplanationDraft,
    GuidanceDraft,
    GuidanceKind,
    Lang,
    ProfileFacts,
    load_templates,
    word_facts,
)
from app.services.scorer import (
    EvidenceRef,
    Gap,
    GapSeverity,
    ScoreBreakdown,
    Strength,
    Uncertainty,
)
from app.services.skills import find_skills, fold, normalize

# A sentence ends at ., !, ? or the Arabic question mark, when followed by space
# or the end; "node.js" and ".net" are not sentence ends.
_SENTENCE_END = re.compile(r"(?<=[.!?؟])\s+")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_LATIN_TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9+#./'-]*")
# Ordinary English words a sentence may open with. A capitalised first word that
# is not one of these, and is not in the input, is treated as a name: without
# this list "Google hired them." would pass because every sentence starts with a
# capital. A word missing from the list only costs a sentence, never adds one.
_OPENERS = frozenset(
    [
        "a",
        "all",
        "also",
        "although",
        "an",
        "and",
        "another",
        "as",
        "at",
        "based",
        "because",
        "both",
        "but",
        "by",
        "candidate",
        "clear",
        "combined",
        "despite",
        "each",
        "evidence",
        "few",
        "for",
        "from",
        "good",
        "has",
        "have",
        "however",
        "in",
        "it",
        "its",
        "listed",
        "looks",
        "many",
        "missing",
        "more",
        "most",
        "much",
        "no",
        "none",
        "not",
        "of",
        "on",
        "one",
        "only",
        "other",
        "overall",
        "partial",
        "project",
        "projects",
        "required",
        "scored",
        "several",
        "shows",
        "since",
        "some",
        "strong",
        "the",
        "their",
        "there",
        "these",
        "they",
        "this",
        "those",
        "three",
        "two",
        "weak",
        "what",
        "when",
        "where",
        "which",
        "while",
        "with",
        "without",
    ]
)


@dataclass(frozen=True)
class Explanation:
    """A grounded Match_Explanation, as stored on the Match_Result."""

    reason: str
    strengths: tuple[Strength, ...]
    gaps: tuple[Gap, ...]
    uncertainties: tuple[Uncertainty, ...]
    # How many draft items and reason sentences grounding discarded.
    dropped: int = 0

    def to_json(self) -> dict[str, Any]:
        def evidence(ref: EvidenceRef) -> dict[str, str]:
            return {"kind": ref.kind, "key": ref.key, "snippet": ref.snippet}

        return {
            "reason": self.reason,
            "strengths": [
                {
                    "requirement": s.requirement,
                    "severity": s.severity,
                    "evidence": evidence(s.evidence),
                }
                for s in self.strengths
            ],
            "gaps": [{"requirement": g.requirement, "severity": g.severity} for g in self.gaps],
            "uncertainties": [
                {
                    "requirement": u.requirement,
                    "severity": u.severity,
                    "evidence": evidence(u.evidence),
                }
                for u in self.uncertainties
            ],
        }


@dataclass(frozen=True)
class GuidanceItem:
    """A grounded CV tip: it points at a gap, a cited field or a missing section."""

    priority: int
    kind: GuidanceKind
    title: str
    why: str
    gap: str | None = None
    evidence: EvidenceRef | None = None
    section: str | None = None

    def to_json(self) -> dict[str, Any]:
        ref = self.evidence
        return {
            "priority": self.priority,
            "kind": self.kind,
            "title": self.title,
            "why": self.why,
            "gap": self.gap,
            "section": self.section,
            "evidence": {"kind": ref.kind, "key": ref.key, "snippet": ref.snippet} if ref else None,
        }


def split_sentences(text: str) -> list[str]:
    return [part.strip() for part in _SENTENCE_END.split(text.strip()) if part.strip()]


@dataclass(frozen=True)
class _Allowed:
    """What a worded text may name: only things found in the input."""

    skills: frozenset[str]
    numbers: frozenset[str]
    text: str  # folded input strings, for name-like tokens

    def admits(self, sentence: str) -> bool:
        if any(item.skill not in self.skills for item in find_skills({}, sentence)):
            return False
        if any(number not in self.numbers for number in _NUMBER.findall(sentence)):
            return False
        return all(fold(token) in self.text for token in _name_like_tokens(sentence))


def _name_like_tokens(sentence: str) -> list[str]:
    """Latin words that look like a name: capitalised, or written in all capitals.

    The first word of a sentence is capitalised by grammar, so it is exempt only
    when it is an ordinary opening word.
    """
    tokens = []
    first_word = True
    for word in sentence.split():
        match = _LATIN_TOKEN.search(word)
        if match:
            token = match.group().rstrip(".,'-/")
            letters = [char for char in token if char.isalpha()]
            all_caps = len(letters) >= 2 and all(char.isupper() for char in letters)
            opener = first_word and token.casefold() in _OPENERS
            if token and (all_caps or (token[:1].isupper() and not opener)):
                tokens.append(token)
        first_word = False
    return tokens


def _strings(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)


@lru_cache
def _template_words() -> str:
    """Every word of our own templates, folded: wording we wrote is not an invention.

    It is used only for name-like tokens ("CV"), never to admit a skill or a number.
    """
    return fold(" ".join(" ".join(_strings(load_templates(language))) for language in LANGUAGES))


def _allowed(strings: Iterable[str], extra_numbers: Iterable[int] = ()) -> _Allowed:
    strings = [string for string in strings if string]
    joined = " ".join(strings)
    skills = {item.skill for item in find_skills({}, joined)}
    skills |= {token for string in strings if (token := normalize(string))}
    numbers = set(_NUMBER.findall(joined)) | {str(number) for number in extra_numbers}
    return _Allowed(frozenset(skills), frozenset(numbers), f"{fold(joined)} {_template_words()}")


def _order[T](valid: Sequence[T], cited: Sequence[T | None]) -> tuple[T, ...]:
    """The valid items: those the draft cited first, in its order, then the rest."""
    ordered = list(dict.fromkeys(item for item in cited if item is not None))
    return tuple(ordered + [item for item in valid if item not in ordered])


def ground_explanation(
    draft: ExplanationDraft, breakdown: ScoreBreakdown, *, fallback_reason: str = ""
) -> Explanation:
    """The explanation that may be stored for ``breakdown``, worded by ``draft``.

    Drops every draft item whose requirement and evidence key are not in the
    breakdown, every draft gap the breakdown does not have, and every reason
    sentence that names a skill, number or name absent from the breakdown. Keeps
    at most three reason sentences; ``fallback_reason`` is used when none survive.
    """
    dropped = 0

    def match[T: (Strength, Uncertainty)](
        items: Sequence[T], cited: Sequence[DraftItem]
    ) -> tuple[T, ...]:
        nonlocal dropped
        by_key = {(fold(item.requirement), item.evidence.key): item for item in items}
        found = [by_key.get((fold(c.requirement), c.evidence_key)) for c in cited]
        dropped += sum(1 for item in found if item is None)
        return _order(items, found)

    strengths = match(breakdown.strengths, draft.strengths)
    uncertainties = match(breakdown.uncertainties, draft.uncertainties)
    gap_by_key = {(fold(gap.requirement), gap.severity): gap for gap in breakdown.gaps}
    cited_gaps = [gap_by_key.get((fold(gap.requirement), gap.severity)) for gap in draft.gaps]
    dropped += sum(1 for gap in cited_gaps if gap is None)
    gaps = _order(breakdown.gaps, cited_gaps)

    requirements = (
        [item.requirement for item in strengths]
        + [item.requirement for item in uncertainties]
        + [gap.requirement for gap in gaps]
    )
    snippets = [item.evidence.snippet for item in strengths]
    snippets += [item.evidence.snippet for item in uncertainties]
    counts = range(len(requirements) + 1)
    allowed = _allowed([*requirements, *snippets], extra_numbers=[breakdown.score, *counts])
    kept: list[str] = []
    for sentence in split_sentences(draft.reason):
        if not allowed.admits(sentence):
            dropped += 1
        elif len(kept) < MAX_REASON_SENTENCES:
            kept.append(sentence)
    return Explanation(
        reason=" ".join(kept) or fallback_reason,
        strengths=strengths,
        gaps=gaps,
        uncertainties=uncertainties,
        dropped=dropped,
    )


def ground_guidance(
    drafts: Sequence[GuidanceDraft], profile: ProfileFacts, gaps: Sequence[Gap]
) -> list[GuidanceItem]:
    """At most seven tips, each stating why and each tied to the candidate's own data.

    A tip is kept only when it has a title and a reason, refers to a gap of the
    given list, a field of the profile or one of its missing sections, and names
    no skill, number or name that the profile and the gaps do not contain.
    """
    evidence = {ref.key: ref for ref in profile.evidence}
    evidence.update({listed.evidence.key: listed.evidence for listed in profile.listed_only})
    gap_by_key = {(fold(gap.requirement), gap.severity): gap for gap in gaps}
    sections = set(profile.missing_sections)
    allowed = _allowed(
        [
            *(gap.requirement for gap in gaps),
            *(ref.snippet for ref in evidence.values()),
            *(listed.skill for listed in profile.listed_only),
        ]
    )

    items: list[GuidanceItem] = []
    for draft in sorted(drafts, key=lambda item: item.priority):
        if len(items) == MAX_GUIDANCE_ITEMS:
            break
        if not draft.title.strip() or not draft.why.strip():
            continue
        gap: Gap | None = None
        ref: EvidenceRef | None = None
        section: str | None = None
        if draft.kind in ("gap_required", "gap_nice_to_have"):
            severity: GapSeverity = "required" if draft.kind == "gap_required" else "nice_to_have"
            gap = gap_by_key.get((fold(draft.gap or ""), severity))
        elif draft.kind == "add_context":
            ref = evidence.get(draft.evidence_key or "")
        elif draft.kind == "add_section" and draft.section in sections:
            section = draft.section
        if gap is None and ref is None and section is None:
            continue
        if not all(allowed.admits(s) for s in split_sentences(f"{draft.title}. {draft.why}")):
            continue
        items.append(
            GuidanceItem(
                priority=len(items) + 1,
                kind=draft.kind,
                title=draft.title.strip(),
                why=draft.why.strip(),
                gap=gap.requirement if gap else None,
                evidence=ref,
                section=section,
            )
        )
    return items


# --- the Assistant ----------------------------------------------------------------

_SCORE_LABELS = frozenset({"match.score", "ranking.score"})


@dataclass(frozen=True)
class GroundedAnswer:
    """An Answer that may be shown: each sentence traced to this request's context.

    ``fact_ids`` are the Facts the kept sentences cite, for the Source_Links (3.4).
    ``grounded`` is False when nothing survived and the Answer is the "don't know"
    text; ``route`` then names where the Asker can find out (3.2).
    """

    text: str
    fact_ids: tuple[str, ...] = ()
    help_ids: tuple[str, ...] = ()
    grounded: bool = True
    route: str | None = None
    dropped: int = 0


@lru_cache
def _phrases(key: str) -> tuple[str, ...]:
    """A phrase list of every language, folded: a model may answer in a mix."""
    return tuple(
        dict.fromkeys(
            fold(phrase)
            for language in LANGUAGES
            for phrase in load_templates(language)["assistant"][key]
        )
    )


def _has_phrase(folded: str, phrases: Iterable[str]) -> bool:
    for phrase in phrases:
        if phrase.isascii():
            if re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", folded):
                return True
        elif phrase in folded:
            return True
    return False


def _admits_sentence(
    text: str, facts: Sequence[AnswerFact], help_entries: Sequence[AnswerHelp]
) -> bool:
    folded = fold(text)
    # Our own help text, quoted as it stands, is grounded by definition.
    if help_entries and any(folded in fold(entry.text) for entry in help_entries):
        return True
    # A cited value may itself hold such words ("I applied" as a thread subject);
    # only the words around the data count.
    around = folded
    for fact in facts:
        if value := fold(fact.value):
            around = around.replace(value, " ")
    if _has_phrase(around, _phrases("done_phrases")):
        return False
    if _has_phrase(around, _phrases("gate_phrases")):
        return False
    allowed = _allowed([*(fact.value for fact in facts), *(entry.text for entry in help_entries)])
    return all(allowed.admits(part) for part in split_sentences(text))


def _bands_for_scores(
    facts: Sequence[AnswerFact], by_id: dict[str, AnswerFact], language: Lang
) -> tuple[bool, AnswerSentence | None]:
    """Whether a sentence may stay, and the band sentence it needs next to it.

    A score is shown only with its band (3.5): the band of the same entry is
    added when the sentence does not cite it; with no band to add, the sentence
    goes.
    """
    cited = {fact.id for fact in facts}
    missing: list[AnswerFact] = []
    for fact in facts:
        if fact.label not in _SCORE_LABELS:
            continue
        band_id = f"{fact.id.rpartition('.')[0]}.band"
        if band_id in cited:
            continue
        band = by_id.get(band_id)
        if band is None:
            return False, None
        missing.append(band)
    return True, word_facts(missing, language) if missing else None


def ground_answer(
    draft: AnswerDraft,
    *,
    facts: Sequence[AnswerFact],
    help: Sequence[AnswerHelp],
    language: Lang,
    dont_know: AnswerHelp,
    fallback_route: str | None = None,
) -> GroundedAnswer:
    """The Answer that may be shown for ``draft``, given this request's context.

    A sentence is kept only when it cites at least one Fact or help entry of
    this request and names no skill, number or name-like token absent from what
    it cites; sentences that claim an action was done or treat a score as a
    gate are removed. When nothing is left, the Answer is ``dont_know`` with
    ``fallback_route`` (3.2).
    """
    fact_by_id = {fact.id: fact for fact in facts}
    help_by_id = {entry.id: entry for entry in help}
    kept: list[AnswerSentence] = []
    dropped = 0
    for sentence in draft.sentences:
        text = sentence.text.strip()
        cited_facts = [fact_by_id[i] for i in dict.fromkeys(sentence.fact_ids) if i in fact_by_id]
        cited_help = [help_by_id[i] for i in dict.fromkeys(sentence.help_ids) if i in help_by_id]
        if not text or not (cited_facts or cited_help):
            dropped += 1
            continue
        if not _admits_sentence(text, cited_facts, cited_help):
            dropped += 1
            continue
        keep, band = _bands_for_scores(cited_facts, fact_by_id, language)
        if not keep:
            dropped += 1
            continue
        kept.append(
            AnswerSentence(
                text=text,
                fact_ids=tuple(fact.id for fact in cited_facts),
                help_ids=tuple(entry.id for entry in cited_help),
            )
        )
        if band is not None:
            kept.append(band)
    if not kept:
        return GroundedAnswer(
            text=dont_know.text,
            help_ids=(dont_know.id,),
            grounded=False,
            route=fallback_route,
            dropped=dropped,
        )
    return GroundedAnswer(
        text=" ".join(sentence.text for sentence in kept),
        fact_ids=tuple(dict.fromkeys(i for sentence in kept for i in sentence.fact_ids)),
        help_ids=tuple(dict.fromkeys(i for sentence in kept for i in sentence.help_ids)),
        dropped=dropped,
    )
