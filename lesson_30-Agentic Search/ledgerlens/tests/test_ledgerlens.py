"""Unit tests for the document tree, navigation tools, and the agent loop."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from ledgerlens.agent.graph import LedgerLensAgent
from ledgerlens.agent.multi_doc import MultiDocAgent
from ledgerlens.index.store import DocumentStore
from ledgerlens.ingest.pdf import _build_toc_nodes, _clean_pages
from ledgerlens.models import (
    AskResult,
    Citation,
    FinalAnswer,
    MultiDocAnswer,
    PlanAction,
    ResearchPlan,
    ResearchTask,
    TraceStep,
)
from ledgerlens.tools.navigation import NavigationTools, _header_is_data


def test_clean_pages_removes_repeated_edges() -> None:
    raw = [
        "公司年报\n正文第一页\n1",
        "公司年报\n正文第二页\n2",
        "公司年报\n正文第三页\n3",
    ]
    cleaned = _clean_pages(raw)
    assert cleaned[0] == "正文第一页"
    assert all("公司年报" not in page for page in cleaned)


def test_toc_ranges_follow_siblings() -> None:
    toc = [
        [1, "第一节", 1],
        [2, "一、概况", 1],
        [1, "第二节", 3],
        [2, "一、财务", 3],
    ]
    pages = ["p1", "p2", "p3", "p4"]
    nodes, roots = _build_toc_nodes(toc, total_pages=4, pages=pages)
    assert roots == ["s001", "s003"]
    assert nodes["s001"].page_end == 2
    assert nodes["s003"].page_end == 4
    assert nodes["s002"].parent_id == "s001"


def test_header_is_data_detects_merged_header() -> None:
    assert _header_is_data(
        ["按组合计提坏账准备的应收账款", "6,598,032.13", "99.87%", "195,978.79"]
    )
    assert not _header_is_data(["账龄", "期末账面余额", "期初账面余额"])
    assert not _header_is_data(["项目", "2023年12月31日", "2023年1月1日"])


def test_navigation_tools(demo_index: Path) -> None:
    tools = NavigationTools(DocumentStore(demo_index), "demo")

    listing = tools.list_sections(depth=1)
    assert "第一节 公司概况" in listing.summary

    section = tools.read_section("s002")
    assert "[p.3]" in section.summary
    assert "40,091,704.49" in section.summary

    search = tools.search_pages("营业收入", top_k=2)
    assert search.pages[0] == 3

    tables = tools.find_tables("营业收入")
    assert tables.data["tables"][0]["id"] == "t003_1"

    table = tools.read_table("t003_1")
    assert "22.01%" in table.summary

    citation = tools.cite(5, "应收账款账面余额 6,606,545.66 万元")
    assert citation.data["verified"] is True
    assert citation.data["section_title"] == "第三节 附注"


class ScriptedPlanner:
    def __call__(self, question: str, observations: list[dict], meta: dict) -> PlanAction:
        if not observations:
            return PlanAction(action="search_pages", args={"query": "营业收入"})
        return PlanAction(action="answer")


class ScriptedAnswerer:
    def __call__(self, question: str, observations: list[dict], meta: dict) -> FinalAnswer:
        return FinalAnswer(
            answer="营业收入为 40,091,704.49 万元。",
            citations=[Citation(page=3, quote="营业收入 40,091,704.49 万元")],
            sufficient=True,
        )


def test_agent_loop_with_scripted_planner(demo_index: Path) -> None:
    agent = LedgerLensAgent(
        DocumentStore(demo_index),
        "demo",
        planner=ScriptedPlanner(),
        answerer=ScriptedAnswerer(),
        max_steps=4,
    )
    result = agent.ask("营业收入是多少？")
    assert result.status == "answered"
    assert result.steps == 2
    assert result.citations[0].verified is True
    assert [step.action for step in result.trace] == ["search_pages", "answer"]


class ScriptedSupervisor:
    def __call__(self, question: str, documents: list[dict]) -> ResearchPlan:
        return ResearchPlan(
            tasks=[
                ResearchTask(doc_id="demo", sub_question="营业收入是多少？"),
                ResearchTask(doc_id="demo2", sub_question="营业收入是多少？"),
            ],
            strategy="compare two demo documents",
        )


class ScriptedResearcher:
    def ask(self, question: str, max_steps: int = 8) -> AskResult:
        return AskResult(
            question=question,
            doc_id="demo",
            answer="营业收入为 40,091,704.49 万元。",
            citations=[Citation(doc_id="demo", page=3, quote="营业收入 40,091,704.49 万元")],
            trace=[TraceStep(step=1, action="search_pages", pages=[3])],
            status="answered",
            steps=1,
        )


class ScriptedSynthesizer:
    def __call__(self, question: str, results) -> MultiDocAnswer:
        return MultiDocAnswer(
            answer="两家公司的营业收入均为 40,091,704.49 万元。",
            citations=[
                Citation(doc_id="demo", page=3, quote="营业收入 40,091,704.49 万元"),
                Citation(doc_id="demo2", page=3, quote="营业收入 40,091,704.49 万元"),
            ],
            sufficient=True,
        )


def test_multi_document_agent(demo_index: Path) -> None:
    source = demo_index / "demo"
    target = demo_index / "demo2"
    shutil.copytree(source, target)
    tree_path = target / "tree.json"
    tree = json.loads(tree_path.read_text(encoding="utf-8"))
    tree["meta"]["doc_id"] = "demo2"
    tree["meta"]["title"] = "Demo Two"
    tree_path.write_text(json.dumps(tree, ensure_ascii=False), encoding="utf-8")

    agent = MultiDocAgent(
        DocumentStore(demo_index),
        supervisor=ScriptedSupervisor(),
        synthesizer=ScriptedSynthesizer(),
        researcher_factory=lambda doc_id: ScriptedResearcher(),
        max_steps=4,
    )
    result = agent.ask("两家公司营业收入对比？")
    assert result.status == "answered"
    assert len(result.documents) == 2
    assert {citation.doc_id for citation in result.citations} == {"demo", "demo2"}
    assert [step.action for step in result.trace] == [
        "supervise",
        "research:demo",
        "research:demo2",
        "synthesize",
    ]
