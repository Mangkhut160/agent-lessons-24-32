"""Shared data contracts for indexing, tools, and the agent loop."""

from typing import Any, Literal

from pydantic import BaseModel, Field


class SectionNode(BaseModel):
    id: str
    title: str
    level: int
    page_start: int
    page_end: int
    parent_id: str | None = None
    children: list[str] = Field(default_factory=list)
    summary: str = ""


class TableBlock(BaseModel):
    id: str
    page: int
    index: int
    caption: str = ""
    header: list[str] = Field(default_factory=list)
    rows: list[list[str]] = Field(default_factory=list)


class DocumentMeta(BaseModel):
    doc_id: str
    title: str
    source: str
    pages: int
    toc_nodes: int
    tables: int


class DocumentTree(BaseModel):
    meta: DocumentMeta
    nodes: dict[str, SectionNode]
    roots: list[str]
    page_section: dict[int, str]


class Citation(BaseModel):
    doc_id: str | None = None
    page: int
    section_id: str | None = None
    section_title: str | None = None
    quote: str = ""
    verified: bool = False


class TraceStep(BaseModel):
    step: int
    action: str
    args: dict[str, Any] = Field(default_factory=dict)
    reason: str = ""
    summary: str = ""
    pages: list[int] = Field(default_factory=list)
    latency_ms: int = 0


class ToolResult(BaseModel):
    tool: str
    ok: bool
    summary: str
    data: dict[str, Any] = Field(default_factory=dict)
    pages: list[int] = Field(default_factory=list)


class PlanAction(BaseModel):
    """A single decision made by the planner."""

    action: Literal[
        "list_sections",
        "read_section",
        "read_pages",
        "search_pages",
        "find_tables",
        "read_table",
        "answer",
    ]
    args: dict[str, Any] = Field(default_factory=dict)
    reason: str = ""


class FinalAnswer(BaseModel):
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    sufficient: bool = True
    missing: list[str] = Field(default_factory=list)


class AskResult(BaseModel):
    question: str
    doc_id: str
    answer: str
    citations: list[Citation]
    trace: list[TraceStep]
    status: Literal["answered", "insufficient", "max_steps", "error"]
    steps: int


class ResearchTask(BaseModel):
    doc_id: str
    sub_question: str
    reason: str = ""


class ResearchPlan(BaseModel):
    tasks: list[ResearchTask] = Field(default_factory=list)
    strategy: str = ""


class DocResearchResult(BaseModel):
    doc_id: str
    sub_question: str
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    status: str = "answered"
    steps: int = 0
    trace: list[TraceStep] = Field(default_factory=list)


class MultiDocAnswer(BaseModel):
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    sufficient: bool = True
    missing: list[str] = Field(default_factory=list)


class MultiDocResult(BaseModel):
    question: str
    plan: ResearchPlan
    documents: list[DocResearchResult]
    answer: str
    citations: list[Citation]
    trace: list[TraceStep]
    status: Literal["answered", "insufficient", "error"]
    steps: int
