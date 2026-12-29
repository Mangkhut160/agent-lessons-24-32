"""
Intake Agent — Patient information collection and structuring.

Responsibilities:
  - Parse raw patient description into structured PatientInfo
  - Extract chief complaint, symptoms, medical history
  - Normalize data into FHIR-aligned format
  - Validate completeness of critical fields
"""

from __future__ import annotations

import json

import structlog
from langchain_core.messages import HumanMessage, SystemMessage

from ..config.llm import build_chat_llm
from ..domain.intake_warning import IntakeWarning, IntakeWarningCode
from ..domain.patient import PatientInfo
from ..rules.intake import (
    follow_up_questions_for_warnings,
    warnings_require_follow_up,
)

logger = structlog.get_logger(__name__)

INTAKE_SYSTEM_PROMPT = """You are an expert medical intake specialist. Your job is to extract structured patient information from the provided clinical narrative.

Extract the following fields as a JSON object:
{
  "name": "patient name or 'Unknown'",
  "age": <integer>,
  "gender": "male|female|other|unknown",
  "chief_complaint": "main reason for visit",
  "symptoms": [
    {"name": "symptom name", "duration_days": <int or null>, "severity": "mild|moderate|severe|critical", "description": "details"}
  ],
  "medical_history": ["list of past conditions"],
  "family_history": ["list of family conditions"],
  "allergies": [
    {"substance": "name", "reaction": "description", "severity": "mild|moderate|severe"}
  ],
  "current_medications": [
    {"name": "drug name", "dosage": "dose", "frequency": "how often"}
  ],
  "vital_signs": {
    "temperature": <float or null>,
    "heart_rate": <int or null>,
    "blood_pressure_systolic": <int or null>,
    "blood_pressure_diastolic": <int or null>,
    "respiratory_rate": <int or null>,
    "oxygen_saturation": <float or null>
  },
  "lab_results": [
    {"test_name": "name", "value": "result", "unit": "unit", "reference_range": "range", "is_abnormal": true/false}
  ]
}

Rules:
- If a field is not mentioned, use reasonable defaults or null.
- Age must be a positive integer. If unclear, estimate from context.
- Always identify the chief complaint even if not explicitly stated.
- Return ONLY valid JSON, no markdown fences."""


def _assess_intake_completeness(
    patient: PatientInfo,
    raw: str,
) -> list[IntakeWarning]:
    """Return project-level warnings for information that was not extracted."""
    warnings: list[IntakeWarning] = []
    if patient.age <= 0:
        warnings.append(
            IntakeWarning(code=IntakeWarningCode.AGE_MISSING, message="缺少有效年龄")
        )
    if patient.gender.value == "unknown":
        warnings.append(
            IntakeWarning(code=IntakeWarningCode.GENDER_MISSING, message="缺少性别信息")
        )
    if not patient.symptoms:
        warnings.append(
            IntakeWarning(
                code=IntakeWarningCode.SYMPTOMS_MISSING,
                message="未提取到结构化症状",
            )
        )
    elif any(symptom.duration_days is None for symptom in patient.symptoms):
        warnings.append(
            IntakeWarning(
                code=IntakeWarningCode.SYMPTOM_DURATION_MISSING,
                message="部分症状缺少持续时间",
            )
        )

    vital_signs = patient.vital_signs
    if vital_signs is None or all(
        value is None for value in vital_signs.model_dump().values()
    ):
        warnings.append(
            IntakeWarning(code=IntakeWarningCode.VITALS_MISSING, message="缺少生命体征")
        )
    if not patient.lab_results:
        warnings.append(
            IntakeWarning(
                code=IntakeWarningCode.LAB_RESULTS_MISSING,
                message="缺少检验结果",
            )
        )
    if "药" in raw and not patient.current_medications:
        warnings.append(
            IntakeWarning(
                code=IntakeWarningCode.MEDICATIONS_NOT_EXTRACTED,
                message="原话提到用药，但未提取到当前用药",
            )
        )
    if "过敏" in raw and not patient.allergies:
        warnings.append(
            IntakeWarning(
                code=IntakeWarningCode.ALLERGY_NOT_EXTRACTED,
                message="原话提到过敏，但未提取到过敏史",
            )
        )
    return warnings


