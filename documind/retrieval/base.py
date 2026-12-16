from __future__ import annotations

from abc import ABC, abstractmethod

from ..schema import Chunk, RetrievedChunk


class Retriever(ABC):
    name: str = "base"

    def __init__(self, chunks: list[Chunk]):
        self.chunks = chunks

    @abstractmethod
    def retrieve(self, query: str, k: int = 5) -> list[RetrievedChunk]:
        """Top-k chunks for the query, best first, with rank starting at 1."""

    def confidence(self, results: list[RetrievedChunk]) -> float | None:
        """A calibrated-ish relevance score for the abstention gate, or None if this retriever has none."""
        return None
