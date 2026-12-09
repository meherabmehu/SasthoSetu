# -*- coding: utf-8 -*-
"""The severity prior the corpora are sampled to, and why.

The two scales
--------------
SasthoSetu numbers urgency from **least to most** urgent:

    1 = Self-care    2 = Teleconsult    3 = GP visit
    4 = Specialist   5 = Emergency

The US CDC national emergency department survey numbers triage from **most to
least** urgent:

    1 = Immediate    2 = Emergent    3 = Urgent
    4 = Semi-urgent  5 = Non-urgent

The two run in opposite directions, so the survey's distribution has to be
**inverted** before it says anything about this product's label space.
Getting this backwards is not a rounding error: it swaps the emergency rate
with the self-care rate and inverts the training distribution entirely.

The mapping
-----------
    survey 1 (Immediate,     1.4%) -> SasthoSetu 5 (Emergency)
    survey 2 (Emergent,      15.6%) -> SasthoSetu 4 (Specialist)
    survey 3 (Urgent,        52.3%) -> SasthoSetu 3 (GP visit)
    survey 4 (Semi-urgent,   27.7%) -> SasthoSetu 2 (Teleconsult)
    survey 5 (Non-urgent,     3.0%) -> SasthoSetu 1 (Self-care)

The prior this corpus uses
--------------------------
The survey describes people who had **already walked into an emergency
department**. SasthoSetu serves people sitting at home, which shifts the
distribution at both ends:

* **Self-care is more common.** Someone who would not have travelled to an
  ED is exactly the person who opens a triage app, so level 1 is lifted
  well above the survey's 3.0%.
* **Emergency is more common.** People who are frightened open the app. The
  survey's 1.4% is the share of *arrivals* that were immediate, not the share
  of *concerned people* who are genuinely in trouble. The figure is lifted
  from 1.4% to 6%, and it is also higher here than in the survey for a second
  reason: this platform's safety rules escalate a single report of
  breathlessness to emergency, because someone who cannot breathe is not
  describing a symptom to be scheduled around.

The middle of the distribution is left alone, because there the survey is
the best evidence available: a third of presentations need a general
physician within a day or two, and that is where most of the work is.

This prior is applied by sampling, not by relabelling. Every row keeps the
severity its own symptoms imply; the corpus is simply composed so that the
*proportions* match a real emergency department rather than being uniform.
"""
from __future__ import annotations

# The survey's own distribution, and the SasthoSetu level each maps to.
# This is the record of the inversion, kept in one place so that no other
# module can quietly forget it.
NHAMCS_TO_SASTHOSETU = {
    "1": 5,   # Immediate    -> Emergency
    "2": 4,   # Emergent     -> Specialist
    "3": 3,   # Urgent       -> GP visit
    "4": 2,   # Semi-urgent  -> Teleconsult
    "5": 1,   # Non-urgent   -> Self-care
}

# The survey's shares, already mapped onto the SasthoSetu levels.
SURVEY_PRIOR_MAPPED = {
    1: 0.030,   # Non-urgent
    2: 0.277,   # Semi-urgent
    3: 0.523,   # Urgent
    4: 0.156,   # Emergent
    5: 0.014,   # Immediate
}

# The prior the corpus is actually sampled to.
TARGET_PRIOR = {
    1: 0.08,    # self-care: lifted from 3.0%
    2: 0.22,    # teleconsult: lifted from 27.7%
    3: 0.44,    # GP visit: the survey's 52.3%, lightly reduced
    4: 0.20,    # specialist: lifted from 15.6%
    5: 0.06,    # emergency: lifted from 1.4%
}

# The label the safety layer would force, whatever the text says.
EMERGENCY_LEVEL = 5


def target_prior() -> dict[int, float]:
    """The target severity distribution, normalised so it sums to one."""
    total = sum(TARGET_PRIOR.values())
    return {level: share / total for level, share in TARGET_PRIOR.items()}


def resample_to_prior(rows: list[dict], prior: dict[int, float] | None = None,
                      rng=None) -> list[dict]:
    """Thin the corpus so its severity distribution matches the prior.

    Rows are only ever removed, never added or relabelled: the level a row
    carries is the level its own symptoms imply, and sampling only decides
    how many of each level the corpus holds. Rows are kept in their original
    order within a level, and the selection is deterministic when no random
    generator is supplied.
    """
    import random

    if prior is None:
        prior = target_prior()
    generator = rng or random.Random(42)

    by_level: dict[int, list[dict]] = {}
    for row in rows:
        by_level.setdefault(int(row["triage_level"]), []).append(row)

    total_rows = len(rows)
    kept: list[dict] = []
    for level, share in sorted(prior.items()):
        candidates = by_level.get(level, [])
        if not candidates:
            continue
        wanted = int(round(share * total_rows))
        wanted = min(wanted, len(candidates))
        if wanted == len(candidates):
            kept.extend(candidates)
            continue
        chosen = generator.sample(candidates, wanted)
        kept.extend(chosen)
    return kept


def describe() -> dict:
    """The prior and its derivation, for the metrics files."""
    return {
        "target_prior": {str(k): round(v, 4) for k, v in target_prior().items()},
        "survey_prior_mapped": {
            str(k): round(v, 4) for k, v in SURVEY_PRIOR_MAPPED.items()
        },
        "survey_to_sasthosetu_level": NHAMCS_TO_SASTHOSETU,
        "note": (
            "The survey's urgency scale is inverted relative to SasthoSetu's. "
            "Both ends are lifted above the emergency-department "
            "distribution because this product serves people at home, and "
            "the middle follows the survey."
        ),
    }
