"""Loads the evaluation set and runs it through the real scorer, grounding and search.

Nothing here is a fake of the logic under test: candidates and jobs go through
``build_candidate`` and ``build_job``, the scorer is ``score``, the words come from
the stub model and pass ``ground_explanation``, and the embeddings are the local
ones. Only the data is invented (Requirement 8.7, 8.8).
"""

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.clients.candidate_profiles import EligibleProfile, ProfileFields
from app.clients.jobs import JobRead
from app.clients.notes import AiUsableNote, NotesRead, notes_fingerprint
from app.core.config import BandThresholds
from app.models import CandidateSnapshot, JobSnapshot
from app.services.embeddings import LocalEmbeddingClient
from app.services.grounding import Explanation, ground_explanation
from app.services.model_client import LANGUAGES, StubModelClient
from app.services.scorer import ScoreBreakdown, score
from app.services.snapshot import build_candidate, build_job

EVAL_FILE = Path(__file__).with_name("matching_eval.json")
BANDS = BandThresholds(recommended_min=70, possible_min=50)
NOW = datetime(2026, 11, 15, tzinfo=UTC)
EMBEDDINGS = LocalEmbeddingClient(1024)

Case = dict[str, Any]


def load() -> Case:
    data: Case = json.loads(EVAL_FILE.read_text(encoding="utf-8"))
    return data


def record_id(candidate_id: str) -> str:
    return f"eval-{candidate_id}"


def candidate_id(record: str) -> str:
    return record.removeprefix("eval-")


def profile_of(candidate: Case) -> EligibleProfile:
    """The C1 item of an invented candidate; no confirmed version when ``facts`` is null."""
    facts = candidate["facts"]
    return EligibleProfile(
        record_id=record_id(candidate["id"]),
        account_identifier=f"acc-{candidate['id']}",
        lifecycle_state=candidate["lifecycle_state"],
        facts_version_id="facts-v1" if facts is not None else None,
        profile=ProfileFields(**candidate["profile"]),
        facts=facts,
        updated_at=NOW,
    )


def notes_of(record: str, notes: list[Case] | None) -> NotesRead:
    items = tuple(
        AiUsableNote(note_id=note["note_id"], text=note["text"], updated_at=NOW)
        for note in notes or []
    )
    return NotesRead(record_id=record, notes=items, fingerprint=notes_fingerprint(items))


def candidate_snapshot(candidate: Case, notes: list[Case] | None = None) -> CandidateSnapshot:
    profile = profile_of(candidate)
    read = notes_of(profile.record_id, notes)
    values = build_candidate(profile, read)
    return CandidateSnapshot(
        record_id=values.record_id,
        account_identifier=values.account_identifier,
        lifecycle_state=values.lifecycle_state,
        eligible=values.eligible,
        facts_version_id=values.facts_version_id,
        profile=values.profile,
        facts=values.facts,
        skills=values.skills,
        location_norm=values.location_norm,
        years_experience=values.years_experience,
        search_text=values.search_text,
        embedding=EMBEDDINGS.embed_one(values.embedding_input),
        notes_fingerprint=values.notes_fingerprint,
        synced_at=NOW,
    )


def job_snapshot(job: Case) -> JobSnapshot:
    values = build_job(JobRead(**job))
    return JobSnapshot(
        job_id=values.job_id,
        version=values.version,
        status=values.status,
        title=values.title,
        company_name=values.company_name,
        location=values.location,
        remote=values.remote,
        employment_type=values.employment_type,
        seniority=values.seniority,
        description=values.description,
        required_skills=values.required_skills,
        nice_to_have_skills=values.nice_to_have_skills,
        embedding=EMBEDDINGS.embed_one(values.embedding_input),
        synced_at=NOW,
    )


@dataclass(frozen=True)
class PairResult:
    pair: Case
    eligible: bool
    with_notes: ScoreBreakdown | None
    without_notes: ScoreBreakdown | None

    @property
    def required_gaps(self) -> list[str]:
        return _required_gaps(self.with_notes)

    @property
    def required_gaps_without_notes(self) -> list[str]:
        return _required_gaps(self.without_notes)


def _required_gaps(breakdown: ScoreBreakdown | None) -> list[str]:
    if breakdown is None:
        return []
    return sorted(gap.requirement for gap in breakdown.gaps if gap.severity == "required")


def run_pair(data: Case, pair: Case) -> PairResult:
    candidates = {c["id"]: c for c in data["candidates"]}
    jobs = {j["job_id"]: j for j in data["jobs"]}
    candidate = candidates[pair["candidate"]]
    notes = pair["expected"].get("notes") or pair.get("notes")
    snapshot = candidate_snapshot(candidate, notes)
    if not snapshot.eligible:
        return PairResult(pair, eligible=False, with_notes=None, without_notes=None)
    job = job_snapshot(jobs[pair["job"]])
    with_notes = score(snapshot, job, notes_of(snapshot.record_id, notes), BANDS)
    # What the Candidate's own view rests on: the same candidate, no AI-usable notes.
    plain = candidate_snapshot(candidate)
    without_notes = score(plain, job, notes_of(plain.record_id, None), BANDS)
    return PairResult(pair, eligible=True, with_notes=with_notes, without_notes=without_notes)


async def grounded_explanations(result: PairResult) -> dict[str, Explanation]:
    """The stub's wording of a breakdown in each language, after grounding."""
    assert result.with_notes is not None
    stub = StubModelClient()
    explanations: dict[str, Explanation] = {}
    for language in LANGUAGES:
        draft = await stub.explain(breakdown=result.with_notes, language=language)
        explanations[language] = ground_explanation(draft, result.with_notes)
    return explanations


def scoreboard(results: list[PairResult], mismatches: dict[str, list[str]]) -> str:
    """One line per pair: expected and actual Band, the score and the required Gaps."""
    lines = [
        f"{'pair':<30} {'expected':<13} {'actual':<13} {'score':>5}  {'required gaps':<26}  result",
        "-" * 100,
    ]
    for result in results:
        pair_id = result.pair["id"]
        expected = result.pair["expected"]
        if not result.eligible:
            actual, points = "not scored", "-"
        else:
            assert result.with_notes is not None
            actual, points = result.with_notes.band.value, str(result.with_notes.score)
        wanted = expected.get("band", "not scored")
        gaps = ",".join(result.required_gaps) or "-"
        status = "ok" if pair_id not in mismatches else "MISMATCH"
        lines.append(f"{pair_id:<30} {wanted:<13} {actual:<13} {points:>5}  {gaps:<26}  {status}")
    return "\n".join(lines)
