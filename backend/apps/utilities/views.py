"""PDF & document tools API: capabilities, jobs (create/list/detail/delete), output link, save."""

from __future__ import annotations

import json

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit import service as audit
from apps.cases.access import get_visible_case, require
from apps.cases.timeline import add_event
from apps.chambers.permissions import IsActiveChamberMember
from apps.core import files, signed_links
from apps.core.storage import get_storage
from apps.documents.models import CaseDocument, DownloadItem
from apps.documents.views import (
    DOC_TYPES,
    DocumentSerializer,
    _folder,
    _store_version,
    _version,
    clean_name,
    get_document,
)

from . import convert, pdfops, runner
from .models import ToolJob, ToolJobInput
from .ocr import LANGS, get_engine

MEMBER = [IsAuthenticated, IsActiveChamberMember]


# --- serializers ----------------------------------------------------------------------------
class JobSerializer(serializers.ModelSerializer):
    inputs = serializers.SerializerMethodField()
    case = serializers.SerializerMethodField()
    can_save_version = serializers.SerializerMethodField()

    class Meta:
        model = ToolJob
        fields = [
            "public_id",
            "tool",
            "status",
            "progress",
            "params",
            "warnings",
            "error_code",
            "error_message",
            "result_name",
            "result_mime",
            "result_size",
            "result_pages",
            "ocr_pages",
            "engine",
            "inputs",
            "case",
            "can_save_version",
            "created_at",
            "started_at",
            "finished_at",
        ]

    def get_inputs(self, job) -> list[dict]:
        out = []
        for i in job.inputs.all():
            doc = i.source_version.document if i.source_version_id else None
            out.append(
                {
                    "name": i.name,
                    "mime": i.mime,
                    "size": i.size,
                    "document": {"public_id": str(doc.public_id), "title": doc.title} if doc else None,
                    "version": i.source_version.number if doc else None,
                }
            )
        return out

    def get_case(self, job) -> dict | None:
        return {"public_id": str(job.case.public_id), "title": job.case.title} if job.case_id else None

    def get_can_save_version(self, job) -> bool:
        inputs = list(job.inputs.all())
        return (
            job.status == ToolJob.Status.DONE
            and job.result_mime in DOC_TYPES
            and len(inputs) == 1
            and inputs[0].source_version_id is not None
        )


def jobs_for(request):
    return (
        ToolJob.objects.filter(owner=request.user, chamber=request.membership.chamber)
        .prefetch_related("inputs__source_version__document")
        .select_related("case")
    )


# --- params ---------------------------------------------------------------------------------
def _pages_text(value, field: str = "pages") -> str:
    value = str(value or "").strip()
    if len(value) > 200:
        raise ValidationError({field: ["Too long."]})
    return value


def clean_params(tool: str, raw) -> dict:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw or "{}")
        except ValueError as exc:
            raise ValidationError({"params": ["Not valid JSON."]}) from exc
    if not isinstance(raw, dict):
        raise ValidationError({"params": ["Must be an object."]})
    p: dict = {}
    if tool in ("extract", "rotate"):
        p["pages"] = _pages_text(raw.get("pages", ""))
    if tool == "split":
        p["mode"] = "ranges" if raw.get("mode") == "ranges" else "each"
        p["pages"] = _pages_text(raw.get("pages", ""))
        if p["mode"] == "ranges" and not p["pages"]:
            raise ValidationError({"pages": ["Give the page ranges, for example 1-3, 4-6."]})
    if tool == "extract" and not p["pages"]:
        raise ValidationError({"pages": ["Give the pages to keep, for example 1-3, 5."]})
    if tool == "reorder":
        p["order"] = _pages_text(raw.get("order", ""), "order")
        if not p["order"]:
            raise ValidationError({"order": ["Give the new page order, for example 3, 1, 2."]})
    if tool == "rotate":
        try:
            p["angle"] = int(raw.get("angle", 90))
        except (TypeError, ValueError):
            p["angle"] = 0
        if p["angle"] not in (90, 180, 270):
            raise ValidationError({"angle": ["Rotate by 90, 180 or 270 degrees."]})
    if tool == "compress":
        p["level"] = "strong" if raw.get("level") == "strong" else "light"
    if tool == "images_to_pdf":
        p["page_size"] = "original" if raw.get("page_size") == "original" else "A4"
    if tool == "ocr":
        langs = raw.get("languages") or ["mar", "eng"]
        if not isinstance(langs, list) or not langs or any(lang not in LANGS for lang in langs):
            raise ValidationError({"languages": ["Choose from Marathi, Hindi and English."]})
        p["languages"] = [lang for lang in LANGS if lang in langs]
        p["redo"] = bool(raw.get("redo", False))
    return p


