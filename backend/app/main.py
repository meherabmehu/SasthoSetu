import logging
import os
from pathlib import Path

from fastapi import FastAPI, Depends, HTTPException
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.core.config import settings
from app.modules.contact import router as contact_router
from app.core.middleware import (
    RateLimitMiddleware,
    RequestContextMiddleware,
    SecurityHeadersMiddleware,
)
from app.core.schema_check import verify_schema
from app.core.readiness import router as readiness_router
from app.operations.sentry import initialize_sentry

from app.modules.users.routes import router as user_router
from app.modules.auth.routes import router as auth_router
from app.modules.patients.routes import router as patient_router
from app.modules.patients.consent import router as consent_router
from app.modules.doctors.routes import (
    router as doctor_router
)
from app.modules.appointments.routes import (
    router as appointment_router
)
from app.modules.prescriptions.routes import (
    router as prescription_router
)
from app.modules.medical_records.routes import (
    router as medical_record_router
)
from app.modules.doctor_availability.routes import (
    router as doctor_availability_router
)
from app.modules.dashboard.routes import (
    router as dashboard_router
)
from app.modules.patient_history.routes import (
    router as patient_history_router
)

from app.modules.notifications.routes import (
    router as notification_router
)
from app.modules.admin.routes import (
    router as admin_router
)

from app.modules.files.routes import (
    router as file_router
)
from app.modules.symptom_checker.routes import (
    router as symptom_checker_router
)
from app.modules.hospitals.routes import (
    router as hospital_router
)
from app.modules.triage_sessions.routes import (
    router as triage_session_router
)
from app.modules.consultations.routes import (
    router as consultation_router
)
from app.modules.providers.routes import (
    router as provider_router
)
from app.modules.payments.routes import (
    router as payment_router
)
from app.modules.fhir.routes import (
    router as fhir_router
)
from app.modules.rural.routes import (
    router as rural_router
)
from app.modules.reviews.routes import (
    router as review_router
)
from app.modules.recommendations.routes import (
    router as recommendation_router
)
from app.modules.ai.routes import (
    router as ai_router
)
from app.modules.docs.routes import router as docs_router, _is_public, _publication
from app.core.dependencies import get_db
from sqlalchemy.orm import Session

logging.basicConfig(
    level=logging.DEBUG if settings.debug else logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)

# Optional, privacy-preserving error monitoring. No DSN means no outbound call.
initialize_sentry()

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    debug=settings.debug,
    description=(
        "AI-assisted health platform for Bangladesh: bilingual triage, "
        "doctor matching, consultations, verifiable prescriptions, hospital "
        "capacity, labs, pharmacies, payments and FHIR R4 interoperability."
    ),
    docs_url="/api-docs",
    redoc_url="/api-redoc",
)
app.include_router(readiness_router)
app.include_router(contact_router, prefix="/api/v1", tags=["Contact"])

# Middleware runs bottom-up, so rate limiting is evaluated before the handler
# and request logging wraps everything.
app.add_middleware(SecurityHeadersMiddleware)

# The whole automated suite shares one client address, so a per-client cap
# would throttle the tests rather than any real abuse.
if settings.app_env != "test":
    app.add_middleware(RateLimitMiddleware)

app.add_middleware(RequestContextMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_origin_regex=settings.cors_origin_regex,
    allow_credentials="*" not in settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID", "X-Response-Time-ms"],
)

app.include_router(
    user_router,
    prefix="/api/v1",
    tags=["Users"]
)

app.include_router(
    auth_router,
    prefix="/api/v1/auth",
    tags=["Authentication"]
)

app.include_router(
    patient_router,
    prefix="/api/v1",
    tags=["Patients"]
)
app.include_router(consent_router, prefix="/api/v1", tags=["Patient consent"])
app.include_router(
    doctor_router,
    prefix="/api/v1",
    tags=["Doctors"]
)

