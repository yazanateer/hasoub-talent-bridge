"""The Assistant's routes (ai-help-assistant design, "Backend API").

Any signed-in Role may ask. The status route never calls a model (5.1). The
Question route answers from data the Asker may already see, read with the
Asker's own token. Its body is never logged: request validation errors name
the field only, through the shared error envelope (6.4).
"""

from fastapi import APIRouter, Depends, Request
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import bearer, get_current_session, get_matching_peers
from app.core.config import Settings, get_settings
from app.db.session import get_session
from app.schemas.assistant import AnswerOut, AssistantStatusOut, QuestionIn, SourceLinkOut
from app.services.assistant.gate import QuestionGate
from app.services.assistant.help import HelpLibrary
from app.services.assistant.service import AssistantService
from app.services.errors import AuthenticationRequired
from app.services.session import Session
from app.wiring import AssistantSources, MatchingPeers, assistant_context

router = APIRouter(prefix="/assistant", tags=["assistant"])


def get_question_gate(
    settings: Settings = Depends(get_settings),  # noqa: B008
    db: AsyncSession = Depends(get_session),  # noqa: B008
) -> QuestionGate:
    return QuestionGate(
        db,
        daily_limit=settings.assistant_daily_limit,
        max_chars=settings.assistant_question_max_chars,
    )


def get_assistant_sources(request: Request) -> AssistantSources:
    sources: AssistantSources = request.app.state.assistant_sources
    return sources


def get_assistant_service(
    settings: Settings = Depends(get_settings),  # noqa: B008
    db: AsyncSession = Depends(get_session),  # noqa: B008
    gate: QuestionGate = Depends(get_question_gate),  # noqa: B008
    peers: MatchingPeers = Depends(get_matching_peers),  # noqa: B008
    sources: AssistantSources = Depends(get_assistant_sources),  # noqa: B008
) -> AssistantService:
    return AssistantService(
        enabled=settings.assistant_enabled,
        gate=gate,
        model=peers.model,
        context=assistant_context(db, peers, sources),
        help_library=HelpLibrary(),
        model_timeout_seconds=settings.assistant_model_timeout_seconds,
    )


@router.get("/status", response_model=AssistantStatusOut)
async def assistant_status(
    session: Session = Depends(get_current_session),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
    gate: QuestionGate = Depends(get_question_gate),  # noqa: B008
) -> AssistantStatusOut:
    return AssistantStatusOut(
        enabled=settings.assistant_enabled,
        daily_limit=settings.assistant_daily_limit,
        question_max_chars=settings.assistant_question_max_chars,
        remaining_today=await gate.remaining(account_identifier=session.account_identifier),
    )


@router.post("/questions", response_model=AnswerOut)
async def ask_question(
    body: QuestionIn,
    session: Session = Depends(get_current_session),  # noqa: B008
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),  # noqa: B008
    service: AssistantService = Depends(get_assistant_service),  # noqa: B008
) -> AnswerOut:
    # get_current_session has already refused a request without a token.
    if credentials is None:
        raise AuthenticationRequired()
    answer = await service.ask(
        session=session,
        token=credentials.credentials,
        question=body.question,
        language=body.language,
    )
    return AnswerOut(
        text=answer.text,
        sources=[
            SourceLinkOut(label_key=link.label_key, label_args=link.label_args, path=link.path)
            for link in answer.sources
        ],
        grounded=answer.grounded,
        remaining_today=answer.remaining_today,
    )
