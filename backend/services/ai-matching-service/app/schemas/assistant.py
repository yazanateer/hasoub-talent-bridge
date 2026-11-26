"""Response shapes of the Assistant routes (ai-help-assistant design)."""

from pydantic import BaseModel, ConfigDict


class AssistantStatusOut(BaseModel):
    """What the Frontend needs before showing the Assistant (5.2, 5.4, 5.5)."""

    model_config = ConfigDict(frozen=True)

    enabled: bool
    daily_limit: int
    question_max_chars: int
    remaining_today: int
