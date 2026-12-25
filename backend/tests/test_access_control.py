# -*- coding: utf-8 -*-
"""Every endpoint is either deliberately public or requires a token.

Two distinct concerns are covered here.

The first is confidentiality: several endpoints served patient prescriptions,
medical records, uploaded files and notifications to anyone holding a user id,
with no token at all. Those are the tests that matter most.

The second is the product decision that clinical features require an account,
with a deliberately small exemption list for the paths that must keep working
for someone who has no account and may be in an emergency.
"""
import os
import tempfile
import unittest
import uuid
from datetime import date, timedelta
from pathlib import Path

_TMP = tempfile.mkdtemp()
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_TMP).as_posix()}/access.db"
os.environ.setdefault("SECRET_KEY", "test-secret-key-at-least-32-characters-long")

from fastapi.testclient import TestClient  # noqa: E402

from app.core.database import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models.base import Base  # noqa: E402
from app.models.doctor import Doctor  # noqa: E402
from app.models.user import User  # noqa: E402


def _future(days):
    """A date this many days from today.

    Slot and appointment dates must stay in the future or the booking rules
    reject them, so they are derived from today rather than written as fixed
    dates that quietly expire.
    """

    return (date.today() + timedelta(days=days)).isoformat()


class AccessTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Base.metadata.create_all(bind=engine)
        cls.client = TestClient(app, raise_server_exceptions=False)

    def _account(self, role="PATIENT"):
        email = f"{role.lower()}-{uuid.uuid4().hex[:8]}@example.com"
        password = "Passw0rd@123"
        self.client.post(
            "/api/v1/users",
            json={
                "full_name": f"Test {role}",
                "email": email,
                "phone": f"017{uuid.uuid4().int % 100000000:08d}",
                "password": password,
            },
        )
        session = SessionLocal()
        try:
            user = session.query(User).filter(User.email == email).first()
            if role != "PATIENT":
                user.role = role
                session.commit()
            user_id = user.id
        finally:
            session.close()

        login = self.client.post(
            "/api/v1/auth/login", json={"email": email, "password": password}
        )
        return user_id, {"Authorization": f"Bearer {login.json()['access_token']}"}


class HealthRecordConfidentialityTests(AccessTestCase):
    """No health record may be readable without authentication."""

    def test_patient_records_are_not_readable_anonymously(self):
        victim_id, _ = self._account("PATIENT")

        paths = [
            f"/api/v1/prescriptions/patient/{victim_id}",
            f"/api/v1/medical-records/patient/{victim_id}",
            f"/api/v1/patients/{victim_id}/history",
            f"/api/v1/files/{victim_id}",
            f"/api/v1/notifications/{victim_id}",
        ]
        for path in paths:
            with self.subTest(path=path):
                self.assertEqual(401, self.client.get(path).status_code)

    def test_file_download_and_delete_require_a_token(self):
        self.assertEqual(
            401, self.client.get("/api/v1/files/download/any-id").status_code
        )
        self.assertEqual(401, self.client.delete("/api/v1/files/any-id").status_code)

    def test_one_patient_cannot_read_another_patients_records(self):
        victim_id, _ = self._account("PATIENT")
        _, attacker = self._account("PATIENT")

        for path in (
            f"/api/v1/prescriptions/patient/{victim_id}",
            f"/api/v1/patients/{victim_id}/history",
            f"/api/v1/notifications/{victim_id}",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    403, self.client.get(path, headers=attacker).status_code
                )

    def test_an_unrelated_clinician_cannot_read_a_patient_record(self):
        """The doctor role alone does not establish treatment or consent."""
        victim_id, victim = self._account("PATIENT")
        self.client.post(
            f"/api/v1/patients/{victim_id}",
            json={
                "date_of_birth": "1990-01-01",
                "gender": "FEMALE",
                "blood_group": "B+",
                "height_cm": 158.0,
                "weight_kg": 55.0,
                "emergency_contact": "01711111111",
                "address": "Dhaka",
            },
            headers=victim,
        )
        _, doctor = self._account("DOCTOR")
        response = self.client.get(
            f"/api/v1/prescriptions/patient/{victim_id}", headers=doctor
        )
        self.assertEqual(403, response.status_code)

    def test_a_clinician_may_not_read_a_patients_notifications(self):
        """Personal correspondence is not part of the clinical record."""
        victim_id, _ = self._account("PATIENT")
        _, doctor = self._account("DOCTOR")
        response = self.client.get(
            f"/api/v1/notifications/{victim_id}", headers=doctor
        )
        self.assertEqual(403, response.status_code)


