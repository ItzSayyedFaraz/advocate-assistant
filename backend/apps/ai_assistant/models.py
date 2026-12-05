"""AI provider settings (one row). Engines and model names live here so a platform admin can
change them from the app; secrets (API keys) are read from the environment only and are never
stored in the database or returned by the API."""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models


class AISettings(models.Model):
    class Embeddings(models.TextChoices):
        HASHING = "hashing", "Offline word matching (no model)"
        OLLAMA = "ollama", "Ollama (free local model)"
        OPENAI = "openai", "OpenAI-compatible API"

    class LLM(models.TextChoices):
        NONE = "none", "Off"
        OLLAMA = "ollama", "Ollama (free local model)"
        SARVAM = "sarvam", "Sarvam AI (API key, India)"
        OPENAI = "openai", "OpenAI-compatible API"
        ANTHROPIC = "anthropic", "Claude (Anthropic API)"
        BEDROCK = "bedrock", "Claude on Amazon Bedrock"

    embeddings_engine = models.CharField(
        max_length=20, choices=Embeddings.choices, default=Embeddings.HASHING
    )
    ollama_url = models.CharField(max_length=200, default="http://127.0.0.1:11434")
    ollama_embed_model = models.CharField(max_length=100, default="bge-m3")
    embedding_dims = models.PositiveIntegerField(default=384, help_text="Set automatically from the model.")
    llm_provider = models.CharField(max_length=20, choices=LLM.choices, default=LLM.NONE)
    ollama_chat_model = models.CharField(max_length=100, default="llama3")
    sarvam_model = models.CharField(max_length=60, default="sarvam-105b")
    # OpenAI-compatible service (OpenAI, Gemini, Groq, OpenRouter, LM Studio, vLLM ...); key in env.
    openai_base_url = models.CharField(max_length=200, blank=True)
    openai_chat_model = models.CharField(max_length=100, blank=True)
    openai_embed_model = models.CharField(max_length=100, blank=True)
    anthropic_model = models.CharField(max_length=100, default="claude-opus-5-5")
    bedrock_region = models.CharField(max_length=30, default="ap-south-1")
    bedrock_model = models.CharField(max_length=120, blank=True)
    # Tuning for every chat model (some providers ignore the temperature).
    chat_context_tokens = models.PositiveIntegerField(
        default=4096, help_text="Ollama context window; larger needs more memory."
    )
    chat_temperature = models.FloatField(default=0.1)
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
        if self.embeddings_engine == self.Embeddings.OPENAI:
            return f"openai:{self.openai_embed_model}"
        return f"hashing:{self.embedding_dims}"


# ---------------------------------------------------------------- research sessions (Phase 8)


class ResearchSession(models.Model):
    """One research conversation. Private to its author; once saved to a case it can also be read
    (not changed) by chamber members who can see that case. Platform admins never see it."""

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    chamber = models.ForeignKey("chambers.Chamber", on_delete=models.CASCADE, related_name="+")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    case = models.ForeignKey(
        "cases.Case", null=True, blank=True, on_delete=models.SET_NULL, related_name="research_sessions"
    )
    case_documents = models.JSONField(
        default=list, blank=True, help_text="public_ids of the linked case's documents to read (empty = all)."
    )
    title = models.CharField(max_length=200)
    facts = models.TextField(max_length=20_000)
    court = models.CharField(max_length=200, blank=True)
    state = models.CharField(max_length=80, blank=True)
    incident_date = models.DateField(null=True, blank=True)
    language = models.CharField(max_length=5, default="en")
    saved_to_case_at = models.DateTimeField(null=True, blank=True)
    saved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at", "-id"]
        indexes = [models.Index(fields=["user", "-updated_at"]), models.Index(fields=["case"])]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(language__in=["en", "mr", "hi"]), name="research_session_language"
            )
        ]

    def __str__(self) -> str:
        return self.title


