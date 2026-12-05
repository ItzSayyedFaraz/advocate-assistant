"""Privacy API: export my data, delete my account (D-135, D-136)."""

import datetime as dt
import threading

from django.conf import settings
from django.db import transaction
from django.http import FileResponse, Http404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import services as account_services
from apps.audit import service as audit
from apps.core.storage import get_storage

from . import erase
from .models import DataExport, DeletionRequest
from .tasks import build_export


def start_export(pk: int) -> None:
    """Celery in production; a background thread where there is no broker (e2e runs)."""
    if settings.PRIVACY_EXPORT_RUNNER == "thread":
        transaction.on_commit(lambda: threading.Thread(target=build_export, args=(pk,), daemon=True).start())
    else:
        transaction.on_commit(lambda: build_export.delay(pk))


EXPORTS_PER_DAY = 3
CONFIRM_WORD = "DELETE"


def export_json(e: DataExport) -> dict:
    return {
        "public_id": str(e.public_id),
        "scope": e.scope,
        "status": e.status,
        "size": e.size,
        "file_count": e.file_count,
        "created_at": e.created_at,
        "finished_at": e.finished_at,
        "expires_at": e.expires_at,
        "downloaded_at": e.downloaded_at,
        "download_url": f"/api/v1/privacy/exports/{e.public_id}/download/"
        if e.status == DataExport.Status.DONE
        else None,
    }


def deletion_json(user) -> dict:
    req = DeletionRequest.objects.filter(user=user, status=DeletionRequest.Status.PENDING).first()
    return {
        "pending": {"due_at": req.due_at, "requested_at": req.requested_at, "chamber": bool(req.chamber_id)}
        if req
        else None,
        "requirements": erase.requirements(user),
        "needs_code": bool(user.totp_enabled),
        "confirm_word": CONFIRM_WORD,
    }


class ExportsView(APIView):
    class ExportInput(serializers.Serializer):
        scope = serializers.ChoiceField(choices=DataExport.Scope.choices)

    @extend_schema(responses={200: None})
    def get(self, request):
        qs = DataExport.objects.filter(
            user=request.user, expires_at__gt=timezone.now()
        ) | DataExport.objects.filter(
            user=request.user,
            status__in=[DataExport.Status.PENDING, DataExport.Status.RUNNING, DataExport.Status.FAILED],
        )
        return Response(
            {
                "exports": [export_json(e) for e in qs.distinct()[:10]],
                "can_export_chamber": erase.owned_chamber(request.user) is not None,
            }
        )

    @extend_schema(request=ExportInput, responses={201: None})
    def post(self, request):
        data = self.ExportInput(data=request.data)
        data.is_valid(raise_exception=True)
        scope = data.validated_data["scope"]
        chamber = None
        if scope == DataExport.Scope.CHAMBER:
            chamber = erase.owned_chamber(request.user)
            if chamber is None:
                raise ValidationError(
                    {"scope": ["Only the senior advocate (chamber owner) can export the whole chamber."]},
                    code="owner_only",
                )
        recent = DataExport.objects.filter(
            user=request.user, created_at__gte=timezone.now() - dt.timedelta(days=1)
        )
        if recent.count() >= EXPORTS_PER_DAY:
            raise ValidationError(
                {"non_field_errors": [f"At most {EXPORTS_PER_DAY} exports a day."]}, code="export_limit"
            )
        if recent.filter(status__in=[DataExport.Status.PENDING, DataExport.Status.RUNNING]).exists():
            raise ValidationError(
                {"non_field_errors": ["An export is already being prepared."]}, code="export_running"
            )
        export = DataExport.objects.create(user=request.user, chamber=chamber, scope=scope)
        audit.record(
            "privacy.export_requested",
            request=request,
            chamber=chamber,
            obj=export,
            metadata={"scope": scope},
        )
        start_export(export.pk)
        return Response(export_json(export), status=status.HTTP_201_CREATED)


class ExportDownloadView(APIView):
    @extend_schema(responses={200: None})
    def get(self, request, public_id):
        e = DataExport.objects.filter(
            public_id=public_id,
            user=request.user,
            status=DataExport.Status.DONE,
            expires_at__gt=timezone.now(),
        ).first()
        if e is None:
            raise Http404
        DataExport.objects.filter(pk=e.pk).update(downloaded_at=timezone.now())
        audit.record(
            "privacy.export_downloaded",
            request=request,
            chamber=e.chamber,
            obj=e,
            metadata={"scope": e.scope},
        )
        name = f"advocate-assistant-{e.scope}-export-{timezone.localtime(e.finished_at):%Y-%m-%d}.zip"
        response = FileResponse(
            get_storage().open(e.storage_key),
            as_attachment=True,
            filename=name,
            content_type="application/zip",
        )
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        return response


class DeletionView(APIView):
    class DeletionInput(serializers.Serializer):
        password = serializers.CharField(trim_whitespace=False)
        code = serializers.CharField(required=False, allow_blank=True)
        confirm = serializers.CharField()

    @extend_schema(responses={200: None})
    def get(self, request):
        return Response(deletion_json(request.user))

    @extend_schema(request=DeletionInput, responses={201: None})
    def post(self, request):
        data = self.DeletionInput(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        if v["confirm"].strip() != CONFIRM_WORD:
            raise ValidationError({"confirm": [f"Type {CONFIRM_WORD} to confirm."]})
        if not request.user.check_password(v["password"]):
            raise ValidationError({"password": ["Password is not correct."]})
        if request.user.totp_enabled and not account_services.check_second_factor(
            request.user, v.get("code", "")
        ):
            raise ValidationError({"code": ["The code is not correct."]})
        erase.request_deletion(request.user, request=request)
        request.user.refresh_from_db()
        return Response(deletion_json(request.user), status=status.HTTP_201_CREATED)


class DeletionCancelView(APIView):
    @extend_schema(request=None, responses={200: None})
    def post(self, request):
        erase.cancel_deletion(request.user, request=request)
        request.user.refresh_from_db()
        return Response(deletion_json(request.user))