class FeatureGatingTests(AccessTestCase):
    """Clinical features require an account."""

    GATED = [
        ("POST", "/api/v1/triage", {"symptoms": "জ্বর", "age_years": 30}),
        ("POST", "/api/v1/triage/sessions", {"symptoms": "জ্বর", "age_years": 30}),
        ("GET", "/api/v1/pharmacies/search?medicine=Napa", None),
        ("GET", "/api/v1/lab-tests", None),
        ("GET", "/api/v1/doctors", None),
        ("GET", "/api/v1/doctors/match", None),
        ("GET", "/api/v1/recommendations/doctors", None),
        ("GET", "/api/v1/hospitals", None),
        ("GET", "/api/v1/hospitals/nearby", None),
        ("GET", "/api/v1/providers", None),
        ("POST", "/api/v1/ai/triage-ml", {"symptoms": "chest pain"}),
        ("POST", "/api/v1/ai/drug-check", {"drugs": ["aspirin", "warfarin"]}),
        ("GET", "/api/v1/population/surveillance", None),
    ]

    def test_gated_endpoints_reject_anonymous_callers(self):
        for method, path, body in self.GATED:
            with self.subTest(path=path):
                response = (
                    self.client.get(path)
                    if method == "GET"
                    else self.client.post(path, json=body)
                )
                self.assertEqual(401, response.status_code)

    def test_gated_endpoints_work_once_signed_in(self):
        _, headers = self._account("PATIENT")
        for method, path, body in self.GATED:
            with self.subTest(path=path):
                response = (
                    self.client.get(path, headers=headers)
                    if method == "GET"
                    else self.client.post(path, json=body, headers=headers)
                )
                self.assertNotIn(response.status_code, (401, 403))


