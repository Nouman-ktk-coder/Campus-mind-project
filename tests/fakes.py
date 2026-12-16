"""A deterministic stand-in for Gemini so the whole pipeline can be tested offline."""
from __future__ import annotations

import json
import re

from documind.eval.draft_gold import ANSWERABLE_SYSTEM, CHECK_SYSTEM, UNANSWERABLE_SYSTEM
from documind.eval.judge import JUDGE_SYSTEM
from documind.llm import LLMResponse
from documind.prompts import CLOSED_BOOK_SYSTEM, RAG_SYSTEM
from documind.text import split_sentences, token_f1

OFF_TOPIC = ("parking", "scholarship", "canteen", "visa")


class FakeLLM:
    models = ["fake-model"]

    def __init__(self):
        self.calls = 0

    def generate(self, system, prompt, *, temperature=None, json_mode=False):
        self.calls += 1
        return LLMResponse(text=self._text(system, prompt), model="fake-model", prompt_tokens=len(prompt) // 4, output_tokens=20)

    def _text(self, system, prompt):
        if system == RAG_SYSTEM:
            q = prompt.rsplit("Question:", 1)[-1].lower()
            if any(w in q for w in OFF_TOPIC):
                return "NOT_FOUND: the sources cover attendance, grading, fees and course assessment."
            first = re.search(r"\[1\] \([^)]*\)\n(.+)", prompt)
            sent = split_sentences(first.group(1))[0] if first else "Unknown."
            return f"{sent.rstrip('.')} [1]."
        if system == CLOSED_BOOK_SYSTEM:
            return "NOT_FOUND: I do not know this university's rules."
        if system == JUDGE_SYSTEM:
            ref = re.search(r"Reference answer: (.*)\n\nAnswer to grade: (.*)", prompt, re.S)
            f1 = token_f1(ref.group(2), ref.group(1)) if ref else 0
            verdict = "correct" if f1 > 0.4 else "partially_correct" if f1 > 0.15 else "incorrect"
            return json.dumps({"verdict": verdict, "reason": f"f1={f1:.2f}"})
        if system == ANSWERABLE_SYSTEM:
            passage = prompt.split("Passage:\n", 1)[1]
            sent = split_sentences(passage)[0]
            return json.dumps({"question": f"What is the rule: {sent[:40]}?", "answer": sent,
                               "evidence": " ".join(sent.split()[:12]), "category": "test"})
        if system == UNANSWERABLE_SYSTEM:
            return json.dumps({"questions": [{"question": "Where can I park my car on campus?", "category": "parking"},
                                             {"question": "Is there a visa support office?", "category": "visa"}]})
        if system == CHECK_SYSTEM:
            return json.dumps({"answered": False, "reason": "not covered"})
        return prompt.strip()  # paraphrase: echo