# --- views ----------------------------------------------------------------------------------
class CapabilitiesView(APIView):
    permission_classes = MEMBER

    @extend_schema(responses={200: None})
    def get(self, request):
        engine = get_engine()
        available = engine.available()
        return Response(
            {
                "tools": list(pdfops.OPS),
                "ocr": {
                    "available": available,
                    "languages": sorted(engine.languages()) if available else [],
                    "engine": engine.name,
                },
                "word_conversion": "libreoffice" if convert.libreoffice_enabled() else "builtin",
                "limits": {
                    "max_file_mb": settings.MAX_DOCUMENT_BYTES // (1024 * 1024),
                    "max_files": settings.TOOL_MAX_FILES,
                    "max_pages": settings.TOOL_MAX_PAGES,
                    "ocr_max_pages": settings.OCR_MAX_PAGES,
                },
            }
        )


class JobsView(APIView):
    permission_classes = MEMBER
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    @extend_schema(responses=JobSerializer(many=True))
    def get(self, request):
        return Response(JobSerializer(jobs_for(request)[:50], many=True).data)

    @extend_schema(
        request={
            "multipart/form-data": {
                "type": "object",
                "properties": {
                    "tool": {"type": "string", "enum": list(pdfops.OPS)},
                    "params": {"type": "string", "description": "JSON object"},
                    "files": {"type": "array", "items": {"type": "string", "format": "binary"}},
                    "versions": {
                        "type": "string",
                        "description": "Case document version ids, comma separated",
                    },
                    "order": {"type": "string", "description": 'JSON list: "file:0", "version:<id>"'},
                },
            }
        },
        responses={201: JobSerializer},
    )
    @transaction.atomic
    def post(self, request):
        tool = request.data.get("tool")
        if tool not in pdfops.OPS:
            raise ValidationError({"tool": ["Choose a tool."]})
        params = clean_params(tool, request.data.get("params", {}))
        if tool == "ocr":
            from apps.subscriptions import limits

            left = limits.remaining(request.membership.chamber, "ocr_pages_month")
            if left == 0:
                limit = limits.limits_for(request.membership.chamber)["ocr_pages_month"] or 0
                raise limits.PlanLimitReached("ocr_pages_month", limit, limit)
            if left is not None:
                params["plan_pages_left"] = left  # set by the server only; never from the request
        if tool == "ocr" and not get_engine().available():
            raise ValidationError(
                {"tool": ["Text recognition (OCR) is not installed on this server."]}, code="ocr_unavailable"
            )
        active = ToolJob.objects.filter(
            owner=request.user, status__in=[ToolJob.Status.QUEUED, ToolJob.Status.RUNNING]
        ).count()
        if active >= settings.TOOL_MAX_ACTIVE_JOBS:
            raise ValidationError(
                {"non_field_errors": ["Wait for your running jobs to finish first."]}, code="too_many_jobs"
            )

        uploads = request.FILES.getlist("files") if hasattr(request.FILES, "getlist") else []
        raw_versions = request.data.get("versions") or []
        if isinstance(raw_versions, str):
            raw_versions = [v.strip() for v in raw_versions.split(",") if v.strip()]
        versions = [_version(request.membership, v) for v in raw_versions]
        order = request.data.get("order")
        if isinstance(order, str) and order:
            try:
                order = json.loads(order)
            except ValueError as exc:
                raise ValidationError({"order": ["Not valid JSON."]}) from exc
        if not order:
            order = [f"file:{i}" for i in range(len(uploads))] + [f"version:{v.public_id}" for v in versions]

        allowed = pdfops.allowed_for(tool)
        count = len(uploads) + len(versions)
        if count == 0:
            raise ValidationError({"files": ["Choose a file."]}, code="no_files")
        if tool not in pdfops.MULTI_INPUT and count != 1:
            raise ValidationError({"files": ["This tool works on one file at a time."]}, code="one_file")
        if count > settings.TOOL_MAX_FILES:
            raise ValidationError({"files": [f"Choose at most {settings.TOOL_MAX_FILES} files."]})
        if not isinstance(order, list) or len(order) != count:
            raise ValidationError({"order": ["The order must list every file once."]})

        total = 0
        checked_uploads = []
        for upload in uploads:
            mime = files.validate_upload(upload, allowed, settings.MAX_DOCUMENT_BYTES)
            checked_uploads.append((upload, mime))
            total += upload.size
        for v in versions:
            if v.mime not in allowed:
                names = ", ".join(files.LABELS[m] for m in files.SIGNATURES if m in allowed)
                raise ValidationError(
                    {"versions": [f"Only these file types are allowed: {names}."]}, code="file_type"
                )
            total += v.size
        if total > settings.TOOL_MAX_TOTAL_BYTES:
            raise ValidationError(
                {
                    "files": [
                        f"Together the files are larger than {settings.TOOL_MAX_TOTAL_BYTES // 2**20} MB."
                    ]
                },
                code="file_too_large",
            )

        cases = {v.document.case_id for v in versions}
        job = ToolJob.objects.create(
            owner=request.user,
            chamber=request.membership.chamber,
            case=versions[0].document.case if len(cases) == 1 and not uploads else None,
            tool=tool,
            params=params,
        )
        by_version = {str(v.public_id): v for v in versions}
        used = set()
        for position, token in enumerate(order):
            kind, _, ref = str(token).partition(":")
            if token in used:
                raise ValidationError({"order": ["A file is listed twice."]})
            used.add(token)
            if kind == "file" and ref.isdigit() and int(ref) < len(checked_uploads):
                upload, mime = checked_uploads[int(ref)]
                ToolJobInput.objects.create(
                    job=job,
                    position=position,
                    storage_key=files.store_private(upload, mime, f"tools/{request.user.pk}/in"),
                    name=clean_name(upload.name) or "file",
                    mime=mime,
                    size=upload.size,
                )
            elif kind == "version" and ref in by_version:
                v = by_version[ref]
                ToolJobInput.objects.create(
                    job=job,
                    position=position,
                    source_version=v,
                    name=v.original_name or v.document.title,
                    mime=v.mime,
                    size=v.size,
                )
            else:
                raise ValidationError({"order": ["Unknown file in the order."]})
        audit.record(
            "tool.start",
            request=request,
            chamber=job.chamber,
            obj=job,
            metadata={"tool": tool, "files": count, "from_case_files": len(versions)},
        )
        runner.dispatch(job)
        return Response(JobSerializer(job).data, status=status.HTTP_201_CREATED)


