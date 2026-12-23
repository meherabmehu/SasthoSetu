# -*- coding: utf-8 -*-
"""The doctor-style history: templates, ordering, cap and escalation."""
import unittest

from app.ai.extraction import extract
from app.ai.smart_questions import MAX_SERIOUS_QUESTIONS, MAX_SMART_QUESTIONS


class LexiconAndMappingTests(unittest.TestCase):
    def test_common_chest_and_urine_wordings_are_understood(self):
        for text in ("bukay betha", "buker betha"):
            self.assertIn("chest_pain", extract(text).symptoms, text)
        for text in ("prosrabe jala", "প্রস্রাবে জ্বালা", "প্রস্রাবে জ্বালাপোড়া"):
            self.assertIn("burning_urination", extract(text).symptoms, text)

    def test_body_part_swelling_is_not_read_as_general_swelling(self):
        # Found by the synthetic interview cases: "joint swelling" became
        # oedema, so the patient got kidney and heart questions.
        self.assertEqual(["joint_pain"], extract("I have joint swelling").symptoms)
        self.assertEqual(["toothache"], extract("মাড়ি ফুলে গেছে").symptoms)
        self.assertEqual(["swelling"], extract("শরীর ফুলে যাচ্ছে").symptoms)
        self.assertEqual(["swelling_legs"], extract("পা ফুলে গেছে").symptoms)
        # A danger sign inside a longer phrase still wins.
        self.assertIn("blood_vomiting", extract("রক্ত বমি").symptoms)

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

    def test_not_sure_is_accepted_for_every_choice_question(self):
        from app.ai.follow_up import next_questions
        from app.ai.history_taking import REGISTRY

        for key, question in REGISTRY.items():
            if question.options:
                self.assertIn("unknown", {o["value"] for o in question.options}, key)
        result = next_questions("pet betha", age_years=30, answers={"sex": "unknown"})
        self.assertNotIn("sex", [q["id"] for q in result["questions"]])


def _default_answer(question):
    if question["kind"] == "number":
        return "4" if question["id"] == "hx:preg:months" else "30"
    if question["kind"] == "duration":
        return "3 days"
    values = [option["value"] for option in question["options"]]
    if "no" in values:
        return "no"
    return values[0] if values else "none"


def _journey(note, *, age_years=None, answers=None, observed=None, max_turns=24):
    from app.ai.follow_up import next_questions

    answers = dict(answers or {})
    asked = []
    result = None
    for _ in range(max_turns):
        result = next_questions(note, answers=answers, age_years=age_years, observed_symptoms=observed)
        if not result["questions"]:
            return asked, result, answers
        question = result["questions"][0]
        asked.append(question)
        answers[question["id"]] = _default_answer(question)
    raise AssertionError(f"interview did not finish for {note!r}: {[q['id'] for q in asked]}")


def _non_safety(asked):
    """The questions asked to find the cause: not danger checks, not urgency checks."""
    from app.ai.history_taking import SAFETY_PRIORITY

    return [q for q in asked if q["priority"] < SAFETY_PRIORITY and not q.get("urgency_check")]


