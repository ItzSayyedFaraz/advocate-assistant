from django.conf import settings
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from . import health


class HealthView(APIView):
    """Public liveness/readiness check. Reveals no data, only ok/error per dependency."""

    permission_classes = [AllowAny]
    authentication_classes: list = []

    @extend_schema(
        responses=inline_serializer(
            "Health",
            fields={
                "status": serializers.ChoiceField(choices=["ok", "degraded"]),
                "version": serializers.CharField(),
                "checks": serializers.DictField(child=serializers.CharField()),
            },
        )
    )
    def get(self, request: Request) -> Response:
        checks = {
            "database": health.check_database(),
            "pgvector": health.check_pgvector(),
            "redis": health.check_redis(),
        }
        healthy = all(v in ("ok", "not_applicable") for v in checks.values())
        return Response(
            {"status": "ok" if healthy else "degraded", "version": settings.APP_VERSION, "checks": checks},
            status=status.HTTP_200_OK if healthy else status.HTTP_503_SERVICE_UNAVAILABLE,
        )
