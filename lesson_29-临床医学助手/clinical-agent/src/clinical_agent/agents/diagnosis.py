"""
Diagnosis Agent — Differential diagnosis based on structured patient data.

Responsibilities:
  - Analyze symptoms + lab results against medical knowledge
  - Generate ranked differential diagnosis list with confidence scores
  - Provide evidence chains for each candidate diagnosis
  - Recommend additional tests if information is insufficient
  - Integrates with GraphRAG knowledge graph when available
"""

from __future__ import annotations

import json

import structlog
from langchain_core.messages import HumanMessage, SystemMessage

from ..config.llm import build_chat_llm
from ..config.settings import get_settings
from ..rules.intake import (
    follow_up_questions_for_warnings,
    recommended_tests_for_warnings,
)
from ..services.graphrag import get_graphrag_service

logger = structlog.get_logger(__name__)

DIAGNOSIS_SYSTEM_PROMPT = """You are an expert diagnostician performing differential diagnosis. Given structured patient information, provide a comprehensive differential diagnosis.

Return a JSON object with this structure:
{
  "primary_diagnosis": {
    "disease_name": "most likely diagnosis",
    "icd10_hint": "approximate ICD-10 code (e.g., J18.9)",
    "confidence": 0.85,
    "evidence": ["supporting finding 1", "supporting finding 2"],
    "reasoning": "clinical reasoning explanation"
  },
  "differential_list": [
    {
      "disease_name": "alternative diagnosis",
      "icd10_hint": "ICD-10 code",
      "confidence": 0.6,
      "evidence": ["evidence 1"],
      "reasoning": "why this is considered"
    }
  ],
  "recommended_tests": ["test 1 to confirm/rule out", "test 2"],
  "follow_up_questions": ["question to ask the patient, if needed"],
  "clinical_notes": "overall clinical impression",
  "knowledge_sources": ["source 1", "source 2"],
  "needs_more_info": false
}

Rules:
- Confidence scores must be between 0 and 1.
- Provide at least 2-3 differential diagnoses.
- List evidence from the patient data that supports each diagnosis.
- Set needs_more_info to true only when missing facts prevent forming both a provisional diagnosis and a next-step testing plan.
- If a provisional differential and recommended tests can be produced, set needs_more_info to false even when certainty is limited.
- Use standard medical terminology and ICD-10 code hints.
- Use the provided GraphRAG candidate diseases as supporting context, not as mandatory answers.
- Use intake completeness warnings to add recommended tests and follow-up questions.
- Never invent vital signs, laboratory results, medications, or allergies that were not provided.
- Return ONLY valid JSON, no markdown fences."""


def _extract_symptom_names(patient_info: dict) -> list[str]:
    """Extract symptom names from structured patient info."""
    symptoms = patient_info.get("symptoms") or []
    symptom_names: list[str] = []
    for symptom in symptoms:
        if isinstance(symptom, dict):
            name = symptom.get("name")
        else:
            name = getattr(symptom, "name", None)
        if isinstance(name, str) and name.strip():
            symptom_names.append(name.strip())
    return symptom_names


def _build_graphrag_context(patient_info: dict) -> dict:
    """Retrieve GraphRAG candidate diseases to ground diagnosis."""
    if not get_settings().graphrag_enabled:
        return {
            "backend": "disabled",
            "symptoms": _extract_symptom_names(patient_info),
            "candidate_diseases": [],
        }
    service = get_graphrag_service()
    symptom_names = _extract_symptom_names(patient_info)
    if not symptom_names:
        return {"backend": service.backend_name, "symptoms": [], "candidate_diseases": []}

    candidates = service.find_diseases_by_symptoms(symptom_names)
    return {
        "backend": service.backend_name,
        "symptoms": symptom_names,
        "candidate_diseases": candidates[:5],
    }


def _augment_diagnosis_with_intake_warnings(
    diagnosis_data: dict,
    intake_warnings: list[str],
) -> tuple[dict, bool]:
    """Add recommended checks and follow-up questions from intake warnings."""
    recommended = diagnosis_data.setdefault("recommended_tests", [])
    questions = diagnosis_data.setdefault("follow_up_questions", [])
    should_clarify = False

    for test in recommended_tests_for_warnings(intake_warnings):
        if test not in recommended:
            recommended.append(test)
    for question in follow_up_questions_for_warnings(intake_warnings):
        if question not in questions:
            questions.append(question)
    should_clarify = bool(intake_warnings)
    return diagnosis_data, should_clarify