class InterviewFlowTests(unittest.TestCase):
    def test_full_interview_is_capped_at_five(self):
        from app.ai.history_taking import TEMPLATES
        from app.ai.lexicon import SYMPTOMS
        from app.ai.safety import check_red_flags

        for template in TEMPLATES.values():
            trigger = next((s for s in sorted(template.triggers) if not check_red_flags([s])), None)
            if trigger is None:
                continue
            note = SYMPTOMS[trigger]["en"][0]
            asked, result, _ = _journey(note)
            if result["status"] == "emergency":
                continue
            count = len(_non_safety(asked))
            self.assertLessEqual(count, MAX_SMART_QUESTIONS, (note, [q["id"] for q in asked]))

    def test_safety_questions_come_first(self):
        from app.ai.history_taking import SAFETY_PRIORITY

        asked, _, _ = _journey("jor ar matha betha")
        self.assertGreaterEqual(asked[0]["priority"], SAFETY_PRIORITY)
        self.assertIn(asked[0]["id"], {"dengue_warning_abdomen", "headache_rapid_onset"})

    def test_age_answer_parsing(self):
        from app.ai.follow_up import next_questions
        from app.ai.history_taking import parse_age

        self.assertEqual(35, parse_age("৩৫"))
        self.assertEqual(35, parse_age("35 bochor"))
        self.assertIsNone(parse_age("abc"))
        self.assertIsNone(parse_age("200"))
        self.assertEqual("age", next_questions("pet betha", answers={"age": "abc"})["invalid_answer_id"])
        months = next_questions("masik bondho", answers={"age": "25", "hx:preg:months": "30"})
        self.assertEqual("hx:preg:months", months["invalid_answer_id"])

    def test_pregnancy_in_note_is_not_asked(self):
        asked, _, _ = _journey("আমি গর্ভবতী, পেটে ব্যথা", answers={"sex": "female", "age": "25"})
        self.assertNotIn("pregnant", [q["id"] for q in asked])

    def test_form_age_wins_and_skips_age_question(self):
        from app.ai.extraction import extract
        from app.ai.history_taking import interview_age

        self.assertEqual(40, interview_age(40, extract("pet betha"), {"age": "20"}))
        asked, _, _ = _journey("pet betha", age_years=40)
        self.assertNotIn("age", [q["id"] for q in asked])

    def test_safety_survives_the_cap(self):
        from app.ai.follow_up import next_questions

        asked, _, answers = _journey("matha betha")
        self.assertLessEqual(len(_non_safety(asked)), MAX_SMART_QUESTIONS)
        answers["symptom:vomiting"] = "yes"
        follow = next_questions("matha betha", answers=answers)
        self.assertEqual(["symptom:blood_vomiting"], [q["id"] for q in follow["questions"]])

    def test_back_pain_never_asks_knee_pain(self):
        asked, _, _ = _journey("komor betha")
        self.assertNotIn("symptom:joint_pain", [q["id"] for q in asked])

    def test_progress_counts_questions(self):
        from app.ai.follow_up import next_questions

        # Back pain opens with its danger question, which is not one of the five.
        danger = next_questions("komor betha")
        self.assertEqual("hx:msk:numbness", danger["questions"][0]["id"])
        self.assertEqual({"asked": 0, "cap": MAX_SMART_QUESTIONS, "limit": MAX_SMART_QUESTIONS,
                          "counts": False, "careful": False},
                         danger["progress"])
        first = next_questions("komor betha", answers={"hx:msk:numbness": "no"})
        self.assertEqual({"asked": 1, "cap": MAX_SMART_QUESTIONS, "limit": MAX_SMART_QUESTIONS,
                          "counts": True, "careful": False},
                         first["progress"])
        key = first["questions"][0]["id"]
        second = next_questions("komor betha", answers={"hx:msk:numbness": "no", key: _default_answer(first["questions"][0])})
        self.assertEqual(2, second["progress"]["asked"])

    def test_age_is_asked_early_and_used(self):
        asked, _, _ = _journey("pet betha")
        ids = [q["id"] for q in asked]
        self.assertIn("age", ids[:3])

    def test_the_knowledge_base_chooses_the_complaint_questions(self):
        # Fever with headache fits several causes; the questions that tell
        # them apart are the knowledge base's symptom questions.
        asked, _, _ = _journey("jor ar matha betha", age_years=30)
        self.assertIn("condition_knowledge_base", {q["question_basis"] for q in asked})


_RANK = {"SELF_CARE": 0, "TELECONSULT": 1, "GP_VISIT": 2, "SPECIALIST": 3, "EMERGENCY": 4}


def _triage(symptoms, answers=None, age_years=None):
    from app.modules.symptom_checker.service import triage_symptoms
    from app.schemas.triage import TriageRequest

    return triage_symptoms(TriageRequest(symptoms=symptoms, answers=answers or {}, age_years=age_years), use_llm=False)


