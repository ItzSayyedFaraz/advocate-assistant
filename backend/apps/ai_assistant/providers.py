"""AI provider adapters (zero cost by default; every paid service is off until an admin picks it
and its key is in the server environment).

Chat providers are registered in `CHAT_PROVIDERS` - adding a provider is one class here plus one
choice in `AISettings.LLM`:

* `ollama`    free, runs on this computer (`/api/chat`).
* `sarvam`    Sarvam AI, India (`SARVAM_API_KEY`). OpenAI-style chat completions.
* `openai`    any **OpenAI-compatible** server (`OPENAI_COMPAT_API_KEY`, optional for local
              servers): OpenAI, Google Gemini's OpenAI endpoint, Groq, OpenRouter, Together,
              Mistral, DeepSeek, or a local LM Studio / vLLM / llama.cpp server.
* `anthropic` Claude through the Anthropic API (`ANTHROPIC_API_KEY`), official `anthropic` SDK.
* `bedrock`   Claude on Amazon Bedrock (normal AWS credentials), same SDK.

Search embeddings: offline hashing, Ollama, or an OpenAI-compatible `/embeddings` endpoint.

API keys come from the environment only: never stored in the database, never returned by the API.
Nothing here logs prompts, answers or document text - only error classes and status codes.
"""

from __future__ import annotations

import ipaddress
import json
import logging
import urllib.parse
import urllib.request

from django.conf import settings

from .models import AISettings

log = logging.getLogger(__name__)
SARVAM_URL = "https://api.sarvam.ai/v1/chat/completions"
SARVAM_MODELS = ("sarvam-105b", "sarvam-105b-conversations")  # suggestions; others are accepted
# Claude models that take the server-side refusal fallback ("default" routing).
ANTHROPIC_FALLBACK_MODELS = ("claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5", "claude-fable-5")
ANTHROPIC_MIN_OUTPUT = 16000  # current Claude models think before answering; room for both


def is_ollama_cloud_model(name: str) -> bool:
    """Ollama forwards models tagged "cloud" (name:cloud, name:120b-cloud) to its online service."""
    tag = (name or "").lower().rpartition(":")[2]
    return tag == "cloud" or tag.endswith("-cloud")


