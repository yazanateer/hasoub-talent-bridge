"""The evaluation set (matching-and-scoring 8.7, 8.8): scoring and search measured on invented data.

``matching_eval.json`` holds invented candidates and jobs, ``pairs`` with the Band
and the ``required`` Gaps a human expects, and ``queries`` with the candidates a
question must find. A change to the scorer, the vocabulary or the search that moves
any of them fails here, with a scoreboard, so the change can be argued before it is
merged. An expectation that is wrong is fixed in the JSON, with the reason in the
pull request; it is never loosened to make a run green.

What an expectation says:

* ``band`` and ``required_gaps``: the Band and the missing required skills of the
  score an HL_Admin sees. ``required_gaps_without_notes`` is what the Candidate's
  own view shows (no AI-usable notes); it defaults to ``required_gaps``.
* ``max_score``: a ceiling, for a profile that must never reach Recommended.
* ``same_score_as``: another pair that must score exactly the same.
* ``eligible: false``: nothing is scored (no confirmed CV, or Declined).
* Query ``ids``: exactly these candidates, no more and no fewer (a list or filter
  question is exhaustive); ``top``: this candidate first; ``no_match``: nothing,
  and an honest "no match".

The pair part needs no database and runs in CI. The query part needs one, like every
search test, and is skipped without ``DATABASE_URL``.
"""

import re
from collections.abc import AsyncIterator
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.jobs import JobRead
from app.models import CandidateSnapshot
from app.services.invocations import LoggedModelClient
from app.services.search import SearchFilters, SearchService
from tests.conftest import requires_db
from tests.evals import harness
from tests.evals.harness import Case, PairResult
from tests.fakes import RecordingEmbeddings
from tests.services.test_matching_service import ADMIN, _NullSink
from tests.services.test_matching_service import Env as MatchEnv

DATA = harness.load()
PAIRS: list[Case] = DATA["pairs"]
QUERIES: list[Case] = DATA["queries"]
PHONE = re.compile(r"\+?\d[\d\s-]{7,}")


def _results() -> list[PairResult]:
    return [harness.run_pair(DATA, pair) for pair in PAIRS]


def _check(result: PairResult, by_id: dict[str, PairResult]) -> list[str]:
    """What differs from the pair's expectations, as readable sentences."""
    expected = result.pair["expected"]
    problems: list[str] = []
    if expected.get("eligible") is False:
        if result.eligible:
            problems.append("was scored, expected nothing to be scored")
        return problems
    if not result.eligible or result.with_notes is None:
        return ["was not scored, expected a score"]
    got = result.with_notes
    if got.band.value != expected["band"]:
        problems.append(f"band {got.band.value} (score {got.score}), expected {expected['band']}")
    if result.required_gaps != sorted(expected["required_gaps"]):
        problems.append(
            f"required gaps {result.required_gaps}, expected {expected['required_gaps']}"
        )
    wanted_plain = sorted(expected.get("required_gaps_without_notes", expected["required_gaps"]))
    if result.required_gaps_without_notes != wanted_plain:
        got_plain = result.required_gaps_without_notes
        problems.append(f"required gaps without notes {got_plain}, expected {wanted_plain}")
    if "max_score" in expected and got.score > expected["max_score"]:
        problems.append(f"score {got.score} is above the ceiling {expected['max_score']}")
    if "same_score_as" in expected:
        other = by_id[expected["same_score_as"]].with_notes
        if other is None or other.score != got.score:
            problems.append(f"score {got.score}, expected the score of {expected['same_score_as']}")
    return problems


# --- the set itself (8.7, 8.8) -------------------------------------------------------


