"""
LangGraph clinical decision pipeline orchestrator.

Bounded routing:

    Intake -> Diagnosis -> Treatment -> Coding -> Audit -> END
                   |
                   +-> Intake once when clarification is needed
                   +-> END when the clarification budget is exhausted
"""

from __future__ import annotations

from typing import Literal

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, StateGraph

from ..agents.audit import audit_agent
from ..agents.coding import coding_agent
from ..agents.diagnosis import diagnosis_agent
from ..agents.intake import intake_agent
from ..agents.treatment import treatment_agent
from .state import ClinicalState


def _route_after_diagnosis(
    state: ClinicalState,
) -> Literal["treatment", "end"]:
    """
    Conditional edge after Diagnosis Agent.
    If the agent determines more patient info is needed, end this turn and wait
    for the next user message. The next invocation re-enters intake.
    """
    if state.needs_more_info or state.diagnosis is None:
        return "end"
    return "treatment"


def _route_after_intake(
    state: ClinicalState,
) -> Literal["diagnosis", "end"]:
    if state.required_follow_up or state.patient_info is None:
        return "end"
    return "diagnosis"


def build_clinical_pipeline(checkpointer=None):
    """
    Construct and compile the clinical decision LangGraph pipeline.

    Returns a compiled graph that can be invoked with:
        result = pipeline.invoke({"raw_input": "patient description ..."})
    """
    workflow = StateGraph(ClinicalState)

    # --- Register nodes ---
    workflow.add_node("intake", intake_agent)
    workflow.add_node("diagnosis", diagnosis_agent)
    workflow.add_node("treatment", treatment_agent)
    workflow.add_node("coding", coding_agent)
    workflow.add_node("audit", audit_agent)

    # --- Define edges ---
    workflow.set_entry_point("intake")
    workflow.add_conditional_edges(
        "intake",
        _route_after_intake,
        {
            "diagnosis": "diagnosis",
            "end": END,
        },
    )

    workflow.add_conditional_edges(
        "diagnosis",
        _route_after_diagnosis,
        {
            "treatment": "treatment",
            "end": END,
        },
    )

    workflow.add_edge("treatment", "coding")
    workflow.add_edge("coding", "audit")
    workflow.add_edge("audit", END)

    if checkpointer is None:
        checkpointer = MemorySaver()

    return workflow.compile(checkpointer=checkpointer)


# Convenience singleton
_pipeline = None


def get_pipeline():
    global _pipeline
    if _pipeline is None:
        _pipeline = build_clinical_pipeline()
    return _pipeline
