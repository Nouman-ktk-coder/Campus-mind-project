"""LLM-as-judge for answer correctness against the gold answer.

Known biases (documented in docs/LIMITATIONS.md): the judge is a Gemini model judging Gemini answers, and judges
can favour longer answers. Mitigations: a strict rubric, the judge sees the gold answer (reference-based, not
open-ended), temperature 0, and `eval` also reports token-F1, which uses no model at all. Spot-check verdicts
by hand (generation_per_question.csv has the judge's reason for every row).
"""
from __future__ import annotations

import json
from typing import Protocol

from ..llm import LLM
from ..text import strip_citations

JUDGE_SYSTEM = """You grade answers to students' questions about university policies against a reference answer written by a person who checked the documents.

Verdicts:
- "correct": the answer states the key facts of the reference (numbers, conditions, deadlines) and contradicts nothing in it. Extra details that do not contradict the reference are fine. Wording may differ.
- "partially_correct": some key facts are right but at least one is missing, vague, or the answer hedges between options.
- "incorrect": a key fact is wrong or contradicts the reference, or the answer does not answer the question.

Judge only factual agreement with the reference, not style or length. Reply with JSON only: {"verdict": "...", "reason": "<one short sentence>"}"""


class Judge(Protocol):
    def grade(self, question: str, reference: str, answer: str) -> tuple[str, str]: ...


class LLMJudge:
    def __init__(self, llm: LLM):
        self.llm = llm

    def grade(self, question: str, reference: str, answer: str) -> tuple[str, str]:
        prompt = f"Question: {question}\n\nReference answer: {reference}\n\nAnswer to grade: {strip_citations(answer)}"
        resp = self.llm.generate(JUDGE_SYSTEM, prompt, temperature=0.0, json_mode=True)
        try:
            text = resp.text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
            data = json.loads(text)
            verdict = str(data.get("verdict", "")).strip().lower().replace(" ", "_")
            if verdict not in {"correct", "partially_correct", "incorrect"}:
                verdict = "invalid"
            return verdict, str(data.get("reason", ""))[:300]
        except (json.JSONDecodeError, AttributeError):
            return "invalid", f"unparseable judge output: {resp.text[:120]}"
