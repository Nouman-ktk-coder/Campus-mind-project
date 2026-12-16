"""Embedding retrieval: sentence-transformers vectors in a FAISS inner-product index (cosine on unit vectors).

The index is cached in data/index/<model>/ and rebuilt automatically when chunks.jsonl changes.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path

import faiss
import numpy as np

from ..embeddings import Encoder
from ..schema import Chunk, RetrievedChunk
from .base import Retriever


def model_slug(model_name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "__", model_name)


def chunks_fingerprint(chunks: list[Chunk]) -> str:
    h = hashlib.sha256()
    for c in chunks:
        h.update(c.chunk_id.encode())
        h.update(c.search_text.encode())
    return h.hexdigest()


class DenseRetriever(Retriever):
    name = "dense"

    def __init__(self, chunks: list[Chunk], encoder: Encoder, index_dir: Path | None = None, log=print):
        super().__init__(chunks)
        self.encoder = encoder
        self.embeddings, self.index = self._load_or_build(index_dir, log)

    # ---------------------------------------------------------------- index persistence
    def _load_or_build(self, index_dir: Path | None, log) -> tuple[np.ndarray, faiss.Index]:
        fp = chunks_fingerprint(self.chunks)
        folder = index_dir / model_slug(self.encoder.name) if index_dir else None
        if folder and (folder / "meta.json").exists():
            meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
            if meta.get("fingerprint") == fp and meta.get("model") == self.encoder.name:
                emb = np.load(folder / "embeddings.npy")
                # serialize/deserialize through numpy bytes: faiss.read_index can fail on some Windows paths
                index = faiss.deserialize_index(np.load(folder / "index.faiss.npy"))
                return emb, index

        started = time.perf_counter()
        log(f"  embedding {len(self.chunks)} chunks with {self.encoder.name} ...")
        emb = self.encoder.encode_passages([c.search_text for c in self.chunks], show_progress=len(self.chunks) > 200)
        emb = np.ascontiguousarray(emb, dtype="float32")
        index = faiss.IndexFlatIP(emb.shape[1])  # exact search; a university corpus is small enough
        if len(emb):
            index.add(emb)
        log(f"  dense index built: {index.ntotal} vectors, dim {emb.shape[1] if len(emb) else 0} "
            f"({time.perf_counter() - started:.1f}s)")
        if folder:
            folder.mkdir(parents=True, exist_ok=True)
            np.save(folder / "embeddings.npy", emb)
            np.save(folder / "index.faiss.npy", faiss.serialize_index(index))
            (folder / "meta.json").write_text(
                json.dumps(
                    {
                        "model": self.encoder.name,
                        "dim": int(emb.shape[1]) if len(emb) else 0,
                        "vectors": int(index.ntotal),
                        "fingerprint": fp,
                        "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
        return emb, index

    # ---------------------------------------------------------------- search
    def query_vector(self, query: str) -> np.ndarray:
        return np.ascontiguousarray(self.encoder.encode_queries([query]), dtype="float32")

    def similarities(self, query_vec: np.ndarray, indices: list[int]) -> list[float]:
        return [float(self.embeddings[i] @ query_vec[0]) for i in indices]

    def search(self, query_vec: np.ndarray, k: int) -> tuple[np.ndarray, np.ndarray]:
        k = min(k, self.index.ntotal)
        if k == 0:
            return np.zeros(0), np.zeros(0, dtype=int)
        scores, ids = self.index.search(query_vec, k)
        return scores[0], ids[0]

    def retrieve(self, query: str, k: int = 5) -> list[RetrievedChunk]:
        scores, ids = self.search(self.query_vector(query), k)
        return [
            RetrievedChunk(chunk=self.chunks[i], rank=r, score=float(s), scores={"dense": float(s)})
            for r, (s, i) in enumerate(zip(scores, ids), start=1)
            if i >= 0
        ]

    def confidence(self, results: list[RetrievedChunk]) -> float | None:
        return max((r.scores.get("dense", -1.0) for r in results), default=None)
