"""Streamlit helpers shared by the pages: the cached engine, page rendering, passage highlighting."""
from __future__ import annotations

import html
import re
from pathlib import Path

import streamlit as st

from .config import get_settings
from .engine import Engine, build_engine
from .schema import Chunk
from .text import split_sentences, tokenize

RETRIEVER_LABELS = {
    "hybrid": "Hybrid (keywords + embeddings)",
    "dense": "Embeddings (sentence-transformers + FAISS)",
    "bm25": "Keywords (BM25)",
}


def _chunks_mtime() -> float:
    p = get_settings().chunks_path
    return p.stat().st_mtime if p.exists() else 0.0


@st.cache_resource(show_spinner="Loading the index and the embedding model ...")
def _engine(embed_model: str, chunks_mtime: float) -> Engine:
    return build_engine(get_settings(), embed_model=embed_model, log=lambda *_: None)


def get_engine() -> Engine | None:
    """The engine, or None (with a message shown) when there is nothing ingested yet."""
    settings = get_settings()
    if not settings.chunks_path.exists():
        return None
    return _engine(settings.embed_model, _chunks_mtime())


def rebuild(log) -> Engine:
    st.cache_resource.clear()
    settings = get_settings()
    eng = build_engine(settings, reingest=True, log=log)
    return eng


def highlight(text: str, query: str) -> str:
    """HTML-escaped passage with the words that match the query (after stemming) marked."""
    q = set(tokenize(query))
    out = []
    for token in re.split(r"(\W+)", text):
        esc = html.escape(token)
        out.append(f"<mark>{esc}</mark>" if token.strip() and set(tokenize(token)) & q else esc)
    return "".join(out).replace("\n", "<br>")


def source_file(chunk: Chunk) -> Path | None:
    p = Path(chunk.source_path)
    if p.exists():
        return p
    alt = get_settings().raw_dir / chunk.doc_id  # the project folder may have moved since ingestion
    return alt if alt.exists() else None


@st.cache_data(show_spinner=False, max_entries=64)
def render_page(path: str, page: int, passage: str, zoom: float = 1.5) -> bytes | None:
    """PNG of one PDF page with the cited passage highlighted, so a student can check it against the original."""
    import pymupdf

    try:
        doc = pymupdf.open(path)
        pg = doc[page - 1]
        for sent in split_sentences(passage)[:15]:
            sent = " ".join(sent.split())
            if len(sent) < 12:
                continue
            # whole sentence first (wraps across lines); a prefix if the PDF's text layer differs slightly
            rects = pg.search_for(sent[:220]) or pg.search_for(sent[:70])
            for rect in rects:
                pg.add_highlight_annot(rect).update()
        pix = pg.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), annots=True)
        data = pix.tobytes("png")
        doc.close()
        return data
    except Exception:
        return None


DISCLAIMER = ("Answers are generated only from the documents on the Documents page and can still be wrong. "
              "Open the cited page to check, and confirm anything important with your department or the registrar.")
