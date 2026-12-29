"""Structured intake warnings shared by the graph and API."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel


class IntakeWarningCode(str, Enum):
    AGE_MISSING = "AGE_MISSING"
    GENDER_MISSING = "GENDER_MISSING"
    SYMPTOMS_MISSING = "SYMPTOMS_MISSING"
    SYMPTOM_DURATION_MISSING = "SYMPTOM_DURATION_MISSING"
    VITALS_MISSING = "VITALS_MISSING"
    LAB_RESULTS_MISSING = "LAB_RESULTS_MISSING"
    MEDICATIONS_NOT_EXTRACTED = "MEDICATIONS_NOT_EXTRACTED"
    ALLERGY_NOT_EXTRACTED = "ALLERGY_NOT_EXTRACTED"


class IntakeWarning(BaseModel):
    code: IntakeWarningCode
    message: str
