from __future__ import annotations

import json
import os
from typing import Any

import httpx
import streamlit as st

from clinical_agent.resources import load_sample_cases

st.set_page_config(
    page_title="L29 临床多智能体实验",
    layout="wide",
    initial_sidebar_state="collapsed",
)

DEFAULT_API_BASE_URL = os.getenv("STREAMLIT_API_BASE_URL", "http://localhost:8000").rstrip("/")


def api_post(base_url: str, path: str, payload: dict[str, Any]) -> dict[str, Any]:
    with httpx.Client(timeout=120) as client:
        response = client.post(f"{base_url}{path}", json=payload)
        response.raise_for_status()
        return response.json()


def api_get(base_url: str, path: str) -> dict[str, Any]:
    with httpx.Client(timeout=30) as client:
        response = client.get(f"{base_url}{path}")
        response.raise_for_status()
        return response.json()


def render_json_block(title: str, payload: Any) -> None:
    st.markdown(f"#### {title}")
    st.json(payload, expanded=2)


def parse_list_input(raw_text: str) -> list[str]:
    normalized = raw_text.replace("、", ",").replace("，", ",").replace("\n", ",")
    return [item.strip() for item in normalized.split(",") if item.strip()]


def summarize_agent_outputs(result: dict[str, Any]) -> list[dict[str, str]]:
    patient_info = result.get("patient_info") or {}
    diagnosis = result.get("diagnosis") or {}
    treatment = result.get("treatment_plan") or {}
    coding = result.get("coding_result") or {}
    audit = result.get("audit_result") or {}

    return [
        {
            "name": "接诊 Agent",
            "status": "已完成" if patient_info else "未执行",
            "summary": patient_info.get("chief_complaint", "未生成患者结构化信息"),
        },
        {
            "name": "诊断 Agent",
            "status": "已完成" if diagnosis else "未执行",
            "summary": diagnosis.get("primary_diagnosis", {}).get("disease_name", "未生成诊断结果"),
        },
        {
            "name": "处置 Agent",
            "status": "已完成" if treatment else "未执行",
            "summary": treatment.get("diagnosis_addressed", "未生成处置建议"),
        },
        {
            "name": "编码 Agent",
            "status": "已完成" if coding else "未执行",
            "summary": coding.get("primary_icd10", {}).get("code", "未生成编码结果"),
        },
        {
            "name": "审计 Agent",
            "status": "已完成" if audit else "未执行",
            "summary": audit.get("overall_risk_level", "未生成审计结果"),
        },
    ]


