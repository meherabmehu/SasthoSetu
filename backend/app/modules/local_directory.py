"""Local facility snapshots, kept separate from accounts and inventory."""

import json
from functools import lru_cache
from pathlib import Path

SEEDS = Path(__file__).resolve().parents[3] / "data" / "seed"
PHARMACY_SOURCE = "https://data.humdata.org/dataset/bangladesh-healthsites"
DGHS_PROFILE = "https://hrm.dghs.gov.bd/public/facility-registry/facilities/{}/profile?tab=detailed-information"


@lru_cache(maxsize=5)
def read_directory(filename):
    path = SEEDS / filename
    if not path.is_file():
        return []
    return json.loads(path.read_text(encoding="utf-8"))
