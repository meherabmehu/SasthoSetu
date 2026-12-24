# -*- coding: utf-8 -*-
"""The learned ranking layers must stay behind the deterministic rules.

The condition ranker and the global discovery ranker are research artifacts
built from synthetic corpora. They are allowed to reorder candidates the
transparent differential already produced. They are not allowed to invent a
candidate, promote a condition past a red flag, or be presented as a
clinical conclusion.

These tests pin those boundaries. They use the committed artifacts when they
are present and skip when they are not, so the suite still runs on a machine
that has not built the models.
"""
import unittest

from app.ai.differential import differential, differential_with_provenance
from app.ai.ranking import (
    DETERMINISTIC_WEIGHT,
    MODEL_WEIGHT,
    condition_probabilities,
    discovery_tier,
    rank_conditions,
    ranker_status,
)


def ranker_available() -> bool:
    return ranker_status()["condition_ranker"]["available"]


class BlendingWeightTests(unittest.TestCase):
    def test_the_deterministic_rules_keep_the_majority_of_the_weight(self):
        """The model is a second opinion. If it held the majority, the
        transparent differential would be decoration."""
        self.assertGreater(DETERMINISTIC_WEIGHT, MODEL_WEIGHT)
        self.assertAlmostEqual(
            1.0, DETERMINISTIC_WEIGHT + MODEL_WEIGHT, places=6
        )


class RankerStatusTests(unittest.TestCase):
    def test_the_status_reports_what_is_actually_servable(self):
        status = ranker_status()
        for layer in ("condition_ranker", "global_disease_ranker"):
            with self.subTest(layer=layer):
                self.assertIn("available", status[layer])
                self.assertIn("model_version", status[layer])

    def test_the_discovery_layer_never_claims_clinical_validation(self):
        self.assertFalse(ranker_status()["global_disease_ranker"]["clinically_validated"])

    def test_the_condition_ranker_never_claims_safety_authority(self):
        """The safety authority is the deterministic red-flag layer, and the
        status record has to say so."""
        self.assertEqual(
            "deterministic_red_flags_and_differential",
            ranker_status()["condition_ranker"]["safety_authority"],
        )


class DifferentialProvenanceTests(unittest.TestCase):
    def test_the_provenance_is_returned_even_without_a_model(self):
        """A deployment without the artifact must still answer, and must say
        the ranking came from the rules alone."""
        conditions, provenance = differential_with_provenance(["fever"])
        self.assertIsInstance(conditions, list)
        self.assertIn("model_used", provenance)

    def test_the_learned_layer_never_introduces_a_condition(self):
        """It may reorder what the rules found. It may not add to it."""
        rules = differential(["fever", "rash"])
        conditions, _ = differential_with_provenance(["fever", "rash"])
        self.assertEqual(
            {item["condition"] for item in rules},
            {item["condition"] for item in conditions},
        )

    def test_a_red_flag_keeps_its_position_at_the_top(self):
        """The learned layer may reorder within a tier. It may not move a
        time-critical condition out of the time-critical position."""
        for symptoms in (
            ["chest_pain", "shortness_of_breath"],
            ["severe_bleeding", "fever"],
        ):
            with self.subTest(symptoms=symptoms):
                conditions, _ = differential_with_provenance(symptoms)
                red_flags = [
                    item for item in conditions if item.get("is_red_flag")
                ]
                if not red_flags:
                    continue
                first_flag = next(
                    index for index, item in enumerate(conditions)
                    if item.get("is_red_flag")
                )
                self.assertEqual(
                    0, first_flag,
                    "a red flag condition was pushed below a non-red-flag "
                    "condition by the learned ranking",
                )
                self.assertTrue(red_flags)


