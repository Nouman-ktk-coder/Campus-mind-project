"""Hybrid retrieval: Reciprocal Rank Fusion of BM25 and dense rankings (Cormack et al., 2009).

RRF(d) = sum over retrievers of 1 / (k + rank(d)). It needs no score normalisation, which matters because BM25
scores are unbounded while cosine similarities lie in [-1, 1].
"""
from __future__ import annotations

import numpy as np

from ..schema import RetrievedChunk
from .base import Retriever
from .bm25 import BM25Retriever
from .dense import DenseRetriever


class HybridRetriever(Retriever):
    name = "hybrid"

    def __init__(self, bm25: BM25Retriever, dense: DenseRetriever, rrf_k: int = 60, candidates: int = 50):
        super().__init__(bm25.chunks)
        self.bm25, self.dense = bm25, dense
        self.rrf_k, self.candidates = rrf_k, candidates

    def retrieve(self, query: str, k: int = 5) -> list[RetrievedChunk]:
        bm25_scores = self.bm25.scores(query)
        bm25_order = [int(i) for i in np.argsort(-bm25_scores, kind="stable")[: self.candidates] if bm25_scores[i] > 0]
        qv = self.dense.query_vector(query)
        _, dense_ids = self.dense.search(qv, self.candidates)
        dense_order = [int(i) for i in dense_ids if i >= 0]

        fused: dict[int, float] = {}
        for order in (bm25_order, dense_order):
            for rank, idx in enumerate(order, start=1):
                fused[idx] = fused.get(idx, 0.0) + 1.0 / (self.rrf_k + rank)
        best = sorted(fused, key=lambda i: -fused[i])[:k]
        cos = self.dense.similarities(qv, best)
        bm25_rank = {idx: r for r, idx in enumerate(bm25_order, start=1)}
        dense_rank = {idx: r for r, idx in enumerate(dense_order, start=1)}
        out = []
        for r, (idx, c) in enumerate(zip(best, cos), start=1):
            scores = {"rrf": fused[idx], "bm25": float(bm25_scores[idx]), "dense": c}
            if idx in bm25_rank:
                scores["bm25_rank"] = bm25_rank[idx]
            if idx in dense_rank:
                scores["dense_rank"] = dense_rank[idx]
            out.append(
                RetrievedChunk(
                    chunk=self.chunks[idx],
                    rank=r,
                    score=fused[idx],
                    scores=scores,
                    matched_terms=self.bm25.term_contributions(query, idx),
                )
            )
        return out

    def confidence(self, results: list[RetrievedChunk]) -> float | None:
        return max((r.scores.get("dense", -1.0) for r in results), default=None)