def _normalize_patient_payload(patient_data: dict) -> dict:
    """Normalize common model-output variations before Pydantic validation."""
    severity_values = {"mild", "moderate", "severe", "critical"}
    gender_aliases = {
        "男": "male",
        "男性": "male",
        "女": "female",
        "女性": "female",
        "unknown": "unknown",
    }
    payload = dict(patient_data)
    payload.setdefault("name", "Unknown")
    try:
        age = int(payload.get("age"))
    except (TypeError, ValueError):
        age = 0
    payload["age"] = age if age > 0 else 0
    payload["gender"] = gender_aliases.get(
        str(payload.get("gender", "unknown")).lower(),
        payload.get("gender", "unknown"),
    )
    if payload["gender"] not in {"male", "female", "other", "unknown"}:
        payload["gender"] = "unknown"

    for symptom in payload.get("symptoms") or []:
        if symptom.get("severity") not in severity_values:
            symptom["severity"] = "moderate"
    for allergy in payload.get("allergies") or []:
        if allergy.get("severity") not in severity_values:
            allergy["severity"] = "moderate"
    return payload


def intake_agent(state) -> dict:
    """
    LangGraph node: Parse raw patient input into structured data.
    Reads: state.raw_input
    Writes: state.patient_info, state.current_agent
    """
    logger.info("intake_agent.start", raw_input_len=len(state.raw_input or ""))

    raw = state.raw_input
    follow_up_round = state.follow_up_round
    if state.awaiting_user_input:
        follow_up_round += 1
    consultation_history = state.consultation_history + [raw]
    combined_input = "\n".join(item for item in consultation_history if item)

    if not combined_input:
        return {
            "patient_info": None,
            "current_agent": "intake",
            "consultation_history": [raw],
            "follow_up_round": follow_up_round,
            "errors": state.errors + ["No raw input provided to Intake Agent"],
        }

    try:
        llm = build_chat_llm(temperature=0.1)
    except Exception as e:
        return {
            "patient_info": None,
            "current_agent": "intake",
            "consultation_history": [raw],
            "follow_up_round": follow_up_round,
            "errors": state.errors + [f"Intake error: {e}"],
        }

    messages = [
        SystemMessage(content=INTAKE_SYSTEM_PROMPT),
        HumanMessage(content=f"Patient narrative:\n\n{combined_input}"),
    ]

    try:
        response = llm.invoke(messages)
        content = response.content.strip()
        if content.startswith("```"):
            content = content.split("\n", 1)[1].rsplit("```", 1)[0].strip()

        patient_data = _normalize_patient_payload(json.loads(content))
        patient_data["raw_input"] = combined_input
        patient = PatientInfo(**patient_data)
        patient_dict = patient.model_dump(mode="json")
        intake_warnings = _assess_intake_completeness(patient, combined_input)
        has_follow_up_warnings = warnings_require_follow_up(intake_warnings)
        human_review_required = (
            has_follow_up_warnings
            and follow_up_round >= state.max_follow_up_rounds
        )
        required_follow_up = has_follow_up_warnings and not human_review_required
        follow_up_questions = follow_up_questions_for_warnings(intake_warnings)

        logger.info("intake_agent.success", patient_name=patient.name)
        return {
            "patient_info": patient_dict,
            "intake_warnings": [
                warning.model_dump(mode="json") for warning in intake_warnings
            ],
            "consultation_history": [raw],
            "follow_up_round": follow_up_round,
            "required_follow_up": required_follow_up,
            "awaiting_user_input": required_follow_up,
            "human_review_required": human_review_required,
            "follow_up_questions": follow_up_questions,
            "current_agent": "intake",
        }
    except json.JSONDecodeError as e:
        logger.error("intake_agent.json_error", error=str(e))
        return {
            "patient_info": None,
            "current_agent": "intake",
            "consultation_history": [raw],
            "follow_up_round": follow_up_round,
            "errors": state.errors + [f"Intake JSON parse error: {e}"],
        }
    except Exception as e:
        logger.error("intake_agent.error", error=str(e))
        return {
            "patient_info": None,
            "current_agent": "intake",
            "consultation_history": [raw],
            "follow_up_round": follow_up_round,
            "errors": state.errors + [f"Intake error: {e}"],
        }
