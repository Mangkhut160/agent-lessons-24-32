"""Deterministic audit node for the project boundary."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone

import structlog

from ..domain.treatment import AuditRecord, AuditResult, ComplianceCheck

logger = structlog.get_logger(__name__)

# Project subset of common PHI patterns. This is not a compliance engine.
PHI_PATTERNS = {
    "name": r"\b(?:patient|name)[:\s]+[A-Z][a-z]+\s[A-Z][a-z]+\b",
    "date_of_birth": r"\b\d{4}[-/]\d{2}[-/]\d{2}\b",
    "phone": r"\b\d{3}[-.]?\d{3}[-.]?\d{4}\b",
    "email": r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b",
    "ssn": r"\b\d{3}-\d{2}-\d{4}\b",
    "mrn": r"\bMRN[:\s]?\d+\b",
    "ip_address": r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b",
    "zip_code": r"\bZIP(?:\s+code)?[:\s]*\d{5}(?:-\d{4})?\b",
    "address": r"\b\d+\s[\w\s]+(?:Street|St|Avenue|Ave|Road|Rd|Drive|Dr|Boulevard|Blvd)\b",
}

MASKABLE_PHI_PATTERNS = {"ssn", "phone", "email", "ip_address"}

def _scan_for_phi(data: dict) -> list[str]:
    """Scan a dict (serialized to string) for PHI patterns."""
    text = json.dumps(data, ensure_ascii=False)
    found = []
    for phi_type, pattern in PHI_PATTERNS.items():
        if re.search(pattern, text):
            found.append(phi_type)
    return found


def _mask_phi(data: dict) -> dict:
    """Apply regex-based masking to known PHI patterns in serialized data."""
    text = json.dumps(data, ensure_ascii=False)

    text = re.sub(PHI_PATTERNS["ssn"], "***-**-****", text)
    text = re.sub(PHI_PATTERNS["phone"], "***-***-****", text)
    text = re.sub(PHI_PATTERNS["email"], "****@****.***", text)
    text = re.sub(PHI_PATTERNS["ip_address"], "***.***.***.***", text)

    return json.loads(text)


def _create_audit_record(action: str, resource_type: str, detail: str) -> dict:
    return AuditRecord(
        timestamp=datetime.now(timezone.utc).isoformat(),
        user_id="system",
        action=action,
        resource_type=resource_type,
        detail=detail,
        outcome="success",
    ).model_dump()


def audit_agent(state) -> dict:
    """
    LangGraph node: deterministic project checks and audit trail.
    Reads: all state fields
    Writes: state.audit_result, state.current_agent
    """
    logger.info("audit_agent.start")

    audit_trail = []
    compliance_checks = []
    phi_found = []
    phi_masked = []

    # Aggregate all data for PHI scanning
    all_data = {}
    for field_name in ("patient_info", "diagnosis", "treatment_plan", "coding_result"):
        val = getattr(state, field_name, None)
        if val:
            all_data[field_name] = val

    # 1. PHI Scan
    phi_found = _scan_for_phi(all_data)
    compliance_checks.append(
        ComplianceCheck(
            check_name="phi_scan",
            passed=len(phi_found) == 0,
            detail=f"Found {len(phi_found)} PHI types: {', '.join(phi_found)}" if phi_found else "No PHI detected",
        ).model_dump()
    )
    audit_trail.append(_create_audit_record("phi_scan", "pipeline_output", f"Scanned {len(all_data)} sections"))

    # 2. Data masking
    masked_updates = {}
    if phi_found:
        masked_data = _mask_phi(all_data)
        phi_masked = [item for item in phi_found if item in MASKABLE_PHI_PATTERNS]
        masked_updates = {
            field_name: masked_data[field_name]
            for field_name in all_data
            if field_name in masked_data
        }
        audit_trail.append(
            _create_audit_record(
                "data_masking",
                "pipeline_output",
                f"Masked {len(phi_masked)} supported PHI types",
            )
        )

    # 3. Explicitly separate implemented checks from production controls.
    structural_checks = {
        "structured_patient_input": state.patient_info is not None,
        "audit_trail_generated": True,
        "external_compliance_verified": False,
    }
    for check_name, passed in structural_checks.items():
        compliance_checks.append(
            ComplianceCheck(
                check_name=check_name,
                passed=passed,
                detail=(
                    "Check passed in project scope"
                    if passed
                    else "Not implemented or not verified for production use"
                ),
            ).model_dump()
        )

    # 4. Overall assessment
    project_checks_passed = all(
        check["passed"]
        for check in compliance_checks
        if check["check_name"] != "external_compliance_verified"
    )
    risk_level = "not_assessed"

    recommendations = []
    if phi_found:
        unsupported = sorted(set(phi_found) - MASKABLE_PHI_PATTERNS)
        recommendations.append("Do not transmit raw PHI outside the project boundary")
        if unsupported:
            recommendations.append(
                f"Manual review required for unmasked PHI types: {', '.join(unsupported)}"
            )
    if not project_checks_passed:
        recommendations.append("Review failed compliance checks and remediate")
    recommendations.append(
        "External privacy, security and medical-device compliance require a dedicated review"
    )

    audit_trail.append(
        _create_audit_record(
            "compliance_assessment",
            "pipeline",
            f"Project checks passed={project_checks_passed}; production risk not assessed",
        )
    )

    result = AuditResult(
        project_checks_passed=project_checks_passed,
        hipaa_compliant=False,
        medical_use_allowed=False,
        assessment_scope="project_only",
        compliance_checks=compliance_checks,
        phi_fields_found=phi_found,
        phi_fields_masked=phi_masked,
        audit_trail=audit_trail,
        recommendations=recommendations,
        overall_risk_level=risk_level,
    )

    logger.info(
        "audit_agent.success",
        project_checks_passed=project_checks_passed,
        risk=risk_level,
    )
    return {
        **masked_updates,
        "audit_result": result.model_dump(),
        "current_agent": "audit",
    }
