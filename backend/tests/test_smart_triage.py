# -*- coding: utf-8 -*-
"""The triage result names the likely causes the whole interview points to."""
import os
import unittest

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("SECRET_KEY", "test-secret-key-at-least-32-characters-long")

from app.modules.symptom_checker.rules import SEVERITY_PRIORITY  # noqa: E402
from app.modules.symptom_checker.service import triage_symptoms  # noqa: E402
from app.schemas.triage import TriageRequest  # noqa: E402

APPENDIX = {"hx:abdomen:site": "lower_right", "hx:abdomen:pattern": "constant", "duration": "1"}


def _triage(note, answers=None, **kwargs):
    return triage_symptoms(TriageRequest(symptoms=note, answers=answers or {}, **kwargs), use_llm=False)


class LikelyCauseResultTests(unittest.TestCase):
    def test_lower_right_pain_with_fever_names_appendicitis(self):
        result = _triage("pet betha ar bomi", APPENDIX, age_years=22, temperature_c=38.6)
        first = result.likely_causes[0]
        self.assertEqual("appendicitis", first["condition"])
        self.assertGreaterEqual(first["chance"], 0.5)
        self.assertTrue(first["name_bn"])
        reasons = " ".join(reason["en"] for reason in first["reasons"]).lower()
        self.assertIn("lower right", reasons)
        self.assertIn("38.6", reasons)

    def test_the_headline_agrees_with_the_most_likely_cause(self):
        result = _triage("pet betha ar bomi", APPENDIX, age_years=22, temperature_c=38.6)
        self.assertIn("ppendic", result.possible_condition)

    def test_the_same_note_with_other_answers_names_another_cause(self):
        answers = {"hx:abdomen:site": "upper", "symptom:heartburn": "yes", "duration": "30"}
        result = _triage("pet betha", answers, age_years=45)
        self.assertNotEqual("appendicitis", result.likely_causes[0]["condition"])

    def test_thin_evidence_names_no_cause(self):
        self.assertEqual([], _triage("kashi").likely_causes)

    def test_an_emergency_names_no_cause(self):
        result = _triage("buke betha ar shash nite kosto")
        self.assertEqual("EMERGENCY", result.triage_level.value)
        self.assertEqual([], result.likely_causes)

    def test_answers_and_temperature_never_lower_the_urgency(self):
        for note, answers, kwargs in (
            ("pet betha ar bomi", APPENDIX, {"age_years": 22, "temperature_c": 38.6}),
            ("jor", {"duration": "8"}, {"age_years": 25, "temperature_c": 39.0}),
            ("kashi ar jor", {"hx:cough:sputum": "phlegm"}, {"age_years": 70, "temperature_c": 38.9}),
            ("prosrabe jala", {"sex": "female"}, {"age_years": 28}),
        ):
            before = _triage(note).triage_level.value
            after = _triage(note, answers, **kwargs).triage_level.value
            self.assertGreaterEqual(SEVERITY_PRIORITY[after], SEVERITY_PRIORITY[before], note)


if __name__ == "__main__":
    unittest.main()
