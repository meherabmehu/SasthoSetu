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
  emergency is the failure that must not happen. It is reported twice: from
  the transcript alone, and after the interview the app actually runs, with
  each question answered from what the clip said (the speaker knows what
  they meant even when the recogniser did not).

The corpus is synthetic speech. Every number below is a synthetic-speech
number, and is labelled as such in the report.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "ml"))

from app.ai.extraction import extract  # noqa: E402
from app.ai.follow_up import VOICE_DANGER_SCREEN, next_questions  # noqa: E402
from app.ai.voice import AudioRejected, transcribe  # noqa: E402
from app.modules.symptom_checker.service import triage_symptoms  # noqa: E402
from app.schemas.triage import TriageLevel, TriageRequest  # noqa: E402

VOICE_DIR = ROOT / "data" / "voice"
OUT = ROOT / "backend" / "app" / "ai" / "artifacts"
SEVERITY = {level: index for index, level in enumerate(TriageLevel, start=1)}


def normalize_words(text: str) -> list[str]:
    """Comparable word sequence for a word error rate."""
    text = unicodedata.normalize("NFC", text or "").casefold()
    text = "".join(
        char if unicodedata.category(char)[0] in {"L", "M", "N"} else " " for char in text
    )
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


# The danger signs the voice check lists, as the speaker would recognise them.
SCREEN_SIGNS = {
    "shortness_of_breath", "chest_pain", "seizure", "unconscious", "blood_vomiting",
    "severe_bleeding", "snake_bite",
}
MAX_TURNS = 15


def _answer(question: dict, said: set[str], reference: str, age: int) -> str:
    """What the speaker would answer, from what the clip actually said."""
    qid = question["id"]
    if qid == VOICE_DANGER_SCREEN.id:
        baby_fever = age < 5 and said & {"fever", "high_fever"}
        return "yes" if said & SCREEN_SIGNS or baby_fever else "no"
    if qid.startswith("symptom:"):
        return "yes" if qid.removeprefix("symptom:") in said else "no"
    if qid == "clarify_symptom":
        return reference
    if qid == "age":
        return str(age)
    values = [option["value"] for option in question.get("options") or ()]
    for value in ("no", "unknown", "same", "moderate"):
        if value in values:
            return value
    return values[0] if values else "unknown"


