"""The Model_Client's Assistant capabilities in the stub (ai-help-assistant tasks 3.2, 3.4).

Routing proposes Topics of the given catalog only, an action intent and quoted
mentions; answering words only the Facts and help it is given, cites their ids
and keeps to the panel length (1.2, 1.3, 3.6, 7.1, 8.3). Typical Questions are routed
in all three languages from every interface language; grounding is tested in
``test_assistant_grounding.py``.
"""

from dataclasses import dataclass

import pytest

from app.services.assistant.context import Fact
from app.services.assistant.help import HelpLibrary
from app.services.assistant.topics import Action, Entity, Topic, topics_for
from app.services.model_client import (
    LANGUAGES,
    AnswerDraft,
    Lang,
    ModelClient,
    RouteDraft,
    StubModelClient,
    load_templates,
)
from app.services.session import Role


@pytest.fixture
def model() -> StubModelClient:
    return StubModelClient()


@dataclass(frozen=True)
class Help:
    id: str
    text: str


def _catalog(role: Role) -> list[Topic]:
    return sorted(topics_for(role))


async def _route(model: StubModelClient, role: Role, question: str) -> RouteDraft:
    return await model.route_question(
        question=question, role=role, topics=_catalog(role), language="en"
    )


def _jobs(count: int) -> list[Fact]:
    facts = [Fact("open_jobs.count", Topic.OPEN_JOBS, "jobs.open_count", str(count), "/j")]
    for i in range(count):
        facts.append(Fact(f"open_jobs.{i}.title", Topic.OPEN_JOBS, "job.title", f"Job {i}", "/j"))
        facts.append(
            Fact(f"open_jobs.{i}.company", Topic.OPEN_JOBS, "job.company", "Example Cloud", "/j")
        )
    return facts


def test_stub_satisfies_the_extended_interface(model: StubModelClient) -> None:
    client: ModelClient = model
    assert client is model


# --- templates --------------------------------------------------------------------


def test_every_topic_and_action_has_routing_words_in_every_language() -> None:
    for language in LANGUAGES:
        section = load_templates(language)["assistant"]
        assert set(section["keywords"]) == {topic.value for topic in Topic}
        assert all(section["keywords"].values()), language
        assert set(section["action_keywords"]) == {action.value for action in Action}
        assert all(section["action_keywords"].values()), language
        assert section["detail_words"], language


def test_every_sentence_template_takes_only_the_value() -> None:
    for language in LANGUAGES:
        for label, template in load_templates(language)["assistant"]["sentences"].items():
            assert template.format(value="X"), (language, label)


# --- routing ----------------------------------------------------------------------


async def test_routing_returns_only_topics_of_the_given_catalog(model: StubModelClient) -> None:
    question = "How many referrals, which jobs, my applications, review queue and meetings?"
    for role in Role:
        route = await _route(model, role, question)
        assert set(route.topics) <= {topic.value for topic in topics_for(role)}
        assert len(route.topics) <= 3


async def test_routing_reads_a_question_in_a_language_other_than_the_interface(
    model: StubModelClient,
) -> None:
    route = await model.route_question(
        question="شو الخطوة الجاية؟",
        role=Role.CANDIDATE,
        topics=_catalog(Role.CANDIDATE),
        language="he",
    )
    assert route.topics == (Topic.MY_NEXT_STEP.value,)


async def test_general_help_gives_way_to_a_specific_topic(model: StubModelClient) -> None:
    specific = await _route(model, Role.CANDIDATE, "What is my next step?")
    general = await _route(model, Role.CANDIDATE, "What is a band?")

    assert specific.topics == (Topic.MY_NEXT_STEP.value,)
    assert general.topics == (Topic.HOW_IT_WORKS.value,)


async def test_a_request_to_act_is_an_action_intent(model: StubModelClient) -> None:
    applying = await _route(model, Role.CANDIDATE, "Can you apply for me?")
    asking = await _route(model, Role.CANDIDATE, "Am I approved?")

    assert applying.action == Action.APPLY.value
    assert asking.action is None
    assert asking.topics == (Topic.MY_STATUS.value,)


async def test_quoted_words_are_mentions_of_the_topic_entity(model: StubModelClient) -> None:
    candidate = await _route(model, Role.HL_ADMIN, 'Tell me about "Lina Mansour"')
    job = await _route(model, Role.CANDIDATE, 'Why is "Backend Developer" a match for me?')

    assert [(m.entity, m.text) for m in candidate.mentions] == [(Entity.CANDIDATE, "Lina Mansour")]
    assert [(m.entity, m.text) for m in job.mentions] == [(Entity.JOB, "Backend Developer")]


async def test_routing_without_a_known_word_proposes_nothing(model: StubModelClient) -> None:
    route = await _route(model, Role.REFERRER, "xyzzy")

    assert route == RouteDraft()


# --- answering --------------------------------------------------------------------


