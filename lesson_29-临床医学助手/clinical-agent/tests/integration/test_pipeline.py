"""Integration tests for the live-only multi-agent pipeline."""

import os

import pytest

from clinical_agent.config.settings import get_settings
from clinical_agent.orchestration.pipeline import build_clinical_pipeline
from clinical_agent.resources import load_consultation_case

HAS_LIVE_LLM = bool(os.getenv("OPENAI_API_KEY"))


def test_missing_api_key_does_not_fabricate_results(monkeypatch):
    monkeypatch.setattr(get_settings(), "openai_api_key", "")
    pipeline = build_clinical_pipeline()
    result = pipeline.invoke(
        {"raw_input": load_consultation_case()["description"]},
        config={
            "configurable": {"thread_id": "missing-key"},
            "recursion_limit": 10,
        },
    )

    assert result.get("patient_info") is None
    assert result.get("diagnosis") is None
    assert any("OPENAI_API_KEY is required" in error for error in result["errors"])


def test_empty_case_stops_after_one_clarification_loop():
    pipeline = build_clinical_pipeline()
    result = pipeline.invoke(
        {"raw_input": ""},
        config={
            "configurable": {"thread_id": "empty-case"},
            "recursion_limit": 10,
        },
    )

    assert result.get("patient_info") is None
    assert result.get("diagnosis") is None
    assert result.get("treatment_plan") is None


@pytest.mark.live_llm
@pytest.mark.skipif(not HAS_LIVE_LLM, reason="OPENAI_API_KEY is required")
def test_live_colloquial_consultation_runs_full_flow():
    case = load_consultation_case()
    pipeline = build_clinical_pipeline()
    first = pipeline.invoke(
        {"raw_input": case["description"]},
        config={"configurable": {"thread_id": "live-colloquial-consultation"}},
    )
    if first.get("awaiting_user_input"):
        assert first["follow_up_questions"]
        result = pipeline.invoke(
            {"raw_input": case["follow_up_answer"]},
            config={"configurable": {"thread_id": "live-colloquial-consultation"}},
        )
    else:
        result = first

    assert result["patient_info"] is not None
    assert result["diagnosis"] is not None
    assert result["treatment_plan"] is not None
    assert result["coding_result"] is not None
    assert result["audit_result"]["medical_use_allowed"] is False


