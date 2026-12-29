"""MinerU adapter: turn a PDF into markdown, then into structured tables.

Why a second parser?  Because the two questions are different:

* "原文这一页到底写了什么？" — the PDF text layer answers it exactly, and a
  quote must match it character by character.
* "这张表的表头、列、合计行是什么？" — a layout model answers it, because a
  text layer only gives you cells in reading order, with merged headers torn
  into fragments.

So MinerU owns table structure, and the text layer owns verbatim text.  The
page anchors (`page`) are shared, which is what keeps the two views aligned.

MinerU emits both markdown pipe tables and HTML `<table>` blocks in the same
document.  Tables it cannot recover are degraded into
`<details><summary>image content</summary>` blocks; those are skipped here and
counted, instead of being silently guessed into columns.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from html.parser import HTMLParser
from pathlib import Path

from ledgerlens.models import TableBlock

_PAGE_MARKER = re.compile(r"<!--\s*page\s+(\d+)\s+of\s+(\d+)\s*-->")
_SEPARATOR = re.compile(r"^:?-{2,}:?$")
_IMAGE_BLOCK = re.compile(r"^!\[.*?\]\(.*?\)\s*$")
_HTML_TABLE = re.compile(r"<table>.*?</table>", re.S)
_DETAILS = re.compile(r"<details>.*?</details>", re.S)
_WS = re.compile(r"[ \t\u3000]+")


class MinerUError(RuntimeError):
    """Raised when the MinerU CLI is missing or the parse fails."""


def _normalise(text: str) -> str:
    return _WS.sub(" ", text.replace("\xa0", " ")).strip()


def _find_cli() -> str:
    """Locate the `mineru` executable, honouring the venv it is installed in."""

    found = shutil.which("mineru")
    if found:
        return found
    for candidate in (Path("/tmp/mvenv/bin/mineru"), Path.home() / ".local/bin/mineru"):
        if candidate.exists():
            return str(candidate)
    raise MinerUError(
        "找不到 mineru 命令。先执行 `pip install mineru`，或用 MINERU_BIN 指定解释器路径。"
    )


def _server_running(cli: str) -> bool:
    result = subprocess.run([cli, "server", "status"], capture_output=True, text=True)
    # The CLI exits 0 even when the service is down; the message is the signal.
    return result.returncode == 0 and "未在运行" not in (result.stdout + result.stderr)


def _ensure_server(cli: str, wait_seconds: int = 60) -> None:
    """Start the local MinerU service if it is not already up.

    `mineru parse` talks to a local service, so a cold environment fails with
    "本地 mineru 服务未运行".  The service also takes a moment to bind, hence
    the poll instead of a single start call.
    """

    if _server_running(cli):
        return
    subprocess.run([cli, "server", "start"], capture_output=True, text=True)
    deadline = time.monotonic() + wait_seconds
    while time.monotonic() < deadline:
        if _server_running(cli):
            return
        time.sleep(1.0)
    raise MinerUError(f"MinerU 本地服务在 {wait_seconds}s 内没有就绪，检查 `mineru server status`。")


def run_mineru(
    pdf_path: str | Path,
    output_path: str | Path,
    *,
    tier: str = "flash",
    pages: str = "all",
    timeout: int = 1800,
) -> str:
    """Parse one PDF with MinerU and return the markdown text.

    The CLI writes a single markdown file when `-o` points at a file path.
    """

    cli = os.environ.get("MINERU_BIN") or _find_cli()
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    _ensure_server(cli)
    command = [
        cli,
        "parse",
        str(pdf_path),
        "--tier",
        tier,
        "--pages",
        pages,
        "--format",
        "markdown",
        "--wait",
        str(timeout),
        "-o",
        str(output_path),
    ]
    completed = subprocess.run(
        command, capture_output=True, text=True, timeout=timeout + 60
    )
    if not output_path.exists():
        raise MinerUError(
            f"MinerU 解析失败（tier={tier}）：{(completed.stderr or completed.stdout)[-800:]}"
        )
    return output_path.read_text(encoding="utf-8")


def split_pages(markdown: str) -> dict[int, str]:
    """Split MinerU markdown on its `<!-- page N of M -->` markers."""

    parts = _PAGE_MARKER.split(markdown)
    pages: dict[int, str] = {}
    for index in range(1, len(parts), 3):
        pages[int(parts[index])] = parts[index + 2]
    return pages


class _HTMLTableParser(HTMLParser):
    """Collect rows from a MinerU `<table>` block, expanding colspan.

    Expanding `colspan` matters: section rows such as "公司研发人员情况" span the
    whole table, and without expansion every later row would look misaligned.
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[list[str]] = []
        self._row: list[str] = []
        self._cell: list[str] | None = None
        self._span = 1

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th"):
            self._cell = []
            self._span = max(1, int(dict(attrs).get("colspan") or 1))
        elif tag == "br" and self._cell is not None:
            self._cell.append(" ")

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th") and self._cell is not None:
            self._row.append(_normalise("".join(self._cell)))
            self._row.extend([""] * (self._span - 1))
            self._cell = None
        elif tag == "tr":
            if any(cell for cell in self._row):
                self.rows.append(self._row)


