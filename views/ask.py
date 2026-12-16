"""Ask page: a student asks a question and gets a cited answer they can verify against the original page."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from documind.config import get_settings
from documind.schema import Answer
from documind.ui import DISCLAIMER, RETRIEVER_LABELS, get_engine, highlight, render_page, source_file

settings = get_settings()
st.title("University policy & course assistant")
st.caption("Ask about attendance, exams, grading, fees, deadlines or a course outline. Every answer cites the page it came from.")

engine = get_engine()
if engine is None:
    st.info("No documents are indexed yet. Add handbooks and course outlines on the **Documents** page "
            "(or put files in `data/raw/` and run `python -m documind.cli ingest`).")
    st.stop()

# ------------------------------------------------------------------------------------------------ sidebar
with st.sidebar:
    st.subheader("Retrieval")
    retriever = st.radio("Method", list(RETRIEVER_LABELS), format_func=RETRIEVER_LABELS.get, index=0,
                         help="Compare how keyword search, embeddings and their combination change the answer.")
    k = st.slider("Passages given to the model (k)", 1, 10, settings.top_k)
    gate_on = retriever != "bm25"
    min_score = st.slider("Abstain below similarity", 0.0, 0.9, float(settings.min_dense_score), 0.01,
                          disabled=not gate_on,
                          help="If the best passage's cosine similarity is below this, DocuMind says it cannot find "
                               "an answer instead of asking the model. BM25 scores have no fixed scale, so this does "
                               "not apply to keyword search.")
    explain = st.toggle("Show how the answer was found", value=True)
    st.divider()
    n_docs = len({c.doc_id for c in engine.chunks})
    st.caption(f"{n_docs} documents, {len(engine.chunks)} passages  \nEmbeddings: `{engine.dense.encoder.name}`  \n"
               + (f"Answers: `{engine.llm.models[0]}`" if engine.llm else "Answers: off (retrieval only)"))
    if engine.dense.encoder.name == "hashing":
        st.warning("EMBED_MODEL=hashing is a test stand-in, not a real embedding model.")
    if engine.llm is None:
        st.warning(f"No answer model: {engine.llm_error}. Showing the best passages instead.")
    if st.button("Clear conversation", width="stretch"):
        st.session_state.history = []

st.session_state.setdefault("history", [])


# ------------------------------------------------------------------------------------------------ render
def show_source(n: int, ans: Answer, idx: int, key: str, cited: bool) -> None:
    r = ans.retrieved[idx]
    c = r.chunk
    title = f"[{n}] {c.citation_label}" + ("" if cited else "  (retrieved, not cited)")
    with st.expander(title, expanded=False):
        st.markdown(f"<div style='font-size:0.92rem;line-height:1.5'>{highlight(c.text, ans.question)}</div>",
                    unsafe_allow_html=True)
        path = source_file(c)
        cols = st.columns([2, 1, 2])
        if path and path.suffix.lower() == ".pdf" and c.page_start:
            if cols[0].toggle("Show original page", key=f"pg_{key}_{n}"):
                pages = sorted(c.pages())
                page = pages[0] if len(pages) == 1 else st.selectbox("Page", pages, key=f"sel_{key}_{n}")
                png = render_page(str(path), page, c.text)
                if png:
                    st.image(png, caption=f"{c.doc_title}, page {page} (cited passage highlighted)", width=640)
                else:
                    st.caption("Could not render this page.")
        if path:
            cols[1].download_button("Download file", path.read_bytes(), file_name=path.name, key=f"dl_{key}_{n}")


def show_answer(ans: Answer, key: str) -> None:
    if ans.abstain_reason == "low_retrieval_score":
        st.warning(ans.text)
        st.caption(f"Best passage similarity {ans.confidence:.2f} is below the threshold, so no answer was generated. "
                   "Try rephrasing, or the documents may not cover this.")
    elif ans.abstained:
        st.warning(ans.text)
        st.caption("The model read the retrieved passages and found no answer in them.")
    elif ans.abstain_reason == "no_llm":
        st.info("Answer generation is off. These are the most relevant passages:")
    else:
        st.markdown(ans.text)
        if ans.invalid_citations:
            st.error(f"The answer cites sources that do not exist: {ans.invalid_citations}. Treat it with care.")
        uncited = [s for s in ans.sentence_support if s.verdict in ("uncited", "weak")]
        if uncited:
            st.caption(f"{len(uncited)} sentence(s) have no citation or weak support: see the details below.")

    cited_nums = [c.number for c in ans.citations if c.chunk is not None]
    if cited_nums:
        st.markdown("**Sources**")
        for n in cited_nums:
            show_source(n, ans, n - 1, key, cited=True)
    elif ans.abstain_reason == "no_llm":
        for i in range(len(ans.retrieved)):
            show_source(i + 1, ans, i, key, cited=False)

    if explain and ans.retrieved:
        with st.expander("How this answer was found", expanded=False):
            rows = []
            for i, r in enumerate(ans.retrieved, start=1):
                rows.append({
                    "#": i, "cited": "yes" if i in cited_nums else "",
                    "document": r.chunk.doc_title, "page": r.chunk.page_label, "section": r.chunk.section,
                    "BM25": round(r.scores["bm25"], 2) if "bm25" in r.scores else None,
                    "cosine": round(r.scores["dense"], 3) if "dense" in r.scores else None,
                    "RRF": round(r.scores["rrf"], 4) if "rrf" in r.scores else None,
                    "matched words": ", ".join(list(r.matched_terms)[:6]),
                })
            st.dataframe(pd.DataFrame(rows).dropna(axis=1, how="all"), hide_index=True, width="stretch")
            if ans.sentence_support:
                st.markdown("**Sentence check** (share of each sentence's key words found in the passages it cites)")
                for s in ans.sentence_support:
                    icon = {"supported": ":material/check_circle:", "weak": ":material/warning:",
                            "uncited": ":material/help:", "n/a": ":material/remove:"}[s.verdict]
                    cites = "".join(f"[{n}]" for n in s.citations) or "no citation"
                    st.markdown(f"{icon} {s.verdict} ({s.support:.0%}, {cites}): {s.sentence}")
            meta = [f"retriever: {RETRIEVER_LABELS[ans.retriever]}", f"{ans.latency_ms} ms"]
            if ans.confidence is not None:
                meta.append(f"best cosine {ans.confidence:.3f}")
            if ans.model:
                meta.append(f"model {ans.model}, {ans.prompt_tokens}+{ans.output_tokens} tokens")
            st.caption(" | ".join(meta))
        unused = [i for i in range(1, len(ans.retrieved) + 1) if i not in cited_nums] if cited_nums else []
        if unused:
            st.caption("Other retrieved passages (given to the model, not cited):")
            for i in unused:
                show_source(i, ans, i - 1, key + "_u", cited=False)


for i, turn in enumerate(st.session_state.history):
    with st.chat_message("user"):
        st.markdown(turn.question)
    with st.chat_message("assistant"):
        show_answer(turn, key=f"h{i}")

# ---------------------------------------------------------------------------------------- example questions
if not st.session_state.history:
    examples = []
    try:
        from documind.eval.gold import load_gold

        examples = [g.question for g in load_gold(settings.gold_path) if g.answerable and g.reviewed][:4]
    except (FileNotFoundError, ValueError):
        pass
    if examples:
        st.markdown("Try one of these:")
        cols = st.columns(len(examples))
        for col, q in zip(cols, examples):
            if col.button(q, width="stretch"):
                st.session_state.pending = q
                st.rerun()

question = st.chat_input("Ask about a policy, regulation or course ...")
question = question or st.session_state.pop("pending", None)
if question:
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        with st.spinner("Searching the documents ..."):
            try:
                ans = engine.pipeline.answer(question, retriever=retriever, k=k, min_score=min_score, use_gate=gate_on)
            except Exception as exc:  # network / quota problems should not crash the demo
                st.error(f"Could not generate an answer: {exc}")
                st.stop()
        show_answer(ans, key=f"h{len(st.session_state.history)}")
    st.session_state.history.append(ans)

st.caption(DISCLAIMER)
