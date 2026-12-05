"""Normalization for job-service (external-job-feed 10.2, 10.7, 20.6, 22.3).

``POST /internal/v1/jobs/normalize``: service-to-service only, versioned in its
path, guarded by ``require_job_normalization_key``. Production ingress must not
route ``/internal/*`` publicly. The endpoint stores nothing, publishes nothing and
reads no Source configuration (10.8, 10.9).
"""

from fastapi import APIRouter, Depends, Request

from app.api.deps import require_job_normalization_key
from app.schemas.job_normalization import NormalizedJobOut, NormalizeJobIn
from app.services.job_normalization import normalize_job
from app.services.model_client import ModelClient

router = APIRouter(
    prefix="/internal/v1/jobs",
    tags=["internal"],
    dependencies=[Depends(require_job_normalization_key)],
)


def get_model_client(request: Request) -> ModelClient:
    model: ModelClient = request.app.state.model_client
    return model


@router.post("/normalize", response_model=NormalizedJobOut)
async def normalize(
    body: NormalizeJobIn,
    model: ModelClient = Depends(get_model_client),  # noqa: B008
) -> NormalizedJobOut:
    return await normalize_job(model, body)
