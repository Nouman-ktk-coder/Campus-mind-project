"""Runs the comparison: keyword vs embedding vs hybrid retrieval, and RAG answers on top of each.

Outputs go to reports/<run>/ and are copied to reports/latest/ (the Streamlit Evaluation page reads that):
  config.json, retrieval_per_question.csv, generation_per_question.csv, summary.json, report.md, *.png
"""
from __future__ import annotations

import json
import math
import shutil
import time
from pathlib import Path

import pandas as pd

from ..embeddings import get_encoder
from ..engine import Engine
from ..ingest import load_manifest
from ..retrieval import DenseRetriever, HybridRetriever
from ..retrieval.base import Retriever
from ..text import token_f1
from .gold import GoldItem, validate_gold
from .judge import Judge
from .metrics import (
    KS,
    best_threshold,
    bootstrap_ci,
    citation_metrics,
    judge_score,
    mcnemar_exact,
    nanmean,
    paired_bootstrap_diff,
    retrieval_metrics,
)

# Fixed colour per system (categorical slots in fixed order; colour follows the system, never its rank).
COLORS = {"bm25": "#257de0", "dense": "#f47230", "hybrid": "#00b894", "none": "#f2a600"}


def _fmt(x, digits=3) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "-"
    return f"{x:.{digits}f}" if isinstance(x, float) else str(x)


# ------------------------------------------------------------------------------------------- retrieval

def run_retrieval(gold: list[GoldItem], retrievers: dict[str, Retriever], log=print) -> pd.DataFrame:
    rows = []
    for name, r in retrievers.items():
        started = time.perf_counter()
        for it in gold:
            t0 = time.perf_counter()
            res = r.retrieve(it.question, 10)
            ms = (time.perf_counter() - t0) * 1000
            ranked = [x.chunk for x in res]
            row = {
                "system": name, "id": it.id, "question": it.question, "answerable": it.answerable,
                "category": it.category, "confidence": r.confidence(res),
                "top_ids": ";".join(c.chunk_id for c in ranked),
                "top_pages": ";".join(c.page_label or "-" for c in ranked[:5]), "latency_ms": round(ms, 1),
            }
            if it.answerable:
                row.update(retrieval_metrics(it, ranked))
            rows.append(row)
        log(f"  retrieval {name}: {len(gold)} questions in {time.perf_counter() - started:.1f}s")
    return pd.DataFrame(rows)


def summarize_retrieval(df: pd.DataFrame) -> dict:
    out = {}
    ans = df[df["answerable"]]
    for system, g in ans.groupby("system", sort=False):
        s = {f"recall@{k}": nanmean(g[f"recall@{k}"].tolist()) for k in KS}
        s.update({f"hit@{k}": nanmean(g[f"hit@{k}"].tolist()) for k in KS})
        s["mrr@10"] = nanmean(g["rr"].tolist())
        s["recall@5_ci"] = bootstrap_ci(g["recall@5"].tolist())
        s["n"] = int(len(g))
        s["median_latency_ms"] = float(g["latency_ms"].median())
        out[system] = s
    return out


def retrieval_significance(df: pd.DataFrame) -> list[dict]:
    ans = df[df["answerable"]]
    systems = list(dict.fromkeys(ans["system"]))
    tests = []
    for i, a in enumerate(systems):
        for b in systems[i + 1:]:
            ga = ans[ans.system == a].set_index("id")["hit@5"]
            gb = ans[ans.system == b].set_index("id")["hit@5"].reindex(ga.index)
            res = mcnemar_exact(ga.tolist(), gb.tolist())
            ra = ans[ans.system == a].set_index("id")["recall@5"]
            rb = ans[ans.system == b].set_index("id")["recall@5"].reindex(ra.index)
            tests.append({"a": a, "b": b, "metric": "hit@5 (McNemar exact)", **res,
                          "recall@5_diff": paired_bootstrap_diff(ra.tolist(), rb.tolist())})
    return tests


def calibrate_gate(df: pd.DataFrame) -> dict:
    out = {}
    for system in ("dense", "hybrid"):
        g = df[(df.system == system) & df.confidence.notna()]
        if g.empty:
            continue
        pos = g[g.answerable]["confidence"].tolist()
        neg = g[~g.answerable]["confidence"].tolist()
        best = best_threshold(pos, neg)
        if best:
            out[system] = best
    return out


# ------------------------------------------------------------------------------------------ generation

