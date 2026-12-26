# -*- coding: utf-8 -*-
"""Find doctors by published branch, specialty, and available profile data.

GPS searches prioritize matching specialties and straight-line distance.
Platform ratings and availability contribute to the profile score.
"""
from __future__ import annotations

import re
from datetime import date
from functools import lru_cache
from typing import Optional

from sqlalchemy.orm import Session

from app.core.geography import DEFAULT_SEARCH_KM, check_location, district_key, haversine_km
from app.models.doctor import Doctor
from app.models.doctor_availability import DoctorAvailability
from app.models.hospital import Hospital, Ward
from app.models.review import DoctorRatingSummary
from app.models.user import User
from app.modules.local_directory import DGHS_PROFILE, read_directory

# Lexicon and profile vocabularies differ; this keeps matching from silently
# returning nothing.
SPECIALTY_ALIASES = {
    "General Medicine": ["General Medicine", "General Physician", "Internal Medicine"],
    "General Physician": ["General Physician", "General Medicine", "Internal Medicine"],
    "Internal Medicine": ["Internal Medicine", "General Medicine", "General Physician"],
    "Emergency Medicine": ["Emergency Medicine", "Emergency", "General Medicine"],
    "Emergency": ["Emergency", "Emergency Medicine", "General Medicine"],
    "Cardiology": ["Cardiology"],
    "Pulmonology": ["Pulmonology", "Respiratory Medicine"],
    "Neurology": ["Neurology"],
    "Gastroenterology": ["Gastroenterology"],
    "Dermatology": ["Dermatology"],
    "ENT": ["ENT", "Otolaryngology"],
    "Orthopedics": ["Orthopedics", "Orthopaedics"],
    "Paediatrics": ["Paediatrics", "Pediatrics"],
    "Gynaecology & Obstetrics": ["Gynaecology & Obstetrics", "Gynaecology"],
    "Psychiatry": ["Psychiatry"],
    "Endocrinology": ["Endocrinology"],
    "Nephrology": ["Nephrology"],
    "Urology": ["Urology"],
    "Ophthalmology": ["Ophthalmology"],
    "Dentistry": ["Dentistry"],
}

# (specialty, distance, rating, availability)
URGENT_WEIGHTS = (0.30, 0.35, 0.15, 0.20)
ROUTINE_WEIGHTS = (0.35, 0.15, 0.35, 0.15)

# Beyond this a facility is treated as effectively out of reach for same-day
# care, and the distance score bottoms out.
MAX_USEFUL_KM = 40.0


DEPARTMENT_ALIASES = {
    "accident & emergency": "Emergency Medicine",
    "cardiology care centre": "Cardiology",
    "respiratory & sleep medicine": "Pulmonology",
    "orthopaedics": "Orthopedics",
    "orthopaedics & joint replacement surgery": "Orthopedics",
    "obstetrics & gynaecology": "Gynaecology & Obstetrics",
    "obstetrics and gynaecology": "Gynaecology & Obstetrics",
    "gynaecology & obstetrics": "Gynaecology & Obstetrics",
    "ent & head neck surgery": "ENT",
    "diabetology & endocrinology": "Endocrinology",
    "endocrinology & diabetology": "Endocrinology",
    "gastroenterology & hepatology": "Gastroenterology",
    "chest medicine": "Pulmonology",
    "medicine": "Internal Medicine",
    "nephrology/kidney medicine": "Nephrology",
    "endocrine medicine": "Endocrinology",
    "ent, head & neck surgery": "ENT",
    "paediatrics & neonatology": "Paediatrics",
    "paediatrics & picu": "Paediatrics",
    "psychiatry & mental health": "Psychiatry",
    "dental & maxillofacial surgery": "Dentistry",
    "dermatology & venereology": "Dermatology",
    "neuromedicine": "Neurology",
    "gyne & obs.": "Gynaecology & Obstetrics",
    "skin & vd": "Dermatology",
    "chest disease": "Pulmonology",
    "kidney disease specialist": "Nephrology",
    "diabetes, thyroid & hormone": "Endocrinology",
    "eye": "Ophthalmology",
}

