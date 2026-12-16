"""Test fixtures: a tiny SYNTHETIC corpus for a fictional "Example University". The text is invented for tests
only; it is not a real policy. Dense retrieval uses the hashing encoder so tests need no model download."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ["EMBED_MODEL"] = "hashing"

HANDBOOK_PAGES = [
    [
        ("h", "1 Attendance Policy"),
        ("p", "Students must attend at least 75% of the lectures of each course to be eligible for the final examination. "
              "Attendance is recorded by the course instructor at the start of every lecture."),
        ("p", "A student whose attendance falls below 75% receives an SA grade and must repeat the course."),
        ("h", "2 Examination Rules"),
        ("p", "Mobile phones are not allowed in the examination hall. Students must bring their university ID card."),
    ],
    [
        ("h", "3 Grading Scheme"),
        ("p", "Letter grades are awarded as follows: A for 85 and above, B for 70 to 84, C for 60 to 69, and F below 50."),
        ("p", "The minimum CGPA required to graduate from an undergraduate programme is 2.00."),
        ("h", "4 Fee Refund Policy"),
        ("p", "Students who withdraw within the first week of the semester receive a 100% tuition fee refund. "
              "Withdrawal in the second week gives a 50% refund. No refund is given after the second week."),
    ],
    [
        ("h", "5 Hostel Rules"),
        ("p", "Hostel residents must return before 10 pm. Guests are not allowed in rooms after 8 pm."),
        ("h", "6 Academic Integrity"),
        ("p", "Plagiarism above 19% similarity in a thesis leads to the thesis being returned for revision. "
              "Repeated plagiarism is referred to the disciplinary committee."),
    ],
    [
        ("h", "7 Library"),
        ("p", "Undergraduate students may borrow up to four books for fourteen days. Late returns are fined per day."),
    ],
]

COURSE_OUTLINE_MD = """# CS-101 Introduction to Programming

## Course Information
Credit hours: 3 (2 lecture + 1 lab). Instructor: course coordinator, Department of Computer Science.

## Assessment
Quizzes 10%, assignments 15%, mid-term exam 25%, final exam 50%.

## Late Submission
Assignments submitted late lose 10% of the marks per day, up to three days. After three days they receive zero.
"""


def make_pdf(path: Path) -> None:
    import pymupdf

    doc = pymupdf.open()
    for page_no, items in enumerate(HANDBOOK_PAGES, start=1):
        page = doc.new_page()
        page.insert_text((72, 40), "Example University Student Handbook", fontsize=8)  # running header
        y = 80
        for kind, text in items:
            size = 15 if kind == "h" else 10
            rect = pymupdf.Rect(72, y, 520, y + (30 if kind == "h" else 90))
            page.insert_textbox(rect, text, fontsize=size, fontname="helv")
            y += 34 if kind == "h" else 70
        page.insert_text((300, 800), f"Page {page_no} of {len(HANDBOOK_PAGES)}", fontsize=8)  # running footer
    doc.set_metadata({"title": "Example University Student Handbook"})
    doc.save(path)


@pytest.fixture()
def corpus(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    raw.mkdir()
    make_pdf(raw / "student_handbook.pdf")
    (raw / "cs101_outline.md").write_text(COURSE_OUTLINE_MD, encoding="utf-8")
    for name, sub in [("DOCUMIND_RAW_DIR", "raw"), ("DOCUMIND_PROCESSED_DIR", "processed"),
                      ("DOCUMIND_INDEX_DIR", "index"), ("DOCUMIND_CACHE_DIR", "cache"),
                      ("DOCUMIND_REPORTS_DIR", "reports")]:
        monkeypatch.setenv(name, str(tmp_path / sub))
    monkeypatch.setenv("EMBED_MODEL", "hashing")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("ABSTAIN_MIN_SCORE", "0.05")
    return tmp_path
