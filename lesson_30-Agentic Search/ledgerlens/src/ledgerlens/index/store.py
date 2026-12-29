"""Load and query the persisted document index."""

from __future__ import annotations

import json
from pathlib import Path

from ledgerlens.models import DocumentTree, TableBlock


class DocumentStore:
    def __init__(self, index_root: str | Path = "data/index") -> None:
        self.index_root = Path(index_root)
        self._cache: dict[str, tuple[DocumentTree, dict[int, str], list[TableBlock]]] = {}

    def load(
        self, doc_id: str
    ) -> tuple[DocumentTree, dict[int, str], list[TableBlock]]:
        if doc_id in self._cache:
            return self._cache[doc_id]

        directory = self.index_root / doc_id
        if not directory.exists():
            raise FileNotFoundError(f"index not found: {directory}")

        tree = DocumentTree.model_validate(
            json.loads((directory / "tree.json").read_text(encoding="utf-8"))
        )
        pages = {
            int(page): text
            for page, text in json.loads(
                (directory / "pages.json").read_text(encoding="utf-8")
            ).items()
        }
        tables = [
            TableBlock.model_validate(item)
            for item in json.loads(
                (directory / "tables.json").read_text(encoding="utf-8")
            )
        ]
        self._cache[doc_id] = (tree, pages, tables)
        return tree, pages, tables

    def list_documents(self) -> list[dict]:
        documents = []
        if not self.index_root.exists():
            return documents
        for directory in sorted(self.index_root.iterdir()):
            tree_file = directory / "tree.json"
            if tree_file.exists():
                tree = DocumentTree.model_validate(
                    json.loads(tree_file.read_text(encoding="utf-8"))
                )
                documents.append(tree.meta.model_dump())
        return documents
