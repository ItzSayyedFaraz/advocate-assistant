"""AI provider adapters (zero cost by default).

* Ollama (free, runs on this computer): embeddings `/api/embed`, chat `/api/chat`.
* Sarvam AI (India; needs `SARVAM_API_KEY` in the environment; paid beyond its free credits):
  chat `POST https://api.sarvam.ai/v1/chat/completions` with the `api-subscription-key`
  header, models `sarvam-105b` / `sarvam-105b-conversations`. Sarvam has no general embeddings
  API, so search embeddings always use Ollama or the offline engine.

Nothing here logs prompts, answers or document text - only error classes.
"""

from __future__ import annotations

import json
import logging
import urllib.request

from django.conf import settings

from .models import AISettings

log = logging.getLogger(__name__)
SARVAM_URL = "https://api.sarvam.ai/v1/chat/completions"
SARVAM_MODELS = ("sarvam-105b", "sarvam-105b-conversations")


class ProviderError(Exception):
    """A provider could not be reached or refused the request (message is safe to show)."""


def _post(url: str, body: dict, headers: dict | None = None, timeout: int = 60) -> dict:
    req = urllib.request.Request(  # noqa: S310 - URL from admin settings / fixed Sarvam host
        url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json", **(headers or {})}
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as fh:  # noqa: S310
            return json.loads(fh.read())
    except urllib.error.HTTPError as exc:
        code = ""
        try:
            code = json.loads(exc.read()).get("error", {}).get("code", "")
        except Exception:  # noqa: BLE001, S110 - the error body is optional
            pass
        log.warning("AI provider HTTP %s %s", exc.code, code)
        raise ProviderError(
            f"The AI service answered with an error ({exc.code}{' ' + code if code else ''})."
        ) from exc
    except Exception as exc:  # noqa: BLE001
        log.warning("AI provider unreachable: %s", type(exc).__name__)
        raise ProviderError(f"The AI service could not be reached ({type(exc).__name__}).") from exc


def ollama_embed(texts: list[str], cfg: AISettings | None = None) -> list[list[float]]:
    cfg = cfg or AISettings.current()
    data = _post(
        f"{cfg.ollama_url.rstrip('/')}/api/embed",
        {"model": cfg.ollama_embed_model, "input": texts},
        timeout=settings.OLLAMA_TIMEOUT * 6,
    )
    vectors = data.get("embeddings")
    if not isinstance(vectors, list) or len(vectors) != len(texts):
        raise ProviderError("The embedding model returned an unexpected answer.")
    return vectors


def chat(messages: list[dict], cfg: AISettings | None = None, max_tokens: int = 1024) -> str:
    """messages: [{"role": "system"|"user"|"assistant", "content": "..."}]. Returns the text."""
    cfg = cfg or AISettings.current()
    if cfg.llm_provider == AISettings.LLM.OLLAMA:
        data = _post(
            f"{cfg.ollama_url.rstrip('/')}/api/chat",
            {"model": cfg.ollama_chat_model, "messages": messages, "stream": False,
             "options": {"num_predict": max_tokens}},
            timeout=settings.OLLAMA_TIMEOUT * 15,
        )  # fmt: skip
        text = (data.get("message") or {}).get("content")
    elif cfg.llm_provider == AISettings.LLM.SARVAM:
        key = settings.SARVAM_API_KEY
        if not key:
            raise ProviderError("Sarvam is selected but SARVAM_API_KEY is not set on the server.")
        if cfg.sarvam_model not in SARVAM_MODELS:
            raise ProviderError(f"Unknown Sarvam model {cfg.sarvam_model!r}.")
        data = _post(
            SARVAM_URL,
            {"model": cfg.sarvam_model, "messages": messages, "max_tokens": max_tokens},
            headers={"api-subscription-key": key, "Authorization": f"Bearer {key}"},
            timeout=120,
        )
        choices = data.get("choices") or [{}]
        text = (choices[0].get("message") or {}).get("content")
    else:
        raise ProviderError("No AI chat model is switched on.")
    if not isinstance(text, str):
        raise ProviderError("The AI service returned no text.")
    return text


def test_connection(cfg: AISettings | None = None) -> dict:
    """Small live checks for the admin page. Never sends user data."""
    cfg = cfg or AISettings.current()
    result: dict = {"embeddings": None, "llm": None}
    if cfg.embeddings_engine == AISettings.Embeddings.OLLAMA:
        try:
            dims = len(ollama_embed(["test"], cfg)[0])
            result["embeddings"] = {"ok": True, "dims": dims, "model": cfg.ollama_embed_model}
        except ProviderError as exc:
            result["embeddings"] = {"ok": False, "error": str(exc)}
    else:
        result["embeddings"] = {"ok": True, "dims": cfg.embedding_dims, "model": "offline"}
    if cfg.llm_provider != AISettings.LLM.NONE:
        try:
            text = chat(
                [{"role": "user", "content": "Reply with the single word: ready"}], cfg, max_tokens=20
            )
            result["llm"] = {"ok": True, "sample": text.strip()[:40]}
        except ProviderError as exc:
            result["llm"] = {"ok": False, "error": str(exc)}
    return result
