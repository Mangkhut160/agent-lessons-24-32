"""Tests for deterministic checks applied after model generation."""

from clinical_agent.agents.audit import audit_agent
from clinical_agent.agents.coding import _validate_with_local_icd10
from clinical_agent.agents.diagnosis import (
    _augment_diagnosis_with_intake_warnings,
    _build_graphrag_context,
)
from clinical_agent.agents.intake import (
    _assess_intake_completeness,
    _normalize_patient_payload,
)
from clinical_agent.agents.treatment import _apply_safety_checks
from clinical_agent.config.settings import get_settings
from clinical_agent.domain.patient import PatientInfo
from clinical_agent.orchestration.state import ClinicalState
from clinical_agent.rules.intake import (
    follow_up_questions_for_warnings,
    warnings_require_follow_up,
)


def test_intake_completeness_reports_missing_clinical_context():
    patient = PatientInfo(
        name="教学病例",
        age=45,
        gender="male",
        chief_complaint="发热",
        symptoms=[{"name": "发热", "duration_days": 2}],
        medical_history=["高血压"],
        current_medications=[{"name": "二甲双胍"}],
        allergies=[{"substance": "青霉素"}],
    )

    warnings = _assess_intake_completeness(patient, "发烧两天，吃着药，对青霉素过敏")

    warning_codes = {warning.code.value for warning in warnings}
    assert "VITALS_MISSING" in warning_codes
    assert "LAB_RESULTS_MISSING" in warning_codes
    assert warnings_require_follow_up(warnings) is True
    assert follow_up_questions_for_warnings(warnings)


def test_intake_normalizes_null_severity_and_gender():
    payload = _normalize_patient_payload(
        {
            "name": "教学病例",
            "age": 45,
            "gender": "男",
            "chief_complaint": "发热",
            "symptoms": [{"name": "发热", "severity": None}],
            "allergies": [{"substance": "青霉素", "severity": None}],
        }
    )
    patient = PatientInfo(**payload)

    assert patient.gender == "male"
    assert patient.symptoms[0].severity == "moderate"
    assert patient.allergies[0].severity == "moderate"


def test_missing_age_and_gender_generate_warnings():
    payload = _normalize_patient_payload(
        {
            "name": "教学病例",
            "age": None,
            "gender": None,
            "chief_complaint": "发热",
            "symptoms": [{"name": "发热", "duration_days": 2}],
        }
    )
    patient = PatientInfo(**payload)
    warnings = _assess_intake_completeness(patient, "发烧两天")
    codes = {warning.code.value for warning in warnings}

    assert "AGE_MISSING" in codes
    assert "GENDER_MISSING" in codes


def test_duration_rule_is_not_bound_to_specific_symptoms():
    patient = PatientInfo(
        name="教学病例",
        age=45,
        gender="male",
        chief_complaint="右侧胸痛",
        symptoms=[{"name": "胸痛", "duration_days": None}],
    )

    warnings = _assess_intake_completeness(patient, "右边胸口疼，不知道多久了")

    assert any(
        warning.code.value == "SYMPTOM_DURATION_MISSING" for warning in warnings
    )


def test_treatment_agent_merges_ddi_and_allergy_checks():
    patient = {
        "allergies": [{"substance": "青霉素", "reaction": "皮疹"}],
        "current_medications": [{"name": "阿司匹林"}],
    }
    treatment = {
        "medications": [
            {"drug_name": "华法林", "generic_name": "warfarin"},
            {"drug_name": "阿莫西林", "generic_name": "amoxicillin"},
        ],
        "drug_interactions": [],
        "warnings": [],
    }

    result = _apply_safety_checks(patient, treatment)

    assert any(item["drug_a"] == "warfarin" for item in result["drug_interactions"])
    assert any("Allergy check" in warning for warning in result["warnings"])
    assert any(
        item["drug_b"].startswith("allergy:") for item in result["drug_interactions"]
    )


def test_coding_agent_validates_code_and_attaches_drg():
    coding = {
        "primary_icd10": {"code": "J18.1", "description": "model value"},
        "coding_notes": "",
    }
    diagnosis = {
        "primary_diagnosis": {
            "disease_name": "社区获得性肺炎",
            "icd10_hint": "J18.1",
        }
    }

    result = _validate_with_local_icd10(coding, diagnosis)

    assert result["primary_icd10"]["code"] == "J18.1"
    assert result["drg_group"]["drg_code"] == "193"
    assert result["requires_review"] is False
    assert "validated" in result["coding_notes"]


def test_invalid_code_is_marked_for_review():
    result = _validate_with_local_icd10(
        {"primary_icd10": {"code": "UNKNOWN"}},
        {"primary_diagnosis": {"disease_name": "无法映射的项目诊断"}},
    )

    assert result["requires_review"] is True
    assert "requires review" in result["coding_notes"]


def test_diagnosis_converts_intake_warnings_to_tests_and_questions():
    diagnosis = {
        "primary_diagnosis": {"disease_name": "项目占位诊断"},
        "recommended_tests": [],
        "follow_up_questions": [],
    }

    result, needs_more = _augment_diagnosis_with_intake_warnings(
        diagnosis,
        [
            {"code": "VITALS_MISSING", "message": "缺少生命体征"},
            {"code": "LAB_RESULTS_MISSING", "message": "缺少检验结果"},
            {
                "code": "ALLERGY_NOT_EXTRACTED",
                "message": "原话提到过敏，但未提取到过敏史",
            },
        ],
    )

    assert "补测体温、心率、呼吸频率和血氧" in result["recommended_tests"]
    assert "完善血常规、CRP 等检验" in result["recommended_tests"]
    assert any("过敏" in question for question in result["follow_up_questions"])
    assert needs_more is True


def test_unknown_warning_uses_generic_follow_up_strategy():
    questions = follow_up_questions_for_warnings(
        [{"code": "NEW_UNREGISTERED_WARNING", "message": "新类型缺失"}]
    )

    assert questions == ["请补充更多与当前不适有关的信息，以便继续判断。"]
    assert warnings_require_follow_up(
        [{"code": "NEW_UNREGISTERED_WARNING", "message": "新类型缺失"}]
    )


def test_audit_masks_supported_phi_in_returned_state():
    state = ClinicalState(
        raw_input="项目病例",
        patient_info={
            "name": "教学病例",
            "patient_id": "project-patient",
            "phone": "555-123-4567",
            "email": "project@example.com",
        },
    )

    update = audit_agent(state)

    assert update["patient_info"]["phone"] == "***-***-****"
    assert update["patient_info"]["email"] == "****@****.***"
    assert set(update["audit_result"]["phi_fields_masked"]) == {"phone", "email"}


def test_graphrag_can_be_disabled_without_breaking_diagnosis_context(monkeypatch):
    monkeypatch.setattr(get_settings(), "graphrag_enabled", False)

    context = _build_graphrag_context({"symptoms": [{"name": "发热"}]})

    assert context["backend"] == "disabled"
    assert context["candidate_diseases"] == []
