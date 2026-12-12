"""Build district doctor rosters from cached public hospital-directory pages."""

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

from bs4 import BeautifulSoup

BASE = "https://healthindex.bd"
REGISTRY_URL = "https://hrm.dghs.gov.bd/public/facility-registry/facilities/{}/profile"
OTHER_PRACTITIONERS = {"Homeopathic Physician", "Psychologist", "Nutritionist & Dietitian", "Physiotherapist"}
REGISTRY_OVERRIDES = {
    "/en/hospital/islami-bank-a-r-hawolader-hospital-madaripur": "32112",
    "/en/hospital/impact-hospital-and-diagnostic-center-chuadanga": "26737",
}
# DGHS code to bed-directory code, checked against the published campus
# address and the matching OpenStreetMap point in the bed seed.
BED_DIRECTORY_CODES = {
    "10021687": "H0004",  # Green Life, Green Road
    "10025760": "H0005",  # Dhaka Central International, Shyamoli
    "10022964": "H0006",  # Holy Family, Eskaton
    "10025486": "H0017",  # Anwer Khan Modern, Dhanmondi
    "10027206": "H0020",  # Universal, Mohakhali
    "10028939": "H0021",  # East West, Turag
    "10028688": "H0048",  # Mymensingh Union, Charpara
    "10032319": "H0509",  # Pranto, Charpara
    "10022139": "H0703",  # Ibn Sina Sylhet, Subhanighat
}
MAP_OVERRIDES = {
    "impact-hospital-and-diagnostic-center-chuadanga": (
        23.638681, 88.836895,
        "https://www.yellowpages.net/phone-880-76163574-hospital-Chuadanga-BDEN389850.html",
    ),
    "prime-hospital-diagnostic-center-netrakona": (
        24.87851, 90.73229,
        "https://bangladesh.worldplaces.me/review/85522667-prime-hospital-and-diagnostic-center-netrakona.html",
    ),
}
RANGAMATI_SOURCE = "https://inhealthylife.com/rangamati-popular-diagnostic-and-hospital-doctor-list/"
RANGAMATI_SPECIALTIES = {
    "ওরাল এবং ডেন্টাল": "Dentistry", "মেডিসিন বিশেষজ্ঞ": "Internal Medicine",
    "হৃদরোগ": "Cardiology", "অর্থোপেডিক": "Orthopedics", "শিশু কিডনি": "Pediatric Nephrology",
    "মা ও শিশু": "Maternal and Child Health", "গ্যাস্ট্রোএন্টারোলজি": "Gastroenterology",
    "জেনারেল সার্জারি": "General Surgery", "নিউরো মেডিসিন": "Neurology",
    "চর্ম ও যৌন": "Dermatology", "অর্থোসার্জারি": "Orthopedics",
    "গাইনি": "Gynaecology & Obstetrics",
}
JHALOKATHI_SOURCE = "https://www.healthcarebd.com/institution/jhalokati-sadar-hospital/"
JHALOKATHI_DOCTORS = ("Dr. Md. Fazle Rabbi Khan", "Dr. Prodip Kumar Karmokar")
JHALOKATHI_PRIVATE_SOURCE = "https://www.healthcarebd.com/institution/new-labaid-medical-services/"
JHALOKATHI_PRIVATE_DOCTORS = (
    ("Dr. Md. Joaher Ali", "Gynaecology & Obstetrics", "dr-md-joaher-ali"),
    ("Dr. Tanmoy Mondal", "Internal Medicine", "dr-tanmoy-mondal"),
)


def clean(name):
    return " ".join(name.split())


def identifier(name, district):
    words = re.findall(r"\w+", name.casefold().replace("centre", "center"))
    district_words = re.findall(r"\w+", district.casefold())
    if district_words and words[-len(district_words):] == district_words:
        words = words[:-len(district_words)]
    return "".join(word for word in words if word not in {"and", "ltd", "limited", "pvt", "private"})


def extract(page, district, source_path):
    roster = page.select_one("#roster")
    heading = page.select_one("h1")
    if not roster or not heading:
        return None
    doctors = {}
    for group in roster.select(":scope > section"):
        title = group.select_one("h3")
        if title is None:
            continue
        specialization = re.sub(r"\s+\d+$", "", clean(title.get_text(" ", strip=True)))
        if specialization in OTHER_PRACTITIONERS:
            continue
        for link in group.select('a[href^="/en/doctor/"]'):
            name = clean(link.get_text(" ", strip=True))
            if name and specialization:
                doctors[(link["href"], specialization)] = {
                    "name": name, "specialization": specialization, "profile_url": BASE + link["href"],
                }
    if not doctors:
        return None
    name = clean(heading.get_text(" ", strip=True))
    record = {
        "key": source_path.rsplit("/", 1)[-1], "name": name, "district": district, "area": district,
        "source_url": BASE + source_path, "directory_publisher": "Healthindex.bd",
        "doctors": sorted(doctors.values(), key=lambda doctor: (doctor["name"], doctor["specialization"])),
    }
    codes = {
        field.get_text(strip=True) for field in page.select("dd.tabular")
        if re.fullmatch(r"100[0-9]{5}", field.get_text(strip=True))
    }
    return record, codes


