"""Small, deterministic index used by unit tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ledgerlens.models import DocumentMeta, DocumentTree, SectionNode, TableBlock


@pytest.fixture()
def demo_index(tmp_path: Path) -> Path:
    root = tmp_path / "index"
    directory = root / "demo"
    directory.mkdir(parents=True)

    nodes = {
        "s001": SectionNode(
            id="s001",
            title="第一节 公司概况",
            level=1,
            page_start=1,
            page_end=2,
        ),
        "s002": SectionNode(
            id="s002",
            title="第二节 财务数据",
            level=1,
            page_start=3,
            page_end=4,
        ),
        "s003": SectionNode(
            id="s003",
            title="第三节 附注",
            level=1,
            page_start=5,
            page_end=6,
        ),
    }
    tree = DocumentTree(
        meta=DocumentMeta(
            doc_id="demo",
            title="Demo Annual Report",
            source="demo.pdf",
            pages=6,
            toc_nodes=3,
            tables=1,
        ),
        nodes=nodes,
        roots=["s001", "s002", "s003"],
        page_section={1: "s001", 2: "s001", 3: "s002", 4: "s002", 5: "s003", 6: "s003"},
    )
    pages = {
        "1": "公司简介 本公司主要从事电池制造。",
        "2": "公司注册地址为示例市。",
        "3": "营业收入 40,091,704.49 万元，同比增长 22.01%。",
        "4": "财务费用 -492,769.74 万元。",
        "5": "应收账款账面余额 6,606,545.66 万元。",
        "6": "坏账准备余额 204,492.32 万元。",
    }
    tables = [
        TableBlock(
            id="t003_1",
            page=3,
            index=1,
            caption="营业收入整体情况",
            header=["项目", "2023年", "2022年", "同比"],
            rows=[["营业收入", "40,091,704.49", "32,859,398.75", "22.01%"]],
        )
    ]

    (directory / "tree.json").write_text(
        json.dumps(tree.model_dump(), ensure_ascii=False), encoding="utf-8"
    )
    (directory / "pages.json").write_text(
        json.dumps(pages, ensure_ascii=False), encoding="utf-8"
    )
    (directory / "tables.json").write_text(
        json.dumps([table.model_dump() for table in tables], ensure_ascii=False),
        encoding="utf-8",
    )
    return root
