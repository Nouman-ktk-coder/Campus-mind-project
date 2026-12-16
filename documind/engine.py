"""Builds everything the app and the evaluation need from the settings: chunks, the three retrievers, the LLM."""
from __future__ import annotations

from dataclasses import dataclass

from .config import Settings, get_settings
from .embeddings import get_encoder
from .ingest import ingest_corpus, load_chunks
from .llm import GeminiLLM, LLM, LLMUnavailable
from .rag import RAGPipeline
from .retrieval import BM25Retriever, DenseRetriever, HybridRetriever
from .schema import Chunk


@dataclass
class Engine:
    settings: Settings
    chunks: list[Chunk]
    bm25: BM25Retriever
    dense: DenseRetriever
    hybrid: HybridRetriever
    llm: LLM | None
    llm_error: str
    pipeline: RAGPipeline

    @property
    def retrievers(self):
        return {"bm25": self.bm25, "dense": self.dense, "hybrid": self.hybrid}


def build_engine(settings: Settings | None = None, embed_model: str | None = None, llm: LLM | None = None,
                 reingest: bool = False, log=print) -> Engine:
    settings = settings or get_settings()
    if reingest or not settings.chunks_path.exists():
        log("Ingesting documents ...")
        chunks = ingest_corpus(settings, log=lambda m: log(m))
    else:
        chunks = load_chunks(settings)
    if not chunks:
        raise ValueError("No chunks were produced. Are the documents scanned images without a text layer?")

    bm25 = BM25Retriever(chunks)
    encoder = get_encoder(embed_model or settings.embed_model)
    dense = DenseRetriever(chunks, encoder, settings.index_dir, log=log)
    hybrid = HybridRetriever(bm25, dense, settings.rrf_k, settings.hybrid_candidates)

    llm_error = ""
    if llm is None:
        try:
            llm = GeminiLLM(settings)
        except LLMUnavailable as exc:
            llm, llm_error = None, str(exc)
    pipeline = RAGPipeline({"bm25": bm25, "dense": dense, "hybrid": hybrid}, llm, settings)
    return Engine(settings, chunks, bm25, dense, hybrid, llm, llm_error, pipeline)