PUBLISHED_SPECIALTY_TERMS = {
    "Internal Medicine": r"internal[- ]medicine|medicine specialist|মেডিসিন",
    "Cardiology": r"cardiolog(?:y|ists?)|হৃদরোগ",
    "Pulmonology": r"pulmonolog(?:y|ists?)|respiratory medicine|বক্ষব্যাধি",
    "Neurology": r"neurolog(?:y|ists?)|স্নায়ুরোগ|নিউরোলজি",
    "Gastroenterology": r"gastroenterolog(?:y|ists?)|পরিপাকতন্ত্র|গ্যাস্ট্রোএন্টারোলজি",
    "Dermatology": r"dermatolog(?:y|ists?)|চর্ম ও যৌন|চর্মরোগ",
    "ENT": r"ent|otolaryngolog(?:y|ists?)|নাক[ ,\-–]+কান[ ,ও\-–]+গলা",
    "Orthopedics": r"orthop[ae]+dic(?:s)?|অর্থোপেডিক|হাড় ও জোড়া",
    "Paediatrics": r"p[ae]+diatricians?|p[ae]+diatrics|শিশু (?:রোগ |ও কিশোর রোগ )?বিশেষজ্ঞ",
    "Gynaecology & Obstetrics": r"gyn[ae]+colog(?:y|ists?)|obstetric(?:s|ians?)|গাইন[িী]|প্রসূতি|প্রসুতি",
    "Psychiatry": r"psychiatr(?:y|ists?)|মনোরোগ|মানসিক রোগ",
    "Endocrinology": r"endocrinolog(?:y|ists?)|diabetes, thyroid|থাইরয়েড ও হরমোন",
    "Nephrology": r"nephrolog(?:y|ists?)|kidney diseases? specialist|কিডন[িী] রোগ",
    "Urology": r"urolog(?:y|ists?)|ইউরোলজি",
    "Ophthalmology": r"ophthalmolog(?:y|ists?)|চক্ষু বিশেষজ্ঞ",
    "Dentistry": r"dentistry|dentists?|dental surgeons?|দন্ত",
    "Oncology": r"oncolog(?:y|ists?)|cancer specialist|ক্যান্সার বিশেষজ্ঞ",
}
PUBLISHED_SPECIALTY_PATTERNS = {
    name: re.compile(rf"(?<![a-z])(?:{terms})(?![a-z])")
    for name, terms in PUBLISHED_SPECIALTY_TERMS.items()
}


def _hospital_key(name):
    clean = re.sub(r"\b(?:pvt|ltd|limited|plc)\b", "", (name or "").casefold())
    return "".join(character for character in clean.replace("centre", "center") if character.isalnum())


def _linked_facility(directory, registry_entry, by_code, by_district_name):
    district = district_key(directory["district"])
    listed_branch = by_code.get(directory.get("bed_directory_code"))
    if listed_branch and district_key(listed_branch.district) == district:
        return listed_branch
    aliases = [directory["name"], *directory.get("aliases", [])]
    if registry_entry:
        registered = by_code.get(registry_entry["code"])
        if registered and district_key(registered.district) == district:
            return registered
        aliases.append(registry_entry["name"])
    aliases.extend(
        name.rsplit(separator, 1)[0]
        for name in tuple(aliases) for separator in (",", "·")
        if separator in name and district_key(name.rsplit(separator, 1)[1]) == district
    )
    candidates = {
        hospital.id: hospital
        for name in aliases
        for hospital in by_district_name.get((district, _hospital_key(name)), ())
    }
    distances = sorted(
        (distance, hospital.id) for hospital in candidates.values()
        if (distance := haversine_km(directory.get("latitude"), directory.get("longitude"),
                                    hospital.latitude, hospital.longitude)) is not None
    )
    if distances:
        distance, hospital_id = distances[0]
        if distance <= 1 and (len(distances) == 1 or distances[1][0] - distance >= 0.1):
            return candidates[hospital_id]
    elif len(candidates) == 1:
        return next(iter(candidates.values()))
    return None


def _registry_matches(hospitals, featured):
    """Merge known campuses by name, district and coordinates, preserving branches."""
    def key(row):
        return district_key(row["district"]), _hospital_key(row["name"])

    positions = {}
    for row in hospitals:
        positions.setdefault(key(row), []).append((row["latitude"], row["longitude"]))

    for row in featured:
        lat, lon = row.get("latitude"), row.get("longitude")
        if any(
            (distance := haversine_km(lat, lon, *point)) is not None and distance <= 0.7
            for point in positions.get(key(row), ())
        ):
            continue
        yield row


