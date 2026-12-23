# -*- coding: utf-8 -*-
"""The interview asks few questions, chosen from everything the patient gave."""
import os
import unittest
from datetime import datetime, timezone

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("SECRET_KEY", "test-secret-key-at-least-32-characters-long")

from app.ai.follow_up import next_questions  # noqa: E402
from app.ai.smart_questions import MAX_SERIOUS_QUESTIONS, MAX_SMART_QUESTIONS  # noqa: E402

NOW = datetime(2026, 5, 15, tzinfo=timezone.utc)
SAFETY = 112


def _walk(note, profile=None, *, age=None, temperature=None):
    """Answer until the interview ends. Returns [(id, priority)], final state."""
    profile = profile or {}
    answers, asked, careful = {}, [], False
    for _ in range(20):
        state = next_questions(note, answers=answers, age_years=age, temperature_c=temperature,
                               use_learned=False, now=NOW)
        careful = careful or state["progress"].get("careful", False)
        if not state["questions"]:
            state["careful_seen"] = careful
            return asked, state
        question = state["questions"][0]
        asked.append((question["id"], question["priority"], question["urgency_check"]))
        values = [option["value"] for option in question["options"]]
        default = "no" if "no" in values else "unknown"
        if question["kind"] in {"number", "duration"}:
            default = {"age": "30"}.get(question["id"], "2")
        answers[question["id"]] = profile.get(question["id"], default)
    raise AssertionError(f"interview did not end: {asked}")


def _ids(asked):
    return [item[0] for item in asked]


def _smart(asked):
    """The questions asked only to find the cause: not danger or urgency checks."""
    return [key for key, priority, urgency in asked if priority < SAFETY and not urgency]