class AppointmentOwnershipTests(AccessTestCase):
    """An appointment may only be touched by its patient, doctor or an admin.

    Booking, reading, cancelling and rescheduling were reachable with no token
    at all, which allowed a stranger to make a booking in a patient's name and
    to cancel a real one.
    """

    def _book(self):
        patient_id, headers = self._account("PATIENT")
        self.client.post(
            f"/api/v1/patients/{patient_id}",
            json={
                "date_of_birth": "1990-05-05",
                "gender": "MALE",
                "blood_group": "O+",
                "height_cm": 170.0,
                "weight_kg": 70.0,
                "emergency_contact": f"017{uuid.uuid4().int % 100000000:08d}",
                "address": "Dhaka",
            },
            headers=headers,
        )

        doctor_user_id, doctor_headers = self._account("DOCTOR")
        self.client.post(
            f"/api/v1/doctors/{doctor_user_id}",
            json={
                "bmdc_number": f"BMDC-{uuid.uuid4().hex[:8].upper()}",
                "specialization": "Cardiology",
                "experience_years": 5,
                "consultation_fee": 500.0,
                "hospital_name": "Test Hospital",
                "bio": "Cardiologist",
            },
            headers=doctor_headers,
        )
        session = SessionLocal()
        try:
            doctor = (
                session.query(Doctor)
                .filter(Doctor.user_id == doctor_user_id)
                .first()
            )
            doctor.verification_status = True
            session.commit()
            doctor_id = doctor.id
        finally:
            session.close()
        slot = self.client.post(
            f"/api/v1/doctor-availability/{doctor_id}",
            json={
                "available_date": _future(2),
                "start_time": "10:00",
                "end_time": "11:00",
            },
            headers=doctor_headers,
        )
        self.assertIn(slot.status_code, (200, 201), slot.text)

        booking = self.client.post(
            f"/api/v1/appointments/{patient_id}",
            json={
                "doctor_id": doctor_id,
                "appointment_date": _future(2),
                "appointment_time": "10:00",
                "reason": "routine cardiac review",
            },
            headers=headers,
        )
        self.assertIn(booking.status_code, (200, 201), booking.text)

        listed = self.client.get(
            f"/api/v1/appointments/patient/{patient_id}", headers=headers
        ).json()
        return patient_id, headers, doctor_headers, listed[-1]["id"]

    def test_anonymous_callers_cannot_reach_appointments(self):
        patient_id, headers, _, appointment_id = self._book()
        attempts = [
            ("GET", f"/api/v1/appointments/patient/{patient_id}", None),
            ("POST", f"/api/v1/appointments/{patient_id}", {
                "doctor_id": "x",
                "appointment_date": _future(3),
                "appointment_time": "10:00",
                "reason": "booking without an account",
            }),
            ("PATCH", f"/api/v1/appointments/{appointment_id}/cancel", {}),
            ("PATCH", f"/api/v1/appointments/{appointment_id}/status", {
                "status": "CONFIRMED"}),
        ]
        for method, path, body in attempts:
            with self.subTest(path=path):
                response = self.client.request(method, path, json=body)
                self.assertEqual(401, response.status_code, response.text)

    def test_a_patient_cannot_touch_another_patients_appointment(self):
        patient_id, _, _, appointment_id = self._book()
        _, other = self._account("PATIENT")

        self.assertEqual(
            403,
            self.client.get(
                f"/api/v1/appointments/patient/{patient_id}", headers=other
            ).status_code,
        )
        self.assertEqual(
            403,
            self.client.patch(
                f"/api/v1/appointments/{appointment_id}/cancel",
                json={},
                headers=other,
            ).status_code,
        )

    def test_a_patient_may_cancel_but_not_complete_their_own_appointment(self):
        _, headers, _, appointment_id = self._book()

        self.assertEqual(
            403,
            self.client.patch(
                f"/api/v1/appointments/{appointment_id}/status",
                json={"status": "COMPLETED"},
                headers=headers,
            ).status_code,
        )
        self.assertEqual(
            200,
            self.client.patch(
                f"/api/v1/appointments/{appointment_id}/cancel",
                json={},
                headers=headers,
            ).status_code,
        )


class PublicSurfaceTests(AccessTestCase):
    """The exemptions, each for a reason worth stating."""

    def test_registration_and_login_stay_open(self):
        for path, body in [
            ("/api/v1/users", {
                "full_name": "New User",
                "email": f"new-{uuid.uuid4().hex[:8]}@example.com",
                "phone": f"017{uuid.uuid4().int % 100000000:08d}",
                "password": "Passw0rd@123",
            }),
            ("/api/v1/auth/login", {"email": "nobody@example.com", "password": "x"}),
        ]:
            with self.subTest(path=path):
                # Login may reject the credentials, but must not demand a token.
                response = self.client.post(path, json=body)
                self.assertNotEqual(
                    403, response.status_code, "must not require authentication"
                )

    def test_prescription_verification_stays_open(self):
        """A pharmacy counter checking a prescription is not a platform user."""
        response = self.client.post(
            "/api/v1/prescriptions/verify", json={"verification_code": "ABCD1234"}
        )
        self.assertEqual(200, response.status_code)

    def test_sms_and_ivr_stay_open(self):
        """Someone without a smartphone or an account can still get triaged."""
        sms = self.client.post(
            "/api/v1/rural/sms/triage", json={"text": "বুকে ব্যথা"}
        )
        self.assertEqual(200, sms.status_code)
        self.assertEqual(200, self.client.get("/api/v1/rural/ivr/menu").status_code)

    def test_health_check_stays_open(self):
        self.assertEqual(200, self.client.get("/health").status_code)


