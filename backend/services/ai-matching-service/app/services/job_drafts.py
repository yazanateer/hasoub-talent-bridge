"""Deterministic job field drafts: the local ``extract_job`` (external-job-feed 10.7, 11.2,
11.3, 11.4).

Offline, no randomness, no network, no state. Every draft carries the literal
``[start, end)`` span of the source it was read from; ``job_normalization.ground_job``
admits it only when that span still equals its value. Rules, in all three
languages where a word is given:

- title and location: the Provider's own title and location text, found verbatim;
- employment type, seniority and workplace type: only when a stating word appears
  literally, never read from the title (11.2);
- requirements and preferred qualifications: bullet items under a requirements or
  a nice-to-have heading, and sentences that say "required" or "preferred"; an
  item that says preferred, desired, a plus, nice to have or bonus is a preferred
  qualification and never a requirement (11.3);
- closing date: an explicit date token on a line that says it is a deadline;
- skills: known skill names found verbatim.

The source text is data the rules read; nothing in it is followed (11.4).
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass

# Literal words that state a value. The key is matched case-insensitively.
EMPLOYMENT_WORDS: dict[str, str] = {
    "full-time": "Full_Time",
    "full time": "Full_Time",
    "part-time": "Part_Time",
    "part time": "Part_Time",
    "contract": "Contract",
    "contractor": "Contract",
    "freelance": "Contract",
    "internship": "Internship",
    "بدوام كامل": "Full_Time",
    "دوام كامل": "Full_Time",
    "بدوام جزئي": "Part_Time",
    "دوام جزئي": "Part_Time",
    "تدريب": "Internship",
    "משרה מלאה": "Full_Time",
    "משרה חלקית": "Part_Time",
    "התמחות": "Internship",
}
SENIORITY_WORDS: dict[str, str] = {
    "junior": "Junior",
    "entry-level": "Junior",
    "entry level": "Junior",
    "mid-level": "Mid",
    "mid level": "Mid",
    "senior-level": "Senior",
    "senior level": "Senior",
    "lead-level": "Lead",
    "seniority: junior": "Junior",
    "seniority: mid": "Mid",
    "seniority: senior": "Senior",
    "seniority: lead": "Lead",
}
WORKPLACE_WORDS: dict[str, str] = {
    "remote": "Remote",
    "fully remote": "Remote",
    "hybrid": "Hybrid",
    "on-site": "Onsite",
    "onsite": "Onsite",
    "on site": "Onsite",
    "عن بعد": "Remote",
    "هجين": "Hybrid",
    "מרחוק": "Remote",
    "היברידי": "Hybrid",
}

_REQUIREMENT_HEADINGS = (
    "requirements",
    "qualifications",
    "must have",
    "what you bring",
    "what we're looking for",
    "the ideal candidate",
    "المتطلبات",
    "متطلبات",
    "דרישות",
    "דרישות התפקיד",
)
_PREFERRED_HEADINGS = (
    "nice to have",
    "preferred",
    "preferred qualifications",
    "bonus",
    "bonus points",
    "advantages",
    "ميزة إضافية",
    "مزايا إضافية",
    "يفضل",
    "יתרון",
    "יתרונות",
)
_PREFERRED_WORDS = re.compile(
    r"\b(preferred|desired|desirable|a plus|is a plus|nice to have|bonus|advantage)\b"
    r"|يفضل|ميزة|יתרון",
    re.IGNORECASE,
)
_REQUIRED_WORDS = re.compile(r"\b(required|must have|must)\b|مطلوب|חובה", re.IGNORECASE)
_DEADLINE_WORDS = re.compile(
    r"apply by|closing date|deadline|applications close|closes on|close on|apply before|"
    r"آخر موعد|موعد التقديم|הגשה עד|מועד אחרון",
    re.IGNORECASE,
)
_MONTHS = "january|february|march|april|may|june|july|august|september|october|november|december"
_DATE_TOKEN = re.compile(
    r"\b\d{4}-\d{2}-\d{2}\b"
    r"|\b\d{1,2}/\d{1,2}/\d{4}\b"
    rf"|\b(?:{_MONTHS}) \d{{1,2}}, \d{{4}}\b"
    rf"|\b\d{{1,2}} (?:{_MONTHS}) \d{{4}}\b",
    re.IGNORECASE,
)
_BULLET = re.compile(r"^[ \t]*(?:[-*•·▪◦]|\d{1,2}[.)])[ \t]+(?P<item>\S.*?)[ \t]*$", re.M)
_LIST_ITEM = re.compile(r"<li[^>]*>(?P<item>.*?)</li>", re.IGNORECASE | re.S)
_SENTENCE = re.compile(r"[^.\n!?<>]+")
_TAG = re.compile(r"<[^>]+>")
# Skill names recognized in any language: technical terms appear in Latin script.
SKILL_NAMES = (
    "Python", "Java", "JavaScript", "TypeScript", "React", "Node.js", "SQL", "PostgreSQL",
    "MySQL", "Docker", "Kubernetes", "AWS", "Azure", "GCP", "Go", "C++", "C#", "Django",
    "FastAPI", "Flask", "Git", "Linux", "REST", "GraphQL", "Excel", "Playwright",
    "Selenium", "Tailwind CSS", "HTML", "CSS", "Vue", "Angular", "Spring", "Kotlin", "Swift",
)  # fmt: skip

DESCRIPTION_MAX = 10_000


@dataclass(frozen=True)
class JobFieldDraft:
    """A proposed job field: ``value`` and its literal span ``[start, end)`` of the source."""

    name: str
    value: str
    start: int
    end: int
    confidence: float


def _mask(text: str, phrase: str) -> str:
    """``text`` with every occurrence of ``phrase`` blanked, keeping offsets."""
    if not phrase.strip():
        return text
    return re.sub(re.escape(phrase.strip()), lambda m: " " * len(m.group()), text, flags=re.I)


def _find_literal(text: str, phrase: str) -> tuple[int, int] | None:
    phrase = phrase.strip()
    if not phrase:
        return None
    index = text.casefold().find(phrase.casefold())
    if index < 0 or len(text[index : index + len(phrase)]) != len(phrase):
        return None
    return index, index + len(phrase)


def _word_pattern(word: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![\w-]){re.escape(word)}(?![\w-])", re.IGNORECASE)


def _first_word(text: str, words: dict[str, str]) -> tuple[int, int] | None:
    """The earliest literal occurrence of any stating word; longest wins on a tie."""
    best: tuple[int, int] | None = None
    for word in sorted(words, key=len, reverse=True):
        match = _word_pattern(word).search(text)
        if match and (best is None or match.start() < best[0]):
            best = match.span()
    return best


def _line_bounds(text: str, index: int) -> tuple[int, int]:
    start = text.rfind("\n", 0, index) + 1
    end = text.find("\n", index)
    return start, len(text) if end < 0 else end


def _heading_kind(line: str) -> str | None:
    folded = _TAG.sub(" ", line).strip().strip(":").strip().casefold()
    if not folded or len(folded) > 40:
        return None
    if folded in _PREFERRED_HEADINGS:
        return "preferred"
    if folded in _REQUIREMENT_HEADINGS:
        return "requirement"
    return None


def _strip_span(text: str, start: int, end: int) -> tuple[int, int]:
    """Shrink ``[start, end)`` past surrounding whitespace and a trailing full stop."""
    while start < end and text[start].isspace():
        start += 1
    while end > start and (text[end - 1].isspace() or text[end - 1] in ".;,"):
        end -= 1
    return start, end


def _qualification_items(text: str) -> Iterator[tuple[str, int, int]]:
    """``(kind, start, end)`` of requirement and preferred-qualification items."""
    seen: set[tuple[int, int]] = set()
    section: str | None = None
    position = 0
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        kind = _heading_kind(stripped)
        if kind is not None:
            section = kind
        elif not stripped:
            pass
        else:
            bullet = _BULLET.match(line.rstrip("\n"))
            if bullet and section is not None:
                start, end = _strip_span(
                    text, position + bullet.start("item"), position + bullet.end("item")
                )
                if start < end:
                    seen.add((start, end))
                    yield _classify(text[start:end], section), start, end
            elif not bullet and section is not None and not _TAG.search(line):
                section = None
        position += len(line)
    for match in _LIST_ITEM.finditer(text):
        inner = match.group("item")
        if _TAG.search(inner):
            continue
        start, end = _strip_span(text, match.start("item"), match.end("item"))
        if start < end and (start, end) not in seen:
            heading = _heading_before(text, match.start())
            if heading is not None:
                seen.add((start, end))
                yield _classify(text[start:end], heading), start, end
    position = 0
    for line in text.splitlines(keepends=True):
        line_start = position
        position += len(line)
        if _heading_kind(line.strip()) is not None:
            continue
        bullet = _BULLET.match(line.rstrip("\n"))
        offset = line_start + (bullet.start("item") if bullet else 0)
        body = bullet.group("item") if bullet else line
        for match in _SENTENCE.finditer(body):
            start, end = _strip_span(text, offset + match.start(), offset + match.end())
            if start >= end or any(s <= start and end <= e for s, e in seen):
                continue
            sentence = text[start:end]
            if _PREFERRED_WORDS.search(sentence):
                seen.add((start, end))
                yield "preferred", start, end
            elif _REQUIRED_WORDS.search(sentence):
                seen.add((start, end))
                yield "requirement", start, end


def _heading_before(text: str, index: int) -> str | None:
    """The kind of the nearest heading element before an HTML list item, if any."""
    headings = list(re.finditer(r"<h\d[^>]*>(.*?)</h\d>", text[:index], re.I | re.S))
    return _heading_kind(headings[-1].group(1)) if headings else None


def _classify(item: str, section: str) -> str:
    if _PREFERRED_WORDS.search(item):
        return "preferred"
    return section


def _description_span(text: str, title_span: tuple[int, int] | None) -> tuple[int, int] | None:
    start = title_span[1] if title_span and title_span[0] < 200 else 0
    start, end = _strip_span(text, start, len(text))
    while end > start and text[end - 1] in ".;,":
        end -= 1
    end = len(text.rstrip()) if end < len(text.rstrip()) else end
    if start >= end:
        return None
    return start, min(end, start + DESCRIPTION_MAX)


def job_drafts(*, title: str, location_text: str, source_content: str) -> list[JobFieldDraft]:
    """Every draft the rules can read from ``source_content``, each with its literal span."""
    text = source_content
    drafts: list[JobFieldDraft] = []

    def add(name: str, span: tuple[int, int] | None, confidence: float) -> None:
        if span is not None and span[0] < span[1]:
            drafts.append(JobFieldDraft(name, text[span[0] : span[1]], *span, confidence))

    title_span = _find_literal(text, title)
    add("title", title_span, 0.95)
    if location_text.strip().casefold() not in ("", "remote"):
        add("location", _find_literal(text, location_text), 0.9)

    # Stating words are never taken from the title (11.2): blank it first.
    body = _mask(text, title)
    add("employment_type", _first_word(body, EMPLOYMENT_WORDS), 0.85)
    add("seniority", _first_word(body, SENIORITY_WORDS), 0.8)
    add("workplace_type", _first_word(body, WORKPLACE_WORDS), 0.8)

    for kind, start, end in _qualification_items(text):
        add("preferred_qualification" if kind == "preferred" else "requirement", (start, end), 0.7)

    for match in _DEADLINE_WORDS.finditer(text):
        line_start, line_end = _line_bounds(text, match.start())
        date = _DATE_TOKEN.search(text, line_start, line_end)
        if date:
            add("closing_date", date.span(), 0.85)
            break

    for skill in SKILL_NAMES:
        pattern = re.compile(rf"(?<![\w+#.]){re.escape(skill)}(?![\w+#])", re.IGNORECASE)
        found = pattern.search(text)
        if found:
            add("skill", found.span(), 0.7)

    add("description", _description_span(text, title_span), 0.6)
    return drafts