def diagnosis_agent(state) -> dict:
    """
    LangGraph node: Generate differential diagnosis from patient info.
    Reads: state.patient_info
    Writes: state.diagnosis, state.needs_more_info, state.current_agent
    """
    logger.info("diagnosis_agent.start")

    patient_info = state.patient_info
    if not patient_info:
        return {
            "diagnosis": None,
            "needs_more_info": True,
            "awaiting_user_input": True,
            "follow_up_questions": [],
            "current_agent": "diagnosis",
            "errors": state.errors + ["No patient info available for diagnosis"],
        }

    try:
        llm = build_chat_llm(temperature=0.2)
    except Exception as e:
        return {
            "diagnosis": None,
            "needs_more_info": True,
            "awaiting_user_input": True,
            "follow_up_questions": [],
            "current_agent": "diagnosis",
            "errors": state.errors + [f"Diagnosis error: {e}"],
        }

    patient_summary = json.dumps(patient_info, indent=2, ensure_ascii=False)
    graphrag_context = _build_graphrag_context(patient_info)
    graphrag_summary = json.dumps(graphrag_context, indent=2, ensure_ascii=False)
    intake_warnings = state.intake_warnings
    warning_summary = json.dumps(
        [
            warning.model_dump(mode="json")
            if hasattr(warning, "model_dump")
            else warning
            for warning in intake_warnings
        ],
        ensure_ascii=False,
        indent=2,
    )

    messages = [
        SystemMessage(content=DIAGNOSIS_SYSTEM_PROMPT),
        HumanMessage(
            content=(
                "Patient information:\n\n"
                f"{patient_summary}\n\n"
                "Intake completeness warnings (do not invent missing facts):\n\n"
                f"{warning_summary}\n\n"
                f"GraphRAG candidate diseases from {graphrag_context['backend']} backend (knowledge support):\n\n"
                f"{graphrag_summary}\n\n"
                "Provide your differential diagnosis."
            )
        ),
    ]

    try:
        response = llm.invoke(messages)
        content = response.content.strip()
        if content.startswith("```"):
            content = content.split("\n", 1)[1].rsplit("```", 1)[0].strip()

        diagnosis_data = json.loads(content)
        needs_more = diagnosis_data.pop("needs_more_info", False)
        diagnosis_data, warning_needs_more = _augment_diagnosis_with_intake_warnings(
            diagnosis_data,
            intake_warnings,
        )
        needs_more = needs_more or warning_needs_more
        human_review_required = (
            needs_more and state.follow_up_round >= state.max_follow_up_rounds
        )
        knowledge_sources = diagnosis_data.setdefault("knowledge_sources", [])
        if graphrag_context["candidate_diseases"]:
            knowledge_sources.append(f"{graphrag_context['backend']}_graphrag_symptom_disease_map")

        logger.info(
            "diagnosis_agent.success",
            primary=diagnosis_data.get("primary_diagnosis", {}).get("disease_name"),
            graphrag_candidates=len(graphrag_context["candidate_diseases"]),
            graphrag_backend=graphrag_context["backend"],
        )
        return {
            "diagnosis": diagnosis_data,
            "needs_more_info": needs_more,
            "awaiting_user_input": needs_more and not human_review_required,
            "human_review_required": human_review_required,
            "follow_up_questions": diagnosis_data.get("follow_up_questions", []),
            "current_agent": "diagnosis",
        }
    except json.JSONDecodeError as e:
        logger.error("diagnosis_agent.json_error", error=str(e))
        return {
            "diagnosis": None,
            "needs_more_info": False,
            "awaiting_user_input": False,
            "current_agent": "diagnosis",
            "errors": state.errors + [f"Diagnosis JSON parse error: {e}"],
        }
    except Exception as e:
        logger.error("diagnosis_agent.error", error=str(e))
        return {
            "diagnosis": None,
            "needs_more_info": False,
            "awaiting_user_input": False,
            "current_agent": "diagnosis",
            "errors": state.errors + [f"Diagnosis error: {e}"],
        }
