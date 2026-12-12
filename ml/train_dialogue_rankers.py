"""Generate a multilingual synthetic interview corpus and train two rankers."""
from __future__ import annotations

import hashlib
import json
import random
import sys
from collections import Counter
from datetime import datetime, timezone
from itertools import combinations
from pathlib import Path

import joblib
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import SGDClassifier
from sklearn.metrics import accuracy_score, f1_score, top_k_accuracy_score
from sklearn.pipeline import FeatureUnion, Pipeline

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.ai.conditions import CONDITIONS  # noqa: E402
from app.ai.dialogue import ARTIFACT, FOCUS, dialogue_input, focus_options  # noqa: E402
from app.ai.extraction import extract  # noqa: E402
from app.ai.follow_up import next_questions  # noqa: E402
from app.ai.lexicon import SYMPTOMS  # noqa: E402

DATA = ROOT / "data" / "triage" / "adaptive_dialogue.csv.gz"
SEED = 7241
REFERENCE_DATE = datetime(2026, 12, 1, tzinfo=timezone.utc)
LANGUAGES = ("bn", "bl", "en", "mixed")
PRESENTATIONS = {
    "bn": ("আমার {} হচ্ছে", "আজকে খেয়াল করলাম, {}", "আমাদের বাসায় একজনের {}", "উপসর্গ বলছি, {}"),
    "bl": ("amar {} hocche", "ektu kheyal korlam, {}", "basay ekjoner {}", "symptom gula holo {}"),
    "en": ("I have {}", "I have noticed {}", "Someone in my family has {}", "The symptoms are {}"),
    "mixed": ("আমার {} হচ্ছে", "bari te one person has {}", "এখন লক্ষণগুলো হলো {}", "amar symptoms {}"),
}
HELD_OUT = {
    "bn": ("সমস্যাটা হলো, {}", "প্রথমে খেয়াল করেছি {}"),
    "bl": ("somossa ta holo {}", "prothome chokhe porse {}"),
    "en": ("What I am experiencing is {}", "The changes we noticed were {}"),
    "mixed": ("যা notice করছি, {}", "current অবস্থাটা হচ্ছে {}"),
}
CONNECTORS = {"bn": " ও ", "bl": " ar ", "en": " and ", "mixed": ", "}


def clinical_groups():
    groups = {()}
    sources = [tuple(s for s in condition["supporting"] if s in SYMPTOMS) for condition in CONDITIONS.values()]
    sources.extend(tuple(sorted(keys & SYMPTOMS.keys())) for keys in FOCUS.values())
    for keys in sources:
        groups.update(combinations(sorted(keys), 1))
        groups.update(combinations(sorted(keys[:5]), 2))
        if len(keys) >= 3:
            groups.add(tuple(sorted(keys[:3])))
    return sorted(groups)


def phrases():
    return {
        (key, lang): tuple(form for form in entry[lang] if extract(form).symptoms == [key])
        for key, entry in SYMPTOMS.items() for lang in LANGUAGES[:3]
    }


def render_note(keys, lang, form, surface, rng):
    if not keys:
        return {"bn": "ভালো লাগছে না", "bl": "bhalo lagche na", "en": "not feeling right",
                "mixed": "feeling ভালো লাগছে না"}[lang]
    words = []
    first_language = None
    for index, key in enumerate(keys):
        language = rng.choice(LANGUAGES[:3]) if lang == "mixed" else lang
        if lang == "mixed" and len(keys) > 1 and index == 1:
            language = "en" if first_language != "en" else "bn"
        if index == 0:
            first_language = language
        options = surface[key, language] or surface[key, "en"]
        words.append(rng.choice(options) if options else SYMPTOMS[key]["en"][0])
    return form.format(CONNECTORS[lang].join(words))


