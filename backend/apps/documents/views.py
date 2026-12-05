"""Case document workspace, signed links, personal downloads area."""

import re

from django.db import transaction
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit import service as audit
from apps.cases.access import get_visible_case, require, visible_cases
from apps.cases.timeline import add_event
from apps.chambers.permissions import IsActiveChamberMember, current_membership
from apps.core import files, signed_links
from apps.core.files import DOCX
from apps.subscriptions import limits

from . import text as text_extract
from .models import CaseDocument, CaseFolder, DocumentVersion, DownloadItem

MEMBER = [IsAuthenticated, IsActiveChamberMember]
DOC_TYPES = {"application/pdf", "image/jpeg", "image/png", DOCX}
PREVIEWABLE = {"application/pdf", "image/jpeg", "image/png"}


def clean_name(name: str) -> str:
    """Keep a readable original name without path parts or control characters."""
    name = re.sub(r"[\x00-\x1f\\/]+", "_", (name or "").rsplit("/", 1)[-1].rsplit("\\", 1)[-1])
    return name.strip()[:200]


def clean_tags(raw) -> list[str]:
    if isinstance(raw, str):
        raw = raw.split(",")
    tags = []
    for t in raw or []:
        t = str(t).strip()[:40]
        if t and t.lower() not in [x.lower() for x in tags]:
            tags.append(t)
    return tags[:15]


