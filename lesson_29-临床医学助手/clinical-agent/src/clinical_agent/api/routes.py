"""Clinical analysis and deterministic tool endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field

from ..config.settings import get_settings
from ..domain.intake_warning import IntakeWarning
from ..orchestration.pipeline import get_pipeline
from ..services.drug_interaction import check_interactions, enrich_interactions_for_display
from ..services.icd10 import get_drg_group, lookup_icd10, search_icd10_by_text


def require_api_key(
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> None:
    configured_key = get_settings().api_key
    if configured_key and x_api_key != configured_key:
        raise HTTPException(
            status_code=401,
            detail="Invalid or missing API key",
            headers={"WWW-Authenticate": "ApiKey"},
        )


router = APIRouter(
    tags=["Clinical Decision"],
    dependencies=[Depends(require_api_key)],
)


# ---- Request / Response models ----

class AnalyzeRequest(BaseModel):
    patient_description: str = Field(
        ...,
        min_length=10,
        description="患者病情自由文本描述，支持中文优先输入，也兼容英文输入",
        examples=[
            "45岁男性，发热39.2℃3天，咳黄色脓痰，伴右侧胸痛。"
            "有2型糖尿病和高血压病史。"
            "当前用药：二甲双胍500mg，每日2次；赖诺普利10mg，每日1次。"
            "青霉素过敏，表现为皮疹。"
            "化验：白细胞15000/μL，CRP 85 mg/L；胸片提示右下肺浸润。"
        ],
    )
    thread_id: str = Field(default="default", description="会话线程 ID，用于状态保存和断点续跑")


class AnalyzeResponse(BaseModel):
    request_id: str
    status: str
    human_review_required: bool = False
    patient_info: dict | None = None
    intake_warnings: list[IntakeWarning] = Field(default_factory=list)
    follow_up_questions: list[str] = Field(default_factory=list)
    follow_up_round: int = 0
    diagnosis: dict | None = None
    treatment_plan: dict | None = None
    coding_result: dict | None = None
    audit_result: dict | None = None
    errors: list[str] = Field(default_factory=list)


class ICD10SearchRequest(BaseModel):
    query: str = Field(..., min_length=2, description="ICD-10 搜索关键词，支持中文和英文")


class DDICheckRequest(BaseModel):
    new_drugs: list[str] = Field(..., min_length=1, description="拟新增处方药，支持中文药名和英文通用名")
    current_drugs: list[str] = Field(default_factory=list, description="患者当前用药，支持中文药名和英文通用名")


# ---- Endpoints ----

@router.post("/clinical/analyze", response_model=AnalyzeResponse)
async def analyze_patient(req: AnalyzeRequest, request: Request):
    """
    Run the full 5-agent clinical decision pipeline.

    1. Intake Agent → structured patient info
    2. Diagnosis Agent → differential diagnosis
    3. Treatment Agent → evidence-based treatment plan
    4. Coding Agent → ICD-10 codes + DRGs
    5. Audit Agent → project-only deterministic checks
    """
    pipeline = get_pipeline()
    result = pipeline.invoke(
        {"raw_input": req.patient_description},
        config={"configurable": {"thread_id": req.thread_id}},
    )
    errors = result.get("errors", [])
    human_review_required = bool(
        result.get("human_review_required") or result.get("coding_requires_review")
    )
    if errors and result.get("patient_info") is None:
        status = "failed"
    elif human_review_required:
        status = "needs_human_review"
    elif result.get("awaiting_user_input"):
        status = "awaiting_user_input"
    else:
        status = "completed"
    return AnalyzeResponse(
        request_id=request.state.request_id,
        status=status,
        human_review_required=human_review_required,
        patient_info=result.get("patient_info"),
        intake_warnings=result.get("intake_warnings", []),
        follow_up_questions=result.get("follow_up_questions", []),
        follow_up_round=result.get("follow_up_round", 0),
        diagnosis=result.get("diagnosis"),
        treatment_plan=result.get("treatment_plan"),
        coding_result=result.get("coding_result"),
        audit_result=result.get("audit_result"),
        errors=errors,
    )


@router.post("/clinical/icd10/search")
async def search_icd10(req: ICD10SearchRequest):
    """Search ICD-10 codes by text description."""
    results = search_icd10_by_text(req.query)
    return {"query": req.query, "results": results, "count": len(results)}


@router.get("/clinical/icd10/{code}")
async def get_icd10(code: str):
    """Look up a specific ICD-10 code."""
    result = lookup_icd10(code)
    if not result:
        raise HTTPException(status_code=404, detail=f"ICD-10 code {code} not found")
    drg = get_drg_group(code)
    return {"icd10": result, "drg_group": drg}


@router.post("/clinical/ddi/check")
async def check_ddi(req: DDICheckRequest):
    """Check drug-drug interactions."""
    interactions = enrich_interactions_for_display(
        check_interactions(req.new_drugs, req.current_drugs)
    )
    return {
        "new_drugs": req.new_drugs,
        "current_drugs": req.current_drugs,
        "interactions": interactions,
        "interaction_count": len(interactions),
        "has_major_interaction": any(
            item["severity"] in ("major", "contraindicated")
            for item in interactions
        ),
    }