class RankConditionsTests(unittest.TestCase):
    def test_an_empty_candidate_list_is_handled(self):
        ordered, provenance = rank_conditions([], ["fever"])
        self.assertEqual([], ordered)
        self.assertFalse(provenance["model_used"])

    def test_the_blended_ranking_reports_whether_the_order_moved(self):
        """A model that confirms the rules has not contributed anything, and
        saying 'the model ranked this' would overstate what happened."""
        rules = differential(["fever", "body_ache"])
        if not rules:
            self.skipTest("the rules found no candidate for this presentation")
        _, provenance = differential_with_provenance(["fever", "body_ache"])
        self.assertIn("model_reordered", provenance)
        if provenance.get("model_used"):
            self.assertIsInstance(provenance["model_reordered"], bool)

    def test_the_reported_likelihood_agrees_with_the_reported_order(self):
        """A list that reads 0.4, 0.2, 0.3 top to bottom is not a ranking."""
        rules = differential(["fever", "headache", "body_ache"])
        if not rules:
            self.skipTest("the rules found no candidate for this presentation")
        conditions, _ = differential_with_provenance(["fever", "headache", "body_ache"])
        likelihoods = [item["likelihood"] for item in conditions]
        self.assertEqual(
            sorted(likelihoods, reverse=True), likelihoods,
            "the blended ranking is not ordered by its own reported score",
        )
        self.assertAlmostEqual(1.0, sum(likelihoods), places=2)


class ConditionProbabilityTests(unittest.TestCase):
    def test_an_empty_symptom_set_has_no_probability(self):
        self.assertIsNone(condition_probabilities([]))

    def test_the_probabilities_sum_to_one(self):
        probabilities = condition_probabilities(["fever", "headache"])
        if probabilities is None:
            self.skipTest("the condition ranker artifact is not built")
        self.assertAlmostEqual(1.0, sum(probabilities.values()), places=3)


class DiscoveryTierTests(unittest.TestCase):
    def test_the_discovery_tier_is_labelled_as_research(self):
        tier = discovery_tier("fever and cough for three days")
        self.assertFalse(tier["clinically_validated"])
        self.assertIn("note_en", tier)
        self.assertIn("note_bn", tier)

    def test_empty_text_produces_no_candidates(self):
        self.assertEqual([], discovery_tier("")["candidates"])


if __name__ == "__main__":
    unittest.main()


class DiscoveryCalibrationTests(unittest.TestCase):
    def test_the_fitted_temperature_is_applied_to_discovery_likelihoods(self):
        """predict_proba ignores the temperature fitted on validation data."""
        from unittest.mock import patch

        import numpy as np

        from app.ai import ranking

        class Classifier:
            classes_ = np.array(["a", "b"])

            def decision_function(self, _texts):
                return np.array([[2.0, 0.0]])

            def predict_proba(self, _texts):
                raise AssertionError("served uncalibrated probabilities")

        bundle = {"classifier": Classifier(), "temperature": 2.0, "classes": ["a", "b"]}
        with patch.object(ranking, "_global_ranker", return_value=bundle):
            top = ranking.discovery_candidates("fever", limit=1)[0]
        self.assertEqual("a", top["label"])
        self.assertAlmostEqual(1 / (1 + np.exp(-1.0)), top["likelihood"], places=4)

    def test_the_discovery_tier_reports_the_served_model_version(self):
        from unittest.mock import patch

        from app.ai import ranking

        bundle = {"classifier": None, "model_version": "test-version"}
        with patch.object(ranking, "_global_ranker", return_value=bundle):
            self.assertEqual("test-version", ranking.discovery_tier("")["model_version"])

    def test_banglish_and_english_wording_reach_the_discovery_tier(self):
        """The corpus once held almost no Banglish or English."""
        if not ranker_status()["global_disease_ranker"]["available"]:
            self.skipTest("the discovery ranker is not built in this checkout")
        for note in ("amar jor ar shorir betha, chokher pichone betha",
                     "fever with body ache and pain behind the eyes"):
            labels = [item["label"] for item in discovery_tier(note)["candidates"]]
            self.assertIn("ডেঙ্গু", labels, note)


class EveryConditionIsTrainedTests(unittest.TestCase):
    """A condition with a single symptom combination was split out of training."""

    def test_the_ranker_was_trained_on_every_condition(self):
        import json
        from pathlib import Path

        metrics = json.loads((Path(__file__).resolve().parents[1] / "app" / "ai" / "artifacts"
                              / "condition_ranker_metrics.json").read_text(encoding="utf-8"))
        self.assertEqual([], metrics["conditions_absent_from_training"])

    def test_a_burn_is_ranked_as_a_burn(self):
        from app.ai.ranking import condition_probabilities

        probabilities = condition_probabilities(["burn_injury"])
        self.assertIsNotNone(probabilities)
        self.assertEqual("burn_injury", max(probabilities, key=probabilities.get))
