"""The question -> retrieve -> (abstain?) -> generate -> cite pipeline."""
from __future__ import annotations

import re
import time

from .citations import resolve_citations, sentence_support
from .config import Settings
from .llm import LLM, LLMUnavailable
from .prompts import (
    CLOSED_BOOK_SYSTEM,
    NOT_FOUND_PREFIX,
    RAG_SYSTEM,
    build_closed_book_prompt,
    build_rag_prompt,
)
from .retrieval.base import Retriever
from .schema import Answer

ABSTAIN_MESSAGE = "I couldn't find this in the university documents I have."

# Models sometimes ignore the NOT_FOUND: format; catch the usual phrasings when no citation was given.
_SOFT_ABSTAIN_RE = re.compile(
    r"\b(couldn'?t|could not|cannot|can'?t|unable to)\s+find\b|\b(do|does)\s+not\s+(contain|mention|provide|include|specify|cover)\b"
    r"|\bno information\b|\bnot (mentioned|covered|specified|stated)\b",
    re.I,
)


def detect_abstention(text: str) -> tuple[bool, str]:
    """(abstained, text to show). Abstention = the NOT_FOUND: marker, or a short uncited 'not found' reply."""
    stripped = text.strip()
    if stripped.upper().startswith(NOT_FOUND_PREFIX):
        note = stripped[len(NOT_FOUND_PREFIX):].strip()
        return True, f"{ABSTAIN_MESSAGE} {note}".strip()
    first = re.split(r"(?<=[.!?])\s", stripped, maxsplit=1)[0]
    if "[" not in stripped and _SOFT_ABSTAIN_RE.search(first):
        return True, stripped
    return False, stripped


class RAGPipeline:
    def __init__(self, retrievers: dict[str, Retriever], llm: LLM | None, settings: Settings):
        self.retrievers = retrievers
        self.llm = llm
        self.settings = settings

    def answer(
        self,
        question: str,
        retriever: str = "dense",
        k: int | None = None,
        min_score: float | None = None,
        use_gate: bool = True,
    ) -> Answer:
        k = k or self.settings.top_k
        min_score = self.settings.min_dense_score if min_score is None else min_score
        started = time.perf_counter()

        if retriever == "none":  # closed-book baseline: the LLM alone, no documents
            return self._closed_book(question, started)

        r = self.retrievers[retriever]
        results = r.retrieve(question, k)
        conf = r.confidence(results)
        base = dict(question=question, retriever=retriever, retrieved=results, confidence=conf)

        if not results or (use_gate and conf is not None and conf < min_score):
            return Answer(
                text=ABSTAIN_MESSAGE, abstained=True, abstain_reason="low_retrieval_score", citations=[],
                latency_ms=int((time.perf_counter() - started) * 1000), **base,
            )
        if self.llm is None:
            return Answer(
                text="", abstained=False, abstain_reason="no_llm", citations=[],
                latency_ms=int((time.perf_counter() - started) * 1000), **base,
            )

        resp = self.llm.generate(RAG_SYSTEM, build_rag_prompt(question, results))
        abstained, text = detect_abstention(resp.text)
        citations = [] if abstained else resolve_citations(text, results)
        return Answer(
            text=text,
            abstained=abstained,
            abstain_reason="model_not_found" if abstained else "",
            citations=citations,
            sentence_support=[] if abstained else sentence_support(text, results),
            model=resp.model,
            latency_ms=int((time.perf_counter() - started) * 1000),
            prompt_tokens=resp.prompt_tokens,
            output_tokens=resp.output_tokens,
            **base,
        )

    def _closed_book(self, question: str, started: float) -> Answer:
        if self.llm is None:
            raise LLMUnavailable("closed-book baseline needs GEMINI_API_KEY")
        resp = self.llm.generate(CLOSED_BOOK_SYSTEM, build_closed_book_prompt(question))
        abstained, text = detect_abstention(resp.text)
        return Answer(
            question=question, retriever="none", text=text, abstained=abstained,
            abstain_reason="model_not_found" if abstained else "", retrieved=[], citations=[],
            model=resp.model, latency_ms=int((time.perf_counter() - started) * 1000),
            prompt_tokens=resp.prompt_tokens, output_tokens=resp.output_tokens,
        )
