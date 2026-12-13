import unittest

from app.ai.follow_up import next_questions


def test_fever_with_body_ache_prioritizes_warning_signs():
    result = next_questions("৩ দিন ধরে জ্বর ও শরীর ব্যথা", limit=8)
    ids = {item["id"] for item in result["questions"]}
    assert "dengue_warning_abdomen" in ids
    assert ids == {"dengue_warning_abdomen"}


def test_questions_change_after_answer_and_include_safety_gate():
    first = next_questions("fever and chest pain")
    ids = {item["id"] for item in first["questions"]}
    assert ids == {"symptom:shortness_of_breath"}
    answered = next_questions("fever and chest pain", answers={"symptom:shortness_of_breath": "no"})
    assert [item["id"] for item in answered["questions"]] == ["duration"]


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
    for image_kind, question in (("skin", "skin_change"), ("xray", "symptom:shortness_of_breath"),
                                 ("eye", "vision_change"), ("oral", "oral_lesion")):
        result = next_questions("", modality="image", image_kind=image_kind, limit=8)
        assert result["symptoms_detected"] == []
        assert question in {item["id"] for item in result["questions"]}


def test_image_interview_keeps_questions_for_other_reported_symptoms():
    image = {"modality": "image", "image_kind": "skin"}
    result = next_questions("burning urination", **image)
    assert [item["id"] for item in result["questions"]] == ["skin_change"]

    result = next_questions("burning urination", answers={"skin_change": "two days"}, **image)
    symptom_interview = next_questions("burning urination")
    assert symptom_interview["questions"]
    assert result["questions"] == symptom_interview["questions"]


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


def test_simple_fever_and_cough_check_breathing_then_missing_duration_across_modalities():
    for note, modality in (("fever and cough", "text"), ("জ্বর ও কাশি", "voice"),
                           ("jor ar kashi", "record"), ("three days of fever and cough", "form")):
        result = next_questions(note, modality=modality, limit=8)
        assert [q["id"] for q in result["questions"]] == ["symptom:shortness_of_breath"]
        for answer in ("no", "unknown"):
            answers = {"symptom:shortness_of_breath": answer}
            result = next_questions(note, modality=modality, answers=answers)
            if modality != "form":
                assert [q["id"] for q in result["questions"]] == ["duration"]
                invalid = next_questions(note, modality=modality, answers={**answers, "duration": "later"})
                assert invalid["invalid_answer_id"] == "duration"
            assert next_questions(note, modality=modality, answers={**answers, "duration": "2 days"})[
                "complete_enough_for_triage"
            ]


def test_already_reported_breathing_information_is_not_asked_again():
    assert [item["id"] for item in next_questions("fever and cough, no shortness of breath")["questions"]] == [
        "duration"
    ]
    result = next_questions("fever and cough, shortness of breath")
    assert not result["questions"]
    assert result["safety_flags"]


def test_common_duration_answers_finish_the_interview():
    from app.ai.extraction import extract

    for answer, days in (("আজ থেকে", 0), ("কাল থেকে", 1), ("গতকাল থেকে", 1),
                         ("kal theke", 1), ("৩ ঘন্টা", 0), ("48 hours", 2)):
        assert extract(answer).duration_days == days
        result = next_questions("জ্বর ও কাশি", answers={
            "symptom:shortness_of_breath": "no", "duration": answer,
        })
        assert result["complete_enough_for_triage"]
        assert result["invalid_answer_id"] is None
        assert not result["questions"]


def test_bare_number_answers_count_as_days_in_duration_fields():
    from app.ai.extraction import extract
    from app.ai.follow_up import apply_interview_answers

    for answer in ("2", "২"):
        for question in ("duration", "skin_change"):
            entities = extract("rash")
            apply_interview_answers(entities, {question: answer})
            assert entities.duration_days == 2
        result = next_questions("জ্বর ও কাশি", answers={
            "symptom:shortness_of_breath": "no", "duration": answer,
        })
        assert result["complete_enough_for_triage"]
        assert result["invalid_answer_id"] is None