class EscalationTests(unittest.TestCase):
    def test_pressure_chest_pain_spreading_to_arm_is_emergency(self):
        result = _triage("buke betha", {"hx:chest:character": "pressure", "hx:chest:radiation": "yes"})
        self.assertEqual("EMERGENCY", result.triage_level.value)
        self.assertIn("cardiac_chest_pain", result.safety_flags)

    def test_sharp_chest_pain_without_spread_is_not_escalated_by_history(self):
        result = _triage("buke betha", {"hx:chest:character": "sharp", "hx:chest:radiation": "no"})
        self.assertNotIn("cardiac_chest_pain", result.safety_flags)

    def test_headache_with_stiff_neck_and_fever_is_emergency(self):
        result = _triage("matha betha ar jor", {"symptom:stiff_neck": "yes"})
        self.assertEqual("EMERGENCY", result.triage_level.value)
        self.assertIn("meningitis_signs", result.safety_flags)

    def test_kidney_infection_pattern_is_urgent(self):
        result = _triage("prosrabe jala ar jor", {"hx:urine:flank": "yes"})
        self.assertGreaterEqual(_RANK[result.triage_level.value], _RANK["GP_VISIT"])
        self.assertTrue(result.urgent_in_person)
        self.assertIn("kidney_infection_signs", [f["code"] for f in result.history_findings])

    def test_long_cough_recommends_tb_test(self):
        result = _triage("kashi", {"duration": "20 days"})
        self.assertIn("tb_screen", [f["code"] for f in result.history_findings])
        self.assertGreaterEqual(_RANK[result.triage_level.value], _RANK["GP_VISIT"])
        self.assertIn("TB", result.advice)

    def test_pregnant_with_abdominal_pain_is_emergency(self):
        result = _triage("pet betha", {"sex": "female", "age": "26", "pregnant": "yes"})
        self.assertEqual("EMERGENCY", result.triage_level.value)
        self.assertIn("pregnancy_danger", result.safety_flags)

    def test_back_pain_with_numb_legs_is_emergency(self):
        result = _triage("komor betha", {"hx:msk:numbness": "yes"})
        self.assertEqual("EMERGENCY", result.triage_level.value)

    def test_interview_stops_when_an_answer_reveals_an_emergency(self):
        from app.ai.follow_up import next_questions

        result = next_questions("buke betha", answers={
            "symptom:shortness_of_breath": "no", "hx:chest:character": "pressure", "hx:chest:radiation": "yes",
        })
        self.assertEqual("emergency", result["status"])
        self.assertEqual([], result["questions"])

    def test_answers_never_lower_urgency(self):
        notes = ("jor", "kashi", "matha betha", "pet betha", "komor betha", "gola betha",
                 "chulkani", "prosrabe jala", "matha ghurche", "durbol lagche")
        benign = {"severity": "mild", "course": "better"}
        from app.ai.history_taking import REGISTRY

        for key, question in REGISTRY.items():
            if any(option["value"] == "no" for option in question.options):
                benign.setdefault(key, "no")
        for note in notes:
            before = _RANK[_triage(note).triage_level.value]
            after = _RANK[_triage(note, benign).triage_level.value]
            self.assertGreaterEqual(after, before, note)

    def test_history_block_lists_answers_bilingually(self):
        result = _triage("komor betha", {"severity": "severe", "hx:msk:injury": "no"})
        self.assertEqual({"severity", "hx:msk:injury"}, {item["id"] for item in result.history})
        severity = next(item for item in result.history if item["id"] == "severity")
        self.assertTrue(severity["answer_bn"] and severity["question_bn"])
        self.assertGreaterEqual(_RANK[result.triage_level.value], _RANK["GP_VISIT"])


