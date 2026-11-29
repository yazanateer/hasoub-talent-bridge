"""Every example Question the Frontend offers reaches a topic of its Role (ai-help-assistant 7.2).

The panel shows up to four example Questions per Role in English, Arabic and
Hebrew (frontend/src/i18n/*.json, assistant.examples). Each one must route to at
least one topic through the stub's keywords, so a demo or a first-time user never
starts with "I don't know". A new example, or a keyword change, is checked here.
"""

import json
from pathlib import Path

import pytest

from app.services.assistant.topics import TOPICS_BY_ROLE
from app.services.model_client import StubModelClient
from app.services.session import Role

I18N = Path(__file__).resolve().parents[5] / "frontend" / "src" / "i18n"
LANGUAGES = ("en", "ar", "he")


def _examples() -> list[tuple[str, str, str]]:
    cases = []
    for language in LANGUAGES:
        catalog = json.loads((I18N / f"{language}.json").read_text(encoding="utf-8"))
        for role, questions in catalog["assistant"]["examples"].items():
            cases += [(language, role, question) for question in questions.values()]
    return cases


def test_every_role_and_language_has_examples() -> None:
    found = {(language, role) for language, role, _ in _examples()}
    assert found == {(language, role.value) for language in LANGUAGES for role in Role}


@pytest.mark.parametrize(("language", "role", "question"), _examples())
async def test_each_example_reaches_a_topic_of_its_role(
    language: str, role: str, question: str
) -> None:
    asker = Role(role)
    route = await StubModelClient().route_question(
        question=question,
        role=asker,
        topics=tuple(TOPICS_BY_ROLE[asker]),
        language=language,  # type: ignore[arg-type]
    )
    assert route.topics, question
    assert set(route.topics) <= {topic.value for topic in TOPICS_BY_ROLE[asker]}
