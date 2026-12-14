"""Release metadata for explicitly approved public and synthetic artifacts."""

import hashlib
import json
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
REPOSITORY = "https://github.com/meherabmehu/SasthoSetu"
DATASETS = {
    "facility-registry": (
        "data/seed/dghs_care_facilities.json",
        "Bangladesh facility registry snapshot",
        "public_directory",
        "https://hrm.dghs.gov.bd/public/facility-registry",
        "Location and facility discovery. Availability is not measured by this snapshot.",
    ),
    "hospital-rosters": (
        "data/seed/hospital_doctor_directories.json",
        "Published hospital rosters",
        "public_directory",
        f"{REPOSITORY}/blob/main/data/real/SOURCES.md",
        "Published branch and specialty associations. Check clinic schedules directly.",
    ),
    "historical-dengue": (
        "data/real/bd_dengue_daily_2022_2024.provenance.json",
        "Bangladesh historical dengue estimates",
        "historical_estimate",
        "https://data.mendeley.com/datasets/z5mvwrfgsz/1",
        "Daily estimates for 2022 to 2024. CC BY 4.0. No live surveillance feed.",
    ),
    "synthetic-interview": (
        "backend/app/modules/docs/interview_evaluation.json",
        "Synthetic interview evaluation",
        "synthetic_evaluation",
        f"{REPOSITORY}/blob/main/ml/evaluate_interview.py",
        "Engineering regression results. Voice cases use transcripts. Clinical validation is separate.",
    ),
}


@lru_cache(maxsize=1)
def data_catalog() -> tuple[dict, ...]:
    entries = []
    for dataset_id, (path, title, category, url, scope) in DATASETS.items():
        raw = (ROOT / path).read_bytes()
        data = json.loads(raw)
        count = len(data) if isinstance(data, list) else data.get("rows", data.get("cases"))
        if type(count) is not int or count < 1:
            raise ValueError(f"Invalid entry count for {dataset_id}")
        entries.append({
            "id": dataset_id,
            "title": title,
            "category": category,
            "source_url": url,
            "scope": scope,
            "artifact": path,
            "records": count,
            "sha256": hashlib.sha256(raw).hexdigest(),
        })
    return tuple(entries)