def _parse_html_table(block: str) -> list[list[str]]:
    parser = _HTMLTableParser()
    parser.feed(block)
    parser.close()
    return parser.rows


def _split_pipe(line: str) -> list[str]:
    body = line.strip()
    if body.startswith("|"):
        body = body[1:]
    if body.endswith("|"):
        body = body[:-1]
    return [_normalise(cell.replace("\\|", "|")) for cell in body.split("|")]


_HTML_TOKEN = re.compile(r"^__HTML_TABLE_(\d+)__$")
_REPORT_TITLE = re.compile(r"年度报告全文|适用\s*□|不适用")


def _make_table(
    rows: list[list[str]], page: int, number: int, caption: str
) -> TableBlock | None:
    clean = [
        row
        for row in rows
        if any(cell for cell in row) and not all(_SEPARATOR.match(c) for c in row if c)
    ]
    if len(clean) < 2 or max(len(row) for row in clean) < 2:
        return None
    return TableBlock(
        id=f"t{page:03d}_{number}",
        page=page,
        index=number,
        caption=caption,
        header=clean[0],
        rows=clean[1:61],
    )


def _caption(recent: list[str]) -> str:
    """Prefer the nearest heading, else the nearest plain text line.

    A table's own title is usually the section heading above it.  When there is
    none, the nearest text line is the best available label.
    """

    for line in reversed(recent[-8:]):
        if line.startswith("#"):
            return line.lstrip("#").strip()[:120]
    for line in reversed(recent[-4:]):
        if not _REPORT_TITLE.search(line):
            return line[:120]
    return ""


def _parse_page(page: int, text: str) -> list[TableBlock]:
    """Turn one page's MinerU markdown into tables, in reading order."""

    # Park `<table>` blocks behind a one-line token so a single pass over the
    # remaining lines can keep both table kinds in reading order.
    html_blocks: list[list[list[str]]] = []

    def _stash(match: re.Match[str]) -> str:
        html_blocks.append(_parse_html_table(match.group(0)))
        return f"\n__HTML_TABLE_{len(html_blocks) - 1}__\n"

    stripped = _DETAILS.sub("\n", _HTML_TABLE.sub(_stash, text))

    page_tables: list[TableBlock] = []
    recent: list[str] = []
    pending: list[list[str]] = []
    pending_caption = ""

    def _emit(rows: list[list[str]], caption: str) -> None:
        table = _make_table(rows, page, len(page_tables) + 1, caption)
        if table:
            page_tables.append(table)

    for line in stripped.splitlines():
        stripped_line = line.strip()
        token = _HTML_TOKEN.match(stripped_line)
        if token:
            if pending:
                _emit(pending, pending_caption)
                pending = []
            _emit(html_blocks[int(token.group(1))], _caption(recent))
            continue
        if stripped_line.startswith("|") and stripped_line.endswith("|"):
            if not pending:
                pending_caption = _caption(recent)
            pending.append(_split_pipe(stripped_line))
            continue
        if pending:
            _emit(pending, pending_caption)
            pending = []
        if (
            stripped_line
            and not _IMAGE_BLOCK.match(stripped_line)
            and not stripped_line.startswith("<")
        ):
            recent.append(stripped_line)
    if pending:
        _emit(pending, pending_caption)

    return page_tables


def extract_tables(markdown: str) -> tuple[list[TableBlock], int]:
    """Return `(tables, degraded)` from MinerU markdown.

    `degraded` counts the `<details>` blocks MinerU could not rebuild as a
    table.  Reporting it keeps the loss visible instead of hiding it.
    """

    tables: list[TableBlock] = []
    degraded = 0
    for page, text in sorted(split_pages(markdown).items()):
        degraded += len(_DETAILS.findall(text))
        tables.extend(_parse_page(page, text))
    return tables, degraded


def extract_tables_from_pdf(
    pdf_path: str | Path,
    output_path: str | Path,
    *,
    tier: str = "flash",
    pages: str = "all",
) -> tuple[list[TableBlock], int]:
    """Run MinerU on a PDF and return its tables and degraded-block count.

    The markdown itself is kept next to the index, so the raw parse can be
    inspected later without paying for the parse again.
    """

    markdown = run_mineru(pdf_path, output_path, tier=tier, pages=pages)
    return extract_tables(markdown)