class ProviderError(Exception):
    """A provider could not be reached or refused the request (message is safe to show)."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


def _post(url: str, body: dict, headers: dict | None = None, timeout: int = 60) -> dict:
    req = urllib.request.Request(  # noqa: S310 - URL from admin settings (validated) / fixed hosts
        url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json", **(headers or {})}
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as fh:  # noqa: S310
            return json.loads(fh.read())
    except urllib.error.HTTPError as exc:
        code = ""
        try:
            err = json.loads(exc.read()).get("error", {})
            code = err.get("code", "") if isinstance(err, dict) else ""
        except Exception:  # noqa: BLE001, S110 - the error body is optional
            pass
        log.warning("AI provider HTTP %s %s", exc.code, code)
        raise ProviderError(
            f"The AI service answered with an error ({exc.code}{' ' + str(code) if code else ''}).", exc.code
        ) from exc
    except Exception as exc:  # noqa: BLE001
        log.warning("AI provider unreachable: %s", type(exc).__name__)
        raise ProviderError(f"The AI service could not be reached ({type(exc).__name__}).") from exc


def is_local_url(url: str) -> bool:
    """True when the URL points at this computer or a private network (data stays in-house)."""
    host = urllib.parse.urlsplit(url).hostname or ""
    if host in ("localhost", "ollama"):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private


def _split_system(messages: list[dict]) -> tuple[str, list[dict]]:
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    return system, [{"role": m["role"], "content": m["content"]} for m in messages if m["role"] != "system"]


def _openai_style_result(data: dict, model: str) -> tuple[str | None, dict]:
    choices = data.get("choices") or [{}]
    text = ((choices[0] or {}).get("message") or {}).get("content")
    u = data.get("usage") or {}
    return text, {
        "prompt_tokens": u.get("prompt_tokens") or 0,
        "output_tokens": u.get("completion_tokens") or 0,
        "model": model,
    }


# ---------------------------------------------------------------- chat providers


class ChatProvider:
    """One chat model service. Subclasses set `key` (the AISettings.LLM value) and implement
    `model_name` and `chat`."""

    key = ""
    key_setting = ""  # name of the Django setting holding the API key ("" = none needed)

    def key_configured(self) -> bool:
        return not self.key_setting or bool(getattr(settings, self.key_setting, ""))

    def external(self, cfg: AISettings) -> bool:
        """Does the text leave this server? (shown to advocates; privacy review needed)."""
        return True

    def model_name(self, cfg: AISettings) -> str:
        raise NotImplementedError

    def validate(self, cfg: AISettings) -> dict[str, str]:
        """Settings errors that stop this provider being switched on, as {field: message}."""
        return {}

    def chat(
        self, messages: list[dict], cfg: AISettings, max_tokens: int, json_mode: bool
    ) -> tuple[str | None, dict]:
        raise NotImplementedError

    def label(self, cfg: AISettings) -> str:
        return f"{self.key}:{self.model_name(cfg)}"


class OllamaChat(ChatProvider):
    key = AISettings.LLM.OLLAMA

    def external(self, cfg):
        # Ollama "cloud" models (e.g. gpt-oss:120b-cloud) are run by ollama.com, not this computer
        return not is_local_url(cfg.ollama_url) or is_ollama_cloud_model(cfg.ollama_chat_model)

    def model_name(self, cfg):
        return cfg.ollama_chat_model

    def chat(self, messages, cfg, max_tokens, json_mode):
        body = {
            "model": cfg.ollama_chat_model,
            "messages": messages,
            "stream": False,
            "options": {
                "num_predict": max_tokens,
                "temperature": cfg.chat_temperature,
                "num_ctx": cfg.chat_context_tokens,
            },
        }
        if json_mode:
            body["format"] = "json"
        data = _post(f"{cfg.ollama_url.rstrip('/')}/api/chat", body, timeout=settings.AI_CHAT_TIMEOUT)
        return (data.get("message") or {}).get("content"), {
            "prompt_tokens": data.get("prompt_eval_count") or 0,
            "output_tokens": data.get("eval_count") or 0,
            "model": self.label(cfg),
        }


class SarvamChat(ChatProvider):
    key = AISettings.LLM.SARVAM
    key_setting = "SARVAM_API_KEY"

    def model_name(self, cfg):
        return cfg.sarvam_model

    def chat(self, messages, cfg, max_tokens, json_mode):
        key = settings.SARVAM_API_KEY
        if not key:
            raise ProviderError("Sarvam is selected but SARVAM_API_KEY is not set on the server.")
        data = _post(
            SARVAM_URL,
            {
                "model": cfg.sarvam_model,
                "messages": messages,
                "max_tokens": max_tokens,
                "temperature": cfg.chat_temperature,
            },  # fmt: skip
            headers={"api-subscription-key": key, "Authorization": f"Bearer {key}"},
            timeout=min(settings.AI_CHAT_TIMEOUT, 300),
        )
        return _openai_style_result(data, self.label(cfg))


class OpenAICompatChat(ChatProvider):
    key = AISettings.LLM.OPENAI
    key_setting = "OPENAI_COMPAT_API_KEY"

    def key_configured(self) -> bool:
        return bool(settings.OPENAI_COMPAT_API_KEY)

    def external(self, cfg):
        return not is_local_url(cfg.openai_base_url)

    def model_name(self, cfg):
        return cfg.openai_chat_model

    def validate(self, cfg):
        errors = {}
        if not cfg.openai_base_url:
            errors["openai_base_url"] = "Enter the service address, e.g. https://api.openai.com/v1."
        if not cfg.openai_chat_model:
            errors["openai_chat_model"] = "Enter the chat model name."
        return errors

    def chat(self, messages, cfg, max_tokens, json_mode):
        key = settings.OPENAI_COMPAT_API_KEY
        if not key and self.external(cfg):
            raise ProviderError("The OpenAI-compatible service needs OPENAI_COMPAT_API_KEY on the server.")
        body = {"model": cfg.openai_chat_model, "messages": messages, "max_tokens": max_tokens,
                "temperature": cfg.chat_temperature}  # fmt: skip
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        url = f"{cfg.openai_base_url.rstrip('/')}/chat/completions"
        timeout = settings.AI_CHAT_TIMEOUT
        if json_mode:
            try:
                data = _post(url, {**body, "response_format": {"type": "json_object"}}, headers, timeout)
                return _openai_style_result(data, self.label(cfg))
            except ProviderError as exc:
                if exc.status not in (400, 422):  # some servers do not know JSON mode: ask plainly
                    raise
        return _openai_style_result(_post(url, body, headers, timeout), self.label(cfg))


class _ClaudeBase(ChatProvider):
    """Claude via the official `anthropic` SDK (Anthropic API or Amazon Bedrock).
    Current Claude models reject sampling settings, so the temperature is not sent; they think
    before answering, so the output limit is raised to leave room for that."""

    def client(self, cfg):
        raise NotImplementedError

    def request_options(self, cfg) -> dict:
        return {}

    def chat(self, messages, cfg, max_tokens, json_mode):
        try:
            import anthropic
        except ImportError as exc:  # pragma: no cover - listed in requirements.txt
            raise ProviderError("The anthropic package is not installed on the server.") from exc
        system, rest = _split_system(messages)
        try:
            resp = self.client(cfg).beta.messages.create(
                model=self.model_name(cfg),
                max_tokens=max(max_tokens, ANTHROPIC_MIN_OUTPUT),
                system=system or anthropic.NOT_GIVEN,
                messages=rest,
                **self.request_options(cfg),
            )
        except anthropic.APIStatusError as exc:
            log.warning("AI provider HTTP %s", exc.status_code)
            raise ProviderError(
                f"The AI service answered with an error ({exc.status_code}).", exc.status_code
            ) from exc
        except anthropic.APIError as exc:
            log.warning("AI provider unreachable: %s", type(exc).__name__)
            raise ProviderError(f"The AI service could not be reached ({type(exc).__name__}).") from exc
        if resp.stop_reason == "refusal":
            raise ProviderError("The AI model declined to answer this request.")
        text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
        u = resp.usage
        return text, {
            "prompt_tokens": getattr(u, "input_tokens", 0) or 0,
            "output_tokens": getattr(u, "output_tokens", 0) or 0,
            "model": self.label(cfg),
        }


class AnthropicChat(_ClaudeBase):
    key = AISettings.LLM.ANTHROPIC
    key_setting = "ANTHROPIC_API_KEY"

    def model_name(self, cfg):
        return cfg.anthropic_model

    def client(self, cfg):
        import anthropic

        if not settings.ANTHROPIC_API_KEY:
            raise ProviderError("Claude is selected but ANTHROPIC_API_KEY is not set on the server.")
        return anthropic.Anthropic(
            api_key=settings.ANTHROPIC_API_KEY,
            timeout=float(min(settings.AI_CHAT_TIMEOUT, 600)),
            max_retries=2,
        )

    def request_options(self, cfg):
        if cfg.anthropic_model.startswith(ANTHROPIC_FALLBACK_MODELS):
            # If a safety check declines, the API re-runs the request on a suitable model.
            return {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
        return {}


class BedrockChat(_ClaudeBase):
    key = AISettings.LLM.BEDROCK

    def key_configured(self) -> bool:
        return True  # standard AWS credential chain (environment, profile or instance role)

    def model_name(self, cfg):
        return cfg.bedrock_model

    def validate(self, cfg):
        errors = {}
        if not cfg.bedrock_model:
            errors["bedrock_model"] = "Enter the Bedrock model ID, e.g. anthropic.claude-opus-5-5."
        if not cfg.bedrock_region:
            errors["bedrock_region"] = "Enter the AWS region."
        return errors

    def client(self, cfg):
        import anthropic

        try:
            return anthropic.AnthropicBedrockMantle(
                aws_region=cfg.bedrock_region,
                timeout=float(min(settings.AI_CHAT_TIMEOUT, 600)),
                max_retries=2,
            )
        except Exception as exc:  # noqa: BLE001 - missing credentials / extras
            log.warning("Bedrock client: %s", type(exc).__name__)
            raise ProviderError(
                f"Amazon Bedrock is not set up on the server ({type(exc).__name__})."
            ) from exc


CHAT_PROVIDERS: dict[str, ChatProvider] = {
    p.key: p for p in (OllamaChat(), SarvamChat(), OpenAICompatChat(), AnthropicChat(), BedrockChat())
}


def chat_provider(cfg: AISettings) -> ChatProvider | None:
    return CHAT_PROVIDERS.get(cfg.llm_provider)


def model_label(cfg: AISettings) -> str:
    """'provider:model' of the switched-on chat model, '' when off."""
    p = chat_provider(cfg)
    return p.label(cfg) if p else ""


def is_external(cfg: AISettings) -> bool:
    p = chat_provider(cfg)
    return bool(p and p.external(cfg))


def chat_full(
    messages: list[dict], cfg: AISettings | None = None, max_tokens: int = 1024, json_mode: bool = False
) -> tuple[str, dict]:
    """messages: [{"role": "system"|"user"|"assistant", "content": "..."}].
    Returns (text, usage) where usage = {"prompt_tokens", "output_tokens", "model"}."""
    cfg = cfg or AISettings.current()
    p = chat_provider(cfg)
    if p is None:
        raise ProviderError("No AI chat model is switched on.")
    text, usage = p.chat(messages, cfg, max_tokens, json_mode)
    if not isinstance(text, str) or not text:
        raise ProviderError("The AI service returned no text.")
    return text, usage


def chat(messages: list[dict], cfg: AISettings | None = None, max_tokens: int = 1024) -> str:
    return chat_full(messages, cfg, max_tokens)[0]


# ---------------------------------------------------------------- embeddings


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


def openai_embed(texts: list[str], cfg: AISettings | None = None) -> list[list[float]]:
    cfg = cfg or AISettings.current()
    if not cfg.openai_base_url or not cfg.openai_embed_model:
        raise ProviderError("Enter the OpenAI-compatible address and search model first.")
    key = settings.OPENAI_COMPAT_API_KEY
    if not key and not is_local_url(cfg.openai_base_url):
        raise ProviderError("The OpenAI-compatible service needs OPENAI_COMPAT_API_KEY on the server.")
    data = _post(
        f"{cfg.openai_base_url.rstrip('/')}/embeddings",
        {"model": cfg.openai_embed_model, "input": texts},
        headers={"Authorization": f"Bearer {key}"} if key else {},
        timeout=settings.OLLAMA_TIMEOUT * 6,
    )
    rows = data.get("data")
    if not isinstance(rows, list) or len(rows) != len(texts):
        raise ProviderError("The embedding model returned an unexpected answer.")
    return [r.get("embedding") for r in sorted(rows, key=lambda r: r.get("index", 0))]


# engine -> adapter function name (looked up at call time, so one adapter can be swapped out)
EMBEDDERS = {AISettings.Embeddings.OLLAMA: "ollama_embed", AISettings.Embeddings.OPENAI: "openai_embed"}


def embed(texts: list[str], cfg: AISettings | None = None) -> list[list[float]]:
    """Vectors from the model-based search engine in the settings (not the offline one)."""
    cfg = cfg or AISettings.current()
    name = EMBEDDERS.get(cfg.embeddings_engine)
    if name is None:
        raise ProviderError("The offline search engine has no model to call.")
    return globals()[name](texts, cfg)


def test_connection(cfg: AISettings | None = None) -> dict:
    """Small live checks for the admin page. Never sends user data."""
    cfg = cfg or AISettings.current()
    result: dict = {"embeddings": None, "llm": None}
    if cfg.embeddings_engine in EMBEDDERS:
        try:
            dims = len(embed(["test"], cfg)[0])
            result["embeddings"] = {"ok": True, "dims": dims, "model": cfg.embedding_model_name()}
        except ProviderError as exc:
            result["embeddings"] = {"ok": False, "error": str(exc)}
    else:
        result["embeddings"] = {"ok": True, "dims": cfg.embedding_dims, "model": "offline"}
    if chat_provider(cfg) is not None:
        try:
            text = chat(
                [{"role": "user", "content": "Reply with the single word: ready"}], cfg, max_tokens=20
            )
            result["llm"] = {"ok": True, "sample": text.strip()[:40], "model": model_label(cfg)}
        except ProviderError as exc:
            result["llm"] = {"ok": False, "error": str(exc)}
    return result