@lru_cache(maxsize=1024)
def _specialty_score(doctor_specialty: str, target: Optional[str]) -> float:
    if not target:
        return 0.5
    doctor_specialty = DEPARTMENT_ALIASES.get(doctor_specialty.casefold(), doctor_specialty).casefold()
    accepted = next((values for key, values in SPECIALTY_ALIASES.items()
                     if key.casefold() == target.casefold()), [target])
    if doctor_specialty == target.casefold():
        return 1.0
    if doctor_specialty in {item.casefold() for item in accepted}:
        return 0.8
    matched_departments = {
        name.casefold() for name, pattern in PUBLISHED_SPECIALTY_PATTERNS.items()
        if pattern.search(doctor_specialty)
    }
    if matched_departments.intersection(item.casefold() for item in accepted):
        return 0.8
    if (doctor_specialty in ("general medicine", "general physician", "internal medicine")
            or matched_departments == {"internal medicine"}):
        # A generalist can always triage onward, so never score them at zero.
        return 0.35
    return 0.1


def _distance_score(distance_km: Optional[float]) -> float:
    if distance_km is None:
        return 0.5
    if distance_km >= MAX_USEFUL_KM:
        return 0.05
    return max(0.05, 1.0 - (distance_km / MAX_USEFUL_KM))


def _rating_score(summary: Optional[DoctorRatingSummary]) -> float:
    if not summary or summary.review_count == 0:
        # An unreviewed doctor is unknown, not bad. Scoring them at zero would
        # make it impossible for any new doctor to ever receive a patient.
        return 0.55
    return min(1.0, summary.bayesian_rating / 5.0)


