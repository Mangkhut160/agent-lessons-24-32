"""向量编码：Demo / 生产都用真实句向量模型；hash 仅单测加速。"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Iterable, Protocol

import numpy as np

from chatbi.config import EMBEDDING_CONFIG

_TOKEN_RE = re.compile(r"[\u4e00-\u9fff]|[a-zA-Z0-9_]+")
_EMBEDDER = None


def tokenize(text: str) -> list[str]:
    text = (text or "").lower()
    chars = _TOKEN_RE.findall(text)
    tokens = list(chars)
    for i in range(len(chars) - 1):
        if len(chars[i]) == 1 and len(chars[i + 1]) == 1:
            tokens.append(chars[i] + chars[i + 1])
    return tokens or [text.lower()]


def _stable_bucket(token: str, dim: int) -> int:
    digest = hashlib.md5(token.encode("utf-8")).hexdigest()
    return int(digest, 16) % dim


class Embedder(Protocol):
    dim: int

    def embed_one(self, text: str) -> np.ndarray: ...
    def embed(self, texts: Iterable[str]) -> np.ndarray: ...


class HashingEmbedder:
    """仅用于 pytest 加速。Demo 与完整部署不得走这条路径。"""

    def __init__(self, dim: int | None = None):
        self.dim = dim or EMBEDDING_CONFIG["hash_dim"]

    def embed_one(self, text: str) -> np.ndarray:
        vec = np.zeros(self.dim, dtype=np.float32)
        tokens = tokenize(text)
        for tok in tokens:
            vec[_stable_bucket(tok, self.dim)] += 1.0
        nrm = float(np.linalg.norm(vec))
        if nrm > 0:
            vec /= nrm
        return vec

    def embed(self, texts: Iterable[str]) -> np.ndarray:
        return np.vstack([self.embed_one(t) for t in texts])


def resolve_embedding_model() -> str:
    """优先本地目录（与原 chatbi-application 相同），否则回退 HuggingFace Hub 模型名。"""
    local = EMBEDDING_CONFIG.get("model_path") or ""
    if local and Path(local).exists():
        return local
    hub = EMBEDDING_CONFIG.get("hub_model") or "BAAI/bge-large-zh-v1.5"
    return hub


class HuggingFaceEmbedder:
    """真实句向量：本地 bge-large-zh，或 Hub 上的 BAAI/bge-large-zh-v1.5。"""

    def __init__(self, model_path: str | None = None, device: str | None = None):
        from sentence_transformers import SentenceTransformer

        self.model_path = model_path or resolve_embedding_model()
        self.device = device or EMBEDDING_CONFIG["device"]
        try:
            self._model = SentenceTransformer(self.model_path, device=self.device)
        except Exception as exc:
            raise RuntimeError(
                "无法加载真实 Embedding 模型。"
                f"当前路径/名称: {self.model_path}\n"
                "请设置 CHATBI_EMBEDDING_MODEL 指向本地 bge-large-zh 目录，"
                "或保证可以下载 BAAI/bge-large-zh-v1.5。"
            ) from exc
        self.dim = int(self._model.get_sentence_embedding_dimension())

    def embed_one(self, text: str) -> np.ndarray:
        vec = self._model.encode(
            [text or ""],
            normalize_embeddings=True,
            convert_to_numpy=True,
        )[0]
        return np.asarray(vec, dtype=np.float32)

    def embed(self, texts: Iterable[str]) -> np.ndarray:
        arr = self._model.encode(
            list(texts),
            normalize_embeddings=True,
            convert_to_numpy=True,
        )
        return np.asarray(arr, dtype=np.float32)


def get_embedder():
    """进程内单例。默认真实模型；仅 CHATBI_EMBEDDING=hash 时用哈希。"""
    global _EMBEDDER
    if _EMBEDDER is not None:
        return _EMBEDDER
    backend = (EMBEDDING_CONFIG.get("backend") or "huggingface").lower()
    if backend == "hash":
        _EMBEDDER = HashingEmbedder()
    else:
        _EMBEDDER = HuggingFaceEmbedder()
    return _EMBEDDER


def reset_embedder() -> None:
    global _EMBEDDER
    _EMBEDDER = None