app.include_router(
    appointment_router,
    prefix="/api/v1",
    tags=["Appointments"]
)
# Registered before the legacy prescription router: the static /prescriptions
# paths here would otherwise be captured by /prescriptions/{doctor_id}.
app.include_router(
    consultation_router,
    prefix="/api/v1",
    tags=["Consultations"]
)
app.include_router(
    prescription_router,
    prefix="/api/v1",
    tags=["Prescriptions"]
)
app.include_router(
    medical_record_router,
    prefix="/api/v1",
    tags=["Medical Records"]
)
app.include_router(
    doctor_availability_router,
    prefix="/api/v1",
    tags=["Doctor Availability"]
)
app.include_router(
    dashboard_router,
    prefix="/api/v1",
    tags=["Dashboard"]
)
app.include_router(
    patient_history_router,
    prefix="/api/v1",
    tags=["Patient History"]
)
app.include_router(
    notification_router,
    prefix="/api/v1",
    tags=["Notifications"]
)
app.include_router(
    admin_router,
    prefix="/api/v1",
    tags=["Admin"]
)
app.include_router(
    file_router,
    prefix="/api/v1",
    tags=["Files"]
)
app.include_router(
    symptom_checker_router,
    prefix="/api/v1",
    tags=["AI Health Assistant"]
)
app.include_router(
    hospital_router,
    prefix="/api/v1",
    tags=["Hospitals"]
)
app.include_router(
    triage_session_router,
    prefix="/api/v1",
    tags=["Triage Sessions"]
)
app.include_router(
    provider_router,
    prefix="/api/v1",
    tags=["Labs & Pharmacies"]
)
app.include_router(
    payment_router,
    prefix="/api/v1",
    tags=["Payments"]
)
app.include_router(
    fhir_router,
    prefix="/api/v1",
    tags=["FHIR Interoperability"]
)
app.include_router(
    review_router,
    prefix="/api/v1",
    tags=["Reviews"]
)
app.include_router(
    recommendation_router,
    prefix="/api/v1",
    tags=["Recommendations"]
)
app.include_router(
    rural_router,
    prefix="/api/v1",
    tags=["Rural Access"]
)
app.include_router(
    ai_router,
    prefix="/api/v1",
    tags=["BanglaMed-AI"]
)
app.include_router(docs_router, prefix="/api/v1", tags=["Live documentation"])
@app.on_event("startup")
def check_schema_on_startup() -> None:
    """Warn loudly if the code is ahead of the database.

    Pulling new code without migrating otherwise shows up as an unexplained
    500 the first time someone uses the affected feature.
    """
    verify_schema()


@app.get("/health")
def health_check():
    return {
        "status": "healthy"
    }


# Serving the pages from the API is what lets the whole application run as a
# single service, which is all a free hosting plan allows. It is mounted last
# so that every /api/v1 route above is matched first, and only when the built
# frontend is actually present - during development the pages are served
# separately and this stays out of the way.
_FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
_BUILT = _FRONTEND / "dist"
_test_source = settings.app_env == "test" and os.environ.get("QA_FRONTEND_SOURCE") == "1"
_PAGES = _BUILT if not _test_source and (_BUILT / "index.html").exists() else _FRONTEND
_DOCS_PAGE = _PAGES / "docs.html"
if not _DOCS_PAGE.exists():
    # A stale local dist directory must not make the new public page vanish.
    # Deployment builds copy docs.html into dist; source is the safe dev fallback.
    _DOCS_PAGE = _FRONTEND / "docs.html"


@app.get("/docs", include_in_schema=False)
@app.get("/docs.html", include_in_schema=False)
def documentation_showcase(db: Session = Depends(get_db)):
    """Public judging and technical documentation, gated before any HTML is sent."""
    if not _is_public(_publication(db)):
        raise HTTPException(status_code=404, detail="Documentation is not available at this time.",
                            headers={"Cache-Control": "no-store"})
    return FileResponse(_DOCS_PAGE, headers={"Cache-Control": "no-store"})

class FrontendFiles(StaticFiles):
    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        if path == "." or Path(path).suffix in {".html", ".js", ".css", ".webmanifest"}:
            response.headers["Cache-Control"] = "no-cache"
        return response


if (_PAGES / "index.html").exists():
    app.mount(
        "/",
        FrontendFiles(directory=str(_PAGES), html=True),
        name="frontend",
    )
else:
    @app.get("/")
    def root():
        return {
            "message": "SasthoSetu API Running"
        }
