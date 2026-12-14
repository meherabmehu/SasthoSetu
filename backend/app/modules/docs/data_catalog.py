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

# These describe the published artifacts. A public source link alone does not
# establish data reuse rights or that its snapshot is still current.
PROVENANCE = {
    "facility-registry": {
        "source_owner": "Bangladesh Directorate General of Health Services",
        "reuse_status": "Review source terms before redistribution or secondary use",
        "freshness": "Directory snapshot. Confirm current details with the facility.",
        "record_unit": "Facility registry entry",
    },
    "hospital-rosters": {
        "source_owner": "Hospitals listed in the source register",
        "reuse_status": "Review each publisher's terms before secondary use",
        "freshness": "Published roster snapshot. Confirm current affiliation and hours with the hospital.",
        "record_unit": "Hospital branch roster",
    },
    "historical-dengue": {
        "source_owner": "Dataset authors listed on Mendeley Data",
        "reuse_status": "CC BY 4.0 as recorded in the source provenance",
        "freshness": "Historical estimates covering 2022 to 2024",
        "record_unit": "Daily estimate record",
    },
    "synthetic-interview": {
        "source_owner": "SasthoSetu",
        "reuse_status": "Project-generated synthetic fixtures for engineering evaluation",
        "freshness": "Release-specific regression result",
        "record_unit": "Synthetic interview case",
    },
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
            **PROVENANCE[dataset_id],
        })
    return tuple(entries)
