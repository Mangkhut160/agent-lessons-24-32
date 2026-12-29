"""Map structured intake warnings to follow-up actions."""

from __future__ import annotations

from ..domain.intake_warning import IntakeWarning, IntakeWarningCode

INTAKE_WARNING_ACTIONS = {
    IntakeWarningCode.AGE_MISSING: {
        "test": "核对患者年龄",
        "question": "请问患者今年多大年龄？",
        "critical": True,
    },
    IntakeWarningCode.GENDER_MISSING: {
        "test": "核对患者性别",
        "question": "请问患者是男性、女性还是其他？",
        "critical": True,
    },
    IntakeWarningCode.SYMPTOMS_MISSING: {
        "test": "重新核对症状描述",
        "question": "请再具体说明有哪些不舒服，以及分别持续了多久。",
        "critical": True,
    },
    IntakeWarningCode.SYMPTOM_DURATION_MISSING: {
        "test": "补充症状持续时间",
        "question": "这些症状分别持续了多久？",
        "critical": True,
    },
    IntakeWarningCode.VITALS_MISSING: {
        "test": "补测体温、心率、呼吸频率和血氧",
        "question": "方便的话，请补充当前体温、心率、呼吸频率和血氧。",
        "critical": True,
    },
    IntakeWarningCode.LAB_RESULTS_MISSING: {
        "test": "完善血常规、CRP 等检验",
        "question": "近期是否做过血常规、CRP 或其他检查？",
        "critical": True,
    },
    IntakeWarningCode.MEDICATIONS_NOT_EXTRACTED: {
        "test": "核对当前用药清单",
        "question": "请补充正在使用的药物名称、剂量和频次。",
        "critical": True,
    },
    IntakeWarningCode.ALLERGY_NOT_EXTRACTED: {
        "test": "核对药物和食物过敏史",
        "question": "请补充具体对什么过敏，以及过敏时会出现什么反应。",
        "critical": True,
    },
}

UNKNOWN_WARNING_ACTION = {
    "test": "补充缺失的问诊信息",
    "question": "请补充更多与当前不适有关的信息，以便继续判断。",
    "critical": True,
}


def _warning_code(warning) -> str | None:
    if isinstance(warning, IntakeWarning):
        return warning.code.value
    if isinstance(warning, dict):
        return warning.get("code")
    return str(warning)


def actions_for_warnings(warnings: list) -> list[dict]:
    actions = []
    for warning in warnings:
        code = _warning_code(warning)
        if not code:
            continue
        try:
            action = INTAKE_WARNING_ACTIONS.get(IntakeWarningCode(code))
        except ValueError:
            action = None
        actions.append(action or UNKNOWN_WARNING_ACTION)
    return actions


def follow_up_questions_for_warnings(warnings: list) -> list[str]:
    return _deduplicate(action["question"] for action in actions_for_warnings(warnings))


def recommended_tests_for_warnings(warnings: list) -> list[str]:
    return _deduplicate(action["test"] for action in actions_for_warnings(warnings))


def warnings_require_follow_up(warnings: list) -> bool:
    return any(action["critical"] for action in actions_for_warnings(warnings))


def _deduplicate(items) -> list[str]:
    output: list[str] = []
    for item in items:
        if item not in output:
            output.append(item)
    return output
