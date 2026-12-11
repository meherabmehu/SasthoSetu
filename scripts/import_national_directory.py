"""Build the hospital branch snapshot from a public DGHS registry export."""

import argparse
import csv
import json
import re
from pathlib import Path


def build(index, flagged):
    records = []
    for row in index["records"]:
        facility_type = row.get("facility_type_name", "")
        if not (
            "hospital" in facility_type.casefold()
            or facility_type in {"Upazila Health Complex", "Consultancy & Diagnostic Center"}
        ):
            continue
        if str(row.get("is_active")) != "1" or not row.get("name") or not row.get("district_name"):
            continue
        code, ident = str(row.get("code", "")), str(row.get("id", ""))
        if not re.fullmatch(r"[0-9]+", code) or not re.fullmatch(r"[0-9]+", ident):
            continue
        lat, lon = row.get("lat"), row.get("lon")
        usable = (
            ident not in flagged and row.get("coordinateStatus") == "published"
            and isinstance(lat, (float, int)) and isinstance(lon, (float, int))
            and 20.5 <= lat <= 26.7 and 88 <= lon <= 92.7
        )
        record = {
            "code": code,
            "registry_id": ident,
            "name": " ".join(row["name"].split()),
            "district": row["district_name"],
            "area": row.get("upazila_name") or row.get("city_corporation_name"),
            "facility_type": facility_type,
        }
        if usable:
            record.update(latitude=lat, longitude=lon)
        records.append(record)
    return sorted(records, key=lambda item: item["code"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("index", type=Path)
    parser.add_argument("flags", type=Path)
    parser.add_argument("--output", type=Path, default=Path("data/seed/dghs_care_facilities.json"))
    args = parser.parse_args()
    index = json.loads(args.index.read_bytes())
    with args.flags.open(encoding="utf-8-sig", newline="") as stream:
        flagged = {row["dghs_id"] for row in csv.DictReader(stream)}
    result = build(index, flagged)
    if not result:
        raise SystemExit("No eligible registry facilities were found")
    with args.output.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write("[\n")
        stream.write(",\n".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) for row in result))
        stream.write("\n]\n")
    print(len(result), "facilities;", sum("latitude" in row for row in result), "with usable coordinates")
