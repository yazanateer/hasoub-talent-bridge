"""Grounding of Assistant Answers (ai-help-assistant task 3.4).

``ground_answer`` keeps a sentence only when it cites this request's Facts or help
and names nothing they do not hold (3.1, 3.3); it removes claims that an action was
done (4.2) and scores used as a gate (4.4), puts the band next to a score (3.5) and
falls back to "don't know" with a route when nothing is left (3.2).
"""

import re

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.services.assistant.context import Fact
from app.services.assistant.help import DONT_KNOW, HelpEntry, HelpLibrary
from app.services.assistant.topics import Topic
from app.services.grounding import GroundedAnswer, ground_answer
from app.services.model_client import (
    LANGUAGES,
    AnswerDraft,
    AnswerSentence,
    Lang,
    StubModelClient,
    load_templates,
)

MATCHES = Topic.MY_MATCHES
FACTS = (
    Fact("my_matches.0.job", MATCHES, "match.job", "Backend Developer", "/candidate/matches"),
    Fact("my_matches.0.score", MATCHES, "match.score", "82", "/candidate/matches"),
    Fact("my_matches.0.band", MATCHES, "match.band", "Recommended", "/candidate/matches"),
    Fact("my_matches.1.job", MATCHES, "match.job", "Data Analyst", "/candidate/matches"),
    Fact("my_matches.1.score", MATCHES, "match.score", "64", "/candidate/matches"),
    Fact("my_matches.1.band", MATCHES, "match.band", "Possible_Fit", "/candidate/matches"),
    Fact("my_matches.2.score", MATCHES, "match.score", "40", "/candidate/matches"),
    Fact("my_profile.skills", Topic.MY_PROFILE, "profile.key_skills", "Python, SQL", "/p"),
    Fact("my_threads.0.subject", Topic.MY_THREADS, "thread.subject", "I applied yesterday", "/t"),
)
FALLBACK = "/candidate/threads"


def _help(language: Lang = "en") -> list[HelpEntry]:
    return HelpLibrary().for_topics([Topic.MY_MATCHES], language)


def _ground(*sentences: AnswerSentence, language: Lang = "en") -> GroundedAnswer:
    return ground_answer(
        AnswerDraft(sentences=sentences),
        facts=FACTS,
        help=_help(language),
        language=language,
        dont_know=HelpLibrary().entry(DONT_KNOW, language),
        fallback_route=FALLBACK,
    )


def _say(text: str, *fact_ids: str, help_ids: tuple[str, ...] = ()) -> AnswerSentence:
    return AnswerSentence(text=text, fact_ids=fact_ids, help_ids=help_ids)


def _kept(answer: GroundedAnswer) -> str:
    assert answer.grounded, answer.text
    return answer.text


# --- what is kept ---------------------------------------------------------------------


def test_a_sentence_drawn_from_its_facts_is_kept() -> None:
    answer = _ground(_say("Job: Backend Developer; Score: 82; Band: Recommended.", *_ids(0)))

    assert _kept(answer) == "Job: Backend Developer; Score: 82; Band: Recommended."
    assert answer.fact_ids == _ids(0)
    assert answer.dropped == 0


def test_help_text_quoted_as_it_stands_is_kept() -> None:
    entry = _help()[1]

    answer = _ground(_say(entry.text, help_ids=(entry.id,)))

    assert _kept(answer) == entry.text
    assert answer.help_ids == (entry.id,)


def test_words_that_come_from_the_data_are_not_a_claim_to_have_acted() -> None:
    answer = _ground(_say("Thread: I applied yesterday.", "my_threads.0.subject"))

    assert _kept(answer) == "Thread: I applied yesterday."


# --- what is removed (3.1, 3.3) -----------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "invented"),
    [
        ("Job: Backend Developer; Score: 91.", "number"),
        ("Backend Developer was posted on 2026-12-24.", "date"),
        ("Backend Developer at Google.", "employer"),
        ("Backend Developer needs Kubernetes.", "skill"),
        ("Your key skills are Python, SQL and AWS.", "skill"),
        ("You have a BSc for Backend Developer.", "qualification"),
    ],
)
def test_an_invented_detail_removes_the_sentence(text: str, invented: str) -> None:
    answer = _ground(
        _say(text, "my_matches.0.job", "my_matches.0.score", "my_profile.skills"),
        _say("Job: Data Analyst; Score: 64; Band: Possible fit.", *_ids(1)),
    )

    assert _kept(answer) == "Job: Data Analyst; Score: 64; Band: Possible fit.", invented
    assert answer.dropped == 1


def test_a_sentence_that_cites_nothing_known_is_removed() -> None:
    answer = _ground(
        _say("You are doing great."),
        _say("Score: 82.", "not.in.this.request"),
        _say("Job: Data Analyst; Score: 64; Band: Possible fit.", *_ids(1)),
    )

    assert _kept(answer) == "Job: Data Analyst; Score: 64; Band: Possible fit."
    assert answer.dropped == 2


