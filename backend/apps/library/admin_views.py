"""Library administration (platform admins only): sources to keep in sync, sync schedule,
uploads of other authentic material, import history. Every change is written to the audit log."""

from __future__ import annotations

import re
from urllib.parse import urlparse

from django.conf import settings
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit import service as audit
from apps.core import files

from . import services, sources
from .models import Document, Feed, IngestRun, LibrarySettings
from .views import IsPlatformAdmin

# The server downloads act PDFs itself, so only official hosts are allowed (no SSRF to internal URLs).
OFFICIAL_ACT_HOSTS = {
    "www.indiacode.nic.in",
    "indiacode.nic.in",
    "legislative.gov.in",
    "www.legislative.gov.in",
    "egazette.gov.in",
    "egazette.nic.in",
}
BENCH = re.compile(r"^[A-Za-z0-9_\-]{1,40}$")
PERMS = [IsAuthenticated, IsPlatformAdmin]


def run_json(r: IngestRun) -> dict:
    return {
        "public_id": str(r.public_id),
        "source": r.source.code,
        "kind": r.kind,
        "feed": r.feed.name if r.feed_id else None,
        "trigger": r.trigger,
        "status": r.status,
        "added": r.added,
        "updated": r.updated,
        "skipped": r.skipped,
        "failed": r.failed,
        "message": r.message,
        "created_at": r.created_at.isoformat(),
        "finished_at": r.finished_at.isoformat() if r.finished_at else None,
    }


def feed_json(f: Feed, cfg: LibrarySettings | None = None) -> dict:
    last = f.runs.order_by("-created_at").first()
    slot = None
    if cfg and cfg.auto_sync and f.enabled:
        nxt = services.last_slot(f, cfg, timezone.now())
        if nxt is not None:
            step = timezone.timedelta(days=1 if f.schedule == Feed.Schedule.DAILY else 7)
            slot = (nxt + step if f.last_synced_at and f.last_synced_at >= nxt else nxt).isoformat()
    return {
        "public_id": str(f.public_id),
        "name": f.name,
        "kind": f.kind,
        "config": f.config,
        "schedule": f.schedule,
        "mode": f.mode,
        "per_run_limit": f.per_run_limit,
        "enabled": f.enabled,
        "last_synced_at": f.last_synced_at.isoformat() if f.last_synced_at else None,
        "next_sync": slot,
        "busy": services.busy(f),
        "last_run": run_json(last) if last else None,
    }


class FeedSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=200)
    kind = serializers.ChoiceField(choices=Feed.Kind.choices)
    config = serializers.DictField()
    schedule = serializers.ChoiceField(choices=Feed.Schedule.choices, default=Feed.Schedule.MANUAL)
    mode = serializers.ChoiceField(choices=Feed.Mode.choices, default=Feed.Mode.NEW_ONLY)
    per_run_limit = serializers.IntegerField(min_value=1, max_value=5000, default=200)
    enabled = serializers.BooleanField(default=True)

    def validate(self, data):
        kind = data.get("kind") or getattr(self.instance, "kind", None)
        c = data.get("config", getattr(self.instance, "config", {})) or {}
        clean: dict = {}
        if kind in (Feed.Kind.SC_JUDGMENTS, Feed.Kind.HC_JUDGMENTS):
            year = str(c.get("year", "current"))
            if year != "current" and not (year.isdigit() and 1950 <= int(year) <= timezone.localdate().year):
                raise ValidationError({"config": ['Year must be "current" or between 1950 and this year.']})
            clean["year"] = year
            if kind == Feed.Kind.HC_JUDGMENTS:
                if c.get("court") not in sources.HIGH_COURTS:
                    raise ValidationError({"config": ["Choose a High Court from the list."]})
                if not BENCH.match(str(c.get("bench", ""))):
                    raise ValidationError({"config": ["Choose a bench (use 'Find benches')."]})
                clean |= {"court": c["court"], "bench": c["bench"]}
        else:
            code = str(c.get("code", ""))
            if not re.match(r"^[a-z0-9][a-z0-9-]{1,39}$", code):
                raise ValidationError(
                    {"config": ["Act code: lower-case letters, digits and dashes, e.g. bnss."]}
                )
            url = str(c.get("url", ""))
            parsed = urlparse(url)
            if parsed.scheme != "https" or parsed.hostname not in OFFICIAL_ACT_HOSTS:
                raise ValidationError(
                    {
                        "config": [
                            "The act URL must be an https link on India Code, "
                            "legislative.gov.in or e-Gazette."
                        ]
                    }
                )
            info = c.get("info") or {}
            known = sources.ACTS.get(code, {})
            title = info.get("short_title") or known.get("short_title")
            year = info.get("year") or known.get("year")
            if not title or not str(year).isdigit():
                raise ValidationError({"config": ["Give the act's short title and year."]})
            clean |= {"code": code, "url": url, "info": {
                "short_title": str(title)[:200], "year": int(year),
                "status": info.get("status") if info.get("status") in ("in_force", "repealed") else known.get(
                    "status", "in_force"),
                "level": info.get("level") if info.get("level") in ("central", "state") else "central",
                "state": str(info.get("state", ""))[:80],
            }}  # fmt: skip
        data["config"] = clean
        return data