class JobDetailView(APIView):
    permission_classes = MEMBER

    @extend_schema(responses=JobSerializer)
    def get(self, request, public_id):
        return Response(JobSerializer(get_object_or_404(jobs_for(request), public_id=public_id)).data)

    @extend_schema(responses={204: None})
    def delete(self, request, public_id):
        """Removes the job's own copies and output. Case documents it read are never touched."""
        job = get_object_or_404(jobs_for(request), public_id=public_id)
        if job.status == ToolJob.Status.RUNNING:
            raise ValidationError({"non_field_errors": ["Wait for the job to finish."]}, code="running")
        storage = get_storage()
        keys = [i.storage_key for i in job.inputs.all() if i.storage_key]
        if job.result_key:
            keys.append(job.result_key)
        audit.record(
            "tool.delete", request=request, chamber=job.chamber, obj=job, metadata={"tool": job.tool}
        )
        job.delete()
        transaction.on_commit(lambda: [storage.delete(k) for k in keys])
        return Response(status=status.HTTP_204_NO_CONTENT)


def _done_job(request, public_id) -> ToolJob:
    job = get_object_or_404(jobs_for(request), public_id=public_id)
    if job.status != ToolJob.Status.DONE:
        raise ValidationError({"non_field_errors": ["The job has not finished."]}, code="not_done")
    return job


