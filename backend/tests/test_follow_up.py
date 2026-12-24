import unittest

from app.ai.follow_up import next_questions


def _answer(question):
    if question["kind"] == "number":
        return "30"
    if question["kind"] == "duration":
        return "2 days"
    values = [option["value"] for option in question["options"]]
    return "no" if "no" in values else (values[0] if values else "none")


def _finish(note, answers=None, **options):
    """Answer every remaining question and return (asked ids, final result)."""
    answers = dict(answers or {})
    asked = []
    for _ in range(24):
        result = next_questions(note, answers=answers, **options)
        if not result["questions"]:
            return asked, result
        question = result["questions"][0]
        asked.append(question["id"])
        answers[question["id"]] = _answer(question)
    raise AssertionError(f"interview did not finish: {asked}")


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
    # Sweating with chest pain is itself a danger sign, so it is checked next.
    assert [item["id"] for item in answered["questions"]] == ["symptom:sweating"]
    answered = next_questions("fever and chest pain", answers={
        "symptom:shortness_of_breath": "no", "symptom:sweating": "no"})
    # Once the danger checks are answered, the doctor-style history starts.
    assert [item["id"] for item in answered["questions"]] == ["age"]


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
    asked, _ = _finish("burning urination", answers={"sex": "male"}, **image)
    assert "skin_change" in asked
    # The upload adds its own question; it does not replace the urinary checks.
    assert "symptom:fever" in asked


def test_temperature_and_dengue_warning_bypass_interview():
    assert next_questions("fever", temperature_c=40)["questions"] == []
    assert next_questions("fever", answers={"fever_temperature": "104"})["safety_flags"] == [
        "hyperpyrexia"
    ]
    result = next_questions("fever", answers={"dengue_warning_abdomen": "yes"})
    assert result["safety_flags"] == ["reported_warning_sign"]
    assert not result["questions"]


def test_knowledge_base_questions_are_data_driven():
    # A man is not asked about pregnancy, and an answered check is not repeated.
    asked, _ = _finish("burning urination", answers={"sex": "male"})
    assert "pregnant" not in asked and "symptom:fever" in asked
    asked, _ = _finish("burning urination", answers={"sex": "male", "symptom:fever": "no"})
    assert "symptom:fever" not in asked and "hx:urine:flank" not in asked


def test_every_question_says_which_tier_it_came_from():
    """A reader, a clinician reviewing a transcript or an auditor has to be
    able to tell a reviewed question from a generated one."""
    result = next_questions("burning urination", limit=8)
    for question in result["questions"]:
        assert question["question_basis"] in {
            "history_template",
            "curated_interview",
            "condition_knowledge_base",
            "generated_corpus",
        }


def test_the_data_basis_lists_only_the_sources_that_contributed():
    """A blank entry would read as a missing basis rather than an unused
    one, and every question must have a basis to point at."""
    labels = {
        "history_template": "doctor-style history template",
        "condition_knowledge_base": "SasthoSetu condition knowledge base",
        "curated_interview": "curated interview",
    }
    answers = {}
    for _ in range(12):
        result = next_questions("burning urination", answers=answers)
        if not result["questions"]:
            break
        assert all(basis for basis in result["data_basis"])
        question = result["questions"][0]
        assert labels[question["question_basis"]] in result["data_basis"]
        assert "generated multilingual question corpus" not in result["data_basis"]
        answers[question["id"]] = _answer(question)


def test_simple_fever_and_cough_check_breathing_then_missing_duration_across_modalities():
    for note, modality in (("fever and cough", "text"), ("জ্বর ও কাশি", "voice"),
                           ("jor ar kashi", "record"), ("three days of fever and cough", "form")):
        # A voice note is asked the danger signs first, since speech can be misheard.
        heard = {"voice_danger_screen": "no"} if modality == "voice" else {}
        if heard:
            first = next_questions(note, modality=modality, limit=8)
            assert first["questions"][0]["id"] == "voice_danger_screen"
        result = next_questions(note, modality=modality, answers=heard, limit=8)
        assert [q["id"] for q in result["questions"]] == ["symptom:shortness_of_breath"]
        for answer in ("no", "unknown"):
            answers = {**heard, "symptom:shortness_of_breath": answer}
            result = next_questions(note, modality=modality, answers=answers)
            assert [q["id"] for q in result["questions"]] == ["age"]
            if modality != "form":
                invalid = next_questions(note, modality=modality, answers={**answers, "duration": "later"})
                assert invalid["invalid_answer_id"] == "duration"
            asked, final = _finish(note, answers={**answers, "duration": "2 days"}, modality=modality)
            assert final["complete_enough_for_triage"]
            assert "duration" not in asked and "symptom:shortness_of_breath" not in asked


