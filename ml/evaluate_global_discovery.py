# -*- coding: utf-8 -*-
"""Score the discovery ranker on wording it was not trained on.

The test partition of the corpus shares its sentence frames with training,
so its accuracy says little about a patient who phrases things differently.
This check takes the held-out symptom combinations and writes them again
with frames, joiners and greetings that the generator never uses, in Bangla,
Banglish, English and mixed text, with and without typing noise.

    python ml/evaluate_global_discovery.py [path/to/global_disease_ranker.joblib]

The result is written into ``global_disease_ranker_metrics.json`` under
``unseen_wording`` when the served artifact is scored.
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import joblib  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from generate_global_disease_dataset import surface  # noqa: E402
from synthetic_variation import typo_noise  # noqa: E402
from train_global_disease_ranker import DATA, symptom_bucket  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
ARTIFACT = ROOT / "backend" / "app" / "ai" / "artifacts" / "global_disease_ranker.joblib"
METRICS = ARTIFACT.with_name("global_disease_ranker_metrics.json")
SEED = 1207

HELD_OUT_FRAMES = {
    "bn": ["ভাই, আমার {s} — কোন ডাক্তার দেখাব?", "গত রাত থেকে {s}", "আসসালামু আলাইকুম, {s} হচ্ছে খুব"],
    "bl": ["bhai amar {s}, kon doctor dekhabo?", "gotokal rat theke {s}", "assalamualaikum, {s} hocche khub"],
    "en": ["hello, since last night {s}", "please help, {s}", "it started with {s}"],
}
HELD_OUT_FRAMES["mixed"] = HELD_OUT_FRAMES["bn"] + HELD_OUT_FRAMES["bl"]
HELD_OUT_JOINERS = {"bn": [" তার সাথে "], "bl": [" tar shathe "], "en": [" along with "]}
HELD_OUT_JOINERS["mixed"] = HELD_OUT_JOINERS["bn"] + HELD_OUT_JOINERS["bl"]


def render(symptoms: list[str], lang: str, rng: random.Random, noisy: bool) -> str:
    phrase = rng.choice(HELD_OUT_JOINERS[lang]).join(surface(s, lang, rng) for s in symptoms)
    text = rng.choice(HELD_OUT_FRAMES[lang]).format(s=phrase)
    return typo_noise(text, rng) if noisy else text


def evaluate(artifact: Path = ARTIFACT) -> dict:
    bundle = joblib.load(artifact)
    model = bundle["classifier"] if isinstance(bundle, dict) else bundle
    temperature = float(bundle.get("temperature", 1.0)) if isinstance(bundle, dict) else 1.0
    classes = np.asarray(model.classes_)

    frame = pd.read_csv(DATA).dropna(subset=["text", "label", "symptoms"])
    frame = frame[frame.symptoms.map(symptom_bucket) == 9]
    frame = frame[frame.label.isin(set(classes))]
    cases = frame.drop_duplicates(["label", "symptoms"])[["label", "symptoms"]]

    result = {"cases": int(len(cases))}
    for lang in ("bn", "bl", "en", "mixed"):
        for noisy in (False, True):
            rng = random.Random(SEED)
            texts = [render(s.split("|"), lang, rng, noisy) for s in cases.symptoms]
            logits = model.decision_function(texts) / temperature
            order = np.argsort(-logits, axis=1)
            truth = cases.label.to_numpy()
            top1 = float((classes[order[:, 0]] == truth).mean())
            top3 = float(np.mean([truth[i] in classes[order[i, :3]] for i in range(len(truth))]))
            key = f"{lang}{'_typos' if noisy else ''}"
            result[key] = {"top1": round(top1, 4), "top3": round(top3, 4)}
    return result


def main() -> None:
    artifact = Path(sys.argv[1]) if len(sys.argv) > 1 else ARTIFACT
    result = evaluate(artifact)
    print(json.dumps(result, indent=2))
    if artifact == ARTIFACT and METRICS.exists():
        metrics = json.loads(METRICS.read_text(encoding="utf-8"))
        metrics["unseen_wording"] = result
        METRICS.write_text(json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