def test_cough_without_fever_checks_for_breathlessness_first():
    assert [question["id"] for question in next_questions("কাশি")["questions"]] == [
        "symptom:shortness_of_breath"
    ]
    result = next_questions("কাশি", answers={"symptom:shortness_of_breath": "no"})
    assert [question["id"] for question in result["questions"]] == ["duration"]


def test_pain_follow_up_uses_location_and_escalates_confirmed_sudden_severe_onset():
    for note, key, flag in (
        ("মাথা ব্যথা", "headache_rapid_onset", "sudden_severe_headache"),
        ("পেট ব্যথা", "sudden_severe_abdominal_pain", "sudden_severe_abdominal_pain"),
    ):
        assert next_questions(note)["questions"][0]["id"] == key
        response = next_questions(note, answers={key: "yes"})
        assert response["status"] == "emergency"
        assert flag in response["safety_flags"]
        assert not response["questions"]
        remaining = next_questions(note, answers={key: "no"})["questions"]
        assert not any(question["id"] == key for question in remaining)
    assert next_questions("তীব্র মাথাব্যথা")["status"] == "follow_up"


def test_age_and_symptom_context_change_the_next_question():
    breathing = {"symptom:shortness_of_breath": "no"}
    presentation = "জ্বর ও কাশি"
    for age, question in ((3, "child_fever_intake"), (29, "duration"),
                          (72, "older_respiratory_context")):
        response = next_questions(presentation, age_years=age, answers=breathing)
        assert [item["id"] for item in response["questions"]] == [question]
    for modality, context in (("text", None), ("voice", None), ("image", "skin")):
        response = next_questions("পাতলা পায়খানা", age_years=4, modality=modality, image_kind=context,
                                  answers={"symptom:bloody_stool": "no"})
        assert response["questions"][0]["id"] == "child_gut_intake"


def test_confirmed_age_specific_concern_requires_clinical_review():
    from app.modules.symptom_checker.service import triage_symptoms
    from app.schemas.triage import TriageRequest

    result = triage_symptoms(TriageRequest(
        symptoms="cough", age_years=72,
        answers={"symptom:shortness_of_breath": "no", "older_respiratory_context": "yes"},
    ))
    assert result.needs_doctor and result.recommended_specialty == "General Physician"
    child = triage_symptoms(TriageRequest(
        symptoms="diarrhea", age_years=4, answers={"child_gut_intake": "yes"},
    ))
    assert child.needs_doctor and child.recommended_specialty == "Paediatrics"
    assert not child.safety_flags


def test_later_relevant_information_can_trigger_one_more_question():
    result = next_questions("fever", answers={"duration": "3 days"})
    assert [q["id"] for q in result["questions"]] == ["dengue_warning_abdomen"]
    assert not next_questions(
        "fever", answers={"duration": "3 days", "dengue_warning_abdomen": "unknown"}
    )["questions"]


def test_independent_warning_checks_are_not_cut_off_after_two_answers():
    note = "chest pain, vomiting and diarrhea"
    answers = {}
    for expected in ("symptom:shortness_of_breath", "symptom:blood_vomiting", "symptom:bloody_stool"):
        result = next_questions(note, answers=answers)
        assert [q["id"] for q in result["questions"]] == [expected]
        answers[expected] = "no"
    assert [q["id"] for q in next_questions(note, answers=answers)["questions"]] == ["duration"]
    assert next_questions(note, answers={**answers, "duration": "unknown"})["complete_enough_for_triage"]


def test_fever_warning_answer_prevents_repeating_the_bleeding_checks():
    note = "high fever, vomiting and diarrhea"
    assert next_questions(note)["questions"][0]["id"] == "dengue_warning_abdomen"
    result = next_questions(note, answers={"dengue_warning_abdomen": "no", "duration": "2 days"})
    assert [question["id"] for question in result["questions"]] == ["diarrhea_hydration"]


def test_emergency_answer_ends_the_interview_even_with_more_checks_available():
    result = next_questions(
        "chest pain, vomiting and diarrhea", answers={"symptom:shortness_of_breath": "yes"}
    )
    assert result["status"] == "emergency"
    assert not result["questions"]


