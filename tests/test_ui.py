"""Smoke tests of the Streamlit pages with Streamlit's AppTest (no browser needed)."""
from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from documind.config import get_settings
from documind.engine import build_engine

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def indexed(corpus, monkeypatch):
    import fakes

    import documind.engine as eng_mod

    monkeypatch.setattr(eng_mod, "GeminiLLM", lambda settings: fakes.FakeLLM())
    build_engine(get_settings(), reingest=True, log=lambda *_: None)
    import documind.ui as ui

    ui._engine.clear()
    return corpus


def test_ask_page_answers_with_citation(indexed):
    at = AppTest.from_file(str(ROOT / "views" / "ask.py"), default_timeout=60).run()
    assert not at.exception
    at.chat_input[0].set_value("What attendance do I need for the final exam?").run()
    assert not at.exception
    text = " ".join(m.value for m in at.markdown)
    assert "75%" in text and "[1]" in text
    assert any(e.label.startswith("[1]") for e in at.expander)


def test_ask_page_abstains(indexed):
    at = AppTest.from_file(str(ROOT / "views" / "ask.py"), default_timeout=60).run()
    at.chat_input[0].set_value("Where is student parking?").run()
    assert not at.exception
    assert any("couldn't find" in w.value for w in at.warning)


def test_ask_page_without_index(corpus):
    import documind.ui as ui

    ui._engine.clear()
    at = AppTest.from_file(str(ROOT / "views" / "ask.py"), default_timeout=60).run()
    assert not at.exception and "No documents are indexed yet" in at.info[0].value


def test_documents_and_evaluation_pages(indexed):
    at = AppTest.from_file(str(ROOT / "views" / "documents.py"), default_timeout=60).run()
    assert not at.exception
    assert any(m.label == "Documents" and m.value == "2" for m in at.metric)
    at = AppTest.from_file(str(ROOT / "views" / "evaluation.py"), default_timeout=60).run()
    assert not at.exception and "No evaluation run yet" in at.info[0].value


def test_evaluation_page_with_results(indexed, tmp_path):
    import fakes
    from test_pipeline import GOLD_ROWS

    from documind.eval.gold import load_gold, write_gold
    from documind.eval.judge import LLMJudge
    from documind.eval.robustness import run_robustness
    from documind.eval.runner import run_evaluation

    eng = build_engine(get_settings(), llm=fakes.FakeLLM(), log=lambda *_: None)
    write_gold(GOLD_ROWS, tmp_path / "gold.csv")
    gold = load_gold(tmp_path / "gold.csv")
    run_evaluation(eng, gold, systems=["bm25", "dense", "hybrid"], k=5, judge=LLMJudge(eng.llm), log=lambda *_: None)
    run_robustness(gold, eng.retrievers, eng.settings.reports_dir, log=lambda *_: None)
    at = AppTest.from_file(str(ROOT / "views" / "evaluation.py"), default_timeout=60).run()
    assert not at.exception
    assert len(at.dataframe) >= 5
