from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from .triage import InterviewAnswers, to_celsius


class FollowUpRequest(BaseModel):
    symptoms: str = Field(default="", max_length=4000)
    answers: InterviewAnswers = Field(default_factory=dict)
    age_years: int | None = Field(default=None, ge=0, le=120)
    temperature_c: float | None = None
    observed_symptoms: list[str] = Field(default_factory=list, max_length=100)
    modality: Literal["text", "voice", "image", "record", "form"] = "text"
    image_kind: Literal["skin", "xray", "eye", "oral"] | None = None
    language: Literal["auto", "bn", "en"] = "auto"
    limit: int = Field(default=1, ge=1, le=8)
    # The web interview asks a page of questions at a time; the rural
    # channels and older clients ask one.
    grouped: bool = False

    @field_validator("temperature_c", mode="before")
    @classmethod
    def accept_fahrenheit(cls, value):
        return to_celsius(value)

    @model_validator(mode="after")
    def require_presentation(self):
        if self.symptoms.strip() or self.observed_symptoms or (
            self.modality == "image" and self.image_kind
        ):
            return self
        raise ValueError("Supply a symptom description, observed symptoms, or an image screening type")

    def question_arguments(self):
        return self.model_dump(exclude={"symptoms", "language", "grouped"})

    def ask(self):
        from app.ai.follow_up import next_question_page, next_questions

        engine = next_question_page if self.grouped else next_questions
        return engine(self.symptoms, **self.question_arguments())