def add_registry_details(record, facility, ownership):
    if not facility or facility["district"] != record["district"]:
        return
    registry_id = facility["registry_id"]
    record.update(area=facility["area"], linked_registry_id=registry_id,
                  branch_url=REGISTRY_URL.format(registry_id), facility_type=facility["facility_type"])
    if bed_code := BED_DIRECTORY_CODES.get(facility["code"]):
        record["bed_directory_code"] = bed_code
    owner = ownership.get(registry_id, "")
    if owner.startswith("Non-Government"):
        record["facility_sector"] = "private" if "(Private" in owner else "non_government"
    elif owner.startswith(("Fully Government", "Government-")):
        record["facility_sector"] = "public"
    elif facility["facility_type"] == "Private Hospital / Clinic":
        record["facility_sector"] = "private"
    if "latitude" in facility and "longitude" in facility:
        record.update(latitude=facility["latitude"], longitude=facility["longitude"],
                      map_source=record["branch_url"])


def enrich_rangamati(record, path):
    record.update(latitude=22.657775, longitude=92.173031, map_source=RANGAMATI_SOURCE)
    if not path.is_file():
        return
    page = BeautifulSoup(path.read_text(encoding="utf8"), "html.parser")
    specialty, doctors = None, []
    for node in page.select("article h2, article h3"):
        title = clean(node.get_text(" ", strip=True))
        if node.name == "h2":
            specialty = next((value for prefix, value in RANGAMATI_SPECIALTIES.items()
                              if title.startswith(prefix)), None)
        elif specialty and title.startswith("ডাঃ "):
            doctors.append({"name": title, "specialization": specialty})
    if doctors:
        record.update(doctors=doctors, source_url=RANGAMATI_SOURCE, directory_publisher="InHealthyLife")


def merge_linked_rosters(records):
    branches = {}
    for record in sorted(records, key=lambda row: -len(row["doctors"])):
        identity = record.get("linked_registry_id") or record["key"]
        existing = branches.setdefault((record["district"], identity), record)
        if existing is record:
            continue
        if record["name"] != existing["name"]:
            existing.setdefault("aliases", []).append(record["name"])
        doctors = {
            (doctor["name"].casefold(), doctor["specialization"].casefold()): doctor
            for doctor in (*record["doctors"], *existing["doctors"])
        }
        existing["doctors"] = [doctors[key] for key in sorted(doctors)]
    return sorted(branches.values(), key=lambda record: (record["district"], record["name"]))


def build(input_dir, registry, ownership, checked_on):
    by_id = {row["registry_id"]: row for row in registry}
    by_code = {row["code"]: row for row in registry}
    by_name = defaultdict(list)
    for row in registry:
        by_name[(row["district"], identifier(row["name"], row["district"]))].append(row)
    regional = []
    for district, source_path, _ in json.loads((input_dir / "candidates.json").read_bytes()):
        file = input_dir / (source_path.removeprefix("/en/").replace("/", "_") + ".html")
        if not file.is_file():
            continue
        parsed = extract(BeautifulSoup(file.read_text(encoding="utf8"), "html.parser"), district, source_path)
        if parsed is None:
            continue
        record, codes = parsed
        record["retrieved_on"] = checked_on
        matches = [by_code[code] for code in codes if code in by_code and by_code[code]["district"] == district]
        if not codes:
            matches = by_name[(district, identifier(record["name"], district))]
        override = REGISTRY_OVERRIDES.get(source_path)
        if override or len(matches) == 1:
            add_registry_details(record, by_id[override] if override else matches[0], ownership)
        if point := MAP_OVERRIDES.get(record["key"]):
            record["latitude"], record["longitude"], record["map_source"] = point
        if record["key"] == "rangamati-popular-diagnostic-center":
            enrich_rangamati(record, input_dir / "rangamati-map.html")
        regional.append(record)

    hospital = {
        "key": "jhalokathi-district-hospital", "name": "Jhalokathi District Hospital",
        "district": "Jhalokathi", "source_url": JHALOKATHI_SOURCE,
        "directory_publisher": "HealthCareBD", "retrieved_on": checked_on,
        "doctors": [{"name": name, "specialization": "General Surgery"} for name in JHALOKATHI_DOCTORS],
    }
    add_registry_details(hospital, by_id["2016"], ownership)
    regional.append(hospital)
    clinic = {
        "key": "new-labaid-medical-services-jhalokathi", "name": "New Labaid Medical Services",
        "district": "Jhalokathi", "source_url": JHALOKATHI_PRIVATE_SOURCE,
        "directory_publisher": "HealthCareBD", "retrieved_on": checked_on,
        "facility_sector": "private",
        "doctors": [
            {"name": name, "specialization": specialty, "profile_url": f"https://www.healthcarebd.com/dr/{slug}/"}
            for name, specialty, slug in JHALOKATHI_PRIVATE_DOCTORS
        ],
    }
    add_registry_details(clinic, by_id["39882"], ownership)
    regional.append(clinic)
    return merge_linked_rosters(regional)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pages", type=Path)
    parser.add_argument("registry_export", type=Path)
    parser.add_argument("--checked-on", required=True)
    parser.add_argument("--registry", type=Path, default=Path("data/seed/dghs_care_facilities.json"))
    parser.add_argument("--output", type=Path, default=Path("data/seed/regional_doctor_directories.json"))
    args = parser.parse_args()
    ownership = {
        str(row["id"]): row.get("facility_ownership_name") or ""
        for row in json.loads(args.registry_export.read_bytes())["records"]
    }
    rows = build(args.pages, json.loads(args.registry.read_bytes()), ownership, args.checked_on)
    args.output.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf8", newline="\n")
    print(len(rows), "branches;", len({r["district"] for r in rows}), "districts;",
          sum("latitude" in r for r in rows), "GPS branches;",
          sum(r.get("facility_sector") == "private" for r in rows), "private branches;",
          sum(len(r["doctors"]) for r in rows), "doctor, specialty and branch associations")
