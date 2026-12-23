"""The question type shared by the interview engine and the history templates."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Question:
    id: str
    text_en: str
    text_bn: str
    kind: str = "single_choice"
    options: tuple[dict[str, str], ...] = ()
    priority: int = 50
    trigger: tuple[str, ...] = ()
    disease_tags: tuple[str, ...] = ()
    learned_ranked: bool = False
    # Asked because its answer could raise the urgency level; never cut by the cap.
    urgency: bool = False


YES_NO = (
    {"value": "yes", "label_en": "Yes", "label_bn": "হ্যাঁ"},
    {"value": "no", "label_en": "No", "label_bn": "না"},
    {"value": "unknown", "label_en": "Not sure", "label_bn": "নিশ্চিত নই"},
)
