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


def _ids(symptoms, known=None, answers=None, age=None, sex=None, pregnant_known=False):
    from app.ai.history_taking import history_candidates

    known = set(symptoms) if known is None else known
    return [q.id for q in history_candidates(set(symptoms), known, answers or {}, age, sex, pregnant_known)]


class TemplateSelectionTests(unittest.TestCase):
    def test_every_template_is_bilingual_and_well_formed(self):
        from app.ai.history_taking import REGISTRY, TEMPLATES
        from app.ai.lexicon import SYMPTOMS

        self.assertEqual(15, len(TEMPLATES))
        for template in TEMPLATES.values():
            self.assertTrue(4 <= len(template.questions) <= 6, template.complaint)
            self.assertTrue(template.triggers <= set(SYMPTOMS), template.complaint)
        for key, question in REGISTRY.items():
            self.assertTrue(question.text_en.strip() and question.text_bn.strip(), key)
            if question.kind == "single_choice":
                self.assertGreaterEqual(len(question.options), 2, key)
                for option in question.options:
                    self.assertTrue(option["label_en"] and option["label_bn"], key)
            if key.startswith("symptom:"):
                self.assertIn(key.removeprefix("symptom:"), SYMPTOMS, key)

    def test_back_pain_gets_its_own_history(self):
        ids = _ids({"back_pain"}, age=40)
        self.assertIn("hx:msk:injury", ids)
        self.assertNotIn("symptom:joint_pain", ids)
        self.assertNotIn("age", ids)

    def test_known_facts_are_not_asked(self):
        ids = _ids({"fever"}, answers={"severity": "mild"}, age=30)
        for key in ("age", "severity", "symptom:fever"):
            self.assertNotIn(key, ids)

    def test_pregnancy_only_for_women_of_childbearing_age(self):
        pain = {"abdominal_pain"}
        self.assertNotIn("pregnant", _ids(pain, sex="male", age=30))
        self.assertNotIn("pregnant", _ids(pain, sex="female", age=8))
        self.assertNotIn("pregnant", _ids(pain, sex="female", age=60))
        self.assertIn("pregnant", _ids(pain, sex="female", age=28))
        self.assertIn("pregnant", _ids(pain, sex="female", age=None))
        self.assertNotIn("pregnant", _ids(pain, sex="female", age=28, pregnant_known=True))

    def test_sex_is_asked_only_when_relevant(self):
        self.assertNotIn("sex", _ids({"cough"}, age=30))
        self.assertIn("sex", _ids({"abdominal_pain"}, age=30))

    def test_context_questions_only_when_relevant(self):
        self.assertNotIn("chronic_conditions", _ids({"cough"}, age=25))
        ids = _ids({"chest_pain"}, age=50)
        self.assertIn("chronic_conditions", ids)
        self.assertIn("medicines", ids)

    def test_merged_templates_deduplicate(self):
        ids = _ids({"fever", "cough"}, age=30)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertNotIn("symptom:fever", ids)

    def test_more_acute_complaint_goes_first(self):
        from app.ai.history_taking import active_templates

        names = [t.complaint for t in active_templates({"fever", "chest_pain"})]
        self.assertEqual("chest_pain", names[0])

    def test_red_flag_symptom_questions_are_safety_tier(self):
        from app.ai.history_taking import REGISTRY, SAFETY_PRIORITY

        self.assertGreaterEqual(REGISTRY["symptom:one_sided_numbness"].priority, SAFETY_PRIORITY)
        self.assertLess(REGISTRY["hx:dizzy:type"].priority, SAFETY_PRIORITY)


if __name__ == "__main__":
    unittest.main()
