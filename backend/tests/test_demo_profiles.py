# -*- coding: utf-8 -*-
"""Fictional doctor profiles must say so wherever a doctor is listed.

The seeded doctors and the demo doctor are not real clinicians, but the doctor
list and profile pages showed them as bookable under a "BMDC verified" badge,
indistinguishable from a real, verified doctor. Those listings now carry
``demo_profile``. Recommendations already leave them out.
"""
import os
import unittest

os.environ["APP_ENV"] = "test"
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_demo_profiles.db")
os.environ.setdefault("SECRET_KEY", "test-secret-key-at-least-32-characters-long")

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.models.base import Base  # noqa: E402
from app.models.doctor import Doctor  # noqa: E402
from app.models.user import User  # noqa: E402
from app.modules.doctors.demo_profiles import is_demo_profile  # noqa: E402
from app.modules.doctors.service import get_doctor_by_id_service  # noqa: E402
from app.modules.recommendations.service import recommend_doctors_service  # noqa: E402
from app.modules.triage_sessions.service import match_doctors_service  # noqa: E402


class DemoAddressTests(unittest.TestCase):
    def test_the_demo_domain_marks_a_profile_as_fictional(self):
        for email in ("d001@doctors.sasthosetu.gov.bd", "doctor@sasthosetu.gov.bd",
                      "D007@Doctors.SasthoSetu.gov.bd"):
            with self.subTest(email=email):
                self.assertTrue(is_demo_profile(email))
        for email in ("rahim@gmail.com", "doc@sasthosetu.gov.bd.example.com",
                      "doc@notsasthosetu.gov.bd", "", None, "no-at-sign"):
            with self.subTest(email=email):
                self.assertFalse(is_demo_profile(email))


class DemoProfileListingTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=engine)
        self.db = sessionmaker(bind=engine)()
        self.addCleanup(self.db.close)
        self.ids = {}
        for key, email, name in (
            ("demo", "d001@doctors.sasthosetu.gov.bd", "Dr. Seeded Example"),
            ("real", "registered.doctor@example.com", "Dr. Registered Example"),
        ):
            user = User(full_name=name, email=email, phone=f"0171{len(self.ids):07d}",
                        password_hash="not-used", role="DOCTOR", is_active=True, is_verified=True)
            self.db.add(user)
            self.db.flush()
            doctor = Doctor(user_id=user.id, bmdc_number=f"A-{90000 + len(self.ids)}",
                            specialization="Cardiology", experience_years=10,
                            consultation_fee=700.0, hospital_name="Example Hospital",
                            verification_status=True)
            self.db.add(doctor)
            self.db.flush()
            self.ids[key] = doctor.id
        self.db.commit()

    def _by_id(self, rows, key="doctor_id"):
        return {row[key]: row for row in rows if row.get(key)}

    def test_the_profile_says_whether_it_is_a_demo(self):
        self.assertTrue(get_doctor_by_id_service(self.ids["demo"], self.db)["demo_profile"])
        self.assertFalse(get_doctor_by_id_service(self.ids["real"], self.db)["demo_profile"])

    def test_the_specialty_match_says_whether_each_doctor_is_a_demo(self):
        rows = self._by_id(match_doctors_service(self.db, specialty="Cardiology"))
        self.assertTrue(rows[self.ids["demo"]]["demo_profile"])
        self.assertFalse(rows[self.ids["real"]]["demo_profile"])

    def test_recommendations_leave_demo_profiles_out(self):
        """Recommendations and the nearby-doctor card exclude them altogether."""
        result = recommend_doctors_service(self.db, specialty="Cardiology")
        rows = self._by_id(row for row in result["results"] if row.get("listing_source") == "platform")
        self.assertNotIn(self.ids["demo"], rows)
        self.assertIn(self.ids["real"], rows)


if __name__ == "__main__":
    unittest.main()
