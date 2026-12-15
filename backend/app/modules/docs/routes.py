"""Live documentation API with server-enforced publication controls."""
import csv
import io
import json
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai.guidance_sources import related_guidance_sources, search_guidance_catalog
from app.ai.voice import asr_enabled
from app.core.config import settings
from app.core.dependencies import get_db
from app.core.security import require_admin
from app.models.ai_inference_event import AIInferenceEvent
from app.models.doctor import Doctor
from app.models.docs_publication import DocsPublication, DocsPublicationVersion
from app.models.hospital import Hospital
from app.models.user import User
from app.operations.release import release_status
from app.modules.docs.project_evidence import find_project_evidence
from .data_catalog import data_catalog
from .evidence import CASES, case_trace, evaluation_card, interview_report, synthetic_readiness_report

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

SHOWCASE_SECTION_ORDER = (
    "problem", "product", "architecture", "ai", "roadmap", "team",
    "judge", "evaluation", "pitch-details", "adoption", "engineering",
)

SHOWCASE_APIS = (
    ("Symptom interview", "POST", "/api/v1/triage/follow-up"),
    ("Doctor matching", "GET", "/api/v1/recommendations/doctors"),
    ("Hospital directory", "GET", "/api/v1/hospitals"),
    ("FHIR capability", "GET", "/api/v1/fhir/metadata"),
    ("Data catalog", "GET", "/api/v1/docs/data-catalog"),
    ("Voice transcription", "POST", "/api/v1/ai/voice/transcribe"),
)


def _api_inventory(request: Request) -> list[dict]:
    paths = request.app.openapi().get("paths", {})
    inventory = []
    for name, method, path in SHOWCASE_APIS:
        status = "Registered"
        if method.lower() not in paths.get(path, {}):
            status = "Not registered"
        elif name == "Voice transcription" and not asr_enabled():
            status = "Disabled"
        inventory.append({"name": name, "method": method, "path": path, "status": status})
    return inventory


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
    section_order: list[str] = Field(default_factory=list, max_length=len(SHOWCASE_SECTION_ORDER))

    @field_validator("section_order")
    @classmethod
    def validate_section_order(cls, order):
        if len(order) != len(set(order)) or any(key not in SHOWCASE_SECTION_ORDER for key in order):
            raise ValueError("Section order must use unique showcase section identifiers")
        return order

    @field_validator("sections")
    @classmethod
    def limit_section_text(cls, sections):
        if any(len(key) > 50 or len(text) > 5000 for key, text in sections.items()):
            raise ValueError("Section identifiers and text must fit the publication limits")
        for key in ("architecture_steps", "data_flow_steps"):
            lines = [line.strip() for line in sections.get(key, "").splitlines() if line.strip()]
            if lines and (not 2 <= len(lines) <= 8 or any(len(line) > 44 for line in lines)):
                raise ValueError("A custom diagram needs between two and eight steps of up to 44 characters")
        return sections


class PublicationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    public_enabled: bool
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    content: DocsContent
    expected_version: int | None = Field(default=None, ge=1)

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
        if settings.app_env == "production":
            dhaka = timezone(timedelta(hours=6))
            local_now = _now().astimezone(dhaka)
            year = local_now.year + int((local_now.month, local_now.day) > (6, 14))
            row.starts_at = datetime(year, 6, 10, tzinfo=dhaka).astimezone(timezone.utc)
            row.ends_at = datetime(year, 6, 14, 23, 59, 59, 999999, tzinfo=dhaka).astimezone(timezone.utc)
        db.add(row)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            existing = db.get(DocsPublication, 1)
            if existing is None:
                raise
            return existing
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


def _require_publication(response: Response, db: Session) -> DocsPublication:
    response.headers["Cache-Control"] = "no-store"
    row = _publication(db)
    if not _is_public(row):
        raise HTTPException(status_code=404, detail="Documentation is not available at this time.",
                            headers={"Cache-Control": "no-store"})
    return row


def _public_payload(request: Request, response: Response, db: Session) -> dict:
    row = _require_publication(response, db)
    release = release_status(db)
    voice_status = "Server transcription configured" if asr_enabled() else "Browser speech when supported"
    return {
        **_payload(row, db),
        "features": (*FEATURES, ("Voice symptom input", voice_status, "/triage.html")),
        "api_inventory": _api_inventory(request),
        "release": {"app_version": release["app_version"], "git_commit": release["git_commit"]},
        "evaluation": evaluation_card(),
        "interview_evaluation": interview_report(),
        "synthetic_readiness": synthetic_readiness_report(),
        "data_catalog_url": "/api/v1/docs/data-catalog",
        "cases": {key: value["title"] for key, value in CASES.items()},
    }


@router.get("/docs/public")
def public_docs(request: Request, response: Response, db: Session = Depends(get_db)):
    return _public_payload(request, response, db)


@router.get("/docs/status")
def public_docs_status(request: Request, response: Response, db: Session = Depends(get_db)):
    _require_publication(response, db)
    return {"live": _live_state(db), "api_inventory": _api_inventory(request)}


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


class ReferenceSearch(BaseModel):
    query: str = Field(min_length=2, max_length=160)


