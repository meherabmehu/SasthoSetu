from fastapi import APIRouter
from fastapi import Depends
from fastapi import File
from fastapi import Form
from fastapi import HTTPException
from fastapi import UploadFile
from fastapi import Request
import time
from typing import Literal

from sqlalchemy.orm import Session

from app.core.dependencies import get_db
from app.core.security import get_current_user
from app.core.security import require_admin
from app.ai.observability import record_event
from app.ai.observability import record_failure
from app.ai.observability import telemetry_summary
from app.ai.follow_up import next_questions
from app.ai.image_safety import ImageQualityError

from app.schemas.ai import (
    DrugCheckRequest,
    SurveillanceQuery,
    AIFeedbackCreate,
)
from app.schemas.triage import TriageRequest
from app.schemas.follow_up import FollowUpRequest

from app.ai.skin_service import (
    MAX_IMAGE_BYTES as MAX_SKIN_IMAGE_BYTES,
    SkinModelError,
    assess_skin_image,
    model_available as skin_model_available,
)

from app.ai.xray_service import (
    MAX_IMAGE_BYTES as MAX_XRAY_IMAGE_BYTES,
    XrayModelError,
    assess_chest_xray,
    model_available as xray_model_available,
)
from app.ai.eye_service import (
    MAX_IMAGE_BYTES as MAX_EYE_IMAGE_BYTES,
    EyeModelError,
    assess_eye_photo,
    model_available as eye_model_available,
)
from app.ai.oral_service import (
    MAX_IMAGE_BYTES as MAX_ORAL_IMAGE_BYTES,
    OralModelError,
    assess_oral_photo,
    model_available as oral_model_available,
)

from app.modules.ai.service import (
    drug_check_service,
    ml_triage_service,
    surge_forecast_service,
    surveillance_service_query,
    record_feedback_service,
)

router = APIRouter()


async def _read_screening_image(image: UploadFile, limit: int) -> bytes:
    # Read at most one byte over the limit, even if the multipart part has
    # already been spooled to disk by the framework.
    payload = await image.read(limit + 1)
    if not payload:
        raise HTTPException(status_code=400, detail="No image was uploaded")
    if len(payload) > limit:
        raise HTTPException(
            status_code=413,
            detail=f"Image exceeds the {limit // (1024 * 1024)} MB upload limit",
        )
    return payload


def _attach_follow_up(result: dict, *, image_kind: str) -> dict:
    interview = next_questions("", modality="image", image_kind=image_kind)
    return {
        **result,
        "follow_up": {**interview, "image_kind": image_kind},
        "input_contract": {
            "adaptive_follow_up": True,
            "next_step": "collect_reported_symptoms",
        },
    }


@router.post(
    "/ai/triage/follow-up",
    summary="Return adaptive, multilingual follow-up questions before triage",
)
def triage_follow_up(
    request: FollowUpRequest,
    current_user=Depends(get_current_user),
):
    """Use one question engine for text, voice, image and imported findings.

    ``voice`` is already a transcript by the time it reaches the API and
    ``image`` can supply canonical observations. The modality is retained for
    auditability but never changes the safety rules.
    """
    return next_questions(request.symptoms, **request.question_arguments())


def _record_inference_failure(db, request, *, feature, version, status_code, age_years=None):
    record_failure(
        db, feature=feature, model_version=version, status_code=status_code,
        age_years=age_years,
        request_id=getattr(request.state, "request_id", None),
    )


def _image_error_detail(error):
    if isinstance(error, ImageQualityError):
        return {"code": error.reason, "message": str(error)}
    return str(error)


