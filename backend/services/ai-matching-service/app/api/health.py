from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.db.session import get_session

router = APIRouter()


@router.get("/live")
async def live(settings: Settings = Depends(get_settings)) -> dict[str, str]:  # noqa: B008
    """Alive, with the commit this process runs (infra-baseline 1.1); "local" outside a build."""
    return {"status": "alive", "version": settings.git_sha.strip() or "local"}


@router.get("/ready")
async def ready(session: AsyncSession = Depends(get_session)) -> JSONResponse:  # noqa: B008
    """200 when the database answers, 503 when it does not; the body is for people with curl."""
    try:
        await session.execute(text("SELECT 1"))
    except Exception:
        return JSONResponse(
            {"status": "unavailable"}, status_code=status.HTTP_503_SERVICE_UNAVAILABLE
        )
    return JSONResponse({"status": "ok"})
