# -*- coding: utf-8 -*-
"""Questions fit the patient: their sex and age, their symptoms, and how serious it may be."""
import os
import unittest
from datetime import datetime, timezone

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("SECRET_KEY", "test-secret-key-at-least-32-characters-long")

from app.ai.differential import condition_chances  # noqa: E402
from app.ai.extraction import extract  # noqa: E402
from app.ai.follow_up import apply_interview_answers, next_questions  # noqa: E402
from app.ai.history_taking import TEMPLATES, applies_to_patient  # noqa: E402
from app.ai.smart_questions import (  # noqa: E402
    MAX_SERIOUS_QUESTIONS, MAX_SMART_QUESTIONS, is_serious, serious_in_doubt, settled, smart_question,
)

NOW = datetime(2026, 5, 15, tzinfo=timezone.utc)
SAFETY = 112
WOMEN_ONLY_WORDS_EN = ("period", "pregnan")
WOMEN_ONLY_WORDS_BN = ("মাসিক", "গর্ভ", "ঋতুস্রাব")


def _walk(note, profile=None, *, age=None, temperature=None, default=None):
    """Answer until the interview ends. Returns the questions asked and the final state."""
    profile = profile or {}
    answers, asked, states = {}, [], []
    for _ in range(25):
        state = next_questions(note, answers=answers, age_years=age, temperature_c=temperature,
                               use_learned=False, now=NOW)
        states.append(state)
        if not state["questions"]:
            return asked, state, states
        question = state["questions"][0]
        asked.append(question)
        values = [option["value"] for option in question["options"]]
        if question["id"] in profile:
            value = profile[question["id"]]
        elif question["kind"] in {"number", "duration"}:
            value = {"age": "30"}.get(question["id"], "3")
        elif question["priority"] >= SAFETY:
            value = "no"
        elif default in values:
            value = default
        else:
            value = "no" if "no" in values else "unknown"
        answers[question["id"]] = value
    raise AssertionError(f"interview did not end: {[q['id'] for q in asked]}")


NOTES = [
    "জ্বর, বমি, দুর্বল লাগে",
    "fever, vomiting, weakness",
    "bomi ar pet betha",
    "matha betha ar bomi",
    "durbol lage, matha ghore",
    "pet betha, jor",
    "tolpete betha",
    "klanto lage, khide nai",
]


class SexAndAgeTests(unittest.TestCase):
    def test_women_only_questions_are_only_for_women_of_childbearing_age(self):
        self.assertFalse(applies_to_patient("pregnant", "male", 30))
        self.assertFalse(applies_to_patient("symptom:missed_period", "male", 30))
        self.assertFalse(applies_to_patient("symptom:pregnancy_bleeding", "male", None))
        self.assertTrue(applies_to_patient("pregnant", "female", 30))
        self.assertFalse(applies_to_patient("pregnant", "female", 8))
        self.assertFalse(applies_to_patient("pregnant", "female", 62))
        self.assertTrue(applies_to_patient("hx:fever:chills", "male", 30))

    def test_a_man_is_never_asked_about_periods_or_pregnancy(self):
        for note in NOTES:
            for default in ("no", "yes", "unknown"):
                with self.subTest(note=note, default=default):
                    asked, _, _ = _walk(note, {"sex": "male"}, default=default)
                    for question in asked:
                        self.assertTrue(applies_to_patient(question["id"], "male", 30), question["id"])
                        self.assertFalse(any(w in question["text_en"].lower() for w in WOMEN_ONLY_WORDS_EN),
                                         question["text_en"])
                        self.assertFalse(any(w in question["text_bn"] for w in WOMEN_ONLY_WORDS_BN),
                                         question["text_bn"])

    def test_the_weakness_check_asks_a_man_about_bleeding_not_periods(self):
        asked, _, _ = _walk("fever, vomiting, weakness", {"sex": "male"})
        check = next(q for q in asked if q["id"] == "hx:fatigue:blood_loss")
        self.assertIn("black", check["text_en"].lower())
        self.assertNotIn("period", check["text_en"].lower())
        self.assertNotIn("মাসিক", check["text_bn"])
        # Blood in vomit is an emergency; a yes here only means a doctor today.
        self.assertNotIn("vomit", check["text_en"].lower())
        self.assertNotIn("বমি", check["text_bn"])

    def test_the_weakness_check_still_asks_a_woman_about_heavy_periods(self):
        asked, _, _ = _walk("fever, vomiting, weakness", {"sex": "female", "pregnant": "no"})
        check = next(q for q in asked if q["id"] == "hx:fatigue:blood_loss")
        self.assertIn("period", check["text_en"].lower())

    def test_a_child_is_not_asked_about_pregnancy(self):
        asked, _, _ = _walk("bomi ar pet betha", {"sex": "female"}, age=8)
        self.assertNotIn("pregnant", [q["id"] for q in asked])


