"""Small text utilities: normalisation, BM25 tokenisation, sentence splitting, lexical overlap."""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

try:
    import snowballstemmer

    _STEMMER = snowballstemmer.stemmer("english")
except ImportError:  # pragma: no cover - stemming is optional
    _STEMMER = None

# A short English stopword list (kept local so there is no NLTK download step).
STOPWORDS = frozenset(
    """a about above after again against all am an and any are as at be because been before being below between both
    but by can could did do does doing down during each few for from further had has have having he her here hers
    herself him himself his how i if in into is it its itself just me more most my myself no nor not now of off on
    once only or other our ours ourselves out over own same she should so some such than that the their theirs them
    themselves then there these they this those through to too under until up very was we were what when where which
    while who whom why will with would you your yours yourself yourselves i'm can't don't won't isn't aren't
    also may might must shall us within without upon via per""".split()
)

_WORD_RE = re.compile(r"[a-z0-9]+(?:['\-][a-z0-9]+)*")
_SENT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])")
_CITE_RE = re.compile(r"\[\s*\d+(?:\s*[,;]\s*\d+)*\s*\]")


def normalize_whitespace(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("­", "")
    # re-join words hyphenated across a line break by PDF layout: "regis-\ntration" -> "registration"
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
    text = re.sub(r"[ \t ]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def normalize_for_match(text: str) -> str:
    """Lower-case, strip punctuation and collapse spaces: used to find a gold evidence quote inside a chunk."""
    text = unicodedata.normalize("NFKC", text).lower()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


@lru_cache(maxsize=50_000)
def _stem(word: str) -> str:
    return _STEMMER.stemWord(word) if _STEMMER else word


def tokenize(text: str, stem: bool = True, drop_stopwords: bool = True) -> list[str]:
    """BM25 tokens: lower-case words, stopwords removed, Snowball-stemmed ("fees" and "fee" match)."""
    words = _WORD_RE.findall(unicodedata.normalize("NFKC", text).lower())
    out = []
    for w in words:
        w = w.replace("'", "")
        if drop_stopwords and w in STOPWORDS:
            continue
        out.append(_stem(w) if stem else w)
    return out


def content_words(text: str) -> set[str]:
    return set(tokenize(_CITE_RE.sub(" ", text), stem=True, drop_stopwords=True))


def split_sentences(text: str) -> list[str]:
    parts: list[str] = []
    for block in re.split(r"\n+", text.strip()):
        block = block.strip()
        if not block:
            continue
        parts.extend(s.strip() for s in _SENT_RE.split(block) if s.strip())
    return parts


def strip_citations(text: str) -> str:
    return re.sub(r"\s+", " ", _CITE_RE.sub("", text)).strip()


def token_f1(prediction: str, reference: str) -> float:
    """SQuAD-style token F1 between two answers (stemmed content words, citations removed)."""
    p = tokenize(strip_citations(prediction))
    r = tokenize(reference)
    if not p or not r:
        return float(p == r)
    common: dict[str, int] = {}
    r_counts: dict[str, int] = {}
    for t in r:
        r_counts[t] = r_counts.get(t, 0) + 1
    for t in p:
        if r_counts.get(t, 0) > 0:
            common[t] = common.get(t, 0) + 1
            r_counts[t] -= 1
    overlap = sum(common.values())
    if overlap == 0:
        return 0.0
    precision, recall = overlap / len(p), overlap / len(r)
    return 2 * precision * recall / (precision + recall)


def _shingles(words: list[str], n: int = 4) -> set[tuple[str, ...]]:
    return {tuple(words[i : i + n]) for i in range(max(0, len(words) - n + 1))}


def evidence_found(evidence: str, chunk_text: str, min_coverage: float = 0.6) -> bool:
    """True if a gold evidence quote appears in the chunk: exactly (after normalisation), or with at least
    `min_coverage` of its 4-word sequences present (a chunk boundary can cut a long quote in two)."""
    ev = normalize_for_match(evidence)
    if not ev:
        return False
    ch = normalize_for_match(chunk_text)
    if ev in ch:
        return True
    ev_words = ev.split()
    if len(ev_words) < 6:
        return False
    ev_sh = _shingles(ev_words)
    ch_sh = _shingles(ch.split())
    return len(ev_sh & ch_sh) / len(ev_sh) >= min_coverage