@router.post(
    "/ai/voice/transcribe",
    summary="Transcribe a symptom recording and return the transcript",
)
async def transcribe_voice(
    request: Request,
    audio: UploadFile = File(...),
    age_years: int | None = Form(default=None),
    language: Literal["bn", "en", "auto"] | None = Form(default=None),
    current_user=Depends(get_current_user),
):
    """Turn a recorded symptom description into a transcript.

    The recording is checked before transcription, and the transcript is
    checked against the symptom lexicon afterwards. A recording that produces
    nothing usable is refused with an explanation rather than passed into
    triage as an empty presentation.

    The audio is decoded in memory and discarded. It is never written to
    disk and never stored against the patient.
    """
    from app.ai.voice import (
        MAX_AUDIO_BYTES,
        AudioRejected,
        TranscriptionUnavailable,
        transcribe,
    )

    payload = await audio.read(MAX_AUDIO_BYTES + 1)
    try:
        transcript, provenance = transcribe(payload, language=language)
    except AudioRejected as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except TranscriptionUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from None

    from app.ai.extraction import extract

    entities = extract(transcript)
    interview = next_questions(
        transcript, modality="voice", age_years=age_years, limit=5
    )

    return {
        "transcript": transcript,
        "needs_confirmation": True,
        "language": provenance["language_hint"],
        "entities": entities.to_dict(),
        "symptoms_detected": interview["symptoms_detected"],
        "safety_flags": interview["safety_flags"],
        "questions": interview["questions"],
        "provenance": provenance,
        "disclaimer": (
            "This is a speech-to-text transcription of what was said. It is "
            "not a diagnosis, and a clinician must confirm what the patient "
            "actually reported."
        ),
    }


@router.post("/ai/drug-check")
def drug_check(
    payload: DrugCheckRequest,
    current_user=Depends(get_current_user),
):
    return drug_check_service(payload.drugs)


