from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Minimum characters of directly extracted text before OCR_Fallback is skipped,
# applied when OCR_SUFFICIENCY_THRESHOLD is absent or invalid
# (cv-upload-and-parsing, Requirement 4.2).
DEFAULT_OCR_SUFFICIENCY_THRESHOLD = 40


def resolve_ocr_sufficiency_threshold(raw: str | None) -> int:
    """Parse OCR_SUFFICIENCY_THRESHOLD; absent, non-numeric or non-positive falls back."""
    try:
        threshold = int(raw) if raw is not None else 0
    except ValueError:
        threshold = 0
    return threshold if threshold > 0 else DEFAULT_OCR_SUFFICIENCY_THRESHOLD


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str
    app_env: str = "dev"
    service_name: str = "ai-matching-service"

    # candidate-service contract consumed by app/clients/candidate.py (status
    # callback and Original_File fetch). Every key has a local default so its
    # absence never blocks local development.
    candidate_service_base_url: str = "http://localhost:8002"
    candidate_client_timeout_seconds: float = Field(default=15.0, gt=0, le=30)
    # Background_Queue_Interface selection; `local` until infra-baseline adds `sqs`.
    queue_kind: str = "local"
    # Model_Client_Interface selection; `stub` until infra-baseline adds `bedrock`.
    model_client_kind: str = "stub"
    # Raw text, read through ``ocr_threshold``.
    ocr_sufficiency_threshold: str | None = None

    @property
    def ocr_threshold(self) -> int:
        return resolve_ocr_sufficiency_threshold(self.ocr_sufficiency_threshold)


@lru_cache
def get_settings() -> Settings:
    return Settings()