# --- serializers ----------------------------------------------------------------------------
class FolderSerializer(serializers.ModelSerializer):
    document_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = CaseFolder
        fields = ["public_id", "name", "document_count", "created_at"]
        read_only_fields = ["public_id", "created_at"]

    def validate_name(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Give the folder a name.")
        return value


class VersionSerializer(serializers.ModelSerializer):
    uploaded_by_name = serializers.CharField(source="uploaded_by.full_name", read_only=True)
    previewable = serializers.SerializerMethodField()
    has_text = serializers.SerializerMethodField()

    class Meta:
        model = DocumentVersion
        fields = [
            "public_id",
            "number",
            "mime",
            "size",
            "original_name",
            "note",
            "uploaded_by_name",
            "created_at",
            "previewable",
            "has_text",
        ]

    def get_previewable(self, v) -> bool:
        return v.mime in PREVIEWABLE

    def get_has_text(self, v) -> bool:
        return bool(v.text_content.strip())


class DocumentSerializer(serializers.ModelSerializer):
    folder = serializers.SerializerMethodField()
    current_version = VersionSerializer(read_only=True)
    created_by_name = serializers.CharField(source="created_by.full_name", read_only=True)

    class Meta:
        model = CaseDocument
        fields = [
            "public_id",
            "title",
            "tags",
            "folder",
            "current_version",
            "created_by_name",
            "archived_at",
            "created_at",
            "updated_at",
        ]

    def get_folder(self, d) -> dict | None:
        return {"public_id": str(d.folder.public_id), "name": d.folder.name} if d.folder_id else None


class DownloadSerializer(serializers.ModelSerializer):
    class Meta:
        model = DownloadItem
        fields = ["public_id", "title", "kind", "mime", "size", "original_name", "created_at"]


# --- helpers --------------------------------------------------------------------------------
def visible_documents(membership):
    return CaseDocument.objects.filter(case__in=visible_cases(membership)).select_related(
        "folder", "current_version", "current_version__uploaded_by", "created_by", "case"
    )


def get_document(membership, public_id) -> CaseDocument:
    return get_object_or_404(visible_documents(membership), public_id=public_id)


def _folder(case, folder_id):
    if not folder_id:
        return None
    return get_object_or_404(CaseFolder, public_id=folder_id, case=case)


def _store_version(request, document: CaseDocument, upload, note: str) -> DocumentVersion:
    mime = files.validate_upload(upload, DOC_TYPES, settings_max())
    limits.check(document.chamber, "storage_mb", upload.size)
    sha = files.sha256_of(upload)
    key = files.store_private(upload, mime, f"documents/{document.chamber_id}")
    upload.seek(0)
    text = text_extract.extract(mime, upload)
    last = document.versions.order_by("-number").first()
    version = DocumentVersion.objects.create(
        document=document,
        number=(last.number + 1) if last else 1,
        storage_key=key,
        mime=mime,
        size=upload.size,
        sha256=sha,
        original_name=clean_name(upload.name),
        note=note[:300],
        text_content=text,
        uploaded_by=request.user,
    )
    document.current_version = version
    document.save(update_fields=["current_version", "updated_at"])
    return version


def settings_max() -> int:
    from django.conf import settings

    return settings.MAX_DOCUMENT_BYTES


# --- folders --------------------------------------------------------------------------------
class CaseFoldersView(APIView):
    permission_classes = MEMBER

    @extend_schema(responses=FolderSerializer(many=True))
    def get(self, request, public_id):
        from django.db.models import Count

        case = get_visible_case(request.membership, public_id)
        folders = case.folders.annotate(
            document_count=Count("documents", filter=Q(documents__archived_at__isnull=True))
        )
        return Response(FolderSerializer(folders, many=True).data)

    @extend_schema(request=FolderSerializer, responses={201: FolderSerializer})
    def post(self, request, public_id):
        case = get_visible_case(request.membership, public_id)
        require(request.membership, "documents.upload")
        serializer = FolderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if case.folders.filter(name__iexact=serializer.validated_data["name"]).exists():
            raise ValidationError({"name": ["A folder with this name already exists."]}, code="duplicate")
        folder = serializer.save(case=case, chamber=case.chamber)
        audit.record("folder.create", request=request, chamber=case.chamber, obj=folder)
        return Response(FolderSerializer(folder).data, status=status.HTTP_201_CREATED)


class FolderDetailView(APIView):
    permission_classes = MEMBER

    def _get(self, request, public_id) -> CaseFolder:
        return get_object_or_404(
            CaseFolder.objects.filter(case__in=visible_cases(request.membership)), public_id=public_id
        )

    @extend_schema(request=FolderSerializer, responses=FolderSerializer)
    def patch(self, request, public_id):
        folder = self._get(request, public_id)
        require(request.membership, "documents.upload")
        serializer = FolderSerializer(folder, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    @extend_schema(responses={204: None})
    def delete(self, request, public_id):
        folder = self._get(request, public_id)
        require(request.membership, "documents.upload")
        if folder.documents.exists():
            raise ValidationError(
                {"non_field_errors": ["Move or archive the documents in this folder first."]},
                code="folder_not_empty",
            )
        audit.record("folder.delete", request=request, chamber=folder.chamber, obj=folder)
        folder.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


# --- documents ------------------------------------------------------------------------------
class CaseDocumentsView(APIView):
    permission_classes = MEMBER
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    @extend_schema(
        parameters=[
            OpenApiParameter("q", str, description="Title, tag or text inside PDF/Word files"),
            OpenApiParameter("folder", str, description="Folder id, or 'none'"),
            OpenApiParameter("archived", bool),
        ],
        responses=DocumentSerializer(many=True),
    )
    def get(self, request, public_id):
        case = get_visible_case(request.membership, public_id)
        qs = visible_documents(request.membership).filter(case=case)
        p = request.query_params
        qs = qs.filter(archived_at__isnull=p.get("archived") != "true")
        if p.get("folder") == "none":
            qs = qs.filter(folder__isnull=True)
        elif p.get("folder"):
            qs = qs.filter(folder__public_id=p["folder"])
        q = p.get("q", "").strip()
        if q:
            qs = qs.filter(
                Q(title__icontains=q) | Q(tags_text__icontains=q) | Q(versions__text_content__icontains=q)
            ).distinct()
        return Response(DocumentSerializer(qs[:500], many=True).data)

    @extend_schema(
        request={
            "multipart/form-data": {
                "type": "object",
                "properties": {
                    "file": {"type": "string", "format": "binary"},
                    "title": {"type": "string"},
                    "folder": {"type": "string"},
                    "tags": {"type": "string"},
                    "note": {"type": "string"},
                },
            }
        },
        responses={201: DocumentSerializer},
    )
    @transaction.atomic
    def post(self, request, public_id):
        case = get_visible_case(request.membership, public_id)
        require(request.membership, "documents.upload")
        upload = request.FILES.get("file")
        if upload is None:
            raise ValidationError({"file": ["Choose a file."]})
        title = (request.data.get("title") or "").strip()[:200] or clean_name(upload.name) or "Document"
        document = CaseDocument.objects.create(
            chamber=case.chamber,
            case=case,
            folder=_folder(case, request.data.get("folder")),
            title=title,
            tags=clean_tags(request.data.get("tags", "")),
            created_by=request.user,
        )
        version = _store_version(request, document, upload, str(request.data.get("note", "")))
        add_event(case, "document_uploaded", actor=request.user, title=document.title, version=version.number)
        audit.record(
            "document.upload",
            request=request,
            chamber=case.chamber,
            obj=document,
            metadata={"version": version.number, "mime": version.mime, "size": version.size},
        )
        return Response(DocumentSerializer(document).data, status=status.HTTP_201_CREATED)


class DocumentDetailView(APIView):
    permission_classes = MEMBER

    @extend_schema(responses=DocumentSerializer)
    def get(self, request, public_id):
        document = get_document(request.membership, public_id)
        data = DocumentSerializer(document).data
        data["versions"] = VersionSerializer(document.versions.select_related("uploaded_by"), many=True).data
        data["case"] = {"public_id": str(document.case.public_id), "title": document.case.title}
        data["can_archive"] = request.membership.is_owner or document.created_by_id == request.user.id
        return Response(data)

    @extend_schema(request=None, responses=DocumentSerializer)
    def patch(self, request, public_id):
        document = get_document(request.membership, public_id)
        require(request.membership, "documents.upload")
        if "title" in request.data:
            title = str(request.data["title"]).strip()[:200]
            if not title:
                raise ValidationError({"title": ["Give the document a title."]})
            document.title = title
        if "tags" in request.data:
            document.tags = clean_tags(request.data["tags"])
        if "folder" in request.data:
            document.folder = _folder(document.case, request.data["folder"])
        document.save()
        audit.record("document.update", request=request, chamber=document.chamber, obj=document)
        return Response(DocumentSerializer(document).data)


class DocumentVersionUploadView(APIView):
    permission_classes = MEMBER
    parser_classes = [MultiPartParser]

    @extend_schema(
        request={
            "multipart/form-data": {
                "type": "object",
                "properties": {"file": {"type": "string", "format": "binary"}, "note": {"type": "string"}},
            }
        },
        responses={201: DocumentSerializer},
    )
    @transaction.atomic
    def post(self, request, public_id):
        document = get_document(request.membership, public_id)
        require(request.membership, "documents.upload")
        if document.archived_at:
            raise ValidationError({"non_field_errors": ["Restore the document first."]}, code="archived")
        upload = request.FILES.get("file")
        if upload is None:
            raise ValidationError({"file": ["Choose a file."]})
        version = _store_version(request, document, upload, str(request.data.get("note", "")))
        add_event(
            document.case,
            "document_uploaded",
            actor=request.user,
            title=document.title,
            version=version.number,
        )
        audit.record(
            "document.new_version",
            request=request,
            chamber=document.chamber,
            obj=document,
            metadata={"version": version.number},
        )
        return Response(DocumentSerializer(document).data, status=status.HTTP_201_CREATED)


class DocumentArchiveView(APIView):
    """Hide a document from the list (owner or uploader). Files are never deleted."""

    permission_classes = MEMBER

    @extend_schema(request=None, responses=DocumentSerializer)
    def post(self, request, public_id):
        document = get_document(request.membership, public_id)
        if not (request.membership.is_owner or document.created_by_id == request.user.id):
            raise PermissionDenied(
                "Only the senior advocate or the uploader can archive this.", code="not_allowed"
            )
        archive = bool(request.data.get("archived", True))
        document.archived_at = timezone.now() if archive else None
        document.save(update_fields=["archived_at", "updated_at"])
        audit.record(
            "document.archive" if archive else "document.restore",
            request=request,
            chamber=document.chamber,
            obj=document,
        )
        return Response(DocumentSerializer(document).data)


def _version(membership, public_id) -> DocumentVersion:
    return get_object_or_404(
        DocumentVersion.objects.filter(document__case__in=visible_cases(membership)).select_related(
            "document", "document__case"
        ),
        public_id=public_id,
    )


class VersionLinkView(APIView):
    """A 5-minute link to download or preview one version."""

    permission_classes = MEMBER

    @extend_schema(parameters=[OpenApiParameter("inline", bool)], responses={200: None})
    def get(self, request, public_id):
        version = _version(request.membership, public_id)
        inline = request.query_params.get("inline") == "true" and version.mime in PREVIEWABLE
        url = signed_links.make("doc", version.public_id, request.user, "inline" if inline else "attachment")
        from django.conf import settings

        return Response({"url": url, "expires_in": settings.SIGNED_LINK_MAX_AGE})


class VersionTextView(APIView):
    """Plain-text preview (for Word files, and searchable PDFs)."""

    permission_classes = MEMBER

    @extend_schema(responses={200: None})
    def get(self, request, public_id):
        version = _version(request.membership, public_id)
        return Response(
            {"text": version.text_content[:50_000], "truncated": len(version.text_content) > 50_000}
        )


def _send(request, *, key, mime, filename, disposition, chamber, obj, kind):
    audit.record("file.download", request=request, chamber=chamber, obj=obj, metadata={"kind": kind})
    response = FileResponse(
        files.open_private(key),
        as_attachment=disposition == "attachment",
        filename=filename,
        content_type=mime,
    )
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    if disposition == "inline":
        response["Content-Security-Policy"] = "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'"
    return response


class SignedFileView(APIView):
    """Serves a signed link. Must be the same logged-in user who asked for it, still allowed."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses={(200, "application/octet-stream"): bytes})
    def get(self, request, token):
        data = signed_links.read(token)
        if data is None or data.get("u") != request.user.pk:
            raise Http404
        disposition = "inline" if data.get("d") == "inline" else "attachment"
        if data.get("k") == "doc":
            membership = current_membership(request.user)
            if membership is None or membership.status != "active" or membership.chamber.closing_due_at:
                raise Http404
            version = _version(membership, data["id"])
            ext = files.SIGNATURES[version.mime][1]
            name = version.original_name or f"{version.document.title}{ext}"
            return _send(
                request,
                key=version.storage_key,
                mime=version.mime,
                filename=name,
                disposition=disposition,
                chamber=version.document.chamber,
                obj=version.document,
                kind="document",
            )
        if data.get("k") == "download":
            item = get_object_or_404(DownloadItem, public_id=data["id"], owner=request.user)
            return _send(
                request,
                key=item.storage_key,
                mime=item.mime,
                filename=item.original_name or item.title,
                disposition=disposition,
                chamber=None,
                obj=item,
                kind="download",
            )
        if data.get("k") == "chat":
            from apps.chat.views import participant_can_read

            message = participant_can_read(request.user, data["id"])
            return _send(
                request,
                key=message.attachment_key,
                mime=message.attachment_mime,
                filename=message.attachment_name,
                disposition=disposition,
                chamber=None,
                obj=message.thread,
                kind="chat",
            )
        if data.get("k") == "forum":
            from apps.forum.views import attachment_for

            a = attachment_for(request.user, data["id"])
            return _send(
                request,
                key=a.storage_key,
                mime=a.mime,
                filename=a.name,
                disposition=disposition,
                chamber=None,
                obj=a.discussion,
                kind="forum",
            )
        if data.get("k") == "library":
            from apps.library.models import Document
            from apps.library.views import RESEARCHERS

            if request.user.account_type not in RESEARCHERS:
                raise Http404
            doc = get_object_or_404(Document, public_id=data["id"])
            if not doc.file_key:
                raise Http404
            return _send(
                request,
                key=doc.file_key,
                mime="application/pdf",
                filename=doc.file_name or f"{doc.title[:80]}.pdf",
                disposition=disposition,
                chamber=None,
                obj=doc,
                kind="library",
            )
        if data.get("k") == "tool":
            from apps.utilities.models import ToolJob

            membership = current_membership(request.user)
            if membership is None or membership.status != "active" or membership.chamber.closing_due_at:
                raise Http404
            job = get_object_or_404(
                ToolJob,
                public_id=data["id"],
                owner=request.user,
                chamber=membership.chamber,
                status=ToolJob.Status.DONE,
            )
            return _send(
                request,
                key=job.result_key,
                mime=job.result_mime,
                filename=job.result_name,
                disposition=disposition,
                chamber=job.chamber,
                obj=job,
                kind="tool",
            )
        raise Http404


# --- personal downloads area ----------------------------------------------------------------
class DownloadsView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(responses=DownloadSerializer(many=True))
    def get(self, request):
        return Response(DownloadSerializer(request.user.downloads.all(), many=True).data)

    @extend_schema(
        request={
            "multipart/form-data": {
                "type": "object",
                "properties": {
                    "file": {"type": "string", "format": "binary"},
                    "title": {"type": "string"},
                    "kind": {"type": "string"},
                },
            }
        },
        responses={201: DownloadSerializer},
    )
    def post(self, request):
        if request.user.account_type == "client":
            raise PermissionDenied("The downloads area is for advocates and their teams.")
        upload = request.FILES.get("file")
        if upload is None:
            raise ValidationError({"file": ["Choose a file."]})
        mime = files.validate_upload(upload, DOC_TYPES, settings_max())
        kind = request.data.get("kind", DownloadItem.Kind.OTHER)
        if kind not in DownloadItem.Kind.values:
            raise ValidationError({"kind": ["Unknown kind."]})
        if request.user.downloads.count() >= 500:
            raise ValidationError({"file": ["Your downloads area is full (500 files)."]}, code="limit")
        item = DownloadItem.objects.create(
            owner=request.user,
            title=(request.data.get("title") or "").strip()[:200] or clean_name(upload.name),
            kind=kind,
            storage_key=files.store_private(upload, mime, f"downloads/{request.user.pk}"),
            mime=mime,
            size=upload.size,
            original_name=clean_name(upload.name),
        )
        audit.record("download.add", request=request, obj=item, metadata={"kind": kind})
        return Response(DownloadSerializer(item).data, status=status.HTTP_201_CREATED)


class DownloadDetailView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={204: None})
    def delete(self, request, public_id):
        item = get_object_or_404(DownloadItem, public_id=public_id, owner=request.user)
        audit.record("download.delete", request=request, obj=item)
        from apps.core.storage import get_storage

        get_storage().delete(item.storage_key)
        item.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class DownloadLinkView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(parameters=[OpenApiParameter("inline", bool)], responses={200: None})
    def get(self, request, public_id):
        item = get_object_or_404(DownloadItem, public_id=public_id, owner=request.user)
        inline = request.query_params.get("inline") == "true" and item.mime in PREVIEWABLE
        from django.conf import settings

        return Response(
            {
                "url": signed_links.make(
                    "download", item.public_id, request.user, "inline" if inline else "attachment"
                ),
                "expires_in": settings.SIGNED_LINK_MAX_AGE,
            }
        )