def run_generation(engine: Engine, gold: list[GoldItem], systems: list[str], k: int, judge: Judge | None,
                   use_gate: bool = True, log=print) -> pd.DataFrame:
    rows = []
    for system in systems:
        started = time.perf_counter()
        for n, it in enumerate(gold, start=1):
            a = engine.pipeline.answer(it.question, retriever=system, k=k, use_gate=use_gate)
            row = {
                "system": f"rag-{system}" if system != "none" else "closed-book",
                "retriever": system, "id": it.id, "question": it.question, "answerable": it.answerable,
                "category": it.category, "abstained": a.abstained, "abstain_reason": a.abstain_reason,
                "confidence": a.confidence, "answer": a.text, "gold_answer": it.gold_answer,
                "cited": "; ".join(f"[{c.number}] {c.chunk.citation_label if c.chunk else 'INVALID'}" for c in a.citations),
                "model": a.model, "latency_ms": a.latency_ms, "prompt_tokens": a.prompt_tokens,
                "output_tokens": a.output_tokens,
                "weak_or_uncited_sentences": sum(s.verdict in ("weak", "uncited") for s in a.sentence_support),
            }
            row.update(citation_metrics(it, a))
            if it.answerable:
                if a.abstained:
                    row.update(verdict="abstained", judge_reason="", correctness=0.0, token_f1=0.0)
                else:
                    verdict, reason = judge.grade(it.question, it.gold_answer, a.text) if judge else ("", "")
                    row.update(verdict=verdict, judge_reason=reason, correctness=judge_score(verdict) if judge else float("nan"),
                               token_f1=token_f1(a.text, it.gold_answer))
            else:
                row.update(verdict="", judge_reason="", correctness=float("nan"), token_f1=float("nan"))
            rows.append(row)
            if n % 10 == 0:
                log(f"    {row['system']}: {n}/{len(gold)}")
        log(f"  generation {system}: {len(gold)} questions in {time.perf_counter() - started:.1f}s")
    return pd.DataFrame(rows)


def summarize_generation(df: pd.DataFrame) -> dict:
    out = {}
    for system, g in df.groupby("system", sort=False):
        ans, una = g[g.answerable], g[~g.answerable]
        answered = ans[~ans.abstained]
        s = {
            "n_answerable": int(len(ans)),
            "n_unanswerable": int(len(una)),
            "answer_correctness": nanmean(ans["correctness"].tolist()),
            "answer_correctness_ci": bootstrap_ci(ans["correctness"].tolist()),
            "correctness_when_answered": nanmean(answered["correctness"].tolist()),
            "token_f1": nanmean(ans["token_f1"].tolist()),
            "citation_accuracy": nanmean(answered["citation_precision"].tolist()),
            "citation_hit_rate": nanmean(answered["citation_hit"].tolist()),
            "citation_coverage": nanmean(answered["has_citation"].tolist()) if system != "closed-book" else float("nan"),
            "invalid_citation_rate": float((g["n_invalid_citations"] > 0).mean()) if len(g) else float("nan"),
            "abstention_rate": float(g["abstained"].mean()) if len(g) else float("nan"),
            "abstention_on_unanswerable": float(una["abstained"].mean()) if len(una) else float("nan"),
            "false_abstention_on_answerable": float(ans["abstained"].mean()) if len(ans) else float("nan"),
            "gate_abstentions": int((g["abstain_reason"] == "low_retrieval_score").sum()),
            "judge_invalid": int((ans["verdict"] == "invalid").sum()),
            "median_latency_ms": float(g["latency_ms"].median()),
            "total_tokens": int(g["prompt_tokens"].sum() + g["output_tokens"].sum()),
        }
        out[system] = s
    return out


def generation_significance(df: pd.DataFrame) -> list[dict]:
    ans = df[df.answerable]
    systems = list(dict.fromkeys(ans["system"]))
    out = []
    for i, a in enumerate(systems):
        for b in systems[i + 1:]:
            ca = ans[ans.system == a].set_index("id")["correctness"]
            cb = ans[ans.system == b].set_index("id")["correctness"].reindex(ca.index)
            out.append({"a": a, "b": b, "metric": "answer_correctness (paired bootstrap)",
                        **paired_bootstrap_diff(ca.tolist(), cb.tolist())})
    return out


# ------------------------------------------------------------------------------------------- figures