def recommend_doctors_service(
    db: Session,
    specialty: Optional[str] = None,
    condition: Optional[str] = None,
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
    district: Optional[str] = None,
    urgent: bool = False,
    min_fee: Optional[float] = None,
    max_fee: Optional[float] = None,
    limit: int = 10,
    radius_km: float = DEFAULT_SEARCH_KM,
    hospital_id: str | None = None,
    doctor_name: str | None = None,
    hospital_name: str | None = None,
    offset: int = 0,
    hospital_offset: int = 0,
    hospital_limit: int = 8,
):
    """Rank doctors for a condition, near a location, by verified quality."""
    positioned = check_location(latitude, longitude)
    district = district_key(district)
    requested_name = " ".join((doctor_name or "").casefold().split())
    requested_hospital = _hospital_key(hospital_name)
    show_facilities = bool(positioned or district or hospital_id or requested_hospital)
    scoped = show_facilities or bool(requested_name)
    query = db.query(Doctor, User).join(User, Doctor.user_id == User.id).filter(
        Doctor.verification_status.is_(True),
        User.is_active.is_(True),
        ~User.email.ilike("%@doctors.sasthosetu.gov.bd"),
        ~User.email.ilike("doctor@sasthosetu.gov.bd"),
    )
    if max_fee is not None:
        query = query.filter(Doctor.consultation_fee <= max_fee)
    if min_fee is not None:
        query = query.filter(Doctor.consultation_fee >= min_fee)

    doctors = query.all()

    # Resolve hospital coordinates once. Doctor profiles carry a hospital name
    # rather than a foreign key, so this maps names to known facilities.
    hospitals = db.query(Hospital).filter(Hospital.is_active.is_(True)).all()
    by_name = {}
    by_code = {}
    by_district_name = {}
    for hospital in hospitals:
        name_key = _hospital_key(hospital.name)
        by_name.setdefault(name_key, []).append(hospital)
        by_code[hospital.code] = hospital
        by_district_name.setdefault((district_key(hospital.district), name_key), []).append(hospital)
    facilities = read_directory("dghs_care_facilities.json") if scoped else []
    facility_by_id = {row["registry_id"]: row for row in facilities}
    directories = (
        read_directory("hospital_doctor_directories.json")
        + read_directory("popular_consultant_branches.json")
        + read_directory("additional_hospital_doctors.json")
        + read_directory("regional_doctor_directories.json")
    )

    def matches(location_district, distance):
        return (not district or district_key(location_district) == district) and (
            not positioned or (distance is not None and distance <= radius_km)
        )

    summaries = {
        s.doctor_id: s
        for s in db.query(DoctorRatingSummary)
        .filter(DoctorRatingSummary.doctor_id.in_([doctor.id for doctor, _ in doctors]))
        .all()
    }

    weights = URGENT_WEIGHTS if urgent else ROUTINE_WEIGHTS
    w_spec, w_dist, w_rate, w_avail = weights

    results = []
    for doctor, user in doctors:
        if requested_name and requested_name not in " ".join(user.full_name.casefold().split()):
            continue
        if requested_hospital and requested_hospital not in _hospital_key(doctor.hospital_name):
            continue
        candidates = by_name.get(_hospital_key(doctor.hospital_name), [])
        hospital = candidates[0] if len(candidates) == 1 else None
        if hospital_id and (not hospital or hospital.id != hospital_id):
            continue

        distance_km = None
        if hospital:
            distance_km = haversine_km(
                latitude, longitude, hospital.latitude, hospital.longitude
            )
        if not matches(hospital.district if hospital else None, distance_km):
            continue
        specialty_score = _specialty_score(doctor.specialization, specialty)
        if specialty and specialty_score < 0.35:
            continue

        next_slot = (
            db.query(DoctorAvailability)
            .filter(
                DoctorAvailability.doctor_id == doctor.id,
                DoctorAvailability.is_booked.is_(False),
                DoctorAvailability.available_date >= date.today().isoformat(),
            )
            .order_by(
                DoctorAvailability.available_date.asc(),
                DoctorAvailability.start_time.asc(),
            )
            .first()
        )

        summary = summaries.get(doctor.id)

        distance_score = _distance_score(distance_km)
        rating_score = _rating_score(summary)
        availability_score = 1.0 if next_slot else 0.15

        total = (
            w_spec * specialty_score
            + w_dist * distance_score
            + w_rate * rating_score
            + w_avail * availability_score
        )

        emergency_beds = 0
        if hospital and urgent:
            emergency_beds = sum(
                max(0, ward.total_beds - ward.occupied_beds)
                for ward in db.query(Ward)
                .filter(Ward.hospital_id == hospital.id)
                .all()
                if ward.ward_type in ("emergency", "icu")
            )

        results.append(
            {
                "doctor_id": doctor.id,
                "name": user.full_name,
                "listing_source": "platform",
                "specialization": doctor.specialization,
                "experience_years": doctor.experience_years,
                "consultation_fee": doctor.consultation_fee,
                "hospital_name": doctor.hospital_name,
                "hospital_id": hospital.id if hospital else None,
                "district": hospital.district if hospital else None,
                "area": hospital.area if hospital else None,
                "hospital_phone": hospital.phone if hospital else None,
                "has_emergency": bool(hospital.has_emergency) if hospital else None,
                "available_emergency_beds": emergency_beds if urgent else None,
                "distance_km": distance_km,
                "rating": summary.average_rating if summary else None,
                "bayesian_rating": summary.bayesian_rating if summary else None,
                "review_count": summary.review_count if summary else 0,
                "verified_review_count": (
                    summary.verified_review_count if summary else 0
                ),
                "next_available_date": next_slot.available_date if next_slot else None,
                "next_available_time": next_slot.start_time if next_slot else None,
                "has_availability": next_slot is not None,
                "match_score": round(total, 4),
                # Exposed so the interface can explain the ranking instead of
                # presenting an unexplained order.
                "score_breakdown": {
                    "specialty": round(specialty_score, 3),
                    "distance": round(distance_score, 3),
                    "rating": round(rating_score, 3),
                    "availability": round(availability_score, 3),
                },
            }
        )

    nearby_hospitals = []
    if scoped:
        for hospital in (hospitals if show_facilities else ()):
            if requested_hospital and requested_hospital not in _hospital_key(hospital.name):
                continue
            distance = haversine_km(latitude, longitude, hospital.latitude, hospital.longitude)
            if (not hospital_id or hospital.id == hospital_id) and matches(hospital.district, distance):
                nearby_hospitals.append({
                    "hospital_id": hospital.id, "name": hospital.name,
                    "district": hospital.district, "area": hospital.area,
                    "latitude": hospital.latitude, "longitude": hospital.longitude,
                    "distance_km": distance,
                    "phone": hospital.phone,
                })
        for directory in directories:
            registry = facility_by_id.get(directory.get("linked_registry_id"))
            linked = _linked_facility(directory, registry, by_code, by_district_name)
            if requested_hospital and not any(
                requested_hospital in _hospital_key(name)
                for name in (directory["name"], *directory.get("aliases", []), linked.name if linked else "")
            ):
                continue
            if hospital_id and (not linked or linked.id != hospital_id):
                continue
            branch_lat, branch_lon = directory.get("latitude"), directory.get("longitude")
            if linked and (branch_lat is None or branch_lon is None):
                branch_lat, branch_lon = linked.latitude, linked.longitude
            if registry and (branch_lat is None or branch_lon is None):
                branch_lat, branch_lon = registry.get("latitude"), registry.get("longitude")
            distance = haversine_km(latitude, longitude, branch_lat, branch_lon)
            if not matches(directory["district"], distance):
                continue
            if linked:
                nearby_hospitals = [row for row in nearby_hospitals if row["hospital_id"] != linked.id]
            if show_facilities:
                nearby_hospitals.append({
                    "hospital_id": linked.id if linked else None, "name": directory["name"],
                    "district": directory["district"], "area": directory["area"],
                    "distance_km": distance, "source_url": directory["source_url"],
                    "latitude": branch_lat, "longitude": branch_lon,
                    "phone": directory.get("phone") or (linked.phone if linked else None),
                    "listed_doctors": len(directory["doctors"]),
                    "linked_registry_id": directory.get("linked_registry_id"),
                    "facility_type": directory.get("facility_type"),
                    "facility_sector": directory.get("facility_sector"),
                    "directory_publisher": directory.get("directory_publisher"),
                })
            if min_fee is not None or max_fee is not None:
                continue  # The directory does not publish a comparable fee.
            for doctor in directory["doctors"]:
                if requested_name and requested_name not in " ".join(doctor["name"].casefold().split()):
                    continue
                score = _specialty_score(doctor["specialization"], specialty)
                if specialty and score < 0.35:
                    continue
                results.append({
                    "listing_source": "hospital_directory", "doctor_id": None,
                    "name": doctor["name"], "specialization": doctor["specialization"],
                    "hospital_name": directory["name"], "district": directory["district"],
                    "area": directory["area"], "hospital_phone": directory.get("phone") or (linked.phone if linked else None),
                    "hospital_id": linked.id if linked else None,
                    "distance_km": distance, "source_url": doctor.get("profile_url") or directory["source_url"],
                    "source_checked_on": directory.get("retrieved_on"),
                    "directory_publisher": directory.get("directory_publisher"),
                    "branch_url": directory.get("branch_url"),
                    "facility_sector": directory.get("facility_sector"),
                    "match_score": score, "score_breakdown": {"specialty": score},
                })
        if show_facilities and not hospital_id:
            government = []
            linked_ids = {directory.get("linked_registry_id") for directory in directories}
            for record in facilities:
                if record["registry_id"] in linked_ids:
                    continue
                if requested_hospital and requested_hospital not in _hospital_key(record["name"]):
                    continue
                lat, lon = record.get("latitude"), record.get("longitude")
                distance = haversine_km(latitude, longitude, lat, lon)
                if not matches(record["district"], distance):
                    continue
                ident = record["registry_id"]
                government.append({
                    **record, "hospital_id": None, "distance_km": distance,
                    "source_url": DGHS_PROFILE.format(ident),
                    "latitude": lat, "longitude": lon, "registry_id": ident,
                })
            nearby_hospitals.extend(_registry_matches(nearby_hospitals, government))
    if positioned:
        results.sort(key=lambda item: (
            bool(specialty and item["score_breakdown"]["specialty"] < 0.8),
            item["distance_km"], -item["match_score"], item["name"].casefold(),
        ))
    else:
        results.sort(key=lambda item: (
            -item["score_breakdown"]["specialty"], -item["match_score"], item["name"].casefold(),
        ))
    nearby_hospitals.sort(key=lambda item: (
        item["distance_km"] if item["distance_km"] is not None else float("inf"), item["name"],
    ))

    return {
        "specialty": specialty,
        "condition": condition,
        "urgent": urgent,
        "radius_km": radius_km if positioned else None,
        "nearby_hospitals": nearby_hospitals[hospital_offset:hospital_offset + hospital_limit],
        "total_nearby_hospitals": len(nearby_hospitals),
        "total_results": len(results),
        "ranked_by": "specialty match and proximity" if positioned else (
            "proximity and availability (urgent)" if urgent else "specialty match and verified rating"
        ),
        "results": results[offset:offset + limit],
    }
