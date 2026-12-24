"""The ML triage path leans to the more urgent level when unsure.

The classifier's most likely level under-rated 65 of 534 urgent test cases
(12%). A higher level is now chosen whenever its probability, together with
the levels above it, reaches a threshold tuned on the validation cases. The
reviewed rules are a floor the model cannot go below.
"""
import os
import unittest
from pathlib import Path

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("SECRET_KEY", "test-secret-key-at-least-32-characters-long")
os.environ["LLM_API_KEY"] = ""

from app.ai.triage_decision import cautious_level, choose_thresholds  # noqa: E402

ART = Path(__file__).resolve().parents[1] / "app" / "ai" / "artifacts"
CLASSES = [1, 2, 3, 4, 5]


class CautiousLevelTests(unittest.TestCase):
    def test_the_most_likely_level_without_thresholds(self):
        self.assertEqual(3, cautious_level([0.1, 0.2, 0.5, 0.2, 0.0], CLASSES, {}))

    def test_a_likely_enough_higher_level_wins(self):
        # P(level >= 4) = 0.2 reaches the level 4 threshold.
        self.assertEqual(4, cautious_level([0.1, 0.2, 0.5, 0.2, 0.0], CLASSES, {4: 0.2}))

    def test_the_levels_above_count_toward_a_threshold(self):
        # P(>=4) = 0.12 + 0.1 reaches 0.2 even though neither alone does.
        self.assertEqual(4, cautious_level([0.1, 0.18, 0.5, 0.12, 0.1], CLASSES, {4: 0.2, 5: 0.5}))

    def test_never_below_the_most_likely_level(self):
        self.assertEqual(5, cautious_level([0.0, 0.0, 0.1, 0.1, 0.8], CLASSES, {3: 0.2}))

    def test_choose_thresholds_cuts_under_triage_without_losing_accuracy(self):
        # Every true level 4 case gives level 4 a 0.3 chance and level 3 0.7.
        probabilities = [[0.0, 0.0, 0.7, 0.3, 0.0]] * 10 + [[0.0, 0.0, 0.95, 0.05, 0.0]] * 10
        truth = [4] * 10 + [3] * 10
        thresholds, report = choose_thresholds(probabilities, truth, CLASSES)
        self.assertEqual(0, report["under_triage"])
        self.assertGreaterEqual(report["macro_f1"], report["argmax_macro_f1"])
        self.assertEqual(4, cautious_level([0.0, 0.0, 0.7, 0.3, 0.0], CLASSES, thresholds))
        self.assertEqual(3, cautious_level([0.0, 0.0, 0.95, 0.05, 0.0], CLASSES, thresholds))


@unittest.skipUnless((ART / "triage_model.joblib").exists(), "triage model artifact not built")
class ServedDecisionTests(unittest.TestCase):
    def test_the_served_thresholds_are_saved_with_the_model(self):
        from app.ai.triage_service import decision_thresholds

        thresholds = decision_thresholds()
        self.assertTrue(thresholds)
        self.assertTrue(set(thresholds) <= {2, 3, 4, 5})

    def test_the_reviewed_rules_are_a_floor(self):
        """The ML path never gives less than the rules the main checker uses."""
        from app.ai.extraction import extract
        from app.ai.follow_up import _matched_rule_level
        from app.ai.triage_service import triage

        # The classifier gave these one level below their matched rule.
        for note in ("pyrexia with itching", "jwor and rash uthche খুব চিন্তায় আছি।",
                     "char din dhore jor ar chulkacche ki korbo? ektu bujhen", "chest pain"):
            with self.subTest(note=note):
                rule = _matched_rule_level(set(extract(note).symptoms))
                result = triage(note, age=30)
                self.assertGreaterEqual(result["severity_level"], rule)


if __name__ == "__main__":
    unittest.main()
