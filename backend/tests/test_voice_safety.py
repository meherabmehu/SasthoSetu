"""Speech can be misheard: a voice note always gets one danger-sign check.

The recogniser turned "সাপে কামড়েছে" (a snake bite) into "চাপে কান বেছে" on
the voice corpus, and the triage, reading only the transcript, called it
non-urgent. A voice interview therefore asks the danger signs directly, once,
and a yes is an emergency. A bite with no animal named asks about a snake.
"""
import os
import unittest

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("SECRET_KEY", "test-secret-key-at-least-32-characters-long")
os.environ["LLM_API_KEY"] = ""

from app.ai.follow_up import next_questions  # noqa: E402
from app.ai.history_taking import SAFETY_PRIORITY  # noqa: E402
from app.modules.symptom_checker.service import triage_symptoms  # noqa: E402
from app.schemas.triage import TriageLevel, TriageRequest  # noqa: E402

SCREEN = "voice_danger_screen"
GARBLED_SNAKE_BITE = "চাপে কান বেছে"


def _ids(result):
    return [question["id"] for question in result["questions"]]


class VoiceDangerScreenTests(unittest.TestCase):
    def test_a_misheard_voice_note_is_asked_the_danger_signs(self):
        result = next_questions(GARBLED_SNAKE_BITE, modality="voice", limit=5)
        self.assertIn(SCREEN, _ids(result))
        screen = next(q for q in result["questions"] if q["id"] == SCREEN)
        self.assertGreaterEqual(screen["priority"], SAFETY_PRIORITY)
        self.assertIn("সাপে", screen["text_bn"])
        self.assertIn("misheard", screen["reason_en"])

    def test_a_clear_voice_note_is_asked_the_danger_signs_first(self):
        result = next_questions("হালকা কাশি হচ্ছে", modality="voice", limit=5)
        self.assertEqual(SCREEN, _ids(result)[0])

    def test_a_typed_note_is_not_asked_the_voice_check(self):
        for note in (GARBLED_SNAKE_BITE, "হালকা কাশি হচ্ছে"):
            self.assertNotIn(SCREEN, _ids(next_questions(note, modality="text", limit=5)), note)

    def test_a_no_is_not_asked_again_and_the_interview_goes_on(self):
        result = next_questions("হালকা কাশি হচ্ছে", modality="voice", answers={SCREEN: "no"}, limit=5)
        self.assertNotIn(SCREEN, _ids(result))
        self.assertFalse(result["safety_flags"])

    def test_a_yes_is_an_emergency(self):
        result = triage_symptoms(
            TriageRequest(symptoms=GARBLED_SNAKE_BITE, answers={SCREEN: "yes"}), use_llm=False,
        )
        self.assertEqual(TriageLevel.EMERGENCY, result.triage_level)

    def test_a_no_does_not_raise_the_level(self):
        result = triage_symptoms(
            TriageRequest(symptoms="হালকা কাশি হচ্ছে", answers={SCREEN: "no"}), use_llm=False,
        )
        self.assertNotEqual(TriageLevel.EMERGENCY, result.triage_level)


class BiteWithoutAnimalTests(unittest.TestCase):
    def test_a_bite_with_no_animal_named_asks_about_a_snake(self):
        for note in ("পায়ে কামড় পড়েছে", "kise jeno kamor dise", "something bit my leg"):
            result = next_questions(note, limit=5)
            self.assertIn("symptom:snake_bite", _ids(result), note)

    def test_a_named_animal_or_a_cramp_does_not(self):
        for note in ("কুকুরে কামড়েছে", "পেট কামড়াচ্ছে", "সাপে কামড়েছে", "dog bite"):
            self.assertNotIn("symptom:snake_bite", _ids(next_questions(note, limit=5)), note)

    def test_a_yes_is_an_emergency(self):
        result = triage_symptoms(
            TriageRequest(symptoms="পায়ে কামড় পড়েছে", answers={"symptom:snake_bite": "yes"}),
            use_llm=False,
        )
        self.assertEqual(TriageLevel.EMERGENCY, result.triage_level)


if __name__ == "__main__":
    unittest.main()
