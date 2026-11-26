"""The Assistant's routes (ai-help-assistant design, "Backend API").

Any signed-in Role may ask. The status route never calls a model (5.1).
"""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_session
from app.core.config import Settings, get_settings
from app.db.session import get_session
from app.schemas.assistant import AssistantStatusOut
from app.services.assistant.gate import QuestionGate
from app.services.session import Session

router = APIRouter(prefix="/assistant", tags=["assistant"])


@router.get("/status", response_model=AssistantStatusOut)
async def assistant_status(
    session: Session = Depends(get_current_session),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
    db: AsyncSession = Depends(get_session),  # noqa: B008
) -> AssistantStatusOut:
    gate = QuestionGate(
        db,
        daily_limit=settings.assistant_daily_limit,
        max_chars=settings.assistant_question_max_chars,
    )
    return AssistantStatusOut(
        enabled=settings.assistant_enabled,
        daily_limit=settings.assistant_daily_limit,
        question_max_chars=settings.assistant_question_max_chars,
        remaining_today=await gate.remaining(account_identifier=session.account_identifier),
    )