class JobLinkView(APIView):
    permission_classes = MEMBER

    @extend_schema(responses={200: None})
    def get(self, request, public_id):
        job = _done_job(request, public_id)
        inline = request.query_params.get("inline") == "true" and job.result_mime == "application/pdf"
        url = signed_links.make("tool", job.public_id, request.user, "inline" if inline else "attachment")
        return Response({"url": url, "expires_in": settings.SIGNED_LINK_MAX_AGE})


class JobSaveView(APIView):
    """Save the output to case files (new document, or new version of the source document) or to
    My downloads. The original file is always kept."""

    permission_classes = MEMBER

    @extend_schema(request=None, responses={201: None})
    @transaction.atomic
    def post(self, request, public_id):
        job = _done_job(request, public_id)
        target = request.data.get("target")
        if job.result_mime not in DOC_TYPES:
            raise ValidationError(
                {"target": ["Only PDF or Word results can be saved; download this one instead."]},
                code="cannot_save",
            )
        with get_storage().open(job.result_key) as fh:
            data = fh.read()
        upload = SimpleUploadedFile(job.result_name, data, content_type=job.result_mime)
        title = str(request.data.get("title") or "").strip()[:200] or pdfops.stem(job.result_name)
        note = f"{ToolJob.Tool(job.tool).label}"

        if target == "downloads":
            if request.user.downloads.count() >= 500:
                raise ValidationError({"target": ["Your downloads area is full (500 files)."]}, code="limit")
            mime = files.validate_upload(upload, DOC_TYPES, settings.MAX_DOCUMENT_BYTES)
            item = DownloadItem.objects.create(
                owner=request.user,
                title=title,
                kind=DownloadItem.Kind.OTHER,
                storage_key=files.store_private(upload, mime, f"downloads/{request.user.pk}"),
                mime=mime,
                size=upload.size,
                original_name=clean_name(job.result_name),
            )
            audit.record("tool.save", request=request, obj=job, metadata={"target": "downloads"})
            return Response(
                {"target": "downloads", "download": str(item.public_id)}, status=status.HTTP_201_CREATED
            )

        require(request.membership, "documents.upload")
        if target == "version":
            source = job.inputs.select_related("source_version__document").first()
            if not JobSerializer().get_can_save_version(job):
                raise ValidationError({"target": ["This result cannot be added as a new version."]})
            document = get_document(request.membership, source.source_version.document.public_id)
            if document.archived_at:
                raise ValidationError({"target": ["Restore the document first."]}, code="archived")
        elif target == "case":
            case = get_visible_case(request.membership, request.data.get("case"))
            document = CaseDocument.objects.create(
                chamber=case.chamber,
                case=case,
                folder=_folder(case, request.data.get("folder")),
                title=title,
                tags=[],
                created_by=request.user,
            )
        else:
            raise ValidationError({"target": ["Choose where to save."]})
        version = _store_version(request, document, upload, note)
        add_event(
            document.case,
            "document_uploaded",
            actor=request.user,
            title=document.title,
            version=version.number,
        )
        audit.record(
            "tool.save",
            request=request,
            chamber=document.chamber,
            obj=document,
            metadata={"target": target, "tool": job.tool, "version": version.number},
        )
        return Response(
            {
                "target": target,
                "document": DocumentSerializer(document).data,
                "case": str(document.case.public_id),
            },
            status=status.HTTP_201_CREATED,
        )