@router.post("/docs/references/search")
def search_public_references(payload: ReferenceSearch, response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    if not _is_public(_publication(db)):
        raise HTTPException(status_code=404, detail="Documentation is not available at this time.",
                            headers={"Cache-Control": "no-store"})
    sources = search_guidance_catalog(payload.query)
    return {
        "sources": sources,
        "related_publications": related_guidance_sources({source["id"] for source in sources}),
        "project_evidence": find_project_evidence(payload.query),
        "scope": "Curated public reference metadata",
    }


@router.get("/docs/export")
def export_docs(
    request: Request,
    response: Response,
    format: str = Query("markdown", pattern="^(markdown|json)$"),
    db: Session = Depends(get_db),
):
    payload = _public_payload(request, response, db)
    if format == "json":
        return payload
    content = payload["content"]
    sections = content.get("sections", {})
    lines = ["# SasthoSetu", "", "## Live documentation", ""]
    for name, text in sections.items():
        lines.extend([f"## {str(name).replace('_', ' ').title()}", str(text), ""])
    if content.get("team"):
        lines.extend(["## Team", content.get("team_name", "SasthoSetu"), ""])
        for member in content["team"]:
            lines.append(f"* {member['name']} · {member['role']}")
            if member.get("email"):
                lines.append(f"  Contact {member['email']}")
        lines.append("")
    lines.extend(["## Product features", *(f"* {name} ({status})" for name, status, _ in payload["features"]), ""])
    lines.extend(["## API availability", *(
        f"* {api['method']} {api['path']} ({api['status']})" for api in payload["api_inventory"]
    ), ""])
    lines.extend(["## Release", json.dumps(payload["release"], indent=2), ""])
    lines.extend(["## Offline evaluation", json.dumps(payload["evaluation"], indent=2), ""])
    lines.extend(["## Synthetic interview regression", json.dumps(payload["interview_evaluation"], indent=2), ""])
    lines.extend(["## Synthetic engineering benchmarks", json.dumps(payload["synthetic_readiness"], indent=2), ""])
    lines.extend(["## Data provenance", "[Public data catalog](/api/v1/docs/data-catalog)", ""])
    lines.extend(["## Live system summary", json.dumps(payload["live"], indent=2)])
    return {"format": "markdown", "content": "\n".join(lines)}


@router.get("/admin/docs/config", dependencies=[Depends(require_admin)])
def admin_docs_config(db: Session = Depends(get_db)):
    row = _publication(db)
    return {
        **_payload(row, db),
        "draft": json.loads(row.draft_content_json) if row.draft_content_json else None,
        "section_order_options": SHOWCASE_SECTION_ORDER,
    }


class DraftUpdate(BaseModel):
    expected_version: int = Field(ge=1)
    content: DocsContent


@router.put("/admin/docs/draft", dependencies=[Depends(require_admin)])
def save_docs_draft(payload: DraftUpdate, db: Session = Depends(get_db)):
    row = _publication(db)
    changed = db.execute(
        update(DocsPublication)
        .where(DocsPublication.id == row.id, DocsPublication.version == payload.expected_version)
        .values(draft_content_json=payload.content.model_dump_json())
    )
    if not changed.rowcount:
        raise HTTPException(status_code=409, detail="The published version changed. Reload before saving.")
    db.commit()
    return {"saved": True}


@router.get("/admin/docs/versions/{version}", dependencies=[Depends(require_admin)])
def read_docs_version(version: int, db: Session = Depends(get_db)):
    publication = _publication(db)
    row = db.query(DocsPublicationVersion).filter_by(publication_id=publication.id, version=version).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Documentation version not found.")
    return {"version": row.version, "content": json.loads(row.content_json)}


@router.put("/admin/docs/config", dependencies=[Depends(require_admin)])
def update_docs_config(payload: PublicationUpdate, current_user=Depends(require_admin), db: Session = Depends(get_db)):
    row = _publication(db)
    starts_at, ends_at = payload.starts_at, payload.ends_at
    if starts_at and ends_at and starts_at >= ends_at:
        raise HTTPException(status_code=422, detail="The publishing end time must be after the start time")

    content = payload.content.model_dump_json()
    previous_content = row.content_json
    expected_version = payload.expected_version if payload.expected_version is not None else row.version
    new_version = expected_version + 1
    changed = db.execute(
        update(DocsPublication)
        .where(DocsPublication.id == row.id, DocsPublication.version == expected_version)
        .values(content_json=content, draft_content_json=None, public_enabled=payload.public_enabled,
                starts_at=starts_at, ends_at=ends_at, version=new_version, updated_at=_now())
    )
    if not changed.rowcount:
        raise HTTPException(status_code=409, detail="The published version changed. Reload before publishing.")
    if expected_version == 1:
        db.add(DocsPublicationVersion(publication_id=row.id, version=1, content_json=previous_content))
    db.add(DocsPublicationVersion(
        publication_id=row.id, version=new_version, content_json=content,
        created_by=current_user.get("user_id"),
    ))
    db.commit()
    db.refresh(row)
    return {**_payload(row, db), "draft": None, "section_order_options": SHOWCASE_SECTION_ORDER}


@router.get("/admin/docs/versions", dependencies=[Depends(require_admin)])
def docs_versions(db: Session = Depends(get_db)):
    _publication(db)
    rows = db.query(DocsPublicationVersion).order_by(DocsPublicationVersion.created_at.desc()).limit(20).all()
    return [{"version": row.version, "created_at": _timestamp(row.created_at), "created_by": row.created_by} for row in rows]
