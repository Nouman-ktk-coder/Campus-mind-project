from __future__ import annotations

import json
import math

import pytest
from fakes import FakeLLM

from documind.citations import cited_numbers, sentence_support
from documind.config import get_settings
from documind.engine import build_engine
from documind.eval.gold import GoldItem, load_gold, validate_gold, write_gold
from documind.eval.metrics import best_threshold, citation_metrics, mcnemar_exact, retrieval_metrics
from documind.rag import detect_abstention
from documind.text import evidence_found, token_f1, tokenize

GOLD_ROWS = [
    {"id": "q1", "question": "How much of the lectures do I have to be present for to sit the final?", "answerable": "yes",
     "gold_answer": "At least 75% of the lectures.", "gold_doc": "student_handbook.pdf", "gold_pages": "1",
     "evidence": "Students must attend at least 75% of the lectures", "category": "attendance", "reviewed": "yes"},
    {"id": "q2", "question": "Do I get money back if I withdraw in the second week?", "answerable": "yes",
     "gold_answer": "Yes, a 50% tuition fee refund.", "gold_doc": "student_handbook.pdf", "gold_pages": "2",
     "evidence": "Withdrawal in the second week gives a 50% refund", "category": "fees", "reviewed": "yes"},
    {"id": "q3", "question": "What share of the CS-101 grade is the final exam?", "answerable": "yes",
     "gold_answer": "50%.", "gold_doc": "cs101_outline.md", "gold_pages": "",
     "evidence": "mid-term exam 25%, final exam 50%", "category": "course-assessment", "reviewed": "yes"},
    {"id": "q4", "question": "Where is student parking on campus?", "answerable": "no", "category": "parking",
     "reviewed": "yes"},
]


@pytest.fixture()
def engine(corpus):
    return build_engine(get_settings(), llm=FakeLLM(), reingest=True, log=lambda *_: None)


# ---------------------------------------------------------------------------------------------- ingestion

def test_ingestion_pages_sections_and_header_removal(engine):
    hb = [c for c in engine.chunks if c.doc_id == "student_handbook.pdf"]
    assert hb and all(c.page_start for c in hb)
    att = next(c for c in hb if "75%" in c.text)
    assert att.page_start == 1 and "Attendance" in att.section
    assert all("Example University Student Handbook" not in c.text for c in hb), "running header not removed"
    assert all(not c.text.strip().startswith("Page ") for c in hb), "page footer not removed"
    md = [c for c in engine.chunks if c.doc_id == "cs101_outline.md"]
    assert any(c.section == "Assessment" for c in md) and all(c.page_start is None for c in md)
    assert all(len(c.text) <= engine.settings.chunk_max_chars for c in engine.chunks)


def test_long_text_is_split_with_overlap(corpus, monkeypatch):
    raw = corpus / "raw"
    sentences = [f"Rule number {i} says students must do task {i} before week {i % 14 + 1}." for i in range(60)]
    (raw / "long.txt").write_text("LONG POLICY\n\n" + " ".join(sentences), encoding="utf-8")
    eng = build_engine(get_settings(), llm=FakeLLM(), reingest=True, log=lambda *_: None)
    long = [c for c in eng.chunks if c.doc_id == "long.txt"]
    assert len(long) >= 4
    # consecutive chunks share at least one whole sentence (overlap)
    assert any(set(a.text.split(". ")) & set(b.text.split(". ")) for a, b in zip(long, long[1:]))


# ---------------------------------------------------------------------------------------------- retrieval

@pytest.mark.parametrize("name", ["bm25", "dense", "hybrid"])
def test_retrievers_find_the_policy(engine, name):
    res = engine.retrievers[name].retrieve("refund when I withdraw in the second week", 3)
    assert res and res[0].rank == 1
    assert any("refund" in r.chunk.text for r in res)


def test_bm25_explains_term_contributions(engine):
    res = engine.bm25.retrieve("plagiarism thesis", 1)
    assert set(res[0].matched_terms) >= {"plagiar", "thesi"}


def test_dense_index_is_cached_and_reused(engine):
    folder = engine.settings.index_dir / "hashing"
    assert (folder / "meta.json").exists()
    meta = json.loads((folder / "meta.json").read_text())
    assert meta["vectors"] == len(engine.chunks)
    again = build_engine(get_settings(), llm=FakeLLM(), log=lambda *_: None)
    assert again.dense.index.ntotal == len(engine.chunks)


# --------------------------------------------------------------------------------------------- generation

def test_rag_answer_has_valid_citations(engine):
    a = engine.pipeline.answer("What attendance is needed for the final exam?", "hybrid")
    assert not a.abstained and a.citations and a.citations[0].chunk is not None
    assert a.sentence_support and a.sentence_support[0].verdict == "supported"


def test_model_abstention_is_detected(engine):
    a = engine.pipeline.answer("Where is student parking?", "bm25")
    assert a.abstained and a.abstain_reason == "model_not_found" and not a.citations


def test_gate_abstains_on_low_similarity(engine):
    a = engine.pipeline.answer("zzzz qqqq", "dense", min_score=0.99)
    assert a.abstained and a.abstain_reason == "low_retrieval_score"


