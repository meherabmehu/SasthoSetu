import unittest

from app.ai.follow_up import next_questions


def test_fever_questions_are_dengue_and_typhoid_specific():
    result = next_questions("৩ দিন ধরে জ্বর ও শরীর ব্যথা", limit=8)
    ids = {item["id"] for item in result["questions"]}
    assert "dengue_warning_abdomen" in ids
    assert "typhoid_gut" in ids
    assert "chest_onset" not in ids


def test_questions_change_after_answer_and_include_safety_gate():
    first = next_questions("fever and chest pain")
    ids = {item["id"] for item in first["questions"]}
    assert "chest_associated" in ids or "chest_onset" in ids
    answered = next_questions("fever and chest pain", answers={"chest_onset": "no", "chest_associated": "no"})
    assert "chest_onset" not in {item["id"] for item in answered["questions"]}


def test_image_observations_use_same_question_engine():
    result = next_questions("", observed_symptoms=["fever", "rash"], limit=3)
    assert result["symptoms_detected"] == ["fever", "rash"]
    assert result["questions"]


def test_answer_is_applied_to_next_round_and_final_triage():
    from app.modules.symptom_checker.service import triage_symptoms
    from app.schemas.triage import TriageRequest

    answers = {"symptom:shortness_of_breath": "yes"}
    interview = next_questions("chest pain", answers=answers)
    result = triage_symptoms(TriageRequest(symptoms="chest pain", answers=answers))
    assert interview["questions"] == []
    assert interview["safety_flags"] == result.safety_flags
    assert result.triage_level.value == "EMERGENCY"


def test_image_type_selects_questions_without_inventing_symptoms():
    for image_kind, question in (("skin", "skin_change"), ("xray", "cough_features"),
                                 ("eye", "vision_change"), ("oral", "oral_lesion")):
        result = next_questions("", modality="image", image_kind=image_kind, limit=8)
        assert result["symptoms_detected"] == []
        assert question in {item["id"] for item in result["questions"]}


def test_temperature_and_dengue_warning_bypass_interview():
    assert next_questions("fever", temperature_c=40)["questions"] == []
    assert next_questions("fever", answers={"fever_temperature": "104"})["safety_flags"] == [
        "hyperpyrexia"
    ]
    result = next_questions("fever", answers={"dengue_warning_abdomen": "yes"})
    assert result["safety_flags"] == ["reported_warning_sign"]
    assert not result["questions"]


def test_knowledge_base_questions_are_data_driven():
    result = next_questions("burning urination", limit=8)
    assert any(q["id"].startswith("symptom:") for q in result["questions"])
    answered = {"symptom:frequent_urination": "no"}
    result = next_questions("burning urination", answers=answered, limit=8)
    assert "symptom:frequent_urination" not in {q["id"] for q in result["questions"]}


def test_every_question_says_which_tier_it_came_from():
    """A reader, a clinician reviewing a transcript or an auditor has to be
    able to tell a reviewed question from a generated one."""
    result = next_questions("burning urination", limit=8)
    for question in result["questions"]:
        assert question["question_basis"] in {
            "curated_interview",
            "condition_knowledge_base",
            "generated_corpus",
        }


def test_the_data_basis_lists_only_the_sources_that_contributed():
    """A blank entry would read as a missing basis rather than an unused
    one, and every question must have a basis to point at."""
    result = next_questions("burning urination", limit=8)
    assert all(basis for basis in result["data_basis"])
    bases = {question["question_basis"] for question in result["questions"]}
    assert "SasthoSetu condition knowledge base" in result["data_basis"]
    if "generated_corpus" in bases:
        assert "generated multilingual question corpus" in result["data_basis"]
    else:
        assert "generated multilingual question corpus" not in result["data_basis"]


def test_a_generated_question_never_displaces_a_reviewed_one():
    result = next_questions("itching all over the body", limit=8)
    reviewed = [
        question for question in result["questions"]
        if question["question_basis"] != "generated_corpus"
    ]
    generated = [
        question for question in result["questions"]
        if question["question_basis"] == "generated_corpus"
    ]
    assert reviewed
    assert generated
    # The generated tier comes last in the list it was returned in.
    ids = [question["id"] for question in result["questions"]]
    assert ids.index(generated[0]["id"]) > max(
        ids.index(question["id"]) for question in reviewed
    )


def load_tests(loader, suite, pattern):
    # CI uses unittest discovery. Keep the same cases runnable with pytest.
    for name, test in sorted(globals().items()):
        if name.startswith("test_") and callable(test):
            suite.addTest(unittest.FunctionTestCase(test))
    return suite
