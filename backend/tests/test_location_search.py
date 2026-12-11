import unittest
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models.base import Base
from app.models.doctor import Doctor
from app.models.hospital import Hospital
from app.models.provider import PharmacyStock, Provider
from app.models.user import User
from app.modules.local_directory import read_directory
from app.modules.providers.service import search_stock_service
from app.modules.recommendations.service import _specialty_score, recommend_doctors_service


class LocationSearchTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.addCleanup(self.engine.dispose)
        self.addCleanup(self.db.close)

    def test_gps_keeps_doctors_within_radius_and_orders_by_distance(self):
        for name, latitude in (("Near hospital", 23.76), ("Other hospital", 23.82), ("Far hospital", 24.3)):
            self.db.add(Hospital(id=name, code=name, name=name, district="Dhaka",
                                 latitude=latitude, longitude=90.4))
            self.db.add(User(id=name, full_name=name, email=f"{latitude}@example.test",
                             phone=str(latitude), password_hash="fixture", role="DOCTOR"))
            self.db.add(Doctor(id=name, user_id=name, bmdc_number=name,
                               specialization="Cardiology", experience_years=1,
                               consultation_fee=100, hospital_name=name,
                               verification_status=True))
        self.db.commit()
        with patch("app.modules.recommendations.service.read_directory", return_value=[]):
            payload = recommend_doctors_service(
                self.db, specialty="Cardiology", latitude=23.75, longitude=90.4, radius_km=15,
            )
        self.assertEqual([item["hospital_name"] for item in payload["results"]],
                         ["Near hospital", "Other hospital"])
        self.assertEqual([item["name"] for item in payload["nearby_hospitals"]],
                         ["Near hospital", "Other hospital"])

    def test_hospital_directory_entries_use_official_profiles_without_platform_booking(self):
        payload = recommend_doctors_service(
            self.db, specialty="ENT", latitude=23.810188, longitude=90.431355, radius_km=3,
            hospital_name="Evercare",
        )
        entries = payload["results"]
        self.assertTrue(entries)
        self.assertTrue(all(row["listing_source"] == "hospital_directory" for row in entries))
        self.assertTrue(all(row["doctor_id"] is None for row in entries))
        self.assertTrue(any(row["source_url"].startswith("https://www.evercarebd.com/") for row in entries))
        self.assertTrue(all(row["source_url"].startswith((
            "https://www.evercarebd.com/", "https://www.populardiagnostic.com/",
        )) for row in entries))

    def test_bangla_district_and_name_find_published_branch_without_gps(self):
        response = recommend_doctors_service(
            self.db, district="কুড়িগ্রাম", doctor_name="Dr.",
        )
        self.assertTrue(response["results"])
        self.assertTrue(all(row["district"] == "Kurigram" and row["distance_km"] is None
                            for row in response["results"]))

    def test_new_public_roster_uses_branch_coordinates_for_gps(self):
        close = recommend_doctors_service(
            self.db, specialty="Cardiology", latitude=22.36329, longitude=91.83577, radius_km=1,
            hospital_name="Parkview",
        )
        distant = recommend_doctors_service(
            self.db, specialty="Cardiology", latitude=23.74167, longitude=90.38316, radius_km=10,
            hospital_name="Parkview",
        )
        self.assertTrue(close["results"])
        self.assertTrue(all(row["distance_km"] == 0 and row["source_url"].startswith("https://parkview.com.bd/")
                            for row in close["results"]))
        self.assertEqual(distant["results"], [])

    def test_branch_labels_match_bangla_and_english_specialties(self):
        self.assertEqual(_specialty_score("হৃদরোগ বিশেষজ্ঞ", "Cardiology"), 0.8)
        self.assertEqual(_specialty_score("Senior Consultant Cardiologist", "Cardiology"), 0.8)
        self.assertEqual(_specialty_score("Cardiac Surgeon", "Cardiology"), 0.1)
        self.assertEqual(_specialty_score("General Dentistry", "ENT"), 0.1)

    def test_regional_rosters_cover_each_registry_district(self):
        files = ("hospital_doctor_directories.json", "popular_consultant_branches.json",
                 "additional_hospital_doctors.json", "regional_doctor_directories.json")
        populated = {row["district"] for name in files for row in read_directory(name) if row["doctors"]}
        self.assertEqual(populated, {row["district"] for row in read_directory("dghs_care_facilities.json")})

    def test_regional_private_and_public_results_keep_source_and_location(self):
        result = recommend_doctors_service(
            self.db, latitude=22.643156, longitude=90.204817, radius_km=1, district="ঝালকাঠি",
        )
        self.assertTrue(result["results"])
        first = result["results"][0]
        self.assertEqual(first["hospital_name"], "New Labaid Medical Services")
        self.assertEqual(first["facility_sector"], "private")
        self.assertEqual(first["directory_publisher"], "HealthCareBD")
        self.assertEqual(first["distance_km"], 0)
        self.assertTrue(first["branch_url"].endswith("/39882/profile"))
        self.assertTrue(any(r["facility_sector"] == "public" for r in result["results"]))

    def test_pharmacy_locations_and_provider_stock_are_separate(self):
        for code, latitude, price in (("REAL1", 23.76, 9.0), ("REAL2", 23.81, 1.0), ("PHAR0001", 23.75, 0.5)):
            provider = Provider(id=code, code=code, name=code, provider_type="PHARMACY",
                                district="Dhaka", latitude=latitude, longitude=90.4)
            self.db.add(provider)
            self.db.add(PharmacyStock(provider_id=code, brand_name="Napa",
                                      generic_name="paracetamol", unit_price_bdt=price,
                                      quantity_available=10))
        self.db.commit()
        payload = search_stock_service(self.db, "Napa 500", latitude=23.75, longitude=90.4, radius_km=15)
        self.assertEqual(payload["resolved_generic"], "paracetamol")
        self.assertEqual([item["provider_id"] for item in payload["results"]], ["REAL1", "REAL2"])
        self.assertTrue(payload["nearby_pharmacies"])
        self.assertTrue(all("quantity_available" not in item for item in payload["nearby_pharmacies"]))
        self.assertEqual(
            [p["distance_km"] for p in payload["nearby_pharmacies"]],
            sorted(p["distance_km"] for p in payload["nearby_pharmacies"]),
        )

    def test_district_search_works_without_permissions(self):
        payload = search_stock_service(self.db, "Napa", district="চট্টগ্রাম")
        self.assertTrue(payload["nearby_pharmacies"])
        self.assertTrue(all(row["district"] == "Chattogram" for row in payload["nearby_pharmacies"]))

    def test_registry_branch_without_coordinates_is_only_available_by_district(self):
        records = [
            {"registry_id": "10", "code": "10", "name": "One campus",
             "district": "Rangpur", "latitude": 25.75, "longitude": 89.25},
            {"registry_id": "11", "code": "11", "name": "Another campus", "district": "Rangpur"},
        ]
        with patch("app.modules.recommendations.service.read_directory",
                   side_effect=lambda filename: records if filename == "dghs_care_facilities.json" else []):
            nearby = recommend_doctors_service(self.db, latitude=25.75, longitude=89.25)
            district = recommend_doctors_service(self.db, district="Rangpur")
        self.assertEqual([r["registry_id"] for r in nearby["nearby_hospitals"]], ["10"])
        self.assertEqual({r["registry_id"] for r in district["nearby_hospitals"]}, {"10", "11"})
        self.assertTrue(nearby["nearby_hospitals"][0]["source_url"].startswith("https://hrm.dghs.gov.bd/"))
