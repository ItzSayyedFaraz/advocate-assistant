"""AI provider adapters: every provider goes through one registry, keys stay in the environment,
and adding a model is a settings change (no network calls here - every service is faked)."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from apps.accounts.models import AccountType
from apps.ai_assistant import providers
from apps.ai_assistant.models import AISettings
from apps.library import embeddings

from .conftest import client_for, make_user

pytestmark = pytest.mark.django_db
MSGS = [{"role": "system", "content": "Rules."}, {"role": "user", "content": "Question?"}]


@pytest.fixture
def admin():
    return client_for(make_user("prov.admin@example.test", account_type=AccountType.ADMIN))


@pytest.fixture
def capture(monkeypatch):
    """Fake HTTP: records each request and answers from `replies` (dict or ProviderError)."""
    sent: list[dict] = []
    replies: list = []

    def post(url, body, headers=None, timeout=60):
        sent.append({"url": url, "body": body, "headers": headers or {}, "timeout": timeout})
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(providers, "_post", post)
    return sent, replies


def test_every_llm_choice_has_a_registered_provider():
    assert set(providers.CHAT_PROVIDERS) == {c for c in AISettings.LLM.values if c != "none"}
    cfg = AISettings.current()
    assert providers.chat_provider(cfg) is None and providers.model_label(cfg) == ""
    with pytest.raises(providers.ProviderError, match="No AI chat model"):
        providers.chat_full(MSGS, cfg)


def test_ollama_uses_context_size_and_temperature_from_settings(capture):
    sent, replies = capture
    cfg = AISettings.current()
    cfg.llm_provider, cfg.ollama_chat_model = "ollama", "qwen2.5:7b"
    cfg.chat_context_tokens, cfg.chat_temperature = 16384, 0.3
    replies.append({"message": {"content": "{}"}, "prompt_eval_count": 12, "eval_count": 3})
    text, usage = providers.chat_full(MSGS, cfg, max_tokens=50, json_mode=True)
    body = sent[0]["body"]
    assert body["options"] == {"num_predict": 50, "temperature": 0.3, "num_ctx": 16384}
    assert body["format"] == "json" and body["model"] == "qwen2.5:7b"
    assert usage == {"prompt_tokens": 12, "output_tokens": 3, "model": "ollama:qwen2.5:7b"}
    assert providers.is_external(cfg) is False


def test_openai_compatible_service_request_and_json_mode_fallback(capture, settings):
    sent, replies = capture
    settings.OPENAI_COMPAT_API_KEY = "sk-synthetic"
    cfg = AISettings.current()
    cfg.llm_provider = "openai"
    cfg.openai_base_url, cfg.openai_chat_model = "https://api.example.test/v1/", "some-model"
    ok = {
        "choices": [{"message": {"content": "ready"}}],
        "usage": {"prompt_tokens": 5, "completion_tokens": 1},
    }
    replies.append(ok)
    text, usage = providers.chat_full(MSGS, cfg, max_tokens=40, json_mode=True)
    assert text == "ready" and usage["model"] == "openai:some-model" and usage["prompt_tokens"] == 5
    assert sent[0]["url"] == "https://api.example.test/v1/chat/completions"
    assert sent[0]["headers"] == {"Authorization": "Bearer sk-synthetic"}
    assert sent[0]["body"]["response_format"] == {"type": "json_object"}
    assert sent[0]["body"]["messages"] == MSGS  # OpenAI style keeps the system message in place
    # a server that does not know JSON mode answers 400: asked again without it
    replies.extend([providers.ProviderError("bad", 400), ok])
    assert providers.chat_full(MSGS, cfg, json_mode=True)[0] == "ready"
    assert "response_format" not in sent[-1]["body"]
    # any other error is reported, not retried
    replies.append(providers.ProviderError("down", 503))
    with pytest.raises(providers.ProviderError):
        providers.chat_full(MSGS, cfg, json_mode=True)
    assert providers.is_external(cfg) is True


def test_openai_compatible_local_server_needs_no_key_but_cloud_does(capture, settings):
    sent, replies = capture
    settings.OPENAI_COMPAT_API_KEY = ""
    cfg = AISettings.current()
    cfg.llm_provider, cfg.openai_chat_model = "openai", "local-model"
    cfg.openai_base_url = "http://127.0.0.1:1234/v1"  # e.g. LM Studio
    replies.append({"choices": [{"message": {"content": "ready"}}]})
    assert providers.chat(MSGS, cfg) == "ready" and sent[0]["headers"] == {}
    assert providers.is_external(cfg) is False
    cfg.openai_base_url = "https://api.example.test/v1"
    with pytest.raises(providers.ProviderError, match="OPENAI_COMPAT_API_KEY"):
        providers.chat(MSGS, cfg)


def test_openai_compatible_embeddings_feed_the_library_search(capture, settings):
    sent, replies = capture
    settings.OPENAI_COMPAT_API_KEY = "sk-synthetic"
    cfg = AISettings.current()
    cfg.embeddings_engine = "openai"
    cfg.openai_base_url, cfg.openai_embed_model = "https://api.example.test/v1", "embed-small"
    cfg.save()
    replies.append({"data": [{"index": 1, "embedding": [0.0, 2.0]}, {"index": 0, "embedding": [3.0, 4.0]}]})
    vecs = embeddings.embed(["a", "b"])
    assert sent[0]["url"].endswith("/embeddings") and sent[0]["body"] == {
        "model": "embed-small",
        "input": ["a", "b"],
    }
    assert vecs.shape == (2, 2) and vecs[0].tolist() == pytest.approx(
        [0.6, 0.8]
    )  # order by index, normalised
    assert cfg.embedding_model_name() == "openai:embed-small"


class FakeClaude:
    """Stands in for the anthropic SDK client: records the call, returns a canned message."""

    def __init__(self, stop_reason="end_turn", **kwargs):
        self.kwargs, self.calls, self.stop_reason = kwargs, [], stop_reason
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    def create(self, **kw):
        self.calls.append(kw)
        return SimpleNamespace(
            stop_reason=self.stop_reason,
            content=[
                SimpleNamespace(type="thinking", thinking=""),
                SimpleNamespace(type="text", text='{"ok": 1}'),
            ],
            usage=SimpleNamespace(input_tokens=100, output_tokens=20),
        )


def test_claude_via_anthropic_api(monkeypatch, settings):
    import anthropic

    made: list[FakeClaude] = []
    monkeypatch.setattr(anthropic, "Anthropic", lambda **kw: made.append(FakeClaude(**kw)) or made[-1])
    cfg = AISettings.current()
    cfg.llm_provider = "anthropic"
    settings.ANTHROPIC_API_KEY = ""
    with pytest.raises(providers.ProviderError, match="ANTHROPIC_API_KEY"):
        providers.chat_full(MSGS, cfg)
    settings.ANTHROPIC_API_KEY = "sk-ant-synthetic"
    text, usage = providers.chat_full(MSGS, cfg, max_tokens=900, json_mode=True)
    call = made[-1].calls[0]
    assert text == '{"ok": 1}' and usage == {
        "prompt_tokens": 100,
        "output_tokens": 20,
        "model": "anthropic:claude-opus-5-5",
    }
    assert call["system"] == "Rules." and call["messages"] == [{"role": "user", "content": "Question?"}]
    assert call["model"] == "claude-opus-5-5" and call["max_tokens"] >= 16000
    assert "temperature" not in call  # current Claude models reject sampling settings
    assert call["fallbacks"] == "default" and call["betas"] == ["server-side-fallback-2026-07-01"]
    assert made[-1].kwargs["api_key"] == "sk-ant-synthetic"
    # an older model gets no fallback option; a refusal becomes a safe error
    cfg.anthropic_model = "claude-haiku-4-5"
    providers.chat_full(MSGS, cfg)
    assert "fallbacks" not in made[-1].calls[0]
    monkeypatch.setattr(anthropic, "Anthropic", lambda **kw: FakeClaude(stop_reason="refusal"))
    with pytest.raises(providers.ProviderError, match="declined"):
        providers.chat_full(MSGS, cfg)


def test_claude_on_amazon_bedrock(monkeypatch):
    import anthropic

    made: list[FakeClaude] = []
    monkeypatch.setattr(
        anthropic, "AnthropicBedrockMantle", lambda **kw: made.append(FakeClaude(**kw)) or made[-1]
    )
    cfg = AISettings.current()
    cfg.llm_provider, cfg.bedrock_model = "bedrock", "anthropic.claude-opus-5-5"
    text, usage = providers.chat_full(MSGS, cfg)
    assert (
        made[0].kwargs["aws_region"] == "ap-south-1"
        and made[0].calls[0]["model"] == "anthropic.claude-opus-5-5"
    )
    assert "fallbacks" not in made[0].calls[0] and usage["model"] == "bedrock:anthropic.claude-opus-5-5"


def test_admin_settings_switch_providers_validate_and_never_return_keys(admin, settings):
    settings.ANTHROPIC_API_KEY = "sk-ant-synthetic-secret"
    settings.OPENAI_COMPAT_API_KEY = "sk-openai-synthetic-secret"
    r = admin.get("/api/v1/ai/settings/").json()
    assert r["keys_configured"]["anthropic"] is True and r["keys_configured"]["openai"] is True
    assert "synthetic-secret" not in json.dumps(r)
    patch = lambda body: admin.patch("/api/v1/ai/settings/", body, format="json")  # noqa: E731
    # an OpenAI-compatible provider needs an address and a model
    assert patch({"llm_provider": "openai"}).status_code == 400
    # plain http to an outside host is refused (keys and case text would travel unencrypted)
    assert patch({"openai_base_url": "http://api.example.test/v1"}).status_code == 400
    assert patch({"openai_base_url": "https://api.example.test/v1?x=1"}).status_code == 400
    r = patch(
        {
            "llm_provider": "openai",
            "openai_base_url": "https://api.example.test/v1",
            "openai_chat_model": "gpt-x",
        }
    )
    assert r.status_code == 200 and r.json()["chat_model"] == "openai:gpt-x" and r.json()["external"] is True
    r = patch({"openai_base_url": "http://192.168.1.20:8000/v1"})  # a model server on the office network
    assert r.status_code == 200 and r.json()["external"] is False
    assert patch({"llm_provider": "bedrock"}).status_code == 400  # model ID needed
    r = patch(
        {
            "llm_provider": "bedrock",
            "bedrock_model": "anthropic.claude-opus-5-5",
            "bedrock_region": "us-east-1",
        }
    )
    assert r.status_code == 200 and r.json()["chat_model"] == "bedrock:anthropic.claude-opus-5-5"
    assert patch({"bedrock_region": "Mumbai"}).status_code == 400
    r = patch(
        {
            "llm_provider": "anthropic",
            "anthropic_model": "claude-sonnet-5-5",
            "chat_temperature": 0.2,
            "chat_context_tokens": 8192,
        }
    )
    assert r.status_code == 200 and r.json()["chat_model"] == "anthropic:claude-sonnet-5-5"
    assert (
        patch({"chat_temperature": 2}).status_code == 400
        and patch({"chat_context_tokens": 10}).status_code == 400
    )
    cfg = AISettings.current()
    assert (cfg.chat_temperature, cfg.chat_context_tokens) == (0.2, 8192)
    # an OpenAI-compatible search model needs its name before switching
    assert patch({"embeddings_engine": "openai", "openai_embed_model": ""}).status_code == 400


def test_advocates_are_told_when_text_leaves_the_server(settings):
    cfg = AISettings.current()
    for provider, external in [("ollama", False), ("sarvam", True), ("anthropic", True), ("bedrock", True)]:
        cfg.llm_provider = provider
        assert providers.is_external(cfg) is external, provider
    # an Ollama "cloud" model looks local but is run by ollama.com
    cfg.llm_provider, cfg.ollama_chat_model = "ollama", "gpt-oss:120b-cloud"
    assert providers.is_external(cfg) is True
    cfg.ollama_chat_model = "llama3.2:3b"
    assert providers.is_external(cfg) is False