class SyntheticEvaluationTests(unittest.TestCase):
    def test_report_meets_targets(self):
        import json
        from pathlib import Path

        path = Path(__file__).resolve().parents[1] / "app" / "modules" / "docs" / "history_interview_evaluation.json"
        report = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual("synthetic", report["scope"])
        self.assertGreaterEqual(report["cases"], 300)
        for key in ("cap_respected_rate", "repeat_free_rate", "safety_first_rate",
                    "never_lowered_rate", "red_flag_emergency_rate", "min_level_met_rate",
                    "finding_met_rate"):
            self.assertEqual(1.0, report[key], key)
        self.assertEqual(0.0, report["benign_false_emergency_rate"])
        self.assertNotIn("essential_coverage", report)
        self.assertEqual(MAX_SMART_QUESTIONS, report["cap"])
        self.assertEqual(MAX_SERIOUS_QUESTIONS, report["serious_cap"])
        # Cause-finding questions stay within the cap, or the serious cap when a
        # serious illness is suspected (cap_respected_rate above). Urgency checks
        # are never capped, but there are only ever a few of them.
        self.assertLessEqual(report["max_non_safety_questions"], MAX_SERIOUS_QUESTIONS + 2)
        # The web interview asks the danger checks on one page, then one at a time.
        self.assertEqual(1.0, report["grouped_not_less_urgent_rate"])
        self.assertEqual(1.0, report["grouped_finding_met_rate"])

    def test_fixed_sample_runs_through_the_engine(self):
        """A small slice of the generated cases, scored live, so the engine and report cannot drift apart."""
        import sys
        from pathlib import Path

        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "ml"))
        from evaluate_history_interview import score_case
        from generate_history_interview_dataset import build_cases

        cases = build_cases()
        sample = [case for index, case in enumerate(cases) if index % 25 == 0]
        self.assertGreater(len(sample), 10)
        for case in sample:
            row = score_case(case)
            self.assertTrue(row["cap_respected"] and row["repeat_free"] and row["never_lowered"], case["case_id"])
            if case["expect_emergency"]:
                self.assertEqual("EMERGENCY", row["final_level"], case["case_id"])

    def test_severity_is_asked_even_when_the_history_is_long(self):
        # A woman of childbearing age with a headache has five basics and a
        # five-question template: severity must still fit inside the cap.
        # (The default answers make the patient a 30-year-old woman.)
        asked, _, answers = _journey("matha betha")
        ids = [q["id"] for q in asked]
        self.assertEqual("female", answers["sex"])
        self.assertIn("pregnant", ids)
        self.assertIn("severity", ids)
        self.assertLessEqual(len(_non_safety(asked)), MAX_SMART_QUESTIONS)

    def test_an_answered_symptom_does_not_push_the_presenting_complaint_aside(self):
        # Found walking the browser: "yes" to fever moved the fever template
        # ahead of the urinary one and the kidney-infection question was cut.
        asked, _, _ = _journey("burning urination", answers={"symptom:fever": "yes"})
        ids = [q["id"] for q in asked]
        self.assertIn("hx:urine:flank", ids)

    def test_danger_answers_in_templates_are_safety_questions(self):
        from app.ai.history_taking import REGISTRY, SAFETY_PRIORITY

        for key in ("hx:msk:numbness", "hx:eye:sudden_loss", "hx:preg:movement"):
            self.assertGreaterEqual(REGISTRY[key].priority, SAFETY_PRIORITY, key)

    def test_showcase_cases_answer_every_question(self):
        from app.modules.docs.evidence import CASES, case_trace

        for case_id in CASES:
            trace = case_trace(case_id)
            self.assertTrue(all(step["answer"] is not None for step in trace["steps"]), case_id)
            self.assertIn(trace["status"], {"ready", "emergency"}, case_id)