def test_a_value_is_checked_only_against_what_the_sentence_cites() -> None:
    # 64 is in the request, but not in the Fact this sentence cites.
    answer = _ground(_say("Backend Developer scored 64.", "my_matches.0.job"))

    assert not answer.grounded


# --- never act, never gate (4.2, 4.4) -----------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "I applied to Backend Developer for you.",
        "I have applied to Backend Developer.",
        "I approved your registration for Backend Developer.",
        "I scheduled your meeting about Backend Developer.",
        "قدمت لك على Backend Developer.",
        "הגשתי בשבילך ל-Backend Developer.",
    ],
)
def test_a_claim_to_have_acted_is_removed(text: str) -> None:
    answer = _ground(_say(text, "my_matches.0.job"))

    assert not answer.grounded


@pytest.mark.parametrize(
    "text",
    [
        "Score: 82; Band: Recommended, so you will be accepted.",
        "Score: 82; Band: Recommended. You cannot apply to other jobs.",
        "الدرجة: 82؛ الفئة: Recommended، لذلك غير مؤهل.",
        "ציון: 82; קטגוריה: Recommended, ולכן לא זכאי.",
    ],
)
def test_a_score_used_as_a_gate_is_removed(text: str) -> None:
    answer = _ground(_say(text, "my_matches.0.score", "my_matches.0.band"))

    assert not answer.grounded


# --- the band goes with the score (3.5) ---------------------------------------------------


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_score_without_its_band_gets_the_band(language: Lang) -> None:
    band = load_templates(language)["bands"]["Possible_Fit"]

    answer = _ground(_say("Score: 64.", "my_matches.1.score"), language=language)

    assert _kept(answer).startswith("Score: 64. ")
    assert band in answer.text
    assert answer.fact_ids == ("my_matches.1.score", "my_matches.1.band")


def test_a_score_with_no_band_to_show_is_removed() -> None:
    answer = _ground(_say("Score: 40.", "my_matches.2.score"))

    assert not answer.grounded


def test_a_score_that_already_has_its_band_is_left_as_it_is() -> None:
    answer = _ground(_say("Score: 82; Band: Recommended.", *_ids(0)[1:]))

    assert _kept(answer) == "Score: 82; Band: Recommended."


# --- falling back (3.2) -------------------------------------------------------------------


@pytest.mark.parametrize("language", LANGUAGES)
def test_nothing_left_falls_back_to_dont_know_with_a_route(language: Lang) -> None:
    answer = _ground(_say("Backend Developer at Google.", "my_matches.0.job"), language=language)

    assert answer == GroundedAnswer(
        text=HelpLibrary().text(DONT_KNOW, language),
        help_ids=(DONT_KNOW,),
        grounded=False,
        route=FALLBACK,
        dropped=1,
    )


def test_an_empty_draft_falls_back() -> None:
    answer = _ground()

    assert not answer.grounded
    assert answer.route == FALLBACK
    assert answer.fact_ids == ()


# --- the stub's own Answers are grounded as they are --------------------------------------


@pytest.mark.parametrize("language", LANGUAGES)
async def test_stub_answers_pass_grounding_unchanged(language: Lang) -> None:
    help_entries = _help(language)
    draft = await StubModelClient().answer(
        question="my matches", language=language, facts=FACTS[:6], help=help_entries
    )

    answer = ground_answer(
        draft,
        facts=FACTS[:6],
        help=help_entries,
        language=language,
        dont_know=HelpLibrary().entry(DONT_KNOW, language),
    )

    assert answer.dropped == 0
    assert answer.text == draft.text


# --- property: what is shown comes from the request (3.1) -------------------------------

_WORDS = ["Score", "Job", "Google", "Kubernetes", "AWS", "Backend", "Developer", "82", "91", "64"]


@settings(max_examples=200, deadline=None)
@given(
    words=st.lists(st.sampled_from(_WORDS), min_size=1, max_size=6),
    cited=st.lists(st.sampled_from([fact.id for fact in FACTS] + ["unknown.id"]), max_size=3),
)
def test_every_shown_number_and_citation_comes_from_the_request(
    words: list[str], cited: list[str]
) -> None:
    answer = _ground(_say(" ".join(words) + ".", *cited))

    if not answer.grounded:
        return
    known = {fact.id: fact for fact in FACTS}
    assert set(answer.fact_ids) <= set(known)
    values = " ".join(known[i].value for i in answer.fact_ids)
    for number in re.findall(r"\d+", answer.text):
        assert number in values


def _ids(entry: int) -> tuple[str, ...]:
    return tuple(f"my_matches.{entry}.{key}" for key in ("job", "score", "band"))