class FeedListView(APIView):
    permission_classes = PERMS

    @extend_schema(responses={200: None}, operation_id="library_admin_feeds_list")
    def get(self, request):
        cfg = LibrarySettings.current()
        return Response([feed_json(f, cfg) for f in Feed.objects.all()])

    @extend_schema(request=FeedSerializer, responses={201: None})
    def post(self, request):
        ser = FeedSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        if Feed.objects.filter(name__iexact=ser.validated_data["name"]).exists():
            raise ValidationError({"name": ["A source with this name already exists."]})
        feed = Feed.objects.create(created_by=request.user, **ser.validated_data)
        audit.record("library.feed.create", request=request, obj=feed, metadata={"kind": feed.kind})
        return Response(feed_json(feed, LibrarySettings.current()), status=status.HTTP_201_CREATED)


class FeedDetailView(APIView):
    permission_classes = PERMS

    @extend_schema(request=FeedSerializer, responses={200: None})
    def patch(self, request, public_id):
        feed = get_object_or_404(Feed, public_id=public_id)
        ser = FeedSerializer(feed, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        for k, v in ser.validated_data.items():
            if k != "kind":  # kind cannot change; make a new source instead
                setattr(feed, k, v)
        feed.save()
        audit.record(
            "library.feed.update", request=request, obj=feed, metadata={"fields": sorted(ser.validated_data)}
        )
        return Response(feed_json(feed, LibrarySettings.current()))

    @extend_schema(responses={204: None})
    def delete(self, request, public_id):
        feed = get_object_or_404(Feed, public_id=public_id)
        audit.record("library.feed.delete", request=request, obj=feed)
        feed.delete()  # imported judgments/acts stay in the library
        return Response(status=status.HTTP_204_NO_CONTENT)


class FeedSyncView(APIView):
    permission_classes = PERMS

    @extend_schema(request=None, responses={202: None})
    def post(self, request, public_id):
        feed = get_object_or_404(Feed, public_id=public_id)
        try:
            run = services.sync_feed(feed, user=request.user)
        except services.IngestError as exc:
            raise ValidationError({"detail": str(exc)}) from exc
        audit.record("library.feed.sync", request=request, obj=feed)
        return Response(run_json(run), status=status.HTTP_202_ACCEPTED)


class CourtsView(APIView):
    permission_classes = PERMS

    @extend_schema(responses={200: None})
    def get(self, request):
        return Response([{"code": k, "name": v} for k, v in sources.HIGH_COURTS.items()])


class BenchesView(APIView):
    permission_classes = PERMS

    @extend_schema(
        parameters=[OpenApiParameter("court", str), OpenApiParameter("year", int)], responses={200: None}
    )
    def get(self, request):
        court = request.query_params.get("court", "")
        year = request.query_params.get("year", "")
        if court not in sources.HIGH_COURTS or not year.isdigit():
            raise ValidationError({"detail": "Choose a High Court and a year."})
        try:
            benches = sources.list_benches(int(year), court)
        except Exception as exc:  # noqa: BLE001
            raise ValidationError(
                {"detail": f"The dataset could not be reached ({type(exc).__name__})."}
            ) from exc
        return Response({"benches": benches})


class SyncSettingsSerializer(serializers.Serializer):
    auto_sync = serializers.BooleanField(required=False)
    daily_hour = serializers.IntegerField(min_value=0, max_value=23, required=False)
    weekly_weekday = serializers.IntegerField(min_value=0, max_value=6, required=False)


def settings_json(cfg: LibrarySettings) -> dict:
    return {"auto_sync": cfg.auto_sync, "daily_hour": cfg.daily_hour, "weekly_weekday": cfg.weekly_weekday}


class SyncSettingsView(APIView):
    permission_classes = PERMS

    @extend_schema(responses={200: None})
    def get(self, request):
        return Response(settings_json(LibrarySettings.current()))

    @extend_schema(request=SyncSettingsSerializer, responses={200: None})
    def patch(self, request):
        ser = SyncSettingsSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        cfg = LibrarySettings.current()
        for k, v in ser.validated_data.items():
            setattr(cfg, k, v)
        cfg.updated_by = request.user
        cfg.save()
        audit.record("library.settings.update", request=request, obj=cfg, metadata=dict(ser.validated_data))
        return Response(settings_json(cfg))


class UploadSerializer(serializers.Serializer):
    file = serializers.FileField()
    kind = serializers.ChoiceField(choices=["act", "judgment", "document"])
    title = serializers.CharField(max_length=500)
    licence = serializers.CharField(
        max_length=100, help_text="Licence or reuse basis, e.g. Government of India."
    )
    origin_note = serializers.CharField(max_length=300, help_text="Where it came from (publisher / website).")
    source_url = serializers.URLField(required=False, allow_blank=True, max_length=600)
    language = serializers.ChoiceField(choices=["en", "hi", "mr", "other"], default="en")
    country = serializers.CharField(max_length=2, default="IN")
    state = serializers.CharField(max_length=80, required=False, allow_blank=True, default="")
    # act
    code = serializers.CharField(required=False, allow_blank=True, max_length=40)
    year = serializers.IntegerField(required=False, min_value=1800, max_value=2100)
    level = serializers.ChoiceField(choices=["central", "state"], required=False, default="central")
    act_status = serializers.ChoiceField(choices=["in_force", "repealed"], required=False, default="in_force")
    # judgment
    court_level = serializers.ChoiceField(choices=["supreme", "high"], required=False)
    court_name = serializers.CharField(required=False, allow_blank=True, max_length=120)
    decision_date = serializers.DateField(required=False)
    citation = serializers.CharField(required=False, allow_blank=True, max_length=60)
    case_number = serializers.CharField(required=False, allow_blank=True, max_length=200)
    judges = serializers.CharField(required=False, allow_blank=True, max_length=500)
    # document
    doc_type = serializers.ChoiceField(choices=Document.Type.choices, required=False, default="other")
    authority = serializers.CharField(required=False, allow_blank=True, max_length=200)
    reference = serializers.CharField(required=False, allow_blank=True, max_length=200)
    issued_date = serializers.DateField(required=False)

    def validate(self, d):
        if d["kind"] == "act" and (
            not re.match(r"^[a-z0-9][a-z0-9-]{1,39}$", d.get("code", "")) or not d.get("year")
        ):
            raise ValidationError({"code": ["An act needs a short code (e.g. mh-rent-act) and its year."]})
        if d["kind"] == "judgment" and (not d.get("court_level") or not d.get("court_name")):
            raise ValidationError({"court_name": ["A judgment needs its court."]})
        return d


class UploadView(APIView):
    """Add another authentic document (PDF) with its source and licence; processed in the background."""

    permission_classes = PERMS
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(request=UploadSerializer, responses={202: None})
    def post(self, request):
        ser = UploadSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        upload = d.pop("file")
        files.validate_upload(upload, {"application/pdf"}, max_bytes=settings.LIBRARY_UPLOAD_MAX_BYTES)
        key = files.store_private(upload, "application/pdf", "library-uploads")
        params = {
            "as": d["kind"],
            "file_key": key,
            "file_name": upload.name[:200],
            "licence": d["licence"],
            "origin_note": d["origin_note"],
            "source_url": d.get("source_url", ""),
            "title": d["title"],
            "language": d["language"],
            "country": d["country"].upper(),
            "state": d.get("state", ""),
        }
        if d["kind"] == "act":
            params |= {"code": d["code"], "info": {
                "short_title": d["title"], "year": d["year"], "level": d["level"],
                "state": d.get("state", ""),
                "status": d["act_status"], "language": d["language"],
            }}  # fmt: skip
        elif d["kind"] == "judgment":
            params |= {
                "court_level": d["court_level"], "court_name": d["court_name"],
                "decision_date": d["decision_date"].isoformat() if d.get("decision_date") else "",
                "citation": d.get("citation", ""), "case_number": d.get("case_number", ""),
                "judges": d.get("judges", ""),
            }  # fmt: skip
        else:
            params |= {
                "doc_type": d["doc_type"], "authority": d.get("authority", ""),
                "reference": d.get("reference", ""),
                "issued_date": d["issued_date"].isoformat() if d.get("issued_date") else None,
            }  # fmt: skip
        run = services.start_run(IngestRun.Kind.UPLOAD, "admin-upload", params, user=request.user)
        audit.record("library.upload", request=request, obj=run, metadata={"kind": d["kind"]})
        return Response(run_json(run), status=status.HTTP_202_ACCEPTED)


class RunsView(APIView):
    permission_classes = PERMS

    @extend_schema(responses={200: None}, operation_id="library_admin_runs_list")
    def get(self, request):
        runs = IngestRun.objects.select_related("source", "feed")[:100]
        return Response([run_json(r) for r in runs])
