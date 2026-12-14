from fastapi import APIRouter
from fastapi import Depends
from pydantic import Field

from app.core.security import get_current_user

from app.schemas.symptom_checker import (
    SymptomRequest,
    SymptomResponse,
)
from app.schemas.triage import (
    TriageRequest,
    TriageResponse,
)

from app.modules.symptom_checker.service import (
    analyze_symptoms_service,
    triage_symptoms,
)
from app.ai.care_pathway_graph import build_care_pathway_graph
from app.ai.extraction import extract
from app.ai.follow_up import apply_interview_answers, interview_safety_flags, next_questions
from app.ai.lexicon import SYMPTOMS
from app.ai.llm_extraction import extract_with_llm
from app.schemas.follow_up import FollowUpRequest

router = APIRouter()


class WordingReviewRequest(TriageRequest):
    allow_external_review: bool = Field(default=False, strict=True)


@router.post("/triage/wording-review", summary="Suggest symptoms for explicit user confirmation")
def review_wording(
    request: WordingReviewRequest,
    current_user=Depends(get_current_user),
):
    observed = extract(request.symptoms)
    apply_interview_answers(observed, request.answers)
    if interview_safety_flags(observed, request.answers, request.age_years, request.temperature_c):
        return {"status": "emergency", "suggestions": []}
    if not request.allow_external_review:
        return {"status": "consent_required", "suggestions": []}

    _, provenance = extract_with_llm(request.symptoms)
    if not provenance["llm_used"]:
        return {"status": "unavailable", "suggestions": []}
    known = set(observed.symptoms) | set(observed.negated_symptoms)
    candidates = [key for key in provenance["llm_added_symptoms"] if key not in known]
    return {
        "status": "reviewed",
        "suggestions": [
            {"id": key, "label_bn": SYMPTOMS[key]["bn"][0], "label_en": SYMPTOMS[key]["en"][0]}
            for key in candidates[:5] if key in SYMPTOMS
        ],
    }


@router.post(
    "/triage/follow-up",
    summary="Adaptive symptom interview for the public triage flow",
)
def public_triage_follow_up(
    request: FollowUpRequest,
    current_user=Depends(get_current_user),
):
    return next_questions(request.symptoms, **request.question_arguments())


@router.post(
    "/triage",
    response_model=TriageResponse,
    summary="Assess symptoms and recommend the safest care pathway",
)
def create_triage(
    request: TriageRequest,
    current_user=Depends(get_current_user),
) -> TriageResponse:
    result = triage_symptoms(request)
    result.care_pathway_graph = build_care_pathway_graph(
        triage_level=result.triage_level.value,
        safety_flags=result.safety_flags,
    )
    return result


@router.post(
    "/symptom-checker",
    response_model=SymptomResponse,
    deprecated=True,
)
def analyze_symptoms(
    request: SymptomRequest,
    current_user=Depends(get_current_user)
):
    return analyze_symptoms_service(
        request.symptoms
    )
