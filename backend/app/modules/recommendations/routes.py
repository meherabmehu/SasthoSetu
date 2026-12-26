from fastapi import APIRouter
from fastapi import Depends
from fastapi import Query

from sqlalchemy.orm import Session

from app.core.dependencies import get_db
from app.core.geography import DEFAULT_SEARCH_KM
from app.core.security import get_current_user

from app.modules.recommendations.service import recommend_doctors_service
from app.modules.local_directory import read_directory

router = APIRouter()


@router.get("/recommendations/districts")
def search_districts(current_user=Depends(get_current_user)):
    return sorted({row["district"] for row in read_directory("dghs_care_facilities.json")})


@router.get("/recommendations/doctors")
def recommend_doctors(
    specialty: str | None = None,
    condition: str | None = None,
    latitude: float | None = Query(default=None, ge=-90, le=90),
    longitude: float | None = Query(default=None, ge=-180, le=180),
    district: str | None = None,
    urgent: bool = False,
    min_fee: float | None = Query(default=None, ge=0),
    max_fee: float | None = Query(default=None, ge=0),
    radius_km: float = Query(default=DEFAULT_SEARCH_KM, ge=1, le=100),
    hospital_id: str | None = Query(default=None, max_length=80),
    doctor_name: str | None = Query(default=None, max_length=100),
    hospital_name: str | None = Query(default=None, max_length=150),
    offset: int = Query(default=0, ge=0, le=10000),
    limit: int = Query(default=10, ge=1, le=50),
    hospital_offset: int = Query(default=0, ge=0, le=20000),
    hospital_limit: int = Query(default=8, ge=1, le=50),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    """Rank doctors for a condition near a location, by verified quality.

    Weighting shifts with urgency: proximity and availability dominate for an
    emergency, reputation for a routine complaint.
    """
    return recommend_doctors_service(
        db,
        specialty=specialty,
        condition=condition,
        latitude=latitude,
        longitude=longitude,
        district=district,
        urgent=urgent,
        min_fee=min_fee,
        max_fee=max_fee,
        limit=limit,
        radius_km=radius_km,
        hospital_id=hospital_id,
        doctor_name=doctor_name,
        hospital_name=hospital_name,
        offset=offset,
        hospital_offset=hospital_offset,
        hospital_limit=hospital_limit,
    )
