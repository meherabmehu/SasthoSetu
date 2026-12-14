"""Live documentation API with server-enforced publication controls."""
import csv
import io
import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator
from sqlalchemy.orm import Session

from app.core.dependencies import get_db
from app.core.security import require_admin
from app.models.ai_inference_event import AIInferenceEvent
from app.models.doctor import Doctor
from app.models.docs_publication import DocsPublication, DocsPublicationVersion
from app.models.hospital import Hospital
from app.models.user import User
from .data_catalog import data_catalog
from .evidence import CASES, case_trace, evaluation_card, interview_report

router = APIRouter()

DEFAULT_CONTENT = {
    "team_name": "SasthoSetu",
    "team": [],
    "sections": {
        "problem": "Finding the right care can be difficult when symptoms are unclear, information is fragmented, and language creates an additional barrier.",
        "solution": "SasthoSetu helps people move from a health concern to a safer next action through Bangla first triage, trusted information, and local care navigation.",
        "vision": "Make reliable care navigation easier to understand and reach for every person in Bangladesh.",
    },
}

FEATURES = (
    ("Multilingual adaptive triage", "Product demo", "/triage.html"),
    ("Image screening with written context", "Research screening", "/triage.html?image=1"),
    ("Doctor matching and appointments", "Product demo", "/recommend.html"),
    ("Hospital directory and capacity workflow", "Demo capacity", "/hospitals.html"),
    ("Consent-controlled health records", "Product demo", "/records.html"),
    ("Text consultations", "Product demo", "/consultations.html"),
    ("Signed prescriptions", "Product demo", "/verify.html"),
    ("Medication safety and pharmacy workflow", "Product demo", "/pharmacy.html"),
    ("Laboratory workflow", "Product demo", "/labs.html"),
    ("FHIR interoperability", "API available", "/api-docs"),
    ("Payments, SMS and IVR", "Sandbox", "/api-docs"),
    ("Offline and community worker workflow", "Sandbox", "/api-docs"),
    ("Population surveillance and surge planning", "Historical or demo data", "/api-docs"),
    ("Independent clinical validation and partner feeds", "Planned", "#roadmap"),
)