def test_no_llm_mode_returns_passages(corpus):
    eng = build_engine(get_settings(), reingest=True, log=lambda *_: None)
    assert eng.llm is None and "GEMINI_API_KEY" in eng.llm_error
    a = eng.pipeline.answer("hostel curfew", "bm25")
    assert a.abstain_reason == "no_llm" and a.retrieved


def test_citation_parsing_and_abstention_phrases():
    assert cited_numbers("A [1][3]. B [2, 4]. C [1; 5]") == [1, 3, 2, 4, 5]
    assert detect_abstention("NOT_FOUND: covers fees only")[0]
    assert detect_abstention("I couldn't find this in the documents.")[0]
    assert not detect_abstention("The documents do not mention X, but fees are 50% [2].")[0]  # cited -> answer


# ----------------------------------------------------------------------------------------------- metrics

def test_text_helpers():
    assert tokenize("Fees and refunds") == ["fee", "refund"]
    assert token_f1("a 50% refund [2]", "50% refund") == 1.0
    assert evidence_found("Students must attend at least 75%", "...\nstudents MUST attend at least 75% of...")
    assert not evidence_found("hostel curfew is 10 pm sharp tonight", "library loans are fourteen days")


def test_retrieval_metrics_units(engine):
    item = GoldItem("x", "q", True, "a", "student_handbook.pdf", {1, 2})
    ranked = [c for c in engine.chunks if c.page_start == 2][:1] + [c for c in engine.chunks if c.page_start == 1][:1]
    m = retrieval_metrics(item, ranked)
    assert m["recall@1"] == 0.5 and m["recall@3"] == 1.0 and m["hit@1"] == 1.0 and m["rr"] == 1.0


def test_stats_helpers():
    assert mcnemar_exact([1, 1, 1, 0], [0, 0, 0, 0])["only_a"] == 3
    assert mcnemar_exact([1, 0], [1, 0])["p_value"] == 1.0
    b = best_threshold([0.6, 0.7, 0.8], [0.1, 0.2, 0.65])
    assert 0.2 < b["threshold"] <= 0.6 and b["balanced_accuracy"] > 0.8


def test_citation_metrics(engine):
    a = engine.pipeline.answer("How much of the lectures do I have to attend?", "hybrid")
    item = GoldItem("x", "q", True, "75%", "student_handbook.pdf", {1}, ["Students must attend at least 75%"])
    m = citation_metrics(item, a)
    assert m["has_citation"] == 1.0 and not math.isnan(m["citation_precision"])


# ------------------------------------------------------------------------------------------ end to end

def test_gold_roundtrip_and_validation(engine, tmp_path):
    path = tmp_path / "gold.csv"
    write_gold(GOLD_ROWS, path)
    gold = load_gold(path)
    assert [g.answerable for g in gold] == [True, True, True, False]
    assert validate_gold(gold, engine.chunks) == []
    bad = GoldItem("b", "q", True, "a", "missing.pdf", {3})
    assert "not in the corpus" in validate_gold([bad], engine.chunks)[0]


def test_full_evaluation_writes_reports(engine, tmp_path):
    from documind.eval.judge import LLMJudge
    from documind.eval.runner import run_evaluation

    path = tmp_path / "gold.csv"
    write_gold(GOLD_ROWS, path)
    gold = load_gold(path)
    out = run_evaluation(engine, gold, systems=["bm25", "dense", "hybrid"], k=5, judge=LLMJudge(engine.llm),
                         with_closed_book=True, name="test_run", log=lambda *_: None)
    summary = json.loads((out / "summary.json").read_text())
    assert set(summary["retrieval"]) == {"bm25", "dense", "hybrid"}
    assert set(summary["generation"]) == {"rag-bm25", "rag-dense", "rag-hybrid", "closed-book"}
    g = summary["generation"]["rag-bm25"]
    assert g["abstention_on_unanswerable"] == 1.0 and 0 <= g["answer_correctness"] <= 1
    assert summary["retrieval"]["bm25"]["recall@10"] > 0
    for f in ["report.md", "retrieval_per_question.csv", "generation_per_question.csv",
              "retrieval_recall_at_k.png", "generation_metrics.png"]:
        assert (out / f).exists() and (engine.settings.reports_dir / "latest" / f).exists()
    assert "hashing is a test stand-in" in (out / "report.md").read_text()


def test_draft_gold_and_robustness(engine, tmp_path):
    from documind.eval.draft_gold import draft_gold
    from documind.eval.robustness import run_robustness

    rows = draft_gold(engine, engine.llm, n_answerable=3, n_unanswerable=2, log=lambda *_: None)
    assert any(r["answerable"] == "yes" for r in rows) and any(r["answerable"] == "no" for r in rows)
    assert all(r["reviewed"] == "no" for r in rows)
    path = tmp_path / "gold.csv"
    write_gold(GOLD_ROWS, path)
    out = run_robustness(load_gold(path), engine.retrievers, tmp_path / "reports", llm=engine.llm, log=lambda *_: None)
    assert (out / "robustness.md").exists()
    text = (out / "robustness.md").read_text()
    assert "typos" in text and "paraphrase" in text
