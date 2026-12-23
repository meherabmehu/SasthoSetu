# -*- coding: utf-8 -*-
"""The smart interview never ends at a lower urgency than the interview it replaced.

Each case is a patient and their answers. The interview is walked with those
answers, then triaged; the level must reach what the previous interview
(commit 0e5252a) reached for the same patient. The cases are the ones the
final review found the smart interview missing.
"""
import os
import unittest
from datetime import datetime, timezone

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("SECRET_KEY", "test-secret-key-at-least-32-characters-long")

from app.ai.follow_up import next_questions  # noqa: E402
from app.modules.symptom_checker.rules import SEVERITY_PRIORITY  # noqa: E402
from app.modules.symptom_checker.service import triage_symptoms  # noqa: E402
from app.schemas.triage import TriageRequest  # noqa: E402

NOW = datetime(2026, 7, 1, tzinfo=timezone.utc)


def _walk(note, policy, **kwargs):
    """Answer with the policy (else no, not sure, 30 years, 3 days) and triage the result."""
    answers, asked = {}, []
    for _ in range(30):
        state = next_questions(note, answers=dict(answers), now=NOW, use_learned=False, **kwargs)
        if not state["questions"]:
            break
        question = state["questions"][0]
        values = [option["value"] for option in question["options"]]
        value = policy.get(question["id"])
        if value is None:
            value = {"age": "30", "duration": "3"}.get(question["id"])
        if value is None:
            value = "no" if "no" in values else ("unknown" if "unknown" in values else "3")
        asked.append(question["id"])
        answers[question["id"]] = value
    else:
        raise AssertionError(f"the interview did not end: {asked}")
    result = triage_symptoms(TriageRequest(symptoms=note, answers=answers, **kwargs), use_llm=False)
    return result, asked


# (note, form fields, answers, the level the previous interview reached)
CASES = [
    ("ami gorbhoboti, matha betha ar jor", {"temperature_c": 38.6}, {"severity": "severe"}, "EMERGENCY"),
    ("matha betha ar jor", {"temperature_c": 38.6},
     {"sex": "female", "pregnant": "yes", "severity": "severe"}, "EMERGENCY"),
    ("ami gorbhoboti, matha betha", {}, {"symptom:blurred_vision": "yes"}, "EMERGENCY"),
    ("ami gorbhoboti, bomi hocche", {}, {"symptom:abdominal_pain": "yes"}, "EMERGENCY"),
    ("jor ar prosrabe jala", {}, {"duration": "5", "dengue_warning_abdomen": "yes"}, "EMERGENCY"),
    ("jor ar gola betha", {}, {"duration": "5", "dengue_warning_abdomen": "yes"}, "EMERGENCY"),
    ("gola betha", {}, {"severity": "moderate", "course": "worse"}, "GP_VISIT"),
    ("kashi", {}, {"severity": "moderate", "course": "worse"}, "GP_VISIT"),
    ("matha betha", {}, {"severity": "moderate", "course": "worse"}, "GP_VISIT"),
    ("patla paykhana", {}, {"severity": "moderate", "course": "worse"}, "GP_VISIT"),
    ("komor betha", {}, {"severity": "moderate", "course": "worse"}, "GP_VISIT"),
    ("7 din dhore kashi", {"age_years": 30},
     {"symptom:night_sweats": "yes", "symptom:weight_loss": "yes"}, "GP_VISIT"),
    ("kashi ar sordi", {"age_years": 30},
     {"duration": "7", "symptom:night_sweats": "yes", "symptom:weight_loss": "yes"}, "GP_VISIT"),
]


