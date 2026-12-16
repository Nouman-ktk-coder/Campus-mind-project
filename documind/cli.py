"""Command line: python -m documind.cli <command> [options]

  ingest        read data/raw -> data/processed/chunks.jsonl (+ builds the dense index)
  ask           answer one question from the terminal
  draft-gold    draft eval/gold_draft.csv from your corpus with the LLM (review it, save as eval/gold.csv)
  eval          retrieval + generation evaluation -> reports/<run>/ and reports/latest/
  robustness    Recall@5 under question perturbations -> reports/robustness/
  stats         corpus statistics
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .config import get_settings


def _engine(args, reingest=False):
    from .engine import build_engine

    return build_engine(get_settings(), embed_model=getattr(args, "embed_model", None), reingest=reingest)


def cmd_ingest(args) -> None:
    eng = _engine(args, reingest=True)
    print(f"Done: {len({c.doc_id for c in eng.chunks})} documents, {len(eng.chunks)} chunks. "
          f"Dense index: {eng.dense.encoder.name}.")


def cmd_ask(args) -> None:
    eng = _engine(args)
    a = eng.pipeline.answer(args.question, retriever=args.retriever, k=args.k)
    if a.abstain_reason == "no_llm":
        print(f"(no LLM: {eng.llm_error}) Top passages:")
    elif a.abstained:
        print(f"ABSTAINED ({a.abstain_reason}, confidence={a.confidence}): {a.text}")
    else:
        print(a.text)
    print("\nSources:")
    for i, r in enumerate(a.retrieved, start=1):
        cited = "*" if any(c.number == i for c in a.citations) else " "
        print(f" {cited}[{i}] {r.chunk.citation_label}  (score {r.score:.3f})")


def cmd_draft_gold(args) -> None:
    from .eval.draft_gold import draft_gold
    from .eval.gold import write_gold

    eng = _engine(args)
    if eng.llm is None:
        sys.exit(f"draft-gold needs Gemini: {eng.llm_error}")
    out = get_settings().gold_path.with_name(args.out)
    if out.resolve() == get_settings().gold_path.resolve():
        sys.exit("Refusing to overwrite the reviewed gold set; choose another --out name.")
    rows = draft_gold(eng, eng.llm, args.answerable, args.unanswerable, args.seed)
    write_gold(rows, out)
    print(f"Wrote {len(rows)} draft questions to {out}. Review every row (fix wording, answers, pages; set reviewed=yes), "
          f"then save it as {get_settings().gold_path.name}.")


def cmd_eval(args) -> None:
    from .eval.gold import load_gold
    from .eval.judge import LLMJudge
    from .eval.runner import run_evaluation
    from .llm import GeminiLLM, LLMUnavailable

    settings = get_settings()
    if args.min_score is not None:
        settings.min_dense_score = args.min_score
    from .engine import build_engine

    eng = build_engine(settings, embed_model=args.embed_model)
    gold = load_gold(settings.gold_path if not args.gold else Path(args.gold))
    if args.require_reviewed:
        gold = [g for g in gold if g.reviewed]
    if args.limit:
        gold = gold[: args.limit]
    if not gold:
        sys.exit("No gold questions to evaluate.")
    judge = None
    if not args.retrieval_only and eng.llm is not None:
        try:
            judge = LLMJudge(GeminiLLM(settings, model=settings.effective_judge_model))
        except LLMUnavailable as exc:
            print(f"Judge unavailable ({exc}); correctness will be token-F1 only.")
    out = run_evaluation(
        eng, gold, systems=args.systems.split(","), k=args.k or settings.top_k, judge=judge,
        retrieval_only=args.retrieval_only, embed_models=[m for m in (args.embed_models or "").split(",") if m],
        use_gate=not args.no_gate, with_closed_book=args.with_closed_book, name=args.name,
    )
    print(f"\nReport: {out / 'report.md'}  (also copied to {settings.reports_dir / 'latest'})")


def cmd_robustness(args) -> None:
    from .eval.gold import load_gold
    from .eval.robustness import run_robustness

    settings = get_settings()
    eng = _engine(args)
    gold = load_gold(settings.gold_path)
    out = run_robustness(gold, eng.retrievers, settings.reports_dir, llm=eng.llm if args.paraphrase else None)
    print(f"\nReport: {out / 'robustness.md'}")


def cmd_stats(args) -> None:
    from .ingest import load_manifest

    m = load_manifest(get_settings())
    if not m:
        sys.exit("No manifest yet. Run: python -m documind.cli ingest")
    print(f"Built {m['built_at']}: {m['total_chunks']} chunks")
    for d in m["documents"]:
        warn = f"  ({len(d.get('warnings', []))} warnings)" if d.get("warnings") else ""
        print(f"  {d['doc_id']}: {d.get('pages') or '-'} pages, {d.get('chunks', 0)} chunks{warn}")


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="documind", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("ingest", help="ingest data/raw and build the index")
    s.add_argument("--embed-model")
    s.set_defaults(func=cmd_ingest)

    s = sub.add_parser("ask", help="ask one question")
    s.add_argument("question")
    s.add_argument("--retriever", default="dense", choices=["bm25", "dense", "hybrid"])
    s.add_argument("--k", type=int)
    s.add_argument("--embed-model")
    s.set_defaults(func=cmd_ask)

    s = sub.add_parser("draft-gold", help="draft a gold set for review")
    s.add_argument("--answerable", type=int, default=40)
    s.add_argument("--unanswerable", type=int, default=15)
    s.add_argument("--seed", type=int, default=7)
    s.add_argument("--out", default="gold_draft.csv")
    s.add_argument("--embed-model")
    s.set_defaults(func=cmd_draft_gold)

    s = sub.add_parser("eval", help="run the evaluation")
    s.add_argument("--systems", default="bm25,dense,hybrid", help="retrievers to put under RAG (comma-separated)")
    s.add_argument("--retrieval-only", action="store_true", help="skip generation (no LLM cost)")
    s.add_argument("--with-closed-book", action="store_true", help="add the LLM-without-documents baseline")
    s.add_argument("--embed-model", help="main embedding model (default: EMBED_MODEL)")
    s.add_argument("--embed-models", help="extra embedding models to compare on retrieval, comma-separated")
    s.add_argument("--k", type=int)
    s.add_argument("--min-score", type=float, help="override ABSTAIN_MIN_SCORE")
    s.add_argument("--no-gate", action="store_true", help="disable the retrieval-score abstention gate")
    s.add_argument("--gold", help="gold CSV (default eval/gold.csv)")
    s.add_argument("--require-reviewed", action="store_true", help="only use rows marked reviewed=yes")
    s.add_argument("--limit", type=int, help="first N questions only (quick check)")
    s.add_argument("--name", help="run folder name under reports/")
    s.set_defaults(func=cmd_eval)

    s = sub.add_parser("robustness", help="retrieval robustness under question perturbations")
    s.add_argument("--paraphrase", action="store_true", help="also test LLM paraphrases (uses Gemini)")
    s.add_argument("--embed-model")
    s.set_defaults(func=cmd_robustness)

    s = sub.add_parser("stats", help="corpus statistics")
    s.set_defaults(func=cmd_stats)

    args = p.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
