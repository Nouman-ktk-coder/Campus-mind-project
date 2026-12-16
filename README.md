# DocuMind: University Policy & Course-Document Assistant

A student asks a question about university rules or a course ("How many classes can I miss before I'm barred
from the final?") and gets a short answer with numbered citations. Each citation opens the exact passage and
the original PDF page with that passage highlighted, so the answer can be checked. If the documents do not
cover the question, the assistant says so instead of guessing.

The project also answers a research question: **how do keyword retrieval (BM25), embedding retrieval
(sentence-transformers + FAISS) and the RAG answers built on each compare?** It measures Recall@5,
citation accuracy, answer correctness and abstention rate.

> The original Node/Express/React version of DocuMind is kept, unchanged, in `legacy-node/`.

## Product brief coverage

| Brief | Where it is |
|---|---|
| RAG, embeddings, retrieval | `documind/retrieval/` (BM25, dense, hybrid), `documind/rag.py` |
| Data: university handbooks and course outlines | `data/raw/` (PDF, DOCX, MD, TXT), `documind/ingest.py` |
| Compare keyword vs embedding retrieval vs RAG answer quality | `python -m documind.cli eval`, `docs/EVALUATION.md` |
| Recall@5, citation accuracy, answer correctness, abstention rate | `documind/eval/metrics.py`, `runner.py` |
| Streamlit, Python, FAISS, sentence-transformers | `app.py`, `views/`, `documind/retrieval/dense.py` |
| Live demo: cited, verifiable answer | Ask page (passage + original page view) |
| MVP: ingestion, baseline, evaluation, interface, limitations | sections below, `docs/LIMITATIONS.md` |
| Stretch: robustness, explainability, model comparison | `cli robustness`, "How this answer was found" panel, `eval --embed-models` |

## How it works

```
data/raw/*.pdf|docx|md|txt
   |  ingest.py: text per page, running headers/footers removed, headings detected (font size / numbering),
   |             chunks of <= 900 chars that never cross a heading, 150-char sentence overlap
   v
data/processed/chunks.jsonl  (doc, pages, section, text)
   |
   +--> BM25 (rank_bm25, stemmed tokens) ......... keyword baseline
   +--> all-MiniLM-L6-v2 -> FAISS IndexFlatIP .... embedding retrieval (cosine)
   +--> Reciprocal Rank Fusion of both ........... hybrid
   v
top-k passages --(best cosine < ABSTAIN_MIN_SCORE?)--> "I couldn't find this" (no LLM call)
   v
Gemini: answer ONLY from the numbered sources, cite [n], reply NOT_FOUND if they don't answer
   v
answer + citations -> each [n] links to the passage and the highlighted PDF page
                    + per-sentence support check (explainability)
```

## Setup (Windows, PowerShell)

```powershell
cd "D:\Projects\RAG DocuMind"
py -3.11 -m venv .venv            # Python 3.10+ works
.venv\Scripts\Activate.ps1
pip install -r requirements.txt   # includes PyTorch for sentence-transformers (a few hundred MB)
copy .env.example .env            # skip if .env exists; set GEMINI_API_KEY
```

Your existing root `.env` already has `GEMINI_API_KEY` and the Gemini model names, which the Python app reads.
Its other Node settings are ignored. The first run downloads the embedding model from Hugging Face (~90 MB).

## Workflow

```powershell
# 1. Data: put public or permissioned handbooks / regulations / course outlines in data\raw\
#    (subfolders are fine, e.g. data\raw\handbooks\, data\raw\outlines\)
python -m documind.cli ingest            # extract, chunk, embed, index; prints warnings (e.g. scanned pages)
python -m documind.cli stats

# 2. Baseline check from the terminal
python -m documind.cli ask "What is the minimum attendance to sit the final exam?" --retriever bm25
python -m documind.cli ask "What is the minimum attendance to sit the final exam?" --retriever dense

# 3. Gold set: draft with Gemini, then REVIEW every row and save as eval\gold.csv
python -m documind.cli draft-gold --answerable 45 --unanswerable 15
#    -> eval\gold_draft.csv  (columns explained in documind/eval/gold.py and docs/EVALUATION.md)

# 4. Evaluation
python -m documind.cli eval --retrieval-only          # free: Recall@k, MRR, threshold suggestion
python -m documind.cli eval --with-closed-book        # + RAG answers, judge, citations, abstention
#    -> reports\<run>\report.md (tables, CIs, significance tests, charts) and reports\latest\

# 5. Stretch goals
python -m documind.cli robustness --paraphrase        # typos, keywords-only, verbose, LLM paraphrase
python -m documind.cli eval --retrieval-only --embed-models BAAI/bge-small-en-v1.5,intfloat/e5-small-v2

# 6. Interface
streamlit run app.py                                  # http://localhost:8501
```

## Live demonstration script (about 3 minutes)

1. **Documents** page: show the corpus (documents, pages, passages) and any ingestion warnings.
2. **Ask** page, method *Hybrid*: ask a question from the gold set. Open citation [1], switch on
   *Show original page*: the passage is highlighted on the real page.
3. Open **How this answer was found**: BM25 and cosine scores per passage, the matched words, and the
   per-sentence support check.
4. Ask the same question with *Keywords (BM25)* and *Embeddings*, using different words from the document
   (e.g. "barred from the exam" vs "eligibility for the final examination"): the retrieved passages change.
5. Ask something the documents do not cover (e.g. parking): the assistant abstains and says why.
6. **Evaluation** page: Recall@5 by method, RAG answer metrics, robustness table.

## Configuration

All settings are environment variables (see `.env.example`). The ones you are most likely to change:

| Variable | Default | Meaning |
|---|---|---|
| `EMBED_MODEL` | `sentence-transformers/all-MiniLM-L6-v2` | embedding model (index cached per model) |
| `CHUNK_MAX_CHARS` / `CHUNK_OVERLAP_CHARS` | 900 / 150 | chunk size; re-run `ingest` after changing |
| `RETRIEVAL_TOP_K` | 5 | passages given to the model |
| `ABSTAIN_MIN_SCORE` | 0.30 | abstain below this best cosine (dense, hybrid); calibrate with `eval` |
| `GEMINI_CHAT_MODEL` / `GEMINI_JUDGE_MODEL` | gemini-3.6-flash / same | answer and judge models |

## Project layout

```
app.py                   Streamlit entry point (pages in views/)
views/                   ask.py, documents.py, evaluation.py
documind/
  config.py              settings from .env
  ingest.py              PDF/DOCX/MD/TXT -> page- and section-aware chunks
  embeddings.py          sentence-transformers encoder (+ a hashing stand-in used only by tests)
  retrieval/             bm25.py, dense.py (FAISS), hybrid.py (RRF)
  prompts.py, llm.py     grounded-answer prompt; Gemini client with retries, fallback, disk cache
  rag.py, citations.py   pipeline, abstention, citation parsing, sentence support check
  eval/                  gold.py, metrics.py, judge.py, runner.py, draft_gold.py, robustness.py
  cli.py                 python -m documind.cli ...
eval/                    gold.csv (yours), gold_template.csv
docs/                    EVALUATION.md (protocol, metric definitions), LIMITATIONS.md
tests/                   pytest suite on a small synthetic corpus (no downloads, no API calls)
legacy-node/             the previous Node/Express/React implementation
```

## Tests

```powershell
python -m pytest -q
```

The tests build a tiny **synthetic** corpus for a fictional "Example University", use a hashing encoder
instead of a downloaded model, and use a fake LLM. They check ingestion, all three retrievers, citations,
abstention, every metric, the full evaluation and report, robustness, gold drafting and the three
Streamlit pages.

## Limitations

See [docs/LIMITATIONS.md](docs/LIMITATIONS.md). In short: no OCR for scanned PDFs; tables lose their
layout; English-only stemming and embeddings; the gold set is small and LLM-drafted (then reviewed), so
confidence intervals are wide; the LLM judge can be biased; answers are not official advice.
