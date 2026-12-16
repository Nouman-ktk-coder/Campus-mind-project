"""Evaluation page: results of the latest `python -m documind.cli eval` run, and robustness tests."""
from __future__ import annotations

import json
import math

import pandas as pd
import streamlit as st

from documind.config import get_settings

settings = get_settings()
latest = settings.reports_dir / "latest"
st.title("Evaluation")
st.caption("Research question: how do keyword retrieval, embedding retrieval and RAG answers compare? "
           "Run `python -m documind.cli eval` to refresh these results.")

if not (latest / "summary.json").exists():
    st.info("No evaluation run yet. Create `eval/gold.csv` (see `python -m documind.cli draft-gold`), then run "
            "`python -m documind.cli eval`.")
    st.stop()

cfg = json.loads((latest / "config.json").read_text(encoding="utf-8"))
summary = json.loads((latest / "summary.json").read_text(encoding="utf-8"))

st.markdown(f"**Run** `{cfg['run']}` ({cfg['date']}): {cfg['gold']['n']} questions "
            f"({cfg['gold']['answerable']} answerable, {cfg['gold']['unanswerable']} unanswerable), "
            f"{cfg['corpus']['documents']} documents / {cfg['corpus']['chunks']} chunks, k = {cfg['k']}, "
            f"embeddings `{', '.join(cfg['embed_models'])}`, answers `{cfg.get('chat_model') or '-'}`, "
            f"judge `{cfg.get('judge_model') or '-'}`.")
for w in cfg.get("warnings", [])[:8]:
    st.warning(w)


def ci(pair) -> str:
    lo, hi = pair
    return "-" if lo is None or (isinstance(lo, float) and math.isnan(lo)) else f"{lo:.2f} to {hi:.2f}"


# ------------------------------------------------------------------------------------------------ retrieval
st.subheader("Retrieval")
r = summary.get("retrieval", {})
if r:
    df = pd.DataFrame([
        {"method": n, "Recall@1": s["recall@1"], "Recall@3": s["recall@3"], "Recall@5": s["recall@5"],
         "Recall@5 95% CI": ci(s["recall@5_ci"]), "Recall@10": s["recall@10"], "Hit@5": s["hit@5"],
         "MRR@10": s["mrr@10"], "median ms": s["median_latency_ms"]}
        for n, s in r.items()
    ])
    st.dataframe(df.round(3), hide_index=True, width="stretch")
    if (latest / "retrieval_recall_at_k.png").exists():
        st.image(str(latest / "retrieval_recall_at_k.png"), width=620)
    tests = summary.get("retrieval_tests", [])
    if tests:
        st.caption("Paired significance (same questions): " + "; ".join(
            f"{t['a']} vs {t['b']}: Hit@5 McNemar p = {t['p_value']:.3f}" for t in tests))
cal = summary.get("gate_calibration", {})
if cal:
    st.markdown("**Abstention threshold suggested by this run** (fitted on the same questions, so optimistic)")
    st.dataframe(pd.DataFrame([{"retriever": k, **v} for k, v in cal.items()]), hide_index=True)

# ------------------------------------------------------------------------------------------------ generation
g = summary.get("generation", {})
st.subheader("Answers (RAG)")
if not g:
    st.info("This run was retrieval-only (or no Gemini key was set).")
else:
    df = pd.DataFrame([
        {"system": n, "answer correctness": s["answer_correctness"], "95% CI": ci(s["answer_correctness_ci"]),
         "correct when answered": s["correctness_when_answered"], "token F1": s["token_f1"],
         "citation accuracy": s["citation_accuracy"], "citation coverage": s["citation_coverage"],
         "abstains (unanswerable)": s["abstention_on_unanswerable"],
         "abstains (answerable)": s["false_abstention_on_answerable"], "abstention rate": s["abstention_rate"],
         "median ms": s["median_latency_ms"]}
        for n, s in g.items()
    ])
    st.dataframe(df.round(3), hide_index=True, width="stretch")
    if (latest / "generation_metrics.png").exists():
        st.image(str(latest / "generation_metrics.png"), width=720)
    st.caption("Abstains (unanswerable): higher is better. Abstains (answerable): lower is better. "
               "Citation accuracy: share of cited passages that contain the gold evidence.")

# ------------------------------------------------------------------------------------------------ explorer
st.subheader("Per-question results")
tab_g, tab_r = st.tabs(["Answers", "Retrieval"])
gen_csv, ret_csv = latest / "generation_per_question.csv", latest / "retrieval_per_question.csv"
with tab_g:
    if gen_csv.exists():
        gdf = pd.read_csv(gen_csv)
        c1, c2 = st.columns(2)
        system = c1.selectbox("System", list(dict.fromkeys(gdf["system"])))
        only = c2.selectbox("Show", ["all", "wrong or partial", "abstained on answerable", "answered unanswerable"])
        v = gdf[gdf.system == system]
        if only == "wrong or partial":
            v = v[v.answerable & v.verdict.isin(["incorrect", "partially_correct"])]
        elif only == "abstained on answerable":
            v = v[v.answerable & v.abstained]
        elif only == "answered unanswerable":
            v = v[~v.answerable & ~v.abstained]
        st.dataframe(v[["id", "question", "answerable", "verdict", "answer", "gold_answer", "cited", "citation_precision",
                        "judge_reason"]], hide_index=True, width="stretch")
    else:
        st.caption("No generation results in this run.")
with tab_r:
    rdf = pd.read_csv(ret_csv)
    system = st.selectbox("Method", list(dict.fromkeys(rdf["system"])), key="rsys")
    v = rdf[(rdf.system == system) & rdf.answerable]
    if st.checkbox("Only misses (no relevant passage in top 5)"):
        v = v[v["hit@5"] < 0.5]
    st.dataframe(v[["id", "question", "recall@5", "hit@5", "first_relevant_rank", "top_pages", "confidence"]],
                 hide_index=True, width="stretch")

# ------------------------------------------------------------------------------------------------ robustness
rob = settings.reports_dir / "robustness" / "robustness_summary.csv"
st.subheader("Robustness")
if rob.exists():
    sdf = pd.read_csv(rob)
    st.caption("Recall@5 when the same questions are asked with typos, in lower case, as keywords, wordily, or paraphrased.")
    st.dataframe(sdf.pivot(index="variant", columns="system", values="recall@5").round(3), width="stretch")
    st.caption("Drop versus the original wording (positive = worse)")
    st.dataframe(sdf.pivot(index="variant", columns="system", values="drop_vs_original").round(3), width="stretch")
else:
    st.caption("Not run yet: `python -m documind.cli robustness --paraphrase`")
