# -*- coding: utf-8 -*-
"""Emergencies that are events rather than symptoms must reach EMERGENCY.

Poisoning, suicidal intent, drowning, anaphylaxis, and the WHO danger signs in
a young child or in pregnancy have no entry in a symptom lexicon. A note like
"my son drank pesticide" used to arrive with nothing matched and come back as
a teleconsult.

Every case is checked on the three paths a note can take: the symptom engine,
the saved assessment, and the adaptive interview.
"""
import os
import unittest
from unittest.mock import patch

os.environ["APP_ENV"] = "test"
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_emergency_events.db")
os.environ.setdefault("SECRET_KEY", "test-secret-key-at-least-32-characters-long")
os.environ["LLM_API_KEY"] = ""

from app.ai.emergency_events import detect_emergency_events  # noqa: E402
from app.ai.follow_up import next_questions  # noqa: E402
from app.ai.triage_service import triage  # noqa: E402
from app.modules.symptom_checker.service import triage_symptoms  # noqa: E402
from app.schemas.triage import TriageLevel, TriageRequest  # noqa: E402

# (expected flag, note, age in years or None)
EVENTS = [
    ("possible_poisoning", "my son drank pesticide 20 minutes ago", 16),
    ("possible_poisoning", "আমার ছেলে কীটনাশক খেয়েছে", 16),
    ("possible_poisoning", "amar chele bish kheyeche", 16),
    ("possible_poisoning", "she swallowed rat poison", 30),
    ("possible_poisoning", "my husband took an overdose of sleeping pills", 45),
    ("possible_poisoning", "বাচ্চা কেরোসিন খেয়ে ফেলেছে", 3),
    ("possible_poisoning", "ghumer oshudh beshi kheye feleche", 25),
    ("self_harm_risk", "I want to kill myself tonight", 24),
    ("self_harm_risk", "আমি আত্মহত্যা করতে চাই", 24),
    ("self_harm_risk", "ami more jete chai", 24),
    ("self_harm_risk", "I don't want to live anymore", 30),
    ("self_harm_risk", "আমি আর বাঁচতে চাই না", 30),
    ("self_harm_risk", "I have been cutting myself", 17),
    ("drowning_incident", "my child was pulled out of the pond and is coughing and drowsy", 3),
    ("drowning_incident", "আমার মেয়ে পুকুরে ডুবে গিয়েছিল", 4),
    ("drowning_incident", "chele panite dube giyechilo", 5),
    ("drowning_incident", "he nearly drowned in the river", 12),
    ("possible_anaphylaxis", "after a bee sting my lips and throat are swelling", 30),
    ("possible_anaphylaxis", "my tongue is swelling after eating peanuts", 22),
    ("possible_anaphylaxis", "my throat is closing up", 35),
    ("possible_anaphylaxis", "মৌমাছির হুলের পর জিভ ফুলে গেছে", 28),
    ("possible_anaphylaxis", "allergy te thot ar jibh fule geche", 28),
    ("child_danger_sign", "baby has watery diarrhoea all day, sunken eyes, not drinking", 1),
    ("child_danger_sign", "শিশু বুকের দুধ খাচ্ছে না, সারাদিন বমি করছে", None),
    ("child_danger_sign", "my 2 year old vomits everything", None),
    ("pregnancy_danger_sign", "I am 8 months pregnant with a severe headache and blurry vision", 26),
    ("pregnancy_danger_sign", "আমি ৮ মাসের গর্ভবতী, মাথা ব্যথা আর চোখে ঝাপসা দেখছি", 26),
    ("serious_burn", "my son is badly burned in a fire", 12),
    ("serious_burn", "severe burn on arms and face", 12),
    ("serious_burn", "students were burned in the plane crash", 14),
    ("serious_burn", "her clothes caught fire", 30),
    ("serious_burn", "he has burns on his face and neck", 25),
    ("serious_burn", "burnt by acid", 22),
    ("serious_burn", "আমার ছেলের শরীর আগুনে পুড়ে গেছে", 12),
    ("serious_burn", "গায়ে আগুন লেগেছে", 30),
    ("serious_burn", "সারা শরীর পুড়ে গেছে", 40),
    ("serious_burn", "agune pure geche", 12),
    ("serious_burn", "my baby got scalded by hot water", 1),
    ("serious_burn", "a student is burned", None),
    ("serious_burn", "a plane crashed and my son is burned", 13),
    ("serious_burn", "many students are burned", None),
    ("serious_burn", "burned skin all over the body", 30),
    ("serious_burn", "my hand is burnt badly", 30),
    ("serious_burn", "hot oil fell on my son's face", 9),
    ("serious_burn", "আমার মেয়ে পুড়ে গেছে", 10),
    ("serious_burn", "বিমান দুর্ঘটনায় আমার ছেলে দগ্ধ", 12),
    ("serious_burn", "fire burned my son", 12),
    ("major_accident", "gas cylinder explosion, my father is injured", 50),
    ("major_accident", "there was a fire and my daughter is injured", 15),
    ("major_accident", "সড়ক দুর্ঘটনায় আমার ভাই আহত", 25),
]