def _figures(out: Path, retrieval: dict, generation: dict) -> list[str]:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({"font.size": 10, "axes.edgecolor": "#bbbbbb", "axes.labelcolor": "#191919",
                         "xtick.color": "#666666", "ytick.color": "#666666", "axes.spines.top": False,
                         "axes.spines.right": False})
    files = []
    if retrieval:
        fig, ax = plt.subplots(figsize=(6.4, 4))
        for name, s in retrieval.items():
            base = name.split("[")[0]
            ys = [s[f"recall@{k}"] for k in KS]
            ax.plot(range(len(KS)), ys, marker="o", lw=2, ms=6, color=COLORS.get(base), label=name,
                    linestyle="--" if "[" in name else "-")
        ax.set_xticks(range(len(KS)), [f"@{k}" for k in KS])
        ax.set_ylim(0, 1.02)
        ax.set_ylabel("Recall (answerable questions)")
        ax.set_xlabel("Top-k retrieved chunks")
        ax.grid(axis="y", color="#eeeeee")
        ax.set_title("Retrieval: Recall@k by method", loc="left", fontsize=11)
        if len(retrieval) > 1:  # lines often coincide, so a legend rather than end labels
            ax.legend(frameon=False, loc="lower right")
        fig.tight_layout()
        fig.savefig(out / "retrieval_recall_at_k.png", dpi=160)
        plt.close(fig)
        files.append("retrieval_recall_at_k.png")
    if generation:
        metrics = [("answer_correctness", "Answer\ncorrectness"), ("citation_accuracy", "Citation\naccuracy"),
                   ("abstention_on_unanswerable", "Abstains when\nunanswerable"),
                   ("false_abstention_on_answerable", "Abstains when\nanswerable (lower = better)")]
        systems = list(generation)
        width = 0.8 / max(1, len(systems))
        fig, ax = plt.subplots(figsize=(7.6, 4))
        for j, sname in enumerate(systems):
            base = sname.replace("rag-", "") if sname != "closed-book" else "none"
            vals = [generation[sname].get(m, float("nan")) for m, _ in metrics]
            xs = [i + (j - (len(systems) - 1) / 2) * width for i in range(len(metrics))]
            bars = ax.bar(xs, [0 if math.isnan(v) else v for v in vals], width * 0.92, color=COLORS.get(base),
                          label=sname, edgecolor="white", linewidth=1)
            for b, v in zip(bars, vals):
                ax.annotate("n/a" if math.isnan(v) else f"{v:.2f}", (b.get_x() + b.get_width() / 2, b.get_height()),
                            xytext=(0, 2), textcoords="offset points", ha="center", fontsize=7.5, color="#444444")
        ax.set_xticks(range(len(metrics)), [l for _, l in metrics], fontsize=8.5)
        ax.set_ylim(0, 1.1)
        ax.grid(axis="y", color="#eeeeee")
        ax.set_title("Generation: RAG answer quality by retriever", loc="left", fontsize=11)
        ax.legend(frameon=False, ncol=len(systems), loc="upper left", bbox_to_anchor=(0, -0.2), fontsize=8.5)
        fig.tight_layout()
        fig.savefig(out / "generation_metrics.png", dpi=160)
        plt.close(fig)
        files.append("generation_metrics.png")
    return files


# --------------------------------------------------------------------------------------------- report