class TeamMember(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    role: str = Field(min_length=1, max_length=140)
    email: str = Field(default="", max_length=254, pattern=r"^(?:[^\s@]+@[^\s@]+\.[^\s@]+)?$")
    photo: HttpUrl | None = None

    @field_validator("photo")
    @classmethod
    def allow_https_photo(cls, value):
        if value and value.scheme != "https":
            raise ValueError("Team photos require an HTTPS link")
        return value


class DocsContent(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    team_name: str = Field(default="SasthoSetu", max_length=100)
    team: list[TeamMember] = Field(default_factory=list, max_length=20)
    sections: dict[str, str] = Field(default_factory=dict, max_length=30)

    @field_validator("sections")
    @classmethod
    def limit_section_text(cls, sections):
        if any(len(key) > 50 or len(text) > 5000 for key, text in sections.items()):
            raise ValueError("Section identifiers and text must fit the publication limits")
        return sections


class PublicationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    public_enabled: bool
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    content: DocsContent

    @field_validator("starts_at", "ends_at")
    @classmethod
    def require_timezone(cls, value):
        if value is not None and value.utcoffset() is None:
            raise ValueError("Include the time zone offset")
        return value.astimezone(timezone.utc) if value else None


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _timestamp(value):
    if value is None:
        return None
    return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).isoformat()


def _publication(db: Session) -> DocsPublication:
    row = db.get(DocsPublication, 1)
    if row is None:
        row = DocsPublication(id=1, content_json=json.dumps(DEFAULT_CONTENT), public_enabled=True)
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


def _is_public(row: DocsPublication) -> bool:
    now = _now()
    start = row.starts_at
    end = row.ends_at
    if start is not None and start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    if end is not None and end.tzinfo is None:
        end = end.replace(tzinfo=timezone.utc)
    return bool(row.public_enabled and (start is None or now >= start) and (end is None or now <= end))


def _content(row: DocsPublication) -> dict:
    try:
        value = json.loads(row.content_json)
        return value if isinstance(value, dict) else DEFAULT_CONTENT
    except (TypeError, ValueError):
        return DEFAULT_CONTENT


def _live_state(db: Session) -> dict:
    """Only aggregate public metrics are exposed: no patient data ever leaves here."""
    return {
        "users": db.query(User).filter(User.is_active.is_(True)).count(),
        "hospitals": db.query(Hospital).count(),
        "doctors": db.query(Doctor).filter(Doctor.verification_status.is_(True)).count(),
        "ai_events": db.query(AIInferenceEvent).count(),
        "updated_at": _now().isoformat(),
        "data_notice": "Live figures are aggregate counts only. No personal health information is included.",
    }


def _payload(row: DocsPublication, db: Session, *, include_live: bool = True) -> dict:
    return {
        "public_enabled": row.public_enabled,
        "starts_at": _timestamp(row.starts_at),
        "ends_at": _timestamp(row.ends_at),
        "is_available": _is_public(row),
        "version": row.version,
        "updated_at": _timestamp(row.updated_at),
        "content": _content(row),
        "live": _live_state(db) if include_live else None,
    }


@router.get("/docs/public")
def public_docs(response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    row = _publication(db)
    if not _is_public(row):
        raise HTTPException(status_code=404, detail="Documentation is not available at this time.",
                            headers={"Cache-Control": "no-store"})
    return {
        **_payload(row, db),
        "features": FEATURES,
        "evaluation": evaluation_card(),
        "interview_evaluation": interview_report(),
        "data_catalog_url": "/api/v1/docs/data-catalog",
        "cases": {key: value["title"] for key, value in CASES.items()},
    }


@router.get("/docs/cases/{case_id}")
def judge_case(case_id: str, response: Response, db: Session = Depends(get_db)):
    if not _is_public(_publication(db)) or case_id not in CASES:
        raise HTTPException(status_code=404, detail="Showcase case unavailable.",
                            headers={"Cache-Control": "no-store"})
    response.headers["Cache-Control"] = "no-store"
    return case_trace(case_id)


@router.get("/docs/data-catalog")
def public_data_catalog(
    format: str = Query("json", pattern="^(json|csv|jsonl|parquet)$"),
    db: Session = Depends(get_db),
):
    if not _is_public(_publication(db)):
        raise HTTPException(status_code=404, detail="Documentation is not available at this time.",
                            headers={"Cache-Control": "no-store"})
    rows = data_catalog()
    headers = {"Cache-Control": "no-store"}
    if format == "json":
        return Response(json.dumps({"datasets": rows}), media_type="application/json", headers=headers)
    headers["Content-Disposition"] = f'attachment; filename="sasthosetu-data-catalog.{format}"'
    if format == "jsonl":
        return Response("".join(json.dumps(row) + "\n" for row in rows),
                        media_type="application/x-ndjson", headers=headers)
    if format == "parquet":
        try:
            import pyarrow as pa
            import pyarrow.parquet as pq
        except ImportError:
            raise HTTPException(status_code=503, detail="Parquet export is unavailable on this deployment.",
                                headers={"Cache-Control": "no-store"})

        buffer = pa.BufferOutputStream()
        pq.write_table(pa.Table.from_pylist(list(rows)), buffer)
        return Response(buffer.getvalue().to_pybytes(), media_type="application/vnd.apache.parquet",
                        headers=headers)
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    return Response(output.getvalue(), media_type="text/csv", headers=headers)


@router.get("/docs/export")
def export_docs(
    response: Response,
    format: str = Query("markdown", pattern="^(markdown|json)$"),
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store"
    row = _publication(db)
    if not _is_public(row):
        raise HTTPException(status_code=404, detail="Documentation is not available at this time.",
                            headers={"Cache-Control": "no-store"})
    payload = {
        **_payload(row, db), "features": FEATURES,
        "evaluation": evaluation_card(), "interview_evaluation": interview_report(),
        "data_catalog_url": "/api/v1/docs/data-catalog",
    }
    if format == "json":
        return payload
    content = payload["content"]
    sections = content.get("sections", {})
    lines = ["# SasthoSetu", "", "## Live documentation", ""]
    for name, text in sections.items():
        lines.extend([f"## {str(name).replace('_', ' ').title()}", str(text), ""])
    lines.extend(["## Product features", *(f"* {name} ({status})" for name, status, _ in FEATURES), ""])
    lines.extend(["## Offline evaluation", json.dumps(evaluation_card(), indent=2), ""])
    lines.extend(["## Synthetic interview regression", json.dumps(interview_report(), indent=2), ""])
    lines.extend(["## Data provenance", "[Public data catalog](/api/v1/docs/data-catalog)", ""])
    lines.extend(["## Live system summary", json.dumps(payload["live"], indent=2)])
    return {"format": "markdown", "content": "\n".join(lines)}


@router.get("/admin/docs/config", dependencies=[Depends(require_admin)])
def admin_docs_config(db: Session = Depends(get_db)):
    return _payload(_publication(db), db)


@router.put("/admin/docs/config", dependencies=[Depends(require_admin)])
def update_docs_config(payload: PublicationUpdate, current_user=Depends(require_admin), db: Session = Depends(get_db)):
    row = _publication(db)
    starts_at, ends_at = payload.starts_at, payload.ends_at
    if starts_at and ends_at and starts_at >= ends_at:
        raise HTTPException(status_code=422, detail="The publishing end time must be after the start time")

    row.content_json = payload.content.model_dump_json()
    row.public_enabled = payload.public_enabled
    row.starts_at, row.ends_at = starts_at, ends_at
    row.version += 1
    row.updated_at = _now()
    db.add(DocsPublicationVersion(
        publication_id=row.id, version=row.version, content_json=row.content_json,
        created_by=current_user.get("user_id"),
    ))
    db.commit()
    db.refresh(row)
    return _payload(row, db)


@router.get("/admin/docs/versions", dependencies=[Depends(require_admin)])
def docs_versions(db: Session = Depends(get_db)):
    _publication(db)
    rows = db.query(DocsPublicationVersion).order_by(DocsPublicationVersion.created_at.desc()).limit(20).all()
    return [{"version": row.version, "created_at": _timestamp(row.created_at), "created_by": row.created_by} for row in rows]
