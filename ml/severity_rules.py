# -*- coding: utf-8 -*-
"""The one rule that turns a presentation into a severity band.

Why this exists
---------------
Three generators write triage rows - the clean synthetic corpus, the varied
synthetic corpus, and the real emergency-department rows routed through the
lexicon. Each of them used to carry its own copy of the severity rule, and
the copies disagreed.

The disagreement was not cosmetic. The clean corpus let a "severe" intensity
qualifier push a presentation to level 5, so "weight loss, night sweats and
fatigue, very severe" was labelled **emergency**. The varied corpus reserved
level 5 for presentations that actually trip a safety rule. A model trained on
the mixture saw the same clinical picture labelled both ways, and its
emergency recall collapsed even though the safety layer never failed.

**Level 5 means one thing: the safety layer escalated it.** That is exactly
what the serving path does - ``apply_safety_override`` returns 5 when a
red flag fired and otherwise leaves the model's band alone - so the corpus
label and the served answer agree by construction.

The rule
--------
1. A red flag anywhere in the presentation makes it level 5. Nothing else
   does.
2. Otherwise the band is the highest lexicon acuity among the symptoms.
3. Three or more concurrent symptoms raise it by one band, because several
   mild complaints together are more concerning than any one of them.
4. An intensity qualifier adjusts it: "severe" raises, "mild" lowers.
5. A long duration raises it: two weeks of the same symptom needs review.
6. Extremes of age raise it: an infant or an elderly patient is escalated
   before they deteriorate.
7. The result is clamped to the 1-4 range. Only a red flag reaches 5.

Every generator calls ``severity_for`` so that the corpus and the runtime
cannot drift apart.
"""
from __future__ import annotations

from typing import Iterable, Optional

# The highest band a presentation can reach without a safety rule firing.
MAX_LEVEL_WITHOUT_RED_FLAG = 4


def severity_for(
    symptoms: Iterable[str],
    age: Optional[int] = None,
    qualifier: Optional[str] = None,
    duration_days: Optional[int] = None,
    *,
    symptom_levels: Optional[dict] = None,
    red_flag_check=None,
) -> int:
    """The severity band for a presentation.

    ``symptom_levels`` maps a symptom identifier to its base acuity, and
    ``red_flag_check`` is called with ``(symptoms, age)`` and returns whether
    a safety rule fired. Both are injected so this module stays importable
    without the backend package, which keeps the generators and the runtime
    on one implementation without creating a circular import.
    """
    symptoms = list(symptoms)
    if not symptoms:
        return 1

    if red_flag_check is not None and red_flag_check(symptoms, age):
        return 5

    if symptom_levels is None:
        return 1

    levels = [symptom_levels[name] for name in symptoms if name in symptom_levels]
    if not levels:
        return 1

    level = max(levels)

    # Several concurrent symptoms are more concerning than any one of them.
    if len(symptoms) >= 3 and level < MAX_LEVEL_WITHOUT_RED_FLAG:
        level += 1

    if qualifier == "severe" and level < MAX_LEVEL_WITHOUT_RED_FLAG:
        level += 1
    elif qualifier == "mild" and level > 1:
        level -= 1

    # Persistence matters: a complaint lasting weeks needs review.
    if duration_days is not None:
        if duration_days >= 14 and level < MAX_LEVEL_WITHOUT_RED_FLAG:
            level += 1
        elif duration_days == 0 and level > 1 and qualifier != "severe":
            level -= 1

    # Extremes of age lower the threshold for escalation.
    if age is not None and (age < 5 or age >= 65):
        level = min(MAX_LEVEL_WITHOUT_RED_FLAG, level + 1)

    return max(1, min(MAX_LEVEL_WITHOUT_RED_FLAG, level))


def severity_for_extracted(
    extracted,
    age: Optional[int] = None,
    qualifier: Optional[str] = None,
    duration_days: Optional[int] = None,
    *,
    symptom_levels: dict,
    red_flag_check,
) -> int:
    """Convenience wrapper for an ``ExtractionResult``."""
    return severity_for(
        extracted.symptoms,
        age if age is not None else extracted.age,
        qualifier,
        duration_days if duration_days is not None else extracted.duration_days,
        symptom_levels=symptom_levels,
        red_flag_check=red_flag_check,
    )


__all__ = ["MAX_LEVEL_WITHOUT_RED_FLAG", "severity_for", "severity_for_extracted"]
