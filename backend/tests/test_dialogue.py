from unittest.mock import patch

from app.ai.dialogue import dialogue_input, response_evidence, scores
from app.ai.extraction import extract
from app.ai.follow_up import next_questions


def test_the_served_answer_ranker_selects_between_reported_focus_areas():
    from app.modules.symptom_checker.service import triage_symptoms
    from app.schemas.triage import TriageRequest

    request = TriageRequest(
        symptoms="গতকাল থেকে জ্বর, কাশি আর গলা ব্যথা",
        age_years=26,
        answers={"symptom:shortness_of_breath": "no"},
    )
    result = triage_symptoms(request, use_llm=False)
    evidence = result.understanding["response_evidence"]
    assert evidence["model_applied"]
    assert evidence["model_version"] == "sasthosetu-dialogue-v1"
    assert set(evidence["symptoms"]) <= {"fever", "cough", "sore_throat"}
    assert evidence["duration_days"] == 1
    assert result.reported_absent_symptoms == ["shortness_of_breath"]


def test_dialogue_cannot_choose_unreported_symptoms_or_hold_an_emergency():
    note = "বুকে ব্যথা, শ্বাস নিতে কষ্ট"
    with patch("app.ai.follow_up.scores", side_effect=AssertionError("Emergency used ranker")):
        reply = next_questions(note)
        assert reply["status"] == "emergency"
        assert not reply["questions"]
    entities = extract("জ্বর, কাশি")
    with patch("app.ai.dialogue.scores", return_value={"urinary": 1, "breathing": 0.8}):
        evidence = response_evidence("জ্বর, কাশি", entities, 25, {})
    assert evidence["symptoms"] == ["cough", "fever"]


def test_trained_question_model_only_scores_requested_candidates():
    presentation = dialogue_input("কাশি ও জ্বর", ["cough", "fever"], [], 28, None, {})
    result = scores("question", presentation, {"symptom:shortness_of_breath", "duration"})
    assert set(result) == {"symptom:shortness_of_breath", "duration"}
    assert max(result, key=result.get) == "symptom:shortness_of_breath"


def load_tests(loader, tests, pattern):
    """Run the plain test functions too.

    CI runs `python -m unittest discover`, which only collects TestCase
    classes, so these functions were never executed there.
    """
    import inspect
    import unittest

    for name, function in sorted(globals().items()):
        if name.startswith("test_") and inspect.isfunction(function):
            tests.addTest(unittest.FunctionTestCase(function))
    return tests
