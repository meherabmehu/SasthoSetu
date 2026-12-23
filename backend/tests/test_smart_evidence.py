# -*- coding: utf-8 -*-
"""Age, temperature, duration and answers all count toward the likely cause."""
import os
import unittest
from datetime import datetime, timezone

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("SECRET_KEY", "test-secret-key-at-least-32-characters-long")

from app.ai.differential import apply_temperature, condition_chances, likely_causes  # noqa: E402
from app.ai.extraction import extract  # noqa: E402

# A month without seasonal adjustments for the conditions compared here.
NOW = datetime(2026, 5, 15, tzinfo=timezone.utc)


def _top(symptoms, **kwargs):
    return condition_chances(symptoms, now=NOW, **kwargs)[0]["condition"]


def _chance(symptoms, condition, **kwargs):
    return next(item["chance"] for item in condition_chances(symptoms, now=NOW, **kwargs)
                if item["condition"] == condition)


class TemperatureTests(unittest.TestCase):
    def test_a_measured_fever_counts_as_fever(self):
        result = extract("matha betha")
        apply_temperature(result, 38.6)
        self.assertIn("fever", result.symptoms)
        self.assertNotIn("high_fever", result.symptoms)

    def test_a_high_reading_counts_as_high_fever(self):
        # Above 102 °F, the line the temperature question also uses.
        for reading in (39.0, 39.6):
            result = extract("matha betha")
            apply_temperature(result, reading)
            self.assertIn("high_fever", result.symptoms, reading)

    def test_a_normal_reading_rules_out_fever_unless_the_patient_said_so(self):
        quiet = extract("pet betha")
        apply_temperature(quiet, 36.8)
        self.assertIn("fever", quiet.negated_symptoms)
        stated = extract("jor")
        apply_temperature(stated, 36.8)
        self.assertIn("fever", stated.symptoms)

    def test_one_moderate_reading_does_not_deny_a_high_fever(self):
        # A fever that comes and goes may have been higher earlier.
        result = extract("jor")
        apply_temperature(result, 38.5)
        self.assertNotIn("high_fever", result.symptoms)
        self.assertNotIn("high_fever", result.negated_symptoms)

    def test_no_reading_changes_nothing(self):
        result = extract("pet betha")
        apply_temperature(result, None)
        self.assertEqual(["abdominal_pain"], result.symptoms)


class ChanceTests(unittest.TestCase):
    BELLY = ["abdominal_pain", "vomiting", "fever"]

    def test_lower_right_pain_points_to_appendicitis(self):
        self.assertEqual("appendicitis", _top(self.BELLY, age=22, answers={"hx:abdomen:site": "lower_right"}))
        self.assertNotEqual("appendicitis", _top(self.BELLY, age=22, answers={"hx:abdomen:site": "upper",
                                                                            "hx:abdomen:pattern": "cramping"}))

    def test_age_moves_a_heart_cause(self):
        young = _chance(["chest_pain", "shortness_of_breath"], "acute_coronary_syndrome", age=22)
        older = _chance(["chest_pain", "shortness_of_breath"], "acute_coronary_syndrome", age=65)
        self.assertGreater(older, young * 2)

    def test_how_long_separates_typhoid_from_dengue(self):
        fever = ["fever", "headache", "body_ache"]
        self.assertEqual("typhoid", _top(fever, duration_days=9, answers={"hx:fever:pattern": "constant"}))
        self.assertEqual("dengue", _top(fever + ["eye_pain"], duration_days=2))

    def test_a_no_to_a_strong_feature_counts(self):
        cough = ["cough", "fever"]
        before = _chance(cough, "influenza", age=70)
        after = _chance(cough, "influenza", age=70, negated=["body_ache", "runny_nose", "sore_throat"])
        self.assertLess(after, before * 0.7)

    def test_a_cause_that_explains_nothing_of_the_main_complaint_falls_away(self):
        chances = condition_chances(["chest_pain", "fever", "cough"], now=NOW, age=24)
        top = [item["condition"] for item in chances[:4]]
        self.assertNotIn("urinary_tract_infection", top)
        self.assertEqual("pneumonia", _top(["chest_pain", "fever", "cough"], age=24,
                                           answers={"hx:chest:character": "sharp"}))

    def test_a_cause_must_explain_the_chest_pain(self):
        chances = condition_chances(["chest_pain", "fever"], now=NOW, age=24, temperature_c=38.4)
        self.assertIn(chances[0]["condition"], {"pneumonia", "acute_coronary_syndrome"}, chances[:3])

    def test_a_cause_must_explain_the_belly_pain(self):
        chances = condition_chances(["abdominal_pain", "fever"], now=NOW, age=22, temperature_c=38.6,
                                    duration_days=2)
        top = {item["condition"] for item in chances[:3]}
        self.assertNotIn("influenza", top, chances[:4])

    def test_an_untypical_answer_counts_against_a_cause(self):
        # Appendicitis pain settles low on the right; pain up high is less like it.
        unknown = _chance(["abdominal_pain", "fever"], "appendicitis", age=22, temperature_c=38.6)
        upper = _chance(["abdominal_pain", "fever"], "appendicitis", age=22, temperature_c=38.6,
                        answers={"hx:abdomen:site": "upper"})
        self.assertLess(upper, unknown)

    def test_a_lone_match_is_not_certain(self):
        # Itching matches one condition in the list; it may well be something else.
        chances = condition_chances(["itching"], now=NOW, age=30)
        self.assertLess(chances[0]["chance"], 0.9)

    def test_chances_add_up_and_carry_reasons(self):
        chances = condition_chances(self.BELLY, now=NOW, age=22, temperature_c=38.6,
                                    answers={"hx:abdomen:site": "lower_right"})
        self.assertLess(sum(item["chance"] for item in chances), 1.0)
        self.assertGreater(sum(item["chance"] for item in chances), 0.9)
        reasons = " ".join(reason["en"] for reason in chances[0]["reasons"]).lower()
        self.assertIn("lower right", reasons)
        self.assertIn("38.6", reasons)
        self.assertTrue(all(reason["bn"] for reason in chances[0]["reasons"]))


class LikelyCauseTests(unittest.TestCase):
    def test_one_everyday_symptom_names_no_cause(self):
        self.assertEqual([], likely_causes(condition_chances(["abdominal_pain"], now=NOW)))

    def test_at_most_three_rounded_causes_worth_showing(self):
        causes = likely_causes(condition_chances(
            ["abdominal_pain", "vomiting", "fever"], now=NOW, age=22,
            answers={"hx:abdomen:site": "lower_right", "hx:abdomen:pattern": "constant"},
        ))
        self.assertEqual("appendicitis", causes[0]["condition"])
        self.assertLessEqual(len(causes), 3)
        for cause in causes:
            self.assertGreaterEqual(cause["chance"], 0.10)
            self.assertAlmostEqual(0, (cause["chance"] * 100) % 5, places=6)
            self.assertTrue(cause["name_bn"] and cause["name_en"])


if __name__ == "__main__":
    unittest.main()
