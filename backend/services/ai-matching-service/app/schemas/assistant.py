"""Response shapes of the Assistant routes (ai-help-assistant design)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class AssistantStatusOut(BaseModel):
    """What the Frontend needs before showing the Assistant (5.2, 5.4, 5.5)."""

    model_config = ConfigDict(frozen=True)

    enabled: bool
    daily_limit: int
    question_max_chars: int
    remaining_today: int


class QuestionIn(BaseModel):
    """A Question. Its length limit is the gate's, so it can answer with its own code."""

    model_config = ConfigDict(extra="forbid")

    # A hard ceiling far above any configured limit, so a huge body is refused early.
    question: str = Field(max_length=20_000)
    language: Literal["en", "ar", "he"] = "en"


class SourceLinkOut(BaseModel):
    """A link under an Answer: the Frontend translates ``label_key`` with ``label_args``."""

    label_key: str
    label_args: dict[str, str]
    path: str


class AnswerOut(BaseModel):
    text: str
    sources: list[SourceLinkOut]
    # False when the Answer is the "don't know" or refusal text (3.2, 2.8).
    grounded: bool
    remaining_today: int
