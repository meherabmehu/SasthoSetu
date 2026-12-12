from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.models.appointment import Appointment
from app.models.consultation import Consultation
from app.models.doctor import Doctor
from app.models.hospital import Hospital, Ward
from app.models.medical_record import MedicalRecord
from app.models.patient import Patient
from app.models.prescription import Prescription
from app.models.prescription_item import PrescriptionRecord
from app.models.triage_session import TriageSession
from app.models.user import User


def _count(model, name, *conditions):
    return select(func.count()).select_from(model).where(*conditions).scalar_subquery().label(name)


def get_dashboard_stats_service(db: Session) -> dict:
    """Return dashboard totals in one database round trip."""
    def active_beds(expression, name):
        return (
            select(func.coalesce(func.sum(expression), 0))
            .select_from(Ward)
            .join(Hospital, Hospital.id == Ward.hospital_id)
            .where(Hospital.is_active.is_(True))
            .scalar_subquery()
            .label(name)
        )

    free = Ward.total_beds - Ward.occupied_beds
    stats = db.execute(select(
        _count(User, "total_users"),
        _count(Patient, "total_patients"),
        _count(Doctor, "total_doctors"),
        _count(Doctor, "verified_doctors", Doctor.verification_status.is_(True)),
        _count(Doctor, "pending_doctors", Doctor.verification_status.is_(False)),
        _count(Appointment, "total_appointments"),
        _count(Appointment, "completed_appointments", Appointment.status == "COMPLETED"),
        _count(Appointment, "cancelled_appointments", Appointment.status == "CANCELLED"),
        _count(Prescription, "total_prescriptions"),
        _count(MedicalRecord, "total_medical_records"),
        _count(TriageSession, "total_triage_sessions"),
        _count(TriageSession, "emergency_triage_sessions", TriageSession.severity_level == 5),
        _count(Consultation, "total_consultations"),
        _count(PrescriptionRecord, "signed_prescriptions"),
        _count(PrescriptionRecord, "dispensed_prescriptions", PrescriptionRecord.status == "DISPENSED"),
        _count(Hospital, "total_hospitals", Hospital.is_active.is_(True)),
        active_beds(Ward.total_beds, "total_beds"),
        active_beds(case((free > 0, free), else_=0), "available_beds"),
    )).mappings().one()
    return dict(stats)
