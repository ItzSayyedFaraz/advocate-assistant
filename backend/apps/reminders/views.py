import string

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit import service as audit
from apps.chambers.permissions import IsChamberOwner

from . import templates
from .models import MessageTemplate, ReminderSettings, TemplateKind


class ReminderSettingsSerializer(serializers.ModelSerializer):
    hearing_offsets_days = serializers.ListField(
        child=serializers.IntegerField(min_value=0, max_value=30), min_length=1, max_length=5
    )
    send_hour = serializers.IntegerField(min_value=5, max_value=21)

    class Meta:
        model = ReminderSettings
        fields = ["hearing_offsets_days", "send_hour"]

    def validate_hearing_offsets_days(self, value):
        return sorted(set(value), reverse=True)


class ReminderSettingsView(APIView):
    permission_classes = [IsAuthenticated, IsChamberOwner]

    def _settings(self, request):
        return ReminderSettings.objects.get_or_create(chamber=request.membership.chamber)[0]

    @extend_schema(responses=ReminderSettingsSerializer)
    def get(self, request):
        return Response(ReminderSettingsSerializer(self._settings(request)).data)

    @extend_schema(request=ReminderSettingsSerializer, responses=ReminderSettingsSerializer)
    def patch(self, request):
        obj = self._settings(request)
        serializer = ReminderSettingsSerializer(obj, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        audit.record("reminder_settings.update", request=request, chamber=obj.chamber, obj=obj)
        return Response(serializer.data)


class TemplateWriteSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=TemplateKind.choices)
    language = serializers.ChoiceField(choices=["en", "mr"])
    body = serializers.CharField(max_length=1000)

    def validate(self, attrs):
        allowed = set(templates.PLACEHOLDERS[attrs["kind"]])
        try:
            used = {name for _, name, _, _ in string.Formatter().parse(attrs["body"]) if name is not None}
        except ValueError as exc:
            raise serializers.ValidationError({"body": ["Check the { } brackets."]}) from exc
        unknown = used - allowed
        if unknown:
            raise serializers.ValidationError(
                {"body": [f"Unknown placeholder(s): {', '.join('{' + u + '}' for u in sorted(unknown))}"]},
                code="unknown_placeholder",
            )
        return attrs


class MessageTemplateView(APIView):
    """List every template (custom or default) and save/reset the chamber's own wording."""

    permission_classes = [IsAuthenticated, IsChamberOwner]

    @extend_schema(responses={200: None})
    def get(self, request):
        chamber = request.membership.chamber
        custom = {(t.kind, t.language): t.body for t in MessageTemplate.objects.filter(chamber=chamber)}
        rows = []
        for kind in TemplateKind.values:
            for language in ("en", "mr"):
                rows.append(
                    {
                        "kind": kind,
                        "language": language,
                        "body": custom.get((kind, language), templates.DEFAULTS[kind][language]),
                        "is_default": (kind, language) not in custom,
                        "placeholders": templates.PLACEHOLDERS[kind],
                    }
                )
        return Response(rows)

    @extend_schema(request=TemplateWriteSerializer, responses={200: None})
    def put(self, request):
        serializer = TemplateWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data
        chamber = request.membership.chamber
        obj, _ = MessageTemplate.objects.update_or_create(
            chamber=chamber, kind=d["kind"], language=d["language"], defaults={"body": d["body"]}
        )
        audit.record("message_template.update", request=request, chamber=chamber, obj=obj)
        return Response({"kind": obj.kind, "language": obj.language, "body": obj.body, "is_default": False})

    @extend_schema(request=None, responses={204: None})
    def delete(self, request):
        kind, language = request.query_params.get("kind"), request.query_params.get("language")
        obj = get_object_or_404(
            MessageTemplate, chamber=request.membership.chamber, kind=kind, language=language
        )
        obj.delete()
        audit.record(
            "message_template.reset",
            request=request,
            chamber=request.membership.chamber,
            metadata={"kind": kind, "language": language},
        )
        return Response(status=status.HTTP_204_NO_CONTENT)
