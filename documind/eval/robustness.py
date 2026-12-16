"""Robustness testing (stretch goal): how much retrieval quality drops when the same question is asked differently.

Perturbations are deterministic (seeded) so runs are comparable; the optional `paraphrase` variant uses the LLM
to reword each question with different vocabulary, which is where keyword search is expected to suffer most.
"""
from __future__ import annotations

import random
import re
import string
import time
from pathlib import Path

import pandas as pd

from ..llm import LLM
from ..retrieval.base import Retriever
from ..text import STOPWORDS
from .gold import GoldItem
from .metrics import bootstrap_ci, nanmean, retrieval_metrics


def typos(q: str, rng: random.Random, n: int = 2) -> str:
    """Swap two inner letters in up to n words of 5+ letters ("attendance" -> "attnedance")."""
    words = q.split()
    idx = [i for i, w in enumerate(words) if len(w.strip(string.punctuation)) >= 5]
    for i in rng.sample(idx, min(n, len(idx))):
        w = words[i]
        j = rng.randrange(1, len(w) - 2)
        words[i] = w[:j] + w[j + 1] + w[j] + w[j + 2:]
    return " ".join(words)


def lowercase_no_punct(q: str) -> str:
    return re.sub(r"[^\w\s%]", "", q.lower())


def keywords_only(q: str) -> str:
    """What students often type into a search box: content words only."""
    return " ".join(w for w in re.findall(r"[\w%]+", q.lower()) if w not in STOPWORDS)


def verbose(q: str) -> str:
    return f"Hi, I'm a student here and I'm a bit confused about something. {q} Thanks in advance for the help!"


PARAPHRASE_SYSTEM = ("Rewrite the student's question so it asks for exactly the same information using different words: "
                     "replace the key terms with synonyms or everyday phrasing a student might use, keep it one question, "
                     "do not answer it. Reply with the rewritten question only.")


def make_variants(item: GoldItem, seed: int, llm: LLM | None) -> dict[str, str]:
    rng = random.Random(f"{seed}:{item.id}")
    v = {
        "original": item.question,
        "typos": typos(item.question, rng),
        "lowercase_no_punct": lowercase_no_punct(item.question),
        "keywords_only": keywords_only(item.question),
        "verbose": verbose(item.question),
    }
    if llm is not None:
        v["paraphrase"] = llm.generate(PARAPHRASE_SYSTEM, item.question, temperature=0.0).text.strip().strip('"')
    return v


def run_robustness(gold: list[GoldItem], retrievers: dict[str, Retriever], reports_dir: Path, llm: LLM | None = None,
                   seed: int = 13, log=print) -> Path:
    items = [g for g in gold if g.answerable]
    rows = []
    for it in items:
        for variant, q in make_variants(it, seed, llm).items():
            for name, r in retrievers.items():
                ranked = [x.chunk for x in r.retrieve(q, 10)]
                m = retrieval_metrics(it, ranked)
                rows.append({"id": it.id, "variant": variant, "system": name, "question": q,
                             "recall@5": m["recall@5"], "hit@5": m["hit@5"], "rr": m["rr"]})
    df = pd.DataFrame(rows)
    out = reports_dir / "robustness"
    out.mkdir(parents=True, exist_ok=True)
    df.to_csv(out / "robustness_per_question.csv", index=False, encoding="utf-8-sig")

    summary = []
    for (system, variant), g in df.groupby(["system", "variant"], sort=False):
        base = df[(df.system == system) & (df.variant == "original")].set_index("id")["recall@5"]
        cur = g.set_index("id")["recall@5"].reindex(base.index)
        lo, hi = bootstrap_ci(g["recall@5"].tolist())
        summary.append({"system": system, "variant": variant, "recall@5": nanmean(g["recall@5"].tolist()),
                        "ci_low": lo, "ci_high": hi, "drop_vs_original": nanmean((base - cur).tolist()),
                        "mrr@10": nanmean(g["rr"].tolist()), "n": len(g)})
    sdf = pd.DataFrame(summary)
    sdf.to_csv(out / "robustness_summary.csv", index=False, encoding="utf-8-sig")
    pivot = sdf.pivot(index="variant", columns="system", values="recall@5")
    lines = [f"# Robustness: Recall@5 under question perturbations ({time.strftime('%Y-%m-%d %H:%M')})", "",
             f"{len(items)} answerable questions, seed {seed}. Paraphrases {'by LLM' if llm else 'not run (no LLM)'}.", ""]
    try:
        lines.append(pivot.round(3).to_markdown())
    except ImportError:
        lines.append(pivot.round(3).to_string())
    lines += ["", "Drop vs original (positive = worse):", ""]
    drop = sdf.pivot(index="variant", columns="system", values="drop_vs_original")
    try:
        lines.append(drop.round(3).to_markdown())
    except ImportError:
        lines.append(drop.round(3).to_string())
    (out / "robustness.md").write_text("\n".join(lines), encoding="utf-8")
    log(pivot.round(3).to_string())
    return out