def test_the_corpus_is_not_used_to_repeat_already_reported_symptoms():
    result = next_questions("itching all over the body", answers={"skin_change": "2 days"})
    assert not result["questions"]


def test_other_common_presentations_do_not_share_the_fever_interview():
    for note, expected in (
        ("diarrhea", "symptom:bloody_stool"),
        ("vomiting", "symptom:blood_vomiting"),
        ("itching", "skin_change"),
        ("back pain", "symptom:joint_pain"),
    ):
        result = next_questions(note, limit=8)
        assert [q["id"] for q in result["questions"]] == [expected]
        follow_up = next_questions(note, answers={expected: "unknown"})["questions"]
        assert [q["id"] for q in follow_up] == ["duration"]


def test_known_patterns_can_finish_with_no_question():
    assert not next_questions("anxiety and insomnia for 2 days")["questions"]
    assert not next_questions("diarrhea for 2 days, no blood in stool")["questions"]


def test_unrecognized_text_has_one_clarification_then_a_clear_outcome():
    for note in ("not feeling right", "bhalo lagche na", "ভালো লাগছে না"):
        initial = next_questions(note)
        assert initial["status"] == "needs_clarification"
        assert [q["id"] for q in initial["questions"]] == ["clarify_symptom"]
        unclear = next_questions(note, answers={"clarify_symptom": "still unsure"})
        assert unclear["status"] == "insufficient_information"
        assert not unclear["complete_enough_for_triage"]
        assert not unclear["questions"]
        clear = next_questions(note, answers={"clarify_symptom": "chest pain and difficulty breathing"})
        assert clear["status"] == "emergency"
        assert clear["safety_flags"]


def test_ml_features_include_confirmed_symptoms_with_the_same_feature_shape():
    import pandas as pd

    from app.ai.extraction import extract
    from app.ai.features import SYMPTOM_INDEX, clinical_feature_matrix
    from app.ai.follow_up import apply_interview_answers

    note = "fever"
    original = clinical_feature_matrix(pd.DataFrame([{"text": note, "age": 30}]))
    entities = extract(note)
    apply_interview_answers(entities, {"symptom:shortness_of_breath": "yes"})
    updated = clinical_feature_matrix(pd.DataFrame([
        {"text": note, "age": 30, "interview_entities": entities},
    ]))
    index = SYMPTOM_INDEX["shortness_of_breath"]
    assert updated.shape == original.shape
    assert original[0, index] == 0 and updated[0, index] == 1


def test_interview_invariants_for_every_condition_in_the_knowledge_base():
    from app.ai.conditions import CONDITIONS
    from app.ai.extraction import extract
    from app.ai.lexicon import SYMPTOMS

    for name, condition in CONDITIONS.items():
        symptoms = [key for key in condition["supporting"] if key in SYMPTOMS]
        for observed in (symptoms[:1], symptoms):
            answers = {}
            for _ in range(12):
                result = next_questions("", observed_symptoms=observed, answers=answers, limit=8)
                questions = result["questions"]
                assert len(questions) <= 1, name
                if result["safety_flags"]:
                    assert not questions, name
                if not questions:
                    assert result["complete_enough_for_triage"], name
                    break
                question = questions[0]
                key = question["id"]
                assert key not in answers and key.removeprefix("symptom:") not in observed, name
                if question["question_basis"] == "condition_knowledge_base":
                    assert key.removeprefix("symptom:") in extract(question["text_en"]).symptoms, name
                    assert key.removeprefix("symptom:") in extract(question["text_bn"]).symptoms, name
                answers[key] = "yes" if key.startswith("symptom:") else "unknown"
            else:
                raise AssertionError(f"The interview did not finish for {name}")


def load_tests(loader, suite, pattern):
    # CI uses unittest discovery. Keep the same cases runnable with pytest.
    for name, test in sorted(globals().items()):
        if name.startswith("test_") and callable(test):
            suite.addTest(unittest.FunctionTestCase(test))
    return suite
