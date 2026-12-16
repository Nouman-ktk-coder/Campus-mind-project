# Known limitations

## Data and ingestion

- **No OCR.** Scanned PDFs (images without a text layer) produce no text. Ingestion lists each such page in
  the manifest and on the Documents page. Run OCR first (for example `ocrmypdf in.pdf out.pdf`).
- **Tables lose their layout.** PDF tables come out as lines of text; DOCX tables become `cell | cell` rows.
  Questions about a specific cell (for example a grade boundary in a table) can be retrieved but misread.
- **Heading detection is heuristic** (larger or bold font, numbering, upper case). Wrong headings only
  affect the section label and where chunks are split, not whether text is indexed.
- **Running headers and footers** are removed when they repeat at the top or bottom of at least 40% of pages
  (documents with 4+ pages). A real sentence that repeats on most pages would be removed too.
- **Document versions.** If two handbook years are both in `data/raw/`, the assistant can cite either. The
  prompt asks the model to flag disagreements, but it does not know which one is current. Keep only current
  documents, or put the year in the file name and title.
- **Data rights.** Use only public documents or documents you are permitted to use. Do not ingest documents
  with personal data (student records, grade sheets).

## Retrieval

- **English only.** BM25 uses an English stemmer and stopword list; all-MiniLM-L6-v2 is an English model.
  Urdu or mixed-language questions will retrieve poorly (a multilingual model such as
  `paraphrase-multilingual-MiniLM-L12-v2` is one option to test).
- **Truncation.** all-MiniLM-L6-v2 reads at most 256 word pieces (about 1,000 characters). Chunks are kept
  under 900 characters for this reason; larger `CHUNK_MAX_CHARS` values would be silently truncated when embedded.
- **Exact search.** FAISS `IndexFlatIP` compares the query with every chunk. That is fine for thousands of
  chunks; for very large corpora switch to an approximate index (HNSW or IVF).
- **The abstention gate uses one global cosine threshold.** It is fitted per corpus and model. BM25 has no
  gate, because its scores have no fixed scale.

## Generation

- **Answers can still be wrong.** Grounding and citations reduce, but do not remove, errors: the model can
  misread a passage or combine two rules wrongly. The UI shows the source and the original page so a student
  can check, and says that answers are not official advice.
- **Citation checks are lexical.** The per-sentence support score counts shared words between a sentence and
  its cited passages. A faithful paraphrase can score "weak"; a wrong sentence that reuses the passage's words
  can score "supported". It is an aid for review, not proof.
- **Single-turn.** Each question is answered on its own; follow-ups ("and for postgraduates?") are not
  rewritten with the earlier context.
- **External API.** Answers depend on Gemini being reachable and the key having quota. Questions are sent to
  Google; do not type personal information. Without a key the app falls back to showing the best passages.

## Evaluation

- **Small gold set.** With about 50 questions the confidence intervals are wide (up to about 0.14 either side
  of a proportion). Differences whose interval includes 0 are not established.
- **LLM-drafted questions.** Drafting from passages tends to reuse the documents' words, which favours BM25.
  Rewording during review reduces but does not remove this bias.
- **LLM judge.** Answer correctness is graded by a Gemini model, possibly the same family that wrote the
  answers (self-preference), and judges can favour longer answers. Mitigations: a reference answer, a strict
  rubric, temperature 0, token-F1 as a judge-free check, and manual spot checks. Report judge/human agreement.
- **Threshold tuned on the test questions.** The suggested abstention threshold is optimistic unless it is
  confirmed on held-out questions.
- **One corpus.** Results describe this university's documents and may not transfer to another university.
- **Determinism.** Responses are cached, so re-runs are identical. That hides sampling variance; delete
  `data/cache/llm/` and re-run to see it.
