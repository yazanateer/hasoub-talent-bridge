"""The Assistant's routes (ai-help-assistant design, "Backend API").

Any signed-in Role may ask. The status route never calls a model (5.1).
"""

from fastapi import APIRouter, Depends

from app.api.deps import get_current_session
from app.core.config import Settings, get_settings
from app.schemas.assistant import AssistantStatusOut
from app.services.session import Session

router = APIRouter(prefix="/assistant", tags=["assistant"])


@router.get("/status", response_model=AssistantStatusOut)
async def assistant_status(
    session: Session = Depends(get_current_session),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> AssistantStatusOut:
    # Until the usage gate exists (task 1.2) no Question is counted, so the whole
    # daily allowance remains for this session's account.
    return AssistantStatusOut(
        enabled=settings.assistant_enabled,
        daily_limit=settings.assistant_daily_limit,
        question_max_chars=settings.assistant_question_max_chars,
        remaining_today=settings.assistant_daily_limit,
    )
