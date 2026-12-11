"""Build the branch roster snapshot from saved official public directory pages."""

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlsplit

from bs4 import BeautifulSoup

PARKVIEW = "https://parkview.com.bd/our-consultant-doctors/"
LABAID = "https://labaid.com.bd/en/doctors"
CANCER = "https://labaidcancer.com/doctors"
MOUNT = "https://mountadora.com/doctors/"
ISLAMI = "https://appointment.ibfbd.org/"
REGISTRY = "https://hrm.dghs.gov.bd/public/facility-registry/facilities/{}/profile"
LABAID_BRANCHES = {
    "LABAID Cardiac Hospital": ("30242", (23.741668, 90.3831588, "eSZnbUZe5N3NLPk29")),
    "LABAID Specialized Hospital": ("29993", (23.7421428, 90.382994, "J9x9TVgMyUnzeuX9A")),
    "LABAID Specialized Hospital Chattogram": ("29170", None),
    "LABAID Diagnostic Kalabagan": ("27110", None),
    "LABAID Cancer Hospital": ("33352", (23.745538, 90.385353, "ZYYNipUkxJ9bDeX79")),
}
MOUNT_BRANCHES = {
    "akhalia": ("32137", "09610848484"),
    "nayasarak": ("25240", "09610858585"),
}
# Official branch slugs are matched to DGHS records by name and address.
ISLAMI_BRANCHES = {
    "কাকরাইল": ("21703", "Islami Bank Central Hospital, Kakrail", "ibchk", True),
    "নয়াপল্টন": ("28112", "Islami Bank Specialized and General Hospital, Nayapaltan", "ibshnaya", False),
    "সাতক্ষীরা": ("22042", "Islami Bank Community Hospital, Satkhira", "ibchsl", True),
    "মুগদা": ("28981", "Islami Bank Hospital, Mugda", "ibhmg", True),
    "আগ্রাবাদ": ("29338", "Islami Bank Hospital, Agrabad", "ibhac", True),
    "খুলনা": ("30623", "Islami Bank Hospital, Khulna", "ibhk", False),
    "মেডিকেল কলেজ হাসপাতাল রাজশাহী": ("20857", "Islami Bank Medical College Hospital, Rajshahi", "ibmchr", True),
    "হাসপাতাল রাজশাহী": ("33686", "Islami Bank Hospital, Rajshahi", "ibhr", True),
    "বরিশাল": ("20848", "Islami Bank Hospital, Barishal", "ibhbarisal", False),
    "কার্ডিয়াক সেন্টার মিরপুর": ("36805", "Islami Bank Hospital and Cardiac Centre, Mirpur", "ibhccmirpur", False),
    "মতিঝিল": ("29158", "Islami Bank Hospital, Motijheel", "ibhdhaka", False),
    "দিনাজপুর": ("22462", "Islami Bank Community Hospital, Dinajpur", "ibchd", False),
    "ফরিদপুর": ("28465", "Islami Bank Community Hospital, Faridpur", "islami-bank-community-hospital-faridpur-ltd", False),
    "নওগাঁ": ("22247", "Islami Bank Community Hospital, Naogaon", "islami-bank-community-hospital-naogaon-ltd", False),
    "রংপুর": ("22540", "Islami Bank Community Hospital, Rangpur", "islami-bank-community-hospital-rangpur-ltd", True),
    "ঝিনাইদহ": ("21947", "Islami Bank Community Hospital, Jhenaidah", "islami-bank-community-hospital-jhenaidah-ltd", True),
    "মানিকগঞ্জ": ("21350", "Islami Bank Community Hospital, Manikganj", "ibhmj", True),
    "হাসপাতাল মিরপুর": ("21666", "Islami Bank Hospital, Mirpur", "ibhmirpur", True),
}
MADARIPUR = ("32112", "Islami Bank A.R. Howlader Community Hospital, Madaripur",
             "islami-bank-a-r-hawladar-community-hospital-madaripur-ltd", False)


