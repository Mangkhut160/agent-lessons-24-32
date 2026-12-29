"""
Shared state definition for the clinical decision pipeline.

This is the central data structure that flows through all agents in the
LangGraph pipeline. Each agent reads from and writes to specific fields.
"""

from __future__ import annotations

from operator import add
from typing import Annotated, Optional

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field

from ..domain.intake_warning import IntakeWarning


def _merge_lists(existing: list, new: list) -> list:
    """Reducer that appends new items to existing list."""
    return existing + new


class ClinicalState(BaseModel):
    """
    Pipeline-wide shared state passed between agents.

    Each agent reads what it needs and writes its output fields.
    The LangGraph framework manages state transitions automatically.

    Flow:
        raw_input -> IntakeAgent -> patient_info
        patient_info -> DiagnosisAgent -> diagnosis
        diagnosis -> TreatmentAgent -> treatment_plan
        treatment_plan + diagnosis -> CodingAgent -> coding_result
        everything -> AuditAgent -> audit_result
    """

    # ---- Input ----
    raw_input: str = Field(default="", description="Raw patient description text")
    consultation_history: Annotated[list[str], add] = Field(
        default_factory=list,
        description="User messages collected across consultation turns",
    )

    # ---- Intake Agent output ----
    patient_info: Optional[dict] = Field(
        default=None, description="Structured patient info from IntakeAgent"
    )
    intake_warnings: list[IntakeWarning] = Field(
        default_factory=list,
        description="Project-level warnings about information missing from intake",
    )

    # ---- Diagnosis Agent output ----
    diagnosis: Optional[dict] = Field(
        default=None, description="Differential diagnosis from DiagnosisAgent"
    )
    needs_more_info: bool = Field(
        default=False,
        description="Flag set by DiagnosisAgent when more info is needed",
    )
    follow_up_round: int = Field(
        default=0,
        description="How many follow-up turns have been completed",
    )
    max_follow_up_rounds: int = Field(
        default=2,
        description="Maximum follow-up turns before the graph stops asking",
    )
    required_follow_up: bool = Field(
        default=False,
        description="Whether intake must wait for another user message",
    )
    awaiting_user_input: bool = Field(
        default=False,
        description="Whether the graph paused for a user answer",
    )
    human_review_required: bool = Field(
        default=False,
        description="Whether follow-up reached its limit and requires human review",
    )
    follow_up_questions: list[str] = Field(
        default_factory=list,
        description="Questions returned to the user after intake",
    )

    # ---- Treatment Agent output ----
    treatment_plan: Optional[dict] = Field(
        default=None, description="Treatment plan from TreatmentAgent"
    )

    # ---- Coding Agent output ----
    coding_result: Optional[dict] = Field(
        default=None, description="ICD-10 / DRGs result from CodingAgent"
    )
    coding_requires_review: bool = Field(
        default=False,
        description="Whether the primary code was not validated by the local ICD-10 subset",
    )

    # ---- Audit Agent output ----
    audit_result: Optional[dict] = Field(
        default=None, description="Compliance report from AuditAgent"
    )

    # ---- Shared metadata ----
    messages: Annotated[list[BaseMessage], add_messages] = Field(
        default_factory=list, description="Conversation message history"
    )
    errors: list[str] = Field(
        default_factory=list, description="Errors encountered during pipeline"
    )
    current_agent: str = Field(
        default="", description="Name of the currently executing agent"
    )
