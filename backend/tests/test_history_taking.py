# -*- coding: utf-8 -*-
"""The doctor-style history: templates, ordering, cap and escalation."""
import unittest

from app.ai.extraction import extract


class LexiconAndMappingTests(unittest.TestCase):
    def test_common_chest_and_urine_wordings_are_understood(self):
        for text in ("bukay betha", "buker betha"):
            self.assertIn("chest_pain", extract(text).symptoms, text)
        for text in ("prosrabe jala", "প্রস্রাবে জ্বালা", "প্রস্রাবে জ্বালাপোড়া"):
            self.assertIn("burning_urination", extract(text).symptoms, text)

    def test_generated_bank_does_not_map_unrelated_phrases(self):
        from app.ai.generated_questions import CORPUS_SYMPTOM_MAP

        for phrase in ("ফোকাস _করতে-অক্ষমতা", "হাটতে_অক্ষমতা", "নাড়ি_স্পন্দন কমা"):
            self.assertNotIn(phrase, CORPUS_SYMPTOM_MAP)


if __name__ == "__main__":
    unittest.main()
