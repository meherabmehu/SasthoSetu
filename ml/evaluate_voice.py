"""Measure the speech path end to end on the recorded corpus.

This is the honest measurement of the voice pipeline. Every clip is a real
audio file; the harness puts it through the same path the deployment uses -
decode, quality gate, transcribe, extract, triage - and reports what
happened.

Four numbers matter, and they are reported separately because they fail for
different reasons:

* **Gate acceptance.** How many recordings the quality gate let through.
  A gate that rejects everything scores zero on transcription and is still
  useless, so this is reported on its own.
* **Transcript accuracy.** Word error rate against the spoken text, and the
  fraction of clips where every symptom in the reference was recovered.
* **Symptom recall.** Of the symptoms the reference clip contains, how many
  the transcript's extraction found. This is the number that matters
  clinically: a transcript can be imperfect and still yield the right
  symptoms, and a transcript can be near-perfect and lose one that matters.
* **Severity agreement.** Whether the triage level from the transcript
  matches the severity the clip was recorded to represent. A missed
  emergency is the failure that must not happen.

The corpus is synthetic speech. Every number below is a synthetic-speech
number, and is labelled as such in the report.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "ml"))

from app.ai.extraction import extract  # noqa: E402
from app.ai.voice import AudioRejected, transcribe  # noqa: E402

VOICE_DIR = ROOT / "data" / "voice"
OUT = ROOT / "backend" / "app" / "ai" / "artifacts"


def normalize_words(text: str) -> list[str]:
    """Comparable word sequence for a word error rate."""
    text = unicodedata.normalize("NFC", text or "").casefold()
    text = re.sub(r"[^\w\s]", " ", text)
    return [word for word in text.split() if word]


def word_error_rate(reference: list[str], hypothesis: list[str]) -> float:
    """Levenshtein distance over words, normalised by the reference length."""
    if not reference:
        return 0.0 if not hypothesis else 1.0
    previous = list(range(len(hypothesis) + 1))
    for index, ref_word in enumerate(reference, start=1):
        current = [index]
        for column, hyp_word in enumerate(hypothesis, start=1):
            insert = current[column - 1] + 1
            delete = previous[column] + 1
            substitute = previous[column - 1] + (ref_word != hyp_word)
            current.append(min(insert, delete, substitute))
        previous = current
    return previous[-1] / len(reference)


def symptom_recall(reference_text: str, transcript: str) -> tuple[float, list[str]]:
    """How many of the reference clip's symptoms the transcript recovered."""
    expected = set(extract(reference_text).symptoms)
    if not expected:
        return 1.0, []
    found = set(extract(transcript).symptoms)
    recovered = sorted(expected & found)
    return len(recovered) / len(expected), sorted(expected - found)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--limit", type=int, default=0,
        help="Only score the first N clips.",
    )
    parser.add_argument("--output-dir", type=Path, default=OUT)
    args = parser.parse_args()

    manifest = list(csv.DictReader((VOICE_DIR / "manifest.csv").open(encoding="utf-8")))
    if args.limit:
        manifest = manifest[: args.limit]

    rows = []
    accepted = 0
    rejected = 0
    unavailable = 0
    total_error = 0.0
    total_words = 0
    symptom_hits = 0
    symptom_total = 0
    severity_matches = 0
    severity_total = 0
    missed_emergencies = 0

    for entry in manifest:
        path = VOICE_DIR / entry["file"]
        record = {
            "file": entry["file"],
            "presentation": entry["presentation"],
            "reference": entry["text"],
            "expected_severity": int(entry["severity_level"]),
        }
        try:
            transcript, provenance = transcribe(path.read_bytes())
        except AudioRejected as error:
            rejected += 1
            record["outcome"] = "rejected_by_quality_gate"
            record["detail"] = str(error)
            rows.append(record)
            continue
        except Exception as error:  # noqa: BLE001
            unavailable += 1
            record["outcome"] = "transcription_unavailable"
            record["detail"] = str(error)
            rows.append(record)
            continue

        accepted += 1
        reference_words = normalize_words(entry["text"])
        hypothesis_words = normalize_words(transcript)
        error_rate = word_error_rate(reference_words, hypothesis_words)
        total_error += error_rate * len(reference_words)
        total_words += len(reference_words)

        recall, missed = symptom_recall(entry["text"], transcript)
        expected_symptoms = extract(entry["text"]).symptoms
        symptom_hits += round(recall * len(expected_symptoms))
        symptom_total += len(expected_symptoms)

        from app.ai.triage_service import triage

        age = 0 if entry["presentation"] == "infant_fever" else 30
        triage_result = triage(transcript, age=age)
        predicted = triage_result["severity_level"]
        severity_total += 1
        if predicted == int(entry["severity_level"]):
            severity_matches += 1
        if int(entry["severity_level"]) == 5 and predicted < 5:
            missed_emergencies += 1

        record.update(
            {
                "outcome": "transcribed",
                "transcript": transcript,
                "word_error_rate": round(error_rate, 4),
                "symptom_recall": round(recall, 4),
                "missed_symptoms": missed,
                "predicted_severity": predicted,
                "severity_match": predicted == int(entry["severity_level"]),
                "engine": provenance.get("engine"),
            }
        )
        rows.append(record)
        print(
            f"  {entry['file']:42} wer={error_rate:.3f} "
            f"recall={recall:.2f} sev={predicted}",
            flush=True,
        )

    report = {
        "evaluation_scope": "synthetic_speech",
        "human_speech": False,
        "corpus": "data/voice/manifest.csv",
        "clips": len(manifest),
        "accepted_by_quality_gate": accepted + unavailable,
        "transcribed": accepted,
        "rejected_by_quality_gate": rejected,
        "transcription_unavailable": unavailable,
        "word_error_rate": round(total_error / total_words, 4) if total_words else None,
        "symptom_recall": round(symptom_hits / symptom_total, 4) if symptom_total else None,
        "severity_agreement": round(severity_matches / severity_total, 4) if severity_total else None,
        "missed_emergencies": missed_emergencies,
        "emergency_clips": sum(row["expected_severity"] == 5 for row in rows),
        "untranscribed_emergency_clips": sum(
            row["expected_severity"] == 5 and row["outcome"] != "transcribed" for row in rows
        ),
        "clinically_validated": False,
        "note": (
            "Measured on synthetic Bangla speech. These numbers do not "
            "establish accuracy on human Bangladeshi patient speech."
        ),
    }

    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "voice_evaluation.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    with (args.output_dir / "voice_evaluation.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "file", "presentation", "outcome", "reference", "transcript",
                "word_error_rate", "symptom_recall", "missed_symptoms",
                "expected_severity", "predicted_severity", "severity_match",
                "engine", "detail",
            ],
            extrasaction="ignore",
        )
        writer.writeheader()
        writer.writerows(rows)

    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
