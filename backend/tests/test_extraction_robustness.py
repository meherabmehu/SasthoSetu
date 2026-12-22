# -*- coding: utf-8 -*-
"""Patients type without punctuation and speech recognisers repeat words.

Both used to change what the extractor read. Typed without a comma, the
"না" that belongs to constipation ("পায়খানা হয় না") also negated a symptom
in the previous clause. Spoken with a stutter, "শ্বাস নিতে পারছে নিতে পারছে
না" lost the breathlessness, and an emergency was triaged as routine.
"""
import unittest

from app.ai.extraction import extract
from app.ai.triage_service import triage


class RepeatedWordTests(unittest.TestCase):
    def test_a_stutter_keeps_the_breathlessness(self):
        result = extract("শুকনো কাশি আর শ্বাস নিতে পারছে নিতে পারছে না")
        self.assertIn("shortness_of_breath", result.symptoms)

    def test_a_stuttered_emergency_is_still_an_emergency(self):
        result = triage("শুকনো কাশি আর শ্বাস নিতে পারছে নিতে পারছে না", age=34)
        self.assertEqual(5, result["severity_level"])

    def test_reduplicated_wording_still_matches_its_own_entry(self):
        self.assertIn("frequent_urination", extract("ঘন ঘন প্রস্রাব").symptoms)


class NegationScopeTests(unittest.TestCase):
    def test_a_symptom_that_contains_a_negation_word_does_not_negate_its_neighbour(self):
        result = extract("ভাইয়া cant see clearly also পায়খানা হয় না খুব চিন্তায় আছি")
        self.assertIn("blurred_vision", result.symptoms)
        self.assertIn("constipation", result.symptoms)
        self.assertEqual([], result.negated_symptoms)

    def test_a_shared_negation_still_denies_both_symptoms(self):
        result = extract("জ্বর কাশি নেই")
        self.assertEqual([], result.symptoms)
        self.assertEqual({"fever", "cough"}, set(result.negated_symptoms))

    def test_a_negation_stays_in_its_own_clause(self):
        result = extract("no fever, cough for 3 days")
        self.assertEqual(["cough"], result.symptoms)
        self.assertEqual(["fever"], result.negated_symptoms)


if __name__ == "__main__":
    unittest.main()
