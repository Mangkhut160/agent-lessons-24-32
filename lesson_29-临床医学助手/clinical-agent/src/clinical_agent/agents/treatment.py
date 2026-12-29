"""
Treatment Agent — Evidence-based treatment recommendation.

Responsibilities:
  - Generate treatment plan based on confirmed diagnosis
  - Check drug-drug interactions (DDI)
  - Verify contraindications against patient allergies / history
  - Provide non-pharmacological treatment suggestions
  - Include evidence references for each recommendation
"""

from __future__ import annotations

import json

import structlog
from langchain_core.messages import HumanMessage, SystemMessage

from ..config.llm import build_chat_llm
from ..services.drug_interaction import (
    check_allergy_contraindication,
    check_interactions,
    enrich_interactions_for_display,
)

logger = structlog.get_logger(__name__)

TREATMENT_SYSTEM_PROMPT = """You are an expert clinical pharmacologist and treatment specialist. Given a patient's diagnosis and clinical data, provide a comprehensive, evidence-based treatment plan.

Return a JSON object:
{
  "diagnosis_addressed": "the primary diagnosis being treated",
  "medications": [
    {
      "drug_name": "brand name",
      "generic_name": "generic name",
      "dosage": "e.g., 500mg",
      "route": "oral|iv|im|topical|etc",
      "frequency": "e.g., twice daily",
      "duration": "e.g., 7 days",
      "contraindications": ["list any relevant"],
      "side_effects": ["common side effects"]
    }
  ],
  "drug_interactions": [
    {
      "drug_a": "drug 1",
      "drug_b": "drug 2 (can be current medication)",
      "severity": "none|minor|moderate|major|contraindicated",
      "description": "interaction details",
      "recommendation": "what to do"
    }
  ],
  "non_drug_treatments": ["physical therapy", "dietary changes", "etc."],
  "lifestyle_recommendations": ["exercise", "sleep hygiene", "etc."],
  "follow_up_plan": "when and what to check",
  "warnings": ["critical warnings for this treatment"],
  "evidence_references": ["guideline or study reference"]
}

Rules:
- ALWAYS check the patient's current medications for interactions.
- ALWAYS check allergies before recommending any drug.
- Flag any major or contraindicated interactions prominently.
- Provide at least one non-drug treatment option.
- Return ONLY valid JSON, no markdown fences."""


def _apply_safety_checks(
    patient_info: dict,
    treatment_data: dict,
) -> dict:
    """Merge deterministic allergy and DDI checks into a model-generated plan."""
    current_drugs = [
        item.get("name", "")
        for item in patient_info.get("current_medications") or []
        if item.get("name")
    ]
    allergy_names = [
        item.get("substance", "")
        for item in patient_info.get("allergies") or []
        if item.get("substance")
    ]
    proposed_drugs = []
    for medication in treatment_data.get("medications") or []:
        proposed_drugs.extend(
            value
            for value in (
                medication.get("drug_name"),
                medication.get("generic_name"),
            )
            if value
        )

    interactions = enrich_interactions_for_display(
        check_interactions(proposed_drugs, current_drugs)
    )
    existing = treatment_data.setdefault("drug_interactions", [])
    existing_keys = {
        (item.get("drug_a"), item.get("drug_b"), item.get("severity"))
        for item in existing
    }
    for interaction in interactions:
        key = (
            interaction.get("drug_a"),
            interaction.get("drug_b"),
            interaction.get("severity"),
        )
        if key not in existing_keys:
            existing.append(interaction)

    warnings = treatment_data.setdefault("warnings", [])
    warnings.append("仅用于项目演示，不构成处方或治疗建议。")
    for medication in proposed_drugs:
        allergy_result = check_allergy_contraindication(medication, allergy_names)
        if allergy_result:
            warnings.append(
                f"Allergy check: {allergy_result['recommendation']}"
            )
            existing.append(
                {
                    "drug_a": medication,
                    "drug_b": f"allergy:{allergy_result['allergy']}",
                    "severity": allergy_result["severity"],
                    "description": "Potential drug-allergy contraindication",
                    "recommendation": allergy_result["recommendation"],
                }
            )
            break
    return treatment_data


def treatment_agent(state) -> dict:
    """
    LangGraph node: Generate treatment plan.
    Reads: state.patient_info, state.diagnosis
    Writes: state.treatment_plan, state.current_agent
    """
    logger.info("treatment_agent.start")

    diagnosis = state.diagnosis
    patient_info = state.patient_info

    if not diagnosis:
        return {
            "treatment_plan": None,
            "current_agent": "treatment",
            "errors": state.errors + ["No diagnosis available for treatment planning"],
        }

    try:
        llm = build_chat_llm(temperature=0.2)
    except Exception as e:
        return {
            "treatment_plan": None,
            "current_agent": "treatment",
            "errors": state.errors + [f"Treatment error: {e}"],
        }

    context = json.dumps(
        {"patient_info": patient_info, "diagnosis": diagnosis},
        indent=2,
        ensure_ascii=False,
    )

    messages = [
        SystemMessage(content=TREATMENT_SYSTEM_PROMPT),
        HumanMessage(
            content=(
                f"Clinical context:\n\n{context}\n\n"
                "Provide a comprehensive treatment plan with drug interaction checks."
            )
        ),
    ]

    try:
        response = llm.invoke(messages)
        content = response.content.strip()
        if content.startswith("```"):
            content = content.split("\n", 1)[1].rsplit("```", 1)[0].strip()

        treatment_data = _apply_safety_checks(patient_info or {}, json.loads(content))

        logger.info(
            "treatment_agent.success",
            medications_count=len(treatment_data.get("medications", [])),
        )
        return {
            "treatment_plan": treatment_data,
            "current_agent": "treatment",
        }
    except json.JSONDecodeError as e:
        logger.error("treatment_agent.json_error", error=str(e))
        return {
            "treatment_plan": None,
            "current_agent": "treatment",
            "errors": state.errors + [f"Treatment JSON parse error: {e}"],
        }
    except Exception as e:
        logger.error("treatment_agent.error", error=str(e))
        return {
            "treatment_plan": None,
            "current_agent": "treatment",
            "errors": state.errors + [f"Treatment error: {e}"],
        }