def read_page(path):
    return BeautifulSoup(path.read_text(encoding="utf8"), "html.parser")


def label(node):
    return " ".join(node.get_text(" ", strip=True).split()) if node else ""


def add_doctor(rows, name, specialization, base, link=None):
    if not name or not specialization:
        return
    record = {"name": name, "specialization": specialization}
    if link:
        profile = urljoin(base, link)
        if urlsplit(profile).scheme == "https" and urlsplit(profile).netloc == urlsplit(base).netloc:
            record["profile_url"] = profile
    rows.append(record)


def islami_map(branch):
    link = branch.get("map", "")
    # The Khulna link points to Rajshahi on the publisher's directory.
    if branch["path"] == "/ibhk":
        return 22.81188, 89.56146, "https://www.openstreetmap.org/way/1096921725"
    if branch["path"] == "/islami-bank-community-hospital-faridpur-ltd":
        return 23.60373, 89.83213, "https://www.openstreetmap.org/way/533931393"
    if branch["path"] == "/islami-bank-community-hospital-naogaon-ltd" and link == "https://maps.app.goo.gl/4DThtFt6MJsaiLSf7":
        return 24.8192801, 88.9362027, link
    destination = parse_qs(urlsplit(link).query).get("destination", [""])[0]
    if re.fullmatch(r"\d{2}\.\d+,\d{2}\.\d+", destination):
        lat, lon = map(float, destination.split(","))
        if 20.5 <= lat <= 26.7 and 87.9 <= lon <= 92.8:
            return lat, lon, link
    return None