def _report_md(cfg: dict, summary: dict, figs: list[str]) -> str:
    L: list[str] = [f"# Evaluation report: {cfg['run']}", ""]
    L += [f"- Date: {cfg['date']}", f"- Corpus: {cfg['corpus']['documents']} documents, {cfg['corpus']['chunks']} chunks",
          f"- Gold set: {cfg['gold']['n']} questions ({cfg['gold']['answerable']} answerable, "
          f"{cfg['gold']['unanswerable']} unanswerable; {cfg['gold']['reviewed']} reviewed by a person)",
          f"- Embedding model(s): {', '.join(cfg['embed_models'])}", f"- Answer model: {cfg.get('chat_model') or '-'}; "
          f"judge: {cfg.get('judge_model') or '-'}", f"- k = {cfg['k']}; abstention gate: "
          f"{'on, min cosine ' + str(cfg['min_score']) + ' (dense/hybrid only)' if cfg['use_gate'] else 'off'}", ""]
    if cfg.get("warnings"):
        L += ["**Warnings**", ""] + [f"- {w}" for w in cfg["warnings"]] + [""]

    r = summary.get("retrieval", {})
    if r:
        L += ["## Retrieval (answerable questions)", "",
              "| Method | Recall@1 | Recall@3 | Recall@5 (95% CI) | Recall@10 | Hit@5 | MRR@10 | Median ms |",
              "|---|---|---|---|---|---|---|---|"]
        for name, s in r.items():
            lo, hi = s["recall@5_ci"]
            L.append(f"| {name} | {_fmt(s['recall@1'])} | {_fmt(s['recall@3'])} | {_fmt(s['recall@5'])} "
                     f"({_fmt(lo, 2)}-{_fmt(hi, 2)}) | {_fmt(s['recall@10'])} | {_fmt(s['hit@5'])} | "
                     f"{_fmt(s['mrr@10'])} | {_fmt(s['median_latency_ms'], 1)} |")
        L.append("")
        sig = summary.get("retrieval_tests", [])
        if sig:
            L += ["Paired tests (same questions):", ""]
            for t in sig:
                d = t["recall@5_diff"]
                L.append(f"- {t['a']} vs {t['b']}: Hit@5 McNemar p = {_fmt(t['p_value'])} "
                         f"(only {t['a']}: {t['only_a']}, only {t['b']}: {t['only_b']}); Recall@5 difference "
                         f"{_fmt(d['diff'])} (95% CI {_fmt(d['ci_low'])} to {_fmt(d['ci_high'])})")
            L.append("")
    cal = summary.get("gate_calibration", {})
    if cal:
        L += ["## Abstention threshold calibration (top-1 cosine)", "",
              "| Retriever | Suggested threshold | Balanced acc. | Answerable kept | Unanswerable gated |", "|---|---|---|---|---|"]
        for name, b in cal.items():
            L.append(f"| {name} | {b['threshold']} | {b['balanced_accuracy']} | {b['answerable_kept']} | {b['unanswerable_gated']} |")
        L += ["", "Fitted on this same gold set, so optimistic. Use it to set ABSTAIN_MIN_SCORE, then confirm on held-out questions.", ""]

    g = summary.get("generation", {})
    if g:
        L += ["## Generation", "",
              "| System | Correctness (95% CI) | Correct when answered | Token F1 | Citation accuracy | Citation coverage | "
              "Abstain: unanswerable | Abstain: answerable | Abstention rate | Median ms |",
              "|---|---|---|---|---|---|---|---|---|---|"]
        for name, s in g.items():
            lo, hi = s["answer_correctness_ci"]
            L.append(f"| {name} | {_fmt(s['answer_correctness'])} ({_fmt(lo, 2)}-{_fmt(hi, 2)}) | "
                     f"{_fmt(s['correctness_when_answered'])} | {_fmt(s['token_f1'])} | {_fmt(s['citation_accuracy'])} | "
                     f"{_fmt(s['citation_coverage'])} | {_fmt(s['abstention_on_unanswerable'])} | "
                     f"{_fmt(s['false_abstention_on_answerable'])} | {_fmt(s['abstention_rate'])} | "
                     f"{_fmt(s['median_latency_ms'], 0)} |")
        L.append("")
        for t in summary.get("generation_tests", []):
            L.append(f"- {t['a']} vs {t['b']}: correctness difference {_fmt(t['diff'])} "
                     f"(95% CI {_fmt(t['ci_low'])} to {_fmt(t['ci_high'])}, n = {t['n']})")
        L += ["", "Abstention rate here counts both the retrieval gate and the model saying NOT_FOUND. The gate applies to "
              "dense and hybrid only (BM25 scores have no fixed scale), so rag-bm25 relies on the model alone.", ""]
    cats = summary.get("by_category")
    if cats:
        L += ["## By category (Recall@5 / answer correctness)", "", cats, ""]
    for f in figs:
        L += [f"![{f}]({f})", ""]
    L += ["## Metric definitions", "", "See docs/EVALUATION.md. Small gold sets give wide confidence intervals: "
          "treat differences whose interval includes 0 as not established."]
    return "\n".join(L)


def _by_category(rdf: pd.DataFrame | None, gdf: pd.DataFrame | None) -> str:
    parts = []
    if rdf is not None and not rdf.empty and rdf["category"].astype(bool).any():
        t = rdf[rdf.answerable].pivot_table(index="category", columns="system", values="recall@5", aggfunc="mean")
        parts.append("Recall@5\n\n" + t.round(3).to_markdown())
    if gdf is not None and not gdf.empty and gdf["category"].astype(bool).any():
        t = gdf[gdf.answerable].pivot_table(index="category", columns="system", values="correctness", aggfunc="mean")
        parts.append("Answer correctness\n\n" + t.round(3).to_markdown())
    return "\n\n".join(parts)