def test_already_reported_breathing_information_is_not_asked_again():
    asked, _ = _finish("fever and cough, no shortness of breath")
    assert "symptom:shortness_of_breath" not in asked
    result = next_questions("fever and cough, shortness of breath")
    assert not result["questions"]
    assert result["safety_flags"]


def test_common_duration_answers_finish_the_interview():
    from app.ai.extraction import extract

    for answer, days in (("আজ থেকে", 0), ("কাল থেকে", 1), ("গতকাল থেকে", 1),
                         ("kal theke", 1), ("৩ ঘন্টা", 0), ("48 hours", 2)):
        assert extract(answer).duration_days == days
        answers = {"symptom:shortness_of_breath": "no", "duration": answer}
        result = next_questions("জ্বর ও কাশি", answers=answers)
        assert result["invalid_answer_id"] is None
        asked, final = _finish("জ্বর ও কাশি", answers=answers)
        assert "duration" not in asked
        assert final["complete_enough_for_triage"]


def test_bare_number_answers_count_as_days_in_duration_fields():
    from app.ai.extraction import extract
    from app.ai.follow_up import apply_interview_answers

    for answer in ("2", "২"):
        for question in ("duration", "skin_change"):
            entities = extract("rash")
            apply_interview_answers(entities, {question: answer})
            assert entities.duration_days == 2
        answers = {"symptom:shortness_of_breath": "no", "duration": answer}
        assert next_questions("জ্বর ও কাশি", answers=answers)["invalid_answer_id"] is None
        asked, final = _finish("জ্বর ও কাশি", answers=answers)
        assert "duration" not in asked and final["complete_enough_for_triage"]


def test_cough_without_fever_checks_for_breathlessness_first():
    assert [question["id"] for question in next_questions("কাশি")["questions"]] == [
        "symptom:shortness_of_breath"
    ]
    result = next_questions("কাশি", answers={"symptom:shortness_of_breath": "no"})
    assert [question["id"] for question in result["questions"]] == ["age"]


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
    age_questions = {"child_fever_intake", "older_respiratory_context"}
    for age, question in ((3, "child_fever_intake"), (29, None), (72, "older_respiratory_context")):
        response = next_questions(presentation, age_years=age, answers=breathing)
        ids = [item["id"] for item in response["questions"]]
        if question:
            assert ids == [question]
        else:
            # An adult gets no age-specific question.
            assert len(ids) == 1 and ids[0] not in age_questions
    for modality, context in (("text", None), ("voice", None), ("image", "skin")):
        heard = {"voice_danger_screen": "no"} if modality == "voice" else {}
        response = next_questions("পাতলা পায়খানা", age_years=4, modality=modality, image_kind=context,
                                  answers={**heard, "symptom:bloody_stool": "no"})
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
    asked, final = _finish("fever", answers={"duration": "3 days", "dengue_warning_abdomen": "unknown"})
    assert "dengue_warning_abdomen" not in asked and final["complete_enough_for_triage"]


def test_independent_warning_checks_are_not_cut_off_after_two_answers():
    note = "chest pain, vomiting and diarrhea"
    answers = {}
    for expected in ("symptom:shortness_of_breath", "symptom:blood_vomiting", "symptom:bloody_stool"):
        result = next_questions(note, answers=answers)
        assert [q["id"] for q in result["questions"]] == [expected]
        answers[expected] = "no"
    asked, final = _finish(note, answers=answers)
    assert asked[:2] == ["symptom:sweating", "age"]
    assert final["complete_enough_for_triage"]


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
    asked, _ = _finish("itching all over the body", answers={"skin_change": "2 days"})
    assert not {"symptom:itching", "symptom:rash", "symptom:skin_rash", "skin_change"} & set(asked)


def test_other_common_presentations_do_not_share_the_fever_interview():
    for note, expected in (
        ("diarrhea", "symptom:bloody_stool"),
        ("vomiting", "symptom:blood_vomiting"),
        ("back pain", "hx:msk:numbness"),
    ):
        asked, _ = _finish(note)
        assert expected in asked, (note, asked)
        assert "dengue_warning_abdomen" not in asked
        assert "symptom:joint_pain" not in asked


def test_known_patterns_can_finish_with_no_question():
    for note in ("anxiety and insomnia for 2 days", "diarrhea for 2 days, no blood in stool"):
        asked, final = _finish(note, age_years=30)
        assert final["status"] == "ready" and final["complete_enough_for_triage"]
        assert "duration" not in asked and "symptom:bloody_stool" not in asked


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
            for _ in range(24):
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
