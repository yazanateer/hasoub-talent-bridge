"""HelpLibrary: written explanations of how the Platform works (ai-help-assistant 7.3).

One JSON file per language in ``app/data/help/``, with the same keys in each:
one entry per Topic (``topic.<id>``), per action and per Role that cannot do it
(``action.<id>``, ``action.<id>.not_yours``), general explanations
(``general.*``) and the fixed texts of the Answer (``answer.dont_know``,
``answer.refusal``, ``answer.unavailable``). Files are read once and cached.

Help text is the second thing an Answer may be grounded in, next to Facts (3.1);
an entry that is missing in a language falls back to English, never to its key.
"""

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.services.assistant.topics import Action, Topic, action_guide
from app.services.model_client import DEFAULT_LANGUAGE, LANGUAGES, Lang
from app.services.session import Role

HELP_DIR = Path(__file__).resolve().parents[2] / "data" / "help"

DONT_KNOW = "answer.dont_know"
REFUSAL = "answer.refusal"
UNAVAILABLE = "answer.unavailable"
GENERAL = (
    "general.roles",
    "general.lifecycle",
    "general.bands",
    "general.external_application",
    "general.threads",
    "general.one_on_one",
)
# General entries that come with a Topic, besides its own entry.
_TOPIC_GENERAL: Mapping[Topic, tuple[str, ...]] = {
    Topic.MY_STATUS: ("general.lifecycle",),
    Topic.MY_NEXT_STEP: ("general.lifecycle",),
    Topic.MY_MATCHES: ("general.bands",),
    Topic.MY_APPLICATIONS: ("general.external_application",),
    Topic.OPEN_JOBS: ("general.external_application",),
    Topic.MY_MEETING: ("general.one_on_one",),
    Topic.MY_THREADS: ("general.threads",),
    Topic.JOB_RANKING: ("general.bands",),
    Topic.HOW_IT_WORKS: ("general.roles", "general.lifecycle", "general.bands"),
}


def required_keys() -> set[str]:
    keys = {DONT_KNOW, REFUSAL, UNAVAILABLE, *GENERAL}
    keys |= {f"topic.{topic.value}" for topic in Topic}
    for action in Action:
        keys |= {f"action.{action.value}", f"action.{action.value}.not_yours"}
    return keys


@lru_cache
def _load(language: Lang) -> dict[str, str]:
    raw = json.loads((HELP_DIR / f"{language}.json").read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in raw.items()
    ):
        raise ValueError(f"help/{language}.json must map keys to strings")
    return dict(raw)


@dataclass(frozen=True)
class HelpEntry:
    id: str
    text: str


class HelpLibrary:
    def text(self, key: str, language: Lang) -> str:
        """The entry in the language, else in English; a missing key is an error."""
        lang = language if language in LANGUAGES else DEFAULT_LANGUAGE
        entries = _load(lang)
        if entry := entries.get(key):
            return entry
        fallback = _load(DEFAULT_LANGUAGE).get(key)
        if fallback is None:
            raise KeyError(key)
        return fallback

    def entry(self, key: str, language: Lang) -> HelpEntry:
        return HelpEntry(id=key, text=self.text(key, language))

    def for_topics(self, topics: Iterable[Topic], language: Lang) -> list[HelpEntry]:
        """Each Topic's own entry and its general entries, without repeats, in order."""
        keys: list[str] = []
        for topic in topics:
            for key in (f"topic.{topic.value}", *_TOPIC_GENERAL.get(topic, ())):
                if key not in keys:
                    keys.append(key)
        return [self.entry(key, language) for key in keys]

    def for_action(
        self, role: Role, action: Action, language: Lang
    ) -> tuple[HelpEntry, str | None]:
        """The help for a request to act, and the page where the Role does it, if any."""
        guide = action_guide(role, action)
        return self.entry(guide.help_id, language), guide.route
