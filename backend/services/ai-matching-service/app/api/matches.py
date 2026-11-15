"""A Candidate's own scores (matching-and-scoring 3.1, 3.5 to 3.8).

Own record only: the service resolves the record from the session's account, so
there is no identifier in the path that could name someone else (3.6). Every
payload goes through ``self_checked`` before it leaves.
"""

from fastapi import APIRouter, Depends

from app.api.deps import get_language, get_match_service, require_role
from app.schemas.matching import MatchSelf, NotConfirmedOut, self_checked
from app.services.matching import MatchService, NotConfirmed
from app.services.model_client import Lang
from app.services.session import Role, Session

router = APIRouter(tags=["matching"])


@router.get("/matches/me", response_model=list[MatchSelf] | NotConfirmedOut)
async def own_matches(
    session: Session = Depends(require_role(Role.CANDIDATE)),  # noqa: B008
    language: Lang = Depends(get_language),  # noqa: B008
    matches: MatchService = Depends(get_match_service),  # noqa: B008
) -> list[MatchSelf] | NotConfirmedOut:
    """The open jobs with the candidate's own score; ``cv_not_confirmed`` before a CV is."""
    result = await matches.list_self(session=session, language=language)
    if isinstance(result, NotConfirmed):
        return NotConfirmedOut()
    return self_checked([MatchSelf.model_validate(view) for view in result])


@router.get("/matches/me/jobs/{job_id}", response_model=MatchSelf | NotConfirmedOut)
async def own_match(
    job_id: str,
    session: Session = Depends(require_role(Role.CANDIDATE)),  # noqa: B008
    language: Lang = Depends(get_language),  # noqa: B008
    matches: MatchService = Depends(get_match_service),  # noqa: B008
) -> MatchSelf | NotConfirmedOut:
    result = await matches.get_self(session=session, job_id=job_id, language=language)
    if isinstance(result, NotConfirmed):
        return NotConfirmedOut()
    return self_checked(MatchSelf.model_validate(result))