def render_workflow_timeline(result: dict[str, Any]) -> None:
    st.markdown("### 节点执行结果")
    steps = summarize_agent_outputs(result)
    cols = st.columns(len(steps))
    for idx, (col, step) in enumerate(zip(cols, steps, strict=False), start=1):
        with col:
            st.markdown(
                f"""
                <div style="
                    border: 1px solid #d9dee7;
                    border-radius: 6px;
                    padding: 14px;
                    min-height: 148px;
                    background: #ffffff;
                ">
                    <div style="font-size: 12px; color: #687386;">STEP {idx}</div>
                    <div style="font-size: 17px; font-weight: 650; color: #1f2937; margin-top: 6px;">{step["name"]}</div>
                    <div style="display: inline-block; margin-top: 10px; padding: 3px 8px; border-radius: 4px; background: #eef2f7; color: #334155; font-size: 12px; font-weight: 600;">
                        {step["status"]}
                    </div>
                    <div style="margin-top: 12px; color: #445064; line-height: 1.55; font-size: 13px;">
                        {step["summary"]}
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )


def render_agent_collaboration_guide() -> None:
    with st.expander("查看节点职责", expanded=False):
        guide_cols = st.columns(5)
        guide_items = [
            ("接诊", "解析中文病历", "抽取主诉、症状、病史、用药与检验结果"),
            ("诊断", "生成鉴别诊断", "结合症状和知识图谱，给出主要诊断与证据"),
            ("处置", "形成处置结构", "给出项目模拟建议，并检查过敏与药物相互作用"),
            ("编码", "标准编码映射", "输出 ICD-10 和 DRG 等标准化结果"),
            ("审计", "合规与风险检查", "检查敏感信息、审计日志和整体风险等级"),
        ]
        for col, (title, output, desc) in zip(guide_cols, guide_items, strict=False):
            with col:
                st.markdown(f"**{title} Agent**")
                st.caption(output)
                st.write(desc)


def render_analysis_tab(base_url: str, sample_cases: list[dict[str, Any]]) -> None:
    st.markdown("### 运行一条病例")
    st.caption("所有分析结果由真实模型和确定性工具执行生成。")

    pending = st.session_state.get("clinical_pending")
    sample_labels = {
        f"{case['id']} · {case['expected_diagnosis']}": case["description"]
        for case in sample_cases
    }

    if pending:
        st.info("本轮接诊需要补充信息，请继续回答以下问题。")
        for question in pending["questions"]:
            st.markdown(f"- {question}")
        default_text = ""
        thread_id = pending["thread_id"]
        input_label = "补充回答"
        submit_label = "提交补充回答"
    else:
        selected_label = st.selectbox(
            "选择一个中文测试病例", ["手动输入"] + list(sample_labels)
        )
        default_text = sample_labels.get(selected_label, "")
        thread_id = "streamlit-demo"
        input_label = "患者描述"
        submit_label = "开始智能问诊"

    with st.form("analyze_form"):
        patient_description = st.text_area(
            input_label,
            value=default_text,
            height=220,
            placeholder="请输入中文病例描述，例如：45岁男性，发热39.2℃3天，咳黄色脓痰……",
        )
        if pending:
            st.caption(f"会话线程：{thread_id}")
        else:
            thread_id = st.text_input("会话线程 ID", value=thread_id)
        submitted = st.form_submit_button(submit_label, use_container_width=True)

    if submitted:
        if not patient_description.strip():
            st.warning("请先输入患者描述。")
            return

        with st.spinner("LangGraph 正在执行节点链路..."):
            try:
                result = api_post(
                    base_url,
                    "/api/v1/clinical/analyze",
                    {"patient_description": patient_description, "thread_id": thread_id},
                )
            except httpx.HTTPError as exc:
                st.error(f"调用分析接口失败：{exc}")
                return

        if result["status"] == "awaiting_user_input":
            st.session_state["clinical_pending"] = {
                "thread_id": thread_id,
                "questions": result["follow_up_questions"],
            }
            st.rerun()

        st.session_state.pop("clinical_pending", None)
        if result["status"] == "needs_human_review":
            st.warning("追问次数已达到上限，请转人工复核。")
        elif result["status"] == "completed":
            st.success("链路执行完成")
        else:
            st.error("本轮执行失败，请检查错误信息。")

        render_workflow_timeline(result)
        render_agent_collaboration_guide()

        left, right = st.columns([1.05, 0.95])
        with left:
            render_json_block("接诊结果", result.get("patient_info"))
            render_json_block("诊断结果", result.get("diagnosis"))
            render_json_block("处置建议", result.get("treatment_plan"))
        with right:
            render_json_block("编码结果", result.get("coding_result"))
            render_json_block("审计结果", result.get("audit_result"))
            if result.get("errors"):
                st.markdown("#### 错误信息")
                for error in result["errors"]:
                    st.error(error)

        st.download_button(
            "下载完整分析结果 JSON",
            data=json.dumps(result, ensure_ascii=False, indent=2),
            file_name="l29_clinical_agent_trace.json",
            mime="application/json",
            use_container_width=True,
        )


def render_icd10_tab(base_url: str) -> None:
    st.markdown("### ICD-10 中文检索")
    with st.form("icd10_form"):
        query = st.text_input("输入疾病关键词", value="肺炎")
        submitted = st.form_submit_button("查询 ICD-10", use_container_width=True)

    if submitted:
        try:
            result = api_post(base_url, "/api/v1/clinical/icd10/search", {"query": query})
        except httpx.HTTPError as exc:
            st.error(f"调用 ICD-10 搜索接口失败：{exc}")
            return

        st.metric("命中结果数", result.get("count", 0))
        render_json_block("搜索结果", result)


def render_ddi_tab(base_url: str) -> None:
    st.markdown("### 药物交互检查")
    st.caption("支持中文药名输入，也保留英文标准字段用于规则匹配。")
    with st.form("ddi_form"):
        new_drugs = st.text_input("拟新增处方药", value="华法林")
        current_drugs = st.text_input("当前用药", value="阿司匹林")
        submitted = st.form_submit_button("检查药物交互", use_container_width=True)

    if submitted:
        payload = {
            "new_drugs": parse_list_input(new_drugs),
            "current_drugs": parse_list_input(current_drugs),
        }
        try:
            result = api_post(base_url, "/api/v1/clinical/ddi/check", payload)
        except httpx.HTTPError as exc:
            st.error(f"调用 DDI 接口失败：{exc}")
            return

        st.metric("交互条数", result.get("interaction_count", 0))
        st.metric("是否存在高风险交互", "是" if result.get("has_major_interaction") else "否")
        render_json_block("交互检查结果", result)


def render_health_tab(base_url: str) -> None:
    st.markdown("### 服务健康检查")
    if st.button("检查 API 服务状态", use_container_width=True):
        try:
            result = api_get(base_url, "/health")
        except httpx.HTTPError as exc:
            st.error(f"调用健康检查接口失败：{exc}")
            return
        render_json_block("健康检查结果", result)


def main() -> None:
    st.markdown(
        """
        <style>
        .stApp {
            background: #f7f8fa;
        }
        div[data-testid="stForm"] {
            border: 1px solid #d9dee7;
            border-radius: 6px;
            padding: 14px 16px;
            background: #ffffff;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    sample_cases = load_sample_cases()

    st.title("L29 临床多智能体实验")
    st.markdown("观察共享状态、条件边和节点输出。项目数据均为合成病例，不用于诊疗。")

    with st.sidebar:
        st.header("运行配置")
        base_url = st.text_input("FastAPI 地址", value=DEFAULT_API_BASE_URL)
        st.caption("Web 页面通过 FastAPI 运行同一条 LangGraph 链路。")
        st.markdown("---")
        st.markdown("### 编排路径")
        st.markdown("接诊 → 诊断 → 治疗 → 编码 → 审计")

    analysis_tab, icd10_tab, ddi_tab, health_tab = st.tabs(
        ["病例链路", "ICD-10 查询", "药物交互", "服务状态"]
    )

    with analysis_tab:
        render_analysis_tab(base_url, sample_cases)
    with icd10_tab:
        render_icd10_tab(base_url)
    with ddi_tab:
        render_ddi_tab(base_url)
    with health_tab:
        render_health_tab(base_url)


if __name__ == "__main__":
    main()
