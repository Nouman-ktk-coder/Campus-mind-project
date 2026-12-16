"""Metric definitions (see docs/EVALUATION.md for the reasoning behind each one)."""
from __future__ import annotations

import math
import random
from typing import Callable, Sequence

from ..schema import Answer, Chunk
from .gold import GoldItem

KS = (1, 3, 5, 10)


# ------------------------------------------------------------------------------------------- retrieval

def retrieval_metrics(item: GoldItem, ranked: list[Chunk]) -> dict:
    """Recall@k = share of the item's evidence units found in the top k. Hit@k = at least one relevant chunk
    in the top k. RR = 1 / rank of the first relevant chunk (0 if none in the top 10)."""
    units = item.units()
    out: dict = {}
    for k in KS:
        top = ranked[:k]
        covered = item.units_covered(top)
        out[f"recall@{k}"] = len(covered) / len(units) if units else float("nan")
        out[f"hit@{k}"] = float(any(item.is_relevant(c) for c in top))
    rr = 0.0
    for rank, c in enumerate(ranked[:10], start=1):
        if item.is_relevant(c):
            rr = 1.0 / rank
            break
    out["rr"] = rr
    out["first_relevant_rank"] = int(1 / rr) if rr else None
    return out


# ------------------------------------------------------------------------------------------ generation

def citation_metrics(item: GoldItem, answer: Answer) -> dict:
    """Citation accuracy = share of the answer's (valid) cited passages that contain the gold evidence.
    Only defined for answerable questions that were answered with at least one citation."""
    valid = answer.cited_chunks
    n_cited = len({c.number for c in answer.citations})
    out = {
        "n_citations": n_cited,
        "n_invalid_citations": len(answer.invalid_citations),
        "has_citation": float(bool(valid)),
        "citation_precision": float("nan"),
        "citation_hit": float("nan"),
    }
    if item.answerable and not answer.abstained and valid:
        rel = [item.is_relevant(c) for c in valid]
        out["citation_precision"] = sum(rel) / len(rel)
        out["citation_hit"] = float(any(rel))
    return out


def judge_score(verdict: str) -> float:
    return {"correct": 1.0, "partially_correct": 0.5, "partial": 0.5, "incorrect": 0.0}.get(verdict, float("nan"))


# ------------------------------------------------------------------------------------------ statistics

def nanmean(xs: Sequence[float]) -> float:
    vals = [x for x in xs if x is not None and not (isinstance(x, float) and math.isnan(x))]
    return sum(vals) / len(vals) if vals else float("nan")


def bootstrap_ci(xs: Sequence[float], n: int = 2000, alpha: float = 0.05, seed: int = 0) -> tuple[float, float]:
    """Percentile bootstrap CI of the mean. With a few dozen questions, these intervals are wide: report them."""
    vals = [x for x in xs if x is not None and not (isinstance(x, float) and math.isnan(x))]
    if len(vals) < 2:
        return (float("nan"), float("nan"))
    rng = random.Random(seed)
    means = sorted(sum(rng.choice(vals) for _ in vals) / len(vals) for _ in range(n))
    return means[int(alpha / 2 * n)], means[int((1 - alpha / 2) * n) - 1]


def paired_bootstrap_diff(a: Sequence[float], b: Sequence[float], n: int = 2000, seed: int = 0) -> dict:
    """Mean(a - b) over paired questions with a 95% CI and the share of resamples where a <= b."""
    pairs = [(x, y) for x, y in zip(a, b) if not (math.isnan(x) or math.isnan(y))]
    if len(pairs) < 2:
        return {"diff": float("nan"), "ci_low": float("nan"), "ci_high": float("nan"), "p_one_sided": float("nan"), "n": len(pairs)}
    diffs = [x - y for x, y in pairs]
    rng = random.Random(seed)
    boots = sorted(sum(rng.choice(diffs) for _ in diffs) / len(diffs) for _ in range(n))
    return {
        "diff": sum(diffs) / len(diffs),
        "ci_low": boots[int(0.025 * n)],
        "ci_high": boots[int(0.975 * n) - 1],
        "p_one_sided": sum(d <= 0 for d in boots) / n,
        "n": len(pairs),
    }


def mcnemar_exact(a: Sequence[float], b: Sequence[float]) -> dict:
    """Exact McNemar test on paired binary outcomes (e.g. Hit@5 of two retrievers on the same questions)."""
    only_a = sum(1 for x, y in zip(a, b) if x >= 0.5 > y)
    only_b = sum(1 for x, y in zip(a, b) if y >= 0.5 > x)
    m = only_a + only_b
    if m == 0:
        return {"only_a": 0, "only_b": 0, "p_value": 1.0}
    tail = sum(math.comb(m, i) for i in range(0, min(only_a, only_b) + 1)) / 2 ** m
    return {"only_a": only_a, "only_b": only_b, "p_value": min(1.0, 2 * tail)}


def best_threshold(pos: Sequence[float], neg: Sequence[float]) -> dict:
    """Threshold on top-1 similarity that best separates answerable (pos) from unanswerable (neg) questions,
    by balanced accuracy. Fit on the same gold set it is reported on, so it is optimistic: say so."""
    if not pos or not neg:
        return {}
    cands = sorted(set(pos) | set(neg))
    best, best_bal = None, -1.0
    for i in range(len(cands)):
        t = cands[i] if i == 0 else (cands[i - 1] + cands[i]) / 2
        tpr = sum(p >= t for p in pos) / len(pos)
        tnr = sum(n < t for n in neg) / len(neg)
        bal = (tpr + tnr) / 2
        if bal > best_bal + 1e-9:  # ties keep the lower threshold (fewer answerable questions gated)
            best_bal = bal
            best = {"threshold": round(t, 4), "balanced_accuracy": round(bal, 4), "answerable_kept": round(tpr, 4),
                    "unanswerable_gated": round(tnr, 4)}
    return best or {}


def summarize(rows: list[dict], key: str, fn: Callable[[list[float]], float] = nanmean) -> float:
    return fn([r.get(key, float("nan")) for r in rows])
