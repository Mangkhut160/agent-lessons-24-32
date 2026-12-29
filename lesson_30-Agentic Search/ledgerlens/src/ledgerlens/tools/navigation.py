"""Navigation tools exposed to the agent.

Every tool returns a compact summary plus structured data.  The summary is what
the planner reads; the structured part is what the final answer and the trace
can cite.
"""

from __future__ import annotations

import re
import time
from typing import Any, Callable

from ledgerlens.index.search import BM25, make_snippet
from ledgerlens.index.store import DocumentStore
from ledgerlens.models import Citation, SectionNode, TableBlock, ToolResult

_WS = re.compile(r"\s+")
_NUMERIC_CELL = re.compile(r"^[\s\d,.\-%()（）]+$")


def _normalise(text: str) -> str:
    return _WS.sub("", text).lower()


def _header_is_data(header: list[str]) -> bool:
    """MinerU 有时把合并表头读成数据行，用数值占比判断。"""

    filled = [cell for cell in header if cell and cell.strip()]
    if len(filled) < 3:
        return False
    numeric = sum(1 for cell in filled if _NUMERIC_CELL.match(cell.strip()))
    return numeric / len(filled) >= 0.6


class NavigationTools:
    def __init__(self, store: DocumentStore, doc_id: str) -> None:
        self.store = store
        self.doc_id = doc_id
        self.tree, self.pages, self.tables = store.load(doc_id)
        self._bm25 = BM25([self.pages.get(page, "") for page in range(1, self.tree.meta.pages + 1)])

    # ------------------------------------------------------------------ helpers
    def _node(self, section_id: str) -> SectionNode:
        if section_id not in self.tree.nodes:
            raise KeyError(f"unknown section: {section_id}")
        return self.tree.nodes[section_id]

    def _section_title(self, page: int) -> tuple[str | None, str | None]:
        section_id = self.tree.page_section.get(page)
        if not section_id:
            return None, None
        return section_id, self.tree.nodes[section_id].title

    def _format_tree(self, node_ids: list[str], depth: int, current: int = 1) -> list[str]:
        lines: list[str] = []
        for node_id in node_ids:
            node = self._node(node_id)
            lines.append(
                f"{'  ' * (current - 1)}- [{node.id}] {node.title} "
                f"(p.{node.page_start}-{node.page_end})"
            )
            if current < depth and node.children:
                lines.extend(self._format_tree(node.children, depth, current + 1))
        return lines

    # -------------------------------------------------------------------- tools
    def list_sections(self, parent_id: str | None = None, depth: int = 2) -> ToolResult:
        depth = max(1, min(int(depth), 4))
        if parent_id:
            node_ids = self._node(parent_id).children
        else:
            node_ids = self.tree.roots
        lines = self._format_tree(node_ids, depth)
        text = "\n".join(lines)
        if len(text) > 5000:
            text = text[:5000] + "\n..."
        return ToolResult(
            tool="list_sections",
            ok=True,
            summary=text,
            data={"parent_id": parent_id, "depth": depth, "sections": len(lines)},
        )

    def read_section(self, section_id: str, max_chars: int = 5000) -> ToolResult:
        node = self._node(section_id)
        chunks: list[str] = []
        used = 0
        for page in range(node.page_start, node.page_end + 1):
            text = self.pages.get(page, "")
            if not text:
                continue
            piece = f"[p.{page}] {text}"
            if used + len(piece) > max_chars:
                remain = max_chars - used
                if remain > 80:
                    chunks.append(piece[:remain] + "...")
                break
            chunks.append(piece)
            used += len(piece)
        return ToolResult(
            tool="read_section",
            ok=True,
            summary=f"《{node.title}》 p.{node.page_start}-{node.page_end}\n" + "\n".join(chunks),
            data={
                "section_id": node.id,
                "title": node.title,
                "page_start": node.page_start,
                "page_end": node.page_end,
            },
            pages=list(range(node.page_start, node.page_end + 1)),
        )

    def read_pages(self, pages: str | list[int], max_chars: int = 5000) -> ToolResult:
        page_numbers: list[int] = []
        if isinstance(pages, str):
            for part in pages.split(","):
                part = part.strip()
                if "-" in part:
                    start, end = part.split("-", 1)
                    page_numbers.extend(range(int(start), int(end) + 1))
                elif part:
                    page_numbers.append(int(part))
        else:
            page_numbers = [int(page) for page in pages]

        chunks: list[str] = []
        used = 0
        valid: list[int] = []
        for page in page_numbers:
            text = self.pages.get(page, "")
            if not text:
                continue
            valid.append(page)
            piece = f"[p.{page}] {text}"
            if used + len(piece) > max_chars:
                remain = max_chars - used
                if remain > 80:
                    chunks.append(piece[:remain] + "...")
                break
            chunks.append(piece)
            used += len(piece)
        return ToolResult(
            tool="read_pages",
            ok=True,
            summary="\n".join(chunks) or "没有取到正文，检查页码是否在文档范围内。",
            data={"pages": valid},
            pages=valid,
        )

    def search_pages(self, query: str, top_k: int = 5) -> ToolResult:
        top_k = max(1, min(int(top_k), 10))
        hits = self._bm25.search(query, top_k=top_k)
        lines: list[str] = []
        pages: list[int] = []
        for index, score in hits:
            page = index + 1
            pages.append(page)
            lines.append(
                f"[p.{page}] score={score:.2f} {make_snippet(self.pages.get(page, ''), query)}"
            )
        return ToolResult(
            tool="search_pages",
            ok=bool(hits),
            summary="\n".join(lines) or "没有命中，换一个关键词或先用 list_sections 看目录。",
            data={"query": query, "hits": [{"page": index + 1, "score": round(score, 3)} for index, score in hits]},
            pages=pages,
        )

    def find_tables(self, query: str = "", top_k: int = 5) -> ToolResult:
        top_k = max(1, min(int(top_k), 10))
        query_tokens = set(self._bm25_tokens(query)) if query else set()
        scored: list[tuple[float, TableBlock]] = []
        for table in self.tables:
            text = " ".join([table.caption, *table.header, *[cell for row in table.rows[:3] for cell in row]])
            if not query:
                score = 1.0
            else:
                tokens = set(self._bm25_tokens(text))
                score = len(query_tokens & tokens) / max(1, len(query_tokens))
            if score > 0:
                scored.append((score, table))
        scored.sort(key=lambda item: (item[0], -item[1].page), reverse=True)
        selected = scored[:top_k]
        lines = [
            f"- [{table.id}] p.{table.page} {table.caption or '未识别表题'} | "
            f"表头：{' / '.join(table.header[:6])}"
            for _, table in selected
        ]
        return ToolResult(
            tool="find_tables",
            ok=bool(selected),
            summary="\n".join(lines) or "没有找到匹配的表格，换关键词或直接按页码读表。",
            data={
                "query": query,
                "tables": [
                    {
                        "id": table.id,
                        "page": table.page,
                        "caption": table.caption,
                        "header": table.header,
                    }
                    for _, table in selected
                ],
            },
            pages=[table.page for _, table in selected],
        )

    def read_table(self, table_id: str | None = None, page: int | None = None, index: int | None = None) -> ToolResult:
        table: TableBlock | None = None
        if table_id:
            table = next((item for item in self.tables if item.id == table_id), None)
        elif page is not None:
            candidates = [item for item in self.tables if item.page == int(page)]
            if index is not None:
                candidates = [item for item in candidates if item.index == int(index)]
            table = candidates[0] if candidates else None
        if not table:
            return ToolResult(
                tool="read_table",
                ok=False,
                summary="没有找到这张表，先用 find_tables 确认 table_id 或页码。",
            )

        header = " | ".join(table.header)
        separator = " | ".join("---" for _ in table.header)
        body = [" | ".join(row[: len(table.header)]) for row in table.rows[:30]]
        suspect = _header_is_data(table.header)
        lines = [f"表：{table.caption or table.id}（p.{table.page}）", header, separator, *body]
        if suspect:
            lines.append("注意：表头未还原，上面第一行是数据行；列名不可用，按列读取前先用 read_pages 回读原文。")
        return ToolResult(
            tool="read_table",
            ok=True,
            summary="\n".join(lines),
            data={
                "table_id": table.id,
                "page": table.page,
                "caption": table.caption,
                "header": table.header,
                "header_suspect": suspect,
                "rows": len(table.rows),
            },
            pages=[table.page],
        )

    def suggest_quote(self, page: int, query: str, max_len: int = 160) -> str:
        """Pick a short, query-relevant sentence from a page.

        Models often return only a page number.  The product should still show
        the sentence that supports the answer, so we choose the sentence with
        the best keyword overlap and a number/percent when available.
        """

        text = self.pages.get(int(page), "")
        if not text:
            return ""
        sentences = [item.strip() for item in re.split(r"[。；\n]", text) if item.strip()]
        query_tokens = set(self._bm25_tokens(query))
        best = ""
        best_score = -1.0
        for sentence in sentences:
            tokens = set(self._bm25_tokens(sentence))
            score = len(query_tokens & tokens) / max(1, len(query_tokens))
            if re.search(r"\d", sentence):
                score += 0.15
            if len(sentence) < 12:
                score -= 0.1
            if score > best_score:
                best, best_score = sentence, score
        if not best:
            return ""
        return self._best_window(best, query_tokens, max_len)

    def _best_window(self, sentence: str, query_tokens: set[str], max_len: int) -> str:
        """Center a long table row on the query terms instead of its first cell.

        PyMuPDF often joins a whole page of table cells into one long line, so
        taking the sentence prefix can return an unrelated sponsor or header.
        """

        if len(sentence) <= max_len:
            return sentence
        positions: list[int] = []
        for token in sorted(query_tokens, key=len, reverse=True):
            if len(token) < 2:
                continue
            for match in re.finditer(re.escape(token), sentence):
                positions.append(match.start())
        candidates = [0]
        candidates.extend(max(0, position - 30) for position in positions)
        best_window = sentence[:max_len]
        best_score = -1.0
        for start in candidates:
            window = sentence[start : start + max_len]
            overlap = len(query_tokens & set(self._bm25_tokens(window)))
            score = overlap / max(1, len(query_tokens))
            if re.search(r"\d", window):
                score += 0.15
            if score > best_score:
                best_window, best_score = window, score
        return best_window

    def cite(self, page: int, quote: str = "") -> ToolResult:
        page = int(page)
        text = self.pages.get(page, "")
        section_id, section_title = self._section_title(page)
        verified = bool(quote) and _normalise(quote)[:80] in _normalise(text)
        citation = Citation(
            doc_id=self.doc_id,
            page=page,
            section_id=section_id,
            section_title=section_title,
            quote=quote[:200],
            verified=verified,
        )
        return ToolResult(
            tool="cite",
            ok=bool(text),
            summary=(
                f"p.{page} / {section_title or '未定位章节'} / "
                f"{'引用已验证' if verified else '引用未逐字命中，仅保留页码'}"
            ),
            data=citation.model_dump(),
            pages=[page],
        )

    @staticmethod
    def _bm25_tokens(text: str) -> list[str]:
        from ledgerlens.index.search import tokenize

        return tokenize(text)

    def run(self, action: str, args: dict[str, Any]) -> ToolResult:
        started = time.perf_counter()
        handlers: dict[str, Callable[..., ToolResult]] = {
            "list_sections": self.list_sections,
            "read_section": self.read_section,
            "read_pages": self.read_pages,
            "search_pages": self.search_pages,
            "find_tables": self.find_tables,
            "read_table": self.read_table,
            "cite": self.cite,
        }
        if action not in handlers:
            return ToolResult(
                tool=action,
                ok=False,
                summary=f"未知工具：{action}",
            )
        try:
            result = handlers[action](**args)
        except Exception as exc:  # tool errors should be observable, not crash the graph
            result = ToolResult(
                tool=action,
                ok=False,
                summary=f"工具执行失败：{type(exc).__name__}: {exc}",
            )
        result.data.setdefault("latency_ms", int((time.perf_counter() - started) * 1000))
        return result


TOOL_CATALOG = """可用工具：
1. list_sections(parent_id?, depth=2)
   看目录树；不确定从哪开始时先调用它。
2. read_section(section_id, max_chars=5000)
   读一个章节的正文，返回 [p.X] 页码标记。
3. read_pages(pages="10-12,15", max_chars=5000)
   读指定页；适合已知页码或需要跨页核对。
4. search_pages(query, top_k=5)
   页内关键词检索；用于找术语、指标、客户名、项目名。
5. find_tables(query="", top_k=5)
   找表格；财务数字优先找表，不要只读叙述。
6. read_table(table_id?, page?, index?)
   读一张表的表头和前 30 行。
7. cite(page, quote)
   校验引用；最终答案中的每条证据都应能回到页码。
"""