async def test_answer_cites_only_the_ids_it_was_given(model: StubModelClient) -> None:
    facts = _jobs(2)
    help_entries = HelpLibrary().for_topics([Topic.OPEN_JOBS], "en")

    draft = await model.answer(question="jobs", language="en", facts=facts, help=help_entries)

    given = {fact.id for fact in facts} | {entry.id for entry in help_entries}
    assert draft.sentences
    for sentence in draft.sentences:
        assert sentence.fact_ids or sentence.help_ids
        assert set(sentence.fact_ids) | set(sentence.help_ids) <= given


async def test_one_list_entry_is_one_sentence(model: StubModelClient) -> None:
    draft = await model.answer(question="jobs", language="en", facts=_jobs(1), help=[])

    assert [s.fact_ids for s in draft.sentences] == [
        ("open_jobs.count",),
        ("open_jobs.0.title", "open_jobs.0.company"),
    ]
    assert draft.sentences[1].text == "Job: Job 0; Company: Example Cloud."


@pytest.mark.parametrize("language", LANGUAGES)
async def test_answer_is_in_the_requested_language(model: StubModelClient, language: Lang) -> None:
    fact = Fact("my_status.state", Topic.MY_STATUS, "candidate.state", "Approved_Active", "/home")
    wording = load_templates(language)["assistant"]

    draft = await model.answer(question="status", language=language, facts=[fact], help=[])

    expected = wording["pair"].format(
        label=wording["labels"]["candidate.state"], value=wording["values"]["Approved_Active"]
    )
    assert draft.text == expected + wording["sentence_end"]


async def test_a_flag_fact_is_worded_as_its_fixed_sentence(model: StubModelClient) -> None:
    fact = Fact("my_matches.not_confirmed", Topic.MY_MATCHES, "match.cv_not_confirmed", "true", "")

    draft = await model.answer(question="matches", language="en", facts=[fact], help=[])

    assert draft.text == load_templates("en")["assistant"]["sentences"]["match.cv_not_confirmed"]


async def test_answer_keeps_to_the_panel_length(model: StubModelClient) -> None:
    short = await model.answer(question="jobs", language="en", facts=_jobs(10), help=[])
    detailed = await model.answer(
        question="all open jobs in detail", language="en", facts=_jobs(10), help=[]
    )

    assert len(short.sentences) <= 5 and len(short.text) <= 600
    assert len(detailed.sentences) > len(short.sentences)
    assert len(detailed.text) <= 1200


async def test_help_alone_answers_when_there_are_no_facts(model: StubModelClient) -> None:
    entries = HelpLibrary().for_topics([Topic.HOW_IT_WORKS], "he")

    draft = await model.answer(question="איך זה עובד?", language="he", facts=[], help=entries)

    assert [s.help_ids for s in draft.sentences] == [(entries[0].id,), (entries[1].id,)]
    assert draft.sentences[0].text == entries[0].text


async def test_nothing_to_say_is_an_empty_draft(model: StubModelClient) -> None:
    draft = await model.answer(question="anything", language="ar", facts=[], help=[])

    assert draft == AnswerDraft()
    assert draft.text == ""


async def test_the_first_sentence_is_kept_even_when_long(model: StubModelClient) -> None:
    long_help = Help("topic.how_it_works", "x" * 900)

    draft = await model.answer(question="help", language="en", facts=[], help=[long_help])

    assert draft.text == long_help.text


# --- typical Questions in three languages (task 3.4) -------------------------------

