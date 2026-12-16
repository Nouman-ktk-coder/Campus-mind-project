"""Drafts a gold set from YOUR corpus with the LLM, for a person to review before it is used.

- Answerable questions: one per sampled chunk, spread across documents. Each draft keeps a verbatim evidence quote
  that is checked against the chunk; drafts whose quote is not in the passage are dropped.
- Unanswerable questions: realistic student questions on topics the corpus does not seem to cover. Each is checked
  against the top hybrid results by the LLM and dropped if those passages do answer it.

Bias warning: questions written from a passage tend to reuse its words, which favours keyword search (BM25).
The prompt asks for student phrasing; when you review, reword questions that copy the document's terms.
Output: eval/gold_draft.csv with reviewed=no. It never overwrites eval/gold.csv.
"""
from __future__ import annotations

import json
import random
from collections import defaultdict

from ..engine import Engine
from ..llm import LLM
from ..schema import Chunk
from ..text import evidence_found

ANSWERABLE_SYSTEM = """You write evaluation questions for a university policy and course-document assistant.
Given one passage from a university document, write ONE question a real student might ask whose answer is stated in the passage.

Requirements:
- Phrase it the way a student would ask a friend or the help desk: everyday words, not the document's exact terms or headings. Avoid copying distinctive phrases from the passage.
- The answer must be a specific fact from the passage (a number, deadline, condition, requirement, procedure), answerable without other context.
- Do not ask about the document itself ("what does section 3 say").
- Skip passages that are tables of contents, signatures, addresses or boilerplate: then return {"skip": true}.

Reply with JSON only:
{"question": "...", "answer": "<short correct answer, one or two sentences>", "evidence": "<verbatim quote of at most 30 words from the passage that contains the answer>", "category": "<one or two words, e.g. attendance, exams, grading, fees, admission, conduct, course-assessment, deadlines>"}"""

UNANSWERABLE_SYSTEM = """You write evaluation questions for a university policy and course-document assistant.
You get the titles and section headings of the documents the assistant can read. Write questions that a real student at this university might plausibly ask, on topics close to these documents, but whose answers are NOT in them (for example a topic missing from the headings, or a detail a handbook would not usually contain).
Mix easy cases (clearly different topic) with hard ones (same topic, a detail that is not there). Use everyday student phrasing.
Reply with JSON only: {"questions": [{"question": "...", "category": "..."}]}"""

CHECK_SYSTEM = """Decide whether the passages answer the question. Partial or implied answers count as answered. Reply with JSON only: {"answered": true|false, "reason": "<short>"}"""


def _json(text: str) -> dict:
    t = text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        return {}


def _sample_chunks(chunks: list[Chunk], n: int, seed: int) -> list[Chunk]:
    """Round-robin over documents so a 200-page handbook does not crowd out the course outlines."""
    rng = random.Random(seed)
    by_doc: dict[str, list[Chunk]] = defaultdict(list)
    for c in chunks:
        if len(c.text) >= 150:
            by_doc[c.doc_id].append(c)
    for lst in by_doc.values():
        rng.shuffle(lst)
    out: list[Chunk] = []
    while len(out) < n and any(by_doc.values()):
        for doc in sorted(by_doc):
            if by_doc[doc] and len(out) < n:
                out.append(by_doc[doc].pop())
    return out


def draft_gold(engine: Engine, llm: LLM, n_answerable: int = 40, n_unanswerable: int = 15, seed: int = 7, log=print) -> list[dict]:
    rows: list[dict] = []
    # ask for ~40% more than needed: some passages are skipped, some quotes fail the check
    for c in _sample_chunks(engine.chunks, int(n_answerable * 1.4) + 2, seed):
        if sum(r["answerable"] == "yes" for r in rows) >= n_answerable:
            break
        data = _json(llm.generate(ANSWERABLE_SYSTEM, f"Document: {c.citation_label}\n\nPassage:\n{c.text}", temperature=0.4,
                                  json_mode=True).text)
        if not data or data.get("skip") or not data.get("question"):
            continue
        ev = str(data.get("evidence", "")).strip()
        if not ev or not evidence_found(ev, c.text):
            log(f"  dropped (evidence not verbatim): {data.get('question')}")
            continue
        rows.append({
            "question": data["question"].strip(), "answerable": "yes", "gold_answer": str(data.get("answer", "")).strip(),
            "gold_doc": c.doc_id, "gold_pages": "" if c.page_start is None else (
                str(c.page_start) if c.page_end in (None, c.page_start) else f"{c.page_start}-{c.page_end}"),
            "evidence": ev, "category": str(data.get("category", "")).strip().lower(), "reviewed": "no",
            "notes": f"drafted from {c.chunk_id}",
        })
    log(f"  {len(rows)} answerable drafts")

    headings = sorted({f"{c.doc_title} > {c.section}" for c in engine.chunks if c.section})[:250]
    titles = sorted({c.doc_title for c in engine.chunks})
    prompt = ("Documents:\n" + "\n".join(f"- {t}" for t in titles) + "\n\nSection headings:\n" +
              "\n".join(f"- {h}" for h in headings) + f"\n\nWrite {int(n_unanswerable * 1.6) + 2} questions.")
    cands = _json(llm.generate(UNANSWERABLE_SYSTEM, prompt, temperature=0.7, json_mode=True).text).get("questions", [])
    kept = 0
    for cand in cands:
        if kept >= n_unanswerable:
            break
        q = str(cand.get("question", "")).strip()
        if not q:
            continue
        hits = engine.hybrid.retrieve(q, 5)
        passages = "\n\n".join(f"[{i}] {h.chunk.text}" for i, h in enumerate(hits, start=1))
        verdict = _json(llm.generate(CHECK_SYSTEM, f"Question: {q}\n\nPassages:\n{passages}", temperature=0.0, json_mode=True).text)
        if verdict.get("answered", True):
            log(f"  dropped (corpus seems to answer it): {q}")
            continue
        rows.append({"question": q, "answerable": "no", "gold_answer": "", "gold_doc": "", "gold_pages": "", "evidence": "",
                     "category": str(cand.get("category", "")).strip().lower(), "reviewed": "no",
                     "notes": "unanswerable: check that no document covers it"})
        kept += 1
    log(f"  {kept} unanswerable drafts")
    for i, r in enumerate(rows, start=1):
        r["id"] = f"q{i:03d}"
    return rows