# ------------------------------------------------------------------------------------------- entry

def run_evaluation(engine: Engine, gold: list[GoldItem], *, systems: list[str], k: int, judge: Judge | None,
                   retrieval_only: bool = False, embed_models: list[str] | None = None, use_gate: bool = True,
                   with_closed_book: bool = False, name: str | None = None, log=print) -> Path:
    settings = engine.settings
    run = name or time.strftime("run_%Y%m%d_%H%M%S")
    out = settings.reports_dir / run
    out.mkdir(parents=True, exist_ok=True)

    warnings = validate_gold(gold, engine.chunks)
    unreviewed = sum(not g.reviewed for g in gold)
    if unreviewed:
        warnings.insert(0, f"{unreviewed} of {len(gold)} gold questions are not marked reviewed=yes: "
                           f"check them before reporting these numbers")
    if engine.dense.encoder.name == "hashing":
        warnings.insert(0, "EMBED_MODEL=hashing is a test stand-in, not a semantic model: do not report these numbers")
    for w in warnings[:15]:
        log(f"  ! {w}")

    # --- retrieval: the three methods, plus dense/hybrid for each extra embedding model (model comparison)
    retrievers: dict[str, Retriever] = {"bm25": engine.bm25, "dense": engine.dense, "hybrid": engine.hybrid}
    models = [engine.dense.encoder.name]
    for m in embed_models or []:
        if m == engine.dense.encoder.name:
            continue
        log(f"  loading comparison model {m}")
        d = DenseRetriever(engine.chunks, get_encoder(m), settings.index_dir, log=log)
        retrievers[f"dense[{m.split('/')[-1]}]"] = d
        retrievers[f"hybrid[{m.split('/')[-1]}]"] = HybridRetriever(engine.bm25, d, settings.rrf_k, settings.hybrid_candidates)
        models.append(m)
    log("Retrieval ...")
    rdf = run_retrieval(gold, retrievers, log)
    rdf.to_csv(out / "retrieval_per_question.csv", index=False, encoding="utf-8-sig")
    summary: dict = {
        "retrieval": summarize_retrieval(rdf),
        "retrieval_tests": retrieval_significance(rdf),
        "gate_calibration": calibrate_gate(rdf),
    }

    gdf = None
    if not retrieval_only:
        if engine.llm is None:
            warnings.append(f"Generation skipped: {engine.llm_error}")
            log(f"  ! Generation skipped: {engine.llm_error}")
        else:
            gen_systems = list(systems) + (["none"] if with_closed_book else [])
            log("Generation ...")
            gdf = run_generation(engine, gold, gen_systems, k, judge, use_gate, log)
            gdf.to_csv(out / "generation_per_question.csv", index=False, encoding="utf-8-sig")
            summary["generation"] = summarize_generation(gdf)
            summary["generation_tests"] = generation_significance(gdf)

    try:
        summary["by_category"] = _by_category(rdf, gdf)
    except ImportError:  # DataFrame.to_markdown needs `tabulate`
        summary["by_category"] = ""

    manifest = load_manifest(settings)
    cfg = {
        "run": run, "date": time.strftime("%Y-%m-%d %H:%M"),
        "corpus": {"documents": len({c.doc_id for c in engine.chunks}), "chunks": len(engine.chunks),
                   "chunking": manifest.get("chunking")},
        "gold": {"path": str(settings.gold_path), "n": len(gold), "answerable": sum(g.answerable for g in gold),
                 "unanswerable": sum(not g.answerable for g in gold), "reviewed": sum(g.reviewed for g in gold)},
        "embed_models": models, "chat_model": getattr(engine.llm, "models", [""])[0] if engine.llm else "",
        "judge_model": settings.effective_judge_model if judge else "", "k": k, "use_gate": use_gate,
        "min_score": settings.min_dense_score, "systems": systems, "retrieval_only": retrieval_only,
        "warnings": warnings,
    }
    (out / "config.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    (out / "summary.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    figs = _figures(out, summary["retrieval"], summary.get("generation", {}))
    (out / "report.md").write_text(_report_md(cfg, summary, figs), encoding="utf-8")

    latest = settings.reports_dir / "latest"
    if latest.exists():
        for f in latest.iterdir():
            if f.is_file():
                f.unlink()
    latest.mkdir(parents=True, exist_ok=True)
    for f in out.iterdir():
        if f.is_file():
            shutil.copy2(f, latest / f.name)
    return out
