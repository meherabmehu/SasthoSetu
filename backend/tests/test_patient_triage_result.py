from app.ai.follow_up import next_questions


def test_fever_with_abdominal_pain_asks_progression_and_gives_one_care_instruction():
    from app.modules.symptom_checker.service import triage_symptoms
    from app.schemas.triage import TriageRequest

    note = "দুই দিন ধরে জ্বর, পেট ব্যথা"
    answers = {"dengue_warning_abdomen": "no"}
    interview = next_questions(note, answers=answers)
    assert [question["id"] for question in interview["questions"]] == ["abdominal_progression"]
    result = triage_symptoms(TriageRequest(
        symptoms=note, answers={**answers, "abdominal_progression": "no"},
    ), use_llm=False)
    assert result.triage_level.value == "GP_VISIT"
    assert result.possible_condition_bn == "জ্বরের সঙ্গে পেটব্যথা"
    assert "আজই" in result.advice_bn
    assert result.is_underdetermined and not result.differential
    assert not result.urgent_in_person
    assert [reference["id"] for reference in result.evidence_sources] == ["nhs_abdominal_pain"]

    urgent = triage_symptoms(TriageRequest(
        symptoms=note, answers={**answers, "abdominal_progression": "yes"},
    ), use_llm=False)
    assert urgent.urgent_in_person and urgent.triage_level.value == "SPECIALIST"
    assert urgent.differential == []


def test_patient_result_gates_named_causes_and_keeps_only_one_advice():
    from app.modules.symptom_checker.service import triage_symptoms
    from app.schemas.triage import TriageRequest

    presentations = (
        "পেট ব্যথা এবং বমি", "ঘন ঘন প্রস্রাব, অতিরিক্ত পিপাসা",
        "তিন দিন ধরে জ্বর, শরীর ব্যথা, চোখে ব্যথা",
        "এক মাস ধরে কাশি, ওজন কমছে, রাতে ঘাম", "বুকে ব্যথা, শ্বাস নিতে কষ্ট",
    )
    for note in presentations:
        result = triage_symptoms(TriageRequest(symptoms=note), use_llm=False)
        for candidate in result.differential:
            assert not candidate["advice_en"] and not candidate["advice_bn"]
        if result.safety_flags:
            assert result.triage_level.value == "EMERGENCY"
            assert not result.differential


def test_urination_and_thirst_are_recorded_as_separate_symptoms():
    from app.ai.extraction import extract

    assert set(extract("ঘন ঘন প্রস্রাব, অতিরিক্ত পিপাসা").symptoms) == {
        "frequent_urination", "excessive_thirst",
    }
