from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_session
from app.services.erasure import ArtifactErasureService
from app.services.parsing import ParseJobService
from app.services.queue import JobQueue


def get_queue(request: Request) -> JobQueue:
    queue: JobQueue = request.app.state.queue
    return queue


def get_parse_job_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    queue: JobQueue = Depends(get_queue),  # noqa: B008
) -> ParseJobService:
    return ParseJobService(db, queue)


def get_artifact_erasure_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
) -> ArtifactErasureService:
    return ArtifactErasureService(db)
