"""AI settings API (platform admins). Changing the embedding engine/model re-embeds the library
in the background. API keys are never accepted or returned here (environment only)."""

from __future__ import annotations

from django.conf import settings
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit import service as audit
from apps.library import embeddings, services
from apps.library.models import IngestRun
from apps.library.views import IsPlatformAdmin

from . import providers
from .models import AISettings


def settings_json(cfg: AISettings) -> dict:
    return {
        "embeddings_engine": cfg.embeddings_engine,
        "ollama_url": cfg.ollama_url,
        "ollama_embed_model": cfg.ollama_embed_model,
        "embedding_dims": cfg.embedding_dims,
        "embedding_model": cfg.embedding_model_name(),
        "llm_provider": cfg.llm_provider,
        "ollama_chat_model": cfg.ollama_chat_model,
        "sarvam_model": cfg.sarvam_model,
        "sarvam_models": list(providers.SARVAM_MODELS),
        "sarvam_key_configured": bool(settings.SARVAM_API_KEY),
        "reembed_running": IngestRun.objects.filter(
            kind=IngestRun.Kind.EMBEDDINGS, status__in=[IngestRun.Status.QUEUED, IngestRun.Status.RUNNING]
        ).exists(),
    }


class AISettingsSerializer(serializers.Serializer):
    embeddings_engine = serializers.ChoiceField(choices=AISettings.Embeddings.choices, required=False)
    ollama_url = serializers.RegexField(
        r"^https?://(127\.0\.0\.1|localhost|ollama)(:\d+)?/?$", required=False
    )
    ollama_embed_model = serializers.RegexField(r"^[A-Za-z0-9._:/-]{1,100}$", required=False)
    llm_provider = serializers.ChoiceField(choices=AISettings.LLM.choices, required=False)
    ollama_chat_model = serializers.RegexField(r"^[A-Za-z0-9._:/-]{1,100}$", required=False)
    sarvam_model = serializers.ChoiceField(choices=providers.SARVAM_MODELS, required=False)


class AISettingsView(APIView):
    permission_classes = [IsAuthenticated, IsPlatformAdmin]

    @extend_schema(responses={200: None})
    def get(self, request):
        return Response(settings_json(AISettings.current()))

    @extend_schema(request=AISettingsSerializer, responses={200: None})
    def patch(self, request):
        ser = AISettingsSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        cfg = AISettings.current()
        before = cfg.embedding_model_name()
        for k, v in ser.validated_data.items():
            setattr(cfg, k, v)
        if cfg.embedding_model_name() != before:
            # New vectors are needed. Check the model answers first and learn its size.
            if cfg.embeddings_engine == AISettings.Embeddings.OLLAMA:
                try:
                    cfg.embedding_dims = len(providers.ollama_embed(["test"], cfg)[0])
                except providers.ProviderError as exc:
                    raise ValidationError({"embeddings_engine": [str(exc)]}) from exc
            else:
                cfg.embedding_dims = embeddings.HASHING_DIMS
            cfg.updated_by = request.user
            cfg.save()
            services.reset_embeddings(cfg.embedding_dims)
            services.start_run(IngestRun.Kind.EMBEDDINGS, "manual", {}, user=request.user)
        else:
            cfg.updated_by = request.user
            cfg.save()
        audit.record(
            "ai.settings.update", request=request, obj=cfg, metadata={"fields": sorted(ser.validated_data)}
        )
        return Response(settings_json(cfg))


class AITestView(APIView):
    permission_classes = [IsAuthenticated, IsPlatformAdmin]

    @extend_schema(request=None, responses={200: None})
    def post(self, request):
        return Response(providers.test_connection())


# ---------------------------------------------------------------- evaluation (platform admins)


def eval_json(run, results: bool = False) -> dict:
    out = {
        "public_id": str(run.public_id),
        "status": run.status,
        "mode": run.mode,
        "model": run.model,
        "embedding_model": run.embedding_model,
        "metrics": run.metrics,
        "message": run.message,
        "created_at": run.created_at.isoformat(),
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
    }
    if results:
        out["results"] = run.results
    return out


class EvalStartSerializer(serializers.Serializer):
    mode = serializers.ChoiceField(choices=["sources", "ai"])


class EvalListView(APIView):
    permission_classes = [IsAuthenticated, IsPlatformAdmin]

    @extend_schema(operation_id="ai_eval_list", responses={200: None})
    def get(self, request):
        from .models import EvalRun

        return Response([eval_json(r) for r in EvalRun.objects.all()[:20]])

    @extend_schema(request=EvalStartSerializer, responses={202: None})
    def post(self, request):
        from .evaluation import start_eval
        from .models import EvalRun

        ser = EvalStartSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        if EvalRun.objects.filter(status=EvalRun.Status.RUNNING).exists():
            raise ValidationError({"mode": ["An evaluation is already running."]}, code="busy")
        if ser.validated_data["mode"] == "ai" and AISettings.current().llm_provider == AISettings.LLM.NONE:
            raise ValidationError({"mode": ["Switch on an AI chat model first."]}, code="ai_off")
        run = start_eval(ser.validated_data["mode"], request.user)
        audit.record("ai.eval.start", request=request, obj=run, metadata={"mode": run.mode})
        return Response(eval_json(run), status=202)


class EvalDetailView(APIView):
    permission_classes = [IsAuthenticated, IsPlatformAdmin]

    @extend_schema(responses={200: None})
    def get(self, request, public_id):
        from django.shortcuts import get_object_or_404

        from .models import EvalRun

        return Response(eval_json(get_object_or_404(EvalRun, public_id=public_id), results=True))
