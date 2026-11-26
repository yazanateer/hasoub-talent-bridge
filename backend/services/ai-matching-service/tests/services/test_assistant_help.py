"""HelpLibrary (ai-help-assistant task 3.1, requirement 7.3)."""

import json

import pytest

from app.services.assistant.help import (
    DONT_KNOW,
    HELP_DIR,
    REFUSAL,
    HelpLibrary,
    _load,
    required_keys,
)
from app.services.assistant.topics import TOPICS_BY_ROLE, Action, Topic
from app.services.model_client import LANGUAGES
from app.services.session import Role

HELP = HelpLibrary()


@pytest.mark.parametrize("language", sorted(LANGUAGES))
def test_every_language_has_exactly_the_required_keys(language: str) -> None:
    entries = json.loads((HELP_DIR / f"{language}.json").read_text(encoding="utf-8"))
    assert set(entries) == required_keys()


@pytest.mark.parametrize("language", sorted(LANGUAGES))
def test_no_entry_is_empty(language: str) -> None:
    assert all(text.strip() for text in _load(language).values())


def test_arabic_and_hebrew_are_not_english_copies() -> None:
    en, ar, he = (_load(lang) for lang in ("en", "ar", "he"))
    for key in required_keys():
        assert ar[key] != en[key], key
        assert he[key] != en[key], key


def test_entries_name_hasoublabs_as_the_ui_does() -> None:
    for lang in ("ar", "he"):
        texts = _load(lang).values()
        assert any("HasoubLabs" in text for text in texts)


def test_every_topic_of_every_role_has_help() -> None:
    for topics in TOPICS_BY_ROLE.values():
        entries = HELP.for_topics(sorted(topics), "en")
        assert {f"topic.{topic.value}" for topic in topics} <= {entry.id for entry in entries}


def test_topic_help_brings_its_general_entries_once() -> None:
    entries = HELP.for_topics([Topic.MY_MATCHES, Topic.JOB_RANKING], "ar")
    ids = [entry.id for entry in entries]

    assert ids == ["topic.my_matches", "general.bands", "topic.job_ranking"]


@pytest.mark.parametrize("role", list(Role))
@pytest.mark.parametrize("action", list(Action))
def test_every_action_has_help_for_every_role(role: Role, action: Action) -> None:
    entry, route = HELP.for_action(role, action, "he")
    assert entry.text
    assert (route is None) == entry.id.endswith(".not_yours")


def test_fixed_answer_texts_exist_in_every_language() -> None:
    for lang in LANGUAGES:
        assert HELP.text(DONT_KNOW, lang)
        assert HELP.text(REFUSAL, lang)


def test_an_unknown_language_falls_back_to_english() -> None:
    assert HELP.text(DONT_KNOW, "fr") == HELP.text(DONT_KNOW, "en")  # type: ignore[arg-type]


def test_an_unknown_key_is_an_error_not_the_key() -> None:
    with pytest.raises(KeyError):
        HELP.text("topic.does_not_exist", "en")


def test_bands_help_matches_the_prd_defaults() -> None:
    text = HELP.text("general.bands", "en")
    assert "70" in text and "50 to 69" in text and "under 50" in text