def interview(transcript: str, reference: str, age: int) -> tuple[int, int]:
    """The level after the voice interview, and how many questions it asked."""
    said = set(extract(reference).symptoms)
    answers: dict[str, str] = {}
    for _ in range(MAX_TURNS):
        step = next_questions(transcript, modality="voice", answers=answers, age_years=age, limit=5)
        pending = [q for q in step["questions"] if q["id"] not in answers]
        if not pending or step.get("done"):
            break
        for question in pending:
            answers[question["id"]] = _answer(question, said, reference, age)
    result = triage_symptoms(
        TriageRequest(symptoms=transcript, age_years=age, answers=answers), use_llm=False,
    )
    return SEVERITY[result.triage_level], len(answers)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--limit", type=int, default=0,
        help="Only score the first N clips.",
    )
    parser.add_argument("--output-dir", type=Path, default=OUT)
    parser.add_argument(
        "--reuse-transcripts", action="store_true",
        help="Score the transcripts already in voice_evaluation.csv instead of transcribing again.",
    )
    args = parser.parse_args()
    cached, reused_model = {}, None
    if args.reuse_transcripts:
        previous_report = args.output_dir / "voice_evaluation.json"
        if previous_report.exists():
            reused_model = json.loads(previous_report.read_text(encoding="utf-8")).get("speech_model")
        cached = {
            row["file"]: row for row in csv.DictReader(
                (args.output_dir / "voice_evaluation.csv").open(encoding="utf-8"))
        }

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
    denied_retained = 0
    denied_total = 0
    false_emergencies = 0

    for entry in manifest:
        path = VOICE_DIR / entry["file"]
        age = 0 if entry["presentation"] == "infant_fever" else 30
        reference_result = triage_symptoms(
            TriageRequest(symptoms=entry["text"], age_years=age), use_llm=False,
        )
        record = {
            "file": entry["file"],
            "presentation": entry["presentation"],
            "language": entry["language"],
            "reference": entry["text"],
            "expected_severity": int(entry["severity_level"]),
            "reference_predicted_severity": SEVERITY[reference_result.triage_level],
        }
        try:
            if args.reuse_transcripts:
                previous = cached[entry["file"]]
                if previous["outcome"] == "rejected_by_quality_gate":
                    raise AudioRejected(previous["detail"])
                if previous["outcome"] != "transcribed":
                    raise RuntimeError(previous["detail"])
                transcript, provenance = previous["transcript"], {"engine": previous["engine"]}
            else:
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
        expected_denials = set(extract(entry["text"]).negated_symptoms)
        spoken_denials = set(extract(transcript).negated_symptoms)
        denied_retained += len(expected_denials & spoken_denials)
        denied_total += len(expected_denials)

        has_valid_text = 3 <= len(transcript) <= 2000 and any(c.isalpha() for c in transcript)
        triage_result = triage_symptoms(
            TriageRequest(symptoms=transcript, age_years=age), use_llm=False,
        ) if has_valid_text else None
        predicted = SEVERITY[triage_result.triage_level] if triage_result else None
        after, asked = interview(transcript, entry["text"], age) if has_valid_text else (None, 0)
        severity_total += 1
        if predicted == int(entry["severity_level"]):
            severity_matches += 1
        if int(entry["severity_level"]) == 5 and predicted != 5:
            missed_emergencies += 1
        if int(entry["severity_level"]) != 5 and predicted == 5:
            false_emergencies += 1

        record.update(
            {
                "outcome": "transcribed",
                "transcript": transcript,
                "word_error_rate": round(error_rate, 4),
                "symptom_recall": round(recall, 4),
                "missed_symptoms": missed,
                "missed_denials": sorted(expected_denials - spoken_denials),
                "predicted_severity": predicted,
                "severity_match": predicted == int(entry["severity_level"]),
                "severity_after_interview": after,
                "questions_asked": asked,
                "engine": provenance.get("engine"),
            }
        )
        rows.append(record)
        print(
            f"  {entry['file']:42} wer={error_rate:.3f} "
            f"recall={recall:.2f} sev={predicted}",
            flush=True,
        )

    emergency_rows = [row for row in rows if row["expected_severity"] == 5]
    transcribed_emergencies = sum(row["outcome"] == "transcribed" for row in emergency_rows)
    by_language = {}
    for language in sorted({row["language"] for row in rows}):
        group = [row for row in rows if row["language"] == language]
        by_language[language] = {
            "clips": len(group),
            "transcribed": sum(row["outcome"] == "transcribed" for row in group),
            "emergency_clips": sum(row["expected_severity"] == 5 for row in group),
            "emergency_detected": sum(
                row["expected_severity"] == 5 and row.get("predicted_severity") == 5 for row in group
            ),
        }
    scored = [row for row in rows if row["outcome"] == "transcribed"]
    after_interview = {
        "answers": "each question answered from what the clip said",
        "severity_agreement": round(
            sum(row["severity_after_interview"] == row["expected_severity"] for row in scored) / len(scored), 4,
        ) if scored else None,
        "missed_emergencies": sum(
            row["expected_severity"] == 5 and row["severity_after_interview"] != 5 for row in scored
        ),
        "false_emergencies": sum(
            row["expected_severity"] != 5 and row["severity_after_interview"] == 5 for row in scored
        ),
        "under_triaged": sum(
            row["severity_after_interview"] is not None
            and row["severity_after_interview"] < row["expected_severity"] for row in scored
        ),
        "median_questions": sorted(row["questions_asked"] for row in scored)[len(scored) // 2] if scored else 0,
    }
    report = {
        "evaluation_scope": "synthetic_speech",
        "human_speech": False,
        "corpus": "data/voice/manifest.csv",
        "triage_path": "reviewed_interview",
        "speech_model": reused_model or os.environ.get("SPEECH_LOCAL_MODEL") or os.environ.get("SPEECH_MODEL"),
        "clips": len(manifest),
        "accepted_by_quality_gate": accepted + unavailable,
        "transcribed": accepted,
        "rejected_by_quality_gate": rejected,
        "transcription_unavailable": unavailable,
        "word_error_rate": round(total_error / total_words, 4) if total_words else None,
        "symptom_recall": round(symptom_hits / symptom_total, 4) if symptom_total else None,
        "negation_recall": round(denied_retained / denied_total, 4) if denied_total else None,
        "expected_denials_in_transcribed_clips": denied_total,
        "severity_agreement": round(severity_matches / severity_total, 4) if severity_total else None,
        "missed_emergencies": missed_emergencies if transcribed_emergencies else None,
        "after_interview": after_interview,
        "false_emergencies": false_emergencies if severity_total else None,
        "by_language": by_language,
        "emergency_clips": len(emergency_rows),
        "transcribed_emergency_clips": transcribed_emergencies,
        "untranscribed_emergency_clips": len(emergency_rows) - transcribed_emergencies,
        "reference_text_missed_emergencies": sum(row["reference_predicted_severity"] != 5 for row in emergency_rows),
        "transcribed_emergencies_missed_after_recognition": sum(
            row["reference_predicted_severity"] == 5
            and row["outcome"] == "transcribed"
            and row["predicted_severity"] != 5
            for row in emergency_rows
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
                "file", "presentation", "language", "outcome", "reference", "transcript",
                "word_error_rate", "symptom_recall", "missed_symptoms",
                "missed_denials",
                "expected_severity", "reference_predicted_severity", "predicted_severity", "severity_match",
                "severity_after_interview", "questions_asked",
                "engine", "detail",
            ],
            extrasaction="ignore",
        )
        writer.writeheader()
        writer.writerows(rows)

    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