def test_the_set_is_large_enough_and_covers_every_band_and_language() -> None:
    assert len(PAIRS) >= 10
    questions = [q for q in QUERIES if q["query"]]
    assert len(questions) >= 5
    assert {q["language"] for q in questions} == {"en", "ar", "he"}
    bands = {p["expected"].get("band") for p in PAIRS}
    assert {"Recommended", "Possible_Fit", "Stretch"} <= bands
    assert any(p["expected"].get("eligible") is False for p in PAIRS)
    assert any(p["expected"].get("notes") or p.get("notes") for p in PAIRS)
    assert any(q["filters"] for q in QUERIES)
    assert any(q["expected"].get("no_match") for q in QUERIES)


def test_every_candidate_and_job_is_invented() -> None:
    """8.8: no real person; no contact detail either."""
    ids = [c["id"] for c in DATA["candidates"]]
    assert len(ids) == len(set(ids))
    for candidate in DATA["candidates"]:
        text = str(candidate)
        assert candidate["profile"]["full_name"].endswith("(invented)"), candidate["id"]
        assert "@" not in text and not PHONE.search(text), candidate["id"]
        assert "http" not in text, candidate["id"]
    for job in DATA["jobs"]:
        assert job["company_name"].endswith("(invented)"), job["job_id"]


def test_every_pair_and_query_points_at_something_in_the_set() -> None:
    candidates = {c["id"] for c in DATA["candidates"]}
    jobs = {j["job_id"] for j in DATA["jobs"]}
    pair_ids = [p["id"] for p in PAIRS]
    assert len(pair_ids) == len(set(pair_ids))
    for pair in PAIRS:
        assert pair["candidate"] in candidates and pair["job"] in jobs, pair["id"]
        other = pair["expected"].get("same_score_as")
        assert other is None or other in pair_ids
    for query in QUERIES:
        wanted = set(query["expected"].get("ids", [])) | {query["expected"].get("top")}
        assert wanted - {None} <= candidates, query["id"]


# --- pairs: Band and Gaps (1.2, 1.5) ---------------------------------------------------


def test_pairs_have_the_expected_band_and_required_gaps(capsys: pytest.CaptureFixture[str]) -> None:
    results = _results()
    by_id = {r.pair["id"]: r for r in results}
    mismatches = {r.pair["id"]: found for r in results if (found := _check(r, by_id))}

    board = harness.scoreboard(results, mismatches)
    with capsys.disabled():
        print("\n\nPAIRS (expected vs actual)\n" + board)
    detail = "\n".join(f"{pair_id}: {'; '.join(found)}" for pair_id, found in mismatches.items())
    assert not mismatches, f"{len(mismatches)} pair(s) moved:\n{detail}\n\n{board}"


def test_a_note_changes_the_admin_view_but_not_what_the_candidate_is_told() -> None:
    """6.3: a note may raise the score and close a Gap; the Candidate's view never leans on it."""
    result = harness.run_pair(DATA, next(p for p in PAIRS if p["expected"].get("notes")))

    assert result.with_notes is not None and result.without_notes is not None
    assert result.with_notes.score > result.without_notes.score
    assert result.required_gaps == [] and result.required_gaps_without_notes != []
    cited = [s.evidence.kind for s in result.with_notes.strengths]
    assert "note" in cited
    assert "note" not in [s.evidence.kind for s in result.without_notes.strengths]


@pytest.mark.parametrize("pair", [p for p in PAIRS if p["expected"].get("eligible") is not False])
async def test_the_stubs_wording_of_every_pair_is_grounded_in_all_three_languages(
    pair: Case,
) -> None:
    """2.2: nothing the model words is dropped for naming what the score did not show."""
    result = harness.run_pair(DATA, pair)
    assert result.with_notes is not None

    explanations = await harness.grounded_explanations(result)

    for language, explanation in explanations.items():
        assert explanation.reason.strip(), (pair["id"], language)
        assert explanation.dropped == 0, (pair["id"], language)
        assert len(explanation.strengths) == len(result.with_notes.strengths)
        assert len(explanation.gaps) == len(result.with_notes.gaps)
        assert len(explanation.uncertainties) == len(result.with_notes.uncertainties)