def build(directory, registry, checked_on):
    facilities = {row["registry_id"]: row for row in registry}
    branches = {}
    rosters = defaultdict(list)

    def register(key, ident, name, source, branch_url, coordinates=None, use_registry=True, phone=None):
        facility = facilities[ident]
        row = {
            "key": key, "name": name, "area": facility["area"], "district": facility["district"],
            "linked_registry_id": ident, "source_url": source, "branch_url": branch_url,
            "retrieved_on": checked_on,
        }
        if coordinates:
            row["latitude"], row["longitude"], row["map_source"] = coordinates
        elif use_registry and "latitude" in facility:
            row.update(latitude=facility["latitude"], longitude=facility["longitude"], map_source=REGISTRY.format(ident))
        if phone:
            row["phone"] = phone
        branches[key] = row

    register("parkview-ctg", "25208", "Parkview Hospital, Chattogram", PARKVIEW,
             "https://parkview.com.bd/contact/",
             (22.36329, 91.83577, "https://www.openstreetmap.org/way/516032709"), phone="09610818888")
    parkview = read_page(directory / "parkview.html")
    specialty = ""
    for element in parkview.select(".vc_separator h4, .team_member .hgroup h4"):
        if "vc_separator" in element.parent.get("class", []):
            specialty = label(element)
        else:
            link = element.find_parent(class_="team_member").select_one('a[href*="/profile/"]')
            add_doctor(rosters["parkview-ctg"], label(element), specialty, PARKVIEW, link and link.get("href"))

    for name, (ident, point) in LABAID_BRANCHES.items():
        source = CANCER if name == "LABAID Cancer Hospital" else LABAID
        coordinates = (*point[:2], "https://goo.gl/maps/" + point[2]) if point else None
        register(ident, ident, name, source, "https://labaid.com.bd/en/hospitals", coordinates)

    for path in sorted(directory.glob("labaid*.html")):
        for title in read_page(path).select(".featured-title h5"):
            position = title.parent.parent.select_one(".ttm-team-position")
            if not position:
                continue
            branch = label(position.select_one("p"))
            if branch in LABAID_BRANCHES:
                ident = LABAID_BRANCHES[branch][0]
                link = title.select_one("a[href]")
                add_doctor(rosters[ident], label(title), label(position.select_one("span")), LABAID, link and link["href"])

    for path in sorted(directory.glob("cancer*.html")):
        for title in read_page(path).select("h6.card-title"):
            specialty = label(title.parent.select_one("p.card-text"))
            add_doctor(rosters["33352"], label(title), specialty, CANCER)

    for area, (ident, phone) in MOUNT_BRANCHES.items():
        register(ident, ident, f"Mount Adora Hospital, {area.title()}", MOUNT, "https://mountadora.com/", phone=phone)

    for path in sorted(directory.glob("mountdocs*.html")):
        for title in read_page(path).select(".elementor-widget-theme-post-title h3"):
            card = title.find_parent(class_="elementor-top-column")
            if not card:
                continue
            specialty = label(card.select_one(".elementor-element-112269aa"))
            link = card.select_one('a[href*="/doctors/"]')
            published_site = label(card.select_one(".elementor-element-60f843f4")).casefold()
            appointment = card.select_one(".elementor-widget-post-info")
            phones = [re.sub(r"\D", "", a["href"]) for a in appointment.select('a[href^="tel:"]')] if appointment else []
            appointment_branches = {
                area for area, (_, hotline) in MOUNT_BRANCHES.items()
                if any(number.endswith(hotline[1:]) for number in phones)
            }
            for area, (ident, _) in MOUNT_BRANCHES.items():
                names_branch = "mount adora" in published_site and area in published_site
                if area in appointment_branches or (not appointment_branches and names_branch):
                    add_doctor(rosters[ident], label(title), specialty, MOUNT, link and link["href"])

    branch_pages = directory / "ib-branch-links.json"
    branch_metadata = {
        branch["path"].strip("/"): branch
        for branch in (json.loads(branch_pages.read_bytes()) if branch_pages.is_file() else [])
    }
    for ident, name, slug, mapped in (*ISLAMI_BRANCHES.values(), MADARIPUR):
        url = urljoin(ISLAMI, slug)
        metadata = branch_metadata.get(slug)
        register(ident, ident, name, url, url,
                 islami_map(metadata) if metadata else None, use_registry=mapped,
                 phone=metadata.get("phone") if metadata else None)
        if metadata and metadata.get("heading"):
            branches[ident]["aliases"] = [metadata["heading"]]
        roster = directory / f"ib-full-{slug}.json"
        if roster.is_file():
            for entry in json.loads(roster.read_bytes())["doctors"]:
                add_doctor(rosters[ident], entry["name"], entry["specialization"], url)

    islami = read_page(directory / "islami.html")
    for section in islami.select("section.cv-section"):
        title = label(section.select_one("h2"))
        match = next((value for fragment, value in ISLAMI_BRANCHES.items() if fragment in title), None)
        if not match:
            continue
        ident, _, slug, _ = match
        if rosters[ident]:
            continue
        for heading in section.select("h3.cursor-pointer"):
            specialty = label(heading.find_previous_sibling("span"))
            add_doctor(rosters[ident], label(heading), specialty, urljoin(ISLAMI, slug))

    result = []
    for key, branch in branches.items():
        doctors = {(row["name"].casefold(), row["specialization"].casefold()): row for row in rosters[key]}
        if doctors:
            result.append({**branch, "doctors": [doctors[ident] for ident in sorted(doctors)]})
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("html", type=Path)
    parser.add_argument("--checked-on", required=True)
    parser.add_argument("--registry", type=Path, default=Path("data/seed/dghs_care_facilities.json"))
    parser.add_argument("--output", type=Path, default=Path("data/seed/additional_hospital_doctors.json"))
    args = parser.parse_args()
    rows = build(args.html, json.loads(args.registry.read_bytes()), args.checked_on)
    if not rows:
        raise SystemExit("No published branch rosters found")
    args.output.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf8", newline="\n")
    print(len(rows), "branches;", sum("latitude" in row for row in rows), "GPS branches;",
          sum(len(row["doctors"]) for row in rows), "doctor, specialty and branch associations")
