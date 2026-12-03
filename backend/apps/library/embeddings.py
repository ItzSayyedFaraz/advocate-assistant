"""Embeddings adapter (zero cost).

* `hashing` (default): an offline, deterministic bag-of-words vector (feature hashing of words and
  word pairs). It needs no model download and works for any script (Devanagari included), but it
  only matches shared words - it is not a true "meaning" model.
* `ollama`: a free local model through Ollama (`/api/embed`, e.g. `bge-m3` or `all-minilm`).
  Changing the engine or model means re-embedding (`manage.py library_embed --all`).

Vectors are float32, L2-normalised, `EMBEDDING_DIMS` long, stored as bytes. On PostgreSQL the
same values are also written to a pgvector column (see migration 0002) for indexed search.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import urllib.request

import numpy as np
from django.conf import settings

log = logging.getLogger(__name__)
WORD = re.compile(r"[\wऀ-ॿ]+", re.UNICODE)


class EmbeddingError(Exception):
    pass


def _dims() -> int:
    return int(settings.EMBEDDING_DIMS)


def model_name() -> str:
    engine = settings.EMBEDDINGS_ENGINE
    return f"ollama:{settings.OLLAMA_EMBED_MODEL}" if engine == "ollama" else f"hashing:{_dims()}"


def _bucket(token: str, dims: int) -> tuple[int, float]:
    h = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
    n = int.from_bytes(h, "little")
    return n % dims, 1.0 if (n >> 63) & 1 else -1.0


def _hashing(texts: list[str]) -> np.ndarray:
    dims = _dims()
    out = np.zeros((len(texts), dims), dtype=np.float32)
    for row, text in enumerate(texts):
        words = [w.lower() for w in WORD.findall(text) if len(w) > 1]
        for token in [*words, *(f"{a} {b}" for a, b in zip(words, words[1:], strict=False))]:
            i, sign = _bucket(token, dims)
            out[row, i] += sign
    return out


def _ollama(texts: list[str]) -> np.ndarray:
    body = json.dumps({"model": settings.OLLAMA_EMBED_MODEL, "input": texts}).encode()
    req = urllib.request.Request(  # noqa: S310 - local Ollama URL from settings
        f"{settings.OLLAMA_URL.rstrip('/')}/api/embed",
        data=body,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=settings.OLLAMA_TIMEOUT * 4) as fh:  # noqa: S310 - local URL
            vectors = json.loads(fh.read())["embeddings"]
    except Exception as exc:  # noqa: BLE001
        raise EmbeddingError(type(exc).__name__) from exc
    arr = np.asarray(vectors, dtype=np.float32)
    if arr.ndim != 2 or arr.shape[1] != _dims():
        raise EmbeddingError(f"model returned {arr.shape[-1]} dims, EMBEDDING_DIMS is {_dims()}")
    return arr


def embed(texts: list[str]) -> np.ndarray:
    if not texts:
        return np.zeros((0, _dims()), dtype=np.float32)
    arr = _ollama(texts) if settings.EMBEDDINGS_ENGINE == "ollama" else _hashing(texts)
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return (arr / norms).astype(np.float32)


def to_bytes(vec: np.ndarray) -> bytes:
    return vec.astype(np.float32).tobytes()


def from_bytes(data: bytes | memoryview) -> np.ndarray:
    return np.frombuffer(bytes(data), dtype=np.float32)
