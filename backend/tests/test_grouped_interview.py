# -*- coding: utf-8 -*-
"""The web interview asks its questions a page at a time."""
import os
import unittest

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("SECRET_KEY", "test-secret-key-at-least-32-characters-long")

from app.ai.follow_up import _stand_in, next_question_page, next_questions  # noqa: E402
from app.ai.smart_questions import MAX_SMART_QUESTIONS  # noqa: E402


def _ids(result):
    return [question["id"] for question in result["questions"]]


def _walk(note, answer=lambda question: "unknown", age=None, limit=8):
    """Answer every page and return the pages in order."""
    answers, pages = {}, []
    for _ in range(limit):
        result = next_question_page(note, answers=answers, age_years=age, use_learned=False)
        if not result["questions"]:
            return pages, result
        pages.append(result)
        for question in result["questions"]:
            answers[question["id"]] = answer(question)
    raise AssertionError("the interview did not end")


class GroupedInterviewTests(unittest.TestCase):
    def test_the_danger_checks_share_a_page_and_the_rest_come_one_at_a_time(self):
        first = next_question_page("I have chest tightness", use_learned=False)
        self.assertEqual(["symptom:shortness_of_breath", "symptom:sweating"], _ids(first))
        answers = {"symptom:shortness_of_breath": "no", "symptom:sweating": "no"}
        second = next_question_page("I have chest tightness", answers=answers, use_learned=False)
        self.assertEqual(1, len(_ids(second)))

    def test_after_the_danger_page_every_page_has_one_question(self):
        for note in ("pet betha", "jor ar matha betha", "I have chest tightness"):
            pages, _ = _walk(note, age=30)
            for page in pages:
                if page["questions"][0]["priority"] < 112:
                    self.assertEqual(1, len(page["questions"]), (note, _ids(page)))

    def test_a_page_holds_what_one_at_a_time_would_ask_next(self):
        answers, single = {}, []
        for _ in range(3):
            question = next_questions("I have chest tightness", answers=answers, use_learned=False)["questions"][0]
            single.append(question["id"])
            answers[question["id"]] = "unknown"
        self.assertEqual(single[:2], _ids(next_question_page("I have chest tightness", use_learned=False)))

    def test_a_yes_on_the_danger_page_ends_as_an_emergency(self):
        result = next_question_page(
            "I have chest tightness",
            answers={"symptom:shortness_of_breath": "yes", "symptom:sweating": "no"},
            use_learned=False,
        )
        self.assertEqual("emergency", result["status"])
        self.assertEqual([], result["questions"])

    def test_an_unreadable_age_comes_back_with_its_page(self):
        result = next_question_page(
            "I have chest tightness",
            answers={"symptom:shortness_of_breath": "no", "symptom:sweating": "no", "age": "abc", "duration": "2"},
            use_learned=False,
        )
        self.assertEqual("age", result["invalid_answer_id"])
        self.assertIn("age", _ids(result))

    def test_an_answer_that_opens_a_question_puts_it_on_the_next_page(self):
        def answer(question):
            return "female" if question["id"] == "sex" else "unknown"
        pages, _ = _walk("pet betha", answer, age=30)
        basics = next(page for page in pages if "sex" in _ids(page))
        self.assertNotIn("pregnant", _ids(basics))
        after = pages[pages.index(basics) + 1]
        self.assertEqual("pregnant", _ids(after)[0])

    def test_pages_left_counts_the_pages_still_to_come(self):
        # The count assumes the usual answer to each question ("no" to a
        # yes/no check). A "don't know" can end the interview sooner, because
        # it cannot settle a doubt that would otherwise earn more questions.
        pages, _ = _walk("I have chest tightness", _stand_in, limit=12)
        self.assertEqual(len(pages), pages[0]["progress"]["pages_left"])
        self.assertEqual(1, pages[-1]["progress"]["pages_left"])
        self.assertTrue(all(page["progress"]["grouped"] for page in pages))

    def test_an_interview_takes_a_danger_page_and_a_few_short_ones(self):
        pages, final = _walk("I have chest tightness")
        self.assertLessEqual(len(pages), 1 + MAX_SMART_QUESTIONS)
        self.assertEqual("ready", final["status"])

    def test_the_cap_still_holds_across_pages(self):
        pages, _ = _walk("jor ar matha betha", age=30)
        routine = [q for page in pages for q in page["questions"] if q["priority"] < 112]
        self.assertLessEqual(len(routine), MAX_SMART_QUESTIONS)

if __name__ == "__main__":
    unittest.main()