class ResearchMessage(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Waiting"
        RUNNING = "running", "Working"
        DONE = "done", "Done"
        FAILED = "failed", "Failed"

    class Mode(models.TextChoices):
        AI = "ai", "AI model with library sources"
        SOURCES = "sources", "Library sources only (no AI model)"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    session = models.ForeignKey(ResearchSession, on_delete=models.CASCADE, related_name="messages")
    question = models.TextField(max_length=5000, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    mode = models.CharField(max_length=10, choices=Mode.choices, default=Mode.SOURCES)
    model = models.CharField(max_length=120, blank=True)
    answer = models.JSONField(
        default=dict, blank=True, help_text="Structured answer; sources by database key."
    )
    error = models.CharField(max_length=300, blank=True)
    prompt_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    seconds = models.FloatField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self) -> str:
        return f"{self.session_id} {self.status}"


class AnswerClaim(models.Model):
    """One statement of an answer and the stored source it rests on (checked before display)."""

    class Label(models.TextChoices):
        VERIFIED = "verified_source", "Verified source"
        AI_SUMMARY = "ai_summary", "AI summary"
        NO_SOURCE = "no_source_found", "No source found"
        REMOVED = "removed", "Removed: referred to a source that is not in the library"

    message = models.ForeignKey(ResearchMessage, on_delete=models.CASCADE, related_name="claims")
    part = models.CharField(max_length=20)
    position = models.PositiveIntegerField()
    text = models.TextField(max_length=4000, blank=True)
    label = models.CharField(max_length=20, choices=Label.choices)
    section = models.ForeignKey(
        "library.Section", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    judgment_paragraph = models.ForeignKey(
        "library.JudgmentParagraph", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    document_paragraph = models.ForeignKey(
        "library.DocumentParagraph", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    case_document_version = models.ForeignKey(
        "documents.DocumentVersion", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    case_chunk = models.PositiveIntegerField(
        null=True, blank=True, help_text="Chunk number in the case file."
    )
    source_hash = models.CharField(
        max_length=16, blank=True, help_text="Hash of the cited text when answered."
    )

    class Meta:
        ordering = ["message", "part", "position"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(
                        section__isnull=True,
                        judgment_paragraph__isnull=True,
                        document_paragraph__isnull=True,
                        case_document_version__isnull=True,
                    )
                    | models.Q(
                        section__isnull=False,
                        judgment_paragraph__isnull=True,
                        document_paragraph__isnull=True,
                        case_document_version__isnull=True,
                    )
                    | models.Q(
                        section__isnull=True,
                        judgment_paragraph__isnull=False,
                        document_paragraph__isnull=True,
                        case_document_version__isnull=True,
                    )
                    | models.Q(
                        section__isnull=True,
                        judgment_paragraph__isnull=True,
                        document_paragraph__isnull=False,
                        case_document_version__isnull=True,
                    )
                    | models.Q(
                        section__isnull=True,
                        judgment_paragraph__isnull=True,
                        document_paragraph__isnull=True,
                        case_document_version__isnull=False,
                    )
                ),  # fmt: skip
                name="answer_claim_one_source",
            ),
            models.CheckConstraint(
                condition=models.Q(label__in=["verified_source", "ai_summary", "no_source_found", "removed"]),
                name="answer_claim_label",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.part}#{self.position} {self.label}"


class EvalCase(models.Model):
    """A test question with the sources a good answer must use (loaded from eval/questions.json)."""

    code = models.SlugField(max_length=40, unique=True)
    question = models.TextField()
    facts = models.TextField(blank=True, help_text="Facts typed apart from the question (wording tests).")
    language = models.CharField(max_length=5, default="en")
    kind = models.CharField(max_length=20, default="normal", help_text="normal | no_source | injection")
    expected = models.JSONField(default=list, blank=True, help_text='e.g. [{"section": "bns:103"}]')
    case_text = models.TextField(blank=True, help_text="Synthetic case-file text (injection tests).")
    incident_date = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["code"]

    def __str__(self) -> str:
        return self.code


class EvalRun(models.Model):
    class Status(models.TextChoices):
        RUNNING = "running", "Running"
        DONE = "done", "Done"
        FAILED = "failed", "Failed"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.RUNNING)
    mode = models.CharField(max_length=10, default="sources")
    model = models.CharField(max_length=120, blank=True)
    embedding_model = models.CharField(max_length=120, blank=True)
    metrics = models.JSONField(default=dict, blank=True)
    results = models.JSONField(default=list, blank=True)
    message = models.CharField(max_length=300, blank=True)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"eval {self.created_at:%Y-%m-%d} {self.mode}"


class FeedbackSharing(models.Model):
    """The chamber owner's one-time agreement that feedback **signals** (never client text) may
    improve the assistant for all users (owner decision D-120, option 2b). Off until agreed."""

    chamber = models.OneToOneField(
        "chambers.Chamber", on_delete=models.CASCADE, related_name="ai_feedback_sharing"
    )
    enabled = models.BooleanField(default=False)
    agreed_at = models.DateTimeField(null=True, blank=True)
    agreed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    stopped_at = models.DateTimeField(null=True, blank=True)

    def __str__(self) -> str:
        return f"feedback sharing {self.chamber_id}: {self.enabled}"


class AnswerFeedback(models.Model):
    """An advocate's mark on one answer: a statement / source (part + position) or the whole answer
    (a missing law). Private to the chamber. ``shared`` is fixed when given: true only if the owner
    had agreed to sharing at that moment; only the structured signal is ever shown outside the chamber."""

    class Kind(models.TextChoices):
        USEFUL_SOURCE = "useful_source", "Useful source"
        WRONG_SOURCE = "wrong_source", "Wrong or irrelevant source"
        WRONG_STATEMENT = "wrong_statement", "Wrong statement"
        MISSING_LAW = "missing_law", "Law missing"

    class Review(models.TextChoices):
        NEW = "new", "Not reviewed"
        EVAL_CASE = "eval_case", "Added as an evaluation question"
        GLOSSARY = "glossary", "Everyday-word / glossary entry needed"
        LIBRARY_GAP = "library_gap", "Act or judgment to add to the library"
        RETRIEVAL = "retrieval", "Search / ranking change needed"
        NO_ACTION = "no_action", "No action"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    message = models.ForeignKey(ResearchMessage, on_delete=models.CASCADE, related_name="feedback")
    chamber = models.ForeignKey("chambers.Chamber", on_delete=models.CASCADE, related_name="+")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    part = models.CharField(max_length=20, blank=True)
    position = models.PositiveIntegerField(null=True, blank=True)
    # library sources of the marked statement, e.g. ["section:bns:103", "judgment:<uuid>#12"]
    sources = models.JSONField(default=list, blank=True)
    missing_act = models.CharField(max_length=120, blank=True)
    missing_section = models.CharField(max_length=40, blank=True)
    note = models.CharField(max_length=500, blank=True, help_text="Private to the chamber; never shared.")
    shared = models.BooleanField(default=False)
    language = models.CharField(max_length=5, blank=True)
    mode = models.CharField(max_length=10, blank=True)
    model_name = models.CharField(max_length=120, blank=True)
    review = models.CharField(max_length=15, choices=Review.choices, default=Review.NEW)
    review_note = models.CharField(max_length=500, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    eval_case = models.ForeignKey(
        EvalCase, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["shared", "review", "-created_at"])]
        constraints = [
            models.UniqueConstraint(
                fields=["message", "user", "part", "position"],
                condition=models.Q(position__isnull=False),
                name="one_mark_per_statement",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.kind} on {self.message_id}"
