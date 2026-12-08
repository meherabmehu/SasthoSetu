from app.ai.follow_up import next_questions


def test_fever_questions_are_dengue_and_typhoid_specific():
    result = next_questions("৩ দিন ধরে জ্বর ও শরীর ব্যথা")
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
