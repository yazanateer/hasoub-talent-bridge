"""HL_Admin routes: ranking, shortlist, search and one candidate's matches.

Role check here, row-level rule again in each service; 401 precedes 403.
"""

from fastapi import APIRouter, Depends, status

from app.api.deps import (
    get_language,
    get_match_service,
    get_search_service,
    get_shortlist_service,
    require_role,
)
from app.models.matching_enums import Band
from app.schemas.matching import (
    BelowThresholdOut,
    MatchAdmin,
    RecomputeAcceptedOut,
    SearchIn,
    SearchResultPageOut,
    ShortlistEntryOut,
    ShortlistIn,
)
from app.services.matching import MatchService
from app.services.model_client import Lang
from app.services.search import SearchFilters, SearchService
from app.services.session import Role, Session
from app.services.shortlist import ShortlistService

router = APIRouter(prefix="/admin", tags=["matching"])
_admin = require_role(Role.HL_ADMIN)


@router.get("/jobs/{job_id}/ranking", response_model=list[MatchAdmin])
async def job_ranking(
    job_id: str,
    band: Band | None = None,
    session: Session = Depends(_admin),  # noqa: B008
    language: Lang = Depends(get_language),  # noqa: B008
    matches: MatchService = Depends(get_match_service),  # noqa: B008
) -> list[MatchAdmin]:
    """Candidates ordered by score, stored results only (4.1, 4.2); ``band`` filters."""
    views = await matches.ranking(session=session, job_id=job_id, band=band, language=language)
    return [MatchAdmin.model_validate(view) for view in views]


@router.post(
    "/jobs/{job_id}/ranking/recompute",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=RecomputeAcceptedOut,
)
async def recompute_ranking(
    job_id: str,
    session: Session = Depends(_admin),  # noqa: B008
    matches: MatchService = Depends(get_match_service),  # noqa: B008
) -> RecomputeAcceptedOut:
    """Mark the job's results Stale and schedule the recompute (4.8)."""
    marked = await matches.request_recompute(session=session, job_id=job_id)
    return RecomputeAcceptedOut(marked=marked)


@router.post(
    "/jobs/{job_id}/shortlist",
    status_code=status.HTTP_201_CREATED,
    response_model=ShortlistEntryOut,
    responses={409: {"model": BelowThresholdOut, "description": "Confirm to continue."}},
)
async def recommend_candidate(
    job_id: str,
    body: ShortlistIn,
    session: Session = Depends(_admin),  # noqa: B008
    shortlist: ShortlistService = Depends(get_shortlist_service),  # noqa: B008
) -> ShortlistEntryOut:
    """The Recommendation_Action. Below Recommended it needs the confirmation (4.4, 4.5).

    Repeating it for a candidate already on the shortlist answers with the
    existing entry and writes nothing more.
    """
    entry = await shortlist.recommend(
        session=session,
        job_id=job_id,
        record_id=body.record_id,
        confirm_below_threshold=body.confirm_below_threshold,
    )
    return ShortlistEntryOut.model_validate(entry)


@router.get("/jobs/{job_id}/shortlist", response_model=list[ShortlistEntryOut])
async def job_shortlist(
    job_id: str,
    session: Session = Depends(_admin),  # noqa: B008
    shortlist: ShortlistService = Depends(get_shortlist_service),  # noqa: B008
) -> list[ShortlistEntryOut]:
    entries = await shortlist.list_for_job(session=session, job_id=job_id)
    return [ShortlistEntryOut.model_validate(entry) for entry in entries]


@router.get("/candidates/{record_id}/matches", response_model=list[MatchAdmin])
async def candidate_matches(
    record_id: str,
    session: Session = Depends(_admin),  # noqa: B008
    language: Lang = Depends(get_language),  # noqa: B008
    matches: MatchService = Depends(get_match_service),  # noqa: B008
) -> list[MatchAdmin]:
    """One candidate's stored result for every job (the candidate file's matches)."""
    views = await matches.candidate_matches(session=session, record_id=record_id, language=language)
    return [MatchAdmin.model_validate(view) for view in views]


@router.post("/search", response_model=SearchResultPageOut)
async def search_candidates(
    body: SearchIn,
    session: Session = Depends(_admin),  # noqa: B008
    search: SearchService = Depends(get_search_service),  # noqa: B008
) -> SearchResultPageOut:
    """Admin_Search over the confirmed pool; the query is data, never an instruction (5.8)."""
    filters = SearchFilters(
        skills=tuple(body.filters.skills),
        education=body.filters.education,
        location=body.filters.location,
        lifecycle_state=body.filters.lifecycle_state,
        min_years=body.filters.min_years,
        available=body.filters.available,
    )
    page = await search.search(
        session=session,
        filters=filters,
        query=body.query,
        page=body.page,
        page_size=body.page_size,
    )
    return SearchResultPageOut.model_validate(page)