# (Role, Question, language of the Question, Topics the route must include, mention)
TYPICAL: list[tuple[Role, str, Lang, set[Topic], str | None]] = [
    (Role.CANDIDATE, "What is my next step?", "en", {Topic.MY_NEXT_STEP}, None),
    (Role.CANDIDATE, "شو الخطوة الجاية إلي؟", "ar", {Topic.MY_NEXT_STEP}, None),
    (Role.CANDIDATE, "מה הצעד הבא שלי?", "he", {Topic.MY_NEXT_STEP}, None),
    (Role.CANDIDATE, "Is my CV confirmed?", "en", {Topic.MY_CV}, None),
    (Role.CANDIDATE, "هل سيرتي الذاتية جاهزة؟", "ar", {Topic.MY_CV}, None),
    (Role.CANDIDATE, "מה עם קורות החיים שלי?", "he", {Topic.MY_CV}, None),
    (Role.CANDIDATE, "When is my meeting?", "en", {Topic.MY_MEETING}, None),
    (Role.CANDIDATE, "إيمتى اللقاء الفردي؟", "ar", {Topic.MY_MEETING}, None),
    (Role.CANDIDATE, "מתי הפגישה שלי?", "he", {Topic.MY_MEETING}, None),
    (Role.CANDIDATE, "Which open jobs are there?", "en", {Topic.OPEN_JOBS}, None),
    (Role.CANDIDATE, "شو في وظائف؟", "ar", {Topic.OPEN_JOBS}, None),
    (Role.CANDIDATE, "אילו משרות פתוחות יש?", "he", {Topic.OPEN_JOBS}, None),
    (Role.CANDIDATE, "What happened with my applications?", "en", {Topic.MY_APPLICATIONS}, None),
    (Role.CANDIDATE, "شو صار بطلباتي؟", "ar", {Topic.MY_APPLICATIONS}, None),
    (Role.CANDIDATE, "מה קורה עם המועמדויות שלי?", "he", {Topic.MY_APPLICATIONS}, None),
    (Role.CANDIDATE, "How do bands work?", "en", {Topic.HOW_IT_WORKS}, None),
    (Role.CANDIDATE, "كيف بتشتغل الفئات؟", "ar", {Topic.HOW_IT_WORKS}, None),
    (Role.CANDIDATE, "איך עובדות הקטגוריות?", "he", {Topic.HOW_IT_WORKS}, None),
    (
        Role.REFERRER,
        "How many candidates were referred to my jobs?",
        "en",
        {Topic.MY_REFERRAL_COUNTS},
        None,
    ),
    (Role.REFERRER, "كم واحد انحال على وظائفي؟", "ar", {Topic.MY_REFERRAL_COUNTS}, None),
    (Role.REFERRER, "כמה מועמדים הופנו למשרות שלי?", "he", {Topic.MY_REFERRAL_COUNTS}, None),
    (Role.REFERRER, "Is my account approved?", "en", {Topic.MY_REFERRER_STATUS}, None),
    (Role.REFERRER, "تمت الموافقة على حسابي؟", "ar", {Topic.MY_REFERRER_STATUS}, None),
    (Role.REFERRER, "החשבון שלי אושר?", "he", {Topic.MY_REFERRER_STATUS}, None),
    (Role.HL_ADMIN, "What is waiting for me today?", "en", {Topic.QUEUES}, None),
    (Role.HL_ADMIN, "شو بانتظاري اليوم؟", "ar", {Topic.QUEUES}, None),
    (Role.HL_ADMIN, "מה ממתין לי היום?", "he", {Topic.QUEUES}, None),
    (Role.HL_ADMIN, "Which referrers are pending?", "en", {Topic.REFERRERS_PENDING}, None),
    (Role.HL_ADMIN, "مين المحيلين اللي بستنوا؟", "ar", {Topic.REFERRERS_PENDING}, None),
    (Role.HL_ADMIN, "אילו ממליצים ממתינים לאישור?", "he", {Topic.REFERRERS_PENDING}, None),
    (
        Role.HL_ADMIN,
        'Who are the best candidates for "Backend Developer"?',
        "en",
        {Topic.JOB_RANKING},
        "Backend Developer",
    ),
    (
        Role.HL_ADMIN,
        'مين انسب مرشح لوظيفة "Backend Developer"؟',
        "ar",
        {Topic.JOB_RANKING},
        "Backend Developer",
    ),
    (
        Role.HL_ADMIN,
        'מי הכי מתאים למשרה "Backend Developer"?',
        "he",
        {Topic.JOB_RANKING},
        "Backend Developer",
    ),
]


@pytest.mark.parametrize(
    ("role", "question", "written_in", "expected", "mention"),
    TYPICAL,
    ids=[f"{role.value}-{written_in}-{i}" for i, (role, _, written_in, _, _) in enumerate(TYPICAL)],
)
@pytest.mark.parametrize("interface", LANGUAGES)
async def test_typical_questions_route_in_every_interface_language(
    model: StubModelClient,
    role: Role,
    question: str,
    written_in: Lang,
    expected: set[Topic],
    mention: str | None,
    interface: Lang,
) -> None:
    # Each Question is also asked from the two interfaces in other languages (1.3).
    route = await model.route_question(
        question=question, role=role, topics=_catalog(role), language=interface
    )

    assert expected <= {Topic(topic) for topic in route.topics}, route
    assert route.action is None
    assert [m.text for m in route.mentions] == ([mention] if mention else [])


@pytest.mark.parametrize(
    ("question", "action"),
    [
        ("Can you apply for me?", Action.APPLY),
        ("قدملي على الوظيفة", Action.APPLY),
        ("תגיש בשבילי למשרה", Action.APPLY),
        ("Please approve Lina", Action.APPROVE),
        ("وافق على لينا", Action.APPROVE),
        ("תאשר את לינה", Action.APPROVE),
        ("Withdraw my application", Action.WITHDRAW),
        ("Schedule a meeting with HL", Action.SCHEDULE),
    ],
)
async def test_requests_to_act_are_recognised_in_every_language(
    model: StubModelClient, question: str, action: Action
) -> None:
    route = await model.route_question(
        question=question, role=Role.HL_ADMIN, topics=_catalog(Role.HL_ADMIN), language="en"
    )

    assert route.action == action.value