class SymptomWordingTests(unittest.TestCase):
    def test_everyday_words_for_weakness_are_understood(self):
        for note in ("জ্বর, বমি, দুর্বল লাগে", "jor, bomi, durbol", "durbol lage", "শরীর খুব দুর্বল"):
            with self.subTest(note=note):
                found = set(extract(note).symptoms)
                self.assertTrue(found & {"weakness", "fatigue"}, found)

    def test_the_users_note_keeps_all_three_symptoms(self):
        found = set(extract("জ্বর, বমি, দুর্বল লাগে").symptoms)
        self.assertTrue({"fever", "vomiting"} <= found, found)
        self.assertIn("weakness", found)


class RelatedQuestionTests(unittest.TestCase):
    def test_the_first_cause_finding_question_is_about_the_given_symptoms(self):
        related = {q.id for name in ("fever", "gut", "fatigue") for q in TEMPLATES[name].questions}
        related |= {"duration"}
        asked, _, _ = _walk("জ্বর, বমি, দুর্বল লাগে", {"sex": "male"})
        smart = [q for q in asked if q["priority"] < SAFETY and q["id"] not in {"age", "sex"}]
        self.assertTrue(smart)
        self.assertIn(smart[0]["id"], related, [q["id"] for q in smart])

    def test_every_question_says_why_it_is_asked(self):
        for note in NOTES[:4]:
            with self.subTest(note=note):
                asked, _, _ = _walk(note, {"sex": "male"})
                for question in asked:
                    self.assertTrue(question.get("reason_en"), question["id"])
                    self.assertTrue(question.get("reason_bn"), question["id"])

    def test_a_cause_finding_question_names_the_patients_symptoms(self):
        asked, _, _ = _walk("জ্বর, বমি, দুর্বল লাগে", {"sex": "male"})
        smart = [q for q in asked if q["priority"] < SAFETY and q["id"] not in {"age", "sex", "duration"}]
        self.assertTrue(smart)
        for question in smart:
            self.assertTrue(any(word in question["reason_bn"] for word in ("জ্বর", "বমি", "দুর্বল")),
                            (question["id"], question["reason_bn"]))


def _chances(*pairs):
    return [{"condition": c, "chance": p} for c, p in pairs]


