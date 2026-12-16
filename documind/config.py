"""All settings in one place. Values come from environment variables (or a .env file in the project root)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

# faiss and torch both ship an OpenMP runtime on Windows; without this the process can abort with
# "OMP: Error #15: Initializing libiomp5md.dll, but found libiomp5md.dll already initialized".
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")

ROOT = Path(__file__).resolve().parent.parent

try:  # optional: python-dotenv
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env", override=False)
except ImportError:  # pragma: no cover
    pass


def _env(name: str, default: str) -> str:
    value = os.environ.get(name, "").strip()
    return value if value else default


def _float(name: str, default: float) -> float:
    return float(_env(name, str(default)))


def _int(name: str, default: int) -> int:
    return int(_env(name, str(default)))


@dataclass
class Settings:
    # --- paths ---
    raw_dir: Path = field(default_factory=lambda: Path(_env("DOCUMIND_RAW_DIR", str(ROOT / "data" / "raw"))))
    processed_dir: Path = field(default_factory=lambda: Path(_env("DOCUMIND_PROCESSED_DIR", str(ROOT / "data" / "processed"))))
    index_dir: Path = field(default_factory=lambda: Path(_env("DOCUMIND_INDEX_DIR", str(ROOT / "data" / "index"))))
    cache_dir: Path = field(default_factory=lambda: Path(_env("DOCUMIND_CACHE_DIR", str(ROOT / "data" / "cache"))))
    reports_dir: Path = field(default_factory=lambda: Path(_env("DOCUMIND_REPORTS_DIR", str(ROOT / "reports"))))
    gold_path: Path = field(default_factory=lambda: Path(_env("DOCUMIND_GOLD_PATH", str(ROOT / "eval" / "gold.csv"))))

    # --- chunking ---
    # all-MiniLM-L6-v2 reads at most 256 word pieces (~1,000 characters of English); longer chunks are truncated
    # silently when embedded, so the default stays below that.
    chunk_max_chars: int = field(default_factory=lambda: _int("CHUNK_MAX_CHARS", 900))
    chunk_overlap_chars: int = field(default_factory=lambda: _int("CHUNK_OVERLAP_CHARS", 150))
    chunk_min_chars: int = field(default_factory=lambda: _int("CHUNK_MIN_CHARS", 40))

    # --- retrieval ---
    embed_model: str = field(default_factory=lambda: _env("EMBED_MODEL", "sentence-transformers/all-MiniLM-L6-v2"))
    top_k: int = field(default_factory=lambda: _int("RETRIEVAL_TOP_K", 5))
    # Abstain without calling the LLM when the best cosine similarity is below this (dense and hybrid only).
    # Calibrate it on your own gold set: `python -m documind.cli eval --retrieval-only` prints a suggestion.
    min_dense_score: float = field(default_factory=lambda: _float("ABSTAIN_MIN_SCORE", 0.30))
    rrf_k: int = field(default_factory=lambda: _int("RRF_K", 60))
    hybrid_candidates: int = field(default_factory=lambda: _int("HYBRID_CANDIDATES", 50))

    # --- generation (Gemini) ---
    gemini_api_key: str = field(default_factory=lambda: _env("GEMINI_API_KEY", ""))
    chat_model: str = field(default_factory=lambda: _env("GEMINI_CHAT_MODEL", "gemini-3.6-flash"))
    fallback_model: str = field(default_factory=lambda: _env("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite"))
    judge_model: str = field(default_factory=lambda: _env("GEMINI_JUDGE_MODEL", ""))
    max_output_tokens: int = field(default_factory=lambda: _int("ANSWER_MAX_OUTPUT_TOKENS", 2048))
    temperature: float = field(default_factory=lambda: _float("ANSWER_TEMPERATURE", 0.1))
    thinking_budget: int | None = field(
        default_factory=lambda: _int("GEMINI_THINKING_BUDGET", -1) if os.environ.get("GEMINI_THINKING_BUDGET") else None
    )

    @property
    def chunks_path(self) -> Path:
        return self.processed_dir / "chunks.jsonl"

    @property
    def manifest_path(self) -> Path:
        return self.processed_dir / "manifest.json"

    @property
    def has_llm(self) -> bool:
        return bool(self.gemini_api_key)

    @property
    def effective_judge_model(self) -> str:
        return self.judge_model or self.chat_model


def get_settings() -> Settings:
    return Settings()
