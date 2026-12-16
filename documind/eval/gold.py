"""The gold set: questions with the expected answer and where in the documents the evidence is.

CSV columns (UTF-8, one row per question):
  id            unique id, e.g. q001
  question      what a student would type
  answerable    yes / no  (no = the documents do not answer it; the correct behaviour is to abstain)
  gold_answer   the correct short answer (empty for unanswerable)
  gold_doc      file name of the source document, relative to data/raw (e.g. handbooks/ug_handbook_2025.pdf)
  gold_pages    page numbers with the evidence: "12", "12;13" or "12-14" (empty for DOCX/MD/TXT)
  evidence      a short verbatim quote (<= 30 words) from the passage that answers it; several quotes: a || b
  category      free label for slicing results: attendance, exams, fees, grading, course-outline ...
  reviewed      yes once a person has checked the row (drafted rows start as "no")
  notes         anything else
"""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from ..schema import Chunk
from ..text import evidence_found

COLUMNS = ["id", "question", "answerable", "gold_answer", "gold_doc", "gold_pages", "evidence", "category", "reviewed", "notes"]


def _truthy(v: str) -> bool:
    return str(v).strip().lower() in {"yes", "y", "true", "1"}


def _parse_pages(v: str) -> set[int]:
    pages: set[int] = set()
    for part in str(v or "").replace(",", ";").split(";"):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            pages.update(range(int(a), int(b) + 1))
        else:
            pages.add(int(part))
    return pages


@dataclass
class GoldItem:
    id: str
    question: str
    answerable: bool
    gold_answer: str = ""
    gold_doc: str = ""
    gold_pages: set[int] = field(default_factory=set)
    evidence: list[str] = field(default_factory=list)
    category: str = ""
    reviewed: bool = False
    notes: str = ""

    # -------------------------------------------------------------- relevance of a retrieved chunk
    def doc_matches(self, chunk: Chunk) -> bool:
        if not self.gold_doc:
            return True
        g = self.gold_doc.replace("\\", "/").strip().lower()
        d = chunk.doc_id.lower()
        return d == g or PurePosixPath(d).name == PurePosixPath(g).name

    def is_relevant(self, chunk: Chunk) -> bool:
        if not self.answerable or not self.doc_matches(chunk):
            return False
        if self.evidence:
            return any(evidence_found(e, chunk.text) for e in self.evidence)
        if self.gold_pages:
            return bool(chunk.pages() & self.gold_pages)
        return bool(self.gold_doc)  # document-level relevance only (weakest; add evidence quotes)

    def units(self) -> list[str]:
        """Evidence units for Recall@k: each quote, else each page, else the document."""
        if self.evidence:
            return [f"ev:{i}" for i in range(len(self.evidence))]
        if self.gold_pages:
            return [f"p:{p}" for p in sorted(self.gold_pages)]
        return ["doc"] if self.gold_doc else []

    def units_covered(self, chunks: list[Chunk]) -> set[str]:
        covered: set[str] = set()
        for c in chunks:
            if not self.doc_matches(c):
                continue
            if self.evidence:
                covered |= {f"ev:{i}" for i, e in enumerate(self.evidence) if evidence_found(e, c.text)}
            elif self.gold_pages:
                covered |= {f"p:{p}" for p in c.pages() & self.gold_pages}
            elif self.gold_doc:
                covered.add("doc")
        return covered


def load_gold(path: Path) -> list[GoldItem]:
    if not path.exists():
        raise FileNotFoundError(f"Gold set not found: {path}. Draft one with: python -m documind.cli draft-gold")
    items: list[GoldItem] = []
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        missing = {"id", "question", "answerable"} - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"{path} is missing columns: {sorted(missing)}")
        for n, row in enumerate(reader, start=2):
            q = (row.get("question") or "").strip()
            if not q:
                continue
            try:
                pages = _parse_pages(row.get("gold_pages", ""))
            except ValueError as exc:
                raise ValueError(f"{path}:{n}: bad gold_pages {row.get('gold_pages')!r}") from exc
            items.append(
                GoldItem(
                    id=(row.get("id") or f"row{n}").strip(),
                    question=q,
                    answerable=_truthy(row.get("answerable", "yes")),
                    gold_answer=(row.get("gold_answer") or "").strip(),
                    gold_doc=(row.get("gold_doc") or "").strip(),
                    gold_pages=pages,
                    evidence=[e.strip() for e in (row.get("evidence") or "").split("||") if e.strip()],
                    category=(row.get("category") or "").strip(),
                    reviewed=_truthy(row.get("reviewed", "no")),
                    notes=(row.get("notes") or "").strip(),
                )
            )
    ids = [i.id for i in items]
    dupes = {i for i in ids if ids.count(i) > 1}
    if dupes:
        raise ValueError(f"Duplicate ids in {path}: {sorted(dupes)}")
    return items


def validate_gold(items: list[GoldItem], chunks: list[Chunk]) -> list[str]:
    """Problems worth fixing before trusting the numbers (each returned as a readable line)."""
    problems: list[str] = []
    for it in items:
        if not it.answerable:
            continue
        if not it.gold_answer:
            problems.append(f"{it.id}: answerable but gold_answer is empty")
        if it.gold_doc and not any(it.doc_matches(c) for c in chunks):
            problems.append(f"{it.id}: gold_doc {it.gold_doc!r} is not in the corpus")
        elif not it.units():
            problems.append(f"{it.id}: no gold_doc / gold_pages / evidence, so retrieval cannot be scored")
        elif not any(it.is_relevant(c) for c in chunks):
            problems.append(f"{it.id}: no chunk in the corpus matches its evidence/pages (check the quote or page numbers)")
    return problems


def write_gold(items: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore")
        w.writeheader()
        for row in items:
            w.writerow({k: row.get(k, "") for k in COLUMNS})
