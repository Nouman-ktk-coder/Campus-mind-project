"""Text encoders for dense retrieval.

`SentenceTransformerEncoder` is the real one. `HashingEncoder` (EMBED_MODEL=hashing) is a dependency-free
stand-in used by the test-suite and for smoke runs on machines that cannot download a model. It is lexical,
not semantic, so never report results produced with it.
"""
from __future__ import annotations

import hashlib
import re
from typing import Protocol

import numpy as np

from .text import tokenize


class Encoder(Protocol):
    name: str
    dim: int

    def encode_queries(self, texts: list[str]) -> np.ndarray: ...

    def encode_passages(self, texts: list[str], show_progress: bool = False) -> np.ndarray: ...


def _instruction_prefixes(model_name: str) -> tuple[str, str]:
    """Some retrieval models were trained with prefixes and lose accuracy without them."""
    n = model_name.lower()
    if "e5" in n.split("/")[-1]:
        return "query: ", "passage: "
    if "bge" in n and "m3" not in n:
        return "Represent this sentence for searching relevant passages: ", ""
    if "nomic-embed" in n:
        return "search_query: ", "search_document: "
    return "", ""


class SentenceTransformerEncoder:
    def __init__(self, model_name: str, batch_size: int = 32, device: str | None = None):
        from sentence_transformers import SentenceTransformer  # heavy import, keep it lazy

        self.name = model_name
        self.model = SentenceTransformer(model_name, device=device)
        self.dim = int(self.model.get_sentence_embedding_dimension())
        self.max_seq_length = int(getattr(self.model, "max_seq_length", 0) or 0)
        self.batch_size = batch_size
        self.query_prefix, self.passage_prefix = _instruction_prefixes(model_name)

    def _encode(self, texts: list[str], show_progress: bool = False) -> np.ndarray:
        vecs = self.model.encode(
            texts,
            batch_size=self.batch_size,
            normalize_embeddings=True,  # unit vectors: inner product == cosine similarity
            convert_to_numpy=True,
            show_progress_bar=show_progress,
        )
        return np.asarray(vecs, dtype="float32")

    def encode_queries(self, texts: list[str]) -> np.ndarray:
        return self._encode([self.query_prefix + t for t in texts])

    def encode_passages(self, texts: list[str], show_progress: bool = False) -> np.ndarray:
        return self._encode([self.passage_prefix + t for t in texts], show_progress)


class HashingEncoder:
    """Feature-hashed bag of stemmed words + character trigrams, L2-normalised. Test/smoke use only."""

    def __init__(self, dim: int = 768):
        self.name = "hashing"
        self.dim = dim
        self.max_seq_length = 0

    def _vec(self, text: str) -> np.ndarray:
        v = np.zeros(self.dim, dtype="float32")
        feats = tokenize(text)
        low = re.sub(r"\s+", " ", text.lower())
        feats += [low[i : i + 3] for i in range(0, max(0, len(low) - 2), 2)]
        for f in feats:
            h = int.from_bytes(hashlib.md5(f.encode()).digest()[:8], "little")
            v[h % self.dim] += 1.0 if (h >> 63) & 1 else -1.0
        n = np.linalg.norm(v)
        return v / n if n else v

    def encode_queries(self, texts: list[str]) -> np.ndarray:
        return np.vstack([self._vec(t) for t in texts]) if texts else np.zeros((0, self.dim), "float32")

    def encode_passages(self, texts: list[str], show_progress: bool = False) -> np.ndarray:
        return self.encode_queries(texts)


_CACHE: dict[str, Encoder] = {}


def get_encoder(model_name: str) -> Encoder:
    if model_name not in _CACHE:
        _CACHE[model_name] = HashingEncoder() if model_name == "hashing" else SentenceTransformerEncoder(model_name)
    return _CACHE[model_name]
