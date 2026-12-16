"""Turning the model's [n] markers into verifiable links to passages, and checking each sentence's support."""
from __future__ import annotations

import re

from .schema import Citation, RetrievedChunk, SentenceSupport
from .text import content_words, split_sentences

_GROUP_RE = re.compile(r"\[\s*(\d+(?:\s*[,;]\s*\d+)*)\s*\]")


def cited_numbers(text: str) -> list[int]:
    """All [n] numbers in order of first appearance. Handles [1][3], [1, 3] and [1; 3]."""
    out: list[int] = []
    for group in _GROUP_RE.findall(text):
        for n in re.split(r"\s*[,;]\s*", group):
            if n and int(n) not in out:
                out.append(int(n))
    return out


def resolve_citations(text: str, results: list[RetrievedChunk]) -> list[Citation]:
    return [
        Citation(number=n, chunk=results[n - 1].chunk if 1 <= n <= len(results) else None)
        for n in cited_numbers(text)
    ]


def sentence_support(text: str, results: list[RetrievedChunk], weak_below: float = 0.5) -> list[SentenceSupport]:
    """Heuristic explainability check: for each sentence, the share of its content words that appear in the
    passages it cites. Low overlap does not prove a sentence is wrong (paraphrase), it flags it for a look."""
    out: list[SentenceSupport] = []
    for sent in split_sentences(text):
        nums = cited_numbers(sent)
        words = content_words(sent)
        if not nums:
            verdict = "uncited" if len(words) >= 4 else "n/a"
            out.append(SentenceSupport(sent, [], 0.0, verdict))
            continue
        cited_words: set[str] = set()
        for n in nums:
            if 1 <= n <= len(results):
                cited_words |= content_words(results[n - 1].chunk.text)
        support = len(words & cited_words) / len(words) if words else 1.0
        out.append(SentenceSupport(sent, nums, round(support, 3), "supported" if support >= weak_below else "weak"))
    return out
