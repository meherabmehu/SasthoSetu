"""History the patient already wrote is read from the note, not asked again.

"kapuni diye jor ashe" says the fever comes with shivering; "comes and goes"
says how it behaves. A doctor would not ask either again, and both point to
malaria. The interview missed malaria in two of five vignettes because it
never used them.
"""
import os
import unittest

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("SECRET_KEY", "test-secret-key-at-least-32-characters-long")
os.environ["LLM_API_KEY"] = ""

from app.ai.follow_up import next_questions  # noqa: E402
from app.ai.history_taking import note_answers  # noqa: E402
from app.modules.symptom_checker.service import triage_symptoms  # noqa: E402
from app.schemas.triage import TriageRequest  # noqa: E402


class NoteAnswerTests(unittest.TestCase):
    def test_shivering_is_read_in_every_language(self):
        for note in ("kapuni diye jor ashe", "কাঁপুনি দিয়ে জ্বর", "fever with chills", "shivering and fever"):
            self.assertEqual("yes", note_answers(note).get("hx:fever:chills"), note)

    def test_no_shivering_is_a_no(self):
        for note in ("jor ache kintu kapuni nai", "জ্বর আছে, কাঁপুনি নেই", "fever, no chills"):
            self.assertEqual("no", note_answers(note).get("hx:fever:chills"), note)

    def test_the_fever_pattern_is_read(self):
        for note in ("jor ashe jay", "জ্বর আসে যায়", "fever comes and goes", "fever on and off"):
            self.assertEqual("comes_and_goes", note_answers(note).get("hx:fever:pattern"), note)
        self.assertEqual("constant", note_answers("fever all the time").get("hx:fever:pattern"))

    def test_a_stated_number_of_stools_is_read(self):
        self.assertEqual("6_plus", note_answers("দিনে ৭ বার পাতলা পায়খানা").get("hx:gut:frequency"))
        self.assertEqual("3_to_5", note_answers("4 bar patla paykhana").get("hx:gut:frequency"))
        self.assertEqual("6_plus", note_answers("loose motion 10 times today").get("hx:gut:frequency"))

    def test_many_times_is_not_a_number(self):
        for note in ("onekbar patla paykhana", "বারবার পাতলা পায়খানা", "diarrhea many times"):
            self.assertNotIn("hx:gut:frequency", note_answers(note), note)

    def test_nothing_is_read_from_an_unrelated_note(self):
        self.assertEqual({}, note_answers("matha betha"))


class InterviewUsesTheNoteTests(unittest.TestCase):
    def _asked(self, note, **kwargs):
        asked, answers = [], dict(kwargs.pop("answers", {}))
        for _ in range(12):
            step = next_questions(note, answers=answers, age_years=30, temperature_c=39.0, limit=5, **kwargs)
            pending = [q for q in step["questions"] if q["id"] not in answers]
            if not pending:
                break
            for question in pending:
                asked.append(question["id"])
                options = [o["value"] for o in question.get("options") or ()]
                answers[question["id"]] = "no" if "no" in options else (options[0] if options else "unknown")
        return asked, step

    def test_what_the_note_says_is_not_asked_again(self):
        asked, _ = self._asked("fever with chills, comes and goes")
        self.assertNotIn("hx:fever:chills", asked)
        self.assertNotIn("hx:fever:pattern", asked)

    def test_read_answers_do_not_use_up_questions(self):
        first = next_questions("fever with chills, comes and goes", age_years=30, temperature_c=39.0)
        self.assertEqual(0, first["progress"]["asked"])

    def test_an_answer_given_overrides_the_note(self):
        result = triage_symptoms(TriageRequest(
            symptoms="fever with chills", temperature_c=39.0, age_years=30,
            answers={"hx:fever:chills": "no"},
        ), use_llm=False)
        self.assertEqual("no", next(
            item["answer"] for item in result.history if item["id"] == "hx:fever:chills"
        ))

    def test_the_note_moves_the_likely_cause(self):
        def malaria(note):
            result = triage_symptoms(TriageRequest(symptoms=note, temperature_c=39.0, age_years=30), use_llm=False)
            return next((item["chance"] for item in result.likely_causes if item["condition"] == "malaria"), 0.0)

        self.assertGreater(malaria("fever with chills, comes and goes"), malaria("fever"))


if __name__ == "__main__":
    unittest.main()


class EmergencyCauseInDoubtTests(unittest.TestCase):
    """Cholera at 28% behind gastroenteritis stopped after one cause question."""

    STOPPED = {
        "symptom:bloody_stool": "no", "symptom:abdominal_pain": "no", "severity": "unknown",
        "duration": "1", "symptom:fever": "no", "course": "unknown",
    }

    def test_an_emergency_cause_in_doubt_gets_the_longer_budget(self):
        from app.ai.smart_questions import MAX_SERIOUS_QUESTIONS

        step = next_questions("bar bar patla paykhana", answers=self.STOPPED, age_years=18, limit=5)
        self.assertEqual(MAX_SERIOUS_QUESTIONS, step["progress"]["limit"])
        self.assertTrue(step["progress"]["careful"])
        self.assertTrue(step["questions"], "the interview stopped with cholera unresolved")

    def test_a_patient_who_cannot_answer_is_not_kept_past_the_usual_cap(self):
        from app.ai.smart_questions import MAX_SMART_QUESTIONS

        # "Don't know" to everything after the danger page: more questions
        # cannot settle the doubt, so the usual budget holds.
        for note, answers in [
            ("pet betha", {"sudden_severe_abdominal_pain": "unknown", "sex": "female", "pregnant": "unknown",
                           "symptom:vomiting": "unknown", "symptom:diarrhea": "unknown", "severity": "unknown"}),
            ("I have chest tightness", {"symptom:shortness_of_breath": "unknown", "symptom:sweating": "unknown",
                                        "age": "unknown", "hx:chest:character": "unknown", "severity": "unknown",
                                        "symptom:cough": "unknown", "symptom:high_fever": "unknown"}),
        ]:
            step = next_questions(note, answers=answers, age_years=30 if note == "pet betha" else None,
                                  use_learned=False)
            self.assertEqual(MAX_SMART_QUESTIONS, step["progress"]["limit"], note)
            self.assertFalse(step["progress"]["careful"], note)

    def test_a_lone_cause_far_behind_does_not(self):
        from app.ai.smart_questions import emergency_in_doubt

        self.assertTrue(emergency_in_doubt([
            {"condition": "acute_gastroenteritis", "chance": 0.57}, {"condition": "cholera", "chance": 0.28},
        ]))
        self.assertFalse(emergency_in_doubt([
            {"condition": "acute_gastroenteritis", "chance": 0.75}, {"condition": "cholera", "chance": 0.15},
        ]))
        self.assertFalse(emergency_in_doubt([
            {"condition": "influenza", "chance": 0.5}, {"condition": "common_cold", "chance": 0.3},
            {"condition": "pneumonia", "chance": 0.2},
        ]))
