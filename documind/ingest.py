"""Data ingestion: university PDFs / DOCX / Markdown / TXT -> page- and section-aware chunks.

Output: data/processed/chunks.jsonl (one Chunk per line) and data/processed/manifest.json (per-document stats
and warnings such as scanned pages with no text layer).
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .config import Settings
from .schema import Chunk
from .text import normalize_whitespace, split_sentences

SUPPORTED = {".pdf", ".docx", ".md", ".markdown", ".txt"}


@dataclass
class Block:
    text: str
    page: int | None
    heading: bool = False


@dataclass
class ExtractedDoc:
    doc_id: str
    title: str
    path: Path
    kind: str
    n_pages: int | None
    blocks: list[Block]
    warnings: list[str]


# --------------------------------------------------------------------------------------------- extraction

_PAGE_NUM_RE = re.compile(r"^(page\s*)?[-–\s]*\d{1,4}([-–\s]*|\s+of\s+\d{1,4})$", re.I)
_NUMBERED_HEADING_RE = re.compile(r"^(\d+(\.\d+){0,3}|[A-Z]\.|[IVXLC]+\.|(section|chapter|part|article)\s+[\dIVX]+)[\s:.)-]+\S", re.I)


def _looks_like_heading_text(line: str) -> bool:
    s = line.strip()
    if not s or len(s) > 120 or s.endswith((".", ",", ";", ":")) and not s.endswith("..."):
        return False
    words = s.split()
    if len(words) > 14:
        return False
    letters = [c for c in s if c.isalpha()]
    if len(letters) < 3:
        return False
    upper_ratio = sum(c.isupper() for c in letters) / len(letters)
    return upper_ratio > 0.8 or bool(_NUMBERED_HEADING_RE.match(s))


def _clean_title(raw: str | None, path: Path) -> str:
    raw = (raw or "").strip()
    if raw and len(raw) > 3 and not raw.lower().startswith(("microsoft word", "untitled")) and not raw.lower().endswith((".pdf", ".doc", ".docx")):
        return raw
    return re.sub(r"[_\-]+", " ", path.stem).strip()


def extract_pdf(path: Path, doc_id: str) -> ExtractedDoc:
    import pymupdf  # PyMuPDF

    warnings: list[str] = []
    doc = pymupdf.open(path)
    pages: list[list[tuple[str, float, bool]]] = []  # per page: lines as (text, max font size, all bold)
    size_chars: Counter[float] = Counter()

    for page in doc:
        lines: list[tuple[str, float, bool]] = []
        data = page.get_text("dict", sort=True)
        for block in data.get("blocks", []):
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                spans = [s for s in line.get("spans", []) if s.get("text", "").strip()]
                if not spans:
                    continue
                text = "".join(s["text"] for s in line["spans"]).strip()
                size = max(round(s["size"], 1) for s in spans)
                bold = all((s.get("flags", 0) & 16) or "bold" in s.get("font", "").lower() for s in spans)
                for s in spans:
                    size_chars[round(s["size"], 1)] += len(s["text"])
                lines.append((text, size, bold))
            lines.append(("", 0.0, False))  # block boundary = paragraph break
        pages.append(lines)

    body_size = size_chars.most_common(1)[0][0] if size_chars else 10.0

    # Running headers/footers (university name, document title, "Page 3 of 40") repeat on most pages and only
    # add noise to retrieval: drop lines in the top/bottom 3 of a page that recur on >= 40% of pages.
    def norm(t: str) -> str:
        return re.sub(r"\d+", "#", t.lower()).strip()

    edge_counts: Counter[str] = Counter()
    for lines in pages:
        texts = [t for t, _, _ in lines if t]
        for t in set(texts[:3] + texts[-3:]):
            edge_counts[norm(t)] += 1
    threshold = max(3, int(0.4 * len(pages)))
    repeated = {t for t, c in edge_counts.items() if c >= threshold and len(pages) >= 4}

    blocks: list[Block] = []
    for page_no, lines in enumerate(pages, start=1):
        texts_on_page = [t for t, _, _ in lines if t]
        edge = set(texts_on_page[:3] + texts_on_page[-3:])
        para: list[str] = []
        page_has_text = False

        def flush() -> None:
            if para:
                blocks.append(Block(normalize_whitespace("\n".join(para)), page_no))
                para.clear()

        for text, size, bold in lines:
            if not text:
                flush()
                continue
            if text in edge and (norm(text) in repeated or _PAGE_NUM_RE.match(text)):
                continue
            page_has_text = True
            is_heading = (
                len(text) <= 120
                and not text.endswith((".", ",", ";"))
                and len(text.split()) <= 14
                and (size >= body_size * 1.15 or (bold and len(text.split()) <= 12) or _looks_like_heading_text(text))
                and any(c.isalpha() for c in text)
            )
            if is_heading:
                flush()
                blocks.append(Block(normalize_whitespace(text), page_no, heading=True))
            else:
                para.append(text)
        flush()
        if not page_has_text:
            warnings.append(f"page {page_no} has no extractable text (scanned image? OCR is not supported)")

    title = _clean_title(doc.metadata.get("title") if doc.metadata else None, path)
    n_pages = len(doc)
    doc.close()
    return ExtractedDoc(doc_id, title, path, "pdf", n_pages, blocks, warnings)


def extract_docx(path: Path, doc_id: str) -> ExtractedDoc:
    import docx  # python-docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    d = docx.Document(str(path))
    blocks: list[Block] = []
    for child in d.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            p = Paragraph(child, d)
            text = p.text.strip()
            if not text:
                continue
            style = (p.style.name if p.style is not None else "").lower()
            heading = style.startswith(("heading", "title")) or (len(text) < 100 and _looks_like_heading_text(text))
            blocks.append(Block(normalize_whitespace(text), None, heading=heading))
        elif tag == "tbl":
            # Course outlines keep assessment weights and schedules in tables: keep rows as "cell | cell".
            table = Table(child, d)
            rows = []
            for row in table.rows:
                cells = []
                for cell in row.cells:
                    t = " ".join(cell.text.split())
                    if t and (not cells or cells[-1] != t):  # merged cells repeat their text
                        cells.append(t)
                if cells:
                    rows.append(" | ".join(cells))
            if rows:
                blocks.append(Block("\n".join(rows), None))
    title = _clean_title(d.core_properties.title, path)
    return ExtractedDoc(doc_id, title, path, "docx", None, blocks, [])


def extract_markdown(path: Path, doc_id: str) -> ExtractedDoc:
    raw = path.read_text(encoding="utf-8", errors="replace")
    blocks: list[Block] = []
    title = ""
    for para in re.split(r"\n\s*\n", raw):
        para = para.strip()
        if not para:
            continue
        lines = para.splitlines()
        rest: list[str] = []
        for line in lines:
            m = re.match(r"^(#{1,6})\s+(.*)$", line)
            if m:
                if rest:
                    blocks.append(Block(normalize_whitespace("\n".join(rest)), None))
                    rest = []
                heading = m.group(2).strip()
                if not title and len(m.group(1)) == 1:
                    title = heading
                blocks.append(Block(heading, None, heading=True))
            else:
                rest.append(line)
        if rest:
            blocks.append(Block(normalize_whitespace("\n".join(rest)), None))
    return ExtractedDoc(doc_id, title or _clean_title(None, path), path, "markdown", None, blocks, [])


def extract_text(path: Path, doc_id: str) -> ExtractedDoc:
    raw = path.read_text(encoding="utf-8", errors="replace")
    blocks = []
    for para in re.split(r"\n\s*\n", raw):
        para = normalize_whitespace(para)
        if para:
            blocks.append(Block(para, None, heading="\n" not in para and _looks_like_heading_text(para)))
    return ExtractedDoc(doc_id, _clean_title(None, path), path, "text", None, blocks, [])


def extract(path: Path, doc_id: str) -> ExtractedDoc:
    ext = path.suffix.lower()
    if ext == ".pdf":
        return extract_pdf(path, doc_id)
    if ext == ".docx":
        return extract_docx(path, doc_id)
    if ext in (".md", ".markdown"):
        return extract_markdown(path, doc_id)
    return extract_text(path, doc_id)


# ----------------------------------------------------------------------------------------------- chunking


def _split_long(text: str, max_chars: int) -> list[str]:
    """Split a paragraph longer than max_chars at sentence boundaries (words as a last resort)."""
    if len(text) <= max_chars:
        return [text]
    pieces, cur = [], ""
    for sent in split_sentences(text) or [text]:
        while len(sent) > max_chars:  # one enormous "sentence" (e.g. a table row dump)
            cut = sent.rfind(" ", 0, max_chars)
            cut = cut if cut > max_chars // 2 else max_chars
            if cur:
                pieces.append(cur)
                cur = ""
            pieces.append(sent[:cut].strip())
            sent = sent[cut:].strip()
        if cur and len(cur) + 1 + len(sent) > max_chars:
            pieces.append(cur)
            cur = sent
        else:
            cur = f"{cur} {sent}".strip()
    if cur:
        pieces.append(cur)
    return pieces


def _tail(text: str, max_chars: int) -> str:
    """The last whole sentences of `text` that fit in max_chars (the overlap carried into the next chunk)."""
    out: list[str] = []
    total = 0
    for sent in reversed(split_sentences(text)):
        if total + len(sent) > max_chars:
            break
        out.insert(0, sent)
        total += len(sent) + 1
    return " ".join(out)


def chunk_document(doc: ExtractedDoc, settings: Settings) -> list[Chunk]:
    """Greedy packing of paragraphs into chunks of <= max_chars.

    - A heading always starts a new chunk, so a chunk never mixes two policies/sections.
    - A chunk may span a page break; it records page_start..page_end for the citation.
    - Consecutive chunks inside one section share ~overlap_chars of whole sentences.
    """
    max_chars, overlap, min_chars = settings.chunk_max_chars, settings.chunk_overlap_chars, settings.chunk_min_chars
    chunks: list[Chunk] = []
    section = ""
    buf: list[tuple[str, int | None]] = []  # (paragraph text, page)
    carried = False  # buf starts with overlap text from the previous chunk

    def emit() -> None:
        nonlocal buf, carried
        text = "\n".join(t for t, _ in buf).strip()
        pages = [p for _, p in buf if p is not None]
        if len(text) >= min_chars and not (carried and len(buf) == 1):
            idx = len(chunks)
            search_text = "\n".join(x for x in (doc.title, section, text) if x)
            chunks.append(
                Chunk(
                    chunk_id=f"{doc.doc_id}::{idx:04d}",
                    doc_id=doc.doc_id,
                    doc_title=doc.title,
                    source_path=str(doc.path.resolve()),
                    page_start=min(pages) if pages else None,
                    page_end=max(pages) if pages else None,
                    section=section,
                    text=text,
                    search_text=search_text,
                )
            )
        buf, carried = [], False

    for block in doc.blocks:
        if block.heading:
            emit()
            section = block.text[:150]
            continue
        for piece in _split_long(block.text, max_chars):
            size = sum(len(t) + 1 for t, _ in buf)
            if buf and size + len(piece) > max_chars:
                last_text, last_page = buf[-1]
                emit()
                tail = _tail(last_text, overlap) if overlap else ""
                if tail and len(tail) + len(piece) <= max_chars:
                    buf, carried = [(tail, last_page)], True
            buf.append((piece, block.page))
    emit()
    return chunks


# ------------------------------------------------------------------------------------------------ corpus


def list_source_files(raw_dir: Path) -> list[Path]:
    files = []
    for p in sorted(raw_dir.rglob("*")):
        if p.is_file() and p.suffix.lower() in SUPPORTED and not p.name.startswith((".", "~$")):
            files.append(p)
    return files


def doc_id_for(path: Path, raw_dir: Path) -> str:
    return path.resolve().relative_to(raw_dir.resolve()).as_posix()


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def ingest_corpus(settings: Settings, log=print) -> list[Chunk]:
    raw_dir = settings.raw_dir
    raw_dir.mkdir(parents=True, exist_ok=True)
    files = list_source_files(raw_dir)
    if not files:
        raise FileNotFoundError(
            f"No documents found in {raw_dir}. Add university handbooks / course outlines (PDF, DOCX, MD, TXT) there."
        )

    all_chunks: list[Chunk] = []
    docs_meta = []
    seen_hashes: dict[str, str] = {}
    for path in files:
        doc_id = doc_id_for(path, raw_dir)
        digest = _sha256(path)
        if digest in seen_hashes:
            log(f"  skip {doc_id}: identical to {seen_hashes[digest]}")
            continue
        seen_hashes[digest] = doc_id
        started = time.perf_counter()
        try:
            doc = extract(path, doc_id)
        except Exception as exc:  # one broken file must not stop the whole corpus
            log(f"  FAILED {doc_id}: {exc}")
            docs_meta.append({"doc_id": doc_id, "title": path.stem, "error": str(exc)})
            continue
        chunks = chunk_document(doc, settings)
        all_chunks.extend(chunks)
        docs_meta.append(
            {
                "doc_id": doc_id,
                "title": doc.title,
                "kind": doc.kind,
                "pages": doc.n_pages,
                "chunks": len(chunks),
                "chars": sum(len(c.text) for c in chunks),
                "sections": len({c.section for c in chunks if c.section}),
                "sha256": digest,
                "warnings": doc.warnings,
            }
        )
        log(f"  {doc_id}: {doc.n_pages or '-'} pages -> {len(chunks)} chunks ({time.perf_counter() - started:.1f}s)"
            + (f"  [{len(doc.warnings)} warning(s)]" if doc.warnings else ""))

    settings.processed_dir.mkdir(parents=True, exist_ok=True)
    with settings.chunks_path.open("w", encoding="utf-8") as f:
        for c in all_chunks:
            f.write(json.dumps(c.to_dict(), ensure_ascii=False) + "\n")
    manifest = {
        "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "raw_dir": str(raw_dir),
        "chunking": {"max_chars": settings.chunk_max_chars, "overlap_chars": settings.chunk_overlap_chars},
        "documents": docs_meta,
        "total_chunks": len(all_chunks),
        "chunks_sha256": hashlib.sha256(settings.chunks_path.read_bytes()).hexdigest(),
    }
    settings.manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return all_chunks


def load_chunks(settings: Settings) -> list[Chunk]:
    if not settings.chunks_path.exists():
        raise FileNotFoundError(f"{settings.chunks_path} not found. Run: python -m documind.cli ingest")
    with settings.chunks_path.open(encoding="utf-8") as f:
        return [Chunk.from_dict(json.loads(line)) for line in f if line.strip()]


def load_manifest(settings: Settings) -> dict:
    if not settings.manifest_path.exists():
        return {}
    return json.loads(settings.manifest_path.read_text(encoding="utf-8"))