def generate():
    rng = random.Random(SEED)
    surface = phrases()
    rows = []
    for keys in clinical_groups():
        group_id = hashlib.sha256("|".join(keys).encode()).hexdigest()[:16]
        fold = "test" if int(group_id, 16) % 5 == 0 else "train"
        bank = HELD_OUT if fold == "test" else PRESENTATIONS
        for age in (None, 3, 10, 26, 52, 71):
            for duration in (None, 1, 4, 15):
                answers = {} if duration is None else {"duration": str(duration)}
                for step in range(3):
                    outcome = next_questions("", observed_symptoms=list(keys), age_years=age,
                                             answers=answers, use_learned=False, now=REFERENCE_DATE)
                    question = outcome["questions"][0] if outcome["questions"] else None
                    question_id = question["id"] if question else "__stop__"
                    confirmed = outcome["symptoms_detected"]
                    focus = focus_options(confirmed)
                    target = max(focus, key=lambda key: (len(focus[key]), -list(FOCUS).index(key))) if focus else "__general__"
                    denied = [key.removeprefix("symptom:") for key, value in answers.items()
                              if key.startswith("symptom:") and value == "no"]
                    current_duration = next((int(answers[key]) for key in ("duration", "skin_change")
                                             if answers.get(key, "").isdecimal()), None)
                    for language, templates in bank.items():
                        for form in rng.sample(templates, min(2, len(templates))):
                            note = render_note(keys, language, form, surface, rng)
                            rows.append({
                                "group": group_id, "fold": fold, "language": language, "step": step,
                                "text": note, "age_years": age, "duration_days": current_duration,
                                "symptoms": "|".join(confirmed), "denied": "|".join(denied),
                                "answers": json.dumps(answers, sort_keys=True),
                                "question": question_id, "focus": target, "status": outcome["status"],
                                "question_bn": question["text_bn"] if question else "",
                                "question_en": question["text_en"] if question else "",
                                "response_evidence": "|".join(focus.get(target, ())),
                                "input": dialogue_input(note, confirmed, denied, age, current_duration, answers),
                            })
                    if not question or question_id == "clarify_symptom":
                        break
                    if question["kind"] == "duration":
                        answers[question_id] = rng.choice(("1", "3", "7"))
                    elif question["kind"] == "single_choice":
                        answers[question_id] = rng.choice(("no", "no", "yes", "unknown"))
                    else:
                        answers[question_id] = "unknown"
    return pd.DataFrame(rows).drop_duplicates(subset=["input", "fold", "question", "focus"])


def train(frame):
    train_rows = frame[frame.fold == "train"]
    test_rows = frame[frame.fold == "test"]
    assert set(train_rows.group).isdisjoint(test_rows.group)
    vectorizer = FeatureUnion([
        ("word", TfidfVectorizer(token_pattern=r"\S+", ngram_range=(1, 2), min_df=3, max_features=22000)),
        ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), min_df=3, max_features=8000)),
    ])
    train_matrix = vectorizer.fit_transform(train_rows.input)
    test_matrix = vectorizer.transform(test_rows.input)
    models = {}
    metrics = {}
    for name, target in (("question", "question"), ("answer", "focus")):
        model = SGDClassifier(loss="log_loss", alpha=0.00002, max_iter=35, random_state=SEED)
        model.fit(train_matrix, train_rows[target])
        prediction = model.predict(test_matrix)
        known = test_rows[target].isin(model.classes_)
        probability = model.predict_proba(test_matrix[known.to_numpy()])
        counts = Counter(train_rows[target])
        metrics[name] = {
            "holdout_accuracy": round(accuracy_score(test_rows[target], prediction), 4),
            "holdout_macro_f1": round(f1_score(test_rows[target], prediction, average="macro", zero_division=0), 4),
            "top3_accuracy_known_classes": round(top_k_accuracy_score(
                test_rows[target][known], probability, k=3, labels=model.classes_,
            ), 4),
            "majority_baseline": round(float((test_rows[target] == counts.most_common(1)[0][0]).mean()), 4),
            "train_labels": len(model.classes_),
            "by_language": {
                language: round(accuracy_score(test_rows[target][group], prediction[group]), 4)
                for language in LANGUAGES
                if (group := test_rows.language.eq(language).to_numpy()).any()
            },
        }
        if name == "question":
            asked = test_rows.question.ne("__stop__").to_numpy()
            metrics[name]["asked_question_accuracy"] = round(
                accuracy_score(test_rows.question[asked], prediction[asked]), 4,
            )
        models[name] = Pipeline([("features", vectorizer), ("classifier", model)])
    return models, metrics


def main():
    frame = generate()
    DATA.parent.mkdir(parents=True, exist_ok=True)
    frame.drop(columns="input").to_csv(DATA, index=False, encoding="utf-8",
                                       compression={"method": "gzip", "mtime": 0})
    models, metrics = train(frame)
    models["version"] = "sasthosetu-dialogue-v1"
    ARTIFACT.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(models, ARTIFACT, compress=3)
    report = {
        "synthetic_only": True, "clinically_validated": False, "seed": SEED,
        "rows": len(frame), "clinical_groups": int(frame.group.nunique()),
        "rows_by_split": frame.fold.value_counts().to_dict(),
        "rows_by_language": frame.language.value_counts().to_dict(),
        "split_rule": "Group by the full initial symptom set. Use separate held out language templates.",
        "metrics": metrics,
    }
    ARTIFACT.with_name("dialogue_rankers_metrics.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8",
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
