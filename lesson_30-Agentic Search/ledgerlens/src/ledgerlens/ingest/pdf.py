"""PDF ingestion: turn a long annual report into a navigable section tree.

The parser keeps three things that a chunk-based RAG pipeline usually throws
away: the table of contents, page anchors, and tables.  Those three artifacts
are what make "locate then read" possible.

Two parsers, two jobs:

* the PDF text layer (PyMuPDF) gives verbatim page text and the printed TOC —
  page numbers and quotes must match the original exactly;
* MinerU gives table structure — a text layer returns cells in reading order,
  which tears merged headers apart and loses the 合计 row.

`tables_source` picks the table parser.  MinerU is the default; the PyMuPDF
`find_tables` path stays available as a baseline for comparison.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Iterable

import fitz

from ledgerlens.ingest.mineru import extract_tables_from_pdf
from ledgerlens.models import DocumentMeta, DocumentTree, SectionNode, TableBlock

_WHITESPACE = re.compile(r"[ \t\u3000]+")
_PAGE_NUMBER = re.compile(r"^\d{1,4}$")


def _normalise_line(line: str) -> str:
    return _WHITESPACE.sub(" ", line).strip()


def _clean_pages(raw_pages: list[str]) -> list[str]:
    """Remove repeated headers/footers and standalone page numbers.

    Annual reports repeat the company name and report title on almost every
    page.  If those lines survive, every section looks similar and both search
    and summaries get noisy.
    """

    split_pages = [[_normalise_line(line) for line in text.splitlines()] for text in raw_pages]
    edge_counter: Counter[str] = Counter()
    for lines in split_pages:
        for line in lines[:3] + lines[-3:]:
            if line and len(line) <= 80:
                edge_counter[line] += 1

    threshold = max(3, int(len(raw_pages) * 0.35))
    boilerplate = {line for line, count in edge_counter.items() if count >= threshold}

    cleaned: list[str] = []
    for lines in split_pages:
        kept = [
            line
            for line in lines
            if line and line not in boilerplate and not _PAGE_NUMBER.match(line)
        ]
        cleaned.append(re.sub(r"\s+", " ", " ".join(kept)).strip())
    return cleaned


def _build_toc_nodes(
    toc: list[list], total_pages: int, pages: list[str]
) -> tuple[dict[str, SectionNode], list[str]]:
    entries = [
        (int(level), str(title).strip(), int(page))
        for level, title, page in toc
        if str(title).strip() and int(page) >= 1
    ]
    nodes: dict[str, SectionNode] = {}
    roots: list[str] = []
    stack: list[tuple[int, str]] = []

    for index, (level, title, page) in enumerate(entries):
        node_id = f"s{index + 1:03d}"
        while stack and stack[-1][0] >= level:
            stack.pop()
        parent_id = stack[-1][1] if stack else None

        next_page = total_pages + 1
        for next_level, _, next_start in entries[index + 1 :]:
            if next_level <= level:
                next_page = next_start
                break
        page_end = max(page, min(total_pages, next_page - 1))

        summary = pages[page - 1][:160] if 0 < page <= total_pages else ""
        node = SectionNode(
            id=node_id,
            title=title,
            level=level,
            page_start=page,
            page_end=page_end,
            parent_id=parent_id,
            summary=summary,
        )
        nodes[node_id] = node
        if parent_id:
            nodes[parent_id].children.append(node_id)
        else:
            roots.append(node_id)
        stack.append((level, node_id))

    return nodes, roots


def _page_to_section(nodes: dict[str, SectionNode], total_pages: int) -> dict[int, str]:
    mapping: dict[int, str] = {}
    for page in range(1, total_pages + 1):
        candidates = [
            node
            for node in nodes.values()
            if node.page_start <= page <= node.page_end
        ]
        if candidates:
            best = max(candidates, key=lambda node: (node.level, node.page_start))
            mapping[page] = best.id
    return mapping


def _table_caption(page: fitz.Page, bbox: tuple[float, float, float, float]) -> str:
    x0, y0, x1, _ = bbox
    clip = fitz.Rect(x0, max(0, y0 - 42), x1, max(0, y0 - 2))
    caption = _normalise_line(page.get_textbox(clip))
    return caption[:120]


def _extract_tables(doc: fitz.Document) -> list[TableBlock]:
    tables: list[TableBlock] = []
    for page_index in range(doc.page_count):
        page = doc[page_index]
        try:
            found = page.find_tables()
        except Exception:
            continue
        for table_index, table in enumerate(found.tables):
            try:
                rows = table.extract()
            except Exception:
                continue
            rows = [
                [_normalise_line(str(cell or "")) for cell in row]
                for row in rows
                if row and any(str(cell or "").strip() for cell in row)
            ]
            if len(rows) < 2 or max(len(row) for row in rows) < 2:
                continue
            header = rows[0]
            body = rows[1:61]
            tables.append(
                TableBlock(
                    id=f"t{page_index + 1:03d}_{table_index + 1}",
                    page=page_index + 1,
                    index=table_index + 1,
                    caption=_table_caption(page, table.bbox),
                    header=header,
                    rows=body,
                )
            )
    return tables


def ingest_pdf(
    pdf_path: str | Path,
    doc_id: str,
    output_root: str | Path,
    tables_source: str = "mineru",
    mineru_tier: str = "flash",
) -> DocumentTree:
    """Parse a PDF and persist the tree, page texts, and tables."""

    pdf_path = Path(pdf_path)
    output_dir = Path(output_root) / doc_id
    output_dir.mkdir(parents=True, exist_ok=True)

    doc = fitz.open(pdf_path)
    raw_pages = [doc[i].get_text("text") for i in range(doc.page_count)]
    pages = _clean_pages(raw_pages)
    nodes, roots = _build_toc_nodes(doc.get_toc(simple=True), doc.page_count, pages)

    if tables_source == "mineru":
        degraded_markdown = output_dir / f"mineru-{mineru_tier}.md"
        tables, degraded = extract_tables_from_pdf(
            pdf_path, degraded_markdown, tier=mineru_tier
        )
        if degraded:
            print(f"[mineru] {doc_id}: {degraded} 个表格块降级为纯文本")
    elif tables_source == "pymupdf":
        tables = _extract_tables(doc)
    else:
        raise ValueError(f"unknown tables_source: {tables_source}")

    inferred_title = next((page[:80] for page in pages if page), pdf_path.stem)
    meta = DocumentMeta(
        doc_id=doc_id,
        title=doc.metadata.get("title") or inferred_title,
        source=str(pdf_path),
        pages=doc.page_count,
        toc_nodes=len(nodes),
        tables=len(tables),
    )
    tree = DocumentTree(
        meta=meta,
        nodes=nodes,
        roots=roots,
        page_section=_page_to_section(nodes, doc.page_count),
    )

    (output_dir / "tree.json").write_text(
        json.dumps(tree.model_dump(), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (output_dir / "pages.json").write_text(
        json.dumps({str(i + 1): text for i, text in enumerate(pages)}, ensure_ascii=False),
        encoding="utf-8",
    )
    (output_dir / "tables.json").write_text(
        json.dumps([table.model_dump() for table in tables], ensure_ascii=False),
        encoding="utf-8",
    )
    doc.close()
    return tree


def iter_section_text(
    tree: DocumentTree, pages: dict[int, str], node_id: str
) -> Iterable[tuple[int, str]]:
    node = tree.nodes[node_id]
    for page in range(node.page_start, node.page_end + 1):
        text = pages.get(page, "")
        if text:
            yield page, text
