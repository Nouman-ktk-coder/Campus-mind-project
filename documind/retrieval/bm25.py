"""Keyword baseline: Okapi BM25 over stemmed, stopword-filtered tokens (rank_bm25)."""
from __future__ import annotations

import numpy as np
from rank_bm25 import BM25Okapi

from ..schema import Chunk, RetrievedChunk
from ..text import tokenize
from .base import Retriever


class BM25Retriever(Retriever):
    name = "bm25"

    def __init__(self, chunks: list[Chunk], k1: float = 1.5, b: float = 0.75):
        super().__init__(chunks)
        corpus = [tokenize(c.search_text) or ["_empty_"] for c in chunks]
        self.bm25 = BM25Okapi(corpus, k1=k1, b=b)

    def scores(self, query: str) -> np.ndarray:
        q = tokenize(query)
        if not q:
            return np.zeros(len(self.chunks))
        return np.asarray(self.bm25.get_scores(q), dtype="float64")

    def term_contributions(self, query: str, idx: int) -> dict[str, float]:
        """How much each query term added to chunk idx's score (the BM25 formula, term by term)."""
        bm = self.bm25
        tf = bm.doc_freqs[idx]
        dl = bm.doc_len[idx]
        out: dict[str, float] = {}
        for term in dict.fromkeys(tokenize(query)):
            f = tf.get(term, 0)
            if not f:
                continue
            idf = bm.idf.get(term, 0.0)
            out[term] = float(idf * f * (bm.k1 + 1) / (f + bm.k1 * (1 - bm.b + bm.b * dl / bm.avgdl)))
        return dict(sorted(out.items(), key=lambda kv: -kv[1]))

    def retrieve(self, query: str, k: int = 5) -> list[RetrievedChunk]:
        s = self.scores(query)
        if not s.any():
            return []
        order = np.argsort(-s, kind="stable")[:k]
        return [
            RetrievedChunk(
                chunk=self.chunks[i],
                rank=r,
                score=float(s[i]),
                scores={"bm25": float(s[i])},
                matched_terms=self.term_contributions(query, int(i)),
            )
            for r, i in enumerate(order, start=1)
            if s[i] > 0
        ]
