from typing import Any, Literal

from pydantic import BaseModel, Field


class FollowUpRequest(BaseModel):
    symptoms: str = Field(min_length=1, max_length=4000)
    answers: dict[str, Any] = Field(default_factory=dict)
    observed_symptoms: list[str] = Field(default_factory=list, max_length=100)
    modality: Literal["text", "voice", "image", "record", "form"] = "text"
    language: Literal["auto", "bn", "en"] = "auto"
    limit: int = Field(default=5, ge=1, le=8)