class SmartQuestionTests(unittest.TestCase):
    def test_a_given_temperature_is_never_asked_about(self):
        for reading in (39.5, 38.5):
            asked, _ = _walk("jor", age=30, temperature=reading)
            for key in ("hx:fever:measured", "symptom:fever", "symptom:high_fever"):
                self.assertNotIn(key, _ids(asked), reading)

    def test_the_questions_follow_age_and_temperature(self):
        adult, _ = _walk("pet betha", age=30)
        child, _ = _walk("pet betha", age=4, temperature=38.8)
        self.assertNotEqual(_ids(adult), _ids(child))

    def test_never_more_than_five_cause_questions_unless_a_serious_cause_is_suspected(self):
        for note, age, temperature in (
            ("pet betha", 30, None), ("matha betha", 45, None), ("jor", 30, 39.0),
            ("kashi", 60, None), ("chest tightness", 55, None), ("matha ghorano", 70, None),
            ("gaye betha", 25, None), ("dant betha", 30, None),
        ):
            asked, final = _walk(note, age=age, temperature=temperature)
            cap = MAX_SERIOUS_QUESTIONS if final["careful_seen"] else MAX_SMART_QUESTIONS
            self.assertLessEqual(len(_smart(asked)), cap, (note, asked))

    def test_far_fewer_questions_than_the_old_interview(self):
        counts = [len(_walk(note, age=30)[0]) for note in ("jor", "pet betha", "matha betha", "kashi")]
        # The old interview asked 8, 9, 10 and 8 of these; urgency checks are
        # always asked now, so the bar is the old median less a question or more.
        self.assertLessEqual(sorted(counts)[len(counts) // 2], 7, counts)

    def test_danger_checks_still_come_first(self):
        asked, _ = _walk("chest tightness", age=55)
        self.assertGreaterEqual(asked[0][1], SAFETY)

    def test_kidney_infection_check_is_kept(self):
        asked, state = _walk("burning urination", {"hx:urine:flank": "yes"}, age=30, temperature=38.6)
        self.assertIn("hx:urine:flank", _ids(asked))

    def test_blood_in_urine_leads_to_the_kidney_infection_check(self):
        profile = {"symptom:burning_urination": "yes", "symptom:fever": "yes", "hx:urine:flank": "yes"}
        asked, _ = _walk("blood in urine", profile, age=30)
        self.assertIn("hx:urine:flank", _ids(asked))

    def test_the_cap_never_cuts_an_urgency_check(self):
        # A woman of unknown age: age, sex and pregnancy come first, then the
        # urinary checks; the side-pain question must still be asked.
        profile = {"sex": "female", "pregnant": "no", "symptom:burning_urination": "yes", "symptom:fever": "yes"}
        asked, final = _walk("blood in urine", profile)
        self.assertIn("hx:urine:flank", _ids(asked))
        self.assertGreaterEqual(final["progress"]["cap"], final["progress"]["asked"])

    def test_every_urgency_check_is_listed(self):
        from app.ai.smart_questions import URGENCY_CHECK_IDS, urgency_question

        everything = {"burning_urination", "blood_in_urine", "fever", "cough", "chest_pain", "sore_throat",
                      "eye_pain", "rash", "itching", "dizziness", "fatigue"}
        asked, answers = set(), {}
        for _ in range(30):
            key = urgency_question(everything, set(), answers, basics=["age", "sex", "pregnant"],
                                   duration_known=False, level=0)
            if key is None:
                break
            asked.add(key)
            answers[key] = "no"
        self.assertTrue(asked)
        self.assertLessEqual(asked, URGENCY_CHECK_IDS)
        no_urine = urgency_question({"blood_in_urine"}, set(), {}, basics=[], duration_known=True, level=3)
        self.assertIn(no_urine, URGENCY_CHECK_IDS)

    def test_itching_asks_about_sores_in_the_mouth_or_eyes(self):
        asked, _ = _walk("chulkani", {"hx:skin:mucosa": "yes"}, age=30)
        self.assertIn("hx:skin:mucosa", _ids(asked))

    def test_a_cough_asks_how_long_for_the_tb_check(self):
        asked, _ = _walk("kashi", age=40)
        self.assertIn("duration", _ids(asked))

    def test_it_stops_once_the_cause_is_clear(self):
        asked, state = _walk("gola betha", {"hx:throat:white_patches": "yes"}, age=9, temperature=38.5)
        self.assertLess(len(_smart(asked)), MAX_SMART_QUESTIONS, asked)
        self.assertEqual("ready", state["status"])

    def test_the_belly_pain_site_is_asked_and_decides(self):
        from app.ai.differential import condition_chances

        profile = {"hx:abdomen:site": "lower_right", "hx:abdomen:pattern": "constant", "symptom:vomiting": "yes"}
        asked, _ = _walk("pet betha", profile, age=22, temperature=38.6)
        self.assertIn("hx:abdomen:site", _ids(asked))
        answers = {key: profile.get(key, "no") for key in _ids(asked)}
        chances = condition_chances(["abdominal_pain", "fever", "vomiting"], now=NOW, age=22,
                                    temperature_c=38.6, answers=answers)
        self.assertEqual("appendicitis", chances[0]["condition"])

    def test_chest_pain_with_cough_and_fever_asks_what_the_pain_is_like(self):
        asked, _ = _walk("buke betha ar kashi", {"hx:chest:character": "sharp"}, age=24, temperature=38.4)
        self.assertIn("hx:chest:character", _ids(asked))

    def test_the_chooser_expects_what_the_scoring_will_do(self):
        from app.ai.differential import condition_chances
        from app.ai.smart_questions import expected_chances

        chances = condition_chances(["fever", "headache"], now=NOW, age=30, temperature_c=39.2)
        predicted = expected_chances("hx:fever:chills", chances)["yes"]
        actual = condition_chances(["fever", "headache"], now=NOW, age=30, temperature_c=39.2,
                                   answers={"hx:fever:chills": "yes"})
        top = {item["condition"]: item["chance"] for item in actual[:6]}
        total = sum(top.values())
        for condition, chance in predicted.items():
            self.assertAlmostEqual(top[condition] / total, chance, places=2, msg=condition)

    def test_no_question_is_expected_to_add_confusion(self):
        from app.ai.differential import condition_chances
        from app.ai.smart_questions import _candidates, information_gain

        for symptoms, kwargs in (
            (["fever", "high_fever", "headache"], {"age": 30, "temperature_c": 39.2}),
            (["abdominal_pain", "fever"], {"age": 22, "temperature_c": 38.6}),
            (["chest_pain", "cough", "fever"], {"age": 24}),
            (["diarrhea"], {"age": 35}),
        ):
            chances = condition_chances(symptoms, now=NOW, **kwargs)
            for key in _candidates(chances, set(symptoms), {}, duration_known=False):
                self.assertGreaterEqual(information_gain(key, chances), -1e-9, (symptoms, key))

    def test_an_unclear_note_still_asks_for_the_main_symptom(self):
        state = next_questions("ami bhalo nei", use_learned=False, now=NOW)
        self.assertEqual("clarify_symptom", state["questions"][0]["id"])

    def test_progress_counts_against_five(self):
        state = next_questions("pet betha", age_years=30, use_learned=False, now=NOW,
                               answers={"sudden_severe_abdominal_pain": "no"})
        self.assertEqual(MAX_SMART_QUESTIONS, state["progress"]["cap"])


class SmartReportTests(unittest.TestCase):
    """The committed vignette report meets its targets (CI regenerates it)."""

    def setUp(self):
        import json
        from pathlib import Path

        path = Path(__file__).resolve().parents[1] / "app" / "modules" / "docs" / "smart_question_evaluation.json"
        self.report = json.loads(path.read_text(encoding="utf-8"))

    def test_safety_holds_on_every_vignette(self):
        for key in ("danger_first_rate", "emergency_caught_rate", "never_lowered_rate", "repeat_free_rate"):
            self.assertEqual(1.0, self.report[key], key)

    def test_few_questions(self):
        self.assertLessEqual(self.report["median_smart_questions"], MAX_SMART_QUESTIONS)
        # Only while the answers point to a serious illness may it go past five.
        self.assertLessEqual(self.report["max_smart_questions"], MAX_SERIOUS_QUESTIONS)

    def test_the_questions_find_the_cause_better_than_the_note_alone(self):
        accuracy = self.report["accuracy"]
        self.assertGreater(accuracy["top1_after_questions"], accuracy["top1_note_only"])
        self.assertGreaterEqual(accuracy["top3_after_questions"], accuracy["top3_note_only"])
        self.assertGreaterEqual(self.report["vignettes"], 130)


if __name__ == "__main__":
    unittest.main()