# Notes that resemble an event but are not one. None may raise an event flag.
NOT_EVENTS = [
    ("food poisoning since yesterday with loose motion", 30),
    ("I have no suicidal thoughts, just trouble sleeping", 30),
    ("আমার বিষণ্ণতা লাগছে", 30),
    ("এই বিষয়ে জানতে চাই, হালকা জ্বর", 30),
    ("I am not allergic to anything, mild sore throat", 30),
    ("sore throat and swollen tonsils", 20),
    ("my throat is swollen and painful", 20),
    ("feeling drowsy after my medicine", 40),
    ("diarrhoea for two days and not drinking much water", 35),
    ("I am pregnant and have a mild headache", 28),
    ("I don't want to die, I just have a cough", 50),
    ("I burnt my finger on a hot pan", 30),
    ("severe burning when I urinate", 30),
    ("severe burning pain in my stomach", 30),
    ("severe heartburn after eating", 40),
    ("bad sunburn on my shoulders", 25),
    ("my face is burnt by the sun", 25),
    ("my eyes burn and feel dry", 35),
    ("burning up with fever", 28),
    ("জ্বরে শরীর পুড়ে যাচ্ছে", 28),
    ("গরম চায়ে জিভ পুড়ে গেছে", 28),
    ("প্রস্রাবে জ্বালাপোড়া", 28),
    ("he was not burned in the fire, only scared", 20),
    ("I am burnt out from work", 30),
    ("he is burned slightly on the arm", 30),
    ("my finger is burnt", 30),
    ("I got burned by the sun", 30),
    ("my house was burned last year, I feel sad", 40),
    ("small accident, my knee hurts", 30),
    ("আমার আঙুল পুড়ে গেছে", 30),
]


def _flags(result) -> list[str]:
    return [flag["flag"] for flag in result["safety_flags"]]


class EmergencyEventTests(unittest.TestCase):
    def test_observations_do_not_reinstate_a_denied_symptom(self):
        for modality, image_kind in (("text", None), ("voice", None), ("image", "xray")):
            with self.subTest(modality=modality):
                denied = next_questions(
                    "chest pain", answers={"symptom:shortness_of_breath": "no"},
                    observed_symptoms=["shortness_of_breath"], modality=modality, image_kind=image_kind,
                )
                self.assertNotIn("shortness_of_breath", denied["symptoms_detected"])
                confirmed = next_questions(
                    "chest pain", answers={"symptom:shortness_of_breath": "yes"},
                    observed_symptoms=["shortness_of_breath"], modality=modality, image_kind=image_kind,
                )
                self.assertEqual("emergency", confirmed["status"])

    def test_ml_triage_returns_emergency_without_loading_model(self):
        with patch("app.ai.triage_service._model", side_effect=AssertionError("unexpected model load")):
            result = triage("my son drank pesticide 20 minutes ago", age=16)
        self.assertEqual(5, result["severity_level"])
        self.assertIn("possible_poisoning", _flags(result))
        self.assertIsNone(result["ml_predicted_level"])
        self.assertEqual({}, result["level_probabilities"])

    def test_only_explicit_heavy_nosebleed_triggers_the_bleeding_flag(self):
        for note in ("নাক দিয়ে রক্ত পড়ছে অনেক", "nak diye rokto porche onek", "heavy nosebleed"):
            with self.subTest(note=note):
                response = triage_symptoms(TriageRequest(symptoms=note), use_llm=False)
                self.assertEqual(TriageLevel.EMERGENCY, response.triage_level)
                self.assertIn("severe_bleeding", response.safety_flags)
                self.assertEqual("emergency", next_questions(note)["status"])

        for note in ("নাক দিয়ে অল্প রক্ত পড়ছে", "no heavy nosebleed, just a cough"):
            with self.subTest(note=note):
                response = triage_symptoms(TriageRequest(symptoms=note), use_llm=False)
                self.assertNotIn("severe_bleeding", response.safety_flags)

    def test_each_event_escalates_on_every_path(self):
        for expected, note, age in EVENTS:
            with self.subTest(note=note):
                engine = triage(note, age=age)
                self.assertEqual(5, engine["severity_level"])
                self.assertIn(expected, _flags(engine))

                saved = triage_symptoms(TriageRequest(symptoms=note, age_years=age), use_llm=False)
                self.assertEqual(TriageLevel.EMERGENCY, saved.triage_level)
                self.assertIn(expected, saved.safety_flags)

                interview = next_questions(note, age_years=age)
                self.assertEqual("emergency", interview["status"])
                self.assertIn(expected, interview["safety_flags"])

    def test_an_event_named_while_answering_a_question_escalates(self):
        answers = {"clarify_symptom": "my son drank pesticide"}
        interview = next_questions("not feeling right", answers=answers)
        self.assertEqual("emergency", interview["status"])
        self.assertIn("possible_poisoning", interview["safety_flags"])
        saved = triage_symptoms(
            TriageRequest(symptoms="not feeling right", answers=answers), use_llm=False,
        )
        self.assertEqual(TriageLevel.EMERGENCY, saved.triage_level)

    def test_lookalike_notes_raise_no_event(self):
        for note, age in NOT_EVENTS:
            with self.subTest(note=note):
                self.assertEqual([], detect_emergency_events(note, age=age))

    def test_every_flag_explains_itself_in_both_languages(self):
        for expected, note, age in EVENTS:
            flags = {flag["flag"]: flag for flag in detect_emergency_events(note, age=age)}
            with self.subTest(note=note):
                self.assertIn(expected, flags)
                self.assertTrue(flags[expected]["en"].strip())
                self.assertTrue(flags[expected]["bn"].strip())

    def test_events_do_not_change_the_model_features(self):
        """The event layer must stay outside the model's feature vector.

        The committed models are sized to the red-flag rule table. Adding an
        entry there would make every deployed model refuse to score.
        """
        from app.ai.features import FEATURE_NAMES
        from app.ai.safety import RED_FLAG_RULES

        self.assertEqual(11, len(RED_FLAG_RULES))
        self.assertFalse(any(name in " ".join(FEATURE_NAMES) for name in (
            "possible_poisoning", "self_harm_risk", "drowning_incident",
            "possible_anaphylaxis", "child_danger_sign", "pregnancy_danger_sign",
        )))


if __name__ == "__main__":
    unittest.main()