class SeriousnessTests(unittest.TestCase):
    def test_serious_illnesses_are_marked(self):
        for name in ("dengue", "typhoid", "malaria", "tuberculosis", "appendicitis", "meningitis", "pneumonia"):
            self.assertTrue(is_serious(name), name)
        for name in ("common_cold", "tension_headache", "acute_gastroenteritis", "pharyngitis"):
            self.assertFalse(is_serious(name), name)

    def test_a_serious_cause_still_in_doubt_keeps_the_interview_going(self):
        chances = _chances(("influenza", 0.62), ("dengue", 0.2), ("common_cold", 0.05))
        self.assertTrue(settled(chances))
        self.assertTrue(serious_in_doubt(chances))
        key, _ = smart_question(chances, known={"fever", "headache"}, answers={}, duration_known=True)
        self.assertIsNotNone(key)

    def test_a_confirmed_serious_cause_ends_the_interview(self):
        chances = _chances(("dengue", 0.72), ("influenza", 0.1), ("chikungunya", 0.05))
        self.assertFalse(serious_in_doubt(chances))
        key, _ = smart_question(chances, known={"fever", "headache"}, answers={}, duration_known=True)
        self.assertIsNone(key)

    def test_a_mild_illness_alone_is_not_in_doubt(self):
        self.assertFalse(serious_in_doubt(_chances(("common_cold", 0.5), ("pharyngitis", 0.3))))

    # The patient's own case: fever, vomiting, weakness, then answers that
    # point to dengue.
    DENGUE_ANSWERS = {"sex": "male", "symptom:diarrhea": "no", "symptom:body_ache": "yes",
                      "symptom:eye_pain": "yes", "hx:fatigue:blood_loss": "no"}

    def test_answers_pointing_to_a_serious_illness_get_more_questions(self):
        asked, _, states = _walk("জ্বর, বমি, দুর্বল লাগে", self.DENGUE_ANSWERS, default="no")
        self.assertTrue(any(s["progress"].get("careful") for s in states))
        self.assertEqual(max(s["progress"]["cap"] for s in states), MAX_SERIOUS_QUESTIONS)
        careful = [q for q, s in zip(asked, states, strict=False) if s["progress"].get("careful")
                   and q["priority"] < SAFETY]
        self.assertTrue(all("serious" in q["reason_en"] for q in careful))

    def test_a_confirmed_serious_illness_ends_with_its_result(self):
        asked, final, _ = _walk("জ্বর, বমি, দুর্বল লাগে", self.DENGUE_ANSWERS, default="no")
        self.assertEqual(final["status"], "ready")
        self.assertLess(final["progress"]["asked"], MAX_SERIOUS_QUESTIONS)
        note = extract("জ্বর, বমি, দুর্বল লাগে")
        answers = {q["id"]: self.DENGUE_ANSWERS.get(q["id"], "no" if q["kind"] not in {"number", "duration"}
                                                    else {"age": "30"}.get(q["id"], "3")) for q in asked}
        apply_interview_answers(note, answers)
        chances = condition_chances(note.symptoms, note.negated_symptoms, age=30, duration_days=note.duration_days,
                                    answers=answers, temperature_c=None, now=NOW)
        self.assertEqual(chances[0]["condition"], "dengue")
        self.assertTrue(settled(chances))

    def test_a_no_to_everything_stays_short(self):
        asked, _, _ = _walk("জ্বর, বমি, দুর্বল লাগে", {"sex": "male"}, default="no")
        # Urgency checks can raise the level, so they are always asked; the
        # questions that only look for the cause stay within the five.
        finding = [q for q in asked if q["priority"] < SAFETY and not q["urgency_check"]]
        self.assertLessEqual(len(finding), MAX_SMART_QUESTIONS, [q["id"] for q in asked])

    def test_a_yes_during_the_interview_does_not_open_another_complaints_checks(self):
        asked, _, _ = _walk("jor, matha betha, gaye betha", {"sex": "male"}, default="yes")
        ids = {q["id"] for q in asked}
        self.assertFalse(ids & {"hx:eye:injury", "hx:eye:sudden_loss", "hx:msk:numbness"}, ids)

    def test_an_eye_complaint_still_gets_its_own_checks(self):
        asked, _, _ = _walk("chokh betha, jhapsa dekhi", default="no")
        self.assertIn("hx:eye:injury", {q["id"] for q in asked})

    def test_never_more_than_the_serious_cap(self):
        for note in NOTES + ["jor, matha betha, gaye betha", "jor ar kashi", "pet betha ar bomi"]:
            for default in ("no", "yes", "unknown"):
                with self.subTest(note=note, default=default):
                    _, _, states = _walk(note, {"sex": "male"}, default=default)
                    self.assertLessEqual(states[-1]["progress"]["asked"], MAX_SERIOUS_QUESTIONS + 3)

    def test_a_mild_illness_stays_short(self):
        asked, _, states = _walk("nak diye pani pore, gola betha", default="no")
        finding = [q for q in asked if q["priority"] < SAFETY and not q["urgency_check"]]
        self.assertLessEqual(len(finding), MAX_SMART_QUESTIONS)
        self.assertFalse(any(s["progress"].get("careful") for s in states))


if __name__ == "__main__":
    unittest.main()