class NeverLowerThanBeforeTests(unittest.TestCase):
    def test_each_patient_reaches_the_level_of_the_previous_interview(self):
        for note, fields, policy, expected in CASES:
            with self.subTest(note=note, policy=policy):
                result, asked = _walk(note, policy, **fields)
                self.assertGreaterEqual(
                    SEVERITY_PRIORITY[result.triage_level.value], SEVERITY_PRIORITY[expected], asked,
                )

    def test_the_dengue_check_comes_early_for_a_fever(self):
        for note in ("jor", "jor ar durbol lage", "jor ar matha ghore"):
            with self.subTest(note=note):
                _, asked = _walk(note, {}, age_years=30)
                self.assertIn("dengue_warning_abdomen", asked[:4], asked)

    def test_a_pregnancy_danger_sign_is_asked_as_a_danger_check(self):
        state = next_questions("ami gorbhoboti, matha betha", answers={"headache_rapid_onset": "no"},
                               now=NOW, use_learned=False)
        first = state["questions"][0]
        self.assertGreaterEqual(first["priority"], 112, first["id"])


class TemperatureTests(unittest.TestCase):
    def test_a_measured_temperature_means_fever_is_never_asked(self):
        for temperature in (36.8, 37.6, 37.8, 38.4, 39.2):
            for note in ("kashi", "prosrabe jala", "gola betha", "matha betha", "bomi", "gaye betha",
                         "matha betha ar gaye betha"):
                with self.subTest(note=note, temperature=temperature):
                    _, asked = _walk(note, {}, age_years=30, temperature_c=temperature)
                    self.assertFalse({"symptom:fever", "symptom:high_fever"} & set(asked), asked)

    def test_an_unreadable_note_still_asks_for_the_main_symptom_with_a_temperature(self):
        for temperature in (37.0, 38.5):
            state = next_questions("asdf qwerty", temperature_c=temperature, now=NOW, use_learned=False)
            self.assertEqual("clarify_symptom", state["questions"][0]["id"], temperature)


class LikelyCauseHonestyTests(unittest.TestCase):
    def _triage(self, note, answers=None, **kwargs):
        return triage_symptoms(TriageRequest(symptoms=note, answers=answers or {}, **kwargs), use_llm=False)

    def test_one_everyday_symptom_and_an_age_name_no_cause(self):
        for note, age in (("kaner betha", 6), ("matha betha", 25), ("kashi", 70), ("sordi", 5)):
            with self.subTest(note=note):
                self.assertEqual([], self._triage(note, age_years=age).likely_causes)

    def test_one_symptom_and_a_duration_name_no_cause(self):
        self.assertEqual([], self._triage("3 din dhore kashi").likely_causes)

    def test_a_named_red_flag_cause_is_never_left_at_a_wait_and_see_level(self):
        answers = {"hx:abdomen:site": "lower_right", "hx:abdomen:pattern": "constant", "duration": "1"}
        result = self._triage("pet betha ar bomi", answers, age_years=22, temperature_c=38.3)
        self.assertEqual("appendicitis", result.likely_causes[0]["condition"])
        self.assertGreaterEqual(SEVERITY_PRIORITY[result.triage_level.value], SEVERITY_PRIORITY["GP_VISIT"])
        self.assertTrue(result.urgent_in_person)

    def test_a_likely_serious_illness_means_seeing_a_doctor_in_person(self):
        answers = {"sex": "male", "symptom:diarrhea": "no", "symptom:body_ache": "yes", "symptom:eye_pain": "yes",
                   "hx:fatigue:blood_loss": "no", "dengue_warning_abdomen": "no"}
        result = self._triage("জ্বর, বমি, দুর্বল লাগে", answers, age_years=30)
        self.assertEqual("dengue", result.likely_causes[0]["condition"])
        self.assertGreaterEqual(SEVERITY_PRIORITY[result.triage_level.value], SEVERITY_PRIORITY["GP_VISIT"])
        self.assertTrue(result.needs_doctor)
        # The named cause brings its own advice: the test that confirms it.
        self.assertIn("NS1", result.advice)
        self.assertIn("NS1", result.advice_bn)


if __name__ == "__main__":
    unittest.main()
