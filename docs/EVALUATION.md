# Evaluation protocol

## Research question

How do **keyword retrieval** (BM25), **embedding retrieval** (sentence-transformers + FAISS) and the
**RAG answers** generated on top of each compare for questions about university policies and course documents?

Hypotheses to test (state before running, then report whether the data support them):

- **H1.** Embedding retrieval has a higher Recall@5 than BM25 when students use different words from the
  documents ("barred from the final" vs "eligibility for the final examination").
- **H2.** BM25 is at least as good as embeddings for questions that contain exact identifiers (course codes
  such as "CS-101", form names, grade letters, percentages).
- **H3.** Hybrid retrieval (RRF) is at least as good as the better of the two on Recall@5.
- **H4.** RAG answer correctness and citation accuracy follow retrieval Recall@5: the better retriever gives
  better answers, and all RAG systems beat the closed-book baseline (LLM without documents).
- **H5.** An abstention threshold can raise abstention on unanswerable questions without much false
  abstention on answerable ones.

## Systems compared

| System | Retrieval | Generation |
|---|---|---|
| `bm25` / `dense` / `hybrid` | top 10 passages | none (retrieval metrics only) |
| `rag-bm25` | BM25 top k | Gemini, grounded prompt, model abstention only |
| `rag-dense` | dense top k | Gemini + similarity gate (`ABSTAIN_MIN_SCORE`) |
| `rag-hybrid` | RRF top k | Gemini + similarity gate |
| `closed-book` | none | Gemini without documents (`--with-closed-book`) |

Everything else is held constant: the same chunks, k, prompt, answer model, temperature and judge. The gate
applies only where there is a similarity on a fixed scale (cosine); BM25 scores are unbounded. To compare the
models' own abstention without the gate, run `eval --no-gate`.

## Gold set

`eval/gold.csv`, one row per question (column reference in `documind/eval/gold.py`).

- **Size:** at least 50 questions; 60 to 80 if possible. With 50 questions a 95% CI on a proportion reaches
  about 0.14 either side of the estimate, so only large differences will be clear.
- **Mix:** about 70% answerable, 30% unanswerable. Spread questions across documents and categories
  (attendance, exams, grading, fees, admission, conduct, course assessment, deadlines).
- **Evidence:** for each answerable question record the document, the page(s) and a short verbatim quote
  (`evidence`). Retrieval relevance uses the quote when present, otherwise the pages.
- **Drafting:** `python -m documind.cli draft-gold` drafts questions from random passages and checks each
  evidence quote is verbatim. Drafted unanswerable questions are checked against the top passages.
- **Review checklist (every row):**
  1. Is the question something a student would actually ask, in a student's words?
  2. Reword questions that copy the passage's exact terms. Questions drafted from a passage favour BM25 (a
     known bias). Keep a mix: some with the document's terms, some paraphrased. Optionally record which in
     `category`, e.g. `fees-paraphrased`.
  3. Is `gold_answer` correct and complete according to the document? Are `gold_pages` right?
  4. For unanswerable rows: search the PDFs yourself (Ctrl+F) to confirm nothing answers them.
  5. Set `reviewed` to `yes`. Use `eval --require-reviewed` for reported numbers.
- **Held-out split (recommended):** keep 20% of questions aside. Tune chunk size, k and the threshold on the
  rest, then report once on the held-out part.

## Metrics

All retrieval metrics are computed on **answerable** questions only.

| Metric | Definition |
|---|---|
| **Recall@k** | Share of a question's evidence units (each quote, else each gold page) found in the top k passages, averaged over questions. Recall@5 is the headline retrieval metric. |
| Hit@k | 1 if any of the top k passages is relevant, else 0 (averaged). |
| MRR@10 | Mean of 1 / rank of the first relevant passage (0 if none in the top 10). |
| **Citation accuracy** | For answered (not abstained) answerable questions: share of the passages the answer cites that are relevant (contain the gold evidence / are on a gold page). Averaged over answers with at least one citation. |
| Citation coverage | Share of answered questions whose answer has at least one valid citation. |
| Invalid citation rate | Share of answers that cite a number with no matching source. |
| **Answer correctness** | LLM judge compares the answer with `gold_answer`: correct = 1, partially correct = 0.5, incorrect = 0. An abstention on an answerable question scores 0. Averaged over all answerable questions. |
| Correct when answered | The same, over answerable questions the system did not abstain on. |
| Token F1 | SQuAD-style overlap of stemmed content words between answer and gold answer: a judge-free check. |
| **Abstention rate** | Share of all questions where the system abstained (gate or model NOT_FOUND). Reported split into: |
| Abstains when unanswerable | Higher is better (correct refusals). 1 minus this is the hallucination rate on unanswerable questions. |
| Abstains when answerable | Lower is better (false refusals). |

## Statistics

- **95% confidence intervals:** percentile bootstrap (2,000 resamples) for Recall@5 and answer correctness.
- **Retrieval comparison:** exact McNemar test on paired Hit@5 outcomes, plus a paired bootstrap of the
  Recall@5 difference.
- **Generation comparison:** paired bootstrap of the correctness difference between systems.
- **Threshold:** the run suggests the cosine threshold with the best balanced accuracy between answerable and
  unanswerable questions. It is fitted on the evaluation questions, so confirm it on held-out questions.
- With several pairwise comparisons, treat p-values near 0.05 with caution (Bonferroni: 3 retrieval pairs ->
  0.017).

## Procedure

```powershell
python -m documind.cli ingest
python -m documind.cli eval --retrieval-only --require-reviewed --name retrieval_baseline
# set ABSTAIN_MIN_SCORE from the suggestion (or keep the default), then:
python -m documind.cli eval --require-reviewed --with-closed-book --name main
python -m documind.cli robustness --paraphrase
python -m documind.cli eval --retrieval-only --require-reviewed --embed-models BAAI/bge-small-en-v1.5,intfloat/e5-small-v2 --name model_comparison
```

Every Gemini response is cached in `data/cache/llm/`, so re-running a report costs nothing and gives the same
numbers. Delete the cache to re-sample.

## Reporting

Use `reports/<run>/report.md` as the basis: the retrieval table (Recall@1/3/5/10, Hit@5, MRR, CI), the
generation table, significance tests, per-category tables, both figures and the robustness table. For the
discussion, read `generation_per_question.csv` and `retrieval_per_question.csv` and classify failures:

- retrieval miss (no relevant passage in the top k),
- retrieved but not used or mis-read by the model,
- wrong citation (right fact, wrong passage),
- unjustified abstention (gate threshold too high, or the model too cautious),
- answered an unanswerable question (hallucination),
- gold-set error (fix the gold set and re-run).

Spot-check at least 20 judge verdicts by hand and report the agreement rate.

## Threats to validity

Single corpus and university; small gold set; questions drafted from passages (lexical bias towards BM25,
reduced by rewording at review); the same model family answers and judges; one run at temperature 0.1
(cached); chunking choices affect all retrievers. See `LIMITATIONS.md`.
