"""
Coding Agent — ICD-10 automatic coding and DRGs grouping.

Responsibilities:
  - Map diagnoses to ICD-10-CM codes with high precision
  - Determine DRGs grouping based on principal diagnosis + procedures
  - Provide coding confidence scores and rationale
  - Cross-validate codes against diagnosis descriptions
"""

from __future__ import annotations

import json

import structlog
from langchain_core.messages import HumanMessage, SystemMessage

from ..config.llm import build_chat_llm
from ..services.graphrag import get_graphrag_service
from ..services.icd10 import get_drg_group, lookup_icd10

logger = structlog.get_logger(__name__)

CODING_SYSTEM_PROMPT = """You are a certified medical coding specialist (CCS) with expertise in ICD-10-CM and DRGs grouping. Given diagnosis information and treatment details, assign accurate medical codes.

Return a JSON object:
{
  "primary_icd10": {
    "code": "exact ICD-10-CM code (e.g., J18.1)",
    "description": "official code description",
    "confidence": 0.92,
    "category": "category name"
  },
  "secondary_icd10_codes": [
    {
      "code": "ICD-10 code",
      "description": "description",
      "confidence": 0.85,
      "category": "category"
    }
  ],
  "drg_group": {
    "drg_code": "DRG number (e.g., 193)",
    "description": "DRG description",
    "weight": 1.2,
    "mean_los": 4.5
  },
  "coding_notes": "rationale for code selection",
  "coding_confidence": 0.90
}

Rules:
- Use the most specific ICD-10-CM code available (4th-7th character level).
- Primary code should match the principal diagnosis.
- Include comorbidity and complication codes as secondary.
- DRGs weight and mean length of stay should be realistic estimates.
- Confidence reflects how certain the code assignment is.
- Return ONLY valid JSON, no markdown fences."""


def _validate_with_local_icd10(coding_data: dict, diagnosis: dict) -> dict:
    """Prefer a valid local ICD-10 subset and attach a deterministic DRG when available."""
    primary = coding_data.setdefault("primary_icd10", {})
    code = primary.get("code", "")
    record = lookup_icd10(code)

    if record is None:
        disease_name = diagnosis.get("primary_diagnosis", {}).get("disease_name", "")
        graph_record = get_graphrag_service().get_icd10(disease_name)
        if graph_record:
            code = graph_record.get("code", "")
            record = lookup_icd10(code)

    if record:
        coding_data["requires_review"] = False
        primary["code"] = record["code"]
        primary["description"] = record["description"]
        primary["category"] = record.get("category", "")
        drg = get_drg_group(record["code"])
        if drg:
            coding_data["drg_group"] = drg
        coding_data["coding_notes"] = (
            f"{coding_data.get('coding_notes', '')} "
            "Primary code validated against the local ICD-10 subset."
        ).strip()
    else:
        coding_data["requires_review"] = True
        coding_data["coding_notes"] = (
            f"{coding_data.get('coding_notes', '')} "
            "Primary code was not found in the local ICD-10 subset and requires review."
        ).strip()
    return coding_data


def coding_agent(state) -> dict:
    """
    LangGraph node: Assign ICD-10 codes and DRGs grouping.
    Reads: state.diagnosis, state.treatment_plan
    Writes: state.coding_result, state.current_agent
    """
    logger.info("coding_agent.start")

    diagnosis = state.diagnosis
    patient_info = state.patient_info
    treatment = state.treatment_plan

    if not diagnosis:
        return {
            "coding_result": None,
            "coding_requires_review": False,
            "current_agent": "coding",
            "errors": state.errors + ["No diagnosis available for coding"],
        }

    try:
        llm = build_chat_llm(temperature=0.1)
    except Exception as e:
        return {
            "coding_result": None,
            "coding_requires_review": False,
            "current_agent": "coding",
            "errors": state.errors + [f"Coding error: {e}"],
        }

    context = json.dumps(
        {
            "patient_info": patient_info,
            "diagnosis": diagnosis,
            "treatment_plan": treatment,
        },
        indent=2,
        ensure_ascii=False,
    )

    messages = [
        SystemMessage(content=CODING_SYSTEM_PROMPT),
        HumanMessage(
            content=(
                f"Clinical data for coding:\n\n{context}\n\n"
                "Assign ICD-10 codes and DRGs group."
            )
        ),
    ]

    try:
        response = llm.invoke(messages)
        content = response.content.strip()
        if content.startswith("```"):
            content = content.split("\n", 1)[1].rsplit("```", 1)[0].strip()

        coding_data = _validate_with_local_icd10(json.loads(content), diagnosis)

        logger.info(
            "coding_agent.success",
            primary_code=coding_data.get("primary_icd10", {}).get("code"),
        )
        return {
            "coding_result": coding_data,
            "coding_requires_review": bool(coding_data.get("requires_review")),
            "current_agent": "coding",
        }
    except json.JSONDecodeError as e:
        logger.error("coding_agent.json_error", error=str(e))
        return {
            "coding_result": None,
            "coding_requires_review": False,
            "current_agent": "coding",
            "errors": state.errors + [f"Coding JSON parse error: {e}"],
        }
    except Exception as e:
        logger.error("coding_agent.error", error=str(e))
        return {
            "coding_result": None,
            "coding_requires_review": False,
            "current_agent": "coding",
            "errors": state.errors + [f"Coding error: {e}"],
        }
