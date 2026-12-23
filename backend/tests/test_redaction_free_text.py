# -*- coding: utf-8 -*-
"""Identifiers written inside a sentence are masked before an external call.

Patients rarely use labelled lines. They write "আমার নাম রহিম, গ্রাম
কাশিপুর" or "amar nam rahim", and that text reached the optional language
model unchanged. The symptoms around the identifier must survive, and
clinical phrases that look like place words ("road accident") must not be
touched.
"""
import unittest

from app.ai.llm_extraction import redact_pii


class FreeTextRedactionTests(unittest.TestCase):
    def test_bangla_name_and_village_are_masked_and_the_fever_kept(self):
        self.assertEqual(
            "[NAME], [ADDRESS], ৩ দিন ধরে জ্বর",
            redact_pii("আমার নাম রহিম উদ্দিন, গ্রাম কাশিপুর, ৩ দিন ধরে জ্বর"),
        )

    def test_banglish_name_stops_at_the_next_joining_word(self):
        self.assertEqual("[NAME] amar jor ar kashi", redact_pii("amar nam rahim amar jor ar kashi"))

    def test_english_name_inside_a_sentence(self):
        self.assertEqual("[NAME] and I have chest pain",
                         redact_pii("My name is Karim Ahmed and I have chest pain"))

    def test_house_and_road_numbers(self):
        self.assertEqual("[ADDRESS], [ADDRESS], Dhanmondi; fever 3 days",
                         redact_pii("house no 12, road no 5, Dhanmondi; fever 3 days"))

    def test_ten_digit_national_id(self):
        self.assertEqual("[IDENTIFIER] jor", redact_pii("NID 1234567890 jor"))

    def test_a_name_label_in_the_middle_of_a_line(self):
        self.assertEqual("amar jor, [NAME], age 30", redact_pii("amar jor, name: Salma Begum, age 30"))

    def test_clinical_phrases_that_resemble_places_are_left_alone(self):
        for text in ("road accident e mathay betha", "500 gram ojon kome geche",
                     "I am feeling dizzy since morning"):
            self.assertEqual(text, redact_pii(text))


if __name__ == "__main__":
    unittest.main()
