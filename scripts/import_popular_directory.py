"""Package public Popular Diagnostic clinicians and their published branch assignments."""

import argparse
import json
from collections import defaultdict
from pathlib import Path

DOCTORS = "https://www.populardiagnostic.com/our-doctors"
BRANCHES = "https://www.populardiagnostic.com/our-branches"

# Keys are the consultant directory's branch IDs. The official branch page
# uses a separate set of IDs, so names and addresses were matched first.
GPS_REGISTRY_IDS = {
    3: "25692", 6: "30411", 7: "30039", 8: "30039", 9: "29383",
    10: "27724", 13: "27555", 14: "38858", 15: "33866", 18: "21257",
    25: "39307", 27: "25690", 30: "21025", 31: "25416", 33: "35081",
    34: "38711",
}
DISTRICT_BY_BRANCH = {
    5: "Narayanganj", 13: "Bogura", 14: "Rajshahi", 15: "Rangpur",
    16: "Chattogram", 17: "Mymensingh", 19: "Dinajpur", 25: "Rangpur",
    27: "Gazipur", 29: "Barishal", 30: "Kushtia", 31: "Noakhali",
    32: "Kurigram", 33: "Khulna", 36: "Tangail", 37: "Cumilla",
}
OFFICIAL_MAPS = {
    5: (23.6223054, 90.5004152, "27403", "https://old.populardiagnostic.com/our-branches/5/Narayangonj"),
    17: (24.744623, 90.408583, "25417", "https://old.populardiagnostic.com/our-branches/26/Mymensingh"),
}
CUMILLA_MAP = "https://maps.app.goo.gl/Tpasm9aBGiwcw2tBA"


def build(consultants, registry, checked_on):
    registry_by_id = {row["registry_id"]: row for row in registry}
    groups = defaultdict(dict)
    names = {}
    for row in consultants:
        for branch in row["branches"]:
            branch_id, branch_name = branch["id"], branch["name"]
            if not isinstance(branch_id, int) or not branch_name:
                continue
            names[branch_id] = " ".join(branch_name.split())
            for entry in row["specialties"]:
                title = (entry.get("specialist") or {}).get("name")
                if title and row.get("name"):
                    groups[branch_id][(row["id"], title.casefold())] = {
                        "name": " ".join(row["name"].split()),
                        "specialization": " ".join(title.split()),
                        "profile_url": f"https://www.populardiagnostic.com/doctordetail/{int(row['id'])}",
                    }

    result = []
    for branch_id, doctors in sorted(groups.items()):
        name = names[branch_id]
        district = DISTRICT_BY_BRANCH.get(branch_id, "Dhaka")
        record = {
            "key": f"popular-{branch_id}", "name": f"Popular Diagnostic Centre · {name}",
            "area": name, "district": district, "source_url": DOCTORS, "branch_url": BRANCHES,
            "retrieved_on": checked_on,
            "doctors": sorted(doctors.values(), key=lambda row: (row["name"].casefold(), row["specialization"])),
        }
        if branch_id in OFFICIAL_MAPS:
            lat, lon, registry_id, map_source = OFFICIAL_MAPS[branch_id]
            record.update(latitude=lat, longitude=lon, linked_registry_id=registry_id, map_source=map_source)
        elif branch_id == 37:
            record.update(latitude=23.459514, longitude=91.1806027, map_source=CUMILLA_MAP)
        elif branch_id == 1:
            record.update(latitude=23.73902, longitude=90.38166, map_source="https://www.openstreetmap.org/way/438512214")
        elif registry_id := GPS_REGISTRY_IDS.get(branch_id):
            facility = registry_by_id[registry_id]
            if facility["district"] != district:
                raise ValueError(f"Registry district disagrees for branch {branch_id}")
            if "latitude" in facility:
                record.update(
                    latitude=facility["latitude"], longitude=facility["longitude"],
                    linked_registry_id=registry_id,
                    map_source=f"https://hrm.dghs.gov.bd/public/facility-registry/facilities/{registry_id}/profile",
                )
        result.append(record)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("consultants", type=Path)
    parser.add_argument("--registry", type=Path, default=Path("data/seed/dghs_care_facilities.json"))
    parser.add_argument("--output", type=Path, default=Path("data/seed/popular_consultant_branches.json"))
    parser.add_argument("--checked-on", required=True)
    args = parser.parse_args()
    data = build(json.loads(args.consultants.read_bytes()), json.loads(args.registry.read_bytes()), args.checked_on)
    if not data:
        raise SystemExit("No valid doctor branch assignments")
    with args.output.open("w", encoding="utf-8", newline="\n") as stream:
        json.dump(data, stream, ensure_ascii=False, separators=(",", ":"))
        stream.write("\n")
    print(len(data), "branches;", sum("latitude" in row for row in data), "with coordinates;",
          sum(len(row["doctors"]) for row in data), "doctor, specialty and branch associations")
