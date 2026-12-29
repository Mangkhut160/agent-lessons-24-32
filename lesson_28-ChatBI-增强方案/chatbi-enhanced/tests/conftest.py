import os

os.environ["CHATBI_LLM_MODE"] = "mock"
os.environ["CHATBI_DB_DIALECT"] = "sqlite"
os.environ["CHATBI_EMBEDDING"] = "hash"
os.environ["CHATBI_VECTOR_BACKEND"] = "memory"

import pytest

from chatbi.scripts.seed_sqlite import seed_sqlite
from chatbi.sandbox.database import Database
from chatbi.retrieval.retriever import KnowledgeIndex
from chatbi.retrieval.embedder import reset_embedder
from chatbi.pipeline import ChatBIEngine, reset_engine

reset_embedder()


@pytest.fixture()
def db_path(tmp_path):
    path = tmp_path / "ecommerce.db"
    seed_sqlite(str(path))
    return str(path)


@pytest.fixture()
def db(db_path):
    return Database({"dialect": "sqlite", "sqlite_path": db_path})


@pytest.fixture()
def engine(db):
    reset_engine()
    reset_embedder()
    index = KnowledgeIndex()
    index.build()
    eng = ChatBIEngine(db=db, index=index, load_db_values=True)
    yield eng
    reset_engine()
