"""Plain data types shared by ingestion, retrieval, generation and evaluation."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class Chunk:
    chunk_id: str  # "<doc_id>::0007"
    doc_id: str  # file path relative to data/raw, with forward slashes (stable across machines)
    doc_title: str
    source_path: str  # absolute path at ingestion time (used to render the page in the UI)
    page_start: int | None  # 1-based; None for formats without pages (DOCX, MD, TXT)
    page_end: int | None
    section: str  # nearest heading above the chunk ("" if none was detected)
    text: str  # what the student sees as the cited passage
    search_text: str  # what BM25 and the embedding model see: title + section + text

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Chunk":
        return cls(**{k: d.get(k) for k in cls.__dataclass_fields__})

    @property
    def page_label(self) -> str:
        if self.page_start is None:
            return ""
        if self.page_end and self.page_end != self.page_start:
            return f"pp. {self.page_start}-{self.page_end}"
        return f"p. {self.page_start}"

    @property
    def citation_label(self) -> str:
        parts = [self.doc_title]
        if self.page_label:
            parts.append(self.page_label)
        if self.section:
            parts.append(f"section \"{self.section}\"")
        return ", ".join(parts)

    def pages(self) -> set[int]:
        if self.page_start is None:
            return set()
        return set(range(self.page_start, (self.page_end or self.page_start) + 1))


@dataclass
class RetrievedChunk:
    chunk: Chunk
    rank: int  # 1-based
    score: float  # the score the retriever ranked by
    scores: dict[str, float] = field(default_factory=dict)  # e.g. {"bm25": 7.1, "dense": 0.62, "rrf": 0.03}
    matched_terms: dict[str, float] = field(default_factory=dict)  # BM25 term -> contribution (explainability)


@dataclass
class Citation:
    number: int  # the [n] the model wrote
    chunk: Chunk | None  # None when n does not match any source (an invalid citation)


@dataclass
class SentenceSupport:
    sentence: str
    citations: list[int]
    support: float  # 0..1 share of the sentence's content words found in its cited passages
    verdict: str  # "supported", "weak", "uncited"


@dataclass
class Answer:
    question: str
    retriever: str
    text: str  # answer shown to the student (citation markers kept)
    abstained: bool
    abstain_reason: str  # "" | "low_retrieval_score" | "model_not_found" | "no_llm"
    retrieved: list[RetrievedChunk]
    citations: list[Citation]
    sentence_support: list[SentenceSupport] = field(default_factory=list)
    confidence: float | None = None  # retrieval confidence used by the gate (max cosine), if any
    model: str = ""
    latency_ms: int = 0
    prompt_tokens: int = 0
    output_tokens: int = 0

    @property
    def cited_chunks(self) -> list[Chunk]:
        seen: dict[str, Chunk] = {}
        for c in self.citations:
            if c.chunk is not None:
                seen.setdefault(c.chunk.chunk_id, c.chunk)
        return list(seen.values())

    @property
    def invalid_citations(self) -> list[int]:
        return sorted({c.number for c in self.citations if c.chunk is None})