class NewAccountTests(AccessTestCase):
    """A freshly registered account can open every page it is offered.

    Registration creates a user but not a patient record, and the history
    endpoints resolved the caller through that record. A new user therefore
    met a 404 on their own appointments and prescriptions instead of an
    empty list.
    """

    def test_a_new_account_sees_empty_history_not_an_error(self):
        user_id, headers = self._account("PATIENT")

        for path in (
            f"/api/v1/appointments/patient/{user_id}",
            f"/api/v1/prescriptions/records/{user_id}",
            f"/api/v1/lab-orders/patient/{user_id}",
        ):
            with self.subTest(path=path):
                response = self.client.get(path, headers=headers)
                self.assertEqual(200, response.status_code, response.text)
                self.assertEqual([], response.json())


class NoUnguardedRouteTests(AccessTestCase):
    """Every route must be guarded unless it is on the public list.

    The gaps found so far were all the same mistake: a route was added without
    an authentication dependency and nothing failed. This test inverts that,
    so a new unguarded route breaks the build rather than leaking quietly.
    """

    PUBLIC = {
        "/",
        "/health",
        "/openapi.json",
        "/docs",
        "/docs/oauth2-redirect",
        "/api-docs",
        "/api-redoc",
        "/api/v1/users",
        "/api/v1/contact",
        "/api/v1/auth/login",
        "/api/v1/prescriptions/verify",
        "/api/v1/rural/sms/triage",
        "/api/v1/rural/ivr/menu",
        "/api/v1/rural/ivr/select",
        "/api/v1/fhir/metadata",
        "/api/v1/payments/methods",
        "/api/v1/payments/callback",
        # Readiness probe for the host: reports booleans only.
        "/ready",
        # Account recovery and session renewal happen before a user can sign
        # in. Each consumes a single-use token or only sends a link.
        "/api/v1/auth/forgot-password",
        "/api/v1/auth/reset-password",
        "/api/v1/auth/verify-email",
        "/api/v1/auth/refresh",
        # Clinician self-registration. The profile stays unverified until an
        # administrator checks the BMDC number.
        "/api/v1/auth/register-doctor",
        # Public documentation showcase. Each handler returns 404 unless an
        # administrator has published it, and exposes aggregate counts only.
        "/docs.html",
        "/api/v1/docs/public",
        "/api/v1/docs/status",
        "/api/v1/docs/export",
        "/api/v1/docs/cases/{case_id}",
        "/api/v1/docs/data-catalog",
        "/api/v1/docs/references/search",
    }

    GUARDS = (
        "get_current_user",
        "require_admin",
        "require_doctor",
        "require_self_or_admin",
        "require_self_or_clinician",
        "get_optional_user",
    )

    @staticmethod
    def _all_routes():
        """Every route the application serves, including included routers.

        FastAPI 0.137 keeps each include_router() call as one wrapper entry
        in app.routes instead of copying its routes there, so iterating
        app.routes alone never reaches /api/v1.
        """
        for route in app.routes:
            contexts = getattr(route, "effective_route_contexts", None)
            if contexts is not None:
                yield from contexts()
            else:
                yield route

    def test_every_route_is_guarded_or_deliberately_public(self):
        import inspect

        routes = list(self._all_routes())
        paths = {getattr(route, "path", "") for route in routes}
        # If the walk stops reaching the API routers, this check would pass
        # while inspecting nothing. Fail instead.
        self.assertIn("/api/v1/auth/login", paths)
        self.assertIn("/api/v1/admin/users", paths)

        unguarded = []
        for route in routes:
            endpoint = getattr(route, "endpoint", None)
            path = getattr(route, "path", "")
            if endpoint is None or path in self.PUBLIC:
                continue
            try:
                source = inspect.getsource(endpoint)
            except (OSError, TypeError):
                continue
            if not any(guard in source for guard in self.GUARDS):
                unguarded.append(path)

        self.assertEqual(
            [],
            sorted(unguarded),
            "these routes take no authenticated user and are not listed as "
            "public; add a guard or justify them in PUBLIC",
        )


