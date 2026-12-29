"""Command line entry points for ingestion, questions, and the API."""

from __future__ import annotations

import json
from pathlib import Path

import typer

from ledgerlens.agent.graph import LedgerLensAgent
from ledgerlens.agent.multi_doc import MultiDocAgent
from ledgerlens.config import get_settings
from ledgerlens.index.store import DocumentStore
from ledgerlens.ingest.pdf import ingest_pdf

app = typer.Typer(help="LedgerLens: agentic search over long financial documents.")


@app.command()
def ingest(
    pdf: Path = typer.Argument(..., exists=True, help="Annual report PDF"),
    doc_id: str = typer.Option(..., "--doc-id", help="Stable document id"),
    tables: str = typer.Option("mineru", "--tables", help="表格解析器: mineru / pymupdf"),
    tier: str = typer.Option("flash", "--tier", help="MinerU 档位: flash / basic / standard"),
) -> None:
    settings = get_settings()
    tree = ingest_pdf(
        pdf,
        doc_id=doc_id,
        output_root=settings.index_dir,
        tables_source=tables,
        mineru_tier=tier,
    )
    typer.echo(
        f"indexed {tree.meta.doc_id}: {tree.meta.pages} pages, "
        f"{tree.meta.toc_nodes} sections, {tree.meta.tables} tables ({tables}/{tier})"
    )


@app.command()
def ask(
    question: str = typer.Argument(..., help="Business question"),
    doc_id: str = typer.Option("catl_2023", "--doc-id"),
    max_steps: int = typer.Option(8, "--max-steps"),
    as_json: bool = typer.Option(False, "--json", help="Print full JSON"),
) -> None:
    settings = get_settings()
    store = DocumentStore(settings.index_dir)
    agent = LedgerLensAgent(store, doc_id, max_steps=max_steps)
    result = agent.ask(question, max_steps=max_steps)
    if as_json:
        typer.echo(result.model_dump_json(indent=2))
        return
    typer.echo(result.answer)
    typer.echo("")
    typer.echo(f"status={result.status} steps={result.steps}")
    for citation in result.citations:
        typer.echo(
            f"- p.{citation.page} {citation.section_title or ''} "
            f"{'✓' if citation.verified else '?'} {citation.quote[:80]}"
        )
    typer.echo("")
    for step in result.trace:
        typer.echo(f"{step.step}. {step.action} {step.args} -> {step.summary[:120]}")


@app.command("ask-multi")
def ask_multi(
    question: str = typer.Argument(..., help="Cross-document question"),
    max_steps: int = typer.Option(8, "--max-steps"),
    as_json: bool = typer.Option(False, "--json"),
) -> None:
    settings = get_settings()
    store = DocumentStore(settings.index_dir)
    agent = MultiDocAgent(store, max_steps=max_steps)
    result = agent.ask(question)
    if as_json:
        typer.echo(result.model_dump_json(indent=2))
        return
    typer.echo(result.answer)
    typer.echo("")
    typer.echo(f"status={result.status} steps={result.steps} docs={len(result.documents)}")
    for citation in result.citations:
        typer.echo(
            f"- [{citation.doc_id}] p.{citation.page} "
            f"{citation.section_title or ''} {citation.quote[:80]}"
        )
    typer.echo("")
    for step in result.trace:
        typer.echo(f"{step.step}. {step.action} -> {step.summary[:120]}")


@app.command()
def info(doc_id: str = typer.Option("catl_2023", "--doc-id")) -> None:
    settings = get_settings()
    store = DocumentStore(settings.index_dir)
    tree, _, tables = store.load(doc_id)
    typer.echo(json.dumps(tree.meta.model_dump(), ensure_ascii=False, indent=2))
    typer.echo(f"roots: {len(tree.roots)}, tables loaded: {len(tables)}")


@app.command()
def serve(
    host: str = typer.Option("0.0.0.0", "--host"),
    port: int = typer.Option(8000, "--port"),
    reload: bool = typer.Option(False, "--reload"),
) -> None:
    import uvicorn

    uvicorn.run("ledgerlens.api.app:app", host=host, port=port, reload=reload)


if __name__ == "__main__":
    app()
