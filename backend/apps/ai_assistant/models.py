"""AI provider settings (one row). Engines and model names live here so a platform admin can
change them from the app; secrets (API keys) are read from the environment only and are never
stored in the database or returned by the API."""

from __future__ import annotations

from django.conf import settings
from django.db import models


class AISettings(models.Model):
    class Embeddings(models.TextChoices):
        HASHING = "hashing", "Offline word matching (no model)"
        OLLAMA = "ollama", "Ollama (free local model)"

    class LLM(models.TextChoices):
        NONE = "none", "Off"
        OLLAMA = "ollama", "Ollama (free local model)"
        SARVAM = "sarvam", "Sarvam AI (API key, India)"

    embeddings_engine = models.CharField(
        max_length=20, choices=Embeddings.choices, default=Embeddings.HASHING
    )
    ollama_url = models.CharField(max_length=200, default="http://127.0.0.1:11434")
    ollama_embed_model = models.CharField(max_length=100, default="bge-m3")
    embedding_dims = models.PositiveIntegerField(default=384, help_text="Set automatically from the model.")
    llm_provider = models.CharField(max_length=20, choices=LLM.choices, default=LLM.NONE)
    ollama_chat_model = models.CharField(max_length=100, default="llama3")
    sarvam_model = models.CharField(max_length=60, default="sarvam-105b")
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        verbose_name = "AI settings"
        verbose_name_plural = "AI settings"

    def __str__(self) -> str:
        return f"embeddings={self.embeddings_engine}, llm={self.llm_provider}"

    @classmethod
    def current(cls) -> AISettings:
        obj = cls.objects.filter(pk=1).first()
        if obj is None:
            obj = cls(
                pk=1,
                embeddings_engine=settings.EMBEDDINGS_ENGINE,
                ollama_url=settings.OLLAMA_URL,
                ollama_embed_model=settings.OLLAMA_EMBED_MODEL,
                embedding_dims=settings.EMBEDDING_DIMS,
            )
            obj.save()
        return obj

    def embedding_model_name(self) -> str:
        if self.embeddings_engine == self.Embeddings.OLLAMA:
            return f"ollama:{self.ollama_embed_model}"
        return f"hashing:{self.embedding_dims}"