# --- queries: Admin_Search (5.1 to 5.7) ----------------------------------------------------


class SearchEnv(MatchEnv):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db)
        self.search = SearchService(
            db,
            model=LoggedModelClient(self.model, _NullSink()),
            embeddings=RecordingEmbeddings(),
            notes=self.world.notes,
            min_similarity=0.25,
            page_size_max=100,
        )

    async def load(self) -> None:
        for candidate in DATA["candidates"]:
            profile = harness.profile_of(candidate)
            self.world.records[profile.record_id] = profile
            await self.sync.sync_candidate(profile.record_id)
        for job in DATA["jobs"]:
            self.jobs.jobs[job["job_id"]] = JobRead(**job)
            await self.sync.sync_job(job["job_id"])


@pytest.fixture
async def search_env(db_session: AsyncSession) -> AsyncIterator[SearchEnv]:
    # The expectations are sets over the whole table, so it must start empty.
    count = await db_session.scalar(select(func.count()).select_from(CandidateSnapshot))
    assert count == 0, "candidate_snapshot is not empty; an earlier run left rows behind"
    env = SearchEnv(db_session)
    await env.load()
    yield env


def _answer(query: Case, page: Any) -> tuple[str, list[str]]:
    """A one-line account of what search returned, and what differs from the expectation."""
    expected = query["expected"]
    found = [harness.candidate_id(hit.record_id) for hit in page.items]
    shown = "no match" if page.no_match else ", ".join(found) or "-"
    problems: list[str] = []
    if page.intent != expected["intent"]:
        problems.append(f"intent {page.intent}, expected {expected['intent']}")
    if expected.get("no_match"):
        if not page.no_match or found:
            problems.append(f"expected no match, got {found}")
    elif "ids" in expected:
        if sorted(found) != sorted(expected["ids"]):
            problems.append(f"got {sorted(found)}, expected {sorted(expected['ids'])}")
    elif "top" in expected and (not found or found[0] != expected["top"]):
        problems.append(f"top hit {found[:1]}, expected {expected['top']}")
    return shown, problems


@pytest.mark.integration
@requires_db
async def test_queries_find_exactly_the_expected_candidates(
    search_env: SearchEnv, capsys: pytest.CaptureFixture[str]
) -> None:
    lines = [f"{'query':<42} {'lang':<4} {'intent':<7} result", "-" * 100]
    mismatches: dict[str, list[str]] = {}
    for query in QUERIES:
        filters = SearchFilters(
            **{
                **(query["filters"] or {}),
                "skills": tuple((query["filters"] or {}).get("skills", ())),
            }
        )
        page = await search_env.search.search(
            session=ADMIN, filters=filters, query=query["query"], page_size=100
        )
        shown, problems = _answer(query, page)
        if problems:
            mismatches[query["id"]] = problems
        label = f"{query['id']}: {query['query'] or query['filters']}"[:42]
        status = "MISMATCH" if problems else "ok"
        lines.append(f"{label:<42} {query['language']:<4} {page.intent:<7} {status}: {shown}")

    board = "\n".join(lines)
    with capsys.disabled():
        print("\n\nQUERIES (expected vs actual)\n" + board)
    detail = "\n".join(f"{qid}: {'; '.join(found)}" for qid, found in mismatches.items())
    assert not mismatches, f"{len(mismatches)} query(ies) moved:\n{detail}\n\n{board}"


@pytest.mark.integration
@requires_db
async def test_unconfirmed_and_declined_candidates_are_never_found(search_env: SearchEnv) -> None:
    """5.9: they know Python on paper, and still are not in any answer."""
    page = await search_env.search.search(
        session=ADMIN, filters=SearchFilters(skills=("python",)), query=None, page_size=100
    )

    found = {harness.candidate_id(hit.record_id) for hit in page.items}
    assert found and not found & {"tariq-no-cv", "lina-declined"}