class ReviewFindingTests(unittest.TestCase):
    """Defects found by the whole-branch review, each pinned by its failing input."""

    def test_question_completing_a_danger_combination_survives_the_cap(self):
        # stiff neck completes meningitis with fever and headache; sweating
        # completes a cardiac event with chest pain. Both were cut by the cap.
        asked, _, _ = _journey("jor ar matha betha", age_years=30)
        self.assertIn("symptom:stiff_neck", [q["id"] for q in asked])
        asked, _, _ = _journey("buke chap", answers={"hx:chest:character": "pressure", "hx:chest:radiation": "no"})
        self.assertIn("symptom:sweating", [q["id"] for q in asked])

    def test_radiation_is_a_danger_question_once_the_pain_is_pressure_like(self):
        from app.ai.follow_up import next_questions
        from app.ai.history_taking import SAFETY_PRIORITY

        answers = {"hx:chest:character": "pressure"}
        for _ in range(6):
            question = next_questions("buke betha", answers=answers, age_years=50)["questions"][0]
            if question["id"] == "hx:chest:radiation":
                break
            self.assertGreaterEqual(question["priority"], SAFETY_PRIORITY, question["id"])
            answers[question["id"]] = "no"
        self.assertEqual("hx:chest:radiation", question["id"])
        self.assertGreaterEqual(question["priority"], SAFETY_PRIORITY)

    def test_pregnancy_written_in_the_note_counts_for_danger_rules(self):
        for note in ("ami pregnant, pete betha", "আমি গর্ভবতী, পেটে ব্যথা", "I am pregnant, stomach pain"):
            self.assertEqual("EMERGENCY", _triage(note, {"age": "25"}).triage_level.value, note)
        self.assertEqual("EMERGENCY", _triage("I am pregnant and have a headache",
                                              {"severity": "severe"}).triage_level.value)
        # A denial is not a pregnancy.
        self.assertNotEqual("EMERGENCY", _triage("I am not pregnant, stomach pain",
                                                 {"age": "25", "severity": "mild"}).triage_level.value)

    def test_sex_is_asked_only_when_it_decides_the_pregnancy_question(self):
        self.assertNotIn("sex", _ids({"abdominal_pain"}, age=10))
        self.assertNotIn("sex", _ids({"abdominal_pain"}, age=55))
        self.assertNotIn("sex", _ids({"headache"}, age=30, pregnant_known=True))
        self.assertIn("sex", _ids({"abdominal_pain"}, age=30))
        self.assertIn("sex", _ids({"abdominal_pain"}))

    def test_confirmed_chips_do_not_use_up_questions(self):
        from app.ai.follow_up import next_questions

        chips = {"symptom:fever": "yes", "symptom:headache": "yes"}
        state = next_questions("jor, matha betha", answers=chips, observed_symptoms=["fever", "headache"])
        self.assertLessEqual(state["progress"]["asked"], 1)

    def test_merged_complaints_stay_within_the_cap(self):
        for note in ("jor ar matha betha", "jor ar kashi", "pet betha ar bomi"):
            for answers in ({}, {"sex": "male"}):
                asked, _, _ = _journey(note, answers=answers)
                self.assertLessEqual(len(_non_safety(asked)), MAX_SMART_QUESTIONS, note)

    def test_severity_is_asked_only_where_it_can_raise_the_level(self):
        from app.ai.follow_up import _matched_rule_level

        # "Severe" sets a doctor's-visit floor, so it is asked below that level.
        for note in ("gaye betha", "matha betha", "komor betha"):
            asked, _, _ = _journey(note, age_years=30)
            self.assertIn("severity", [q["id"] for q in asked], note)
        self.assertGreaterEqual(_matched_rule_level(set(extract("jor ar matha betha").symptoms)), 3)
        asked, _, _ = _journey("jor ar matha betha", age_years=30, answers={"sex": "male"})
        self.assertNotIn("severity", [q["id"] for q in asked])

    def test_mixed_unit_ages_are_read_in_years(self):
        from app.ai.history_taking import parse_age

        self.assertEqual(35, parse_age("35 years 6 months"))
        self.assertEqual(55, parse_age("৫৫ বছর ২ মাস"))
        self.assertEqual(0, parse_age("6 mash"))
        self.assertIsNone(parse_age("-5"))

    def test_progress_says_whether_the_question_counts(self):
        from app.ai.follow_up import next_questions

        danger = next_questions("komor betha")
        self.assertFalse(danger["progress"]["counts"])
        routine = next_questions("komor betha", answers={"hx:msk:numbness": "no"})
        self.assertTrue(routine["progress"]["counts"])

    def test_form_age_makes_an_age_answer_irrelevant(self):
        from app.ai.follow_up import next_questions

        state = next_questions("pet betha", answers={"age": "abc"}, age_years=40)
        self.assertIsNone(state["invalid_answer_id"])

    def test_blood_loss_and_fainting_raise_the_level(self):
        tired = _triage("ami khub durbol", {"hx:fatigue:blood_loss": "yes"})
        self.assertGreaterEqual(_RANK[tired.triage_level.value], _RANK["GP_VISIT"])
        self.assertIn("possible_blood_loss", {f["code"] for f in tired.history_findings})
        dizzy = _triage("matha ghurche", {"hx:dizzy:fainted": "yes"})
        self.assertGreaterEqual(_RANK[dizzy.triage_level.value], _RANK["GP_VISIT"])
        self.assertIn("fainted", {f["code"] for f in dizzy.history_findings})

    def test_short_channels_ask_only_danger_questions_and_duration(self):
        from app.ai.follow_up import next_questions
        from app.ai.history_taking import SAFETY_PRIORITY

        answers = {}
        for _ in range(10):
            state = next_questions("jor", answers=answers, history="safety")
            if not state["questions"]:
                break
            question = state["questions"][0]
            self.assertTrue(question["priority"] >= SAFETY_PRIORITY or question["id"] == "duration", question["id"])
            answers[question["id"]] = "2 days" if question["kind"] == "duration" else "no"
        self.assertFalse(state["questions"])


if __name__ == "__main__":
    unittest.main()
