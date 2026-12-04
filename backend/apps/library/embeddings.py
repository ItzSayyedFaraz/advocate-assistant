"""Embeddings adapter (zero cost). The engine is chosen by a platform admin (AI settings):

* `hashing` (default): offline, deterministic bag-of-words vector (feature hashing of words and
  word pairs). No model download, works for any script (Devanagari included), but it only
  matches shared words - it is not a true "meaning" model.
* `ollama`: a free local model through Ollama (`/api/embed`, e.g. `bge-m3`, which covers
  Marathi, Hindi and English).
* `openai`: any OpenAI-compatible `/embeddings` endpoint (paid services need a key in the
  environment). Switching engine/model re-embeds everything (background run).

Vectors are float32, L2-normalised, stored as bytes. On PostgreSQL the same values are also
written to a pgvector column (migration 0002; `library_embed --reset` resizes it).
"""

from __future__ import annotations

import hashlib
import re

import numpy as np

WORD = re.compile(r"[\wऀ-ॿ]+", re.UNICODE)
HASHING_DIMS = 384


class EmbeddingError(Exception):
    pass


def _cfg():
    from apps.ai_assistant.models import AISettings

    return AISettings.current()


def model_name() -> str:
    return _cfg().embedding_model_name()


def _bucket(token: str, dims: int) -> tuple[int, float]:
    h = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
    n = int.from_bytes(h, "little")
    return n % dims, 1.0 if (n >> 63) & 1 else -1.0


def _hashing(texts: list[str]) -> np.ndarray:
    out = np.zeros((len(texts), HASHING_DIMS), dtype=np.float32)
    for row, text in enumerate(texts):
        words = [w.lower() for w in WORD.findall(text) if len(w) > 1]
        for token in [*words, *(f"{a} {b}" for a, b in zip(words, words[1:], strict=False))]:
            i, sign = _bucket(token, HASHING_DIMS)
            out[row, i] += sign
    return out


def _model(texts: list[str], cfg) -> np.ndarray:
    from apps.ai_assistant.providers import ProviderError, embed

    try:
        arr = np.asarray(embed(texts, cfg), dtype=np.float32)
    except ProviderError as exc:
        raise EmbeddingError(str(exc)) from exc
    if arr.ndim != 2:
        raise EmbeddingError("The embedding model returned an unexpected answer.")
    return arr


def embed(texts: list[str]) -> np.ndarray:
    cfg = _cfg()
    model = cfg.embeddings_engine != "hashing"
    if not texts:
        return np.zeros((0, cfg.embedding_dims if model else HASHING_DIMS), dtype=np.float32)
    arr = _model(texts, cfg) if model else _hashing(texts)
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return (arr / norms).astype(np.float32)


def to_bytes(vec: np.ndarray) -> bytes:
    return vec.astype(np.float32).tobytes()


def from_bytes(data: bytes | memoryview) -> np.ndarray:
    return np.frombuffer(bytes(data), dtype=np.float32)
