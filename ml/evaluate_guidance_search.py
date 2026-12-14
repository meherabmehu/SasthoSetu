"""Evaluate the public reference metadata search on fixed multilingual fixtures."""

import argparse
import json
import sys
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.ai.guidance_sources import search_guidance_catalog

CASES = (
    ("bn", "ডেঙ্গু", "who_dengue_primary_care"),
    ("bn", "পেট ব্যথা", "nhs_abdominal_pain"),
    ("bn", "কাশি", "nice_acute_respiratory_assessment"),
    ("bn", "পানিশূন্যতা", "niddk_diarrhea"),
    ("bn", "নাক দিয়ে রক্ত পড়ছে", "nhs_nosebleed"),
    ("bn", "ক্রিকেট খেলা", None),
    ("bl", "dengu", "who_dengue_primary_care"),
    ("bl", "pet byatha", "nhs_abdominal_pain"),
    ("bl", "kashi", "nice_acute_respiratory_assessment"),
    ("bl", "patla paykhana", "niddk_diarrhea"),
    ("bl", "nak diye rokto", "nhs_nosebleed"),
    ("bl", "kriket match", None),
    ("en", "dengue primary care", "who_dengue_primary_care"),
    ("en", "abdominal pain", "nhs_abdominal_pain"),
    ("en", "respiratory infection", "nice_acute_respiratory_assessment"),
    ("en", "diarrhea dehydration", "niddk_diarrhea"),
    ("en", "heavy nosebleed", "nhs_nosebleed"),
    ("en", "quantum mechanics quarks", None),
)


def evaluate():
    rows = []
    for language, query, expected_id in CASES:
        sources = search_guidance_catalog(query)
        ids = [source["id"] for source in sources]
        rank = ids.index(expected_id) + 1 if expected_id in ids else None
        rows.append({
            "language": language,
            "query": query,
            "expected_source": expected_id,
            "returned_sources": ids,
            "passed": rank == 1 if expected_id else not ids,
            "rank": rank,
        })

    expected = [row for row in rows if row["expected_source"]]
    return {
        "scope": "Fixed public metadata retrieval fixtures. Measures source ranking and empty results.",
        "cases": len(rows),
        "passed": sum(row["passed"] for row in rows),
        "recall_at_3": mean(row["rank"] is not None for row in expected),
        "mean_reciprocal_rank": mean(1 / row["rank"] if row["rank"] else 0 for row in expected),
        "results": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Write the complete fixture results as JSON")
    args = parser.parse_args()
    report = evaluate()
    summary = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(summary + "\n", encoding="utf-8")
    print(f"Guidance search fixtures: {report['passed']}/{report['cases']} passed.")
    if report["passed"] != report["cases"]:
        for row in report["results"]:
            if not row["passed"]:
                print(ascii(row))
        sys.exit(1)