@router.post(
    "/ai/triage-ml",
    summary="Multilingual ML triage (bn/banglish/en) with red-flag safety "
            "override - complements the rule-based /triage endpoint",
)
def triage_ml(
    http_request: Request,
    request: TriageRequest,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    started = time.perf_counter()
    try:
        result = ml_triage_service(request.symptoms, age=request.age_years,
                                   answers=request.answers, temperature_c=request.temperature_c)
    except Exception:
        _record_inference_failure(db, http_request, feature="triage", version="banglamed-triage-v1.1", status_code=500, age_years=request.age_years)
        raise
    record_event(
        db,
        feature="triage",
        model_version=result.get("model_version", "banglamed-triage-v1.2"),
        outcome=str(result.get("severity_label", "unknown")),
        latency_ms=round((time.perf_counter() - started) * 1000, 2),
        low_confidence=bool(result.get("low_confidence")),
        age_years=request.age_years,
        request_id=getattr(http_request.state, "request_id", None) if http_request else None,
    )
    return result


@router.get("/hospitals/{hospital_code}/surge-forecast")
def surge_forecast(
    hospital_code: str,
    current_user=Depends(get_current_user),
):
    return surge_forecast_service(hospital_code)


@router.get("/population/surveillance")
def population_surveillance(
    query: SurveillanceQuery = Depends(),
    current_user=Depends(get_current_user),
):
    return surveillance_service_query(
        query.district, query.disease, query.weeks, query.source)


@router.post("/ai/feedback")
def submit_feedback(
    payload: AIFeedbackCreate,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return record_feedback_service(payload, current_user, db)


@router.post(
    "/ai/skin-check",
    summary="Assess a photograph of a skin lesion and decide whether it "
            "needs a dermatologist",
)
async def skin_check(
    http_request: Request,
    image: UploadFile = File(...),
    age_years: int | None = Form(default=None),
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Read one photograph and return a referral band.

    Deliberately not a diagnosis: the model was trained on dermatoscope images
    and a phone photograph is a harder problem. The response leads with what
    the patient should do and carries the disclaimer in both languages.
    """
    payload = await _read_screening_image(image, MAX_SKIN_IMAGE_BYTES)

    try:
        started = time.perf_counter()
        result = assess_skin_image(payload, age=age_years)
        record_event(
            db,
            feature="skin",
            model_version=result.get("model_version", "sasthosetu-skin-v1.0"),
            outcome=result.get("band", "unknown"),
            latency_ms=round((time.perf_counter() - started) * 1000, 2),
            low_confidence=bool(result.get("low_confidence")),
            age_years=age_years,
            request_id=getattr(http_request.state, "request_id", None) if http_request else None,
        )
        return _attach_follow_up(result, image_kind="skin")
    except SkinModelError as error:
        # A missing artifact is a setup step the operator has not run, not a
        # fault in the request.
        _record_inference_failure(db, http_request, feature="skin", version="sasthosetu-skin-v1.0", status_code=503, age_years=age_years)
        raise HTTPException(status_code=503, detail=str(error)) from error
    except ValueError as error:
        _record_inference_failure(db, http_request, feature="skin", version="sasthosetu-skin-v1.0", status_code=400, age_years=age_years)
        raise HTTPException(status_code=400, detail=_image_error_detail(error)) from error


@router.get(
    "/ai/skin-check/status",
    summary="Whether the skin lesion model is built and servable",
)
def skin_check_status(current_user=Depends(get_current_user)):
    return {"available": skin_model_available()}


@router.post(
    "/ai/xray-check",
    summary="Screen a chest X-ray for signs of pneumonia",
)
async def xray_check(
    http_request: Request,
    image: UploadFile = File(...),
    age_years: int | None = Form(default=None),
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Screen one chest film.

    A screen, not a report. It cannot rule pneumonia out, and the response
    says so in both languages.
    """
    payload = await _read_screening_image(image, MAX_XRAY_IMAGE_BYTES)

    try:
        started = time.perf_counter()
        result = assess_chest_xray(payload, age=age_years)
        record_event(
            db,
            feature="xray",
            model_version=result.get("model_version", "sasthosetu-cxr-v1.0"),
            outcome=result.get("band", "unknown"),
            latency_ms=round((time.perf_counter() - started) * 1000, 2),
            low_confidence=bool(result.get("low_confidence")),
            age_years=age_years,
            request_id=getattr(http_request.state, "request_id", None) if http_request else None,
        )
        return _attach_follow_up(result, image_kind="xray")
    except XrayModelError as error:
        _record_inference_failure(db, http_request, feature="xray", version="sasthosetu-cxr-v1.0", status_code=503, age_years=age_years)
        raise HTTPException(status_code=503, detail=str(error)) from error
    except ValueError as error:
        _record_inference_failure(db, http_request, feature="xray", version="sasthosetu-cxr-v1.0", status_code=400, age_years=age_years)
        raise HTTPException(status_code=400, detail=_image_error_detail(error)) from error


@router.get(
    "/ai/xray-check/status",
    summary="Whether the chest X-ray model is built and servable",
)
def xray_check_status(current_user=Depends(get_current_user)):
    from app.ai.xray_service import _tb_bundle
    return {"available": xray_model_available(), "tuberculosis_available": _tb_bundle() is not None,
            "mode": "demo", "clinically_validated": False}


@router.post(
    "/ai/eye-check",
    summary="Screen a retina photograph for diabetic retinopathy",
)
async def eye_check(
    http_request: Request,
    image: UploadFile = File(...),
    age_years: int | None = Form(default=None),
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Screen one fundus photograph.

    A screen, not an eye examination. It cannot rule retinopathy out, and
    the response says so in both languages.
    """
    payload = await _read_screening_image(image, MAX_EYE_IMAGE_BYTES)

    try:
        started = time.perf_counter()
        result = assess_eye_photo(payload, age=age_years)
        record_event(
            db,
            feature="retina",
            model_version=result.get("model_version", "sasthosetu-dr-v1.0"),
            outcome=result.get("band", "unknown"),
            latency_ms=round((time.perf_counter() - started) * 1000, 2),
            low_confidence=bool(result.get("low_confidence")),
            age_years=age_years,
            request_id=getattr(http_request.state, "request_id", None) if http_request else None,
        )
        return _attach_follow_up(result, image_kind="eye")
    except EyeModelError as error:
        _record_inference_failure(db, http_request, feature="retina", version="sasthosetu-dr-v1.0", status_code=503, age_years=age_years)
        raise HTTPException(status_code=503, detail=str(error)) from error
    except ValueError as error:
        _record_inference_failure(db, http_request, feature="retina", version="sasthosetu-dr-v1.0", status_code=400, age_years=age_years)
        raise HTTPException(status_code=400, detail=_image_error_detail(error)) from error


@router.get(
    "/ai/eye-check/status",
    summary="Whether the retinopathy model is built and servable",
)
def eye_check_status(current_user=Depends(get_current_user)):
    return {"available": eye_model_available()}


@router.post(
    "/ai/oral-check",
    summary="Screen a mouth photograph for signs of oral cancer",
)
async def oral_check(
    http_request: Request,
    image: UploadFile = File(...),
    age_years: int | None = Form(default=None),
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Screen one photograph of the inside of a mouth.

    A screen, not a diagnosis. It cannot rule cancer out, and the response
    says so in both languages.
    """
    payload = await _read_screening_image(image, MAX_ORAL_IMAGE_BYTES)

    try:
        started = time.perf_counter()
        result = assess_oral_photo(payload, age=age_years)
        record_event(
            db,
            feature="oral",
            model_version=result.get("model_version", "sasthosetu-oral-v1.0"),
            outcome=result.get("band", "unknown"),
            latency_ms=round((time.perf_counter() - started) * 1000, 2),
            low_confidence=bool(result.get("low_confidence")),
            age_years=age_years,
            request_id=getattr(http_request.state, "request_id", None) if http_request else None,
        )
        return _attach_follow_up(result, image_kind="oral")
    except OralModelError as error:
        _record_inference_failure(db, http_request, feature="oral", version="sasthosetu-oral-v1.0", status_code=503, age_years=age_years)
        raise HTTPException(status_code=503, detail=str(error)) from error
    except ValueError as error:
        _record_inference_failure(db, http_request, feature="oral", version="sasthosetu-oral-v1.0", status_code=400, age_years=age_years)
        raise HTTPException(status_code=400, detail=_image_error_detail(error)) from error


@router.get(
    "/ai/oral-check/status",
    summary="Whether the oral cancer model is built and servable",
)
def oral_check_status(current_user=Depends(get_current_user)):
    return {"available": oral_model_available()}


@router.get(
    "/ai/telemetry/summary",
    dependencies=[Depends(require_admin)],
)
def ai_telemetry_summary(
    hours: int = 24,
    db: Session = Depends(get_db),
):
    hours = min(max(hours, 1), 168)
    return telemetry_summary(db, hours=hours)


@router.get("/ai/data-sources/status")
def ai_data_sources_status(current_user=Depends(get_current_user)):
    from app.ai.ranking import ranker_status
    from app.ai.voice import asr_enabled

    rankers = ranker_status()
    return {
        "triage": {
            "status": "synthetic_and_external_vocab",
            "clinically_validated": False,
            "replacement_required": "clinician-labelled Bangla corpus",
        },
        "condition_ranker": {
            "status": "synthetic_research_artifact",
            "conditions_covered": 41,
            "runtime_enabled": rankers["condition_ranker"]["available"],
            "runtime_role": (
                "blended into the differential ordering; the deterministic "
                "rules keep the majority weight"
            ),
            "clinically_validated": False,
            "safety_authority": "deterministic_differential_and_red_flags",
            **rankers["condition_ranker"],
        },
        "global_disease_ranker": {
            "status": "synthetic_research_artifact",
            "labels_in_source": 85,
            "runtime_enabled": rankers["global_disease_ranker"]["available"],
            "runtime_role": (
                "separate discovery tier, never merged into the differential"
            ),
            "clinically_validated": False,
            **rankers["global_disease_ranker"],
        },
        "follow_up": {
            "runtime_basis": ["curated_interview", "condition_knowledge_base"],
            "synthetic_question_corpus": "offline_research",
        },
        "voice": {
            "server_transcription_configured": asr_enabled(),
            "transcript_requires_confirmation": True,
            "evaluation_scope": "synthetic_speech",
            "clinically_validated": False,
        },
        "surge": {
            "status": "synthetic_demo",
            "is_live": False,
            "clinically_validated": False,
        },
        "surveillance": {
            "status": "historical_dengue_estimates",
            "is_live": False,
            "not_for_real_time_alerting": True,
        },
        "imaging": {
            "status": "research_demo",
            "clinically_validated": False,
            "licensing_review_required": True,
        },
        "llm": {
            "configured": bool(__import__("os").environ.get("LLM_API_KEY")),
            "role": "symptom_normalisation_only",
            "deterministic_fallback": True,
        },
    }