class OperationsDashboardTests(AccessTestCase):
    def test_operations_summary_is_admin_only_and_never_claims_live_providers(self):
        self.assertEqual(401, self.client.get("/api/v1/admin/operations/summary").status_code)
        _, patient_headers = self._account("PATIENT")
        self.assertEqual(
            403,
            self.client.get(
                "/api/v1/admin/operations/summary", headers=patient_headers
            ).status_code,
        )

        _, admin_headers = self._account("ADMIN")
        response = self.client.get(
            "/api/v1/admin/operations/summary?hours=999", headers=admin_headers
        )
        self.assertEqual(200, response.status_code, response.text)
        body = response.json()
        self.assertEqual(168, body["ai_telemetry"]["window_hours"])
        self.assertFalse(body["providers"]["live_integrations_enabled"])
        self.assertFalse(body["providers"]["messaging"]["live_enabled"])
        self.assertTrue(all(
            not provider["live_enabled"]
            for provider in body["providers"]["payments"]
        ))
        self.assertIn("release", body)
        self.assertFalse(body["alert_webhook"]["enabled"])

    def test_manual_alert_dispatch_is_admin_only_and_safe_when_disabled(self):
        self.assertEqual(
            401,
            self.client.post("/api/v1/admin/operations/dispatch-alerts").status_code,
        )
        _, admin_headers = self._account("ADMIN")
        response = self.client.post(
            "/api/v1/admin/operations/dispatch-alerts", headers=admin_headers
        )
        self.assertEqual(200, response.status_code, response.text)
        self.assertFalse(response.json()["delivery"]["enabled"])
        self.assertEqual(0, response.json()["delivery"]["sent"])


if __name__ == "__main__":
    unittest.main()


class AdminUserManagementTests(AccessTestCase):
    def test_admin_cannot_disable_their_own_account(self):
        admin_id, headers = self._account("ADMIN")
        response = self.client.patch(f"/api/v1/admin/users/{admin_id}/disable", headers=headers)
        self.assertEqual(400, response.status_code, response.text)
        self.assertEqual(200, self.client.get("/api/v1/admin/users", headers=headers).status_code)

    def test_admin_cannot_delete_their_own_account(self):
        admin_id, headers = self._account("ADMIN")
        response = self.client.delete(f"/api/v1/admin/users/{admin_id}", headers=headers)
        self.assertEqual(400, response.status_code, response.text)
        self.assertEqual(200, self.client.get("/api/v1/admin/users", headers=headers).status_code)

    def test_a_user_with_records_is_kept_and_should_be_disabled_instead(self):
        from app.models.triage_session import TriageSession

        _, headers = self._account("ADMIN")
        user_id, _ = self._account()
        session = SessionLocal()
        try:
            session.add(TriageSession(user_id=user_id, input_text="fever", engine="rules", triage_level="GP_VISIT"))
            session.commit()
        finally:
            session.close()
        response = self.client.delete(f"/api/v1/admin/users/{user_id}", headers=headers)
        self.assertEqual(409, response.status_code, response.text)
        self.assertEqual(200, self.client.get(f"/api/v1/admin/users/{user_id}", headers=headers).status_code)

    def test_a_user_with_no_records_can_be_deleted(self):
        _, headers = self._account("ADMIN")
        user_id, _ = self._account()
        response = self.client.delete(f"/api/v1/admin/users/{user_id}", headers=headers)
        self.assertEqual(200, response.status_code, response.text)
        self.assertEqual(404, self.client.get(f"/api/v1/admin/users/{user_id}", headers=headers).status_code)
